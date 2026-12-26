import numpy as np

from app.processing.ndvi import calculate_ndvi_array, mask_cloud_and_shadow
from app.processing.rainfall import calculate_rainfall_anomaly
from fastapi.testclient import TestClient
from app.main import app


def test_ndvi_masks_nodata_and_zero_reflectance():
    red = np.array([[100.0, 0.0], [np.nan, 100.0]], dtype=np.float32)
    nir = np.array([[200.0, 100.0], [100.0, 50.0]], dtype=np.float32)
    result = calculate_ndvi_array(red, nir)
    assert np.isclose(result[0, 0], (200.0 - 100.0) / 300.0)
    assert np.isnan(result[0, 1])
    assert np.isnan(result[1, 0])


def test_sentinel_cloud_qa_and_scl_mask():
    qa = np.array([0, 1 << 10, 1 << 11, 0], dtype=np.uint16)
    scl = np.array([4, 4, 4, 9], dtype=np.uint16)
    mask = mask_cloud_and_shadow(qa, scl)
    assert mask.tolist() == [True, False, False, False]


def test_rainfall_anomaly_missing_is_not_zero():
    result = calculate_rainfall_anomaly(None, 100.0)
    assert result["absolute_anomaly_mm"] is None
    assert result["percentage_anomaly"] is None
    assert result["status"] == "missing"


def test_rainfall_anomaly_uses_real_current_and_climatology():
    result = calculate_rainfall_anomaly(120.0, 100.0)
    assert result["absolute_anomaly_mm"] == 20.0
    assert result["percentage_anomaly"] == 20.0
    assert result["status"] == "wet"


def test_rainfall_zero_baseline_is_explicit():
    result = calculate_rainfall_anomaly(5.0, 0.0)
    assert result["absolute_anomaly_mm"] == 5.0
    assert result["percentage_anomaly"] is None
    assert result["status"] == "baseline_zero"


def test_environmental_availability_separates_missing_data():
    client = TestClient(app)
    response = client.get(
        "/api/v1/environmental/availability",
        params={"district": "IN-DIST-321", "month": "2026-06"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["geographical_coverage"] is True
    assert "rainfall" in body["indicators"]
    assert "surface_water" in body["indicators"]
    assert body["indicators"]["ndvi"]["temporal_coverage"]


def test_rainfall_anomaly_api_does_not_generate_fake_values():
    client = TestClient(app)
    missing = client.get("/api/v1/environmental/historical/rainfall-anomaly")
    assert missing.status_code == 200
    assert missing.json()["status"] == "missing"

    calculated = client.get(
        "/api/v1/environmental/historical/rainfall-anomaly",
        params={"current_mm": 120, "climatology_mm": 100},
    )
    assert calculated.status_code == 200
    assert calculated.json()["absolute_anomaly_mm"] == 20
