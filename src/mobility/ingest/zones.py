"""Ingestion du référentiel des zones TLC (265 zones)."""

from __future__ import annotations

from ..config import settings
from ..logging_utils import get_logger
from ..storage import Storage, get_storage
from .common import count_csv_rows, http_download, publish_raw, zones_raw_key

LOGGER = get_logger(__name__)
SAMPLE_ZONES = settings.sample_dir / "taxi_zone_lookup.csv"


def ingest_zones(*, force: bool = False, storage: Storage | None = None) -> dict:
    """Télécharge le référentiel zones et le publie dans ``raw/``."""
    storage = storage or get_storage()
    settings.ensure_dirs()
    filename = "taxi_zone_lookup.csv"
    local_path = settings.downloads_dir / filename
    raw_key = zones_raw_key(filename)

    try:
        http_download(settings.zone_lookup_url, local_path, min_bytes=1024)
    except Exception as exc:  # réseau indisponible : le fichier de démo suffit
        if not SAMPLE_ZONES.exists():
            raise
        LOGGER.warning(
            "Téléchargement des zones impossible (%s), utilisation de l'échantillon local",
            exc,
        )
        local_path.write_bytes(SAMPLE_ZONES.read_bytes())

    rows = count_csv_rows(local_path)
    manifest = publish_raw(
        storage,
        local_path,
        raw_key,
        force=force,
        metadata={"source": "taxi_zones", "url": settings.zone_lookup_url, "rows": rows},
    )
    LOGGER.info("Zones prêtes : %s lignes", rows)
    return manifest
