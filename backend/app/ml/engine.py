"""ML engine: training from APPROVED datasets, model registry artifacts, and live inference.

Artifacts are produced by this server's own training code and stored under STORAGE_DIR/models.
Uploaded files are NEVER unpickled or executed (externally registered models stay metadata-only
until a controlled serving environment is added)."""
from __future__ import annotations

import logging
import math
import threading
from datetime import datetime, timedelta, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, recall_score
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.common import utcnow
from app.core.config import settings
from app.core.database import SessionLocal
from app.models import DatasetVersion, MLModel, MLModelVersion, Prediction, SensorReading, Tank

log = logging.getLogger("aquasmart.ml")
IST = timezone(timedelta(hours=5, minutes=30))
FEATURES = ["do", "do_lag15", "do_lag30", "do_lag60", "do_lag120", "do_change15", "hour_sin", "hour_cos",
            "temperature", "ph", "turbidity", "salinity", "ammonia", "nitrite", "aerator_on", "is_shrimp", "sensor_ok"]
HORIZONS = (15, 30, 60)
RISK_CLASSES = ["Normal", "Warning", "High_Risk", "Critical"]
ALGORITHMS = {
    "random_forest": "Random Forest (scikit-learn)",
    "gradient_boosting": "Histogram Gradient Boosting (scikit-learn)",
}
try:  # optional
    import xgboost  # noqa: F401
    ALGORITHMS["xgboost"] = "XGBoost"
except Exception:
    pass
NOT_AVAILABLE = {"lstm": "LSTM — not available in this build (needs TensorFlow/PyTorch serving)",
                 "gru": "GRU — not available in this build (needs TensorFlow/PyTorch serving)"}
TASKS = {"do_forecast": "DO forecast (15/30/60 min)", "risk_classification": "Pond risk classification",
         "sensor_fault": "Sensor fault detection", "fish_image": "Fish image screening", "shrimp_image": "Shrimp image screening"}
TRAINABLE = {"do_forecast", "risk_classification"}
REQUIRED_COLS = {"Tank_ID", "Timestamp", "Dissolved_Oxygen_MG_L", "Water_Temperature_C", "pH", "Species_Group"}


# ------------------------------------------------------------------------------------------ features
def features_from_dataset(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["Tank_ID", "Timestamp"]).copy()
    ts = pd.to_datetime(df["Timestamp"])
    g = df.groupby("Tank_ID")["Dissolved_Oxygen_MG_L"]
    out = pd.DataFrame(index=df.index)
    out["do"] = df["Dissolved_Oxygen_MG_L"]
    for m, k in ((15, 1), (30, 2), (60, 4), (120, 8)):
        out[f"do_lag{m}"] = g.shift(k)
    out["do_change15"] = out["do"] - out["do_lag15"]
    out["hour_sin"] = np.sin(2 * np.pi * (ts.dt.hour + ts.dt.minute / 60) / 24)
    out["hour_cos"] = np.cos(2 * np.pi * (ts.dt.hour + ts.dt.minute / 60) / 24)
    for src, dst in (("Water_Temperature_C", "temperature"), ("pH", "ph"), ("Turbidity_NTU", "turbidity"),
                     ("Salinity_PPT", "salinity"), ("Ammonia_MG_L", "ammonia"), ("Nitrite_MG_L", "nitrite")):
        out[dst] = df[src] if src in df else np.nan
    out["aerator_on"] = (df.get("Aerator_Status", "OFF") == "ON").astype(int)
    out["is_shrimp"] = (df["Species_Group"] == "Shrimp").astype(int)
    out["sensor_ok"] = (df.get("Sensor_Status", "Normal") == "Normal").astype(int)
    return out[FEATURES]


def _at(readings: list[SensorReading], target: datetime, tol=8.0):
    best = None
    for r in readings:
        d = abs((r.ts - target).total_seconds()) / 60
        if d <= tol and r.dissolved_oxygen is not None and (best is None or d < best[0]):
            best = (d, r.dissolved_oxygen)
    return best[1] if best else None


def features_live(tank: Tank, readings: list[SensorReading], aerator_on: bool) -> dict | None:
    """readings: newest first, covering at least ~2 h."""
    if not readings or readings[0].dissolved_oxygen is None:
        return None
    r = readings[0]
    local = r.ts.astimezone(IST)
    h = local.hour + local.minute / 60
    f = {"do": r.dissolved_oxygen}
    for m in (15, 30, 60, 120):
        f[f"do_lag{m}"] = _at(readings, r.ts - timedelta(minutes=m))
    f["do_change15"] = (f["do"] - f["do_lag15"]) if f["do_lag15"] is not None else None
    f.update(hour_sin=math.sin(2 * math.pi * h / 24), hour_cos=math.cos(2 * math.pi * h / 24), temperature=r.temperature,
             ph=r.ph, turbidity=r.turbidity, salinity=r.salinity, ammonia=r.ammonia, nitrite=r.nitrite,
             aerator_on=int(aerator_on), is_shrimp=int(tank.profile.group == "Shrimp"), sensor_ok=int(r.sensor_status == "Normal"))
    return f


