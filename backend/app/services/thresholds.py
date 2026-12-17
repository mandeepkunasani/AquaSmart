"""Species-specific threshold evaluation (configurable operating profiles)."""
from app.models import Tank

PARAMS = ["dissolved_oxygen", "ph", "temperature", "turbidity", "salinity", "ammonia", "nitrite", "water_level", "orp"]
LABELS = {"dissolved_oxygen": "Dissolved oxygen", "ph": "pH", "temperature": "Water temperature", "turbidity": "Turbidity",
          "salinity": "Salinity", "ammonia": "Ammonia (TAN)", "nitrite": "Nitrite", "water_level": "Water level", "orp": "ORP"}
UNITS = {"dissolved_oxygen": "mg/L", "ph": "", "temperature": "°C", "turbidity": "NTU", "salinity": "ppt",
         "ammonia": "mg/L", "nitrite": "mg/L", "water_level": "cm", "orp": "mV"}
RISK = ["Normal", "Warning", "High_Risk", "Critical"]
# Physically possible ranges: anything outside is a sensor fault, never a real water condition.
PHYSICAL = {"dissolved_oxygen": (0, 25), "ph": (0, 14), "temperature": (0, 45), "turbidity": (0, 1000),
            "salinity": (0, 45), "ammonia": (0, 20), "nitrite": (0, 20), "water_level": (0, 1000), "orp": (-1000, 1000)}

# Defaults mirror docs/04_ML_Target_Labels.md of the dataset package (configurable, not validated limits).
DEFAULT_PROFILES = {
    "FISH_ROHU": dict(name="Rohu (Labeo rohita)", group="Fish", culture_type="Freshwater",
        thresholds={"dissolved_oxygen": {"low": [5.0, 4.0, 3.0], "high": [12, 14, 16]}, "ph": {"low": [6.5, 6.0, 5.5], "high": [8.5, 9.0, 9.5]},
                    "temperature": {"low": [25, 22, 20], "high": [32, 34, 35.5]}, "ammonia": {"high": [0.5, 1.0, 2.0]},
                    "nitrite": {"high": [0.3, 0.5, 1.0]}, "turbidity": {"high": [40, 60, 100]}, "salinity": {"high": [2, 4, 6]}},
        control={"on": 4.5, "predictive_on": 5.5, "off": 6.0, "critical": 3.0}),
    "FISH_TILAPIA": dict(name="Nile Tilapia (Oreochromis niloticus)", group="Fish", culture_type="Freshwater",
        thresholds={"dissolved_oxygen": {"low": [5.0, 4.0, 3.0], "high": [12, 14, 16]}, "ph": {"low": [6.5, 6.0, 5.5], "high": [8.5, 9.0, 9.5]},
                    "temperature": {"low": [25, 22, 20], "high": [32, 34, 36]}, "ammonia": {"high": [0.5, 1.0, 2.0]},
                    "nitrite": {"high": [0.3, 0.5, 1.0]}, "turbidity": {"high": [40, 60, 100]}, "salinity": {"high": [2, 5, 8]}},
        control={"on": 4.5, "predictive_on": 5.5, "off": 6.0, "critical": 3.0}),
    "SHRIMP_VANNAMEI": dict(name="Pacific Whiteleg Shrimp (Litopenaeus vannamei)", group="Shrimp", culture_type="Brackish water",
        thresholds={"dissolved_oxygen": {"low": [5.0, 4.5, 3.5], "high": [12, 14, 16]}, "ph": {"low": [7.5, 7.0, 6.5], "high": [8.5, 9.0, 9.5]},
                    "temperature": {"low": [26, 24, 22], "high": [32, 34, 35]}, "ammonia": {"high": [0.5, 1.0, 1.5]},
                    "nitrite": {"high": [0.5, 1.0, 2.0]}, "turbidity": {"high": [50, 75, 120]}, "salinity": {"low": [10, 5, 3], "high": [25, 30, 35]}},
        control={"on": 5.0, "predictive_on": 6.0, "off": 6.5, "critical": 3.5}),
    "SHRIMP_MONODON": dict(name="Black Tiger Shrimp (Penaeus monodon)", group="Shrimp", culture_type="Brackish water",
        thresholds={"dissolved_oxygen": {"low": [5.0, 4.5, 3.5], "high": [12, 14, 16]}, "ph": {"low": [7.5, 7.0, 6.5], "high": [8.5, 9.0, 9.5]},
                    "temperature": {"low": [26, 24, 22], "high": [32, 33, 35]}, "ammonia": {"high": [0.5, 1.0, 1.5]},
                    "nitrite": {"high": [0.5, 1.0, 2.0]}, "turbidity": {"high": [50, 75, 120]}, "salinity": {"low": [10, 5, 3], "high": [25, 30, 35]}},
        control={"on": 5.0, "predictive_on": 6.0, "off": 6.5, "critical": 3.5}),
}
WATER_LEVEL_FRACTIONS = (0.85, 0.75, 0.65)


