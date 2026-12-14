import pickle

import numpy as np
import pandas as pd

from ml_training.evaluation.metrics import mae, mape, rmse, wape
from ml_training.feature_engineering.build import (
    FEATURE_COLUMNS,
    NEIGHBOUR_FEATURE_COLUMNS,
    build_supervised,
    chronological_split,
    encode_sensor_ids,
    feature_columns,
    select_sensors,
)
from ml_training.preprocessing.adjacency import load_adjacency
from ml_training.training.baselines import build_gradient_boosting, build_ridge


def make_frame(periods: int = 60) -> pd.DataFrame:
    index = pd.date_range("2024-01-01 00:00", periods=periods, freq="5min", name="timestamp")
    return pd.DataFrame(
        {
            "S1": np.arange(periods, dtype="float64") + 20.0,
            "S2": np.arange(periods, dtype="float64") + 30.0,
        },
        index=index,
    )


def test_target_is_future_speed():
    frame = make_frame()
    dataset = build_supervised(frame, horizon_steps=1, sensors=["S1"])
    row = dataset.iloc[0]
    expected = frame.loc[row["timestamp"] + pd.Timedelta(minutes=5), "S1"]
    assert row["target"] == expected


def test_features_use_only_past_values():
    frame = make_frame()
    dataset = build_supervised(frame, horizon_steps=1, sensors=["S1"])
    row = dataset.iloc[0]
    position = frame.index.get_loc(row["timestamp"])
    expected_mean = frame["S1"].iloc[position - 6 : position].mean()
    assert dataset["speed_mean_6"].iloc[0] == expected_mean
    assert row["speed_t"] == frame["S1"].iloc[position]


def test_zero_values_are_treated_as_missing():
    frame = make_frame()
    frame.iloc[10:20, frame.columns.get_loc("S1")] = 0.0
    dataset = build_supervised(frame, horizon_steps=1, sensors=["S1"])
    blocked = frame.index[10:20]
    assert not dataset["timestamp"].isin(blocked).any()


def test_chronological_split_has_no_overlap():
    dataset = build_supervised(make_frame(), horizon_steps=1, sensors=["S1", "S2"])
    train, validation, test = chronological_split(dataset)
    assert train["target_timestamp"].max() <= validation["target_timestamp"].min()
    assert validation["target_timestamp"].max() <= test["target_timestamp"].min()
    assert len(train) + len(validation) + len(test) == len(dataset)


def test_sensor_encoding_uses_training_sensors():
    dataset = build_supervised(make_frame(), horizon_steps=1, sensors=["S1", "S2"])
    train, validation, test = chronological_split(dataset)
    train, validation, test, mapping = encode_sensor_ids(train, validation, test)
    assert mapping == {"S1": 0, "S2": 1}
    assert set(train["sensor_id"]).issubset({0, 1})


def test_select_sensors_prefers_coverage():
    frame = make_frame()
    frame.iloc[:, frame.columns.get_loc("S1")] = 0.0
    selected = select_sensors(frame, count=1)
    assert selected == ["S2"]


def test_error_metrics():
    actual = np.array([10.0, 20.0, 30.0])
    predicted = np.array([12.0, 18.0, 33.0])
    assert round(mae(actual, predicted), 4) == 2.3333
    assert round(rmse(actual, predicted), 4) == round(2.3805, 4)
    assert round(wape(actual, predicted), 2) == 11.67
    assert mape(actual, predicted, minimum_actual=13.0) == 10.0


def test_cyclical_time_features_stay_in_range():
    dataset = build_supervised(make_frame(), horizon_steps=1, sensors=["S1"])
    for column in ("hour_sin", "hour_cos", "dow_sin", "dow_cos"):
        assert dataset[column].between(-1.0, 1.0).all()


def test_learned_models_train_on_all_feature_columns():
    dataset = build_supervised(make_frame(periods=240), horizon_steps=1, sensors=["S1", "S2"])
    train, validation, _ = chronological_split(dataset)
    train, validation, _, _ = encode_sensor_ids(train, validation, dataset.iloc[:0].copy())
    for model in (build_ridge(), build_gradient_boosting(max_iter=10)):
        model.fit(train[FEATURE_COLUMNS], train["target"])
        predictions = model.predict(validation[FEATURE_COLUMNS])
        assert len(predictions) == len(validation)
        assert np.isfinite(predictions).all()


def test_load_adjacency_excludes_self_loops(tmp_path):
    payload = (
        ["a", "b", "c"],
        {"a": 0, "b": 1, "c": 2},
        np.array([[1, 1, 0], [1, 1, 1], [0, 1, 1]], dtype="float32"),
    )
    path = tmp_path / "adj.pkl"
    with path.open("wb") as handle:
        pickle.dump(payload, handle)
    assert load_adjacency(path) == {"a": ["b"], "b": ["a", "c"], "c": ["b"]}


def test_neighbour_features_use_current_neighbour_speed():
    frame = make_frame()
    dataset = build_supervised(frame, horizon_steps=1, sensors=["S1"], neighbour_lookup={"S1": ["S2"]})
    assert set(NEIGHBOUR_FEATURE_COLUMNS).issubset(dataset.columns)
    row = dataset.iloc[0]
    assert row["neighbour_speed_mean"] == frame.loc[row["timestamp"], "S2"]
    assert row["neighbour_speed_std"] == 0.0


def test_neighbour_features_fall_back_to_own_speed():
    dataset = build_supervised(make_frame(), horizon_steps=1, sensors=["S1"], neighbour_lookup={"S1": []})
    row = dataset.iloc[0]
    assert row["neighbour_speed_mean"] == row["speed_t"]
    assert row["neighbour_speed_std"] == 0.0


def test_feature_columns_toggle():
    assert NEIGHBOUR_FEATURE_COLUMNS[0] not in feature_columns(False)
    assert NEIGHBOUR_FEATURE_COLUMNS[0] in feature_columns(True)