def _matrix(rows: pd.DataFrame | list[dict]) -> np.ndarray:
    df = pd.DataFrame(rows, columns=FEATURES)
    return df.astype(float).fillna(-1.0).to_numpy()


# ------------------------------------------------------------------------------------------ training
def _make(algorithm: str, kind: str):
    if algorithm == "random_forest":
        return (RandomForestRegressor(n_estimators=150, min_samples_leaf=3, n_jobs=-1, random_state=0) if kind == "reg"
                else RandomForestClassifier(n_estimators=200, class_weight="balanced", n_jobs=-1, random_state=0))
    if algorithm == "gradient_boosting":
        return (HistGradientBoostingRegressor(max_iter=300, random_state=0) if kind == "reg"
                else HistGradientBoostingClassifier(max_iter=300, class_weight="balanced", random_state=0))
    if algorithm == "xgboost":
        import xgboost as xgb
        return xgb.XGBRegressor(n_estimators=300, max_depth=6) if kind == "reg" else xgb.XGBClassifier(n_estimators=300)
    raise ValueError(f"Algorithm '{algorithm}' is not available")


def _split(df: pd.DataFrame):
    if "Data_Split" in df.columns and set(df["Data_Split"]) >= {"Train", "Test"}:
        return df["Data_Split"] == "Train", df["Data_Split"] == "Test"
    tr = pd.Series(False, index=df.index)
    for _, g in df.sort_values("Timestamp").groupby("Tank_ID"):
        cut = int(len(g) * 0.8)
        tr.loc[g.index[: cut - 4]] = True          # 4-step purge gap before the test part
    te = ~tr
    for _, g in df.sort_values("Timestamp").groupby("Tank_ID"):
        cut = int(len(g) * 0.8)
        te.loc[g.index[cut - 4: cut]] = False
    return tr, te


