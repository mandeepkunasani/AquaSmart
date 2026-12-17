"""
Baseline sanity models on the SYNTHETIC package (not production models).

    python baseline_models.py

- DO_Forecast_60M: persistence baseline vs RandomForest on past-only features
- Risk_Level: RandomForest with class weights (macro-F1)
- Sensor Fault_Label: RandomForest on window features
Writes docs/05_Baseline_Results.md. Results on rule-labelled synthetic data are a
pipeline smoke test, NOT evidence of real-world performance.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import classification_report, f1_score, mean_absolute_error

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"


def wq_features(df):
    df = df.sort_values(["Tank_ID", "Timestamp"]).copy()
    ts = pd.to_datetime(df["Timestamp"])
    df["hour_sin"], df["hour_cos"] = np.sin(2 * np.pi * ts.dt.hour / 24), np.cos(2 * np.pi * ts.dt.hour / 24)
    g = df.groupby("Tank_ID")["Dissolved_Oxygen_MG_L"]
    for k in (1, 2, 4, 8):
        df[f"do_lag{k}"] = g.shift(k)                      # past only
    df["do_roll4"] = g.transform(lambda s: s.rolling(4, min_periods=2).mean())
    df["is_shrimp"] = (df["Species_Group"] == "Shrimp").astype(int)
    df["aer_on"] = (df["Aerator_Status"] == "ON").astype(int)
    df["sensor_ok"] = (df["Sensor_Status"] == "Normal").astype(int)
    return df


FEATS = ["Dissolved_Oxygen_MG_L", "DO_Change_Rate", "do_lag1", "do_lag2", "do_lag4", "do_lag8", "do_roll4", "hour_sin",
         "hour_cos", "Water_Temperature_C", "pH", "Turbidity_NTU", "Salinity_PPT", "Ammonia_MG_L", "Nitrite_MG_L",
         "Estimated_Biomass_KG", "Weather_Temperature_C", "Rainfall_MM", "aer_on", "is_shrimp", "sensor_ok"]


def main():
    out = ["# AquaSmart — Baseline Model Results (SYNTHETIC data)", "",
           "> Smoke-test results only. Labels are rule-generated; do not report these as field performance.", ""]
    m = wq_features(pd.read_csv(D / "main/AquaSmart_Aquaculture_Water_Quality_10000.csv"))
    ext = wq_features(pd.read_csv(D / "additional/AquaSmart_WQ_Additional_Test_2880.csv"))
    X = lambda d: d[FEATS].fillna(-1)

    out += ["## 1. DO forecasting (60 min ahead)", "", "| Split | Persistence MAE | RandomForest MAE | n |", "|---|---|---|---|"]
    tr = m[(m.Data_Split == "Train") & m.DO_Forecast_60M.notna() & m.Dissolved_Oxygen_MG_L.notna()]
    rf = RandomForestRegressor(n_estimators=200, min_samples_leaf=3, n_jobs=-1, random_state=0).fit(X(tr), tr.DO_Forecast_60M)
    for name, d in [("Validation", m[m.Data_Split == "Validation"]), ("Test", m[m.Data_Split == "Test"]), ("External test farm", ext)]:
        d = d[d.DO_Forecast_60M.notna() & d.Dissolved_Oxygen_MG_L.notna()]
        out.append(f"| {name} | {mean_absolute_error(d.DO_Forecast_60M, d.Dissolved_Oxygen_MG_L):.3f} | "
                   f"{mean_absolute_error(d.DO_Forecast_60M, rf.predict(X(d))):.3f} | {len(d)} |")

    out += ["", "## 2. Risk_Level classification", ""]
    tr = m[m.Data_Split == "Train"]
    clf = RandomForestClassifier(n_estimators=300, class_weight="balanced", n_jobs=-1, random_state=0).fit(X(tr), tr.Risk_Level)
    for name, d in [("Test", m[m.Data_Split == "Test"]), ("External test farm", ext)]:
        p = clf.predict(X(d))
        out += [f"**{name}** — macro-F1 = {f1_score(d.Risk_Level, p, average='macro'):.3f}", "", "```",
                classification_report(d.Risk_Level, p, zero_division=0), "```", ""]

    out += ["## 3. Sensor-fault classification", ""]
    f = pd.read_csv(D / "additional/AquaSmart_Sensor_Fault_Detection_3000.csv")
    fx = ["Readings_Received", "Heartbeats_Received", "Std", "Max_Step_Change", "Max_Identical_Run", "Slope_Per_Hour",
          "Last_Minus_Reference"]
    f = f.sort_values("Window_Start")
    cut = int(len(f) * 0.8)
    a, b = f.iloc[:cut], f.iloc[cut:]
    c2 = RandomForestClassifier(n_estimators=300, n_jobs=-1, random_state=0).fit(a[fx].fillna(-1), a.Fault_Label)
    p = c2.predict(b[fx].fillna(-1))
    out += [f"Chronological 80/20 split — macro-F1 = {f1_score(b.Fault_Label, p, average='macro'):.3f}", "", "```",
            classification_report(b.Fault_Label, p, zero_division=0), "```", "",
            "Note: features are scale-dependent across parameters; per-parameter normalisation is recommended for production."]
    (ROOT / "docs/05_Baseline_Results.md").write_text("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
