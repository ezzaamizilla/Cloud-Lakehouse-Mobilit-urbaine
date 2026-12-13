"""Connexion DuckDB partagée et helpers SQL.

DuckDB remplace Athena en local : même SQL, même format Parquet, zéro serveur.
En mode ``s3``, la connexion configure httpfs pour lire/écrire sur SeaweedFS,
MinIO ou S3.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import duckdb

from .config import settings

SCHEMAS = ("bronze", "silver", "gold", "ops", "quarantine")


def sql_literal(value: str) -> str:
    """Échappe une chaîne pour l'insérer dans du SQL DuckDB."""
    return "'" + value.replace("'", "''") + "'"


def connect(db_path: Path | None = None, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Ouvre la base DuckDB locale et prépare les schémas."""
    target = Path(db_path or settings.duckdb_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(target), read_only=read_only)
    con.execute("SET preserve_insertion_order = false")
    if settings.storage_backend == "s3":
        _configure_s3(con)
    if not read_only:
        for schema in SCHEMAS:
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    return con


def _configure_s3(con: duckdb.DuckDBPyConnection) -> None:
    """Configure httpfs + credentials pour un stockage compatible S3."""
    try:
        con.execute("LOAD httpfs")
    except duckdb.Error:
        con.execute("INSTALL httpfs")
        con.execute("LOAD httpfs")
    if not settings.s3_access_key or not settings.s3_secret_key:
        raise RuntimeError("Identifiants S3 manquants pour DuckDB httpfs.")
    con.execute(f"SET s3_access_key_id = {sql_literal(settings.s3_access_key)}")
    con.execute(f"SET s3_secret_access_key = {sql_literal(settings.s3_secret_key)}")
    con.execute(f"SET s3_region = {sql_literal(settings.s3_region)}")
    use_ssl = True
    if settings.s3_endpoint:
        endpoint = settings.s3_endpoint
        use_ssl = endpoint.startswith("https://")
        endpoint = endpoint.removeprefix("http://").removeprefix("https://")
        con.execute(f"SET s3_endpoint = {sql_literal(endpoint)}")
    con.execute(f"SET s3_use_ssl = {'true' if use_ssl else 'false'}")
    if settings.s3_use_path_style:
        con.execute("SET s3_url_style = 'path'")


def fetch_scalar(
    con: duckdb.DuckDBPyConnection,
    query: str,
    params: Iterable[Any] | None = None,
) -> Any:
    row = con.execute(query, params or []).fetchone()
    return row[0] if row else None


def ensure_ops_tables(con: duckdb.DuckDBPyConnection) -> None:
    """Tables d'observabilité minimales (équivalent local de ops.pipeline_runs)."""
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.pipeline_runs (
            run_id VARCHAR,
            step VARCHAR,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            status VARCHAR,
            rows_affected BIGINT,
            details VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.quality_checks (
            measured_at TIMESTAMP,
            check_name VARCHAR,
            table_name VARCHAR,
            severity VARCHAR,
            status VARCHAR,
            failed_rows BIGINT,
            details VARCHAR
        )
        """
    )


def record_run(
    con: duckdb.DuckDBPyConnection,
    *,
    run_id: str,
    step: str,
    started_at: Any,
    finished_at: Any,
    status: str,
    rows_affected: int = 0,
    details: str = "",
) -> None:
    ensure_ops_tables(con)
    con.execute(
        """
        INSERT INTO ops.pipeline_runs
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [run_id, step, started_at, finished_at, status, rows_affected, details],
    )


def table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    return (
        fetch_scalar(
            con,
            """
            SELECT count(*)
            FROM information_schema.tables
            WHERE table_schema = ? AND table_name = ?
            """,
            [schema, table],
        )
        or 0
    ) > 0


def describe_table(con: duckdb.DuckDBPyConnection, qualified_name: str) -> list[str]:
    return [row[0] for row in con.execute(f"DESCRIBE {qualified_name}").fetchall()]