def train_version(db: Session, mv: MLModelVersion) -> None:
    task = mv.model.task
    dv = db.get(DatasetVersion, mv.dataset_version_id) if mv.dataset_version_id else None
    if dv is None or dv.dataset.status != "approved":
        raise ValueError("Training requires an APPROVED dataset version")
    df = pd.read_csv(settings.DATASET_STORAGE_DIR / dv.stored_path, low_memory=False)
    missing = REQUIRED_COLS - set(df.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")
    df = df.sort_values(["Tank_ID", "Timestamp"]).reset_index(drop=True)
    X = features_from_dataset(df)
    tr, te = _split(df)
    metrics: dict = {"train_rows": int(tr.sum()), "test_rows": int(te.sum()), "split": "Data_Split column" if "Data_Split" in df else "chronological 80/20 per tank",
                     "data_source": sorted(map(str, df.get("Data_Source", pd.Series(["unknown"])).dropna().unique()))}
    artifact = {"task": task, "features": FEATURES, "algorithm": mv.algorithm}
    if task == "do_forecast":
        g = df.groupby("Tank_ID")["Dissolved_Oxygen_MG_L"]
        artifact["regressors"] = {}
        for h, k in zip(HORIZONS, (1, 2, 4)):
            col = f"DO_Forecast_{h}M"
            y = df[col] if col in df else g.shift(-k)
            ok = y.notna() & X["do"].notna()
            m = _make(mv.algorithm, "reg").fit(_matrix(X[tr & ok]), y[tr & ok])
            yt, xt = y[te & ok], X[te & ok]
            pred = m.predict(_matrix(xt))
            mae, pmae = mean_absolute_error(yt, pred), mean_absolute_error(yt, xt["do"])
            metrics[f"h{h}"] = {"mae": round(mae, 4), "rmse": round(float(np.sqrt(mean_squared_error(yt, pred))), 4),
                                "persistence_mae": round(pmae, 4), "improvement_vs_persistence_pct": round((1 - mae / pmae) * 100, 1),
                                "n_test": int(len(yt))}
            artifact["regressors"][h] = m
        fi = getattr(artifact["regressors"][60], "feature_importances_", None)
    elif task == "risk_classification":
        if "Risk_Level" not in df:
            raise ValueError("Dataset has no Risk_Level column")
        y = df["Risk_Level"]
        m = _make(mv.algorithm, "clf").fit(_matrix(X[tr]), y[tr])
        pred = m.predict(_matrix(X[te]))
        labels = [c for c in RISK_CLASSES if c in set(y)]
        metrics.update(macro_f1=round(f1_score(y[te], pred, average="macro"), 4),
                       per_class_recall={c: round(float(r), 4) for c, r in zip(labels, recall_score(y[te], pred, labels=labels, average=None, zero_division=0))},
                       confusion_matrix={"labels": labels, "matrix": confusion_matrix(y[te], pred, labels=labels).tolist()},
                       class_distribution_train=y[tr].value_counts().to_dict())
        artifact["classifier"] = m
        fi = getattr(m, "feature_importances_", None)
    else:
        raise ValueError(f"Task '{task}' cannot be trained in this build")
    if fi is not None:
        metrics["feature_importance"] = dict(sorted(((f, round(float(v), 4)) for f, v in zip(FEATURES, fi)), key=lambda x: -x[1])[:8])
    metrics["caveat"] = ("Evaluated on SYNTHETIC data only — not evidence of field performance."
                         if "SYNTHETIC" in metrics["data_source"] else "Evaluate on independent real farm data before relying on it.")
    path = settings.STORAGE_DIR / "models" / f"{mv.id}.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path)
    mv.artifact_path = str(path.relative_to(settings.STORAGE_DIR))
    mv.metrics = metrics
    mv.training_info = {"dataset": dv.dataset.name, "dataset_version": dv.version_number, "rows": len(df),
                        "features": FEATURES, "algorithm_label": ALGORITHMS.get(mv.algorithm, mv.algorithm)}
    mv.status, mv.trained_at = "trained", utcnow()


def train_in_background(version_id: str):
    def run():
        db = SessionLocal()
        try:
            mv = db.get(MLModelVersion, version_id)
            try:
                train_version(db, mv)
            except Exception as e:
                log.exception("training failed")
                mv.status, mv.notes = "failed", f"{type(e).__name__}: {e}"
            db.commit()
        finally:
            db.close()
    threading.Thread(target=run, daemon=True).start()


# ------------------------------------------------------------------------------------------ serving
_cache: dict[str, dict] = {}


def deployed_version(db: Session, task: str) -> MLModelVersion | None:
    return db.scalar(select(MLModelVersion).join(MLModel).where(MLModel.task == task, MLModelVersion.status == "deployed"))


def _load(mv: MLModelVersion) -> dict:
    if mv.id not in _cache:
        _cache[mv.id] = joblib.load(settings.STORAGE_DIR / mv.artifact_path)
    return _cache[mv.id]


def model_status(db: Session) -> dict:
    out = {}
    for task, label in TASKS.items():
        mv = deployed_version(db, task)
        out[task] = {"label": label, "available": mv is not None,
                     "version_id": mv.id if mv else None, "algorithm": mv.algorithm if mv else None,
                     "model_name": mv.model.name if mv else None, "version": mv.version if mv else None,
                     "trained_on": (mv.training_info or {}).get("dataset") if mv else None,
                     "caveat": (mv.metrics or {}).get("caveat") if mv else "No validated model is deployed for this task."}
    return out


def predict_for_tank(db: Session, tank: Tank, readings: list[SensorReading], aerator_on: bool) -> dict:
    """Returns forecast/risk if models are deployed; otherwise explicit 'not available'."""
    res = {"do_forecast": None, "risk": None, "forecast_model": None, "risk_model": None}
    f = features_live(tank, readings, aerator_on)
    if f is None:
        res["reason"] = "No valid current DO reading"
        return res
    x = _matrix([f])
    fm = deployed_version(db, "do_forecast")
    if fm and fm.artifact_path:
        art = _load(fm)
        res["do_forecast"] = {h: round(float(np.clip(art["regressors"][h].predict(x)[0], 0, 25)), 2) for h in HORIZONS}
        res["forecast_model"] = {"id": fm.id, "name": fm.model.name, "version": fm.version}
    rm = deployed_version(db, "risk_classification")
    if rm and rm.artifact_path:
        clf = _load(rm)["classifier"]
        proba = clf.predict_proba(x)[0]
        i = int(np.argmax(proba))
        res["risk"] = {"level": str(clf.classes_[i]), "confidence": round(float(proba[i]), 3)}
        res["risk_model"] = {"id": rm.id, "name": rm.model.name, "version": rm.version}
    return res


def store_prediction(db: Session, tank: Tank, reading: SensorReading, pred: dict, contributing: list, recs: list):
    if not pred.get("do_forecast") and not pred.get("risk"):
        return None
    fc = pred.get("do_forecast") or {}
    p = Prediction(tank_id=tank.id, model_version_id=(pred.get("forecast_model") or pred.get("risk_model") or {}).get("id"),
                   based_on_reading_ts=reading.ts, do_15=fc.get(15), do_30=fc.get(30), do_60=fc.get(60),
                   risk_level=(pred.get("risk") or {}).get("level"), risk_confidence=(pred.get("risk") or {}).get("confidence"),
                   contributing=contributing, recommendations=recs, data_source=reading.source)
    db.add(p)
    return p
