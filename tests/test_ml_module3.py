import numpy as np

from app.ml.data_preparation import load_assam_environmental_observations, prepare_model_frame
from app.ml.training import train_models


def test_real_assam_dataset_loads_without_fabrication():
    frame = load_assam_environmental_observations()
    assert len(frame) == 33
    assert {"ndvi", "rainfall_mm", "water_percentage"} <= set(frame.columns)
    assert frame["district"].is_unique


def test_preparation_handles_missing_values_with_median():
    frame = load_assam_environmental_observations()
    frame.loc[0, "ndvi"] = np.nan
    prepared, report = prepare_model_frame(frame)
    assert prepared["ndvi"].isna().sum() == 0
    assert report["ndvi_missing_filled_with_median"] == 1


def test_training_reports_real_test_metrics_and_no_fake_forecast():
    result = train_models()
    assert result["training_rows"] == 33
    assert result["observation_period"] == "2026-06"
    assert "random_forest" in result["baseline_metrics"]
    assert "mean_baseline" in result["baseline_metrics"]
    assert "linear_regression" in result["baseline_metrics"]
    assert result["methodology"].startswith("Cross-sectional")
    assert any("No historical" in item for item in result["limitations"])
    assert len(result["feature_importance"]) == 2


def test_ml_api_status_and_forecast_boundary():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    status = client.get("/api/v1/ml/status")
    assert status.status_code == 200
    assert "trained" in status.json()

    forecast = client.get("/api/v1/ml/forecast")
    assert forecast.status_code == 200
    assert forecast.json()["available"] is False
