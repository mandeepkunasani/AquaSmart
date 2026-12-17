# AquaSmart — Baseline Model Results (SYNTHETIC data)

> Smoke-test results only. Labels are rule-generated; do not report these as field performance.

## 1. DO forecasting (60 min ahead)

| Split | Persistence MAE | RandomForest MAE | n |
|---|---|---|---|
| Validation | 0.291 | 0.257 | 1346 |
| Test | 0.315 | 0.190 | 1448 |
| External test farm | 0.327 | 0.214 | 2524 |

## 2. Risk_Level classification

**Test** — macro-F1 = 0.898

```
              precision    recall  f1-score   support

    Critical       1.00      1.00      1.00        15
   High_Risk       1.00      0.44      0.62         9
      Normal       1.00      0.98      0.99       865
     Warning       0.97      1.00      0.98       611

    accuracy                           0.99      1500
   macro avg       0.99      0.86      0.90      1500
weighted avg       0.99      0.99      0.99      1500

```

**External test farm** — macro-F1 = 0.881

```
              precision    recall  f1-score   support

    Critical       0.95      1.00      0.98        21
   High_Risk       1.00      0.50      0.67        38
      Normal       0.96      0.98      0.97      1974
     Warning       0.93      0.89      0.91       847

    accuracy                           0.95      2880
   macro avg       0.96      0.84      0.88      2880
weighted avg       0.95      0.95      0.95      2880

```

## 3. Sensor-fault classification

Chronological 80/20 split — macro-F1 = 0.974

```
              precision    recall  f1-score   support

Disconnected       1.00      1.00      1.00        82
       Drift       0.98      0.91      0.95        67
Missing_Data       1.00      1.00      1.00        75
      Normal       0.98      0.97      0.97       216
     Outlier       0.94      0.96      0.95        77
 Stuck_Value       0.95      1.00      0.98        83

    accuracy                           0.97       600
   macro avg       0.98      0.97      0.97       600
weighted avg       0.98      0.97      0.97       600

```

Note: features are scale-dependent across parameters; per-parameter normalisation is recommended for production.