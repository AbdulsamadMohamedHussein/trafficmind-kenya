"""Readiness checks and feature building for a Kenya-trained speed model.

The rows come from ``traffic_observations``, which the collector fills from
TomTom Flow — the licensed source this project already uses. A model trained on
a single afternoon would be worse than the benchmark demo, so this module keeps
the threshold explicit and says what is missing rather than training on too
little.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

# Deliberately conservative: several days, the fuller part of the clock, and
# enough roads that the model cannot memorise a handful of streets.
MIN_OBSERVATIONS = 500
MIN_DISTINCT_ROADS = 20
MIN_DISTINCT_DAYS = 7
MIN_HOURS_OF_DAY = 12

FEATURE_NAMES = (
    "hour_sin",
    "hour_cos",
    "weekday",
    "is_weekend",
    "speed_limit_kmh",
    "road_class_code",
)

# Ordered by how much traffic a road class carries, so the number is a rough
# capacity signal rather than an arbitrary label.
ROAD_CLASS_CODES = {"highway": 3.0, "major": 2.0, "secondary": 1.0, "local": 0.0}


@dataclass(frozen=True)
class ObservationRow:
    observed_at: datetime
    road_segment_id: int
    average_speed_kmh: float | None
    congestion_level: str | None
    road_class: str | None
    speed_limit_kmh: float | None


def usable_rows(rows: list[ObservationRow]) -> list[ObservationRow]:
    """Keep rows with a positive measured speed; a NULL speed is not zero."""
    return [
        row
        for row in rows
        if row.average_speed_kmh is not None and row.average_speed_kmh > 0
    ]


def evaluate_readiness(rows: list[ObservationRow]) -> dict[str, Any]:
    usable = usable_rows(rows)
    roads = {row.road_segment_id for row in usable}
    days = {row.observed_at.date() for row in usable}
    hours = {row.observed_at.hour for row in usable}

    missing: list[str] = []
    if len(usable) < MIN_OBSERVATIONS:
        missing.append(f"{MIN_OBSERVATIONS - len(usable)} more readings")
    if len(roads) < MIN_DISTINCT_ROADS:
        missing.append(f"{MIN_DISTINCT_ROADS - len(roads)} more distinct roads")
    if len(days) < MIN_DISTINCT_DAYS:
        missing.append(f"{MIN_DISTINCT_DAYS - len(days)} more days of capture")
    if len(hours) < MIN_HOURS_OF_DAY:
        missing.append(f"readings from {MIN_HOURS_OF_DAY - len(hours)} more hours of the day")

    return {
        "ready_for_training": not missing,
        "missing": missing,
        "observations": len(usable),
        "rows_without_speed": len(rows) - len(usable),
        "roads": len(roads),
        "days": len(days),
        "hours_of_day": len(hours),
        "first_observed_at": min((row.observed_at for row in usable), default=None),
        "last_observed_at": max((row.observed_at for row in usable), default=None),
        "thresholds": {
            "observations": MIN_OBSERVATIONS,
            "roads": MIN_DISTINCT_ROADS,
            "days": MIN_DISTINCT_DAYS,
            "hours_of_day": MIN_HOURS_OF_DAY,
        },
    }


def build_training_matrix(rows: list[ObservationRow]) -> tuple[list[list[float]], list[float]]:
    """Features are time, road capacity and the OSM limit — nothing invented."""
    features: list[list[float]] = []
    targets: list[float] = []
    for row in rows:
        if row.average_speed_kmh is None or row.average_speed_kmh <= 0:
            continue
        hour = row.observed_at.hour + row.observed_at.minute / 60
        weekday = row.observed_at.weekday()
        features.append(
            [
                math.sin(2 * math.pi * hour / 24),
                math.cos(2 * math.pi * hour / 24),
                float(weekday),
                1.0 if weekday >= 5 else 0.0,
                float(row.speed_limit_kmh or 0.0),
                ROAD_CLASS_CODES.get(row.road_class or "", 0.0),
            ]
        )
        targets.append(float(row.average_speed_kmh))
    return features, targets


def chronological_split(
    rows: list[ObservationRow], validation_fraction: float = 0.2
) -> tuple[list[ObservationRow], list[ObservationRow]]:
    """Never validate on the past: sort by time, then cut the tail."""
    ordered = sorted(
        [row for row in rows if row.average_speed_kmh is not None and row.average_speed_kmh > 0],
        key=lambda row: row.observed_at,
    )
    if len(ordered) < 2:
        return ordered, []
    cut = max(1, int(len(ordered) * (1 - validation_fraction)))
    cut = min(cut, len(ordered) - 1)
    return ordered[:cut], ordered[cut:]
