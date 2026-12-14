"""Evaluation charts for forecast error analysis."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ACTUAL_COLOR = "#94a3b8"
PREDICTED_COLOR = "#20c99a"
ACCENT_COLOR = "#38bdf8"


def _style(ax: plt.Axes) -> None:
    ax.grid(alpha=0.25, linewidth=0.6)
    ax.set_facecolor("#0a1d2a")
    for spine in ax.spines.values():
        spine.set_color("#203c50")
    ax.tick_params(colors="#9eb6c4", labelsize=8)
    ax.xaxis.label.set_color("#9eb6c4")
    ax.yaxis.label.set_color("#9eb6c4")
    ax.title.set_color("#e8f0f5")


def plot_actual_vs_predicted(
    timestamps: pd.Series,
    actual: np.ndarray,
    predicted: np.ndarray,
    path: Path,
    title: str,
    limit: int = 400,
) -> Path:
    window = min(len(actual), limit)
    times = pd.to_datetime(timestamps).iloc[:window]
    fig, ax = plt.subplots(figsize=(11, 3.8), dpi=130)
    fig.patch.set_facecolor("#08131e")
    ax.plot(times, actual[:window], color=ACTUAL_COLOR, linewidth=1.4, label="Actual speed")
    ax.plot(times, predicted[:window], color=PREDICTED_COLOR, linewidth=1.8, label="Predicted speed")
    ax.set_title(title)
    ax.set_ylabel("Speed (mph)")
    ax.legend(facecolor="#0d1e2c", edgecolor="#203c50", labelcolor="#cfe6ee", fontsize=8)
    _style(ax)
    fig.autofmt_xdate()
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def plot_error_by_hour(
    timestamps: pd.Series,
    actual: np.ndarray,
    predicted: np.ndarray,
    path: Path,
    title: str,
) -> Path:
    hours = pd.to_datetime(timestamps).dt.hour
    errors = pd.Series(np.abs(np.asarray(actual) - np.asarray(predicted)), index=hours)
    per_hour = errors.groupby(level=0).mean()
    fig, ax = plt.subplots(figsize=(9, 3.2), dpi=130)
    fig.patch.set_facecolor("#08131e")
    ax.bar(per_hour.index, per_hour.values, color=ACCENT_COLOR, width=0.75)
    ax.set_title(title)
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("MAE (mph)")
    ax.set_xticks(range(0, 24))
    _style(ax)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def plot_error_distribution(errors: np.ndarray, path: Path, title: str) -> Path:
    fig, ax = plt.subplots(figsize=(7, 3.2), dpi=130)
    fig.patch.set_facecolor("#08131e")
    ax.hist(np.asarray(errors), bins=60, color=PREDICTED_COLOR, alpha=0.85)
    ax.set_title(title)
    ax.set_xlabel("Absolute error (mph)")
    ax.set_ylabel("Samples")
    _style(ax)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def plot_model_comparison(experiments: list[dict[str, Any]], path: Path, dataset_name: str) -> Path:
    horizons = [experiment["horizon_minutes"] for experiment in experiments]
    models: list[str] = []
    for experiment in experiments:
        for model_name in experiment["models"]:
            if model_name not in models:
                models.append(model_name)

    width = 0.8 / max(len(models), 1)
    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=130)
    fig.patch.set_facecolor("#08131e")
    colors = ["#64748b", "#f59e0b", ACCENT_COLOR, PREDICTED_COLOR, "#a78bfa"]

    for index, model_name in enumerate(models):
        values = [experiment["models"][model_name]["test"]["mae"] for experiment in experiments]
        positions = np.arange(len(horizons)) + (index - (len(models) - 1) / 2) * width
        ax.bar(positions, values, width=width, label=model_name, color=colors[index % len(colors)])

    ax.set_xticks(np.arange(len(horizons)))
    ax.set_xticklabels([f"{minutes} min" for minutes in horizons])
    ax.set_ylabel("Test MAE (mph)")
    ax.set_title(f"{dataset_name} test MAE by model and forecast horizon")
    ax.legend(facecolor="#0d1e2c", edgecolor="#203c50", labelcolor="#cfe6ee", fontsize=8)
    _style(ax)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path
