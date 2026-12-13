"""Test d'intégration hors ligne : sample -> bronze -> silver -> qualité."""

from __future__ import annotations

from datetime import date

import pytest

from mobility import bronze, export, quality, silver
from mobility.config import settings as real_settings
from mobility.duckdb_utils import connect, table_exists
from mobility.ingest.sample import generate_sample
from mobility.storage import LocalStorage


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory):
    """Construit le pipeline complet une seule fois pour tous les tests du module."""
    # Ces tests ne peuvent pas utiliser la fixture monkeypatch au niveau module :
    # on isole donc les répertoires en construisant un Settings dédié.
    import dataclasses

    from mobility import ingest

    base = tmp_path_factory.mktemp("pipeline")
    data_dir = base / "data"
    test_settings = dataclasses.replace(
        real_settings,
        data_dir=data_dir,
        duckdb_path=data_dir / "mobility.duckdb",
        storage_backend="local",
    )
    test_settings.ensure_dirs()
    source_zones = real_settings.sample_dir / "taxi_zone_lookup.csv"
    if source_zones.exists():
        (test_settings.sample_dir).mkdir(parents=True, exist_ok=True)
        target = test_settings.sample_dir / "taxi_zone_lookup.csv"
        target.write_bytes(source_zones.read_bytes())

    import mobility.silver as silver_module
    import mobility.storage as storage_module

    original_sample_settings = ingest.sample.settings
    original_storage_settings = storage_module.settings
    original_silver_settings = silver_module.settings
    ingest.sample.settings = test_settings
    storage_module.settings = test_settings
    silver_module.settings = test_settings
    try:
        storage = LocalStorage(root=test_settings.lakehouse_dir)
        sample = generate_sample(
            rows=1_500,
            days=3,
            start=date(2024, 1, 1),
            seed=11,
            force=True,
            storage=storage,
        )
        con = connect(db_path=test_settings.duckdb_path)
        bronze_results = bronze.build_all(con, storage)
        summary = silver.run(con, co2_kg_per_km=0.192)
        yield {
            "con": con,
            "sample": sample,
            "bronze": bronze_results,
            "summary": summary,
            "storage": storage,
        }
        con.close()
    finally:
        ingest.sample.settings = original_sample_settings
        storage_module.settings = original_storage_settings
        silver_module.settings = original_silver_settings


def test_sample_publishes_three_sources(pipeline) -> None:
    sample = pipeline["sample"]
    assert sample["rows"] >= 1_500
    assert sample["zones"] == 265
    assert sample["weather_hours"] == 72
    assert len(pipeline["bronze"]) == 3


def test_silver_deduplicates_and_quarantines(pipeline) -> None:
    summary = pipeline["summary"]
    # 1 500 lignes générées + 0,5 % de doublons volontaires.
    assert summary["rows_total"] == 1_500
    assert summary["valid_trips"] + summary["quarantined_trips"] == 1_500
    assert 0 < summary["quarantined_trips"] < 60
    assert 0 < summary["quarantine_rate_pct"] < 2
    assert summary["weather_days"] == 3


def test_silver_enriches_zones_and_weather(pipeline) -> None:
    con = pipeline["con"]
    row = con.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE pickup_zone_id = 0) AS unknown_zones,
            COUNT(*) FILTER (WHERE weather_missing) AS missing_weather,
            COUNT(*) FILTER (WHERE co2_kg IS NULL OR co2_kg < 0) AS invalid_co2
        FROM silver.trips
        """
    ).fetchone()
    assert row[0] == 0
    assert row[1] == 0
    assert row[2] == 0


def test_quality_checks_pass_on_silver_only(pipeline) -> None:
    result = quality.run(pipeline["con"], include_gold=False)
    assert result["fail"] == 0
    assert result["pass"] >= 15


def test_quality_checks_skip_missing_gold(pipeline) -> None:
    con = pipeline["con"]
    assert not table_exists(con, "gold", "fact_trips")
    # Même sans Gold, les contrôles Silver restent exécutables.
    result = quality.latest(con)
    assert result
    assert all(check["status"] != "fail" for check in result)


def test_export_gold_partitioned(tmp_path) -> None:
    import duckdb

    con = duckdb.connect()
    con.execute("CREATE SCHEMA gold")
    con.execute("CREATE TABLE gold.fact_trips (trip_id BIGINT, trip_date DATE)")
    con.execute(
        "INSERT INTO gold.fact_trips VALUES "
        "(1, DATE '2024-01-05'), (2, DATE '2024-02-10')"
    )
    for table in export.GOLD_TABLES[1:]:
        con.execute(f"CREATE TABLE gold.{table} (id INTEGER)")
        con.execute(f"INSERT INTO gold.{table} VALUES (1)")

    destination = tmp_path / "exports"
    results = export.export_gold(con, destination=destination)
    con.close()

    assert results["fact_trips"]["rows"] == 2
    assert (destination / "fact_trips" / "year=2024" / "month=1").exists()
    assert (destination / "fact_trips" / "year=2024" / "month=2").exists()
    assert (destination / "dim_zone.parquet").is_file()
    assert (destination / "agg_co2.parquet").is_file()
    assert export.export_summary(results)["tables"] == 7
