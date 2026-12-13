"""Couche Silver : nettoyage, déduplication, enrichissement, quarantaine.

Le moteur local est DuckDB (zéro serveur, lit/écrit du Parquet). Le DAG SQL vit
dans ``sql/silver/`` pour rester lisible et testable ; le job PySpark équivalent
se trouve dans ``src/mobility/spark/bronze_to_silver.py`` pour le portage cloud.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import duckdb

from .config import PROJECT_ROOT, settings
from .duckdb_utils import connect, ensure_ops_tables, record_run
from .logging_utils import get_logger

LOGGER = get_logger(__name__)
SQL_DIR = PROJECT_ROOT / "sql" / "silver"


def _load_sql(path: Path, *, co2_kg_per_km: float) -> str:
    sql = path.read_text(encoding="utf-8")
    return sql.replace("{{ co2_kg_per_km }}", f"{float(co2_kg_per_km):.6f}")


def _require_bronze(con: duckdb.DuckDBPyConnection) -> None:
    for view in ("bronze.tlc_trips", "bronze.zones", "bronze.weather_hourly"):
        try:
            con.execute(f"SELECT 1 FROM {view} LIMIT 1")
        except duckdb.Error as exc:
            raise RuntimeError(
                f"Vue {view} absente. Lancez d'abord `mobility bronze`."
            ) from exc


def run(
    con: duckdb.DuckDBPyConnection | None = None,
    *,
    co2_kg_per_km: float | None = None,
) -> dict:
    """Exécute le DAG Silver et retourne le résumé de qualité."""
    own_connection = con is None
    con = con or connect()
    ensure_ops_tables(con)
    _require_bronze(con)

    factor = settings.co2_kg_per_km if co2_kg_per_km is None else co2_kg_per_km
    run_id = f"silver-{datetime.now():%Y%m%dT%H%M%S}-{uuid4().hex[:6]}"
    started_at = datetime.now()
    timer = perf_counter()

    try:
        for sql_file in sorted(SQL_DIR.glob("*.sql")):
            LOGGER.info("Silver : %s", sql_file.name)
            con.execute(_load_sql(sql_file, co2_kg_per_km=factor))

        summary = con.execute(
            """
            SELECT valid_trips, quarantined_trips, rows_total, quarantine_rate_pct,
                   zones_covered, weather_days, min_trip_date, max_trip_date
            FROM ops.quality_summary
            """
        ).fetchdf().iloc[0].to_dict()
        duration = perf_counter() - timer
        record_run(
            con,
            run_id=run_id,
            step="silver",
            started_at=started_at,
            finished_at=datetime.now(),
            status="success",
            rows_affected=int(summary["valid_trips"]),
            details=(
                f"quarantine={int(summary['quarantined_trips'])} "
                f"({float(summary['quarantine_rate_pct'] or 0):.2f}%), "
                f"duration={duration:.1f}s"
            ),
        )
        LOGGER.info(
            "Silver terminé : %s trajets valides, %s en quarantaine (%.2f %%) en %.1fs",
            f"{int(summary['valid_trips']):,}",
            f"{int(summary['quarantined_trips']):,}",
            float(summary["quarantine_rate_pct"] or 0),
            duration,
        )
        summary["duration_s"] = round(duration, 2)
        summary["run_id"] = run_id
        return summary
    except Exception as exc:
        record_run(
            con,
            run_id=run_id,
            step="silver",
            started_at=started_at,
            finished_at=datetime.now(),
            status="failed",
            details=str(exc)[:500],
        )
        raise
    finally:
        if own_connection:
            con.close()


def status(con: duckdb.DuckDBPyConnection | None = None) -> dict:
    """Compte les lignes des tables principales, sans échouer si vides."""
    own_connection = con is None
    con = con or connect(read_only=False)
    result: dict[str, object] = {}
    for schema, table in (
        ("bronze", "tlc_trips"),
        ("bronze", "zones"),
        ("bronze", "weather_hourly"),
        ("silver", "trips"),
        ("silver", "zones"),
        ("silver", "weather_daily"),
        ("silver", "quarantine_trips"),
        ("gold", "fact_trips"),
        ("gold", "agg_demand_hourly"),
    ):
        try:
            result[f"{schema}.{table}"] = con.execute(
                f"SELECT count(*) FROM {schema}.{table}"
            ).fetchone()[0]
        except duckdb.Error:
            result[f"{schema}.{table}"] = None
    try:
        result["quality"] = con.execute(
            "SELECT valid_trips, quarantined_trips, quarantine_rate_pct FROM ops.quality_summary"
        ).fetchone()
    except duckdb.Error:
        result["quality"] = None
    if own_connection:
        con.close()
    return result
