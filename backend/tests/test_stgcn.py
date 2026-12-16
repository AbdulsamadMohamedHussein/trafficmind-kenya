"""Unit tests for the STGCN forecaster and graph utilities."""

from __future__ import annotations

import numpy as np
import torch

from ml_training.training.stgcn import (
    STGCNConfig,
    STGCNForecaster,
    STGCNDataset,
    apply_feature_stats,
    compute_feature_stats,
    correlation_adjacency,
    normalize_adjacency,
    predict_stgcn,
    train_stgcn,
)


def test_normalize_adjacency_is_symmetric_finite() -> None:
    adj = np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 1.0], [0.0, 1.0, 0.0]], dtype="float32")
    norm = normalize_adjacency(adj)
    assert norm.shape == (3, 3)
    assert np.allclose(norm, norm.T)
    assert np.all(np.isfinite(norm))
    assert np.all(norm >= 0.0)


def test_correlation_adjacency_is_square_symmetric() -> None:
    rng = np.random.default_rng(0)
    speeds = rng.normal(size=(100, 5)).astype("float32")
    adj = correlation_adjacency(speeds)
    assert adj.shape == (5, 5)
    assert np.allclose(adj, adj.T)
    assert np.all(adj >= 0.0)


def test_stgcn_forward_shape() -> None:
    adj = normalize_adjacency(np.random.rand(6, 6).astype("float32"))
    adj_t = torch.from_numpy(adj)
    model = STGCNForecaster(in_features=9, num_sensors=6, adjacency=adj_t,
                            config=STGCNConfig(hidden=16, num_blocks=1))
    x = torch.randn(4, 6, 6, 9)  # (B, T, N, F)
    out = model(x)
    assert out.shape == (4, 6)


def test_stgcn_dataset_wraps_tensors() -> None:
    x = torch.randn(10, 6, 4, 9)
    y = torch.randn(10, 4)
    ds = STGCNDataset(x, y)
    assert len(ds) == 10
    xb, yb = ds[0]
    assert xb.shape == (6, 4, 9)
    assert yb.shape == (4,)


def test_train_stgcn_produces_finite_mae() -> None:
    adj = normalize_adjacency(np.random.rand(5, 5).astype("float32"))
    adj_t = torch.from_numpy(adj)
    train_x = torch.randn(64, 6, 5, 9)
    train_y = torch.randn(64, 5) * 10 + 60
    val_x = torch.randn(16, 6, 5, 9)
    val_y = torch.randn(16, 5) * 10 + 60
    config = STGCNConfig(epochs=2, hidden=16, num_blocks=1, batch_size=16)
    model, metrics = train_stgcn(train_x, train_y, val_x, val_y, adj_t, config, in_features=9)
    assert np.isfinite(metrics["best_val_mae"])
    assert metrics["best_val_mae"] >= 0.0


def test_compute_feature_stats_standardises_inputs() -> None:
    scale = torch.tensor([10.0, 10.0, 10.0, 10.0, 1.0, 1.0, 1.0, 1.0, 1.0])
    x = torch.randn(8, 6, 4, 9) * scale
    mean, std = compute_feature_stats(x)
    assert mean.shape == (9,)
    assert std.shape == (9,)
    z = apply_feature_stats(x, mean, std).reshape(-1, 9)
    assert torch.allclose(z.mean(dim=0), torch.zeros(9), atol=1e-5)
    assert torch.allclose(z.std(dim=0), torch.ones(9), atol=1e-4)


def test_train_stgcn_reports_standardisation_stats() -> None:
    adj = normalize_adjacency(np.random.rand(5, 5).astype("float32"))
    adj_t = torch.from_numpy(adj)
    train_x = torch.randn(64, 6, 5, 9) * 10
    train_y = torch.randn(64, 5) * 10 + 60
    val_x = torch.randn(16, 6, 5, 9) * 10
    val_y = torch.randn(16, 5) * 10 + 60
    config = STGCNConfig(epochs=2, hidden=16, num_blocks=1, batch_size=16)
    model, metrics = train_stgcn(
        train_x, train_y, val_x, val_y, adj_t, config, in_features=9, standardize=True
    )
    assert metrics["standardized"] is True
    assert len(metrics["feature_mean"]) == 9
    assert len(metrics["feature_std"]) == 9
    assert metrics["target_std"] > 0.0

    feature_stats = (
        torch.tensor(metrics["feature_mean"], dtype=torch.float32),
        torch.tensor(metrics["feature_std"], dtype=torch.float32),
    )
    target_stats = (metrics["target_mean"], metrics["target_std"])
    preds = predict_stgcn(model, val_x, feature_stats=feature_stats, target_stats=target_stats)
    assert preds.shape == val_y.shape
    # Denormalised output must live back on the km/h scale, not near zero.
    assert abs(float(preds.mean()) - 60.0) < 20.0


def test_train_stgcn_can_disable_standardisation() -> None:
    adj = normalize_adjacency(np.random.rand(4, 4).astype("float32"))
    adj_t = torch.from_numpy(adj)
    x = torch.randn(16, 6, 4, 9)
    y = torch.randn(16, 4) * 10 + 60
    config = STGCNConfig(epochs=1, hidden=8, num_blocks=1, batch_size=8)
    _, metrics = train_stgcn(
        x, y, x, y, adj_t, config, in_features=9, standardize=False
    )
    assert metrics["standardized"] is False
    assert metrics["target_mean"] == 0.0
    assert metrics["target_std"] == 1.0


def test_predict_stgcn_returns_matching_shape() -> None:
    adj = normalize_adjacency(np.random.rand(4, 4).astype("float32"))
    adj_t = torch.from_numpy(adj)
    model = STGCNForecaster(in_features=9, num_sensors=4, adjacency=adj_t,
                            config=STGCNConfig(hidden=8, num_blocks=1))
    x = torch.randn(20, 6, 4, 9)
    preds = predict_stgcn(model, x)
    assert preds.shape == (20, 4)
    assert np.all(np.isfinite(preds))
