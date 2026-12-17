"""
AquaSmart synthetic aquaculture simulator.

ALL OUTPUT OF THIS MODULE IS SYNTHETIC. It is a simplified, rule-based process
model intended for ML pipeline development and controlled prototype testing.
It is NOT a validated biological or limnological model. Every coefficient below
is an engineering assumption documented in docs/02_Synthetic_Data_Methodology.md
and must be re-calibrated against real AquaSmart sensor data before any
operational use.

Time step: 15 minutes (DT_H = 0.25 h).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

DT_H = 0.25                 # 15-minute step, hours
STEPS_PER_DAY = 96
SIM_TZ = "+05:30"           # timestamps are local (IST); offset documented, not appended

# ---------------------------------------------------------------------------
# Species operating profiles (CONFIGURABLE ASSUMPTIONS — not validated limits)
# Bands are (normal, warning, high_risk); anything beyond high_risk => Critical.
# Low-side bands give the minimum value for that class; high-side the maximum.
# ---------------------------------------------------------------------------
SPECIES_PROFILES = {
    "FISH_ROHU": dict(
        group="Fish", species="Rohu (Labeo rohita)", culture="Freshwater",
        bands={
            "Dissolved_Oxygen_MG_L": dict(low=(5.0, 4.0, 3.0), high=(12.0, 14.0, 16.0)),
            "pH":                    dict(low=(6.5, 6.0, 5.5), high=(8.5, 9.0, 9.5)),
            "Water_Temperature_C":   dict(low=(25.0, 22.0, 20.0), high=(32.0, 34.0, 35.5)),
            "Ammonia_MG_L":          dict(high=(0.5, 1.0, 2.0)),
            "Nitrite_MG_L":          dict(high=(0.3, 0.5, 1.0)),
            "Turbidity_NTU":         dict(high=(40.0, 60.0, 100.0)),
            "Salinity_PPT":          dict(high=(2.0, 4.0, 6.0)),
        },
        design_depth_cm=150.0, area_m2=200.0, stocked=2000, start_age=60,
        growth=dict(w0=5.0, wmax=1200.0, mid=150.0, scale=40.0),     # grams, logistic
        resp_mg_per_kg_h=300.0, feed_pct=0.030, feeds=(8, 13, 17),
        base_mort_daily=0.0003, base_ph=7.35, base_sal=0.3,
        aerator=dict(type="Paddlewheel", power_w=746.0, sotr_g_h=1300.0),
        ctrl=dict(on=4.5, predictive_on=5.5, off=6.0, critical=3.0),
        night_schedule=False, tan_removal=(1.8, 2.8),
    ),
    "FISH_TILAPIA": dict(
        group="Fish", species="Nile Tilapia (Oreochromis niloticus)", culture="Freshwater",
        bands={
            "Dissolved_Oxygen_MG_L": dict(low=(5.0, 4.0, 3.0), high=(12.0, 14.0, 16.0)),
            "pH":                    dict(low=(6.5, 6.0, 5.5), high=(8.5, 9.0, 9.5)),
            "Water_Temperature_C":   dict(low=(25.0, 22.0, 20.0), high=(32.0, 34.0, 36.0)),
            "Ammonia_MG_L":          dict(high=(0.5, 1.0, 2.0)),
            "Nitrite_MG_L":          dict(high=(0.3, 0.5, 1.0)),
            "Turbidity_NTU":         dict(high=(40.0, 60.0, 100.0)),
            "Salinity_PPT":          dict(high=(2.0, 5.0, 8.0)),
        },
        design_depth_cm=150.0, area_m2=200.0, stocked=2500, start_age=50,
        growth=dict(w0=3.0, wmax=800.0, mid=130.0, scale=35.0),
        resp_mg_per_kg_h=280.0, feed_pct=0.030, feeds=(8, 13, 17),
        base_mort_daily=0.0003, base_ph=7.45, base_sal=0.4,
        aerator=dict(type="Paddlewheel", power_w=746.0, sotr_g_h=1300.0),
        ctrl=dict(on=4.5, predictive_on=5.5, off=6.0, critical=3.0),
        night_schedule=False, tan_removal=(1.8, 2.8),
    ),
    "SHRIMP_VANNAMEI": dict(
        group="Shrimp", species="Pacific Whiteleg Shrimp (Litopenaeus vannamei)", culture="Brackish water",
        bands={
            "Dissolved_Oxygen_MG_L": dict(low=(5.0, 4.5, 3.5), high=(12.0, 14.0, 16.0)),
            "pH":                    dict(low=(7.5, 7.0, 6.5), high=(8.5, 9.0, 9.5)),
            "Water_Temperature_C":   dict(low=(26.0, 24.0, 22.0), high=(32.0, 34.0, 35.0)),
            "Ammonia_MG_L":          dict(high=(0.5, 1.0, 1.5)),
            "Nitrite_MG_L":          dict(high=(0.5, 1.0, 2.0)),
            "Turbidity_NTU":         dict(high=(50.0, 75.0, 120.0)),
            "Salinity_PPT":          dict(low=(10.0, 5.0, 3.0), high=(25.0, 30.0, 35.0)),
        },
        design_depth_cm=120.0, area_m2=200.0, stocked=25000, start_age=40,
        growth=dict(w0=0.02, wmax=30.0, mid=70.0, scale=18.0),
        resp_mg_per_kg_h=400.0, feed_pct=0.035, feeds=(6, 10, 14, 18),
        base_mort_daily=0.0010, base_ph=7.95, base_sal=18.0,
        aerator=dict(type="Paddlewheel (2 HP)", power_w=1492.0, sotr_g_h=2200.0),
        ctrl=dict(on=5.0, predictive_on=6.0, off=6.5, critical=3.5),
        night_schedule=True, tan_removal=(2.2, 3.2),
    ),
}
WATER_LEVEL_BANDS = (0.85, 0.75, 0.65)      # fraction of design depth: normal / warning / high-risk minimum
RISK_CLASSES = ["Normal", "Warning", "High_Risk", "Critical"]


def severity(value: float, band: dict) -> int:
    """0=Normal 1=Warning 2=High_Risk 3=Critical for a single parameter value."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return -1
    sev = 0
    if "low" in band:
        n, w, h = band["low"]
        if value < h:
            sev = max(sev, 3)
        elif value < w:
            sev = max(sev, 2)
        elif value < n:
            sev = max(sev, 1)
    if "high" in band:
        n, w, h = band["high"]
        if value > h:
            sev = max(sev, 3)
        elif value > w:
            sev = max(sev, 2)
        elif value > n:
            sev = max(sev, 1)
    return sev


