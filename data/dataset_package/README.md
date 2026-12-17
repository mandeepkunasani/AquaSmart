# AquaSmart Dataset Package (v1.0, SYNTHETIC)

> **Every row in this package is SYNTHETIC** (`Data_Source = SYNTHETIC`, `Validation_Status = Unverified_Synthetic`).
> Use it for ML pipeline development and controlled prototype testing only. It does not contain real pond
> measurements, and it is not a validated biological distribution.
> **Access:** upload it only through **Admin → Dataset Management**. It is never exposed to farmer accounts.

## Contents
| Folder | File | Rows | Purpose |
|---|---|---|---|
| `data/main` | `AquaSmart_Aquaculture_Water_Quality_10000.csv` | 10,000 (5,000 fish + 5,000 shrimp) | 15-min time series from 4 tanks: DO forecast, risk, anomaly |
| `data/main` | `AquaSmart_Fish_Water_Quality_5000.csv`, `AquaSmart_Shrimp_Water_Quality_5000.csv` | 5,000 each | Species subsets |
| `data/splits` | `AquaSmart_WQ_train / validation / test.csv` | 6,984 / 1,484 / 1,500 | Chronological per-tank split; 60-min purge gaps removed |
| `data/additional` | `AquaSmart_WQ_Additional_Test_2880.csv` | 2,880 | Unseen farm and tanks for an external test |
| `data/additional` | `AquaSmart_Aerator_Performance.csv` | 4,992 sessions | Aerator recommended / activated / recovery |
| `data/additional` | `AquaSmart_Sensor_Fault_Detection_3000.csv` | 3,000 windows | Normal, Disconnected, Stuck_Value, Drift, Outlier, Missing_Data |
| `data/additional` | `AquaSmart_Feeding_Mortality_Daily.csv` | 1,440 | Daily feeding response and mortality |
| `data/additional` | `AquaSmart_Weather_Hourly_2400.csv` | 2,400 | Hourly weather at a fictional location |
| `data/image_metadata` | Fish / Shrimp metadata **templates** + class mapping | schema only | Fill from public datasets with `build_image_metadata.py` |
| `data/preview` | first 200 rows, `summary_statistics.csv`, `validation_results.json` | | Quick look; the JSON is machine-readable for the app |
| `docs` | `AquaSmart_Data_Dictionary.xlsx`, `01`–`05` reports | | Dictionary, sources and licences, methodology, validation, labels, baselines |

## Reproduce (Python 3.10+, pandas, numpy, openpyxl, matplotlib, markdown, scikit-learn)
```bash
cd scripts
python generate_datasets.py --seed 2026   # all CSVs (~35 s, deterministic)
python validate_datasets.py               # docs/03 report (.md + .html) + JSON + summary stats
python build_data_dictionary.py           # docs/AquaSmart_Data_Dictionary.xlsx
python baseline_models.py                 # docs/05 baseline smoke tests
```

## Data-quality headline
- Validator result: **PASS**. No duplicates. No physically impossible values outside rows flagged as sensor faults. 15-min timestamps are regular and monotonic.
- Forecast targets were checked against the future readings. `DO_Change_Rate` uses past data only.
- Splits are chronological with purge gaps longer than the 60-min forecast horizon, so there is no leakage.
- About 8.5 % of main rows carry an injected sensor fault (stuck, drift, disconnection, outlier, missing). These are intentional and are not cleaned.

See `docs/02_Synthetic_Data_Methodology.md` §7 for the limitations before reporting any results.
