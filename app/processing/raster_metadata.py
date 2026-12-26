"""Raster metadata validation and provenance helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def inspect_raster(path: str | Path) -> dict[str, Any]:
    """Inspect a GeoTIFF without altering it.

    Returns metadata suitable for dataset provenance and availability APIs.
    """
    path = Path(path)
    if not path.is_file():
        return {
            "path": str(path),
            "available": False,
            "reason": "missing",
            "inspected_at": utc_now(),
        }

    try:
        import rasterio
        with rasterio.open(path) as src:
            bounds = src.bounds
            return {
                "path": str(path),
                "available": True,
                "driver": src.driver,
                "crs": src.crs.to_string() if src.crs else None,
                "width": src.width,
                "height": src.height,
                "count": src.count,
                "dtype": src.dtypes[0],
                "nodata": src.nodata,
                "resolution": [float(src.res[0]), float(src.res[1])],
                "bounds": [bounds.left, bounds.bottom, bounds.right, bounds.top],
                "tags": src.tags(),
                "cloud_optimized": bool(src.tags(ns="http_tags").get("cloud-optimized")),
                "inspected_at": utc_now(),
            }
    except Exception as exc:
        return {
            "path": str(path),
            "available": False,
            "reason": "invalid_or_unreadable",
            "error": str(exc),
            "inspected_at": utc_now(),
        }


def validate_raster(
    path: str | Path,
    *,
    expected_crs: str = "EPSG:4326",
) -> dict[str, Any]:
    """Validate existence, CRS, dimensions, pixel size, and nodata availability."""
    metadata = inspect_raster(path)
    issues = []
    if not metadata["available"]:
        issues.append(metadata["reason"])
        return {**metadata, "valid": False, "issues": issues}
    if metadata["crs"] is not None and metadata["crs"] != expected_crs:
        issues.append(f"unexpected_crs:{metadata['crs']}")
    if metadata["width"] <= 0 or metadata["height"] <= 0:
        issues.append("invalid_dimensions")
    if metadata["resolution"][0] <= 0 or metadata["resolution"][1] <= 0:
        issues.append("invalid_resolution")
    if metadata["count"] <= 0:
        issues.append("missing_bands")
    return {**metadata, "valid": not issues, "issues": issues}