def do_saturation(temp_c: float, sal_ppt: float) -> float:
    """Approximate DO saturation (mg/L) at 1 atm. Polynomial fit for freshwater
    with a linear salinity correction (~0.57 %/ppt). Approximation only."""
    t = temp_c
    fw = 14.652 - 0.41022 * t + 0.007991 * t ** 2 - 0.000077774 * t ** 3
    return fw * (1.0 - 0.0057 * sal_ppt)


def body_weight_g(age_days: float, g: dict) -> float:
    return g["w0"] + g["wmax"] / (1.0 + math.exp(-(age_days - g["mid"]) / g["scale"]))


# ---------------------------------------------------------------------------
# Weather (hourly) — synthetic coastal-monsoon-like regime, NOT a real station
# ---------------------------------------------------------------------------
def generate_weather_hourly(start: str, days: int, seed: int, location_id: str = "DEMO_LOC_01") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=days * 24, freq="h")
    day_mean = np.empty(days)
    rainy = np.zeros(days, dtype=bool)
    m = 29.5
    wet = False
    for d in range(days):
        m = 29.5 + 0.75 * (m - 29.5) + rng.normal(0, 0.9)
        # 2-state Markov chain for rainy days
        wet = rng.random() < (0.55 if wet else 0.25)
        rainy[d] = wet
        day_mean[d] = m - (1.5 if wet else 0.0)
    rows = []
    cloud_state = 0.3
    for i, ts in enumerate(idx):
        d, h = divmod(i, 24)
        amp = 2.8 if rainy[d] else 4.5
        air = day_mean[d] + amp * math.sin(math.pi * (h - 8) / 12.0) if 8 <= h <= 20 else day_mean[d] - amp * 0.55
        air += rng.normal(0, 0.35)
        target_cloud = 0.75 if rainy[d] else 0.25
        cloud_state = float(np.clip(cloud_state + 0.25 * (target_cloud - cloud_state) + rng.normal(0, 0.08), 0, 1))
        rain = 0.0
        if rainy[d] and rng.random() < (0.22 if 12 <= h <= 22 else 0.10):
            rain = float(rng.gamma(1.2, 4.0))
            cloud_state = max(cloud_state, 0.8)
        if rain > 0:
            air -= min(3.0, 0.15 * rain)
        light = max(0.0, math.sin(math.pi * (h - 6) / 12.0)) if 6 <= h <= 18 else 0.0
        solar = 1000.0 * light * (1.0 - 0.75 * cloud_state)
        rh = float(np.clip(92 - 2.2 * (air - 24) + 10 * cloud_state + rng.normal(0, 3), 35, 100))
        wind = float(np.clip(rng.gamma(2.0, 1.1) + (1.5 if rain > 0 else 0.0), 0, 15))
        pres = 1008.0 - 3.0 * cloud_state + rng.normal(0, 0.8)
        rows.append(dict(Timestamp=ts, Location_ID=location_id, Air_Temperature_C=round(air, 2),
                         Relative_Humidity_Pct=round(rh, 1), Rainfall_MM=round(rain, 2),
                         Wind_Speed_M_S=round(wind, 2), Cloud_Cover_Fraction=round(cloud_state, 2),
                         Solar_Radiation_W_M2=round(solar, 1), Pressure_HPA=round(pres, 1),
                         Rainy_Day=bool(rainy[d])))
    return pd.DataFrame(rows)


