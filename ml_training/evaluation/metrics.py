"""Forecast error metrics. MAPE is reported only for speeds above a minimum."""

from __future__ import annotations

import numpy as np


def _validate(y_true: np.ndarray, y_pred: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    actual = np.asarray(y_true, dtype="float64")
    predicted = np.asarray(y_pred, dtype="float64")
    if actual.shape != predicted.shape:
        raise ValueError("y_true and y_pred must have the same shape.")
    mask = ~(np.isnan(actual) | np.isnan(predicted))
    return actual[mask], predicted[mask]


def mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    actual, predicted = _validate(y_true, y_pred)
    return float(np.mean(np.abs(actual - predicted)))


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    actual, predicted = _validate(y_true, y_pred)
    return float(np.sqrt(np.mean((actual - predicted) ** 2)))


def wape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    actual, predicted = _validate(y_true, y_pred)
    denominator = float(np.sum(np.abs(actual)))
    if denominator == 0:
        return float("nan")
    return float(np.sum(np.abs(actual - predicted)) / denominator * 100)


def mape(y_true: np.ndarray, y_pred: np.ndarray, minimum_actual: float = 20.0) -> float:
    """MAPE is misleading at very low speeds, so low actual values are excluded."""
    actual, predicted = _validate(y_true, y_pred)
    mask = actual >= minimum_actual
    if not np.any(mask):
        return float("nan")
    return float(np.mean(np.abs((actual[mask] - predicted[mask]) / actual[mask])) * 100)


def evaluate(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": mae(y_true, y_pred),
        "rmse": rmse(y_true, y_pred),
        "wape": wape(y_true, y_pred),
        "mape_speed_ge_20": mape(y_true, y_pred),
        "samples": int(len(np.asarray(y_true))),
    }
