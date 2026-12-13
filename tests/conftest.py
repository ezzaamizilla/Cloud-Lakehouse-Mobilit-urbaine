"""Fixtures partagées : isolation complète des données et de la base DuckDB."""

from __future__ import annotations

import dataclasses
import shutil
from pathlib import Path

import pytest

from mobility import dashboard, ingest, silver, storage
from mobility.config import settings


@pytest.fixture
def project_settings(tmp_path: Path):
    """Settings pointant vers un répertoire temporaire (jamais data/ réel)."""
    data_dir = tmp_path / "data"
    test_settings = dataclasses.replace(
        settings,
        project_root=tmp_path,
        data_dir=data_dir,
        duckdb_path=data_dir / "mobility.duckdb",
        dashboard_path=data_dir / "dashboards" / "dashboard.html",
        storage_backend="local",
    )
    test_settings.ensure_dirs()
    source_zones = settings.sample_dir / "taxi_zone_lookup.csv"
    if source_zones.exists():
        shutil.copy2(source_zones, test_settings.sample_dir / "taxi_zone_lookup.csv")
    return test_settings


@pytest.fixture
def isolated_settings(monkeypatch, project_settings):
    """Monkeypatch des modules qui capturent ``settings`` à l'import."""
    monkeypatch.setattr(storage, "settings", project_settings)
    monkeypatch.setattr(ingest.sample, "settings", project_settings)
    monkeypatch.setattr(ingest.zones, "settings", project_settings)
    monkeypatch.setattr(silver, "settings", project_settings)
    monkeypatch.setattr(dashboard, "settings", project_settings)
    return project_settings
