# AquaSmart — Data Validation Report

> **All datasets in this package are SYNTHETIC.** They were produced by `scripts/generate_datasets.py` and are suitable only for ML pipeline development and controlled prototype testing. They are not real pond measurements and do not represent a validated biological distribution.

**Overall automated result: PASS**

## Cross-dataset checks

- `main_equals_fish_plus_shrimp`: **True**
- `fish_shrimp_balance`: **{'Fish': 5000, 'Shrimp': 5000}**
- `main_and_additional_tanks_disjoint`: **True**
- `sensor_fault_classes_complete`: **True**
- `aerator_rows_ge_2000`: **True**
- `sensor_fault_rows_ge_2000`: **True**
- `feeding_rows_ge_1000`: **True**
- `weather_rows_ge_2000`: **True**
- `main_rows_ge_10000`: **True**

## Main water quality (10,000)

- Rows: **10,000**  |  Columns: **39**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Out-of-range readings inside rows flagged as sensor faults (intentional injected outliers): {'Water_Temperature_C': 6}
- Missing values (intentional — sensor faults / undefined targets):
  - `Water_Temperature_C`: 125 (1.25 %)
  - `Dissolved_Oxygen_MG_L`: 123 (1.23 %)
  - `pH`: 126 (1.26 %)
  - `Turbidity_NTU`: 125 (1.25 %)
  - `Salinity_PPT`: 121 (1.21 %)
  - `Ammonia_MG_L`: 129 (1.29 %)
  - `Nitrite_MG_L`: 125 (1.25 %)
  - `Water_Level_CM`: 126 (1.26 %)
  - `DO_Change_Rate`: 146 (1.46 %)
  - `DO_Forecast_15M`: 735 (7.35 %)
  - `DO_Forecast_30M`: 739 (7.39 %)
  - `DO_Forecast_60M`: 747 (7.47 %)
- `Risk_Level` distribution: Normal: 6,265 (62.6%), Warning: 3,320 (33.2%), High_Risk: 275 (2.8%), Critical: 140 (1.4%)
- `Anomaly_Label` distribution: Normal: 8,633 (86.3%), Sensor_Fault: 851 (8.5%), Water_Quality_Excursion: 236 (2.4%), Low_DO_Event: 165 (1.7%), Rapid_DO_Decline: 115 (1.1%)
- `Sensor_Status` distribution: Normal: 9,149 (91.5%), Drift: 484 (4.8%), Disconnected: 115 (1.1%), Stuck_Value: 110 (1.1%), Missing_Data: 80 (0.8%), Outlier: 62 (0.6%)
- `Aerator_Status` distribution: OFF: 5,189 (51.9%), ON: 4,619 (46.2%), FAULT: 192 (1.9%)
- `Aerator_Mode` distribution: Auto_Standby: 5,189 (51.9%), Auto_DO: 2,871 (28.7%), Auto_Predictive: 907 (9.1%), Scheduled: 747 (7.5%), Sensor_Fallback: 135 (1.4%), Emergency: 132 (1.3%), Manual: 19 (0.2%)
- `Feeding_Status` distribution: Not_Scheduled: 9,636 (96.4%), Fed: 237 (2.4%), Reduced: 125 (1.2%), Skipped_Low_DO: 2 (0.0%)
- `Species` distribution: Pacific Whiteleg Shrimp (Litopenaeus vannamei): 5,000 (50.0%), Rohu (Labeo rohita): 2,500 (25.0%), Nile Tilapia (Oreochromis niloticus): 2,500 (25.0%)
- `Data_Split` distribution: Train: 6,984 (69.8%), Test: 1,500 (15.0%), Validation: 1,484 (14.8%), Purged_Gap: 32 (0.3%)
- Temporal consistency: 4 tanks, 15-min regular, monotonic -> **PASS**
- Forecast targets equal future readings; DO_Change_Rate uses only past -> **PASS**
- Chronological split with purge gap > forecast horizon (per tank) -> **PASS**
- Unit consistency: {'median_salinity_by_group_ppt': {'Fish': 0.33, 'Shrimp': 17.97}, 'fish_freshwater_ok': True, 'shrimp_brackish_ok': True, 'do_mg_per_l_range_ok': True}
- Rows with a non-Normal Sensor_Status: 8.51 %

## Fish subset (5,000)

