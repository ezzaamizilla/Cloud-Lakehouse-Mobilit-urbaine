"""Tests hors ligne de l'ingestion météo : contenu stable et idempotence."""

from __future__ import annotations

from typing import Any

from mobility.ingest import weather
from mobility.ingest.common import sha256_file
from mobility.storage import LocalStorage


def _payload() -> dict[str, Any]:
    return {
        "latitude": 40.7128,
        "longitude": -74.006,
        "timezone": "America/New_York",
        "generationtime_ms": 0.123,
        "hourly_units": {
            "time": "iso8601",
            "temperature_2m": "°C",
            "precipitation": "mm",
            "snowfall": "cm",
            "wind_speed_10m": "km/h",
            "weather_code": "wmo code",
        },
        "hourly": {
            "time": ["2024-01-01T00:00", "2024-01-01T01:00"],
            "temperature_2m": [5.0, 5.5],
            "precipitation": [0.0, 0.2],
            "snowfall": [0.0, 0.1],
            "wind_speed_10m": [10.0, 12.0],
            "weather_code": [0, 61],
        },
    }


def test_ingest_weather_is_idempotent(project_settings, monkeypatch) -> None:
    monkeypatch.setattr(weather, "settings", project_settings)
    calls = {"count": 0}

    def fake_get_json(*_args, **_kwargs):
        calls["count"] += 1
        payload = _payload()
        # Champ volatil : il ne doit pas casser la comparaison de contenu.
        payload["generationtime_ms"] = calls["count"] / 1000
        return payload

    monkeypatch.setattr(weather, "http_get_json", fake_get_json)
    storage = LocalStorage(root=project_settings.lakehouse_dir)

    first = weather.ingest_weather(2024, 1, storage=storage)
    second = weather.ingest_weather(2024, 1, storage=storage)

    assert first["status"] == "success"
    assert second["status"] == "skipped"
    assert first["content_sha256"] == second["content_sha256"]
    assert first["sha256"] == second["sha256"]

    raw_key = "raw/source=weather/year=2024/month=01/weather_2024-01.json"
    assert sha256_file(storage.path_for(raw_key)) == first["sha256"]

    manifest = storage.read_json("raw/source=weather/year=2024/month=01/_manifest.json")
    assert manifest["content_sha256"] == first["content_sha256"]
    assert manifest["status"] == "success"
