"""Configuration centrale du projet.

Tout est piloté par des variables d'environnement (voir `.env.example`) :
- en local : stockage fichiers + DuckDB, coût 0 $ ;
- en cloud : S3 / stockage compatible + Athena, même code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _resolve(path_value: str, default: str) -> Path:
    path = Path(path_value or default)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


@dataclass(frozen=True)
class Settings:
    """Paramètres immuables, chargés une seule fois au démarrage."""

    project_root: Path
    data_dir: Path
    duckdb_path: Path
    storage_backend: str
    s3_endpoint: str | None
    s3_access_key: str | None
    s3_secret_key: str | None
    s3_bucket: str
    s3_region: str
    s3_use_path_style: bool
    tlc_base_url: str
    zone_lookup_url: str
    open_meteo_url: str
    weather_city: str
    weather_latitude: float
    weather_longitude: float
    weather_timezone: str
    dbt_target: str
    co2_kg_per_km: float
    dashboard_path: Path

    @classmethod
    def from_env(cls) -> Settings:
        data_dir = _resolve(os.getenv("DATA_DIR", "./data"), "./data")
        duckdb_path = _resolve(
            os.getenv("DUCKDB_PATH", "./data/mobility.duckdb"), "./data/mobility.duckdb"
        )
        return cls(
            project_root=PROJECT_ROOT,
            data_dir=data_dir,
            duckdb_path=duckdb_path,
            storage_backend=os.getenv("STORAGE_BACKEND", "local").strip().lower(),
            s3_endpoint=os.getenv("S3_ENDPOINT") or None,
            s3_access_key=os.getenv("S3_ACCESS_KEY") or None,
            s3_secret_key=os.getenv("S3_SECRET_KEY") or None,
            s3_bucket=os.getenv("S3_BUCKET", "mobility-lakehouse"),
            s3_region=os.getenv("S3_REGION", "us-east-1"),
            s3_use_path_style=_as_bool(os.getenv("S3_USE_PATH_STYLE"), True),
            tlc_base_url=os.getenv(
                "TLC_BASE_URL", "https://d37ci6vzurychx.cloudfront.net/trip-data"
            ).rstrip("/"),
            zone_lookup_url=os.getenv(
                "ZONE_LOOKUP_URL", "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
            ),
            open_meteo_url=os.getenv(
                "OPEN_METEO_URL", "https://archive-api.open-meteo.com/v1/archive"
            ),
            weather_city=os.getenv("WEATHER_CITY", "new_york").strip().lower().replace(" ", "_"),
            weather_latitude=float(os.getenv("WEATHER_LATITUDE", "40.7128")),
            weather_longitude=float(os.getenv("WEATHER_LONGITUDE", "-74.0060")),
            weather_timezone=os.getenv("WEATHER_TIMEZONE", "America/New_York"),
            dbt_target=os.getenv("DBT_TARGET", "local"),
            co2_kg_per_km=float(os.getenv("CO2_KG_PER_KM", "0.192")),
            dashboard_path=_resolve(
                os.getenv("DASHBOARD_PATH", "./dashboards/mobility_dashboard.html"),
                "./dashboards/mobility_dashboard.html",
            ),
        )

    @property
    def lakehouse_dir(self) -> Path:
        return self.data_dir / "lakehouse"

    @property
    def sample_dir(self) -> Path:
        return self.data_dir / "sample"

    @property
    def downloads_dir(self) -> Path:
        return self.data_dir / "downloads"

    def ensure_dirs(self) -> None:
        """Crée les répertoires de travail locaux (idempotent)."""
        for path in (
            self.data_dir,
            self.lakehouse_dir,
            self.downloads_dir,
            self.sample_dir,
            self.data_dir / "logs",
            self.dashboard_path.parent,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings.from_env()