def weather_to_15min(wh: pd.DataFrame) -> pd.DataFrame:
    w = wh.set_index("Timestamp")
    idx = pd.date_range(w.index[0], w.index[-1] + pd.Timedelta(minutes=45), freq="15min")
    cont = w[["Air_Temperature_C", "Wind_Speed_M_S", "Cloud_Cover_Fraction", "Relative_Humidity_Pct"]]
    cont = cont.reindex(idx).interpolate(limit_direction="both")
    rain = w["Rainfall_MM"].reindex(idx, method="ffill") / 4.0     # spread hourly total evenly
    out = cont.copy()
    out["Rainfall_MM"] = rain
    return out


# ---------------------------------------------------------------------------
# Tank simulation
# ---------------------------------------------------------------------------
@dataclass
class TankConfig:
    farm_id: str
    tank_id: str
    profile_key: str
    start: str
    days: int
    seed: int
    aerator_id: str
    inject_sensor_faults: bool = True
    plankton_crash_day: int | None = None
    aerator_fault_day: int | None = None
    heatwave_day: int | None = None          # 3-day +2.5 C air-temperature episode
    extra_aerator_fault_days: tuple = ()
    stocked_override: int | None = None
    age_override: int | None = None
    extra: dict = field(default_factory=dict)


SENSOR_COLS = ["Water_Temperature_C", "Dissolved_Oxygen_MG_L", "pH", "Turbidity_NTU",
               "Salinity_PPT", "Ammonia_MG_L", "Nitrite_MG_L", "Water_Level_CM"]
NOISE_SD = {"Water_Temperature_C": 0.08, "Dissolved_Oxygen_MG_L": 0.05, "pH": 0.02, "Turbidity_NTU": 0.8,
            "Salinity_PPT": 0.08, "Ammonia_MG_L": 0.015, "Nitrite_MG_L": 0.008, "Water_Level_CM": 0.4}
