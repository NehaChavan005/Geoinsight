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


def promote_or_rollback(version: str) -> dict:
    metadata = load_metadata(version, "rainfall_model")
    if metadata is None:
        raise FileNotFoundError(version)
    promotion_path = MODEL_ROOT / "active-version.txt"
    promotion_path.write_text(version, encoding="utf-8")
    return {"active_version": version, "promoted": True}


def get_active_version() -> str | None:
    promotion_path = MODEL_ROOT / "active-version.txt"
    if promotion_path.is_file():
        return promotion_path.read_text(encoding="utf-8").strip()
    versions = list_versions()
    return versions[0] if versions else None


def log_prediction(version: str, district: str, prediction: float, observed: float | None = None) -> dict:
    log_path = MODEL_ROOT / "prediction-log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "version": version,
        "district": district,
        "prediction": prediction,
        "observed": observed,
        "logged_at": utc_now(),
    }
    with log_path.open("a", encoding="utf-8") as handle:
        import json
        handle.write(json.dumps(record) + "\n")
    return record