def effective_thresholds(tank: Tank) -> dict:
    t = {k: dict(v) for k, v in (tank.profile.thresholds or {}).items()}
    for k, v in (tank.threshold_overrides or {}).items():
        t.setdefault(k, {}).update(v)
    depth_cm = tank.depth_m * 100
    t["water_level"] = {"low": [round(depth_cm * f, 1) for f in WATER_LEVEL_FRACTIONS]}
    return t


def effective_control(tank: Tank) -> dict:
    c = dict(tank.profile.control or {})
    c.update((tank.threshold_overrides or {}).get("_control", {}))
    return c


def severity(value, band: dict) -> int:
    if value is None:
        return -1
    sev = 0
    if "low" in band:
        n, w, h = band["low"]
        sev = max(sev, 3 if value < h else 2 if value < w else 1 if value < n else 0)
    if "high" in band:
        n, w, h = band["high"]
        sev = max(sev, 3 if value > h else 2 if value > w else 1 if value > n else 0)
    return sev


def describe_band(band: dict, unit: str) -> str:
    parts = []
    if "low" in band:
        parts.append(f"≥ {band['low'][0]}")
    if "high" in band:
        parts.append(f"≤ {band['high'][0]}")
    return " and ".join(parts) + (f" {unit}" if unit else "")


def evaluate(tank: Tank, values: dict, sensor_status: str = "Normal") -> dict:
    th = effective_thresholds(tank)
    per = {}
    for p, band in th.items():
        if p in values and values[p] is not None:
            per[p] = severity(values[p], band)
    do_missing = values.get("dissolved_oxygen") is None or sensor_status in ("Disconnected", "Stuck_Value", "Drift")
    worst = max(per.values(), default=0)
    if do_missing:
        worst = max(worst, 1)            # loss of DO visibility is never "Normal"
    contributing = sorted(
        [{"parameter": p, "label": LABELS[p], "value": values[p], "unit": UNITS[p], "severity": RISK[s],
          "normal_range": describe_band(th[p], UNITS[p])} for p, s in per.items() if s > 0],
        key=lambda x: -RISK.index(x["severity"]))
    return {"risk_level": RISK[worst], "per_parameter": {p: RISK[s] for p, s in per.items()},
            "contributing": contributing, "do_visible": not do_missing}


INSPECTION_ACTIONS = {
    "dissolved_oxygen": "Check that aerators are running and confirm DO with a handheld meter; reduce or pause feeding until DO recovers.",
    "ph": "Re-check pH with a calibrated meter or kit; review recent liming, rain or algae bloom conditions.",
    "temperature": "Check water depth and shading; avoid feeding at peak temperature hours.",
    "ammonia": "Test TAN with a kit; reduce feeding and consider a partial water exchange after consulting an expert.",
    "nitrite": "Test nitrite with a kit; review feeding rate and aeration; consult an aquaculture expert.",
    "turbidity": "Inspect water colour and plankton; check for run-off after rain or excess feed.",
    "salinity": "Verify salinity with a refractometer; review recent rain, evaporation or water exchange.",
    "water_level": "Inspect for leaks or seepage and top up water.",
}


def recommendations(contributing: list[dict], do_visible: bool) -> list[str]:
    recs = [INSPECTION_ACTIONS[c["parameter"]] for c in contributing if c["parameter"] in INSPECTION_ACTIONS]
    if not do_visible:
        recs.insert(0, "DO sensor data is missing or unreliable — inspect the DO probe and controller connection now.")
    if not recs:
        recs = ["All monitored parameters are within the configured normal range. Continue routine monitoring."]
    recs.append("These are inspection suggestions only. Treatments or medicines must be prescribed by a qualified aquaculture professional.")
    return recs
