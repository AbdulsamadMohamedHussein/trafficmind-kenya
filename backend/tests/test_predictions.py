"""Tests for the benchmark prediction service."""

from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.prediction import (
    BENCHMARK_DATASET,
    CHECKPOINT_DIR,
    DISCLAIMER,
    HORIZON_MINUTES,
    HORIZON_STEPS,
    MILES_TO_KILOMETRES,
    BenchmarkPredictionService,
    PredictionResult,
    get_stored_predictions,
)

# Checkpoints are deliberately gitignored, so a fresh checkout has none. Tests
# that need one skip with a reason instead of failing the suite; the pure tests
# below run everywhere.
def checkpoints_available(model_name: str) -> bool:
    return all(
        (CHECKPOINT_DIR / f"{BENCHMARK_DATASET}_{model_name}_h{label}.joblib").exists()
        for label in ("5", "15", "30")
    )


requires_gradient_boosting = pytest.mark.skipif(
    not checkpoints_available("gradient-boosting"),
    reason="gradient-boosting checkpoints are absent; run ml_training.run_baselines",
)


@pytest.fixture(scope="module")
def service():
    if not checkpoints_available("gradient-boosting"):
        pytest.skip("gradient-boosting checkpoints are absent; run ml_training.run_baselines")
    svc = BenchmarkPredictionService()
    svc.load()
    return svc


@requires_gradient_boosting
def test_model_status_reports_benchmark_not_kenya(service):
    status = service.model_status()
    assert status["model_loaded"] is True
    assert status["is_kenya_model"] is False
    assert status["training_dataset"] == BENCHMARK_DATASET
    assert set(status["horizons_minutes"]) == set(HORIZON_MINUTES.values())


@requires_gradient_boosting
def test_predictions_are_not_kenya(service):
    results = service.predict(
        reference_speed=40.0,
        speed_limit=80.0,
        reference_time=datetime.now(timezone.utc),
    )
    assert len(results) == 3
    for result in results:
        assert result.is_kenya_prediction is False
        assert result.disclaimer == DISCLAIMER
        assert result.model_source.startswith(BENCHMARK_DATASET)
        assert result.predicted_speed_kmh >= 0.0


@requires_gradient_boosting
def test_predictions_cover_all_horizons(service):
    results = service.predict(reference_speed=40.0, speed_limit=None)
    horizons = {result.horizon_minutes for result in results}
    assert horizons == {5, 15, 30}


@requires_gradient_boosting
def test_congestion_level_is_valid(service):
    results = service.predict(reference_speed=10.0, speed_limit=80.0)
    valid_levels = {"free_flow", "light", "moderate", "heavy"}
    for result in results:
        assert result.predicted_congestion in valid_levels


@pytest.mark.skipif(not checkpoints_available("lstm"), reason="LSTM checkpoints are absent")
def test_lstm_model_serves_predictions():
    """The service loads LSTM (PyTorch) checkpoints and returns speeds."""
    svc = BenchmarkPredictionService(model_name="lstm")
    results = svc.predict(reference_speed=40.0, speed_limit=80.0)
    assert len(results) == 3
    for result in results:
        assert result.is_kenya_prediction is False
        assert result.predicted_speed_kmh >= 0.0
        assert "lstm" in result.model_version


@pytest.mark.skipif(not checkpoints_available("stgcn"), reason="STGCN checkpoints are absent")
def test_stgcn_model_serves_predictions():
    """The service loads STGCN (PyTorch) checkpoints and returns speeds."""
    svc = BenchmarkPredictionService(model_name="stgcn")
    results = svc.predict(reference_speed=40.0, speed_limit=80.0)
    assert len(results) == 3
    for result in results:
        assert result.is_kenya_prediction is False
        assert result.predicted_speed_kmh >= 0.0
        assert "stgcn" in result.model_version


class _EmptyResult:
    def scalar_one_or_none(self):
        return None


class _EmptySession:
    def execute(self, statement):
        return _EmptyResult()


def test_stored_predictions_read_without_loading_a_model():
    """Reading stored rows must not depend on checkpoints being present."""
    assert get_stored_predictions(_EmptySession(), road_segment_id=1) == []
    assert get_stored_predictions(_EmptySession(), road_segment_id=1, model_name="stgcn") == []


