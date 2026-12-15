"""LSTM traffic forecaster implemented in PyTorch.

The model consumes a short sequence of past speeds (the same lags used by the
tabular baselines) together with cyclical time features. It is trained on the
same chronological train/validation/test splits so results are directly
comparable to the ridge / random-forest / gradient-boosting baselines.

This model is trained on US freeway benchmarks (METR-LA / PEMS-BAY) and is
NOT a Kenyan traffic model. Any downstream use must carry the
``is_kenya_prediction: false`` disclaimer.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset


@dataclass
class LSTMConfig:
    seq_len: int = 4
    hidden_size: int = 64
    num_layers: int = 2
    dropout: float = 0.2
    learning_rate: float = 1e-3
    epochs: int = 30
    batch_size: int = 256


# The speed lags produced by build_supervised, oldest first.
SPEED_LAG_COLUMNS = ["speed_t_3", "speed_t_2", "speed_t_1", "speed_t"]
TIME_FEATURE_COLUMNS = ["hour_sin", "hour_cos", "dow_sin", "dow_cos", "is_weekend"]


class SpeedSequenceDataset(Dataset):
    """Wrap a supervised DataFrame into (sequence, time_features, target) tensors."""

    def __init__(self, frame: pd.DataFrame, target: str = "target") -> None:
        sequences = frame[SPEED_LAG_COLUMNS].to_numpy(dtype="float32")
        # Reshape to (samples, seq_len, 1) — one feature (speed) per timestep.
        self.sequences = torch.from_numpy(sequences).unsqueeze(-1)
        self.time_features = torch.from_numpy(
            frame[TIME_FEATURE_COLUMNS].to_numpy(dtype="float32")
        )
        self.targets = torch.from_numpy(frame[target].to_numpy(dtype="float32")).unsqueeze(-1)

    def __len__(self) -> int:
        return len(self.targets)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        return self.sequences[idx], self.time_features[idx], self.targets[idx]


class LSTMForecaster(nn.Module):
    """LSTM over the speed sequence, fused with time features before the head."""

    def __init__(
        self,
        input_size: int = 1,
        time_feature_size: int = len(TIME_FEATURE_COLUMNS),
        hidden_size: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fusion = nn.Linear(hidden_size + time_feature_size, hidden_size)
        self.head = nn.Linear(hidden_size, 1)
        self.activation = nn.ReLU()

    def forward(self, sequence: torch.Tensor, time_features: torch.Tensor) -> torch.Tensor:
        _, (h_n, _) = self.lstm(sequence)
        last_hidden = h_n[-1]  # (batch, hidden_size)
        fused = torch.cat([last_hidden, time_features], dim=-1)
        fused = self.activation(self.fusion(fused))
        return self.head(fused)


def train_lstm(
    train: pd.DataFrame,
    validation: pd.DataFrame,
    config: LSTMConfig | None = None,
    device: str | None = None,
) -> tuple[LSTMForecaster, dict[str, float]]:
    """Train an LSTM forecaster and return the model plus validation metrics."""
    config = config or LSTMConfig()
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    torch.manual_seed(42)

    train_ds = SpeedSequenceDataset(train)
    val_ds = SpeedSequenceDataset(validation)
    train_loader = DataLoader(train_ds, batch_size=config.batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=config.batch_size, shuffle=False)

    model = LSTMForecaster(
        hidden_size=config.hidden_size,
        num_layers=config.num_layers,
        dropout=config.dropout,
    ).to(device)

    optimizer = torch.optim.Adam(model.parameters(), lr=config.learning_rate)
    criterion = nn.L1Loss()  # MAE, directly comparable to baseline MAE.

    best_val_mae = float("inf")
    best_state: dict | None = None
    history: dict[str, list[float]] = {"train_mae": [], "val_mae": []}

    for epoch in range(config.epochs):
        model.train()
        train_losses: list[float] = []
        for seq, tf, target in train_loader:
            seq, tf, target = seq.to(device), tf.to(device), target.to(device)
            optimizer.zero_grad()
            pred = model(seq, tf)
            loss = criterion(pred, target)
            loss.backward()
            optimizer.step()
            train_losses.append(loss.item())

        model.eval()
        val_losses: list[float] = []
        with torch.no_grad():
            for seq, tf, target in val_loader:
                seq, tf, target = seq.to(device), tf.to(device), target.to(device)
                pred = model(seq, tf)
                val_losses.append(criterion(pred, target).item())

        train_mae = float(np.mean(train_losses))
        val_mae = float(np.mean(val_losses))
        history["train_mae"].append(train_mae)
        history["val_mae"].append(val_mae)

        if val_mae < best_val_mae:
            best_val_mae = val_mae
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

        if (epoch + 1) % 5 == 0 or epoch == 0:
            print(f"    epoch {epoch + 1:3d}/{config.epochs} train_mae={train_mae:.3f} val_mae={val_mae:.3f}")

    if best_state is not None:
        model.load_state_dict(best_state)

    metrics = {
        "best_val_mae": best_val_mae,
        "final_train_mae": history["train_mae"][-1],
        "final_val_mae": history["val_mae"][-1],
        "epochs_run": config.epochs,
    }
    return model, metrics


def predict_lstm(
    model: LSTMForecaster,
    frame: pd.DataFrame,
    device: str | None = None,
) -> np.ndarray:
    """Return predictions for every row in *frame*."""
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    model.eval()
    ds = SpeedSequenceDataset(frame)
    loader = DataLoader(ds, batch_size=512, shuffle=False)
    preds: list[np.ndarray] = []
    with torch.no_grad():
        for seq, tf, _ in loader:
            seq, tf = seq.to(device), tf.to(device)
            pred = model(seq, tf).squeeze(-1).cpu().numpy()
            preds.append(pred)
    return np.concatenate(preds)
