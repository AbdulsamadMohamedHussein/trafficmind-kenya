"""Feature construction and chronological splitting without future leakage."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

FEATURE_COLUMNS = [
    "sensor_id",
    "speed_t",
    "speed_t_1",
    "speed_t_2",
    "speed_t_3",
    "speed_mean_6",
    "speed_mean_12",
    "hour",
    "minute_of_day",
    "day_of_week",
    "is_weekend",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
]

NEIGHBOUR_FEATURE_COLUMNS = ["neighbour_speed_mean", "neighbour_speed_std"]


def feature_columns(include_neighbours: bool = False) -> list[str]:
    return [*FEATURE_COLUMNS, *NEIGHBOUR_FEATURE_COLUMNS] if include_neighbours else list(FEATURE_COLUMNS)

TARGET_COLUMN = "target"
TIMESTAMP_COLUMN = "timestamp"


def select_sensors(frame: pd.DataFrame, count: int, min_coverage: float = 0.9) -> list[str]:
    """Choose the most complete sensors deterministically (highest coverage, then name)."""
    coverage = frame.replace(0.0, np.nan).notna().mean()
    eligible = coverage[coverage >= min_coverage].sort_values(ascending=False)
    if eligible.empty:
        eligible = coverage.sort_values(ascending=False)
    return list(eligible.index[:count])


def build_supervised(
    frame: pd.DataFrame,
    horizon_steps: int,
    sensors: Sequence[str],
    lags: Sequence[int] = (1, 2, 3),
    neighbour_lookup: dict[str, list[str]] | None = None,
) -> pd.DataFrame:
    """Build one row per (sensor, timestamp) with past-only features and a future target."""
    if horizon_steps < 1:
        raise ValueError("horizon_steps must be at least 1.")

    blocks: list[pd.DataFrame] = []
    for sensor in sensors:
        series = frame[sensor].astype("float64").replace(0.0, np.nan)
        block = pd.DataFrame({"speed_t": series}, index=frame.index)
        for lag in lags:
            block[f"speed_t_{lag}"] = series.shift(lag)
        block["speed_mean_6"] = series.shift(1).rolling(6, min_periods=3).mean()
        block["speed_mean_12"] = series.shift(1).rolling(12, min_periods=6).mean()
        if neighbour_lookup is not None:
            neighbours = [name for name in neighbour_lookup.get(sensor, []) if name in frame.columns]
            if neighbours:
                neighbour_speeds = frame[neighbours].astype("float64").replace(0.0, np.nan)
                block["neighbour_speed_mean"] = neighbour_speeds.mean(axis=1)
                block["neighbour_speed_std"] = neighbour_speeds.std(axis=1, ddof=0)
            else:
                block["neighbour_speed_mean"] = series
                block["neighbour_speed_std"] = 0.0
        block["target"] = series.shift(-horizon_steps)
        block["sensor_id"] = sensor
        block["target_timestamp"] = block.index + pd.Timedelta(minutes=5 * horizon_steps)
        blocks.append(block)

    dataset = pd.concat(blocks)
    dataset.index.name = TIMESTAMP_COLUMN

    timestamp_index = dataset.index
    dataset["hour"] = timestamp_index.hour
    dataset["minute_of_day"] = timestamp_index.hour * 60 + timestamp_index.minute
    dataset["day_of_week"] = timestamp_index.dayofweek
    dataset["is_weekend"] = (timestamp_index.dayofweek >= 5).astype(int)
    # Cyclical encoding keeps 23:55 close to 00:05 for linear and tree models.
    hour_fraction = (timestamp_index.hour + timestamp_index.minute / 60.0) / 24.0
    day_fraction = timestamp_index.dayofweek / 7.0
    dataset["hour_sin"] = np.sin(2 * np.pi * hour_fraction)
    dataset["hour_cos"] = np.cos(2 * np.pi * hour_fraction)
    dataset["dow_sin"] = np.sin(2 * np.pi * day_fraction)
    dataset["dow_cos"] = np.cos(2 * np.pi * day_fraction)

    required = [*feature_columns(neighbour_lookup is not None), TARGET_COLUMN]
    dataset = dataset.dropna(subset=required)
    dataset = dataset.reset_index().sort_values([TIMESTAMP_COLUMN, "sensor_id"]).reset_index(drop=True)
    return dataset


def chronological_split(
    dataset: pd.DataFrame,
    train_fraction: float = 0.7,
    validation_fraction: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split by target timestamp so no future observation leaks into training."""
    if not 0 < train_fraction < 1 or not 0 <= validation_fraction < 1:
        raise ValueError("Split fractions must be between 0 and 1.")
    if train_fraction + validation_fraction >= 1:
        raise ValueError("train_fraction + validation_fraction must be below 1.")

    ordered = dataset.sort_values("target_timestamp")
    targets = ordered["target_timestamp"]
    train_end = targets.quantile(train_fraction)
    validation_end = targets.quantile(train_fraction + validation_fraction)

    train = ordered[targets <= train_end]
    validation = ordered[(targets > train_end) & (targets <= validation_end)]
    test = ordered[targets > validation_end]
    return train.copy(), validation.copy(), test.copy()


def encode_sensor_ids(
    train: pd.DataFrame,
    validation: pd.DataFrame,
    test: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Replace sensor names with integer codes learned from the training split."""
    mapping = {sensor: index for index, sensor in enumerate(sorted(train["sensor_id"].unique()))}
    frames = []
    for split in (train, validation, test):
        encoded = split.copy()
        encoded["sensor_id"] = encoded["sensor_id"].map(mapping)
        encoded = encoded.dropna(subset=["sensor_id"])
        encoded["sensor_id"] = encoded["sensor_id"].astype(int)
        frames.append(encoded)
    return frames[0], frames[1], frames[2], mapping
