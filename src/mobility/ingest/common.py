"""Briques communes d'ingestion : téléchargement, checksum, manifeste.

Principes :
- clé de stockage déterministe -> rejouer une ingestion ne crée pas de doublon ;
- SHA256 -> détecter un fichier corrompu ou différent ;
- manifeste JSON -> audit et reprise.
"""

from __future__ import annotations

import csv
import hashlib
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

from ..logging_utils import get_logger
from ..storage import Storage

LOGGER = get_logger(__name__)
CHUNK_SIZE = 8 * 1024 * 1024


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def http_download(
    url: str,
    destination: Path,
    *,
    retries: int = 3,
    timeout: int = 120,
    min_bytes: int = 1,
) -> Path:
    """Télécharge en streaming, avec retries et fichier temporaire.

    Le fichier final n'est créé qu'après un téléchargement complet : un échec
    réseau ne laisse jamais un Parquet tronqué dans le lakehouse.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")

    for attempt in range(1, retries + 1):
        try:
            with requests.get(url, stream=True, timeout=timeout) as response:
                if response.status_code == 404:
                    raise FileNotFoundError(f"Ressource introuvable (404) : {url}")
                response.raise_for_status()
                with temporary.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                        if chunk:
                            handle.write(chunk)
            size = temporary.stat().st_size
            if size < min_bytes:
                raise ValueError(f"Téléchargement incomplet ({size} octets) : {url}")
            temporary.replace(destination)
            return destination
        except (requests.RequestException, ValueError) as exc:
            temporary.unlink(missing_ok=True)
            if attempt == retries or isinstance(exc, FileNotFoundError):
                raise
            wait = 2**attempt
            LOGGER.warning("Téléchargement échoué (%s), nouvel essai dans %ss", exc, wait)
            time.sleep(wait)
    return destination


def http_get_json(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    retries: int = 3,
) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = requests.get(url, params=params, timeout=60)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt == retries:
                break
            wait = 2**attempt
            LOGGER.warning("API météo indisponible (%s), nouvel essai dans %ss", exc, wait)
            time.sleep(wait)
    raise RuntimeError(f"API inaccessible après {retries} tentatives : {last_error}")


def count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return max(sum(1 for _ in csv.reader(handle)) - 1, 0)


def count_parquet_rows(path: Path) -> int:
    import pyarrow.parquet as pq

    return pq.ParquetFile(path).metadata.num_rows


def manifest_key(raw_key: str) -> str:
    parent = raw_key.rsplit("/", 1)[0]
    return f"{parent}/_manifest.json"


def publish_raw(
    storage: Storage,
    local_path: Path,
    raw_key: str,
    *,
    metadata: dict[str, Any],
    force: bool = False,
    content_sha256: str | None = None,
) -> dict[str, Any]:
    """Publie un fichier dans raw/ + manifeste, de façon idempotente.

    ``content_sha256`` permet de comparer un contenu stable (par exemple les
    séries météo) alors que le fichier contient des métadonnées volatiles
    (timestamp de requête, temps de génération de l'API).
    """
    checksum = sha256_file(local_path)
    comparison_checksum = content_sha256 or checksum
    size = local_path.stat().st_size
    manifest_file = manifest_key(raw_key)

    if not force and storage.exists(raw_key) and storage.exists(manifest_file):
        previous = storage.read_json(manifest_file)
        previous_checksum = previous.get("content_sha256", previous.get("sha256"))
        if previous_checksum == comparison_checksum:
            LOGGER.info("Déjà ingéré (checksum identique), rien à faire : %s", raw_key)
            previous["status"] = "skipped"
            return previous
        LOGGER.info("Fichier différent détecté, remplacement : %s", raw_key)

    storage.put_file(local_path, raw_key)
    manifest = {
        **metadata,
        "file": raw_key.rsplit("/", 1)[-1],
        "storage_key": raw_key,
        "sha256": checksum,
        "bytes": size,
        "ingested_at": utc_now_iso(),
        "status": "success",
    }
    if content_sha256:
        manifest["content_sha256"] = content_sha256
    storage.put_json(manifest_file, manifest)
    LOGGER.info("Ingéré : %s (%s octets, sha256=%s…)", raw_key, f"{size:,}", checksum[:12])
    return manifest


def tlc_raw_key(dataset: str, year: int, month: int, filename: str) -> str:
    return (
        f"raw/source=tlc/dataset={dataset}/year={year}/month={month:02d}/{filename}"
    )


def zones_raw_key(filename: str = "taxi_zone_lookup.csv") -> str:
    return f"raw/source=taxi_zones/{filename}"


def weather_raw_key(year: int, month: int, filename: str) -> str:
    return f"raw/source=weather/year={year}/month={month:02d}/{filename}"
