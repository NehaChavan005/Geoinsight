"""Machine-learning APIs for GeoInsight environmental intelligence."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.ml.model_registry import list_versions, load_metadata, load_model
from app.ml.training import predict_rainfall, train_models

router = APIRouter(prefix="/api/v1/ml", tags=["Machine Learning"])


@router.get("/status")
def ml_status():
    versions = list_versions()
    latest = versions[0] if versions else None
    return {
        "trained": latest is not None,
        "latest_version": latest,
        "available_versions": versions,
        "supported_models": {
            "isolation_forest": "Cross-sectional anomaly detection",
            "statistical_anomaly": "Robust median/MAD z-score",
            "rainfall_association": "Random Forest cross-sectional regression",
        },
        "forecast_available": False,
        "reason": "The current data is a one-period cross-sectional district snapshot, not a time series.",
    }


@router.post("/train")
def train():
    try:
        return train_models()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "ML_TRAINING_ERROR", "message": str(exc)},
        )


@router.get("/anomalies")
def anomalies(
    version: str | None = Query(default=None),
):
    versions = list_versions()
    selected = version or (versions[0] if versions else None)
    if selected is None:
        raise HTTPException(status_code=503, detail={"code": "MODEL_NOT_TRAINED", "message": "Train a model first."})
    metadata = load_metadata(selected, "isolation_forest")
    if metadata is None:
        raise HTTPException(status_code=404, detail={"code": "MODEL_NOT_FOUND", "message": f"Unknown model version: {selected}"})
    artifact = load_model(selected, "isolation_forest")
    rows = artifact["anomalies"]
    metadata = metadata or {}
    return {
        "model_version": selected,
        "observation_period": "2026-06",
        "anomalies": [row for row in rows if row["alert"]],
        "all_districts": rows,
        "limitations": metadata.get("limitations", []),
    }


@router.get("/models/rainfall")
def rainfall_model(version: str | None = Query(default=None)):
    versions = list_versions()
    selected = version or (versions[0] if versions else None)
    if selected is None:
        raise HTTPException(status_code=503, detail={"code": "MODEL_NOT_TRAINED", "message": "Train a model first."})
    metadata = load_metadata(selected, "rainfall_model")
    if metadata is None:
        raise HTTPException(status_code=404, detail={"code": "MODEL_NOT_FOUND", "message": f"Unknown model version: {selected}"})
    return metadata


@router.get("/prediction/rainfall")
def rainfall_prediction(
    district: str = Query(...),
    version: str | None = Query(default=None),
):
    versions = list_versions()
    selected = version or (versions[0] if versions else None)
    if selected is None:
        raise HTTPException(status_code=503, detail={"code": "MODEL_NOT_TRAINED", "message": "Train a model first."})
    try:
        return predict_rainfall(selected, district)
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district in training data: {district}"})


@router.get("/forecast")
def forecast_status():
    return {
        "available": False,
        "reason": "No district-level historical time series is available.",
        "required": [
            "At least one observation per district per month",
            "A chronological train/validation/test split",
            "Seasonal and lag features",
            "Explicit leakage review",
            "Real held-out time-period metrics",
        ],
    }
