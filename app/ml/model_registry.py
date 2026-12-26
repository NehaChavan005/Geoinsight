"""Versioned saving, loading, and monitoring for GeoInsight ML models."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib

from app.config import BASE_DIR

MODEL_ROOT = BASE_DIR / "models"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_model(version: str, model_name: str, artifact, metadata: dict) -> dict:
    version_dir = MODEL_ROOT / version
    version_dir.mkdir(parents=True, exist_ok=True)
    model_path = version_dir / f"{model_name}.joblib"
    joblib.dump(artifact, model_path)
    metadata = {
        **metadata,
        "model_name": model_name,
        "model_version": version,
        "saved_at": utc_now(),
        "artifact": str(model_path),
    }
    metadata_path = version_dir / f"{model_name}.metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def load_model(version: str, model_name: str):
    model_path = MODEL_ROOT / version / f"{model_name}.joblib"
    if not model_path.is_file():
        raise FileNotFoundError(model_path)
    return joblib.load(model_path)


def load_metadata(version: str, model_name: str) -> dict | None:
    metadata_path = MODEL_ROOT / version / f"{model_name}.metadata.json"
    if not metadata_path.is_file():
        return None
    return json.loads(metadata_path.read_text(encoding="utf-8"))


def list_versions() -> list[str]:
    if not MODEL_ROOT.is_dir():
        return []
    return sorted(
        (path.name for path in MODEL_ROOT.iterdir() if path.is_dir()),
        reverse=True,
    )
