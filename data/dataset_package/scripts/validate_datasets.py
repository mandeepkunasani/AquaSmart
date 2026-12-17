"""
Validate every AquaSmart dataset and write a data-quality report.

    python validate_datasets.py --data ../data --docs ../docs

Outputs:
  docs/03_Data_Validation_Report.md        human-readable report
  docs/03_Data_Validation_Report.html      same, with charts (self-contained)
  data/preview/validation_results.json     machine-readable results (used by the app's Dataset Centre)
  data/preview/summary_statistics.csv      per-column summary statistics for every dataset
"""
from __future__ import annotations

import argparse
import base64
import io
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Physically plausible ranges (unit sanity) — values outside are INVALID, not merely "risky".
PHYS = {
    "Water_Temperature_C": (0, 45), "Dissolved_Oxygen_MG_L": (0, 25), "pH": (0, 14), "Turbidity_NTU": (0, 1000),
    "Salinity_PPT": (0, 45), "Ammonia_MG_L": (0, 20), "Nitrite_MG_L": (0, 20), "Water_Level_CM": (0, 400),
    "Feeding_Quantity_G": (0, 1e6), "Mortality_Count": (0, 1e6), "Weather_Temperature_C": (5, 50),
    "Rainfall_MM": (0, 200), "Aerator_Runtime_Min": (0, 24 * 60), "Power_Consumption_WH": (0, 5000),
    "Estimated_Biomass_KG": (0, 1e5), "Air_Temperature_C": (5, 50), "Relative_Humidity_Pct": (0, 100),
    "Wind_Speed_M_S": (0, 60), "Cloud_Cover_Fraction": (0, 1), "Solar_Radiation_W_M2": (0, 1400),
}
SENSOR_FAULT_EXPECTED = {"Disconnected", "Stuck_Value", "Drift", "Outlier", "Missing_Data"}


