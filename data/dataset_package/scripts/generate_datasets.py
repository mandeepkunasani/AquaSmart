"""
Generate the complete AquaSmart SYNTHETIC dataset package.

    python generate_datasets.py --out ../data --seed 2026

Every file produced is synthetic (Data_Source = SYNTHETIC). Re-running with the
same seed reproduces byte-identical CSVs.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

from aqua_sim import (SPECIES_PROFILES, STEPS_PER_DAY, TankConfig, add_labels,
                      generate_weather_hourly, simulate_tank, weather_to_15min)

MAIN_COLUMNS = [
    "Record_ID", "Farm_ID", "Tank_ID", "Species", "Culture_Type", "Timestamp", "Culture_Age_Days",
    "Stocking_Count", "Estimated_Biomass_KG", "Water_Temperature_C", "Dissolved_Oxygen_MG_L", "pH",
    "Turbidity_NTU", "Salinity_PPT", "Ammonia_MG_L", "Nitrite_MG_L", "Water_Level_CM",
    "Feeding_Quantity_G", "Feeding_Status", "Mortality_Count", "Weather_Temperature_C", "Rainfall_MM",
    "Aerator_Status", "Aerator_Mode", "Aerator_Runtime_Min", "Power_Consumption_WH", "Sensor_Status",
    "DO_Change_Rate", "DO_Forecast_15M", "DO_Forecast_30M", "DO_Forecast_60M", "Risk_Level",
    "Anomaly_Label", "Data_Source", "Validation_Status",
    # extra columns (documented in the data dictionary)
    "Species_Group", "Current_Population_Est", "Aerator_ID", "Data_Split",
]
ROWS_PER_TANK = 2500
PURGE_STEPS = 4          # 60 min: longest forecast horizon -> no target crosses a split boundary


def chronological_split(g: pd.DataFrame) -> pd.Series:
    n = len(g)
    t_end, v_end = int(n * 0.70), int(n * 0.85)
    lab = np.array(["Train"] * n, dtype=object)
    lab[t_end:v_end] = "Validation"
    lab[v_end:] = "Test"
    lab[t_end - PURGE_STEPS:t_end] = "Purged_Gap"
    lab[v_end - PURGE_STEPS:v_end] = "Purged_Gap"
    return pd.Series(lab, index=g.index)


def finalize_wq(df: pd.DataFrame, id_prefix: str, with_split: bool) -> pd.DataFrame:
    df = df.sort_values(["Species_Group", "Tank_ID", "Timestamp"]).reset_index(drop=True)
    df["Record_ID"] = [f"{id_prefix}-{i + 1:06d}" for i in range(len(df))]
    df["Data_Source"] = "SYNTHETIC"
    df["Validation_Status"] = "Unverified_Synthetic"
    if with_split:
        df["Data_Split"] = df.groupby("Tank_ID", group_keys=False).apply(chronological_split)
    else:
        df["Data_Split"] = "External_Test"
    df["Timestamp"] = df["Timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return df


def build_main(w15, seed):
    tanks = [
        TankConfig("FARM_SYN_001", "FISH_TANK_01", "FISH_ROHU", "2026-06-10", 27, seed + 1, "AER_FISH_01",
                   plankton_crash_day=12, aerator_fault_day=19, heatwave_day=5, extra_aerator_fault_days=(10,)),
        TankConfig("FARM_SYN_001", "FISH_TANK_02", "FISH_TILAPIA", "2026-06-10", 27, seed + 2, "AER_FISH_02",
                   plankton_crash_day=20, aerator_fault_day=8, heatwave_day=14, extra_aerator_fault_days=(23,)),
        TankConfig("FARM_SYN_001", "SHRIMP_TANK_01", "SHRIMP_VANNAMEI", "2026-06-10", 27, seed + 3, "AER_SHRIMP_01",
                   plankton_crash_day=9, aerator_fault_day=21, heatwave_day=15, extra_aerator_fault_days=(4,)),
        TankConfig("FARM_SYN_001", "SHRIMP_TANK_02", "SHRIMP_VANNAMEI", "2026-06-10", 27, seed + 4, "AER_SHRIMP_02",
                   plankton_crash_day=17, aerator_fault_day=6, heatwave_day=3, stocked_override=30000, age_override=55, extra_aerator_fault_days=(13,)),
    ]
    frames = [simulate_tank(c, w15).iloc[:ROWS_PER_TANK] for c in tanks]
    return add_labels(pd.concat(frames, ignore_index=True))


def build_extended(w15, seed):
    """16 tanks x 90 days across 4 farms — source for auxiliary datasets."""
    rng = np.random.default_rng(seed + 100)
    cfgs = []
    keys = ["FISH_ROHU", "FISH_TILAPIA", "SHRIMP_VANNAMEI", "SHRIMP_VANNAMEI"]
    for f in range(4):
        for t in range(4):
            key = keys[t]
            P = SPECIES_PROFILES[key]
            grp = P["group"].upper()
            cfgs.append(TankConfig(
                f"FARM_SYN_{f + 2:03d}", f"{grp}_TANK_F{f + 2}_{t + 1:02d}", key, "2026-06-03", 90,
                seed + 200 + f * 10 + t, f"AER_F{f + 2}_{t + 1:02d}",
                plankton_crash_day=int(rng.integers(5, 85)), aerator_fault_day=int(rng.integers(5, 85)),
                heatwave_day=int(rng.integers(5, 85)),
                extra_aerator_fault_days=(int(rng.integers(5, 85)), int(rng.integers(5, 85))),
                stocked_override=int(P["stocked"] * rng.uniform(0.8, 1.25)),
                age_override=int(P["start_age"] + rng.integers(-15, 16))))
    frames = [simulate_tank(c, w15) for c in cfgs]
    return add_labels(pd.concat(frames, ignore_index=True))


def build_additional_test(w15, seed):
    cfgs = [
        TankConfig("FARM_SYN_006", "FISH_TANK_X1", "FISH_ROHU", "2026-08-20", 15, seed + 900, "AER_X_01",
                   plankton_crash_day=6, aerator_fault_day=11, heatwave_day=2),
        TankConfig("FARM_SYN_006", "SHRIMP_TANK_X1", "SHRIMP_VANNAMEI", "2026-08-20", 15, seed + 901, "AER_X_02",
                   plankton_crash_day=9, aerator_fault_day=4, heatwave_day=12),
    ]
    return add_labels(pd.concat([simulate_tank(c, w15) for c in cfgs], ignore_index=True))


# ---------------------------------------------------------------------------
# Aerator performance (session level)
# ---------------------------------------------------------------------------
def build_aerator_sessions(ext: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for tank, g in ext.groupby("Tank_ID", sort=False):
        g = g.reset_index(drop=True)
        P = SPECIES_PROFILES[g["_profile"].iloc[0]]
        normal_low = P["bands"]["Dissolved_Oxygen_MG_L"]["low"][0]
        ctrl = P["ctrl"]
        on = g["Aerator_Status"].ne("OFF").to_numpy()
        do = g["Dissolved_Oxygen_MG_L"].to_numpy(dtype=float)
        valid = (g["_fault_param"].ne("Dissolved_Oxygen_MG_L") & g["Sensor_Status"].ne("Disconnected")).to_numpy()
        i = 0
        n = len(g)
        while i < n:
            if not on[i]:
                i += 1
                continue
            j = i
            while j < n and on[j]:
                j += 1
            s, e = i, j - 1
            pre = s - 1 if s > 0 else s
            do_start = do[pre] if valid[pre] else np.nan
            prev2 = do[pre - 1] if pre > 0 and valid[pre - 1] else np.nan
            rate = do_start - prev2 if not (math.isnan(do_start) or math.isnan(prev2)) else np.nan
            win = [k for k in range(s, min(s + 4, n)) if valid[k]]
            seg_valid = [do[k] for k in range(s, e + 1) if valid[k]]
            after = lambda h: do[s + h - 1] if s + h - 1 < n and valid[s + h - 1] else np.nan
            fault_steps = int(g.loc[s:e, "Aerator_Status"].eq("FAULT").sum())
            recommended = (not math.isnan(do_start)) and (do_start < ctrl["on"] or
                                                          (do_start < ctrl["predictive_on"] and not math.isnan(rate) and rate <= -0.15))
            if math.isnan(do_start):
                recovery = "Unknown_Sensor_Invalid"
            elif do_start >= normal_low:
                recovery = "Not_Applicable"
            else:
                recovery = "Yes" if any(do[k] >= normal_low for k in win) else "No"
            first = g.loc[s]
            rows.append(dict(
                Farm_ID=first["Farm_ID"], Tank_ID=tank, Species=first["Species"], Species_Group=first["Species_Group"],
                Aerator_ID=first["Aerator_ID"], Aerator_Type=first["Aerator_Type"], Power_Rating_W=first["Aerator_Power_W"],
                Start_Timestamp=first["Timestamp"].strftime("%Y-%m-%d %H:%M:%S"),
                End_Timestamp=(g.loc[e, "Timestamp"] + pd.Timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S"),
                Start_Hour=int(first["Timestamp"].hour), Trigger_Mode=first["Aerator_Mode"],
                Water_Temperature_C_Start=first["Water_Temperature_C"], Estimated_Biomass_KG=first["Estimated_Biomass_KG"],
                Culture_Age_Days=first["Culture_Age_Days"],
                DO_At_Start=round(do_start, 2) if not math.isnan(do_start) else np.nan,
                DO_Change_Rate_At_Start=round(rate, 3) if not math.isnan(rate) else np.nan,
                DO_Min_During=round(min(seg_valid), 2) if seg_valid else np.nan,
                DO_After_15M=after(1), DO_After_30M=after(2), DO_After_60M=after(4),
                DO_At_End=do[e] if valid[e] else np.nan,
                Runtime_Min=(e - s + 1) * 15, Energy_WH=round(first["Aerator_Power_W"] * (e - s + 1) * 0.25, 1),
                Fault_Steps=fault_steps, Fault_Status="Motor_Trip" if fault_steps else "None",
                Aerator_Recommended=bool(recommended), Aerator_Activated=bool(first["Aerator_Status"] != "FAULT"),
                DO_Recovery_Achieved=recovery))
            i = j
    df = pd.DataFrame(rows)
    df.insert(0, "Session_ID", [f"AQS-SYN-AER-{i + 1:06d}" for i in range(len(df))])
    df["Data_Source"] = "SYNTHETIC"
    df["Validation_Status"] = "Unverified_Synthetic"
    return df


# ---------------------------------------------------------------------------
# Sensor-fault windows (balanced, labelled by construction)
# ---------------------------------------------------------------------------
FAULT_PARAMS = {"Dissolved_Oxygen_MG_L": ("DO", 0.05, 6.0, (0.6, 1.8)), "pH": ("PH", 0.02, 2.0, (0.25, 0.6)),
                "Water_Temperature_C": ("TEMP", 0.08, 12.0, (1.0, 2.5)), "Turbidity_NTU": ("TURB", 0.8, 90.0, (12.0, 30.0)),
                "Salinity_PPT": ("SAL", 0.08, 8.0, (1.5, 4.0))}
FAULT_MIX = [("Normal", 0.35), ("Disconnected", 0.13), ("Stuck_Value", 0.13), ("Drift", 0.13),
             ("Outlier", 0.13), ("Missing_Data", 0.13)]
WIN = 8


def build_sensor_faults(ext: pd.DataFrame, n_windows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 300)
    kinds = [k for k, _ in FAULT_MIX]
    probs = [p for _, p in FAULT_MIX]
    tanks = {t: g.reset_index(drop=True) for t, g in ext.groupby("Tank_ID", sort=False)}
    tank_ids = list(tanks)
    rows = []
    for w in range(n_windows):
        tank = tank_ids[int(rng.integers(len(tank_ids)))]
        g = tanks[tank]
        param = list(FAULT_PARAMS)[int(rng.integers(len(FAULT_PARAMS)))]
        code, sd, spike, drift_rng = FAULT_PARAMS[param]
        s = int(rng.integers(0, len(g) - WIN))
        truth = g.loc[s:s + WIN - 1, "_true_" + param].to_numpy(dtype=float)
        vals = truth + rng.normal(0, sd, WIN)
        heartbeat = np.ones(WIN, dtype=int)
        label = str(rng.choice(kinds, p=probs))
        if label == "Disconnected":
            k = int(rng.integers(3, WIN))           # last k readings lost together with heartbeat
            vals[-k:] = np.nan
            heartbeat[-k:] = 0
        elif label == "Missing_Data":
            for k in rng.choice(np.arange(1, WIN), size=int(rng.integers(1, 3)), replace=False):
                vals[k] = np.nan                    # device alive (heartbeat present) but parameter missing
        elif label == "Stuck_Value":
            k = int(rng.integers(0, 3))
            vals[k:] = round(vals[k], 2)
        elif label == "Drift":
            mag = rng.uniform(*drift_rng) * rng.choice([-1, 1])
            vals += mag * np.linspace(0, 1, WIN)
        elif label == "Outlier":
            k = int(rng.integers(1, WIN - 1))
            vals[k] += spike * rng.uniform(0.7, 1.3) * (1 if param == "Turbidity_NTU" else rng.choice([-1, 1]))
        vals = np.where(np.isnan(vals), np.nan, np.round(np.maximum(vals, 0.0), 3))
        ref = round(float(truth[-1] + rng.normal(0, sd * 2)), 3)     # handheld reference meter at window end
        present = vals[~np.isnan(vals)]
        diffs = np.abs(np.diff(present)) if present.size > 1 else np.array([np.nan])
        # longest run of exactly identical consecutive readings
        run = best = 1
        for a, b in zip(present[:-1], present[1:]):
            run = run + 1 if a == b else 1
            best = max(best, run)
        slope = np.polyfit(np.arange(WIN)[~np.isnan(vals)], present, 1)[0] * 4 if present.size >= 3 else np.nan
        row = dict(Window_ID=f"AQS-SYN-SFW-{w + 1:06d}", Farm_ID=g.loc[s, "Farm_ID"], Tank_ID=tank,
                   Species_Group=g.loc[s, "Species_Group"], Sensor_ID=f"{code}_{tank}", Parameter=param,
                   Window_Start=g.loc[s, "Timestamp"].strftime("%Y-%m-%d %H:%M:%S"),
                   Window_End=g.loc[s + WIN - 1, "Timestamp"].strftime("%Y-%m-%d %H:%M:%S"),
                   Readings_Expected=WIN, Readings_Received=int((~np.isnan(vals)).sum()),
                   Heartbeats_Received=int(heartbeat.sum()))
        for k in range(WIN):
            row[f"R{k + 1}"] = vals[k]
        row.update(Mean=np.round(np.mean(present), 4) if present.size else np.nan,
                   Std=np.round(np.std(present), 4) if present.size else np.nan,
                   Min=present.min() if present.size else np.nan, Max=present.max() if present.size else np.nan,
                   Max_Step_Change=np.round(np.nanmax(diffs), 4) if present.size > 1 else np.nan,
                   Max_Identical_Run=best if present.size else 0,
                   Slope_Per_Hour=np.round(slope, 4) if not (isinstance(slope, float) and math.isnan(slope)) else np.nan,
                   Reference_Reading=ref,
                   Last_Minus_Reference=np.round(present[-1] - ref, 4) if present.size else np.nan,
                   Fault_Label=label, Data_Source="SYNTHETIC", Validation_Status="Unverified_Synthetic")
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Feeding & mortality (daily)
# ---------------------------------------------------------------------------
def build_feeding_daily(ext: pd.DataFrame) -> pd.DataFrame:
    e = ext.copy()
    e["Date"] = e["Timestamp"].dt.date
    out = []
    for (tank, date), g in e.groupby(["Tank_ID", "Date"], sort=False):
        P = SPECIES_PROFILES[g["_profile"].iloc[0]]
        fed = g[g["Feeding_Status"] != "Not_Scheduled"]
        do_true = g["_true_Dissolved_Oxygen_MG_L"]
        skipped = int((fed["Feeding_Status"] == "Skipped_Low_DO").sum())
        reduced = int((fed["Feeding_Status"] == "Reduced").sum())
        min_do = float(do_true.min())
        max_tan = float(g["_true_Ammonia_MG_L"].max())
        planned = float(g["Estimated_Biomass_KG"].iloc[0] * 1000 * P["feed_pct"])
        if skipped or max_tan > P["bands"]["Ammonia_MG_L"]["high"][1] or min_do < P["ctrl"]["critical"]:
            response, waste = "Poor", 0.15
        elif reduced >= 2 or min_do < P["bands"]["Dissolved_Oxygen_MG_L"]["low"][1]:
            response, waste = "Moderate", 0.08
        else:
            response, waste = "Good", 0.03
        actual = float(fed["Feeding_Quantity_G"].sum())
        out.append(dict(Farm_ID=g["Farm_ID"].iloc[0], Tank_ID=tank, Species=g["Species"].iloc[0],
                        Species_Group=g["Species_Group"].iloc[0], Date=str(date),
                        Culture_Age_Days=int(g["Culture_Age_Days"].iloc[0]), Stocking_Count=int(g["Stocking_Count"].iloc[0]),
                        Population_Start=int(g["Current_Population_Est"].iloc[0]),
                        Population_End=int(g["Current_Population_Est"].iloc[-1]),
                        Estimated_Biomass_KG=float(g["Estimated_Biomass_KG"].iloc[-1]),
                        Feed_Rate_Pct_Biomass=round(P["feed_pct"] * 100, 2), Planned_Feed_G=round(planned, 1),
                        Actual_Feed_G=round(actual, 1), Feedings_Scheduled=len(fed),
                        Feedings_Completed=int((fed["Feeding_Status"] == "Fed").sum()),
                        Feedings_Reduced=reduced, Feedings_Skipped=skipped, Feeding_Response=response,
                        Estimated_Wastage_G=round(actual * waste, 1),
                        Estimated_Consumption_G=round(actual * (1 - waste), 1),
                        Min_DO_MG_L=round(min_do, 2), Mean_Water_Temperature_C=round(float(g["_true_Water_Temperature_C"].mean()), 2),
                        Max_Ammonia_MG_L=round(max_tan, 3),
                        Low_DO_Minutes=int((do_true < P["bands"]["Dissolved_Oxygen_MG_L"]["low"][0]).sum() * 15),
                        Aerator_Runtime_Min=int(g["Aerator_Status"].ne("OFF").sum() * 15),
                        Mortality_Count=int(g["Mortality_Count"].sum())))
    df = pd.DataFrame(out)
    df["Cumulative_Mortality"] = df.groupby("Tank_ID")["Mortality_Count"].cumsum()
    df["Survival_Rate_Pct"] = (df["Population_End"] / df["Stocking_Count"] * 100).round(2)
    df.insert(0, "Record_ID", [f"AQS-SYN-FM-{i + 1:06d}" for i in range(len(df))])
    df["Data_Source"] = "SYNTHETIC"
    df["Validation_Status"] = "Unverified_Synthetic"
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    out = Path(a.out)
    for sub in ("main", "splits", "additional", "image_metadata", "preview"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    print("weather ...")
    wh = generate_weather_hourly("2026-06-01", 100, a.seed)
    w15 = weather_to_15min(wh)
    weather = wh.copy()
    weather.insert(0, "Weather_ID", [f"AQS-SYN-WX-{i + 1:06d}" for i in range(len(weather))])
    weather["Timestamp"] = weather["Timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    weather["Data_Source"] = "SYNTHETIC"
    weather["Validation_Status"] = "Unverified_Synthetic"
    weather.to_csv(out / "additional/AquaSmart_Weather_Hourly_2400.csv", index=False)

    print("main water-quality dataset ...")
    main_df = finalize_wq(build_main(w15, a.seed), "AQS-SYN-WQ", with_split=True)[MAIN_COLUMNS]
    main_df.to_csv(out / "main/AquaSmart_Aquaculture_Water_Quality_10000.csv", index=False)
    main_df[main_df.Species_Group == "Fish"].to_csv(out / "main/AquaSmart_Fish_Water_Quality_5000.csv", index=False)
    main_df[main_df.Species_Group == "Shrimp"].to_csv(out / "main/AquaSmart_Shrimp_Water_Quality_5000.csv", index=False)
    for split in ("Train", "Validation", "Test"):
        main_df[main_df.Data_Split == split].to_csv(out / f"splits/AquaSmart_WQ_{split.lower()}.csv", index=False)

    print("extended simulation (16 tanks x 90 days) ...")
    ext = build_extended(w15, a.seed)
    build_aerator_sessions(ext).to_csv(out / "additional/AquaSmart_Aerator_Performance.csv", index=False)
    build_sensor_faults(ext, 3000, a.seed).to_csv(out / "additional/AquaSmart_Sensor_Fault_Detection_3000.csv", index=False)
    build_feeding_daily(ext).to_csv(out / "additional/AquaSmart_Feeding_Mortality_Daily.csv", index=False)

    print("additional external test set ...")
    add = finalize_wq(build_additional_test(w15, a.seed), "AQS-SYN-WQX", with_split=False)[MAIN_COLUMNS]
    add.to_csv(out / "additional/AquaSmart_WQ_Additional_Test_2880.csv", index=False)

    main_df.head(200).to_csv(out / "preview/preview_main_first_200_rows.csv", index=False)
    print("done ->", out)


if __name__ == "__main__":
    main()
