"""Tests du stockage local, des checksums et de l'idempotence des manifestes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from mobility.ingest.common import manifest_key, publish_raw, sha256_file
from mobility.storage import LocalStorage


def test_local_storage_roundtrip(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path / "lakehouse")
    source = tmp_path / "payload.csv"
    source.write_text("a,b\n1,2\n", encoding="utf-8")

    uri = storage.put_file(source, "raw/source=test/payload.csv")

    assert Path(uri).is_file()
    assert storage.exists("raw/source=test/payload.csv")
    assert storage.list_keys("raw/") == ["raw/source=test/payload.csv"]


def test_local_storage_blocks_traversal(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path / "lakehouse")
    with pytest.raises(ValueError):
        storage.put_bytes("../escape.txt", b"nope")


def test_sha256_file_is_deterministic(tmp_path: Path) -> None:
    payload = tmp_path / "data.bin"
    payload.write_bytes(b"mobility" * 1000)
    expected = hashlib.sha256(b"mobility" * 1000).hexdigest()

    assert sha256_file(payload) == expected
    assert sha256_file(payload) == expected


def test_publish_raw_is_idempotent(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path / "lakehouse")
    source = tmp_path / "zones.csv"
    source.write_text("LocationID,Borough\n1,EWR\n", encoding="utf-8")
    key = "raw/source=taxi_zones/taxi_zone_lookup.csv"

    first = publish_raw(storage, source, key, metadata={"source": "test"})
    second = publish_raw(storage, source, key, metadata={"source": "test"})

    assert first["status"] == "success"
    assert second["status"] == "skipped"
    assert first["sha256"] == second["sha256"]
    manifest = storage.read_json(manifest_key(key))
    assert manifest["file"] == "taxi_zone_lookup.csv"
    assert manifest["bytes"] == source.stat().st_size
    assert storage.list_keys("raw/source=taxi_zones/") == [
        "raw/source=taxi_zones/_manifest.json",
        key,
    ]


def test_publish_raw_replaces_changed_file(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path / "lakehouse")
    source = tmp_path / "weather.json"
    key = "raw/source=weather/year=2024/month=01/weather_2024-01.json"

    source.write_text(json.dumps({"hourly": {"time": []}}), encoding="utf-8")
    first = publish_raw(storage, source, key, metadata={"source": "test"})

    source.write_text(json.dumps({"hourly": {"time": ["2024-01-01T00:00"]}}), encoding="utf-8")
    second = publish_raw(storage, source, key, metadata={"source": "test"})

    assert first["sha256"] != second["sha256"]
    assert second["status"] == "success"
