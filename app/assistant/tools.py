"""Safe read-only tools for the environmental assistant."""

from __future__ import annotations

import json
from pathlib import Path

from app.admin.region_store import resolve_district, list_states
from app.config import DATA_DIR
from app.ml.model_registry import list_versions


ASSAM_RESULTS = DATA_DIR / "assam_district_results.json"


def district_lookup(name: str) -> dict:
    name = name.strip()
    if not name:
        return {"found": False, "reason": "missing district name"}
    districts = list_districts_data()
    exact = [row for row in districts if row["district"].lower() == name.lower()]
    if exact:
        return {"found": True, "district": exact[0]}
    match = [row for row in districts if name.lower() in row["district"].lower()]
    if match:
        return {"found": True, "district": match[0], "partial_match": True}
    return {"found": False, "reason": "no geographical or environmental district match"}


def list_districts_data() -> list[dict]:
    if not ASSAM_RESULTS.is_file():
        return []
    rows = json.loads(ASSAM_RESULTS.read_text(encoding="utf-8"))
    return rows


def environmental_statistics(district: str, month: str = "2026-06") -> dict:
    district_rows = district_lookup(district)
    if not district_rows["found"]:
        return {
            "available": False,
            "district": district,
            "month": month,
            "reason": "District is not in the real Assam environmental result set.",
        }
    row = district_rows["district"]
    return {
        "available": True,
        "district": row["district"],
        "month": month,
        "ndvi": row.get("ndvi"),
        "rainfall_mm": row.get("rainfall_mm"),
        "water_percentage": row.get("water_percentage"),
        "water_area_km2": row.get("water_area_km2"),
        "source": "GeoInsight Assam district analysis",
        "time_warning": "NDVI and rainfall are June 2026; JRC water is historical 1984-2021 occurrence.",
    }


def ml_anomalies() -> dict:
    versions = list_versions()
    if not versions:
        try:
            from app.ml.training import train_models
            trained = train_models()
            versions = [trained["model_version"]]
        except Exception as exc:
            return {"available": False, "reason": f"No trained model could be created: {exc}"}
    try:
        from app.ml.model_registry import load_model
        artifact = load_model(versions[0], "isolation_forest")
        rows = artifact["anomalies"]
        return {
            "available": True,
            "model_version": versions[0],
            "observation_period": "2026-06",
            "anomalies": [row for row in rows if row["alert"]],
            "source": "Module 3 trained cross-sectional anomaly models",
        }
    except Exception as exc:
        return {"available": False, "reason": f"Anomaly artifact unavailable: {exc}"}


def historical_comparison(district: str, baseline_period: str, comparison_period: str) -> dict:
    return {
        "available": False,
        "district": district,
        "reason": (
            "A defensible historical comparison is unavailable because the current "
            "data is a cross-sectional June 2026 snapshot and JRC is historical occurrence."
        ),
        "requested": {"baseline": baseline_period, "comparison": comparison_period},
    }


def state_summary(state: str) -> dict:
    rows = list_districts_data()
    if state.lower() != "assam" or not rows:
        return {
            "available": False,
            "state": state,
            "reason": "Aggregated real environmental statistics are not available for this state.",
        }
    return {
        "available": True,
        "state": "Assam",
        "district_count": len(rows),
        "mean_ndvi": round(sum(row["ndvi"] for row in rows if row.get("ndvi") is not None) / len(rows), 6),
        "mean_rainfall_mm": round(sum(row["rainfall_mm"] for row in rows if row.get("rainfall_mm") is not None) / len(rows), 6),
        "observation_period": "2026-06",
        "source": "data/assam_district_results.json",
        "limitation": "District means summarize one June 2026 snapshot; this is not a trend.",
    }


def trend_analysis(district: str) -> dict:
    return {
        "available": False,
        "district": district,
        "reason": "No district-month time-series observations are available, so a trend cannot be calculated.",
    }


def report_generation(district: str, month: str = "2026-06") -> dict:
    statistics = environmental_statistics(district, month)
    anomalies = ml_anomalies()
    return {
        "district": district,
        "month": month,
        "statistics": statistics,
        "anomaly_context": anomalies,
        "report_type": "evidence-grounded environmental summary",
    }
