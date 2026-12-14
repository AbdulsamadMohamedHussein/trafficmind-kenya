"""Baseline models. Every learned parameter is fitted on the training split only."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler


def persistence_predict(frame: pd.DataFrame) -> np.ndarray:
    """Predict that the next speed equals the current speed."""
    return frame["speed_t"].to_numpy(dtype="float64")


def fit_historical_mean(train: pd.DataFrame) -> pd.Series:
    """Average target speed per sensor, weekday and time of day, computed on train only."""
    return train.groupby(["sensor_id", "day_of_week", "minute_of_day"])["target"].mean()


def historical_mean_predict(profile: pd.Series, frame: pd.DataFrame) -> np.ndarray:
    keys = pd.MultiIndex.from_frame(frame[["sensor_id", "day_of_week", "minute_of_day"]])
    predictions = profile.reindex(keys).to_numpy(dtype="float64")
    fallback = frame["speed_t"].to_numpy(dtype="float64")
    return np.where(np.isnan(predictions), fallback, predictions)


def build_ridge(alpha: float = 1.0) -> Pipeline:
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha))


def build_random_forest(random_state: int = 42, n_estimators: int = 60, max_depth: int = 18) -> RandomForestRegressor:
    return RandomForestRegressor(
        n_estimators=n_estimators,
        max_depth=max_depth,
        min_samples_leaf=4,
        n_jobs=-1,
        random_state=random_state,
    )


def build_gradient_boosting(random_state: int = 42, max_iter: int = 200, learning_rate: float = 0.08) -> HistGradientBoostingRegressor:
    """Histogram-based gradient boosting: a fast, dependency-free stand-in for XGBoost."""
    return HistGradientBoostingRegressor(
        max_iter=max_iter,
        learning_rate=learning_rate,
        max_leaf_nodes=31,
        l2_regularization=1.0,
        early_stopping=True,
        validation_fraction=0.1,
        random_state=random_state,
    )