def _img(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def generic_checks(name: str, df: pd.DataFrame, id_col: str, label_cols: list[str]) -> dict:
    r = {"dataset": name, "rows": int(len(df)), "columns": int(df.shape[1])}
    r["duplicate_rows"] = int(df.duplicated().sum())
    r["duplicate_ids"] = int(df[id_col].duplicated().sum())
    miss = df.isna().sum()
    r["missing_values"] = {c: int(v) for c, v in miss.items() if v > 0}
    invalid, flagged = {}, {}
    fault_rows = df["Sensor_Status"].ne("Normal") if "Sensor_Status" in df.columns else pd.Series(False, index=df.index)
    for c, (lo, hi) in PHYS.items():
        if c in df.columns:
            out = df[c].notna() & ((df[c] < lo) | (df[c] > hi))
            if (out & ~fault_rows).any():
                invalid[c] = int((out & ~fault_rows).sum())
            if (out & fault_rows).any():
                flagged[c] = int((out & fault_rows).sum())
    r["physically_invalid_values"] = invalid                 # unexplained -> must be zero
    r["out_of_range_in_flagged_fault_rows"] = flagged         # injected sensor outliers -> expected
    r["class_distribution"] = {c: df[c].value_counts(dropna=False).to_dict() for c in label_cols if c in df.columns}
    if "Data_Source" in df.columns:
        r["data_source_values"] = sorted(df["Data_Source"].unique().tolist())
        r["all_rows_marked_synthetic"] = bool((df["Data_Source"] == "SYNTHETIC").all())
    return r


def wq_checks(df: pd.DataFrame, name: str, splits: bool) -> dict:
    r = generic_checks(name, df, "Record_ID", ["Risk_Level", "Anomaly_Label", "Sensor_Status", "Aerator_Status",
                                                "Aerator_Mode", "Feeding_Status", "Species", "Data_Split"])
    df = df.copy()
    df["Timestamp"] = pd.to_datetime(df["Timestamp"])
    temporal, leak = {}, {}
    for tank, g in df.groupby("Tank_ID"):
        g = g.sort_values("Timestamp")
        d = g["Timestamp"].diff().dropna()
        temporal[tank] = dict(rows=int(len(g)), start=str(g["Timestamp"].min()), end=str(g["Timestamp"].max()),
                              monotonic=bool(g["Timestamp"].is_monotonic_increasing),
                              irregular_intervals=int((d != pd.Timedelta(minutes=15)).sum()),
                              duplicate_timestamps=int(g["Timestamp"].duplicated().sum()))
        # forecast targets must equal the future validated reading (shift check) -> proves they are future values
        do = g["Dissolved_Oxygen_MG_L"]
        valid = do.where(~g["Sensor_Status"].isin(["Disconnected", "Stuck_Value", "Drift"]) |
                         g["Sensor_Status"].isna())
        mism = 0
        for col, h in (("DO_Forecast_15M", 1), ("DO_Forecast_30M", 2), ("DO_Forecast_60M", 4)):
            fut = do.shift(-h)
            both = g[col].notna()
            mism += int((np.abs(g.loc[both, col] - fut[both]) > 1e-9).sum())
        # DO_Change_Rate must only use the past
        cr = (do - do.shift(1)).round(3)
        cr_bad = int((~np.isclose(cr.fillna(-999), g["DO_Change_Rate"].fillna(-999))).sum())
        leak[tank] = dict(forecast_target_mismatch=mism, change_rate_uses_future=cr_bad,
                          forecast_last_rows_empty=bool(g["DO_Forecast_60M"].tail(4).isna().all()))
        if splits:
            order = {"Train": 0, "Purged_Gap": 1, "Validation": 2, "Test": 4}
            seq = g["Data_Split"].map(order).to_numpy()
            tr = g[g.Data_Split == "Train"]["Timestamp"]
            va = g[g.Data_Split == "Validation"]["Timestamp"]
            te = g[g.Data_Split == "Test"]["Timestamp"]
            gap1 = (va.min() - tr.max()) / pd.Timedelta(minutes=15)
            gap2 = (te.min() - va.max()) / pd.Timedelta(minutes=15)
            leak[tank].update(train_before_validation=bool(tr.max() < va.min()),
                              validation_before_test=bool(va.max() < te.min()),
                              steps_between_train_and_val=int(gap1), steps_between_val_and_test=int(gap2),
                              max_forecast_horizon_steps=4,
                              no_target_crosses_boundary=bool(gap1 > 4 and gap2 > 4),
                              split_order_monotonic=bool(np.all(np.diff(seq) >= 0)))
    r["temporal_consistency"] = temporal
    r["leakage_checks"] = leak
    r["species_distribution"] = df["Species"].value_counts().to_dict()
    r["species_group_distribution"] = df["Species_Group"].value_counts().to_dict()
    r["sensor_fault_rows_pct"] = round(float((df["Sensor_Status"] != "Normal").mean() * 100), 2)
    # unit consistency: shrimp should be brackish, fish freshwater
    sal = df.groupby("Species_Group")["Salinity_PPT"].median().round(2).to_dict()
    r["unit_consistency"] = {"median_salinity_by_group_ppt": sal,
                             "fish_freshwater_ok": bool(sal.get("Fish", 0) < 3),
                             "shrimp_brackish_ok": bool(5 < sal.get("Shrimp", 0) < 35),
                             "do_mg_per_l_range_ok": bool(df["Dissolved_Oxygen_MG_L"].dropna().between(0, 25).mean() > 0.99)}
    return r


def summary_stats(name: str, df: pd.DataFrame) -> pd.DataFrame:
    num = df.select_dtypes("number")
    s = num.describe().T
    s["missing"] = num.isna().sum()
    s.insert(0, "dataset", name)
    s.index.name = "column"
    return s.reset_index()


def charts(main: pd.DataFrame, fault: pd.DataFrame) -> dict:
    out = {}
    m = main.copy()
    m["Timestamp"] = pd.to_datetime(m["Timestamp"])
    fig, axes = plt.subplots(2, 1, figsize=(11, 6.6), sharex=False)
    fig.subplots_adjust(hspace=0.45)
    for ax, tank in zip(axes, ["FISH_TANK_01", "SHRIMP_TANK_01"]):
        g = m[m.Tank_ID == tank].iloc[96 * 8: 96 * 12]
        ax.plot(g["Timestamp"], g["Dissolved_Oxygen_MG_L"], color="#0b4f6c", lw=1.4, label="Observed DO (mg/L)")
        on = g["Aerator_Status"].ne("OFF")
        ax.fill_between(g["Timestamp"], 0, g["Dissolved_Oxygen_MG_L"].max() * 1.05, where=on, color="#20a39e", alpha=0.15,
                        step="mid", label="Aerator ON")
        ax.set_title(f"{tank} — 4 days of SYNTHETIC DO with aerator activity", fontsize=10, loc="left")
        ax.set_ylabel("mg/L")
        ax.legend(loc="upper right", fontsize=8, frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
    out["do_timeseries"] = _img(fig)

    fig, ax = plt.subplots(figsize=(7, 3.2))
    order = ["Normal", "Warning", "High_Risk", "Critical"]
    ct = main.groupby(["Species_Group", "Risk_Level"]).size().unstack().reindex(columns=order).fillna(0)
    x = np.arange(len(order))
    for i, (grp, color) in enumerate(zip(ct.index, ["#0b4f6c", "#20a39e"])):
        ax.bar(x + (i - 0.5) * 0.38, ct.loc[grp], 0.38, label=grp, color=color)
    ax.set_xticks(x, order)
    ax.set_title("Risk_Level distribution by species group", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    out["risk_dist"] = _img(fig)

    fig, ax = plt.subplots(figsize=(7, 3.2))
    vc = fault["Fault_Label"].value_counts()
    ax.barh(vc.index[::-1], vc.values[::-1], color="#0b4f6c")
    ax.set_title("Sensor-fault dataset class balance", fontsize=10, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    out["fault_dist"] = _img(fig)
    return out


def md_section(r: dict) -> str:
    lines = [f"## {r['dataset']}", "", f"- Rows: **{r['rows']:,}**  |  Columns: **{r['columns']}**",
             f"- Duplicate rows: **{r['duplicate_rows']}**  |  Duplicate IDs: **{r['duplicate_ids']}**"]
    if "all_rows_marked_synthetic" in r:
        lines.append(f"- All rows marked `Data_Source = SYNTHETIC`: **{r['all_rows_marked_synthetic']}**")
    lines.append(f"- Physically invalid values in rows NOT flagged as sensor faults: **{r['physically_invalid_values'] or 'none'}**")
    if r.get("out_of_range_in_flagged_fault_rows"):
        lines.append(f"- Out-of-range readings inside rows flagged as sensor faults (intentional injected outliers): {r['out_of_range_in_flagged_fault_rows']}")
    if r["missing_values"]:
        lines.append("- Missing values (intentional — sensor faults / undefined targets):")
        for c, v in r["missing_values"].items():
            lines.append(f"  - `{c}`: {v:,} ({v / r['rows'] * 100:.2f} %)")
    else:
        lines.append("- Missing values: none")
    for c, dist in r["class_distribution"].items():
        tot = sum(dist.values())
        lines.append(f"- `{c}` distribution: " + ", ".join(f"{k}: {v:,} ({v / tot * 100:.1f}%)" for k, v in dist.items()))
    if "temporal_consistency" in r:
        bad = {t: v for t, v in r["temporal_consistency"].items() if v["irregular_intervals"] or not v["monotonic"] or v["duplicate_timestamps"]}
        lines.append(f"- Temporal consistency: {len(r['temporal_consistency'])} tanks, 15-min regular, monotonic -> "
                     f"**{'PASS' if not bad else 'FAIL ' + str(bad)}**")
        lk = r["leakage_checks"]
        ok = all(v["forecast_target_mismatch"] == 0 and v["change_rate_uses_future"] == 0 for v in lk.values())
        lines.append(f"- Forecast targets equal future readings; DO_Change_Rate uses only past -> **{'PASS' if ok else 'FAIL'}**")
        if any("no_target_crosses_boundary" in v for v in lk.values()):
            ok2 = all(v.get("no_target_crosses_boundary") and v.get("train_before_validation") and v.get("validation_before_test") for v in lk.values())
            lines.append(f"- Chronological split with purge gap > forecast horizon (per tank) -> **{'PASS' if ok2 else 'FAIL'}**")
        lines.append(f"- Unit consistency: {r['unit_consistency']}")
        lines.append(f"- Rows with a non-Normal Sensor_Status: {r['sensor_fault_rows_pct']} %")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--docs", default=str(Path(__file__).resolve().parent.parent / "docs"))
    a = ap.parse_args()
    D, docs = Path(a.data), Path(a.docs)

    main_df = pd.read_csv(D / "main/AquaSmart_Aquaculture_Water_Quality_10000.csv")
    fish = pd.read_csv(D / "main/AquaSmart_Fish_Water_Quality_5000.csv")
    shrimp = pd.read_csv(D / "main/AquaSmart_Shrimp_Water_Quality_5000.csv")
    add = pd.read_csv(D / "additional/AquaSmart_WQ_Additional_Test_2880.csv")
    aer = pd.read_csv(D / "additional/AquaSmart_Aerator_Performance.csv")
    flt = pd.read_csv(D / "additional/AquaSmart_Sensor_Fault_Detection_3000.csv")
    fm = pd.read_csv(D / "additional/AquaSmart_Feeding_Mortality_Daily.csv")
    wx = pd.read_csv(D / "additional/AquaSmart_Weather_Hourly_2400.csv")

    results = [
        wq_checks(main_df, "Main water quality (10,000)", True),
        wq_checks(fish, "Fish subset (5,000)", True),
        wq_checks(shrimp, "Shrimp subset (5,000)", True),
        wq_checks(add, "Additional external test set", False),
        generic_checks("Aerator performance sessions", aer, "Session_ID",
                       ["Trigger_Mode", "Aerator_Recommended", "Aerator_Activated", "DO_Recovery_Achieved", "Fault_Status", "Species_Group"]),
        generic_checks("Sensor fault detection windows", flt, "Window_ID", ["Fault_Label", "Parameter", "Species_Group"]),
        generic_checks("Feeding and mortality (daily)", fm, "Record_ID", ["Feeding_Response", "Species_Group"]),
        generic_checks("Weather (hourly)", wx, "Weather_ID", ["Rainy_Day"]),
    ]
    # cross-dataset checks
    xchk = {
        "main_equals_fish_plus_shrimp": bool(len(main_df) == len(fish) + len(shrimp)),
        "fish_shrimp_balance": main_df["Species_Group"].value_counts().to_dict(),
        "main_and_additional_tanks_disjoint": bool(set(main_df.Tank_ID).isdisjoint(add.Tank_ID)),
        "sensor_fault_classes_complete": bool(SENSOR_FAULT_EXPECTED | {"Normal"} == set(flt.Fault_Label)),
        "aerator_rows_ge_2000": bool(len(aer) >= 2000), "sensor_fault_rows_ge_2000": bool(len(flt) >= 2000),
        "feeding_rows_ge_1000": bool(len(fm) >= 1000), "weather_rows_ge_2000": bool(len(wx) >= 2000),
        "main_rows_ge_10000": bool(len(main_df) >= 10000),
    }
    all_ok = all(v for k, v in xchk.items() if isinstance(v, bool))
    all_ok &= all(r["duplicate_ids"] == 0 and r["duplicate_rows"] == 0 and not r["physically_invalid_values"] for r in results)
    for r in results[:4]:
        all_ok &= all(v["forecast_target_mismatch"] == 0 and v["change_rate_uses_future"] == 0 for v in r["leakage_checks"].values())

    (D / "preview").mkdir(exist_ok=True)
    payload = {"overall_pass": bool(all_ok), "cross_dataset_checks": xchk, "datasets": results}
    (D / "preview/validation_results.json").write_text(json.dumps(payload, indent=2, default=str))
    pd.concat([summary_stats(n, d) for n, d in [("main", main_df), ("aerator", aer), ("sensor_fault", flt),
                                                  ("feeding_mortality", fm), ("weather", wx), ("additional_test", add)]]
              ).round(4).to_csv(D / "preview/summary_statistics.csv", index=False)

    md = ["# AquaSmart — Data Validation Report", "",
          "> **All datasets in this package are SYNTHETIC.** They were produced by `scripts/generate_datasets.py` and are "
          "suitable only for ML pipeline development and controlled prototype testing. They are not real pond measurements "
          "and do not represent a validated biological distribution.", "",
          f"**Overall automated result: {'PASS' if all_ok else 'FAIL'}**", "", "## Cross-dataset checks", ""]
    md += [f"- `{k}`: **{v}**" for k, v in xchk.items()] + [""]
    md += [md_section(r) for r in results]
    md += ["## Known limitations", "",
           "- Class imbalance is intentional (Critical events are rare in healthy ponds). Use class weights or focal loss; "
           "report macro-F1 / per-class recall rather than accuracy.",
           "- Labels are rule-derived from the species thresholds in `docs/04_ML_Target_Labels.md`, so a classifier will "
           "largely re-learn those rules. Treat risk-model metrics on this data as a pipeline smoke test, not evidence of field performance.",
           "- Sensor-fault ground truth comes from the generator. In production, Sensor_Status must be produced by the fault-detection model or device diagnostics.",
           "- Coefficients (respiration, photosynthesis, aerator SOTR, TAN excretion) are engineering assumptions and must be re-calibrated with real AquaSmart hardware data.",
           ""]
    (docs / "03_Data_Validation_Report.md").write_text("\n".join(md))

    ch = charts(main_df, flt)
    import markdown as _m  # optional
    body = _m.markdown("\n".join(md), extensions=["tables"])
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>AquaSmart Data Validation Report</title>
<style>body{{font-family:Inter,Segoe UI,Arial,sans-serif;max-width:1000px;margin:32px auto;padding:0 20px;color:#14213d;line-height:1.5}}
h1{{color:#0b4f6c}}h2{{color:#0b4f6c;border-bottom:2px solid #20a39e;padding-bottom:4px;margin-top:36px}}
blockquote{{background:#fff7e6;border-left:4px solid #f0a500;margin:0;padding:10px 16px}}code{{background:#eef4f7;padding:1px 4px;border-radius:3px}}
img{{max-width:100%;border:1px solid #e3e8ee;border-radius:8px;margin:8px 0}}</style></head><body>
{body}
<h2>Charts</h2>
<img src="data:image/png;base64,{ch['do_timeseries']}">
<img src="data:image/png;base64,{ch['risk_dist']}">
<img src="data:image/png;base64,{ch['fault_dist']}">
</body></html>"""
    (docs / "03_Data_Validation_Report.html").write_text(html)
    print("overall_pass =", all_ok)


if __name__ == "__main__":
    main()