ROUND = {"Water_Temperature_C": 2, "Dissolved_Oxygen_MG_L": 2, "pH": 2, "Turbidity_NTU": 1,
         "Salinity_PPT": 2, "Ammonia_MG_L": 3, "Nitrite_MG_L": 3, "Water_Level_CM": 1}


def _plan_sensor_faults(n: int, rng: np.random.Generator) -> list[dict]:
    """Return non-overlapping fault windows over n steps."""
    plan = []
    taken = np.zeros(n, dtype=bool)

    def place(kind, length, param=None, **kw):
        for _ in range(200):
            s = int(rng.integers(STEPS_PER_DAY, n - length - 8))
            if not taken[max(0, s - 8): s + length + 8].any():
                taken[s: s + length] = True
                plan.append(dict(kind=kind, start=s, end=s + length, param=param, **kw))
                return

    scale = n / 2500.0
    for _ in range(max(1, round(3 * scale))):
        place("Disconnected", int(rng.integers(4, 17)))
    for _ in range(max(1, round(2 * scale))):
        place("Stuck_Value", int(rng.integers(8, 25)), "Dissolved_Oxygen_MG_L")
    for _ in range(max(1, round(1 * scale))):
        place("Drift", int(rng.integers(96, 145)), "Dissolved_Oxygen_MG_L", magnitude=float(rng.uniform(1.0, 1.8)))
    for _ in range(max(1, round(15 * scale))):
        place("Outlier", 1, str(rng.choice(["Dissolved_Oxygen_MG_L", "pH", "Turbidity_NTU", "Water_Temperature_C"])))
    for _ in range(max(1, round(20 * scale))):
        place("Missing_Data", 1, str(rng.choice(SENSOR_COLS)))
    return plan