- Rows: **5,000**  |  Columns: **39**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Out-of-range readings inside rows flagged as sensor faults (intentional injected outliers): {'Water_Temperature_C': 5}
- Missing values (intentional — sensor faults / undefined targets):
  - `Water_Temperature_C`: 69 (1.38 %)
  - `Dissolved_Oxygen_MG_L`: 66 (1.32 %)
  - `pH`: 67 (1.34 %)
  - `Turbidity_NTU`: 64 (1.28 %)
  - `Salinity_PPT`: 64 (1.28 %)
  - `Ammonia_MG_L`: 66 (1.32 %)
  - `Nitrite_MG_L`: 66 (1.32 %)
  - `Water_Level_CM`: 66 (1.32 %)
  - `DO_Change_Rate`: 78 (1.56 %)
  - `DO_Forecast_15M`: 395 (7.90 %)
  - `DO_Forecast_30M`: 397 (7.94 %)
  - `DO_Forecast_60M`: 401 (8.02 %)
- `Risk_Level` distribution: Normal: 3,540 (70.8%), Warning: 1,264 (25.3%), High_Risk: 145 (2.9%), Critical: 51 (1.0%)
- `Anomaly_Label` distribution: Normal: 4,299 (86.0%), Sensor_Fault: 456 (9.1%), Water_Quality_Excursion: 112 (2.2%), Low_DO_Event: 81 (1.6%), Rapid_DO_Decline: 52 (1.0%)
- `Sensor_Status` distribution: Normal: 4,544 (90.9%), Drift: 262 (5.2%), Stuck_Value: 62 (1.2%), Disconnected: 61 (1.2%), Missing_Data: 40 (0.8%), Outlier: 31 (0.6%)
- `Aerator_Status` distribution: OFF: 3,292 (65.8%), ON: 1,613 (32.3%), FAULT: 95 (1.9%)
- `Aerator_Mode` distribution: Auto_Standby: 3,292 (65.8%), Auto_DO: 971 (19.4%), Auto_Predictive: 601 (12.0%), Sensor_Fallback: 76 (1.5%), Emergency: 52 (1.0%), Manual: 8 (0.2%)
- `Feeding_Status` distribution: Not_Scheduled: 4,844 (96.9%), Fed: 112 (2.2%), Reduced: 44 (0.9%)
- `Species` distribution: Rohu (Labeo rohita): 2,500 (50.0%), Nile Tilapia (Oreochromis niloticus): 2,500 (50.0%)
- `Data_Split` distribution: Train: 3,492 (69.8%), Test: 750 (15.0%), Validation: 742 (14.8%), Purged_Gap: 16 (0.3%)
- Temporal consistency: 2 tanks, 15-min regular, monotonic -> **PASS**
- Forecast targets equal future readings; DO_Change_Rate uses only past -> **PASS**
- Chronological split with purge gap > forecast horizon (per tank) -> **PASS**
- Unit consistency: {'median_salinity_by_group_ppt': {'Fish': 0.33}, 'fish_freshwater_ok': True, 'shrimp_brackish_ok': False, 'do_mg_per_l_range_ok': True}
- Rows with a non-Normal Sensor_Status: 9.12 %

## Shrimp subset (5,000)

- Rows: **5,000**  |  Columns: **39**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Out-of-range readings inside rows flagged as sensor faults (intentional injected outliers): {'Water_Temperature_C': 1}
- Missing values (intentional — sensor faults / undefined targets):
  - `Water_Temperature_C`: 56 (1.12 %)
  - `Dissolved_Oxygen_MG_L`: 57 (1.14 %)
  - `pH`: 59 (1.18 %)
  - `Turbidity_NTU`: 61 (1.22 %)
  - `Salinity_PPT`: 57 (1.14 %)
  - `Ammonia_MG_L`: 63 (1.26 %)
  - `Nitrite_MG_L`: 59 (1.18 %)
  - `Water_Level_CM`: 60 (1.20 %)
  - `DO_Change_Rate`: 68 (1.36 %)
  - `DO_Forecast_15M`: 340 (6.80 %)
  - `DO_Forecast_30M`: 342 (6.84 %)
  - `DO_Forecast_60M`: 346 (6.92 %)
