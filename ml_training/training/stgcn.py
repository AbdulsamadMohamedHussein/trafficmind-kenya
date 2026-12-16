"""Spatio-Temporal Graph Convolutional Network (STGCN) for traffic forecasting.

The model alternates spatial graph convolution (aggregating information across
sensors using the road-network adjacency) with temporal 1-D convolution
(capturing speed trends along the time axis).

The adjacency matrix is either loaded from a trusted research artifact
(PEMS-BAY) or estimated from training-data speed correlations (METR-LA).

This model is trained on US freeway benchmarks and is NOT a Kenyan traffic
model. Any downstream use must carry the ``is_kenya_prediction: false``
disclaimer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset


# ---------------------------------------------------------------------------
# Data reshaping
# ---------------------------------------------------------------------------

def build_stgcn_tensor(
    frame: pd.DataFrame,
    sensors: list[str],
    seq_len: int,
    horizon_steps: int,
    feature_cols: list[str] | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Pivot the supervised frame into an (T, N, seq_len, F) tensor and targets.

    For each target timestamp ``t``, the input is a window of the previous
    ``seq_len`` observations for every selected sensor. The target is the
    speed ``horizon_steps`` ahead for the same sensor.
    """
    if feature_cols is None:
        feature_cols = ["speed_t", "speed_t_1", "speed_t_2", "speed_t_3",
                        "hour_sin", "hour_cos", "dow_sin", "dow_cos", "is_weekend"]

    sensor_list = sorted(sensors)
    n_sensors = len(sensor_list)
    n_features = len(feature_cols)

    # Pivot so rows are timestamps, columns are (sensor, feature).
    pivot = frame.pivot_table(
        index="timestamp",
        columns="sensor_id",
        values=[*feature_cols, "target"],
        aggfunc="first",
    )

    timestamps = sorted(pivot.index)
    ts_to_idx = {ts: i for i, ts in enumerate(timestamps)}

    # Dense (T, N, F) feature cube and (T, N) target matrix, filled column-wise
    # so the whole dataset costs a handful of pandas conversions.
    features = np.full((len(timestamps), n_sensors, n_features), np.nan, dtype="float32")
    targets = np.full((len(timestamps), n_sensors), np.nan, dtype="float32")
    for s_i, sensor in enumerate(sensor_list):
        for f_j, col in enumerate(feature_cols):
            if (col, sensor) not in pivot.columns:
                raise KeyError(f"Feature {col!r} missing for sensor {sensor!r}.")
            features[:, s_i, f_j] = pivot[(col, sensor)].to_numpy(dtype="float32")
        targets[:, s_i] = pivot[("target", sensor)].to_numpy(dtype="float32")
    # Missing observations were zero-filled in the original per-cell loop.
    features = np.nan_to_num(features, nan=0.0)

    sequences: list[np.ndarray] = []
    target_rows: list[np.ndarray] = []
    for ts in frame["target_timestamp"].drop_duplicates().sort_values():
        idx = ts_to_idx.get(ts)
        # We need at least seq_len history before a target timestamp.
        if idx is None or idx < seq_len:
            continue
        target_row = targets[idx]
        if np.isnan(target_row).any():
            continue
        sequences.append(features[idx - seq_len:idx])
        target_rows.append(target_row)

    if not sequences:
        raise RuntimeError("No valid spatio-temporal samples could be built.")

    x = torch.from_numpy(np.stack(sequences, axis=0))  # (B, seq_len, N, F)
    y = torch.from_numpy(np.stack(target_rows, axis=0))  # (B, N)
    return x, y


# ---------------------------------------------------------------------------
# Graph utilities
# ---------------------------------------------------------------------------

def normalize_adjacency(adj: np.ndarray) -> np.ndarray:
    """Symmetric normalisation: D^{-1/2} (A + I) D^{-1/2}."""
    adj = adj.astype("float32")
    np.fill_diagonal(adj, 1.0)
    degree = adj.sum(axis=1)
    degree_inv_sqrt = np.zeros_like(degree)
    mask = degree > 0
    degree_inv_sqrt[mask] = np.power(degree[mask], -0.5)
    d_inv_sqrt = np.diag(degree_inv_sqrt)
    return d_inv_sqrt @ adj @ d_inv_sqrt


def correlation_adjacency(
    speeds: np.ndarray, sigma: float = 0.1, threshold: float = 0.3
) -> np.ndarray:
    """Build a Gaussian-kernel adjacency from a (T, N) speed matrix.

    ``speeds`` should contain no NaN. Used for datasets without a published
    adjacency matrix (METR-LA). Pairs with correlation below *threshold* are
    treated as disconnected so the graph captures only meaningful sensor
    relationships instead of noise.
    """
    corr = np.corrcoef(speeds, rowvar=False)  # (N, N)
    corr = np.nan_to_num(corr, nan=0.0)
    # Zero out weak correlations before the Gaussian kernel.
    corr = np.where(np.abs(corr) >= threshold, corr, 0.0)
    # Gaussian kernel on (1 - correlation).
    distance = 1.0 - corr
    adj = np.exp(-(distance ** 2) / (sigma ** 2))
    np.fill_diagonal(adj, 1.0)
    return adj.astype("float32")


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

