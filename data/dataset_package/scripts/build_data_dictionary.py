"""
Build the Excel data dictionary: docs/AquaSmart_Data_Dictionary.xlsx

    python build_data_dictionary.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from aqua_sim import SPECIES_PROFILES, WATER_LEVEL_BANDS

ROOT = Path(__file__).resolve().parent.parent
ID, FEAT, TARGET, META, NOFEAT = "Identifier", "Feature", "Target", "Metadata", "Do NOT use as feature"

MAIN = [
    ("Record_ID", "string", "-", ID, "Unique synthetic record ID (AQS-SYN-WQ-nnnnnn)."),
    ("Farm_ID", "string", "-", ID, "Synthetic farm identifier. Not a real farm."),
    ("Tank_ID", "string", "-", ID, "Tank identifier. FISH_TANK_01/02, SHRIMP_TANK_01/02 in the main set."),
    ("Species", "category", "-", FEAT, "Cultured species (common + scientific name)."),
    ("Culture_Type", "category", "-", FEAT, "Freshwater or Brackish water."),
    ("Timestamp", "datetime", "local time, IST (+05:30)", ID, "Reading time; regular 15-minute interval per tank."),
    ("Culture_Age_Days", "int", "days", FEAT, "Days since stocking."),
    ("Stocking_Count", "int", "animals", FEAT, "Number of animals originally stocked (constant per tank)."),
    ("Estimated_Biomass_KG", "float", "kg", FEAT, "Current population x logistic growth-curve body weight."),
    ("Water_Temperature_C", "float", "deg C", FEAT, "Observed water temperature (sensor layer: noise + faults)."),
    ("Dissolved_Oxygen_MG_L", "float", "mg/L", FEAT, "Observed dissolved oxygen. May contain injected stuck/drift/outlier faults."),
    ("pH", "float", "pH units", FEAT, "Observed pH; follows photosynthesis (rises with DO in daytime), dips with rain."),
    ("Turbidity_NTU", "float", "NTU", FEAT, "Observed turbidity: plankton density + rain + feeding + aerator mixing."),
    ("Salinity_PPT", "float", "ppt (g/kg)", FEAT, "Observed salinity. Fish ~0.3 ppt; shrimp ~15-20 ppt (evaporation up, rain down)."),
    ("Ammonia_MG_L", "float", "mg/L TAN", FEAT, "Total ammonia nitrogen. Assumes ISE probe / frequent test kit; in reality often sampled less often."),
    ("Nitrite_MG_L", "float", "mg/L NO2-N", FEAT, "Nitrite nitrogen, produced by nitrification of TAN."),
    ("Water_Level_CM", "float", "cm", FEAT, "Water depth. Evaporation + seepage down, rain up, 08:00 refill when < 90 % of design."),
    ("Feeding_Quantity_G", "float", "g", FEAT, "Feed given in this 15-min interval (0 between feeds)."),
    ("Feeding_Status", "category", "-", FEAT, "Fed / Reduced / Skipped_Low_DO / Not_Scheduled."),
    ("Mortality_Count", "int", "animals", FEAT, "Dead animals recorded in this interval (07:00 & 17:00 checks, or immediately in critical DO)."),
    ("Weather_Temperature_C", "float", "deg C", FEAT, "Air temperature from the synthetic weather series (interpolated to 15 min)."),
    ("Rainfall_MM", "float", "mm per 15 min", FEAT, "Rainfall in the interval (hourly total / 4)."),
    ("Aerator_Status", "category", "-", FEAT, "ON / OFF / FAULT (commanded ON, motor trip, no oxygen transfer)."),
    ("Aerator_Mode", "category", "-", FEAT, "Auto_Standby, Auto_DO, Auto_Predictive, Scheduled, Manual, Emergency, Sensor_Fallback."),
    ("Aerator_Runtime_Min", "int", "minutes", FEAT, "Minutes elapsed in the current ON session (0 when OFF)."),
    ("Power_Consumption_WH", "float", "Wh per 15 min", FEAT, "Aerator rated power x 0.25 h when ON."),
    ("Sensor_Status", "category", "-", FEAT, "Normal / Disconnected / Stuck_Value / Drift / Outlier / Missing_Data (generator ground truth)."),
    ("DO_Change_Rate", "float", "mg/L per 15 min", FEAT, "Observed DO(t) - DO(t-1). Uses only past data."),
    ("DO_Forecast_15M", "float", "mg/L", TARGET, "DO at t+15 min (validated future reading). NaN if that reading is faulty/missing or beyond series end."),
    ("DO_Forecast_30M", "float", "mg/L", TARGET, "DO at t+30 min. Same rule."),
    ("DO_Forecast_60M", "float", "mg/L", TARGET, "DO at t+60 min. Same rule."),
    ("Risk_Level", "category", "-", TARGET, "Normal / Warning / High_Risk / Critical — worst parameter severity at time t (see Thresholds)."),
    ("Anomaly_Label", "category", "-", TARGET, "Normal / Sensor_Fault / Low_DO_Event / Water_Quality_Excursion / Rapid_DO_Decline."),
    ("Data_Source", "category", "-", META, "Always SYNTHETIC in this package."),
    ("Validation_Status", "category", "-", META, "Always Unverified_Synthetic in this package."),
    ("Species_Group", "category", "-", FEAT, "EXTRA COLUMN. Fish or Shrimp."),
    ("Current_Population_Est", "int", "animals", FEAT, "EXTRA COLUMN. Stocking count minus cumulative simulated mortality."),
    ("Aerator_ID", "string", "-", ID, "EXTRA COLUMN. Aerator serving this tank."),
    ("Data_Split", "category", "-", META, "EXTRA COLUMN. Train / Validation / Test / Purged_Gap (chronological per tank)."),
]
AERATOR = [
    ("Session_ID", "string", "-", ID, "Unique aerator ON-session ID."),
    ("Farm_ID / Tank_ID / Species / Species_Group", "string", "-", ID, "Location and species."),
    ("Aerator_ID / Aerator_Type / Power_Rating_W", "mixed", "W", FEAT, "Aerator identity and rated electrical power."),
    ("Start_Timestamp / End_Timestamp", "datetime", "IST", ID, "Session start and end (end = last ON step + 15 min)."),
    ("Start_Hour", "int", "hour", FEAT, "Hour of day at session start."),
    ("Trigger_Mode", "category", "-", FEAT, "Controller mode that started the session."),
    ("Water_Temperature_C_Start / Estimated_Biomass_KG / Culture_Age_Days", "float", "C / kg / days", FEAT, "Context at start."),
    ("DO_At_Start", "float", "mg/L", FEAT, "Validated DO reading just before activation (NaN if sensor invalid)."),
    ("DO_Change_Rate_At_Start", "float", "mg/L per 15 min", FEAT, "DO trend just before activation."),
    ("DO_Min_During / DO_After_15M / DO_After_30M / DO_After_60M / DO_At_End", "float", "mg/L", NOFEAT, "Outcome measurements — never use as inputs for predicting recovery."),
    ("Runtime_Min / Energy_WH", "int / float", "min / Wh", NOFEAT, "Outcome: session length and energy."),
    ("Fault_Steps / Fault_Status", "int / category", "-", NOFEAT, "Number of 15-min steps in FAULT; Motor_Trip or None."),
    ("Aerator_Recommended", "bool", "-", TARGET, "True if the rule engine would recommend aeration at start (DO < ON threshold, or DO < predictive threshold with falling trend)."),
    ("Aerator_Activated", "bool", "-", TARGET, "True if the aerator physically started (first step not FAULT)."),
    ("DO_Recovery_Achieved", "category", "-", TARGET, "Yes / No: DO reached species Normal-low bound within 60 min. Not_Applicable if DO already Normal; Unknown_Sensor_Invalid if start DO invalid."),
]
FAULT = [
    ("Window_ID", "string", "-", ID, "Unique 2-hour window ID."),
    ("Farm_ID / Tank_ID / Species_Group / Sensor_ID / Parameter", "string", "-", ID, "Which sensor/parameter the window belongs to."),
    ("Window_Start / Window_End", "datetime", "IST", ID, "8 readings at 15-min spacing."),
    ("Readings_Expected / Readings_Received", "int", "count", FEAT, "8 expected; fewer if values missing."),
    ("Heartbeats_Received", "int", "count", FEAT, "Device heartbeats in the window. Distinguishes Disconnected (no heartbeat) from Missing_Data (device alive)."),
    ("R1 ... R8", "float", "parameter unit", FEAT, "Raw readings for sequence models."),
    ("Mean / Std / Min / Max / Max_Step_Change / Max_Identical_Run / Slope_Per_Hour", "float", "parameter unit", FEAT, "Engineered window features."),
    ("Reference_Reading / Last_Minus_Reference", "float", "parameter unit", FEAT, "Simulated handheld reference meter at window end; essential to detect slow drift."),
    ("Fault_Label", "category", "-", TARGET, "Normal / Disconnected / Stuck_Value / Drift / Outlier / Missing_Data (by construction)."),
]
FEEDING = [
    ("Record_ID / Farm_ID / Tank_ID / Species / Species_Group / Date", "mixed", "-", ID, "One row per tank per day."),
    ("Culture_Age_Days / Stocking_Count / Population_Start / Population_End / Estimated_Biomass_KG", "mixed", "days / animals / kg", FEAT, "Stock context."),
    ("Feed_Rate_Pct_Biomass / Planned_Feed_G / Actual_Feed_G", "float", "% / g", FEAT, "Planned = biomass x feed rate; actual reflects reductions/skips."),
    ("Feedings_Scheduled / Completed / Reduced / Skipped", "int", "count", FEAT, "Feeding events by outcome."),
    ("Feeding_Response", "category", "-", TARGET, "Good / Moderate / Poor — rule-based proxy for a farmer observation (see label doc)."),
    ("Estimated_Wastage_G / Estimated_Consumption_G", "float", "g", NOFEAT, "Derived from Feeding_Response (3 / 8 / 15 % wastage assumption)."),
    ("Min_DO_MG_L / Mean_Water_Temperature_C / Max_Ammonia_MG_L / Low_DO_Minutes / Aerator_Runtime_Min", "float", "mixed", FEAT, "Daily water-quality context (from true simulated state)."),
    ("Mortality_Count / Cumulative_Mortality / Survival_Rate_Pct", "int / float", "animals / %", TARGET, "Daily and cumulative mortality."),
]
WEATHER = [
    ("Weather_ID / Location_ID / Timestamp", "mixed", "-", ID, "Hourly synthetic weather at a fictional location DEMO_LOC_01 (no real coordinates)."),
    ("Air_Temperature_C", "float", "deg C", FEAT, "Daily AR(1) mean + diurnal cycle; cooler on rainy days."),
    ("Relative_Humidity_Pct", "float", "%", FEAT, "Inversely related to temperature, higher with cloud."),
    ("Rainfall_MM", "float", "mm/h", FEAT, "Two-state Markov wet/dry days; gamma-distributed hourly amounts."),
    ("Wind_Speed_M_S / Cloud_Cover_Fraction / Solar_Radiation_W_M2 / Pressure_HPA", "float", "m/s / 0-1 / W/m2 / hPa", FEAT, "Supporting variables."),
    ("Rainy_Day", "bool", "-", FEAT, "Markov-chain day state."),
]
IMAGE = [
    ("Image_ID", "string", "-", ID, "AquaSmart image ID (assigned at import)."),
    ("Species_Group / Species", "category", "-", FEAT, "Fish or Shrimp; species if known."),
    ("Farm_ID / Tank_ID", "string", "-", ID, "Empty for public-dataset images; filled for AquaSmart camera captures."),
    ("File_Path / File_SHA256 / Width_PX / Height_PX", "mixed", "-", META, "Physical file and integrity hash (used for duplicate detection)."),
    ("Source_Dataset / Source_URL / Source_License / Source_Class", "string", "-", META, "Provenance — mandatory for every public image."),
    ("AquaSmart_Class", "category", "-", TARGET, "Mapped class (see Image_Class_Mapping)."),
    ("Label_Type", "category", "-", META, "Suspected_Visual (default) / Expert_Verified / Lab_Confirmed."),
    ("Expert_Verification_Status / Lab_Confirmation_Status", "category", "-", META, "Pending / Verified / Rejected; Not_Tested / Positive / Negative."),
    ("Data_Source", "category", "-", META, "Public_Dataset / AquaSmart_Hardware / Synthetic — never mix without this flag."),
]


def thresholds_df() -> pd.DataFrame:
    rows = []
    for key, P in SPECIES_PROFILES.items():
        for p, b in P["bands"].items():
            row = dict(Profile=key, Species=P["species"], Parameter=p)
            if "low" in b:
                n, w, h = b["low"]
                row.update(Normal_Min=n, Warning_Min=w, High_Risk_Min=h, Critical_Below=h)
            if "high" in b:
                n, w, h = b["high"]
                row.update(Normal_Max=n, Warning_Max=w, High_Risk_Max=h, Critical_Above=h)
            rows.append(row)
        rows.append(dict(Profile=key, Species=P["species"], Parameter="Water_Level (fraction of design depth)",
                         Normal_Min=WATER_LEVEL_BANDS[0], Warning_Min=WATER_LEVEL_BANDS[1],
                         High_Risk_Min=WATER_LEVEL_BANDS[2], Critical_Below=WATER_LEVEL_BANDS[2]))
        c = P["ctrl"]
        rows.append(dict(Profile=key, Species=P["species"], Parameter="Aerator controller (DO, mg/L)",
                         Normal_Min=f"ON<{c['on']}", Warning_Min=f"Predictive ON<{c['predictive_on']} & falling",
                         High_Risk_Min=f"OFF>={c['off']} after >=60 min", Critical_Below=f"Emergency<{c['critical']}"))
    return pd.DataFrame(rows)


def main():
    out = ROOT / "docs/AquaSmart_Data_Dictionary.xlsx"
    cols = ["Column", "Type", "Unit", "ML_Role", "Description"]
    overview = pd.DataFrame([
        ("AquaSmart_Aquaculture_Water_Quality_10000.csv", "data/main", 10000, "15-min tank time series, 2 fish + 2 shrimp tanks", "DO forecasting, risk, anomaly"),
        ("AquaSmart_Fish_Water_Quality_5000.csv", "data/main", 5000, "Fish subset of main", "Same"),
        ("AquaSmart_Shrimp_Water_Quality_5000.csv", "data/main", 5000, "Shrimp subset of main", "Same"),
        ("AquaSmart_WQ_train/validation/test.csv", "data/splits", "6984/1484/1500", "Chronological per-tank split, purge gaps removed", "Model training"),
        ("AquaSmart_WQ_Additional_Test_2880.csv", "data/additional", 2880, "Unseen farm & tanks, later period", "External/out-of-sample test"),
        ("AquaSmart_Aerator_Performance.csv", "data/additional", "~5000", "One row per aerator ON session (16 tanks x 90 days)", "Aeration intelligence"),
        ("AquaSmart_Sensor_Fault_Detection_3000.csv", "data/additional", 3000, "2-hour sensor windows, balanced fault classes", "Sensor-fault detection"),
        ("AquaSmart_Feeding_Mortality_Daily.csv", "data/additional", 1440, "Daily feeding + mortality per tank", "Feeding / mortality analytics"),
        ("AquaSmart_Weather_Hourly_2400.csv", "data/additional", 2400, "Hourly synthetic weather (fictional location)", "Weather features"),
        ("AquaSmart_Fish/Shrimp_Image_Metadata_TEMPLATE.csv", "data/image_metadata", 0, "Schema only — fill with build_image_metadata.py from a downloaded public dataset", "Image screening"),
    ], columns=["File", "Folder", "Rows", "Content", "Intended ML use"])
    integrity = pd.DataFrame({"Notice": [
        "EVERY ROW IN EVERY CSV OF THIS PACKAGE IS SYNTHETIC (Data_Source = SYNTHETIC).",
        "No row is a real pond measurement; no row is expert-verified or lab-confirmed.",
        "Distributions are NOT validated against real farms; thresholds are configurable assumptions.",
        "Image datasets are NOT included: only metadata templates and links to public datasets with their own licences.",
        "Data-source vocabulary used by the app: Public_Dataset | SYNTHETIC | AquaSmart_Hardware | Expert_Verified | Unverified."]})
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        integrity.to_excel(xw, "Read_Me_First", index=False)
        overview.to_excel(xw, "Overview", index=False)
        for name, spec in [("Main_WQ_Columns", MAIN), ("Aerator_Columns", AERATOR), ("Sensor_Fault_Columns", FAULT),
                           ("Feeding_Mortality_Columns", FEEDING), ("Weather_Columns", WEATHER), ("Image_Metadata_Columns", IMAGE)]:
            pd.DataFrame(spec, columns=cols).to_excel(xw, name, index=False)
        thresholds_df().to_excel(xw, "Species_Thresholds", index=False)
        pd.read_csv(ROOT / "data/image_metadata/AquaSmart_Image_Class_Mapping.csv").to_excel(xw, "Image_Class_Mapping", index=False)

    wb = load_workbook(out)
    head = PatternFill("solid", fgColor="0B4F6C")
    for ws in wb.worksheets:
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = head
            c.alignment = Alignment(vertical="center", wrap_text=True)
        ws.freeze_panes = "A2"
        for i, col in enumerate(ws.columns, 1):
            width = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[get_column_letter(i)].width = min(max(12, width + 2), 70)
            for c in col[1:]:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        if ws.title == "Read_Me_First":
            ws.column_dimensions["A"].width = 110
            for c in ws["A"][1:]:
                c.font = Font(bold=True, color="9A3412")
    wb.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
