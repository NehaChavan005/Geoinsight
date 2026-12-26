"""Environmental data engineering, availability, provenance, and comparison APIs."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.config import CHIRPS_DISTRICT_RASTER, JRC_DISTRICT_RASTER
from app.data_engineering import list_datasets, get_dataset, register_dataset
from app.processing.raster_metadata import inspect_raster
from app.processing.rainfall import calculate_rainfall_anomaly, calculate_rainfall_period
from app.processing.water import calculate_water_change
from app.services.boundary_service import get_district_boundary
from app.admin.region_store import resolve_district

router = APIRouter(prefix="/api/v1/environmental", tags=["Environmental Intelligence"])


@router.get("/datasets")
def datasets(indicator: str | None = Query(default=None)):
    return {"items": list_datasets(indicator), "total": len(list_datasets(indicator))}


@router.get("/datasets/{dataset_id}")
def dataset_detail(dataset_id: str):
    dataset = get_dataset(dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail={"code": "DATASET_NOT_FOUND", "message": f"Unknown dataset: {dataset_id}"})
    return dataset


@router.get("/availability")
def availability(district: str = Query(...), month: str = Query(...)):
    district_record = resolve_district(district)
    if district_record is None:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district: {district}"})
    from app.processing.raster_metadata import validate_raster
    rainfall_validation = validate_raster(CHIRPS_DISTRICT_RASTER)
    water_validation = validate_raster(JRC_DISTRICT_RASTER)
    return {
        "district": district_record["id"],
        "month": month,
        "geographical_coverage": True,
        "indicators": {
            "ndvi": {
                "available": False,
                "reason": "not_acquired" if district_record["state_id"] != "IN-AS" else "district_raster_required",
                "source": "Sentinel-2",
                "temporal_coverage": "monthly composite; varies by acquisition",
            },
            "rainfall": {
                "available": rainfall_validation["valid"],
                "reason": None if rainfall_validation["valid"] else "; ".join(rainfall_validation["issues"]),
                "source": "CHIRPS",
                "temporal_coverage": "June 2026 district sample",
            },
            "surface_water": {
                "available": water_validation["valid"],
                "reason": None if water_validation["valid"] else "; ".join(water_validation["issues"]),
                "source": "JRC Global Surface Water v1.4",
                "temporal_coverage": "1984-2021 historical occurrence",
            },
            "land_surface_temperature": {
                "available": False,
                "reason": "not_acquired",
                "source": "Planned: MODIS MOD11A2 or Landsat Collection 2",
                "temporal_coverage": "not established",
            },
            "land_use_land_cover": {
                "available": False,
                "reason": "not_acquired",
                "source": "Planned: ESA WorldCover / India-licensed equivalent",
                "temporal_coverage": "not established",
            },
            "vegetation_loss": {
                "available": False,
                "reason": "requires two valid Sentinel-2 periods",
                "source": "Sentinel-2",
                "temporal_coverage": "not established",
            },
            "rainfall_anomaly": {
                "available": False,
                "reason": "requires real climatology data",
                "source": "Planned: CHIRPS climatology",
                "temporal_coverage": "not established",
            },
            "air_quality": {
                "available": False,
                "reason": "not_acquired",
                "source": "Planned: CPCB/open monitoring and Sentinel-5P",
                "temporal_coverage": "varies by licensed source",
            },
        },
    }


@router.get("/raster-metadata")
def raster_metadata(path: str = Query(...)):
    allowed_roots = (
        Path("data").resolve(),
        Path(__file__).resolve().parents[2] / "data",
    )
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = (Path(__file__).resolve().parents[2] / candidate).resolve()
    if not any(str(candidate).startswith(str(root.resolve())) for root in allowed_roots):
        raise HTTPException(status_code=400, detail={"code": "INVALID_RASTER_PATH", "message": "Path must be inside data/"})
    return inspect_raster(candidate)


@router.get("/historical/water")
def water_history(
    district: str = Query(...),
    baseline: str = Query(...),
    comparison: str = Query(...),
    threshold: float = Query(default=50.0, ge=0.0, le=100.0),
):
    district_record = resolve_district(district)
    if district_record is None:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district: {district}"})
    try:
        return calculate_water_change(baseline, comparison, _boundary_path(district_record), threshold)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail={"code": "DATA_NOT_FOUND", "message": str(exc)})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "PROCESSING_ERROR", "message": str(exc)})


@router.get("/historical/rainfall-anomaly")
def rainfall_anomaly(
    current_mm: float | None = Query(default=None),
    climatology_mm: float | None = Query(default=None),
):
    return calculate_rainfall_anomaly(current_mm, climatology_mm)


@router.get("/statistics/rainfall-period")
def rainfall_period(
    district: str = Query(...),
    month: str = Query(...),
    paths: str = Query(..., description="Comma-separated GeoTIFF paths; each must represent one valid month"),
):
    """Compute a period total from real monthly CHIRPS rasters.

    No climatology or period statistics are inferred when paths are missing.
    """
    district_record = resolve_district(district)
    if district_record is None:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district: {district}"})
    rainfall_paths = [item.strip() for item in paths.split(",") if item.strip()]
    if not rainfall_paths:
        raise HTTPException(status_code=422, detail={"code": "INVALID_RASTER_PATHS", "message": "At least one raster path is required"})
    try:
        return calculate_rainfall_period(rainfall_paths, _boundary_path(district_record), month)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail={"code": "DATA_NOT_FOUND", "message": str(exc)})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "PROCESSING_ERROR", "message": str(exc)})


def _boundary_path(district_record: dict) -> str:
    if district_record["state_name"] == "Assam" and district_record["name"] == "Kamrup":
        return str(Path(__file__).resolve().parents[2] / "data" / "boundaries" / "kamrup.geojson")
    return str(Path(__file__).resolve().parents[2] / "data" / "boundaries" / "assam" / f"{district_record['name'].replace(' ', '_')}.geojson")
