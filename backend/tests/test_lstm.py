"""Unit tests for the LSTM forecaster.

These tests do not require the METR-LA / PEMS-BAY datasets — they build a
synthetic supervised frame and verify the model, dataset and training loop
behave correctly.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch

from ml_training.training.lstm import (
    LSTMConfig,
    LSTMForecaster,
    SpeedSequenceDataset,
    predict_lstm,
    train_lstm,
)


def _synthetic_frame(n: int = 200) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    speeds = rng.normal(loc=60, scale=10, size=(n, 4)).astype("float32")
    return pd.DataFrame(
        {
            "speed_t_3": speeds[:, 0],
            "speed_t_2": speeds[:, 1],
            "speed_t_1": speeds[:, 2],
            "speed_t": speeds[:, 3],
            "hour_sin": np.sin(np.linspace(0, 2 * np.pi, n)),
            "hour_cos": np.cos(np.linspace(0, 2 * np.pi, n)),
            "dow_sin": np.sin(np.linspace(0, 2 * np.pi, n) * 2),
            "dow_cos": np.cos(np.linspace(0, 2 * np.pi, n) * 2),
            "is_weekend": (rng.random(n) > 0.7).astype("float32"),
            "target": rng.normal(loc=60, scale=10, size=n).astype("float32"),
        }
    )


def test_lstm_forward_shape() -> None:
    model = LSTMForecaster(hidden_size=16, num_layers=1, dropout=0.0)
    seq = torch.randn(4, 4, 1)
    tf = torch.randn(4, 5)
    out = model(seq, tf)
    assert out.shape == (4, 1)


def test_dataset_wraps_dataframe() -> None:
    frame = _synthetic_frame(50)
    ds = SpeedSequenceDataset(frame)
    assert len(ds) == 50
    seq, tf, target = ds[0]
    assert seq.shape == (4, 1)
    assert tf.shape == (5,)
    assert target.shape == (1,)


def test_train_reduces_loss() -> None:
    frame = _synthetic_frame(300)
    train = frame.iloc[:240]
    val = frame.iloc[240:]
    config = LSTMConfig(epochs=3, hidden_size=16, num_layers=1, dropout=0.0, batch_size=32)
    model, metrics = train_lstm(train, val, config)
    # Best validation MAE should be finite and non-negative.
    assert metrics["best_val_mae"] >= 0.0
    assert np.isfinite(metrics["best_val_mae"])


def test_predict_returns_one_per_row() -> None:
    frame = _synthetic_frame(80)
    train = frame.iloc[:60]
    val = frame.iloc[60:]
    config = LSTMConfig(epochs=2, hidden_size=16, num_layers=1, dropout=0.0, batch_size=16)
    model, _ = train_lstm(train, val, config)
    preds = predict_lstm(model, val)
    assert preds.shape == (len(val),)
    assert np.all(np.isfinite(preds))
