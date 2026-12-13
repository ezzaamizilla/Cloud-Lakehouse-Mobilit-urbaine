"""Abstraction de stockage : local par défaut, S3/SeaweedFS en option.

Le même code d'ingestion fonctionne dans les deux modes :

    STORAGE_BACKEND=local   -> fichiers sous ./data/lakehouse/
    STORAGE_BACKEND=s3      -> bucket S3, SeaweedFS ou MinIO (API compatible)

Les traitements DuckDB reçoivent des URI : un chemin absolu en local, une URI
``s3://`` en cloud. C'est ce qui rend le passage local -> AWS possible sans
réécrire les jobs.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Protocol

from .config import settings


class Storage(Protocol):
    """Contrat minimal utilisé par l'ingestion et les traitements."""

    def put_file(self, local_path: Path, key: str) -> str: ...

    def put_bytes(self, key: str, payload: bytes) -> str: ...

    def put_json(self, key: str, payload: dict[str, Any]) -> str: ...

    def read_json(self, key: str) -> dict[str, Any]: ...

    def exists(self, key: str) -> bool: ...

    def list_keys(self, prefix: str = "") -> list[str]: ...

    def to_uri(self, key: str) -> str: ...

    def prepare_for_write(self, key: str) -> None: ...


def _normalise_key(key: str) -> str:
    return key.replace("\\", "/").lstrip("/")


class LocalStorage:
    """Stockage fichiers, sans dépendance ni coût."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or settings.lakehouse_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        key = _normalise_key(key)
        target = (self.root / key).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError(f"Clé invalide (hors racine) : {key}")
        return target

    def put_file(self, local_path: Path, key: str) -> str:
        destination = self._path(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_path, destination)
        return str(destination)

    def put_bytes(self, key: str, payload: bytes) -> str:
        destination = self._path(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return str(destination)

    def put_json(self, key: str, payload: dict[str, Any]) -> str:
        body = json.dumps(payload, indent=2, ensure_ascii=False, default=str)
        return self.put_bytes(key, body.encode("utf-8"))

    def read_json(self, key: str) -> dict[str, Any]:
        return json.loads(self._path(key).read_text(encoding="utf-8"))

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def list_keys(self, prefix: str = "") -> list[str]:
        base = self._path(prefix) if prefix else self.root
        if base.is_file():
            candidates = [base]
        elif base.is_dir():
            candidates = [path for path in base.rglob("*") if path.is_file()]
        else:
            return []
        return sorted(path.relative_to(self.root).as_posix() for path in candidates)

    def to_uri(self, key: str) -> str:
        return self._path(key).as_posix()

    def prepare_for_write(self, key: str) -> None:
        self._path(key).parent.mkdir(parents=True, exist_ok=True)

    def path_for(self, key: str) -> Path:
        return self._path(key)


class S3Storage:
    """Stockage S3, SeaweedFS ou MinIO (API compatible)."""

    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        if not settings.s3_access_key or not settings.s3_secret_key:
            raise RuntimeError(
                "S3_ACCESS_KEY / S3_SECRET_KEY manquants. "
                "Copiez .env.example vers .env et renseignez les identifiants locaux."
            )
        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path" if settings.s3_use_path_style else "auto"},
            ),
        )

    def put_file(self, local_path: Path, key: str) -> str:
        key = _normalise_key(key)
        self.client.upload_file(str(local_path), self.bucket, key)
        return self.to_uri(key)

    def put_bytes(self, key: str, payload: bytes) -> str:
        key = _normalise_key(key)
        self.client.put_object(Bucket=self.bucket, Key=key, Body=payload)
        return self.to_uri(key)

    def put_json(self, key: str, payload: dict[str, Any]) -> str:
        body = json.dumps(payload, indent=2, ensure_ascii=False, default=str)
        return self.put_bytes(key, body.encode("utf-8"))

    def read_json(self, key: str) -> dict[str, Any]:
        response = self.client.get_object(Bucket=self.bucket, Key=_normalise_key(key))
        return json.loads(response["Body"].read().decode("utf-8"))

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=_normalise_key(key))
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise

    def list_keys(self, prefix: str = "") -> list[str]:
        prefix = _normalise_key(prefix)
        paginator = self.client.get_paginator("list_objects_v2")
        keys: list[str] = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(item["Key"] for item in page.get("Contents", []))
        return sorted(keys)

    def to_uri(self, key: str) -> str:
        return f"s3://{self.bucket}/{_normalise_key(key)}"

    def prepare_for_write(self, key: str) -> None:
        return None


def get_storage() -> Storage:
    """Retourne le backend configuré (local par défaut)."""
    if settings.storage_backend == "s3":
        return S3Storage()
    if settings.storage_backend == "local":
        return LocalStorage()
    raise ValueError(
        f"STORAGE_BACKEND inconnu : {settings.storage_backend!r}. Utilisez 'local' ou 's3'."
    )
