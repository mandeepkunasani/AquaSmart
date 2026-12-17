# AquaSmart: Synthetic Data Generation Methodology

> Every number below is an **engineering assumption** that sets the synthetic data's behaviour to plausible pond ranges. None of them has been validated against AquaSmart hardware. Re-calibrate all of them once real sensor data exists.

Reproduce everything with:
```bash
cd scripts
python generate_datasets.py --seed 2026      # ~35 s, deterministic
python validate_datasets.py                  # report + JSON + summary stats
python build_data_dictionary.py              # Excel data dictionary
```

## 1. Simulation structure
- **Time step:** 15 minutes. Forecast horizons of 15, 30 and 60 minutes are exactly 1, 2 and 4 steps.
- **Layers:**
  1. Synthetic **weather** (hourly).
  2. A **true pond state** per tank (hidden).
  3. A **sensor layer**, which adds noise and injects faults to give the observed values that appear in the CSVs.
  4. A **local aerator controller** that reacts only to the *observed* DO, just as real firmware would.
  5. **Labels** computed from the observed data.
- **Main set:** 4 tanks × 2,500 steps, about 26 days from 2026-06-10, at farm `FARM_SYN_001`.
  - FISH_TANK_01: Rohu, 2,000 stocked, age 60 days.
  - FISH_TANK_02: Nile Tilapia, 2,500 stocked, age 50 days.
  - SHRIMP_TANK_01: *L. vannamei*, 25,000 stocked, age 40 days.
  - SHRIMP_TANK_02: *L. vannamei*, 30,000 stocked, age 55 days.
  - Each tank is 200 m². Design depth is 150 cm for fish and 120 cm for shrimp.
- **Extended run** (source of the aerator, feeding and sensor-fault datasets): 16 tanks × 90 days across `FARM_SYN_002` to `005`, with stocking varied by ±20–25 % and start age by ±15 days.
- **External test set:** a separate farm (`FARM_SYN_006`) and different tanks, running 2026-08-20 to 09-04. Use it to check that a model generalises beyond the training tanks.

## 2. Weather (fictional location DEMO_LOC_01, monsoon-like)
- **Daily mean air temperature:** an AR(1) process, `m = 29.5 + 0.75(m−29.5) + N(0, 0.9)`. Rainy days are 1.5 °C cooler.
- **Diurnal cycle:** amplitude 4.5 °C on dry days and 2.8 °C on rainy days, peaking around 14:00.
- **Wet and dry days:** a two-state Markov chain. P(wet | wet) = 0.55 and P(wet | dry) = 0.25.
- **Rain:** hourly occurrence probability 0.22 in the afternoon and 0.10 otherwise. Amounts follow Gamma(1.2, 4.0) mm.
- **Other variables:** cloud cover relaxes towards 0.75 on wet days and 0.25 on dry days. Solar radiation is `1000·sin(daylight)·(1−0.75·cloud)`.
- **Stress episodes:** each tank gets a 3-day heatwave of +2.5 °C on top of the weather.

## 3. Pond processes (per 15-min step)

| Process | Assumption |
|---|---|
| Water temperature | Relaxes towards air temperature (rate 0.035 per step), plus solar heating `0.035·light_eff` |
| DO saturation | Freshwater polynomial (Benson–Krause style), reduced 0.57 % per ppt of salinity |
| Photosynthesis | `2.1 · plankton · light · (1−0.7·cloud)` mg/L/h |
| Plankton respiration | `0.42 · plankton · 1.07^(T−28)` mg/L/h |
| Animal respiration | Biomass density × 300 (Rohu), 280 (Tilapia) or 400 (shrimp) mg O₂/kg/h × Q10 |
| Sediment oxygen demand | 0.10 mg/L/h × Q10 |
| Surface re-aeration | `(0.03 + 0.012·wind)·(DOsat − DO)` per hour |
| Aerator transfer | Fish: SOTR 1.3 kg O₂/h for 1 HP (746 W). Shrimp: 2.2 kg O₂/h for 2 HP (1,492 W). Transfer `= SOTR/V·(DOsat−DO)/DOsat·1.024^(T−20)·0.85`, and zero while the aerator is in FAULT |
| Growth | Logistic body weight. Rohu: 1,200 g max, midpoint 150 d. Tilapia: 800 g max, midpoint 130 d. Shrimp: 30 g max, midpoint 70 d |
| Feeding | Fish: 3 % of biomass per day over 3 feeds (08, 13, 17 h). Shrimp: 3.5 % per day over 4 feeds (06, 10, 14, 18 h). A feed is **skipped** if the last valid DO is below the aerator ON threshold. It is **halved** if DO is below the predictive threshold or the water is too warm |
| Ammonia (TAN) | 2.5 % of feed mass is excreted as TAN, released at 12 % of the remaining pool per step. Removal rate is `(r_lo·DO_factor + (r_hi−r_lo)·light·plankton)` per day: fish 1.8 to 2.8, shrimp 2.2 to 3.2. Nitrification slows when DO is low |
| Nitrite | Gains 50 % of nitrified TAN and decays at 1.2 per day × DO factor |
| pH | `base + 0.13·(DO − 0.85·DOsat)`, minus 0.125 when rain exceeds 2 mm. Base is 7.35 (Rohu), 7.45 (Tilapia) or 7.95 (shrimp) |
| Turbidity | `22·plankton + 4·min(rain,10) + 3 (feeding) + 4 (aerator mixing)` NTU |
| Water level and salinity | Evaporation 0.45 cm/day (temperature- and light-scaled), seepage 0.3 cm/day, and rain adds depth. Refill at 08:00 when level drops below 90 % (dilutes TAN and NO₂ and restores salinity). Shrimp tanks also get a weekly 20 % water exchange |
| Plankton | Slow random walk. One **plankton crash** per tank (density × 0.985 per step for 24 h), which causes low-DO nights |
| Mortality | Poisson. Baseline 0.03 %/day (fish) or 0.1 %/day (shrimp). Extra hazard per step: DO High_Risk +0.004 %, DO Critical +0.06 %, TAN High +0.001 %, TAN Critical +0.01 %. Deaths are recorded at the 07:00 and 17:00 checks, or immediately during critical DO |

