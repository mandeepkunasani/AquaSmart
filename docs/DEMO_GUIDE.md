# AquaSmart: Live Demo Script (about 10 minutes)

**Before you start:** run the seed. In demo mode the two demo tanks receive **SIMULATED** readings every 20 seconds, running at 10× speed.

## 1. Farmer view (farmer@aquasmart.example / Farmer@12345)
1. **Dashboard.** Point out the totals, both tank cards, the SIMULATED badge, the live DO sparkline, aerator state, recent alerts and the 15/30/60-minute forecasts.
2. **DO Monitoring and Prediction.** Show the species-specific bands: fish critical is below 3.0 mg/L, shrimp below 3.5. Then show the dashed forecast line and the operating profile.
3. **My Farms.** Click *Set GPS location*, then *Use my current location*. The browser asks for permission. Show that you can also click on the map to correct the location.
4. **AI Assistant.** Ask "Which tank has the highest risk?", then "Why did the aerator turn ON?", then "Find nearby shrimp feed shops". Every answer comes from real records, and the sample listings are labelled.

## 2. The safety loop (admin@aquasmart.example in a second browser)
1. Go to **Admin → System Settings → Demo scenarios**. Select FISH_TANK_01, choose 4 minutes, then click **Do Crash**.
2. In the farmer window, open **Aerator Management** and **Dashboard**. Watch this sequence:
   1. DO falls.
   2. The status moves Warning → High risk.
   3. A notification appears.
   4. The aerator switches **ON** with reason *DO below ON threshold*.
   5. It escalates to *Critical DO — emergency*.
   6. After the scenario ends, DO recovers and the aerator turns OFF once DO is at or above 6.0 mg/L and the 60-minute minimum runtime has passed.
3. Run **Sensor Disconnect**. The tank shows **STALE** (old values are never shown as live), and the aerator turns ON as a *sensor fail-safe*.
4. Run **Aerator Fault**. The aerator runs but DO keeps falling, which raises a *Possible aerator fault* alert.
5. Explain that the ESP32 firmware runs these same rules locally, so this works even without internet.

## 3. Admin control centre
- **Dataset Management:** six synthetic datasets with their quality summaries and label distributions. Approve, reject and archive need a reason, which is written to the audit log. Then log in as the farmer and show the page is not reachable (it redirects, and the API returns 403).
- **ML Model Registry:** RF v1 is deployed. Its MAE is about 31–44% lower than persistence across the three horizons. The confusion matrix is shown, along with the *SYNTHETIC only* caveat. Train v2 with Gradient Boosting, then approve, deploy and roll back.
- **Audit Logs:** filter by `DENIED` to show blocked access attempts.

## 4. Technician (technician@aquasmart.example / Tech@12345)
Open the assigned request **SR-000001**. The farm location appears because the farmer chose to share it. Accept the job, add inspection notes, upload a photo and complete it. Then show the farmer's view updating.

## 5. Isolation (farmer2@aquasmart.example)
This account sees no tanks. Opening another farmer's tank URL returns *not found*.
