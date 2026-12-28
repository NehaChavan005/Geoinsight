"""Training and evaluation for GeoInsight's real Assam district data."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app.ml.data_preparation import FEATURES, load_assam_environmental_observations, prepare_model_frame
from app.ml.model_registry import save_model


class RandomForestAssociator:
    """Small NumPy random-forest regressor for this 33-row cross-section."""

    def __init__(self, n_trees=200, max_depth=4, random_state=42):
        self.n_trees = n_trees
        self.max_depth = max_depth
        self.random_state = random_state
        self.trees = []

    def fit(self, x, y):
        rng = np.random.default_rng(self.random_state)
        self.trees = []
        for _ in range(self.n_trees):
            indices = rng.integers(0, len(x), len(x))
            tree = self._build(x[indices], y[indices], 0, rng)
            self.trees.append(tree)
        return self

    def _build(self, x, y, depth, rng):
        if depth >= self.max_depth or len(y) < 3 or np.all(y == y[0]):
            return {"value": float(np.mean(y))}
        feature_count = x.shape[1]
        candidate_features = rng.choice(feature_count, size=feature_count, replace=False)
        best = None
        best_loss = float("inf")
        for feature in candidate_features:
            values = np.unique(x[:, feature])
            if len(values) < 2:
                continue
            thresholds = (values[:-1] + values[1:]) / 2.0
            threshold = thresholds[rng.integers(0, len(thresholds))]
            left = x[:, feature] <= threshold
            if left.sum() < 2 or (~left).sum() < 2:
                continue
            loss = (
                np.sum((y[left] - y[left].mean()) ** 2)
                + np.sum((y[~left] - y[~left].mean()) ** 2)
            )
            if loss < best_loss:
                best_loss = loss
                best = (feature, threshold)
        if best is None:
            return {"value": float(np.mean(y))}
        feature, threshold = best
        left = x[:, feature] <= threshold
        return {
            "feature": feature,
            "threshold": threshold,
            "left": self._build(x[left], y[left], depth + 1, rng),
            "right": self._build(x[~left], y[~left], depth + 1, rng),
        }

    def _predict_tree(self, node, row):
        if "value" in node:
            return node["value"]
        if row[node["feature"]] <= node["threshold"]:
            return self._predict_tree(node["left"], row)
        return self._predict_tree(node["right"], row)

    def predict(self, x):
        return np.array([
            np.mean([self._predict_tree(tree, row) for tree in self.trees])
            for row in np.asarray(x)
        ])


class NumPyIsolationForest:
    """Random-split isolation model implemented with NumPy."""

    def __init__(self, n_trees=100, max_depth=8, contamination=0.15, random_state=42):
        self.n_trees = n_trees
        self.max_depth = max_depth
        self.contamination = contamination
        self.random_state = random_state
        self.trees = []

    def fit(self, x):
        rng = np.random.default_rng(self.random_state)
        self.trees = []
        self.minimum = np.min(x, axis=0)
        self.maximum = np.max(x, axis=0)
        for _ in range(self.n_trees):
            indices = rng.integers(0, len(x), min(len(x), 32))
            sample = x[indices]
            self.trees.append(self._build(sample, 0, rng))
        return self

    def _build(self, x, depth, rng):
        if depth >= self.max_depth or len(x) <= 1:
            return {"size": len(x)}
        feature_count = x.shape[1]
        feature = rng.integers(0, feature_count)
        low = np.min(x[:, feature])
        high = np.max(x[:, feature])
        if low == high:
            return {"size": len(x)}
        threshold = rng.uniform(low, high)
        left = x[:, feature] <= threshold
        if left.sum() == 0 or (~left).sum() == 0:
            return {"size": len(x)}
        return {
            "feature": feature,
            "threshold": threshold,
            "left": self._build(x[left], depth + 1, rng),
            "right": self._build(x[~left], depth + 1, rng),
        }

    def _path_length(self, node, row, depth=0):
        if "feature" not in node:
            size = max(node["size"], 1)
            return depth + float(np.log2(size) if size > 1 else 0.0)
        if row[node["feature"]] <= node["threshold"]:
            return self._path_length(node["left"], row, depth + 1)
        return self._path_length(node["right"], row, depth + 1)

    def decision_scores(self, x):
        x = np.asarray(x, dtype=float)
        mean_paths = np.array([
            np.mean([self._path_length(tree, row) for tree in self.trees])
            for row in x
        ])
        normalizer = 2.0 * (np.log(len(x) - 1) + 0.5772) - (2.0 * (len(x) - 1) / len(x))
        return np.power(2.0, -mean_paths / max(normalizer, 1e-12))

    def predict(self, x):
        scores = self.decision_scores(x)
        cutoff = np.quantile(scores, 1.0 - self.contamination)
        return np.where(scores >= cutoff, -1, 1)


def _robust_z(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    result = pd.DataFrame(index=frame.index)
    for column in columns:
        values = frame[column].astype(float)
        median = float(values.median())
        mad = float(np.median(np.abs(values - median)))
        scale = 1.4826 * mad
        result[f"{column}_robust_z"] = 0.0 if scale <= 1e-12 else (values - median) / scale
    return result


def _metrics(y_true, y_prediction):
    errors = y_true - y_prediction
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors ** 2)))
    denominator = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = float(1.0 - np.sum(errors ** 2) / denominator) if denominator else 0.0
    return {"mae": mae, "rmse": rmse, "r2": r2}


def _linear_regression(x_train, y_train, x_test):
    design = np.column_stack([np.ones(len(x_train)), x_train])
    coefficients = np.linalg.lstsq(design, y_train, rcond=None)[0]
    test_design = np.column_stack([np.ones(len(x_test)), x_test])
    return test_design @ coefficients


def train_models() -> dict:
    """Train models on the real single-period Assam cross-section."""
    frame = load_assam_environmental_observations()
    prepared, preparation_report = prepare_model_frame(frame)

    features = prepared[FEATURES].to_numpy(dtype=float)
    means = features.mean(axis=0)
    stds = features.std(axis=0)
    stds[stds == 0] = 1.0
    scaled = (features - means) / stds

    isolation = NumPyIsolationForest(random_state=42)
    isolation.fit(scaled)
    anomaly_labels = isolation.predict(scaled)
    anomaly_scores = isolation.decision_scores(scaled)
    isolation_algorithm = "NumPy Isolation Forest"
    try:
        from sklearn.ensemble import IsolationForest as SklearnIsolationForest
        sklearn_isolation = SklearnIsolationForest(
            n_estimators=300,
            contamination=0.15,
            random_state=42,
        )
        sklearn_isolation.fit(scaled)
        anomaly_labels = sklearn_isolation.predict(scaled)
        anomaly_scores = -sklearn_isolation.score_samples(scaled)
        isolation = sklearn_isolation
        isolation_algorithm = "scikit-learn IsolationForest"
    except Exception:
        pass
    robust = _robust_z(prepared, FEATURES)
    robust_anomaly = robust.abs().max(axis=1) > 3.5

    anomaly_rows = []
    for index, row in prepared.iterrows():
        isolation_anomaly = bool(anomaly_labels[index] == -1)
        statistical_anomaly = bool(robust_anomaly.iloc[index])
        anomaly_rows.append({
            "district": row["district"],
            "isolation_forest": isolation_anomaly,
            "statistical": statistical_anomaly,
            "alert": bool(isolation_anomaly or statistical_anomaly),
            "anomaly_score": round(float(anomaly_scores[index]), 6),
            "ndvi": float(row["ndvi"]),
            "rainfall_mm": float(row["rainfall_mm"]),
            "water_percentage": float(row["water_percentage"]),
            "explanation": "Flagged by Isolation Forest" if isolation_anomaly else "Flagged by robust z-score" if statistical_anomaly else "No anomaly threshold triggered",
        })

    x = prepared[["ndvi", "water_percentage"]].to_numpy(dtype=float)
    y = prepared["rainfall_mm"].to_numpy(dtype=float)
    rng = np.random.default_rng(42)
    indices = rng.permutation(len(x))
    test_count = max(1, int(round(len(x) * 0.25)))
    test_indices = indices[:test_count]
    train_indices = indices[test_count:]
    x_train, x_test = x[train_indices], x[test_indices]
    y_train, y_test = y[train_indices], y[test_indices]

    mean_baseline = np.full(len(y_test), np.mean(y_train))
    linear_prediction = _linear_regression(x_train, y_train, x_test)
    forest = RandomForestAssociator(random_state=42).fit(x_train, y_train)
    forest_prediction = forest.predict(x_test)
    runtime_algorithm = "NumPy Random Forest association"
    try:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.inspection import permutation_importance
        sklearn_forest = RandomForestRegressor(
            n_estimators=300,
            max_depth=4,
            min_samples_leaf=2,
            random_state=42,
            n_jobs=-1,
        )
        sklearn_forest.fit(x_train, y_train)
        sklearn_prediction = sklearn_forest.predict(x_test)
        forest = sklearn_forest
        forest_prediction = sklearn_prediction
        runtime_algorithm = "scikit-learn RandomForestRegressor"

        permutation = permutation_importance(
            sklearn_forest,
            x_test,
            y_test,
            n_repeats=30,
            random_state=42,
            scoring="neg_mean_absolute_error",
        )
        feature_names = ["ndvi", "water_percentage"]
        sklearn_feature_importance = [
            {
                "feature": feature_names[index],
                "permutation_importance": float(permutation.importances_mean[index]),
                "standard_deviation": float(permutation.importances_std[index]),
            }
            for index in np.argsort(permutation.importances_mean)[::-1]
        ]
        feature_importance = sklearn_feature_importance
    except Exception:
        forest = RandomForestAssociator(random_state=42).fit(x_train, y_train)
        forest_prediction = forest.predict(x_test)
        runtime_algorithm = "NumPy Random Forest association"
        feature_importance = []

    baseline_metrics = {
        "mean_baseline": {**_metrics(y_test, mean_baseline), "test_rows": len(y_test)},
        "linear_regression": {**_metrics(y_test, linear_prediction), "test_rows": len(y_test)},
        "random_forest": {**_metrics(y_test, forest_prediction), "test_rows": len(y_test)},
    }

    if not feature_importance:
        forest_mae = _metrics(y_test, forest_prediction)["mae"]
        feature_importance = []
        for feature_index, feature_name in enumerate(["ndvi", "water_percentage"]):
            differences = []
            for repetition in range(30):
                shuffled = x_test.copy()
                shuffled[:, feature_index] = shuffled[
                    np.random.default_rng(42 + repetition).permutation(len(shuffled)),
                    feature_index,
                ]
                shuffled_mae = _metrics(y_test, forest.predict(shuffled))["mae"]
                differences.append(shuffled_mae - forest_mae)
            feature_importance.append({
                "feature": feature_name,
                "permutation_importance": float(np.mean(differences)),
                "standard_deviation": float(np.std(differences, ddof=1)),
            })
        feature_importance.sort(key=lambda item: item["permutation_importance"], reverse=True)

    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S")
    common = {
        "data_source": "data/assam_district_results.json",
        "observation_period": "2026-06",
        "observation_type": "cross-sectional district sample",
        "preparation": preparation_report,
        "limitations": [
            "No historical or temporal sequence exists in the current dataset.",
            "Metrics describe this small cross-sectional holdout, not national production accuracy.",
            "A random 25 percent holdout is used because no temporal observations are available.",
            "District geography is not represented by coordinates; the model may reflect only the sample.",
            "No XGBoost model is claimed because 33 district observations are too small for a defensible production comparison.",
        ],
    }
    save_model(version, "isolation_forest", {"model": isolation, "scaler": {"mean": means, "std": stds}, "anomalies": anomaly_rows}, {
        **common,
        "algorithm": isolation_algorithm,
        "features": FEATURES,
    })
    save_model(version, "statistical_anomaly", {"robust_z_threshold": 3.5}, {
        **common,
        "algorithm": "Robust median/MAD z-score",
        "features": FEATURES,
    })
    save_model(version, "rainfall_model", {"model": forest, "feature_names": ["ndvi", "water_percentage"], "training_mean": float(np.mean(y_train))}, {
        **common,
        "algorithm": runtime_algorithm,
        "target": "rainfall_mm",
        "features": ["ndvi", "water_percentage"],
        "baseline_metrics": baseline_metrics,
        "feature_importance": feature_importance,
    })

    return {
        "model_version": version,
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "training_rows": len(prepared),
        "observation_period": "2026-06",
        "methodology": "Cross-sectional holdout; no time-series forecast is claimed",
        "preparation": preparation_report,
        "anomalies": anomaly_rows,
        "baseline_metrics": baseline_metrics,
        "feature_importance": feature_importance,
        "limitations": common["limitations"],
    }


def predict_rainfall(version: str, district: str) -> dict:
    from app.ml.model_registry import load_metadata, load_model

    artifact = load_model(version, "rainfall_model")
    forest = artifact["model"]
    frame = load_assam_environmental_observations()
    row = frame.loc[frame["district"].str.lower() == district.lower()]
    if row.empty:
        raise KeyError(district)
    values = row.iloc[0]
    features = np.array([[values["ndvi"], values["water_percentage"]]], dtype=float)
    prediction = float(forest.predict(features)[0])
    if hasattr(forest, "estimators_"):
        tree_predictions = np.array([
            float(tree.predict(features)[0]) for tree in forest.estimators_
        ])
    elif hasattr(forest, "trees"):
        tree_predictions = np.array([
            forest._predict_tree(tree, features[0]) for tree in forest.trees
        ])
    else:
        tree_predictions = np.array([prediction])
    uncertainty = float(np.std(tree_predictions, ddof=1))
    metadata = load_metadata(version, "rainfall_model") or {}
    return {
        "district": values["district"],
        "model_version": version,
        "observation_period": "2026-06",
        "prediction_type": "cross-sectional rainfall association",
        "predicted_rainfall_mm": prediction,
        "model_uncertainty_std_mm": uncertainty,
        "observed_rainfall_mm": float(values["rainfall_mm"]),
        "features": {
            "ndvi": float(values["ndvi"]),
            "water_percentage": float(values["water_percentage"]),
        },
        "limitations": metadata.get("limitations", []),
    }
