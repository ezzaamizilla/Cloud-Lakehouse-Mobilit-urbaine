"""Couche Bronze : copie brute typée, au format Parquet.

Bronze ne contient aucune règle métier : uniquement un schéma explicite, des
métadonnées de traçabilité et un format colonnaire compact. Les fichiers
sources restent immuables dans ``raw/``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from typing import Any

import duckdb

from .duckdb_utils import sql_literal
from .logging_utils import get_logger
from .storage import Storage, get_storage

LOGGER = get_logger(__name__)
TLC_KEY_RE = re.compile(
    r"raw/source=tlc/dataset=(?P<dataset>[^/]+)/year=(?P<year>\d{4})/month=(?P<month>\d{2})/"
)
WEATHER_KEY_RE = re.compile(
    r"raw/source=weather/year=(?P<year>\d{4})/month=(?P<month>\d{2})/"
)

# Colonne canonique -> (types candidates dans les fichiers TLC, type cible)
TLC_COLUMNS: list[tuple[str, tuple[str, ...], str]] = [
    ("vendor_id", ("VendorID", "vendor_id"), "INTEGER"),
    ("pickup_datetime", ("tpep_pickup_datetime", "lpep_pickup_datetime"), "TIMESTAMP"),
    ("dropoff_datetime", ("tpep_dropoff_datetime", "lpep_dropoff_datetime"), "TIMESTAMP"),
    ("passenger_count", ("passenger_count",), "INTEGER"),
    ("trip_distance", ("trip_distance",), "DOUBLE"),
    ("ratecode_id", ("RatecodeID", "ratecode_id"), "INTEGER"),
    ("store_and_fwd_flag", ("store_and_fwd_flag",), "VARCHAR"),
    ("pu_location_id", ("PULocationID", "pu_location_id"), "INTEGER"),
    ("do_location_id", ("DOLocationID", "do_location_id"), "INTEGER"),
    ("payment_type", ("payment_type",), "INTEGER"),
    ("fare_amount", ("fare_amount",), "DOUBLE"),
    ("extra", ("extra",), "DOUBLE"),
    ("mta_tax", ("mta_tax",), "DOUBLE"),
    ("tip_amount", ("tip_amount",), "DOUBLE"),
    ("tolls_amount", ("tolls_amount",), "DOUBLE"),
    ("improvement_surcharge", ("improvement_surcharge",), "DOUBLE"),
    ("total_amount", ("total_amount",), "DOUBLE"),
    ("congestion_surcharge", ("congestion_surcharge",), "DOUBLE"),
    ("airport_fee", ("Airport_fee", "airport_fee"), "DOUBLE"),
    ("trip_type", ("trip_type",), "INTEGER"),
]


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _columns(con: duckdb.DuckDBPyConnection, uri: str) -> set[str]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({sql_literal(uri)})").fetchall()
    return {row[0] for row in rows}


def _canonical_select(uri: str, dataset: str, columns: set[str]) -> str:
    expressions = []
    for alias, candidates, sql_type in TLC_COLUMNS:
        source = next((candidate for candidate in candidates if candidate in columns), None)
        if source:
            expressions.append(f"TRY_CAST({_quote(source)} AS {sql_type}) AS {alias}")
        else:
            expressions.append(f"CAST(NULL AS {sql_type}) AS {alias}")
    expressions.append(f"{sql_literal(dataset)} AS dataset")
    expressions.append(f"{sql_literal(uri)} AS _source_file")
    expressions.append("CAST(current_timestamp AS TIMESTAMP) AS _ingested_at")
    return "SELECT " + ",\n       ".join(expressions) + f"\nFROM read_parquet({sql_literal(uri)})"


def _write_parquet(con: duckdb.DuckDBPyConnection, query: str, key: str, storage: Storage) -> int:
    storage.prepare_for_write(key)
    destination = storage.to_uri(key)
    con.execute(
        f"COPY ({query}) TO {sql_literal(destination)} "
        "(FORMAT PARQUET, COMPRESSION ZSTD, OVERWRITE_OR_IGNORE)"
    )
    count_query = f"SELECT count(*) FROM read_parquet({sql_literal(destination)})"
    return int(con.execute(count_query).fetchone()[0])


def build_tlc(con: duckdb.DuckDBPyConnection, storage: Storage | None = None) -> dict[str, int]:
    """Normalise tous les fichiers TLC bruts vers ``bronze/source=tlc``."""
    storage = storage or get_storage()
    groups: dict[tuple[str, int, int], list[str]] = defaultdict(list)
    for key in storage.list_keys("raw/source=tlc/"):
        if not key.endswith(".parquet"):
            continue
        match = TLC_KEY_RE.search(key)
        if not match:
            LOGGER.warning("Clé TLC ignorée (structure inattendue) : %s", key)
            continue
        groups[(match["dataset"], int(match["year"]), int(match["month"]))].append(key)

    results: dict[str, int] = {}
    for (dataset, year, month), keys in sorted(groups.items()):
        selects = []
        for key in keys:
            uri = storage.to_uri(key)
            selects.append(_canonical_select(uri, dataset, _columns(con, uri)))
        query = "\nUNION ALL\n".join(selects)
        output_key = (
            f"bronze/source=tlc/dataset={dataset}/year={year}/month={month:02d}/trips.parquet"
        )
        rows = _write_parquet(con, query, output_key, storage)
        results[output_key] = rows
        LOGGER.info("Bronze TLC %s %04d-%02d : %s lignes", dataset, year, month, f"{rows:,}")
    return results


def build_zones(con: duckdb.DuckDBPyConnection, storage: Storage | None = None) -> dict[str, int]:
    """Convertit le CSV des zones en Parquet typé."""
    storage = storage or get_storage()
    keys = [key for key in storage.list_keys("raw/source=taxi_zones/") if key.endswith(".csv")]
    if not keys:
        LOGGER.warning("Aucun fichier de zones dans raw/, étape ignorée")
        return {}
    selects = []
    for key in keys:
        uri = storage.to_uri(key)
        selects.append(
            f"""
            SELECT
                TRY_CAST("LocationID" AS INTEGER) AS zone_id,
                CAST("Borough" AS VARCHAR) AS borough,
                CAST("Zone" AS VARCHAR) AS zone_name,
                CAST("service_zone" AS VARCHAR) AS service_zone,
                {sql_literal(key)} AS _source_file,
                CAST(current_timestamp AS TIMESTAMP) AS _ingested_at
            FROM read_csv_auto({sql_literal(uri)}, header = true)
            """
        )
    output_key = "bronze/source=taxi_zones/zones.parquet"
    rows = _write_parquet(con, "\nUNION ALL\n".join(selects), output_key, storage)
    LOGGER.info("Bronze zones : %s lignes", f"{rows:,}")
    return {output_key: rows}


def build_weather(con: duckdb.DuckDBPyConnection, storage: Storage | None = None) -> dict[str, int]:
    """Déplie le JSON horaire Open-Meteo en table Parquet."""
    storage = storage or get_storage()
    groups: dict[tuple[int, int], list[str]] = defaultdict(list)
    for key in storage.list_keys("raw/source=weather/"):
        if not key.endswith(".json") or key.rsplit("/", 1)[-1].startswith("_"):
            continue
        match = WEATHER_KEY_RE.search(key)
        if not match:
            LOGGER.warning("Clé météo ignorée (structure inattendue) : %s", key)
            continue
        groups[(int(match["year"]), int(match["month"]))].append(key)

    results: dict[str, int] = {}
    for (year, month), keys in sorted(groups.items()):
        selects = []
        for key in keys:
            uri = storage.to_uri(key)
            selects.append(
                f"""
                SELECT
                    TRY_CAST(unnest(src.hourly.time) AS TIMESTAMP) AS observed_at,
                    TRY_CAST(unnest(src.hourly.temperature_2m) AS DOUBLE) AS temp_c,
                    TRY_CAST(unnest(src.hourly.precipitation) AS DOUBLE) AS precipitation_mm,
                    -- Open-Meteo expose snowfall en cm ; le contrat Silver parle en mm.
                    TRY_CAST(unnest(src.hourly.snowfall) AS DOUBLE) * 10 AS snow_mm,
                    TRY_CAST(unnest(src.hourly.wind_speed_10m) AS DOUBLE) AS wind_kmh,
                    TRY_CAST(unnest(src.hourly.weather_code) AS INTEGER) AS weather_code,
                    {sql_literal(key)} AS _source_file
                FROM read_json_auto({sql_literal(uri)}) AS src
                """
            )
        output_key = f"bronze/source=weather/year={year}/month={month:02d}/weather_hourly.parquet"
        rows = _write_parquet(con, "\nUNION ALL\n".join(selects), output_key, storage)
        results[output_key] = rows
        LOGGER.info("Bronze météo %04d-%02d : %s heures", year, month, f"{rows:,}")
    return results


def build_all(con: duckdb.DuckDBPyConnection, storage: Storage | None = None) -> dict[str, int]:
    """Exécute les trois conversions Bronze et rafraîchit les vues."""
    storage = storage or get_storage()
    results: dict[str, int] = {}
    results.update(build_zones(con, storage))
    results.update(build_weather(con, storage))
    results.update(build_tlc(con, storage))
    if not results:
        raise RuntimeError(
            "Aucune donnée brute trouvée. Lancez d'abord `mobility sample` "
            "ou `mobility ingest ...`."
        )
    _refresh_bronze_views(con, storage)
    return results


def _refresh_bronze_views(con: duckdb.DuckDBPyConnection, storage: Storage) -> None:
    """Expose bronze.* comme vues lisibles par la couche Silver."""
    for view, prefix, filename in (
        ("bronze.tlc_trips", "bronze/source=tlc/", "trips.parquet"),
        ("bronze.zones", "bronze/source=taxi_zones/", "zones.parquet"),
        ("bronze.weather_hourly", "bronze/source=weather/", "weather_hourly.parquet"),
    ):
        uris = [
            storage.to_uri(key)
            for key in storage.list_keys(prefix)
            if key.endswith(filename)
        ]
        if not uris:
            LOGGER.warning("Vue %s ignorée : aucun fichier", view)
            continue
        files = ", ".join(sql_literal(uri) for uri in uris)
        con.execute(
            f"CREATE OR REPLACE VIEW {view} AS "
            f"SELECT * FROM read_parquet([{files}], union_by_name = true)"
        )


def run_summary(results: dict[str, int]) -> dict[str, Any]:
    return {
        "outputs": len(results),
        "rows": sum(results.values()),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
