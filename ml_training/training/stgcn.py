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

    # Pivot so rows are timestamps, columns are (sensor, feature).
    pivot = frame.pivot_table(
        index="timestamp",
        columns="sensor_id",
        values=[*feature_cols, "target"],
        aggfunc="first",
    )

    timestamps = sorted(pivot.index)
    ts_to_idx = {ts: i for i, ts in enumerate(timestamps)}
    sensor_list = sorted(sensors)
    n_sensors = len(sensor_list)
    n_features = len(feature_cols)

    # We need at least seq_len history before a target timestamp.
    sequences: list[np.ndarray] = []
    targets: list[np.ndarray] = []

    target_ts = frame["target_timestamp"].drop_duplicates().sort_values()
    for ts in target_ts:
        idx = ts_to_idx.get(ts)
        if idx is None or idx < seq_len:
            continue
        # Collect the seq_len timestamps ending just before the target.
        window_indices = list(range(idx - seq_len, idx))
        feature_block = np.zeros((seq_len, n_sensors, n_features), dtype="float32")
        target_block = np.zeros(n_sensors, dtype="float32")
        valid = True
        for s_i, sensor in enumerate(sensor_list):
            for f_j, col in enumerate(feature_cols):
                try:
                    vals = pivot[(col, sensor)]
                except KeyError:
                    valid = False
                    break
                for t_k, win_idx in enumerate(window_indices):
                    val = vals.iloc[win_idx] if win_idx < len(vals) else np.nan
                    feature_block[t_k, s_i, f_j] = 0.0 if pd.isna(val) else float(val)
            if not valid:
                break
            try:
                target_block[s_i] = float(pivot[("target", sensor)].iloc[idx])
            except (KeyError, IndexError):
                target_block[s_i] = np.nan
        if valid and not np.any(np.isnan(target_block)):
            sequences.append(feature_block)
            targets.append(target_block)

    if not sequences:
        raise RuntimeError("No valid spatio-temporal samples could be built.")

    x = torch.from_numpy(np.stack(sequences, axis=0))  # (B, seq_len, N, F)
    y = torch.from_numpy(np.stack(targets, axis=0))    # (B, N)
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


def train_stgcn(
    train_x: torch.Tensor,
    train_y: torch.Tensor,
    val_x: torch.Tensor,
    val_y: torch.Tensor,
    adjacency: torch.Tensor,
    config: STGCNConfig | None = None,
    in_features: int = 9,
    device: str | None = None,
) -> tuple[STGCNForecaster, dict[str, float]]:
    config = config or STGCNConfig()
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    torch.manual_seed(42)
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

    return model, {"best_val_mae": best_val_mae}


def predict_stgcn(model: STGCNForecaster, x: torch.Tensor, device: str | None = None) -> np.ndarray:
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    model.eval()
    preds: list[np.ndarray] = []
    with torch.no_grad():
        for i in range(0, len(x), 256):
            batch = x[i:i + 256].to(device)
            pred = model(batch).cpu().numpy()
            preds.append(pred)
    return np.concatenate(preds, axis=0)
