"""Tests for the benchmark prediction service."""

from datetime import datetime, timezone

import pytest

from app.services.prediction import (
    BENCHMARK_DATASET,
    DISCLAIMER,
    HORIZON_MINUTES,
    HORIZON_STEPS,
    MILES_TO_KILOMETRES,
    BenchmarkPredictionService,
    get_stored_predictions,
)


@pytest.fixture(scope="module")
def service():
    svc = BenchmarkPredictionService()
    svc.load()
    return svc


def test_model_status_reports_benchmark_not_kenya(service):
    status = service.model_status()
    assert status["model_loaded"] is True
    assert status["is_kenya_model"] is False
    assert status["training_dataset"] == BENCHMARK_DATASET
    assert set(status["horizons_minutes"]) == set(HORIZON_MINUTES.values())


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


def test_predictions_cover_all_horizons(service):
    results = service.predict(reference_speed=40.0, speed_limit=None)
    horizons = {result.horizon_minutes for result in results}
    assert horizons == {5, 15, 30}


def test_congestion_level_is_valid(service):
    results = service.predict(reference_speed=10.0, speed_limit=80.0)
    valid_levels = {"free_flow", "light", "moderate", "heavy"}
    for result in results:
        assert result.predicted_congestion in valid_levels


def test_lstm_model_serves_predictions():
    """The service loads LSTM (PyTorch) checkpoints and returns speeds."""
    svc = BenchmarkPredictionService(model_name="lstm")
    results = svc.predict(reference_speed=40.0, speed_limit=80.0)
    assert len(results) == 3
    for result in results:
        assert result.is_kenya_prediction is False
        assert result.predicted_speed_kmh >= 0.0
        assert "lstm" in result.model_version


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
