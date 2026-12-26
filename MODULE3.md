# Module 3 - Machine-Learning Environmental Intelligence

## Dataset and preparation

The implementation currently uses the real cross-sectional file
`data/assam_district_results.json`:

- 33 Assam districts.
- June 2026 district NDVI.
- June 2026 district rainfall.
- JRC historical water percentage.
- One observation per district.

This is **not** a time series. It is insufficient for a reliable rainfall or
NDVI forecast. The implementation therefore does not claim a forecast.

Preparation:

- Parse numeric values.
- Replace infinity with missing.
- Fill missing model values with the feature median.
- Preserve real extreme values for anomaly detection.
- Detect extreme IQR outliers for reporting.
- Use a deterministic random 25 percent holdout for cross-sectional regression
  evaluation.
- Keep district identity outside the feature matrix.

## Anomaly detection

Two independent methods are implemented.

### Isolation Forest concept

A random NumPy split model isolates unusual observations. An observation that
needs fewer random splits is more anomalous. This is appropriate for unlabelled
NDVI/rainfall/water observations.

### Robust statistical anomaly

The median and median absolute deviation are used instead of mean and standard
deviation. The robust z-score threshold is 3.5. This is resistant to extreme
real observations.

The district is alerted when either method flags it.

## Rainfall association model

The implementation compares:

1. Mean rainfall baseline.
2. Linear regression.
3. NumPy random-forest regression.

Features:

- District NDVI.
- District JRC water percentage.

Target:

- District June 2026 rainfall.

No time lag or historical target is available, so this is cross-sectional
association, not forecasting.

## Explainability

The random forest association model reports permutation importance:

- Shuffle one feature.
- Recalculate test MAE.
- Report the increase in error.
- Repeat 30 times.

The model also reports tree ensemble standard deviation as an approximate
uncertainty indicator. This is not a calibrated confidence interval.

## Model engineering

The modular components are:

- `app/ml/data_preparation.py`
- `app/ml/training.py`
- `app/ml/model_registry.py`
- `app/api/v1/ml.py`

Models are persisted with `joblib` under `models/<version>/` and include:

- Algorithm.
- Dataset source.
- Observation period.
- Preparation decisions.
- Metrics.
- Feature importance.
- Limitations.

No large national training is run synchronously by a normal API route in
production. This implementation provides the API/job boundary and should be
connected to a task queue for repeated or expensive retraining.

## Forecast boundary

The API exposes `/api/v1/ml/forecast` and returns `available: false` until
real monthly observations exist. It does not create fake historic trends.

Required for a defensible forecast:

- Multiple observation periods.
- A district-month target.
- Lag and seasonal features.
- Chronological split.
- Leakage review.
- Held-out year/month metrics.
- Out-of-sample uncertainty.

## XGBoost decision

XGBoost is not used. The current data contains 33 cross-sectional district
rows and no temporal target. A gradient boosting model would add no defensible
production benefit without a repeatable baseline and substantially more real
data.

## Practical exercises

1. Change the anomaly contamination percentage and compare district alerts.
2. Change the robust z threshold and inspect the exact flags.
3. Remove a feature and compare mean, linear, and forest MAE.
4. Use a new real month as data and implement chronological splitting.
5. Add SHAP only after a larger real tabular training set is available.
6. Build a retraining job that does not overwrite the previous model version.

## Revision notes

- Isolation Forest is unlabelled anomaly detection.
- Robust z uses median/MAD, not mean/std.
- Permutation importance measures MAE increase after shuffling a feature.
- MAE is average absolute error.
- RMSE emphasizes large errors.
- R² compares against predicting the test mean.
- Tree uncertainty is not calibrated probability.
- Cross-sectional metrics do not establish long-term forecasting accuracy.

## Practical interview questions

1. How does Isolation Forest score an observation?
2. Why is median/MAD preferred for skewed environmental data?
3. What information leakage could occur in an environmental time series?
4. Why can R² be negative?
5. How does permutation importance differ from impurity importance?
6. Why should a 25 percent holdout be described differently from a forecast test?
7. What uncertainty can a tree ensemble provide, and what can it not provide?
8. When would XGBoost be justified for this project?
