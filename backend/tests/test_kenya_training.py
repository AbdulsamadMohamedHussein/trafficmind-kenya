from datetime import datetime, timedelta, timezone

from app.services.kenya_training import (
    MIN_DISTINCT_DAYS,
    MIN_DISTINCT_ROADS,
    MIN_OBSERVATIONS,
    ObservationRow,
    build_training_matrix,
    chronological_split,
    evaluate_readiness,
)


def make_rows(count: int, roads: int = 25, days: int = 7, hours: int = 24) -> list[ObservationRow]:
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    return [
        ObservationRow(
            observed_at=start + timedelta(days=index % days, hours=index % hours),
            road_segment_id=index % roads,
            average_speed_kmh=40.0 + (index % 10),
            congestion_level="moderate",
            road_class="major",
            speed_limit_kmh=50.0,
        )
        for index in range(count)
    ]


def test_readiness_reports_what_is_missing():
    readiness = evaluate_readiness(make_rows(10, roads=3, days=1, hours=2))
    assert readiness["ready_for_training"] is False
    assert readiness["observations"] == 10
    assert any("more readings" in item for item in readiness["missing"])
    assert any("distinct roads" in item for item in readiness["missing"])
    assert any("days of capture" in item for item in readiness["missing"])


def test_readiness_passes_at_the_thresholds():
    readiness = evaluate_readiness(make_rows(MIN_OBSERVATIONS, roads=MIN_DISTINCT_ROADS, days=MIN_DISTINCT_DAYS))
    assert readiness["ready_for_training"] is True
    assert readiness["missing"] == []
    assert readiness["roads"] == MIN_DISTINCT_ROADS
    assert readiness["days"] == MIN_DISTINCT_DAYS


def test_rows_without_a_speed_are_not_counted_as_readings():
    rows = make_rows(30)
    rows.append(
        ObservationRow(
            observed_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
            road_segment_id=99,
            average_speed_kmh=None,
            congestion_level=None,
            road_class=None,
            speed_limit_kmh=None,
        )
    )
    readiness = evaluate_readiness(rows)
    assert readiness["observations"] == 30
    assert readiness["rows_without_speed"] == 1


def test_features_encode_time_and_road_capacity():
    saturday_midnight = ObservationRow(
        observed_at=datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc),
        road_segment_id=1,
        average_speed_kmh=55.0,
        congestion_level="light",
        road_class="highway",
        speed_limit_kmh=80.0,
    )
    features, targets = build_training_matrix([saturday_midnight])
    assert features == [[0.0, 1.0, 5.0, 1.0, 80.0, 3.0]]
    assert targets == [55.0]


def test_chronological_split_keeps_the_tail_for_validation():
    rows = make_rows(10, roads=2, days=2, hours=3)
    train, validation = chronological_split(rows, 0.2)
    assert len(validation) == 2
    assert len(train) == 8
    assert max(row.observed_at for row in train) <= min(row.observed_at for row in validation)
