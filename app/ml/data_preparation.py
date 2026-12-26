"""Data preparation for real GeoInsight environmental observations."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import DATA_DIR

REAL_DATASET = DATA_DIR / "assam_district_results.json"

FEATURES = ["ndvi", "rainfall_mm", "water_percentage"]


def load_assam_environmental_observations(path: str | Path | None = None) -> pd.DataFrame:
    """Load the real Assam district-level June 2026 observations.

    This is cross-sectional district data, not a district time series.
    """
    path = Path(path) if path else REAL_DATASET
    if not path.is_file():
        raise FileNotFoundError(path)
    records = json.loads(path.read_text(encoding="utf-8"))
    frame = pd.DataFrame(records)
    required = ["district", *FEATURES]
    missing_columns = sorted(set(required) - set(frame.columns))
    if missing_columns:
        raise ValueError(f"Missing required fields: {missing_columns}")
    frame = frame[required].copy()
    frame["observation_period"] = "2026-06"
    frame["observation_source"] = "GeoInsight Assam district analysis"

    for column in FEATURES:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame[column] = frame[column].replace([np.inf, -np.inf], np.nan)

    if frame["district"].duplicated().any():
        raise ValueError("Duplicate district observations would leak identity into training")
    frame = frame.dropna(subset=["district"])
    return frame


def prepare_model_frame(
    frame: pd.DataFrame,
    *,
    feature_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Clean a real observation frame and record every preparation decision."""
    feature_columns = feature_columns or FEATURES
    prepared = frame.copy()
    report = {"feature_columns": feature_columns, "rows_original": len(prepared)}

    for column in feature_columns:
        if column not in prepared:
            raise ValueError(f"Missing feature: {column}")
        median = prepared[column].median()
        missing = int(prepared[column].isna().sum())
        prepared[column] = prepared[column].fillna(median)
        report[f"{column}_missing_filled_with_median"] = missing
        report[f"{column}_median"] = None if pd.isna(median) else float(median)

    outliers = {}
    for column in feature_columns:
        q1 = prepared[column].quantile(0.25)
        q3 = prepared[column].quantile(0.75)
        iqr = q3 - q1
        lower = q1 - 3.0 * iqr
        upper = q3 + 3.0 * iqr
        mask = (prepared[column] < lower) | (prepared[column] > upper)
        outliers[column] = int(mask.sum())
        # Retain outliers for anomaly detection; other inference models use
        # RobustScaler so extreme real observations are not silently fabricated.
    report["extreme_outlier_counts_3_iqr"] = outliers
    report["rows_prepared"] = len(prepared)
    return prepared, report
