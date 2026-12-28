"""Machine-learning APIs for GeoInsight environmental intelligence."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi import BackgroundTasks
from uuid import uuid4

from app.data_engineering import enqueue_job, get_job, list_jobs, run_job

from app.ml.model_registry import list_versions, load_metadata, get_active_version, promote_or_rollback, log_prediction, load_model
from app.ml.runtime import capability_report, xgboost_allowed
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
        "runtime": capability_report(),
    }


@router.get("/runtime")
def ml_runtime():
    return capability_report()


@router.get("/xgboost/evaluation")
def xgboost_evaluation(training_rows: int = Query(default=33, ge=1), minimum_rows: int = Query(default=500, ge=1)):
    allowed, reason = xgboost_allowed(training_rows, minimum_rows)
    return {
        "training_rows": training_rows,
        "minimum_rows": minimum_rows,
        "allowed": allowed,
        "reason": reason,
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


@router.post("/training/jobs")
def submit_training_job(background_tasks: BackgroundTasks):
    job_id = str(uuid4())
    enqueue_job(job_id, "ml_retraining")

    def work():
        return train_models()

    def execute():
        try:
            run_job(job_id, work)
        except Exception:
            pass

    background_tasks.add_task(execute)
    return {"job_id": job_id, "status": "queued"}


@router.get("/training/jobs/{job_id}")
def training_job(job_id: str):
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "JOB_NOT_FOUND", "message": f"Unknown job: {job_id}"})
    return job


@router.get("/training/jobs")
def training_jobs(limit: int = Query(default=100, ge=1, le=1000)):
    return {"items": list_jobs(limit), "total": len(list_jobs(limit))}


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


@router.get("/explainability")
def model_explainability(version: str | None = Query(default=None)):
    selected = version or get_active_version()
    if selected is None:
        raise HTTPException(status_code=503, detail={"code": "MODEL_NOT_TRAINED", "message": "Train a model first."})
    metadata = load_metadata(selected, "rainfall_model")
    if metadata is None:
        raise HTTPException(status_code=404, detail={"code": "MODEL_NOT_FOUND", "message": f"Unknown model version: {selected}"})
    runtime = capability_report()
    return {
        "model_version": selected,
        "permutation_importance": metadata.get("feature_importance", []),
        "shap": {
            "available": runtime["shap"],
            "reason": None if runtime["shap"] else "SHAP is not installed or not compatible with this runtime.",
            "global_values": None,
            "local_values": None,
        },
        "definition": "Permutation importance measures MAE increase after feature shuffling.",
    }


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
        prediction = predict_rainfall(selected, district)
        log_prediction(
            selected,
            prediction["district"],
            prediction["predicted_rainfall_mm"],
            prediction["observed_rainfall_mm"],
        )
        return prediction
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "DISTRICT_NOT_FOUND", "message": f"Unknown district in training data: {district}"})


@router.post("/models/{version}/promote")
def promote_model(version: str):
    try:
        return promote_or_rollback(version)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail={"code": "MODEL_NOT_FOUND", "message": f"Unknown model version: {version}"})


@router.get("/monitoring")
def model_monitoring():
    active = get_active_version()
    if active is None:
        return {"status": "no_model", "active_version": None, "drift": "unknown"}
    metadata = load_metadata(active, "rainfall_model") or {}
    return {
        "status": "evaluated" if metadata else "missing_metadata",
        "active_version": active,
        "drift": "not_evaluated",
        "limitations": metadata.get("limitations", []),
        "baseline_metrics": metadata.get("baseline_metrics"),
        "feature_importance": metadata.get("feature_importance"),
    }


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