def simulate_tank(cfg: TankConfig, weather15: pd.DataFrame) -> pd.DataFrame:
    """Simulate one tank at 15-minute resolution. Returns a DataFrame with the
    observed (sensor) values plus hidden truth columns prefixed with '_true_'."""
    P = SPECIES_PROFILES[cfg.profile_key]
    rng = np.random.default_rng(cfg.seed)
    n = cfg.days * STEPS_PER_DAY
    idx = pd.date_range(cfg.start, periods=n, freq="15min")
    wx = weather15.reindex(idx).ffill().bfill()

    depth_design = P["design_depth_cm"]
    area = P["area_m2"]
    stocked = cfg.stocked_override or P["stocked"]
    age0 = cfg.age_override or P["start_age"]
    ctrl = P["ctrl"]
    aer = P["aerator"]

    # --- state ---
    level = depth_design * rng.uniform(0.95, 1.0)
    temp = float(wx["Air_Temperature_C"].iloc[0]) - 1.0
    sal = P["base_sal"] * rng.uniform(0.95, 1.05)
    do = 6.5
    tan = 0.15 if P["group"] == "Fish" else 0.2
    no2 = 0.05
    plankton = rng.uniform(0.8, 1.1)            # relative phytoplankton density
    pop = float(stocked)
    pending_mort = 0.0
    aer_on = False
    aer_mode = "Auto_Standby"
    session_min = 0
    rest_steps = 0
    manual_steps = 0
    refill_pending = False
    tan_pool = 0.0                              # TAN released over the hours following a feed

    fault_plan = _plan_sensor_faults(n, rng) if cfg.inject_sensor_faults else []
    fault_at = {}
    for f in fault_plan:
        for k in range(f["start"], f["end"]):
            fault_at[k] = f

    # aerator fault window (motor trip) — commanded ON but no oxygen transfer
    aer_fault = np.zeros(n, dtype=bool)
    for fd in ([cfg.aerator_fault_day] if cfg.aerator_fault_day is not None else []) + list(cfg.extra_aerator_fault_days):
        s = fd * STEPS_PER_DAY + int(rng.integers(18, 23)) * 4     # motor trip starts in the evening
        aer_fault[s: s + int(rng.integers(20, 36))] = True
    crash_start = cfg.plankton_crash_day * STEPS_PER_DAY if cfg.plankton_crash_day is not None else None

    prev_obs_do = np.nan
    prev_prev = np.nan
    prev_prev2 = np.nan
    prev_valid_do = np.nan
    stuck_val = {}
    rows = []
    for k in range(n):
        ts = idx[k]
        hour = ts.hour + ts.minute / 60.0
        day = k // STEPS_PER_DAY
        age = age0 + k / STEPS_PER_DAY
        air = float(wx["Air_Temperature_C"].iloc[k])
        if cfg.heatwave_day is not None and cfg.heatwave_day <= day < cfg.heatwave_day + 3:
            air += 2.5
        cloud = float(wx["Cloud_Cover_Fraction"].iloc[k])
        wind = float(wx["Wind_Speed_M_S"].iloc[k])
        rain = float(wx["Rainfall_MM"].iloc[k])
        light = max(0.0, math.sin(math.pi * (hour - 6) / 12.0)) if 6 <= hour <= 18 else 0.0
        light_eff = light * (1.0 - 0.7 * cloud)

        # plankton: slow random walk, crash event, gradual recovery
        plankton += 0.002 * (1.0 - plankton) + rng.normal(0, 0.004)
        if crash_start is not None and crash_start <= k < crash_start + STEPS_PER_DAY:
            plankton *= 0.985
        plankton = float(np.clip(plankton, 0.15, 1.6))

        # temperature: relax towards air temperature + solar heating
        temp += 0.035 * (air - temp) + 0.035 * light_eff - 0.01 * wind * 0.25
        # water level and salinity
        evap_cm = (0.45 / STEPS_PER_DAY) * (1 + 0.04 * (temp - 28)) * (1 + 0.3 * light)
        seep_cm = 0.30 / STEPS_PER_DAY
        old_level = level
        level += rain / 10.0 - evap_cm - seep_cm
        if P["group"] == "Shrimp":
            sal = sal * old_level / max(level, 1.0) if rain > 0 else sal * (1 + evap_cm / max(level, 1.0))
        else:
            sal = sal * old_level / max(level, 1.0) if rain > 0 else sal
        if level < 0.90 * depth_design:
            refill_pending = True
        if refill_pending and ts.hour == 8 and ts.minute == 0:
            frac_new = (depth_design - level) / depth_design
            sal = sal * (1 - frac_new) + P["base_sal"] * frac_new
            tan *= (1 - frac_new)
            no2 *= (1 - frac_new)
            level = depth_design * rng.uniform(0.97, 1.0)
            refill_pending = False
        # weekly partial water exchange (shrimp) — restores salinity & dilutes TAN
        if P["group"] == "Shrimp" and day % 7 == 3 and ts.hour == 9 and ts.minute == 0:
            sal = 0.8 * sal + 0.2 * P["base_sal"]
            tan *= 0.8
            no2 *= 0.8

        vol_l = area * (level / 100.0) * 1000.0
        w_g = body_weight_g(age, P["growth"])
        biomass_kg = pop * w_g / 1000.0

        # feeding
        feed_g = 0.0
        feed_status = "Not_Scheduled"
        if any(abs(hour - f) < 1e-6 for f in P["feeds"]):
            planned = biomass_kg * 1000.0 * P["feed_pct"] * (1.0 if age < 90 else 0.85) / len(P["feeds"])
            if not math.isnan(prev_valid_do) and prev_valid_do < ctrl["on"]:
                feed_status = "Skipped_Low_DO"
            elif temp > P["bands"]["Water_Temperature_C"]["high"][0] or (not math.isnan(prev_valid_do) and prev_valid_do < ctrl["predictive_on"]):
                feed_g = planned * 0.5
                feed_status = "Reduced"
            else:
                feed_g = planned * rng.uniform(0.92, 1.05)
                feed_status = "Fed"
            tan_pool += feed_g * 0.025 * 1000.0                # mg TAN to be excreted (assumed 2.5 % of feed mass)

        # --- dissolved oxygen budget (mg/L per h) ---
        sat = do_saturation(temp, sal)
        q10 = 1.07 ** (temp - 28.0)
        photo = 2.1 * plankton * light_eff
        resp_plankton = 0.42 * plankton * q10
        resp_animals = (biomass_kg / (vol_l / 1000.0)) * P["resp_mg_per_kg_h"] / 1000.0 * q10
        sediment = 0.10 * q10
        reaer = (0.03 + 0.012 * wind) * (sat - do)

        # --- local aerator controller (rule-based, uses OBSERVED DO of previous step) ---
        obs_valid = not math.isnan(prev_obs_do)
        rate = prev_obs_do - prev_prev if (obs_valid and k > 1 and not math.isnan(prev_prev)) else 0.0
        rate30 = prev_obs_do - prev_prev2 if (obs_valid and k > 2 and not math.isnan(prev_prev2)) else 0.0
        scheduled = P["night_schedule"] and (1 <= ts.hour < 5)
        if rest_steps > 0:
            rest_steps -= 1
        if manual_steps > 0:
            manual_steps -= 1
            want, mode = True, "Manual"
        elif not obs_valid and k > 0:
            want, mode = True, "Sensor_Fallback"
        elif obs_valid and prev_obs_do < ctrl["critical"]:
            want, mode = True, "Emergency"
        elif obs_valid and prev_obs_do < ctrl["on"]:
            want, mode = True, "Auto_DO"
        elif obs_valid and prev_obs_do < ctrl["predictive_on"] and rate <= -0.12 and rate30 <= -0.3:
            want, mode = True, "Auto_Predictive"
        elif scheduled:
            want, mode = True, "Scheduled"
        else:
            want, mode = False, "Auto_Standby"
        # occasional manual daytime test run by the farmer
        if not aer_on and manual_steps == 0 and 10 <= ts.hour < 16 and rng.random() < 0.0015:
            manual_steps = int(rng.integers(2, 6))
            want, mode = True, "Manual"
        if aer_on:
            session_min += 15
            min_ok = session_min >= 60            # minimum-runtime protection (anti short-cycling)
            safe = obs_valid and prev_obs_do >= ctrl["off"]
            if mode in ("Emergency", "Sensor_Fallback", "Manual"):
                keep = True
            elif session_min >= 480 and obs_valid and prev_obs_do >= ctrl["critical"] + 0.5:
                keep = False                     # max-runtime protection -> 15 min rest
                rest_steps = 1
            elif not min_ok:
                keep = True                      # minimum-runtime protection
                if mode == "Auto_Standby":
                    mode = aer_mode
            else:
                keep = want or not safe
                if keep and mode == "Auto_Standby":
                    mode = "Auto_DO"
            aer_on = keep
            if not aer_on:
                session_min = 0
                mode = "Auto_Standby"
                rest_steps = max(rest_steps, 2)      # 30-min minimum OFF time unless DO is genuinely low
        else:
            if want and (rest_steps == 0 or mode in ("Emergency", "Auto_DO", "Sensor_Fallback", "Manual")):
                aer_on = True
                session_min = 15
        aer_mode = mode if aer_on else "Auto_Standby"
        faulted = aer_on and aer_fault[k]
        aer_transfer = 0.0
        if aer_on and not faulted:
            aer_transfer = (aer["sotr_g_h"] * 1000.0 / vol_l) * max(sat - do, 0) / sat * 1.024 ** (temp - 20) * 0.85

        do += DT_H * (photo - resp_plankton - resp_animals - sediment + reaer + aer_transfer)
        do = float(np.clip(do + rng.normal(0, 0.03), 0.2, 1.8 * sat))

        # --- nitrogen ---
        excrete = tan_pool * 0.12                                   # ~12 % of pool released per step
        tan_pool -= excrete
        rem_lo, rem_hi = P["tan_removal"]
        do_factor = float(np.clip(do / 5.0, 0.2, 1.0))
        k_rem = (rem_lo * do_factor + (rem_hi - rem_lo) * light_eff * plankton) / STEPS_PER_DAY
        nitrified = tan * k_rem * 0.6
        tan = max(0.01, tan + excrete / vol_l - tan * k_rem)
        no2 = max(0.005, no2 + 0.5 * nitrified - no2 * (1.2 * do_factor) / STEPS_PER_DAY)

        # --- pH & turbidity ---
        ph = P["base_ph"] + 0.13 * (do - sat * 0.85) - (0.25 if rain > 2 else 0.0) * 0.5 + rng.normal(0, 0.01)
        turb = 22.0 * plankton + 4.0 * min(rain, 10) + (3.0 if feed_g > 0 else 0.0) + (4.0 if aer_on else 0.0)

        # --- mortality (stress hazard per step + baseline) ---
        do_sev = severity(do, P["bands"]["Dissolved_Oxygen_MG_L"])
        tan_sev = severity(tan, P["bands"]["Ammonia_MG_L"])
        hazard = P["base_mort_daily"] / STEPS_PER_DAY
        hazard += {2: 0.00004, 3: 0.0006}.get(do_sev, 0.0)
        hazard += {2: 0.00001, 3: 0.0001}.get(tan_sev, 0.0)
        deaths = rng.poisson(pop * hazard)
        pending_mort += deaths
        pop = max(pop - deaths, 1.0)
        mort_recorded = 0
        if (ts.hour in (7, 17) and ts.minute == 0) or (do_sev == 3 and pending_mort >= 5):
            mort_recorded = int(pending_mort)
            pending_mort = 0

        true = {"Water_Temperature_C": temp, "Dissolved_Oxygen_MG_L": do, "pH": ph, "Turbidity_NTU": turb,
                "Salinity_PPT": sal, "Ammonia_MG_L": tan, "Nitrite_MG_L": no2, "Water_Level_CM": level}

        # --- sensor layer (noise + injected faults) ---
        obs = {c: true[c] + rng.normal(0, NOISE_SD[c]) for c in SENSOR_COLS}
        status, fault_param = "Normal", None
        f = fault_at.get(k)
        if f is not None:
            status, fault_param = f["kind"], f["param"]
            if f["kind"] == "Disconnected":
                obs = {c: np.nan for c in SENSOR_COLS}
            elif f["kind"] == "Stuck_Value":
                key = (f["start"], f["param"])
                if key not in stuck_val:
                    stuck_val[key] = obs[f["param"]]
                obs[f["param"]] = stuck_val[key]
            elif f["kind"] == "Drift":
                frac = (k - f["start"] + 1) / (f["end"] - f["start"])
                obs[f["param"]] += f["magnitude"] * frac
            elif f["kind"] == "Outlier":
                scale = {"Dissolved_Oxygen_MG_L": 6.0, "pH": 2.5, "Turbidity_NTU": 120.0, "Water_Temperature_C": 15.0}[f["param"]]
                sign = 1 if f["param"] == "Turbidity_NTU" else rng.choice([-1, 1])
                obs[f["param"]] += scale * sign * rng.uniform(0.8, 1.2)
                obs[f["param"]] = max(obs[f["param"]], 0.0)
            elif f["kind"] == "Missing_Data":
                obs[f["param"]] = np.nan
        obs = {c: (round(float(v), ROUND[c]) if not (isinstance(v, float) and math.isnan(v)) else np.nan)
               for c, v in obs.items()}
        obs = {c: (max(v, 0.0) if not math.isnan(v) else v) for c, v in obs.items()}   # no negative physical readings
        obs["pH"] = float(np.clip(obs["pH"], 0, 14)) if not math.isnan(obs["pH"]) else np.nan

        prev_prev2 = prev_prev
        prev_prev = prev_obs_do
        prev_obs_do = obs["Dissolved_Oxygen_MG_L"]
        if status == "Normal" and not math.isnan(prev_obs_do):
            prev_valid_do = prev_obs_do

        row = dict(Farm_ID=cfg.farm_id, Tank_ID=cfg.tank_id, Species=P["species"], Species_Group=P["group"],
                   Culture_Type=P["culture"], Timestamp=ts, Culture_Age_Days=int(age),
                   Stocking_Count=int(stocked), Current_Population_Est=int(round(pop)),
                   Estimated_Biomass_KG=round(biomass_kg, 2), **obs,
                   Feeding_Quantity_G=round(feed_g, 1), Feeding_Status=feed_status,
                   Mortality_Count=mort_recorded,
                   Weather_Temperature_C=round(air, 2), Rainfall_MM=round(rain, 2),
                   Aerator_ID=cfg.aerator_id, Aerator_Type=aer["type"], Aerator_Power_W=aer["power_w"],
                   Aerator_Status=("FAULT" if faulted else ("ON" if aer_on else "OFF")),
                   Aerator_Mode=aer_mode, Aerator_Runtime_Min=session_min if aer_on else 0,
                   Power_Consumption_WH=round(aer["power_w"] * DT_H, 1) if aer_on else 0.0,
                   Sensor_Status=status, _fault_param=fault_param, _profile=cfg.profile_key)
        for c in SENSOR_COLS:
            row["_true_" + c] = true[c]
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Labels — computed only from information available at time t (no leakage),
# except the forecast TARGETS, which are explicitly future values.
# ---------------------------------------------------------------------------
def add_labels(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["Tank_ID", "Timestamp"]).reset_index(drop=True)
    out = []
    for tank, g in df.groupby("Tank_ID", sort=False):
        g = g.copy()
        P = SPECIES_PROFILES[g["_profile"].iloc[0]]
        do = g["Dissolved_Oxygen_MG_L"]
        # Feature: change rate of the OBSERVED (raw) DO signal, exactly as the platform sees it.
        g["DO_Change_Rate"] = (do - do.shift(1)).round(3)
        # Targets: future DO only where the future reading is a validated (fault-free) reading.
        valid_do = do.where(g["_fault_param"].ne("Dissolved_Oxygen_MG_L") & g["Sensor_Status"].ne("Disconnected"))
        for col, h in (("DO_Forecast_15M", 1), ("DO_Forecast_30M", 2), ("DO_Forecast_60M", 4)):
            g[col] = valid_do.shift(-h)
        # verify regular spacing so shift == clock time
        assert (g["Timestamp"].diff().dropna() == pd.Timedelta(minutes=15)).all()

        risks, anomalies = [], []
        for _, r in g.iterrows():
            sevs = []
            do_ok = True
            for p, band in P["bands"].items():
                v = r[p]
                bad = r["Sensor_Status"] in ("Stuck_Value", "Drift", "Outlier") and r["_fault_param"] == p
                if bad or (isinstance(v, float) and math.isnan(v)):
                    if p == "Dissolved_Oxygen_MG_L":
                        do_ok = False
                    continue
                sevs.append((p, severity(v, band)))
            lvl = r["Water_Level_CM"]
            if not (isinstance(lvl, float) and math.isnan(lvl)):
                frac = lvl / P["design_depth_cm"]
                n_, w_, h_ = WATER_LEVEL_BANDS
                sevs.append(("Water_Level_CM", 3 if frac < h_ else 2 if frac < w_ else 1 if frac < n_ else 0))
            s = max([v for _, v in sevs], default=0)
            if not do_ok:
                s = max(s, 1)              # loss of DO visibility is never "Normal"
            risks.append(RISK_CLASSES[s])

            do_sev = dict(sevs).get("Dissolved_Oxygen_MG_L", -1)
            other = max([v for p, v in sevs if p != "Dissolved_Oxygen_MG_L"], default=0)
            if r["Sensor_Status"] != "Normal":
                anomalies.append("Sensor_Fault")
            elif do_sev >= 2:
                anomalies.append("Low_DO_Event")
            elif other >= 2:
                anomalies.append("Water_Quality_Excursion")
            elif not math.isnan(r["DO_Change_Rate"]) and r["DO_Change_Rate"] <= -0.35:
                anomalies.append("Rapid_DO_Decline")
            else:
                anomalies.append("Normal")
        g["Risk_Level"] = risks
        g["Anomaly_Label"] = anomalies
        out.append(g)
    return pd.concat(out, ignore_index=True)
