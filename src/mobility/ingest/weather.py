"""Ingestion météo horaire via Open-Meteo (gratuit, sans clé)."""

from __future__ import annotations

import calendar
import hashlib
import json
from datetime import date

from ..config import settings
from ..logging_utils import get_logger
from ..storage import Storage, get_storage
from .common import http_get_json, publish_raw, utc_now_iso, weather_raw_key

LOGGER = get_logger(__name__)
HOURLY_VARIABLES = [
    "temperature_2m",
    "precipitation",
    "snowfall",
    "wind_speed_10m",
    "weather_code",
]


def month_bounds(year: int, month: int) -> tuple[date, date]:
    if not 1 <= month <= 12:
        raise ValueError(f"Mois invalide : {month}")
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def ingest_weather(
    year: int,
    month: int,
    *,
    force: bool = False,
    storage: Storage | None = None,
) -> dict:
    """Récupère la météo horaire d'un mois et la publie dans ``raw/``."""
    storage = storage or get_storage()
    settings.ensure_dirs()
    start, end = month_bounds(year, month)
    params = {
        "latitude": settings.weather_latitude,
        "longitude": settings.weather_longitude,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(HOURLY_VARIABLES),
        "timezone": settings.weather_timezone,
    }
    LOGGER.info("Météo Open-Meteo %s -> %s (%s)", start, end, settings.weather_city)
    payload = http_get_json(settings.open_meteo_url, params=params)

    hourly = payload.get("hourly", {})
    if not hourly.get("time"):
        raise RuntimeError("Réponse Open-Meteo invalide : aucune série horaire.")
    for variable in HOURLY_VARIABLES:
        if variable not in hourly:
            raise RuntimeError(f"Variable météo absente de la réponse : {variable}")

    # Les champs `generationtime_ms` et `requested_at` changent à chaque appel :
    # on calcule donc l'empreinte sur les seules données météo stables.
    content_sha256 = hashlib.sha256(
        json.dumps(
            {
                "city": settings.weather_city,
                "latitude": settings.weather_latitude,
                "longitude": settings.weather_longitude,
                "timezone": settings.weather_timezone,
                "hourly_units": payload.get("hourly_units", {}),
                "hourly": hourly,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    filename = f"weather_{year}-{month:02d}.json"
    local_path = settings.downloads_dir / filename
    local_path.write_text(
        json.dumps(
            {
                **payload,
                "_metadata": {
                    "city": settings.weather_city,
                    "requested_at": utc_now_iso(),
                    "source": "open-meteo",
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    raw_key = weather_raw_key(year, month, filename)
    manifest = publish_raw(
        storage,
        local_path,
        raw_key,
        force=force,
        content_sha256=content_sha256,
        metadata={
            "source": "weather",
            "city": settings.weather_city,
            "year": year,
            "month": month,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "rows": len(hourly["time"]),
            "url": settings.open_meteo_url,
        },
    )
    LOGGER.info("Météo prête : %s heures", f"{len(hourly['time']):,}")
    return manifest
