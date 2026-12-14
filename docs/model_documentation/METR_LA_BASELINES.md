# METR-LA Baseline Forecasting

## Purpose
Validate the forecasting pipeline end to end before any Kenyan traffic data exists. METR-LA is a Los Angeles freeway speed dataset; it is not Kenyan data and these metrics must never be presented as a Kenya result.

## Dataset
- Source: Zenodo record 5146275, `METR-LA.csv`, CC BY 4.0, DOI 10.5281/zenodo.5146275.
- Citation: Li, Y., Yu, R., Shahabi, C., Liu, Y. (2018). Diffusion Convolutional Recurrent Neural Network. ICLR.
- Format: one row per 5-minute timestamp, one column per sensor, speed in mph.
- Quality check: a speed of 0 encodes a missing reading. Zeros are masked before feature construction and reported in `data/metadata/metr-la_dataset.json`.
- Integrity: MD5 compared with the published checksum `d3adaa79856bf610f25558fc242c7190`.

## Method
- Sensors: the 10 sensors with the highest non-missing coverage (deterministic selection).
- Features: current speed, lags 1-3 steps, rolling means of 6 and 12 past steps, hour of day, minute of day, day of week, weekend flag, and sine/cosine encodings of time of day and day of week.
- Leakage control: every rolling statistic uses `shift(1)`, so only past observations are visible. Splits are made on `target_timestamp` (70/15/15). Sensor id encoding is fitted on the training split only.
- Horizons: 5, 15 and 30 minutes (1, 3 and 6 five-minute steps).
- Baseline models: persistence, historical mean per (sensor, weekday, time of day), Ridge, Random Forest, histogram gradient boosting.
- Metrics: MAE, RMSE, WAPE. MAPE is reported only for actual speeds of at least 20 mph because ratios are unstable at low speeds.

## Results
Run on the complete series: 34,272 timestamps (2012-03-01 to 2012-06-27, 8.11% zero-encoded missing), 10 highest-coverage sensors, 220k-221k training rows per horizon. Test-set metrics in mph:

| Horizon | Persistence | Historical mean | Ridge | Random Forest | Gradient boosting |
|---|---|---|---|---|---|
| 5 min | 2.17 | 2.65 | 2.00 | 1.79 | **1.77** |
| 15 min | 2.57 | 2.65 | 2.41 | 2.11 | **2.09** |
| 30 min | 3.00 | 2.65 | 2.92 | 2.35 | **2.32** |

Test WAPE for gradient boosting: 2.8% (5 min), 3.3% (15 min), 3.7% (30 min).

Interpretation: gradient boosting beats persistence by 0.40 mph at 5 minutes, 0.48 at 15 minutes and 0.68 at 30 minutes. At 30 minutes it also beats the historical mean by 0.33 mph, so the gain is real forecasting skill rather than an artefact of traffic being stable. Random Forest is within 0.03 mph but costs about 8x the training time (32 s vs 4 s), making gradient boosting the preferred baseline.

An earlier run restricted to the first 4,061 timestamps (12% of the time span) produced MAE of 2.38 / 2.78 / 3.03. The complete series is easier to predict because it contains a full seasonal cycle, which is why the final numbers are lower. Do not cite the subset numbers.

## Reproduce
```
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --download
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --sensors 10 --horizons 1,3,6 --models persistence,historical-mean,ridge,random-forest,gradient-boosting --plots --register-db
```

Artifacts: metrics in `data/metadata/experiments/`, charts in `data/metadata/figures/`, models in `ml_training/checkpoints/`, run rows in the `model_experiments` table.

## Limitations
- United States freeway data, not Kenyan roads, matatus, boda bodas or Nairobi congestion patterns.
- Point sensors, so no spatial neighbour features until a road graph with geometry is available.
- Only 10 of 207 sensors are used to keep training tractable on CPU; a full-network run is the next step.
- No live Kenyan traffic feed exists yet, so no model here is served in the product.