class GraphConv(nn.Module):
    """Spatial graph convolution: A_hat @ X @ W."""

    def __init__(self, in_features: int, out_features: int, adjacency: torch.Tensor) -> None:
        super().__init__()
        self.register_buffer("adjacency", adjacency)
        self.linear = nn.Linear(in_features, out_features)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, T, N, F_in)
        agg = torch.einsum("nm,btmf->btnf", self.adjacency, x)
        return self.linear(agg)


class TemporalConv(nn.Module):
    """Gated 1-D convolution along the time axis."""

    def __init__(self, in_features: int, out_features: int, kernel_size: int = 3) -> None:
        super().__init__()
        self.conv = nn.Conv2d(in_features, out_features * 2, kernel_size=(kernel_size, 1), padding=(kernel_size // 2, 0))
        self.out_features = out_features

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, T, N, F) -> (B, F, T, N) for conv2d
        x = x.permute(0, 3, 1, 2)
        out = self.conv(x)  # (B, 2*F_out, T, N)
        value, gate = torch.chunk(out, 2, dim=1)
        out = value * torch.sigmoid(gate)
        return out.permute(0, 2, 3, 1)  # (B, T, N, F_out)


class STBlock(nn.Module):
    """Temporal -> Spatial -> Temporal with residual connection."""

    def __init__(self, in_features: int, hidden: int, adjacency: torch.Tensor, kernel_size: int = 3) -> None:
        super().__init__()
        self.temporal_in = TemporalConv(in_features, hidden, kernel_size)
        self.spatial = GraphConv(hidden, hidden, adjacency)
        self.temporal_out = TemporalConv(hidden, hidden, kernel_size)
        self.residual = nn.Conv2d(in_features, hidden, kernel_size=1) if in_features != hidden else nn.Identity()
        self.dropout = nn.Dropout(0.1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = x.permute(0, 3, 1, 2)  # (B, F, T, N)
        residual = self.residual(residual).permute(0, 2, 3, 1)
        h = self.temporal_in(x)
        h = F.relu(self.spatial(h))
        h = self.temporal_out(h)
        return self.dropout(F.relu(h + residual))


@dataclass
class STGCNConfig:
    seq_len: int = 6
    hidden: int = 32
    kernel_size: int = 3
    num_blocks: int = 2
    learning_rate: float = 1e-3
    epochs: int = 20
    batch_size: int = 64
    dropout: float = 0.1
    weight_decay: float = 1e-4
    patience: int = 5


class STGCNForecaster(nn.Module):
    """Stacked spatio-temporal blocks followed by an output projection."""

    def __init__(self, in_features: int, num_sensors: int, adjacency: torch.Tensor, config: STGCNConfig) -> None:
        super().__init__()
        blocks: list[nn.Module] = []
        prev = in_features
        for _ in range(config.num_blocks):
            blocks.append(STBlock(prev, config.hidden, adjacency, config.kernel_size))
            prev = config.hidden
        self.blocks = nn.ModuleList(blocks)
        self.output = nn.Linear(config.hidden, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        for block in self.blocks:
            x = block(x)
        # Average over the time axis and project to a single speed per sensor.
        x = x.mean(dim=1)  # (B, N, H)
        out = self.output(x).squeeze(-1)  # (B, N)
        return out


# ---------------------------------------------------------------------------
# Dataset and training
# ---------------------------------------------------------------------------

class STGCNDataset(Dataset):
    def __init__(self, x: torch.Tensor, y: torch.Tensor) -> None:
        self.x = x
        self.y = y

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        return self.x[idx], self.y[idx]


def compute_feature_stats(x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Per-feature mean and standard deviation over batch, time and sensors.

    Speeds arrive in km/h (tens of units) while the cyclical time features are
    already in [-1, 1]. Without this normalisation the raw speed channels
    dominate the first convolution and the L1 loss on raw targets trains
    slowly. Statistics must be computed on the training split only.
    """
    flat = x.reshape(-1, x.shape[-1])
    mean = flat.mean(dim=0)
    std = flat.std(dim=0)
    std = torch.where(std < 1e-6, torch.ones_like(std), std)
    return mean, std


def apply_feature_stats(
    x: torch.Tensor, mean: torch.Tensor, std: torch.Tensor
) -> torch.Tensor:
    return (x - mean) / std


def train_stgcn(
    train_x: torch.Tensor,
    train_y: torch.Tensor,
    val_x: torch.Tensor,
    val_y: torch.Tensor,
    adjacency: torch.Tensor,
    config: STGCNConfig | None = None,
    in_features: int = 9,
    device: str | None = None,
    standardize: bool = True,
) -> tuple[STGCNForecaster, dict[str, Any]]:
    config = config or STGCNConfig()
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    torch.manual_seed(42)

    # Standardise inputs and targets using training-split statistics only.
    if standardize:
        feature_mean, feature_std = compute_feature_stats(train_x)
        target_mean = train_y.mean()
        target_std = train_y.std()
        if float(target_std) < 1e-6:
            target_std = torch.ones_like(target_std)
        train_x = apply_feature_stats(train_x, feature_mean, feature_std)
        val_x = apply_feature_stats(val_x, feature_mean, feature_std)
        train_y = (train_y - target_mean) / target_std
        val_y = (val_y - target_mean) / target_std
    else:
        feature_mean = torch.zeros(train_x.shape[-1])
        feature_std = torch.ones(train_x.shape[-1])
        target_mean = torch.zeros(())
        target_std = torch.ones(())

    num_sensors = train_x.shape[2]

    train_ds = STGCNDataset(train_x, train_y)
    val_ds = STGCNDataset(val_x, val_y)
    train_loader = DataLoader(train_ds, batch_size=config.batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=config.batch_size, shuffle=False)

    model = STGCNForecaster(in_features, num_sensors, adjacency, config).to(device)
    optimizer = torch.optim.Adam(
        model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay
    )
    criterion = nn.L1Loss()

    best_val_mae = float("inf")
    best_state: dict | None = None
    epochs_without_improvement = 0

    for epoch in range(config.epochs):
        model.train()
        train_losses: list[float] = []
        for xb, yb in train_loader:
            xb, yb = xb.to(device), yb.to(device)
            optimizer.zero_grad()
            pred = model(xb)
            loss = criterion(pred, yb)
            loss.backward()
            optimizer.step()
            train_losses.append(loss.item())

        model.eval()
        val_losses: list[float] = []
        with torch.no_grad():
            for xb, yb in val_loader:
                xb, yb = xb.to(device), yb.to(device)
                pred = model(xb)
                val_losses.append(criterion(pred, yb).item())

        train_mae = float(np.mean(train_losses))
        val_mae = float(np.mean(val_losses))
        if val_mae < best_val_mae:
            best_val_mae = val_mae
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            epochs_without_improvement = 0
        else:
            epochs_without_improvement += 1

        if (epoch + 1) % 5 == 0 or epoch == 0:
            print(f"    epoch {epoch + 1:3d}/{config.epochs} train_mae={train_mae:.3f} val_mae={val_mae:.3f}")

        if epochs_without_improvement >= config.patience:
            print(f"    early stopping at epoch {epoch + 1} (no improvement for {config.patience} epochs)")
            break

    if best_state is not None:
        model.load_state_dict(best_state)

    info: dict[str, Any] = {
        "best_val_mae": best_val_mae,
        "standardized": standardize,
        "feature_mean": [float(v) for v in feature_mean],
        "feature_std": [float(v) for v in feature_std],
        "target_mean": float(target_mean),
        "target_std": float(target_std),
    }
    return model, info


def predict_stgcn(
    model: STGCNForecaster,
    x: torch.Tensor,
    device: str | None = None,
    feature_stats: tuple[torch.Tensor, torch.Tensor] | tuple[list[float], list[float]] | None = None,
    target_stats: tuple[float, float] | tuple[torch.Tensor, torch.Tensor] | None = None,
) -> np.ndarray:
    """Predict speeds, undoing the standardisation applied during training.

    ``feature_stats`` is ``(mean, std)`` per input feature and ``target_stats``
    is scalar ``(mean, std)`` for the speed target. Pass the values returned by
    ``train_stgcn``; omitting them leaves the model output untouched.
    """
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    model.eval()
    preds: list[np.ndarray] = []
    with torch.no_grad():
        for i in range(0, len(x), 256):
            batch = x[i:i + 256]
            if feature_stats is not None:
                mean = torch.as_tensor(feature_stats[0], dtype=batch.dtype)
                std = torch.as_tensor(feature_stats[1], dtype=batch.dtype)
                batch = (batch - mean) / std
            batch = batch.to(device)
            pred = model(batch).cpu().numpy()
            if target_stats is not None:
                target_mean = float(torch.as_tensor(target_stats[0]))
                target_std = float(torch.as_tensor(target_stats[1]))
                pred = pred * target_std + target_mean
            preds.append(pred)
    return np.concatenate(preds, axis=0)
