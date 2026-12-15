"""Tests for the benchmark prediction service."""

from datetime import datetime, timezone

import pytest

from app.services.prediction import (
    BENCHMARK_DATASET,
    DISCLAIMER,
    HORIZON_MINUTES,
    BenchmarkPredictionService,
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
