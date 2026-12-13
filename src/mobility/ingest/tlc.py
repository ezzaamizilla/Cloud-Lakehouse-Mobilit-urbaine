"""Ingestion des fichiers NYC TLC (yellow / green taxi)."""

from __future__ import annotations

from pathlib import Path

from ..config import settings
from ..logging_utils import get_logger
from ..storage import Storage, get_storage
from .common import (
    count_parquet_rows,
    http_download,
    publish_raw,
    sha256_file,
    tlc_raw_key,
)

LOGGER = get_logger(__name__)
SUPPORTED_DATASETS = {"yellow", "green"}


def tlc_url(dataset: str, year: int, month: int) -> str:
    if dataset not in SUPPORTED_DATASETS:
        raise ValueError(f"Dataset TLC inconnu : {dataset!r} (attendu : yellow ou green)")
    if not 1 <= month <= 12:
        raise ValueError(f"Mois invalide : {month}")
    if year < 2019:
        raise ValueError("Seuls les fichiers Parquet (2019+) sont pris en charge.")
    return f"{settings.tlc_base_url}/{dataset}_tripdata_{year}-{month:02d}.parquet"


def ingest_tlc(
    year: int,
    month: int,
    *,
    dataset: str = "yellow",
    force: bool = False,
    storage: Storage | None = None,
) -> dict:
    """Télécharge un mois TLC et le publie dans ``raw/`` avec manifeste."""
    storage = storage or get_storage()
    settings.ensure_dirs()
    url = tlc_url(dataset, year, month)
    filename = f"{dataset}_tripdata_{year}-{month:02d}.parquet"
    local_path = settings.downloads_dir / filename
    raw_key = tlc_raw_key(dataset, year, month, filename)

    LOGGER.info("TLC %s %04d-%02d : %s", dataset, year, month, url)
    http_download(url, local_path, min_bytes=1024)
    rows = count_parquet_rows(local_path)
    manifest = publish_raw(
        storage,
        local_path,
        raw_key,
        force=force,
        metadata={
            "source": "tlc",
            "dataset": dataset,
            "year": year,
            "month": month,
            "url": url,
            "rows": rows,
        },
    )
    LOGGER.info("TLC prêt : %s lignes", f"{rows:,}")
    return manifest


def local_file_for(year: int, month: int, dataset: str = "yellow") -> Path:
    return settings.downloads_dir / f"{dataset}_tripdata_{year}-{month:02d}.parquet"


__all__ = ["ingest_tlc", "local_file_for", "sha256_file", "tlc_url"]