- `Risk_Level` distribution: Normal: 2,725 (54.5%), Warning: 2,056 (41.1%), High_Risk: 130 (2.6%), Critical: 89 (1.8%)
- `Anomaly_Label` distribution: Normal: 4,334 (86.7%), Sensor_Fault: 395 (7.9%), Water_Quality_Excursion: 124 (2.5%), Low_DO_Event: 84 (1.7%), Rapid_DO_Decline: 63 (1.3%)
- `Sensor_Status` distribution: Normal: 4,605 (92.1%), Drift: 222 (4.4%), Disconnected: 54 (1.1%), Stuck_Value: 48 (1.0%), Missing_Data: 40 (0.8%), Outlier: 31 (0.6%)
- `Aerator_Status` distribution: ON: 3,006 (60.1%), OFF: 1,897 (37.9%), FAULT: 97 (1.9%)
- `Aerator_Mode` distribution: Auto_DO: 1,900 (38.0%), Auto_Standby: 1,897 (37.9%), Scheduled: 747 (14.9%), Auto_Predictive: 306 (6.1%), Emergency: 80 (1.6%), Sensor_Fallback: 59 (1.2%), Manual: 11 (0.2%)
- `Feeding_Status` distribution: Not_Scheduled: 4,792 (95.8%), Fed: 125 (2.5%), Reduced: 81 (1.6%), Skipped_Low_DO: 2 (0.0%)
- `Species` distribution: Pacific Whiteleg Shrimp (Litopenaeus vannamei): 5,000 (100.0%)
- `Data_Split` distribution: Train: 3,492 (69.8%), Test: 750 (15.0%), Validation: 742 (14.8%), Purged_Gap: 16 (0.3%)
- Temporal consistency: 2 tanks, 15-min regular, monotonic -> **PASS**
- Forecast targets equal future readings; DO_Change_Rate uses only past -> **PASS**
- Chronological split with purge gap > forecast horizon (per tank) -> **PASS**
- Unit consistency: {'median_salinity_by_group_ppt': {'Shrimp': 17.97}, 'fish_freshwater_ok': True, 'shrimp_brackish_ok': True, 'do_mg_per_l_range_ok': True}
- Rows with a non-Normal Sensor_Status: 7.9 %

## Additional external test set

- Rows: **2,880**  |  Columns: **39**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Missing values (intentional — sensor faults / undefined targets):
  - `Water_Temperature_C`: 40 (1.39 %)
  - `Dissolved_Oxygen_MG_L`: 33 (1.15 %)
  - `pH`: 34 (1.18 %)
  - `Turbidity_NTU`: 34 (1.18 %)
  - `Salinity_PPT`: 35 (1.22 %)
  - `Ammonia_MG_L`: 39 (1.35 %)
  - `Nitrite_MG_L`: 33 (1.15 %)
  - `Water_Level_CM`: 32 (1.11 %)
  - `DO_Change_Rate`: 40 (1.39 %)
  - `DO_Forecast_15M`: 333 (11.56 %)
  - `DO_Forecast_30M`: 335 (11.63 %)
  - `DO_Forecast_60M`: 339 (11.77 %)
- `Risk_Level` distribution: Normal: 1,974 (68.5%), Warning: 847 (29.4%), High_Risk: 38 (1.3%), Critical: 21 (0.7%)
- `Anomaly_Label` distribution: Normal: 2,438 (84.7%), Sensor_Fault: 368 (12.8%), Low_DO_Event: 41 (1.4%), Rapid_DO_Decline: 19 (0.7%), Water_Quality_Excursion: 14 (0.5%)
- `Sensor_Status` distribution: Normal: 2,512 (87.2%), Drift: 259 (9.0%), Stuck_Value: 35 (1.2%), Disconnected: 32 (1.1%), Missing_Data: 24 (0.8%), Outlier: 18 (0.6%)
- `Aerator_Status` distribution: OFF: 1,643 (57.0%), ON: 1,183 (41.1%), FAULT: 54 (1.9%)
- `Aerator_Mode` distribution: Auto_Standby: 1,643 (57.0%), Auto_DO: 705 (24.5%), Auto_Predictive: 246 (8.5%), Scheduled: 220 (7.6%), Sensor_Fallback: 35 (1.2%), Emergency: 25 (0.9%), Manual: 6 (0.2%)
- `Feeding_Status` distribution: Not_Scheduled: 2,775 (96.4%), Fed: 67 (2.3%), Reduced: 38 (1.3%)
- `Species` distribution: Rohu (Labeo rohita): 1,440 (50.0%), Pacific Whiteleg Shrimp (Litopenaeus vannamei): 1,440 (50.0%)
- `Data_Split` distribution: External_Test: 2,880 (100.0%)
- Temporal consistency: 2 tanks, 15-min regular, monotonic -> **PASS**
- Forecast targets equal future readings; DO_Change_Rate uses only past -> **PASS**
- Unit consistency: {'median_salinity_by_group_ppt': {'Fish': 0.29, 'Shrimp': 17.03}, 'fish_freshwater_ok': True, 'shrimp_brackish_ok': True, 'do_mg_per_l_range_ok': True}
- Rows with a non-Normal Sensor_Status: 12.78 %

