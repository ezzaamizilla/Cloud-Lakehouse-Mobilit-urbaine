"""Export des tables Gold en Parquet, prêt pour Athena / Spark / un autre outil.

En local, les fichiers sont écrits sous ``data/lakehouse/gold/`` ; en mode S3,
DuckDB écrit directement dans le bucket. La table de faits est partitionnée par
année et mois, ce qui limite les données scannées par Athena.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import duckdb

from .config import settings
from .duckdb_utils import connect, table_exists
from .logging_utils import get_logger
from .storage import get_storage

LOGGER = get_logger(__name__)

GOLD_TABLES = (
    "fact_trips",
    "dim_zone",
    "dim_date",
    "dim_weather",
    "agg_demand_hourly",
    "agg_congestion",
    "agg_co2",
)


def _copy(
    con: duckdb.DuckDBPyConnection,
    query: str,
    destination: str,
    *,
    partitioned: bool,
) -> None:
    options = "FORMAT PARQUET, COMPRESSION ZSTD"
    if partitioned:
        options += ", PARTITION_BY (year, month)"
    con.execute(f"COPY ({query}) TO '{destination}' ({options})")


def export_gold(
    con: duckdb.DuckDBPyConnection | None = None,
    *,
    destination: Path | None = None,
) -> dict[str, dict[str, object]]:
    """Écrit toutes les tables Gold et retourne les volumes exportés."""
    own_connection = con is None
    con = con or connect()

    if destination is None:
        if settings.storage_backend == "local":
            destination = settings.lakehouse_dir / "gold"
        else:
            destination = None

    if destination is not None:
        if destination.exists():
            shutil.rmtree(destination)
        destination.mkdir(parents=True, exist_ok=True)
        base = destination.as_posix()
    else:
        base = get_storage().to_uri("gold")

    results: dict[str, dict[str, object]] = {}
    try:
        for table in GOLD_TABLES:
            if not table_exists(con, "gold", table):
                LOGGER.warning("Export ignoré : gold.%s absente", table)
                continue
            rows = int(con.execute(f"SELECT count(*) FROM gold.{table}").fetchone()[0])
            if table == "fact_trips":
                query = (
                    "SELECT *, year(trip_date) AS year, month(trip_date) AS month "
                    "FROM gold.fact_trips"
                )
                _copy(con, query, f"{base}/{table}", partitioned=True)
                location = f"{base}/{table}/"
            else:
                _copy(
                    con,
                    f"SELECT * FROM gold.{table}",
                    f"{base}/{table}.parquet",
                    partitioned=False,
                )
                location = f"{base}/{table}.parquet"
            results[table] = {"rows": rows, "location": location}
            LOGGER.info("Export %s : %s lignes -> %s", table, f"{rows:,}", location)
        if not results:
            raise RuntimeError("Aucune table Gold à exporter. Lancez `mobility demo` ou dbt build.")
        return results
    finally:
        if own_connection:
            con.close()


def export_summary(results: dict[str, dict[str, object]]) -> dict[str, object]:
    return {
        "tables": len(results),
        "rows": sum(int(item["rows"]) for item in results.values()),
        "partitioned": ["fact_trips"],
    }