## 4. Local aerator controller (simulated firmware)
The controller uses only the **previous observed DO reading**. It never sees the true value or any forecast.

| Priority | Condition | Mode |
|---|---|---|
| 1 | Farmer manual run (random daytime tests) | `Manual` |
| 2 | DO reading missing (sensor fault or disconnection) | `Sensor_Fallback`: **fail-safe ON** |
| 3 | DO < critical (fish 3.0, shrimp 3.5) | `Emergency` |
| 4 | DO < ON threshold (fish 4.5, shrimp 5.0) | `Auto_DO` |
| 5 | DO < predictive threshold (fish 5.5, shrimp 6.0) **and** a fall of at least 0.12 in 15 min **and** at least 0.30 in 30 min | `Auto_Predictive` |
| 6 | 01:00–05:00 (shrimp only) | `Scheduled` |

Protections:
- **Minimum runtime:** 60 minutes.
- **Minimum OFF time:** 30 minutes. Emergency, Auto_DO and fallback override it.
- **Maximum runtime:** 480 minutes, then a 15-minute rest, but only if DO ≥ critical + 0.5.
- **Turn-off:** only when DO ≥ the OFF threshold (fish 6.0, shrimp 6.5).

**Aerator faults (motor trip):** 2 to 3 evening windows per tank, each lasting 5 to 9 hours. The aerator is commanded ON but transfers no oxygen, which produces realistic Critical events.

This design deliberately keeps safety logic **local and rule-based**. An ML model may add predictive starts but is never the only safety mechanism.

## 5. Sensor layer
- **Gaussian noise (SD):** DO 0.05, pH 0.02, temperature 0.08, turbidity 0.8, salinity 0.08, TAN 0.015, NO₂ 0.008, level 0.4.
- **Injected faults per 2,500 steps:**

| Fault | Count | Effect |
|---|---|---|
| Disconnected | 3 windows of 1–4 h | All values NaN |
| Stuck_Value | 2 DO windows of 2–6 h | DO frozen at one value |
| Drift | 1 DO window of 24–36 h | Linear offset growing to +1.0–1.8 mg/L, the dangerous fouled-membrane case that reads high |
| Outlier | 15 single readings | Spike on DO, pH, temperature or turbidity |
| Missing_Data | 20 single readings | One random parameter NaN |

- Readings are rounded to realistic sensor resolution, and negative readings are clipped to 0.

## 6. What was intentionally kept realistic (and messy)
- Missing values, stale or stuck readings and drift are left **in** the data. Nothing is imputed.
- Class imbalance is natural: Critical is about 1–2 % of rows.
- The aerator often cycles several times a night, as real DO-threshold controllers do.

## 7. Limitations (read before reporting results)
1. **Not validated.** The parameter relationships are plausible but are not fitted to field data.
2. **Labels are rule-based.** A model trained on `Risk_Level` mainly re-learns the threshold table, so high accuracy here is expected and proves nothing about field performance.
3. **Ammonia and nitrite are treated as continuous probe readings.** Many farms measure them only daily with test kits.
4. **Weather is synthetic.** For real deployments, replace it with an actual weather API for the farm's district.
5. **One season, one fictional location, three species.** Do not extrapolate to other climates or species without new data.
6. **Next step:** collect at least 4–6 weeks of real ESP32 data from FISH_TANK_01 and SHRIMP_TANK_01. Re-fit the coefficients, then retrain and compare against models trained on this synthetic set.
