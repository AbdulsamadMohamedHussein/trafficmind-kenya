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

## Deep learning forecasters (METR-LA)
Same sensors, splits and horizons as the tabular baselines, so the rows below are directly comparable. LSTM: 30 epochs, hidden size 64, 2 layers, 4 speed lags plus time features. STGCN: 20 epochs, hidden 32, 2 spatio-temporal blocks, 6-step window, correlation adjacency estimated from the training split only.

| Horizon | Gradient boosting | LSTM | STGCN |
|---|---|---|---|
| 5 min | 1.77 | 1.82 | 1.97 |
| 15 min | 2.09 | 2.18 | 2.20 |
| 30 min | 2.32 | 2.56 | 2.43 |

Gradient boosting wins at every horizon. LSTM and STGCN are within 0.1-0.2 mph of it at 5 and 15 minutes; at 30 minutes STGCN edges past LSTM but the gap to gradient boosting widens. With ten sensors and a six-step window there is little temporal or spatial structure left of the spatial graph to exploit, so the deep models do not earn their extra cost here. That is a property of this small benchmark configuration, not evidence that graph models are worthless on larger sensor counts.

### STGCN correction
The first STGCN release was a near-constant predictor: 4.75 / 4.94 / 5.50 mph test MAE with predictions that barely varied across sensors. The cause was missing input standardisation — raw speeds (mean 62.8, std 8.85 mph) went into the first temporal convolution next to time features in [-1, 1], and the L1 loss was computed on raw targets, so the network only learned the training mean. Training now standardises features and targets from training-split statistics and the serving path denormalises, which produced the numbers above.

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
backend\.venv\Scripts\python.exe -m ml_training.run_deep --dataset metr-la --sensors 10 --horizons 1,3,6
backend\.venv\Scripts\python.exe -m ml_training.run_stgcn --dataset metr-la --sensors 10 --horizons 1,3,6
```

Artifacts: metrics in `data/metadata/experiments/`, charts in `data/metadata/figures/`, models in `ml_training/checkpoints/`, rows in the `model_experiments` table.

## Limitations
- United States freeway detector data, not Kenyan roads, matatus, boda bodas or Nairobi congestion.
- 10 of 207 (METR-LA) and 10 of 325 (PEMS-BAY) sensors are used for CPU tractability.
- No live Kenyan traffic feed exists. The benchmark models are served only as clearly labelled demonstrations through the /predictions endpoints, every response carries `is_kenya_prediction: false`, and the segments they are attached to have no observed Kenyan speed to condition on.
- Dataset speeds are miles per hour (METR-LA tops out at 70.0 mph). Metrics in this document are mph; the API converts model input and output at the boundary so its `predicted_speed_kmh` field is genuinely km/h.
- The neighbour-feature ablation is a negative result; spatial modelling remains future work.
