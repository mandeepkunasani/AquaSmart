# AquaSmart: ML Target Labels and Rules

All labels are computed by code (`aqua_sim.add_labels`, `generate_datasets.py`). None are assigned at random.

## 1. DO forecasting: `DO_Forecast_15M / 30M / 60M`
- **Definition:** the observed DO at t + 1, 2 or 4 steps of the **same tank** (15-min regular spacing is asserted).
- **NaN when the future reading:**
  - is affected by a DO sensor fault (Stuck, Drift, Outlier, Missing) or a disconnection, or
  - falls beyond the end of the series.
  Drop these rows for training rather than imputing the target.
- **Leakage controls:**
  - `DO_Forecast_*` columns are **targets only**. Never use them as inputs, and never use one horizon to predict another.
  - `DO_Change_Rate = DO(t) − DO(t−1)` uses only past data. The validator re-computes it.
  - Allowed inputs are values at time ≤ t: lags, rolling windows that end at t, time of day, aerator state at t, and weather at t. Forecast weather is acceptable only if a real forecast source will exist in production.
  - Splits are **chronological per tank**: 70 % Train, 15 % Validation, 15 % Test. 4 rows (60 min, the longest horizon) at each boundary are labelled `Purged_Gap` and excluded, so no target reaches into the next split.

## 2. Pond risk: `Risk_Level`
- **Rule:** the worst severity across all valid parameters at time t: Normal (0), Warning (1), High_Risk (2), Critical (3).
- **Valid parameters:** a reading flagged as Stuck, Drift or Outlier for its own parameter is excluded, and so is a NaN.
- **Loss of DO visibility:** if DO is invalid, the risk is at least **Warning**. Lost visibility is never treated as Normal.

### Species thresholds (configurable profiles; also in the Excel *Species_Thresholds* sheet)

| Parameter | Fish (Rohu / Tilapia) N / W / HR bounds | Shrimp (*L. vannamei*) N / W / HR bounds |
|---|---|---|
| DO, low side (mg/L) | ≥5.0 / ≥4.0 / ≥3.0, Critical <3.0 | ≥5.0 / ≥4.5 / ≥3.5, Critical <3.5 |
| DO, supersaturation | ≤12 / ≤14 / ≤16 | ≤12 / ≤14 / ≤16 |
| pH | 6.5–8.5 / 6.0–9.0 / 5.5–9.5 | 7.5–8.5 / 7.0–9.0 / 6.5–9.5 |
| Temperature (°C) | 25–32 / 22–34 / 20–35.5 (Tilapia 36) | 26–32 / 24–34 / 22–35 |
| TAN (mg/L) | ≤0.5 / ≤1.0 / ≤2.0 | ≤0.5 / ≤1.0 / ≤1.5 |
| Nitrite (mg/L) | ≤0.3 / ≤0.5 / ≤1.0 | ≤0.5 / ≤1.0 / ≤2.0 (chloride is protective) |
| Turbidity (NTU) | ≤40 / ≤60 / ≤100 | ≤50 / ≤75 / ≤120 |
| Salinity (ppt) | ≤2 / ≤4 / ≤6 (Tilapia ≤2 / ≤5 / ≤8) | 10–25 / 5–30 / 3–35 |
| Water level (fraction of design depth) | ≥0.85 / ≥0.75 / ≥0.65 | same |

These bands are typical extension-guide ranges, written in as **configurable defaults**. They are not scientifically validated limits, and they must be editable per tank in the app's operating profiles.

## 3. Anomaly: `Anomaly_Label` (first matching rule wins)
1. `Sensor_Fault`: Sensor_Status ≠ Normal.
2. `Low_DO_Event`: DO severity ≥ High_Risk.
3. `Water_Quality_Excursion`: any other parameter ≥ High_Risk.
4. `Rapid_DO_Decline`: DO_Change_Rate ≤ −0.35 mg/L per 15 min.
5. `Normal`: otherwise.

## 4. Sensor fault: `Fault_Label` (sensor-fault dataset)
Each label is assigned by construction: a clean 2-hour window, then the fault is injected.

| Label | Signature |
|---|---|
| Normal | Noise only |
| Disconnected | The last 3–7 readings **and their heartbeats** are missing |
| Missing_Data | 1–2 readings missing while **heartbeats are present** |
| Stuck_Value | Identical readings from some point onward |
| Drift | Linear bias across the window. Detectable mainly through `Last_Minus_Reference` (handheld meter check) |
| Outlier | One isolated spike |

## 5. Aeration (aerator performance dataset; one row per ON session)
| Label | Rule |
|---|---|
| `Aerator_Recommended` | True if, just before the start, DO < ON threshold, or DO < predictive threshold with a falling trend (≤ −0.15 per 15 min) |
| `Aerator_Activated` | True if the first step of the session is not FAULT, meaning the motor actually started |
| `DO_Recovery_Achieved` | `Yes` if valid DO reaches the species Normal-low bound (5.0 mg/L) within 60 min of the start. `No` if it does not. `Not_Applicable` if DO was already ≥ 5.0. `Unknown_Sensor_Invalid` if the start DO was invalid |

Outcome columns (`DO_After_*`, `DO_Min_During`, `Runtime_Min`, `Energy_WH`, `Fault_*`) **must not** be used as features when predicting recovery.

## 6. Feeding response (daily feeding and mortality dataset)
This is a rule-based stand-in for a farmer's observation:
- **Poor:** any feed skipped, max TAN above the Warning upper bound, or min DO below the critical threshold. Assumed wastage 15 %.
- **Moderate:** 2 or more feeds reduced, or min DO below the Warning lower bound. Assumed wastage 8 %.
- **Good:** otherwise. Assumed wastage 3 %.

## 7. Suggested evaluation
- **Forecasting:** compare MAE and RMSE per horizon against a **persistence baseline** (DO(t+h) = DO(t)) and a seasonal-naive baseline (the same time yesterday). Report results separately for night hours (18:00–06:00).
- **Classification:** report macro-F1, per-class recall (especially Critical), and the confusion matrix. Use class weights.
- **External check:** report all metrics on `AquaSmart_WQ_Additional_Test_2880.csv` as well.
- **App labelling:** an untrained or unevaluated model must appear in the app as **"Not available / not validated"**.