def test_benchmark_mph_is_converted_to_kmh():
    """Checkpoints are trained on METR-LA in mph; the API contract is km/h."""
    svc = BenchmarkPredictionService()
    seen_speeds: list[float] = []

    def fake_predictor(reference_speed_mph: float, timestamp: datetime) -> float:
        seen_speeds.append(reference_speed_mph)
        return 30.0  # mph, as a checkpoint would return

    svc._predictors = {steps: fake_predictor for steps in HORIZON_STEPS.values()}

    reference_kmh = 30.0 * MILES_TO_KILOMETRES
    results = svc.predict(reference_speed=reference_kmh, speed_limit=reference_kmh)

    assert seen_speeds == pytest.approx([30.0, 30.0, 30.0])
    for result in results:
        assert result.predicted_speed_kmh == pytest.approx(reference_kmh, abs=0.01)
        # Speed and limit must be compared in the same unit.
        assert result.predicted_congestion == "free_flow"


def test_status_endpoint_describes_the_requested_family():
    response = TestClient(app).get("/api/v1/predictions/status", params={"model": "stgcn"})
    assert response.status_code == 200
    status = response.json()
    assert status["model_name"] == "metr-la-stgcn"
    assert status["is_kenya_model"] is False
    assert status["available_models"] == ["gradient-boosting", "lstm", "stgcn"]


def test_status_endpoint_rejects_an_unknown_family():
    response = TestClient(app).get("/api/v1/predictions/status", params={"model": "nope"})
    assert response.status_code == 400
    assert "nope" in response.json()["detail"]


TIMESTAMP = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


class _DeleteResult:
    def __init__(self, rowcount: int) -> None:
        self.rowcount = rowcount


class _RecordingSession:
    """Fake session that records the order of the snapshot swap."""

    def __init__(self, deleted: int = 0) -> None:
        self.deleted = deleted
        self.calls: list[str] = []
        self.statements: list[Any] = []
        self.added: list[Any] = []

    def execute(self, statement):
        self.calls.append("delete")
        self.statements.append(statement)
        return _DeleteResult(self.deleted)

    def add_all(self, rows):
        self.calls.append("add_all")
        self.added.extend(rows)

    def commit(self):
        self.calls.append("commit")


def _sample_predictions(model_name: str) -> list[PredictionResult]:
    return [
        PredictionResult(
            horizon_minutes=minutes,
            predicted_speed_kmh=42.0,
            predicted_congestion="free_flow",
            model_version=f"{BENCHMARK_DATASET}-{model_name}-h{minutes}",
            model_source=f"{BENCHMARK_DATASET} (Los Angeles, United States)",
            is_kenya_prediction=False,
            disclaimer=DISCLAIMER,
        )
        for minutes in HORIZON_MINUTES.values()
    ]


def test_snapshot_swap_deletes_and_inserts_in_one_commit():
    """The family's old rows and its replacement must land in one transaction."""
    service = BenchmarkPredictionService(model_name="lstm")
    session = _RecordingSession(deleted=7)
    batch = [(11, _sample_predictions("lstm")), (12, _sample_predictions("lstm"))]

    deleted, inserted = service.replace_predictions(session, batch, TIMESTAMP)

    assert (deleted, inserted) == (7, 6)
    assert session.calls == ["delete", "add_all", "commit"]
    assert {row.road_segment_id for row in session.added} == {11, 12}
    assert {row.prediction_timestamp for row in session.added} == {TIMESTAMP}
    assert all(row.confidence is None for row in session.added)
    assert all(row.model_version.startswith(f"{BENCHMARK_DATASET}-lstm-h") for row in session.added)


def test_snapshot_swap_deletes_only_its_own_family():
    service = BenchmarkPredictionService(model_name="stgcn")
    session = _RecordingSession()

    service.replace_predictions(session, [(11, _sample_predictions("stgcn"))], TIMESTAMP)

    assert f"{BENCHMARK_DATASET}-stgcn-%" in session.statements[0].compile().params.values()


def test_snapshot_swap_builds_rows_before_deleting():
    """Building rows happens before the delete, so a failure cannot wipe a family."""
    service = BenchmarkPredictionService()
    session = _RecordingSession()

    class _ExplodingPrediction:
        @property
        def horizon_minutes(self):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        service.replace_predictions(session, [(11, [_ExplodingPrediction()])], TIMESTAMP)
    assert session.calls == []
