"""Detect approved ML runtime capabilities without weakening security."""

from __future__ import annotations

import importlib.util


def capability_report() -> dict:
    report = {
        "numpy_fallback": True,
        "scikit_learn": False,
        "shap": False,
        "xgboost": False,
        "scikit_learn_error": None,
    }
    try:
        import sklearn
        report["scikit_learn"] = True
        report["sklearn_version"] = getattr(sklearn, "__version__", "unknown")
    except Exception as exc:
        report["scikit_learn_error"] = f"{exc.__class__.__name__}: {exc}"
    report["shap"] = importlib.util.find_spec("shap") is not None
    report["xgboost"] = importlib.util.find_spec("xgboost") is not None
    return report


def xgboost_allowed(training_rows: int, minimum_rows: int = 500) -> tuple[bool, str]:
    capability = capability_report()
    if not capability["xgboost"]:
        return False, "XGBoost is not installed."
    if training_rows < minimum_rows:
        return False, f"XGBoost is disabled below the configurable minimum of {minimum_rows} rows."
    return True, "XGBoost may be evaluated on sufficiently large data."