## Aerator performance sessions

- Rows: **4,992**  |  Columns: **31**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Missing values (intentional — sensor faults / undefined targets):
  - `Water_Temperature_C_Start`: 80 (1.60 %)
  - `DO_At_Start`: 557 (11.16 %)
  - `DO_Change_Rate_At_Start`: 632 (12.66 %)
  - `DO_Min_During`: 332 (6.65 %)
  - `DO_After_15M`: 456 (9.13 %)
  - `DO_After_30M`: 457 (9.15 %)
  - `DO_After_60M`: 463 (9.27 %)
  - `DO_At_End`: 439 (8.79 %)
  - `Fault_Status`: 4,943 (99.02 %)
- `Trigger_Mode` distribution: Auto_Predictive: 3,986 (79.8%), Auto_DO: 705 (14.1%), Sensor_Fallback: 141 (2.8%), Emergency: 64 (1.3%), Scheduled: 53 (1.1%), Manual: 43 (0.9%)
- `Aerator_Recommended` distribution: True: 4,071 (81.6%), False: 921 (18.4%)
- `Aerator_Activated` distribution: True: 4,978 (99.7%), False: 14 (0.3%)
- `DO_Recovery_Achieved` distribution: Not_Applicable: 3,423 (68.6%), Yes: 787 (15.8%), Unknown_Sensor_Invalid: 557 (11.2%), No: 225 (4.5%)
- `Fault_Status` distribution: nan: 4,943 (99.0%), Motor_Trip: 49 (1.0%)
- `Species_Group` distribution: Fish: 2,872 (57.5%), Shrimp: 2,120 (42.5%)

## Sensor fault detection windows

- Rows: **3,000**  |  Columns: **31**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Missing values (intentional — sensor faults / undefined targets):
  - `R2`: 159 (5.30 %)
  - `R3`: 239 (7.97 %)
  - `R4`: 331 (11.03 %)
  - `R5`: 401 (13.37 %)
  - `R6`: 471 (15.70 %)
  - `R7`: 470 (15.67 %)
  - `R8`: 475 (15.83 %)
  - `Max_Step_Change`: 85 (2.83 %)
  - `Slope_Per_Hour`: 151 (5.03 %)
- `Fault_Label` distribution: Normal: 1,052 (35.1%), Missing_Data: 397 (13.2%), Drift: 392 (13.1%), Disconnected: 389 (13.0%), Stuck_Value: 387 (12.9%), Outlier: 383 (12.8%)
- `Parameter` distribution: pH: 637 (21.2%), Turbidity_NTU: 607 (20.2%), Dissolved_Oxygen_MG_L: 596 (19.9%), Salinity_PPT: 586 (19.5%), Water_Temperature_C: 574 (19.1%)
- `Species_Group` distribution: Fish: 1,510 (50.3%), Shrimp: 1,490 (49.7%)

## Feeding and mortality (daily)

- Rows: **1,440**  |  Columns: **31**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Missing values: none
- `Feeding_Response` distribution: Good: 655 (45.5%), Moderate: 469 (32.6%), Poor: 316 (21.9%)
- `Species_Group` distribution: Fish: 720 (50.0%), Shrimp: 720 (50.0%)

## Weather (hourly)

- Rows: **2,400**  |  Columns: **13**
- Duplicate rows: **0**  |  Duplicate IDs: **0**
- All rows marked `Data_Source = SYNTHETIC`: **True**
- Physically invalid values in rows NOT flagged as sensor faults: **none**
- Missing values: none
- `Rainy_Day` distribution: False: 1,512 (63.0%), True: 888 (37.0%)

## Known limitations

- Class imbalance is intentional (Critical events are rare in healthy ponds). Use class weights or focal loss; report macro-F1 / per-class recall rather than accuracy.
- Labels are rule-derived from the species thresholds in `docs/04_ML_Target_Labels.md`, so a classifier will largely re-learn those rules. Treat risk-model metrics on this data as a pipeline smoke test, not evidence of field performance.
- Sensor-fault ground truth comes from the generator. In production, Sensor_Status must be produced by the fault-detection model or device diagnostics.
- Coefficients (respiration, photosynthesis, aerator SOTR, TAN excretion) are engineering assumptions and must be re-calibrated with real AquaSmart hardware data.
