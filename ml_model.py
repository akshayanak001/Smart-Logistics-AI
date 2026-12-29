"""Reproducible ML risk model.

The original repo shipped a trained ``.pkl`` but not the dataset, so the
model could not be retrained or verified. Here the training data is
generated deterministically from the documented risk formula plus noise
(synthetic data — stated openly in the README), saved to
``data/ml_dataset.csv``, and metrics are written to ``data/metrics.json``.

Run ``python ml_model.py`` to (re)train. The web app loads the model lazily
and falls back to the rule-based score if the model file is missing or
incompatible, instead of crashing at import time.
"""
from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATASET_FILE = DATA_DIR / "ml_dataset.csv"
MODEL_FILE = DATA_DIR / "route_risk_model.pkl"
METRICS_FILE = DATA_DIR / "metrics.json"

FEATURES = ["distance", "traffic", "weather_risk", "road_risk",
            "vehicle_risk", "package_weight", "priority"]
CATEGORICAL = ["traffic", "weather_risk", "road_risk", "vehicle_risk", "priority"]
NUMERIC = ["distance", "package_weight"]


def generate_dataset(rows: int = 4000, seed: int = 42):
    """Synthetic dataset derived from the rule-based risk formula + noise."""
    import numpy as np
    import pandas as pd

    from risk import calculate_risk_score

    rng = np.random.default_rng(seed)
    levels = ["Low", "Medium", "High"]
    records = []
    for _ in range(rows):
        distance = float(rng.uniform(5, 1200))
        traffic, weather, road, vehicle = (str(rng.choice(levels)) for _ in range(4))
        weight = float(rng.uniform(0.5, 3000))
        priority = str(rng.choice(["Normal", "High", "Urgent"]))
        base, _ = calculate_risk_score(traffic, weather, road, vehicle, priority)
        # Longer/heavier shipments carry a little extra risk beyond the rules.
        extra = min(distance / 1200, 1) * 6 + min(weight / 3000, 1) * 4
        target = float(np.clip(base + extra + rng.normal(0, 4), 0, 100))
        records.append({
            "distance": round(distance, 2), "traffic": traffic,
            "weather_risk": weather, "road_risk": road,
            "vehicle_risk": vehicle, "package_weight": round(weight, 2),
            "priority": priority, "risk_score": round(target, 2),
        })
    return pd.DataFrame(records)


def train_model() -> dict:
    import joblib
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.metrics import mean_absolute_error, r2_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df = generate_dataset()
    df.to_csv(DATASET_FILE, index=False)

    preprocessor = ColumnTransformer([
        ("categorical", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ("numeric", "passthrough", NUMERIC),
    ])
    pipeline = Pipeline([
        ("preprocessor", preprocessor),
        ("model", RandomForestRegressor(n_estimators=200, max_depth=10,
                                        random_state=42, n_jobs=-1)),
    ])
    x_train, x_test, y_train, y_test = train_test_split(
        df[FEATURES], df["risk_score"], test_size=0.2, random_state=42)
    pipeline.fit(x_train, y_train)
    predictions = pipeline.predict(x_test)
    metrics = {
        "rows": int(len(df)),
        "mean_absolute_error": round(float(mean_absolute_error(y_test, predictions)), 2),
        "r2_score": round(float(r2_score(y_test, predictions)), 3),
        "note": "Synthetic dataset generated from the documented risk "
                "formula plus noise; see ml_model.generate_dataset.",
    }
    joblib.dump(pipeline, MODEL_FILE)
    METRICS_FILE.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


_model = None
_model_failed = False


def predict_ml_risk(distance, traffic, weather_risk, road_risk,
                    vehicle_risk, package_weight, priority):
    """Return (score, level) or None if no usable model is available."""
    global _model, _model_failed
    if _model_failed:
        return None
    try:
        import pandas as pd

        if _model is None:
            import joblib
            _model = joblib.load(MODEL_FILE)
        frame = pd.DataFrame([{
            "distance": distance, "traffic": traffic,
            "weather_risk": weather_risk, "road_risk": road_risk,
            "vehicle_risk": vehicle_risk,
            "package_weight": float(package_weight), "priority": priority,
        }])
        score = int(round(float(_model.predict(frame)[0])))
    except Exception:
        _model_failed = True
        return None
    score = max(0, min(100, score))
    from risk import level_for_score
    return score, level_for_score(score)


if __name__ == "__main__":
    result = train_model()
    print("SMART LOGISTICS AI - ML TRAINING")
    print(f"Dataset: {DATASET_FILE} ({result['rows']} rows)")
    print(f"Mean Absolute Error: {result['mean_absolute_error']}")
    print(f"R2 Score: {result['r2_score']}")
    print(f"Model saved: {MODEL_FILE}")
