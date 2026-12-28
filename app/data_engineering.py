"""Reusable raster ingestion catalog and background-job primitives."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from app.config import DATA_DIR
from app.processing.raster_metadata import inspect_raster, utc_now, validate_raster

CATALOG_DB = DATA_DIR / "dataset_catalog.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY,
    indicator TEXT NOT NULL,
    source TEXT NOT NULL,
    spatial_resolution_m REAL,
    temporal_start TEXT,
    temporal_end TEXT,
    acquisition_date TEXT,
    processing_date TEXT,
    methodology TEXT,
    units TEXT,
    path TEXT,
    sha256 TEXT,
    metadata_json TEXT,
    valid INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    dataset_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_datasets_indicator ON datasets(indicator);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON processing_jobs(status);
"""


def _connect() -> sqlite3.Connection:
    CATALOG_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(CATALOG_DB)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def sha256_file(path: str | Path) -> str | None:
    path = Path(path)
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def register_dataset(
    dataset_id: str,
    indicator: str,
    source: str,
    path: str | Path,
    *,
    spatial_resolution_m: float | None = None,
    temporal_start: str | None = None,
    temporal_end: str | None = None,
    acquisition_date: str | None = None,
    methodology: str | None = None,
    units: str | None = None,
    expected_crs: str = "EPSG:4326",
) -> dict:
    path = Path(path)
    validation = validate_raster(path, expected_crs=expected_crs)
    checksum = sha256_file(path)
    now = utc_now()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO datasets (
                id, indicator, source, spatial_resolution_m, temporal_start,
                temporal_end, acquisition_date, processing_date, methodology,
                units, path, sha256, metadata_json, valid, error, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                indicator=excluded.indicator, source=excluded.source,
                spatial_resolution_m=excluded.spatial_resolution_m,
                temporal_start=excluded.temporal_start,
                temporal_end=excluded.temporal_end,
                acquisition_date=excluded.acquisition_date,
                processing_date=excluded.processing_date,
                methodology=excluded.methodology, units=excluded.units,
                path=excluded.path, sha256=excluded.sha256,
                metadata_json=excluded.metadata_json, valid=excluded.valid,
                error=excluded.error, updated_at=excluded.updated_at
            """,
            (
                dataset_id,
                indicator,
                source,
                spatial_resolution_m,
                temporal_start,
                temporal_end,
                acquisition_date,
                now,
                methodology,
                units,
                str(path),
                checksum,
                json.dumps(validation),
                int(validation["valid"]),
                "; ".join(validation.get("issues", [])) or None,
                now,
                now,
            ),
        )
    return validation


def list_datasets(indicator: str | None = None) -> list[dict]:
    with _connect() as conn:
        if indicator:
            rows = conn.execute(
                "SELECT * FROM datasets WHERE indicator=? ORDER BY indicator, temporal_end",
                (indicator,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM datasets ORDER BY indicator, temporal_end"
            ).fetchall()
    return [dict(row) for row in rows]


def get_dataset(dataset_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return dict(row) if row else None


def enqueue_job(job_id: str, job_type: str, dataset_id: str | None = None) -> dict:
    now = utc_now()
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO processing_jobs "
            "(id, job_type, status, dataset_id, attempts, message, created_at, updated_at) "
            "VALUES (?, ?, 'queued', ?, 0, NULL, ?, ?)",
            (job_id, job_type, dataset_id, now, now),
        )
    return {"id": job_id, "job_type": job_type, "status": "queued"}


def get_job(job_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM processing_jobs WHERE id=?", (job_id,)
        ).fetchone()
    return dict(row) if row else None


def list_jobs(limit: int = 100) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM processing_jobs "
            "ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def run_job(job_id: str, work) -> dict:
    """Execute a registered background work function with retry status updates."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM processing_jobs WHERE id=?", (job_id,)
        ).fetchone()
        if row is None:
            raise KeyError(job_id)
        attempts = int(row["attempts"]) + 1
        conn.execute(
            "UPDATE processing_jobs SET status='running', attempts=?, updated_at=? "
            "WHERE id=?",
            (attempts, utc_now(), job_id),
        )
    try:
        result = work()
        with _connect() as conn:
            conn.execute(
                "UPDATE processing_jobs SET status='completed', message=?, updated_at=? "
                "WHERE id=?",
                (json.dumps(result), utc_now(), job_id),
            )
        return {"id": job_id, "status": "completed", "result": result}
    except Exception as exc:
        with _connect() as conn:
            conn.execute(
                "UPDATE processing_jobs SET status='failed', message=?, updated_at=? "
                "WHERE id=?",
                (str(exc), utc_now(), job_id),
            )
        raise


def create_cog(
    source_path: str | Path,
    output_path: str | Path,
    *,
    overview_levels: tuple[int, ...] = (2, 4, 8, 16),
) -> dict:
    """Create a Cloud Optimized GeoTIFF using Rasterio.

    This is an offline/background operation. It is intentionally not called
    from normal API request handlers.
    """
    source_path = Path(source_path)
    output_path = Path(output_path)
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.shutil import copy
    except ImportError as exc:
        raise RuntimeError("Rasterio is required for COG generation.") from exc

    copy(
        str(source_path),
        str(output_path),
        driver="GTiff",
        tiled=True,
        blockxsize=512,
        blockysize=512,
        compress="DEFLATE",
        predictor=2,
    )
    with rasterio.open(output_path, "r+") as destination:
        destination.build_overviews(list(overview_levels), Resampling.average)
        destination.update_tags(ns="rio_overview", resampling="average")
    return inspect_raster(output_path)
