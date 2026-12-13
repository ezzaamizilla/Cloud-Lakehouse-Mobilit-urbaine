"""Contrôles de qualité exécutables (complément des tests dbt).

Chaque contrôle retourne un nombre de lignes en échec. Un échec P1 bloque la
publication (code retour non nul en mode strict), un échec P2/P3 est un
avertissement visible dans le dashboard ops.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import duckdb

from .duckdb_utils import connect, ensure_ops_tables, table_exists
from .logging_utils import get_logger

LOGGER = get_logger(__name__)


@dataclass(frozen=True)
class Check:
    name: str
    table: str
    severity: str
    description: str
    sql: str


CHECKS: tuple[Check, ...] = (
    Check(
        "unique_trip_id",
        "silver.trips",
        "P1",
        "Un trajet = une ligne",
        (
            "SELECT COUNT(*) FROM ("
            "SELECT trip_id FROM silver.trips GROUP BY trip_id HAVING COUNT(*) > 1)"
        ),
    ),
    Check(
        "trip_id_not_null",
        "silver.trips",
        "P1",
        "Clé de fait non nulle",
        "SELECT COUNT(*) FROM silver.trips WHERE trip_id IS NULL",
    ),
    Check(
        "trip_date_not_null",
        "silver.trips",
        "P1",
        "Date de trajet non nulle",
        "SELECT COUNT(*) FROM silver.trips WHERE trip_date IS NULL",
    ),
    Check(
        "positive_duration",
        "silver.trips",
        "P1",
        "Durée strictement positive",
        "SELECT COUNT(*) FROM silver.trips WHERE duration_min IS NULL OR duration_min <= 0",
    ),
    Check(
        "duration_under_24h",
        "silver.trips",
        "P2",
        "Durée inférieure à 24 h",
        "SELECT COUNT(*) FROM silver.trips WHERE duration_min >= 1440",
    ),
    Check(
        "non_negative_amounts",
        "silver.trips",
        "P1",
        "Montants jamais négatifs",
        (
            "SELECT COUNT(*) FROM silver.trips WHERE fare_amount < 0 "
            "OR tip_amount < 0 OR tolls_amount < 0 OR total_amount < 0"
        ),
    ),
    Check(
        "non_negative_distance",
        "silver.trips",
        "P1",
        "Distance jamais négative",
        "SELECT COUNT(*) FROM silver.trips WHERE distance_km < 0",
    ),
    Check(
        "valid_passenger_count",
        "silver.trips",
        "P3",
        "Passagers entre 0 et 8",
        (
            "SELECT COUNT(*) FROM silver.trips "
            "WHERE passenger_count IS NOT NULL AND passenger_count NOT BETWEEN 0 AND 8"
        ),
    ),
    Check(
        "pickup_zone_exists",
        "silver.trips",
        "P1",
        "Zone de départ présente dans le référentiel",
        (
            "SELECT COUNT(*) FROM silver.trips t "
            "LEFT JOIN silver.zones z ON t.pickup_zone_id = z.zone_id "
            "WHERE z.zone_id IS NULL"
        ),
    ),
    Check(
        "dropoff_zone_exists",
        "silver.trips",
        "P1",
        "Zone d'arrivée présente dans le référentiel",
        (
            "SELECT COUNT(*) FROM silver.trips t "
            "LEFT JOIN silver.zones z ON t.dropoff_zone_id = z.zone_id "
            "WHERE z.zone_id IS NULL"
        ),
    ),
    Check(
        "expected_schema",
        "silver.trips",
        "P1",
        "Colonnes attendues présentes",
        """
        SELECT COUNT(*)
        FROM (VALUES ('trip_id'), ('trip_date'), ('pickup_zone_id'), ('dropoff_zone_id'),
                     ('duration_min'), ('distance_km'), ('fare_amount'), ('co2_kg'))
             AS expected(column_name)
        WHERE column_name NOT IN (
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'silver' AND table_name = 'trips'
        )
        """,
    ),
    Check(
        "freshness_under_26h",
        "silver.trips",
        "P1",
        "Dernière ingestion < 26 h",
        """
        SELECT CASE
            WHEN MAX(_ingested_at) >= CURRENT_TIMESTAMP - INTERVAL 26 HOUR THEN 0
            ELSE 1
        END
        FROM silver.trips
        """,
    ),
    Check(
        "quarantine_rate_under_2pct",
        "silver.quarantine_trips",
        "P2",
        "Taux de quarantaine < 2 %",
        "SELECT CASE WHEN quarantine_rate_pct <= 2 THEN 0 ELSE 1 END FROM ops.quality_summary",
    ),
    Check(
        "weather_coverage",
        "silver.trips",
        "P2",
        "Moins de 5 % de trajets sans météo",
        "SELECT CASE WHEN missing_weather_rate_pct <= 5 THEN 0 ELSE 1 END FROM ops.quality_summary",
    ),
    Check(
        "non_negative_co2",
        "silver.trips",
        "P2",
        "Émission estimée positive ou nulle",
        "SELECT COUNT(*) FROM silver.trips WHERE co2_kg < 0",
    ),
)

GOLD_CHECKS: tuple[Check, ...] = (
    Check(
        "fact_unique_trip_id",
        "gold.fact_trips",
        "P1",
        "Clé unique dans la table de faits",
        (
            "SELECT COUNT(*) FROM ("
            "SELECT trip_id FROM gold.fact_trips GROUP BY trip_id HAVING COUNT(*) > 1)"
        ),
    ),
    Check(
        "fact_zone_relationships",
        "gold.fact_trips",
        "P1",
        "Clés étrangères zones valides",
        """
        SELECT COUNT(*)
        FROM gold.fact_trips f
        LEFT JOIN gold.dim_zone z1 ON f.pickup_zone_id = z1.zone_id
        LEFT JOIN gold.dim_zone z2 ON f.dropoff_zone_id = z2.zone_id
        WHERE z1.zone_id IS NULL OR z2.zone_id IS NULL
        """,
    ),
    Check(
        "agg_demand_matches_fact",
        "gold.agg_demand_hourly",
        "P1",
        "Somme des agrégats = nombre de trajets",
        """
        SELECT ABS(
            (SELECT COALESCE(SUM(trip_count), 0) FROM gold.agg_demand_hourly)
            - (SELECT COUNT(*) FROM gold.fact_trips)
        )
        """,
    ),
)


def _run_check(con: duckdb.DuckDBPyConnection, check: Check) -> tuple[str, int]:
    schema, table = check.table.split(".", 1)
    if not table_exists(con, schema, table):
        return "skip", 0
    failed = int(con.execute(check.sql).fetchone()[0] or 0)
    if failed == 0:
        return "pass", 0
    return ("fail" if check.severity == "P1" else "warn"), failed


def run(
    con: duckdb.DuckDBPyConnection | None = None,
    *,
    include_gold: bool = True,
) -> dict:
    """Exécute les contrôles, historise les résultats et retourne un résumé."""
    own_connection = con is None
    con = con or connect()
    ensure_ops_tables(con)
    measured_at = datetime.now()
    checks = CHECKS + (GOLD_CHECKS if include_gold else ())
    counts = {"pass": 0, "warn": 0, "fail": 0, "skip": 0}
    rows: list[tuple] = []

    for check in checks:
        status, failed = _run_check(con, check)
        counts[status] += 1
        rows.append(
            (
                measured_at,
                check.name,
                check.table,
                check.severity,
                status,
                failed,
                check.description,
            )
        )
        if status in {"warn", "fail"}:
            LOGGER.warning(
                "[%s] %s : %s ligne(s) en échec — %s",
                status.upper(),
                check.name,
                failed,
                check.description,
            )

    con.executemany(
        "INSERT INTO ops.quality_checks VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    LOGGER.info(
        "Qualité : %s OK, %s avertissement(s), %s échec(s), %s ignoré(s)",
        counts["pass"], counts["warn"], counts["fail"], counts["skip"],
    )
    if own_connection:
        con.close()
    return {"measured_at": measured_at.isoformat(timespec="seconds"), **counts}


def latest(con: duckdb.DuckDBPyConnection | None = None) -> list[dict]:
    """Dernier résultat de chaque contrôle (pour le dashboard)."""
    own_connection = con is None
    con = con or connect(read_only=False)
    ensure_ops_tables(con)
    frame = con.execute(
        """
        SELECT check_name, table_name, severity, status, failed_rows, details, measured_at
        FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY check_name ORDER BY measured_at DESC) AS rn
            FROM ops.quality_checks
        )
        WHERE rn = 1
        ORDER BY CASE status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 WHEN 'pass' THEN 2 ELSE 3 END,
                 check_name
        """
    ).fetchdf()
    if own_connection:
        con.close()
    return frame.to_dict(orient="records")
