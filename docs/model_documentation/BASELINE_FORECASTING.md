# Baseline Traffic Forecasting

## Purpose
Validate the forecasting pipeline before any Kenyan traffic data exists, using two public freeway datasets. Neither dataset is Kenyan; these metrics must never be presented as a Kenya result.

## Datasets
- METR-LA: Los Angeles, 207 sensors, 34,272 five-minute steps.
- PEMS-BAY: San Francisco Bay Area, 325 sensors, 52,116 five-minute steps.
- Source: Zenodo record 5146275, CC BY 4.0, DOI 10.5281/zenodo.5146275.
- Citation: Li, Y., Yu, R., Shahabi, C., Liu, Y. (2018). Diffusion Convolutional Recurrent Neural Network. ICLR.
- Integrity: MD5 verified against the published checksums (`d3adaa79...` for METR-LA, `c8dea589...` for PEMS-BAY).
- Quality: a speed of 0 encodes a missing reading; zeros are masked before feature construction. METR-LA full series is 8.11% zero-encoded missing.
- PEMS-BAY also ships `adj_mx_bay.pkl`, a 325x325 sensor graph with 2,694 edges and a median of 8 neighbours per sensor.

## Method
- Sensors: the 10 sensors with the highest non-missing coverage, selected deterministically.
- Features: current speed, lags 1-3 steps, rolling means of 6 and 12 past steps, hour, minute of day, weekday, weekend flag, sine/cosine encodings of time of day and weekday.
- Optional PEMS-BAY features: neighbour speed mean and standard deviation from the published graph.
- Leakage control: rolling statistics use `shift(1)`; splits are made on `target_timestamp` (70/15/15); sensor encoding is fitted on the training split.
- Horizons: 5, 15 and 30 minutes.
- Models: persistence, historical mean, Ridge, Random Forest, histogram gradient boosting.
- Metrics: MAE, RMSE, WAPE. MAPE is only reported for speeds of at least 20 mph.

## Results: METR-LA (test MAE, mph)
| Horizon | Persistence | Historical mean | Ridge | Random Forest | Gradient boosting | WAPE |
|---|---|---|---|---|---|---|
| 5 min | 2.17 | 2.65 | 2.00 | 1.79 | 1.77 | 2.8% |
| 15 min | 2.57 | 2.65 | 2.41 | 2.11 | 2.09 | 3.3% |
| 30 min | 3.00 | 2.65 | 2.92 | 2.35 | 2.32 | 3.7% |

## Results: PEMS-BAY (test MAE, mph, with sensor graph)
| Horizon | Persistence | Historical mean | Ridge | Gradient boosting | WAPE |
|---|---|---|---|---|---|
| 5 min | 0.92 | 3.32 | 0.92 | 0.87 | 1.4% |
| 15 min | 1.52 | 3.32 | 1.55 | 1.36 | 2.2% |
| 30 min | 2.07 | 3.32 | 2.12 | 1.71 | 2.7% |

## Neighbour feature ablation (PEMS-BAY, gradient boosting)
| Horizon | With graph | Without graph | Difference |
|---|---|---|---|
| 5 min | 0.87 | 0.86 | +0.01 (worse) |
| 15 min | 1.36 | 1.34 | +0.02 (worse) |
| 30 min | 1.71 | 1.71 | 0.00 |

The sensor graph gave no measurable benefit in this configuration. Plausible reasons: only 10 sensors were sampled, each already has its own three lags and two rolling means, and freeway speeds are strongly autocorrelated, leaving little for neighbour averages to add. This is a negative result and is reported as such. Capturing spatial structure properly needs a graph model rather than hand-built neighbour averages.

## Interpretation
- Gradient boosting beats persistence at every horizon on both datasets, and the margin widens with horizon: 0.40 / 0.48 / 0.68 mph on METR-LA and 0.05 / 0.16 / 0.36 mph on PEMS-BAY.
- PEMS-BAY is easier because Bay Area freeways are more consistently free-flowing; its historical-mean baseline is poor because speed depends heavily on time of day.
- Absolute errors are small (under 2 mph), but both datasets are freeway loop detectors, not Kenyan urban mixed traffic.

## Reproduce
```
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --download
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset metr-la --sensors 10 --horizons 1,3,6 --plots --register-db
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset pems-bay --sensors 10 --horizons 1,3,6 --plots --register-db
backend\.venv\Scripts\python.exe -m ml_training.run_baselines --dataset pems-bay --sensors 10 --horizons 1,3,6 --models persistence,gradient-boosting --no-neighbours
```

Artifacts: metrics in `data/metadata/experiments/`, charts in `data/metadata/figures/`, models in `ml_training/checkpoints/`, rows in the `model_experiments` table.

## Limitations
- United States freeway detector data, not Kenyan roads, matatus, boda bodas or Nairobi congestion.
- 10 of 207 (METR-LA) and 10 of 325 (PEMS-BAY) sensors are used for CPU tractability.
- No live Kenyan traffic feed exists, so none of these models is served in the product.
- The neighbour-feature ablation is a negative result; spatial modelling remains future work.
