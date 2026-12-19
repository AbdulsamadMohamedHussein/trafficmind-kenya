"""Train a speed model on captured Kenyan observations.

This is the step the roadmap has been waiting for: the rows come from TomTom
Flow captured into ``traffic_observations``, so a model trained here is a Kenya
model, unlike the METR-LA benchmark demo. It refuses to run while the data is
too thin, and records exactly what it trained on.

Run from the backend folder:
    .\\.venv\\Scripts\\python.exe -m app.jobs.train_kenya_model
    .\\.venv\\Scripts\\python.exe -m app.jobs.train_kenya_model --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sqlalchemy import select

from app.database import SessionLocal
from app.models import RoadSegment, TrafficObservation
from app.services.kenya_training import (
    FEATURE_NAMES,
    ObservationRow,
    build_training_matrix,
    chronological_split,
    evaluate_readiness,
)

CHECKPOINT_PATH = Path(__file__).resolve().parents[3] / "ml_training" / "checkpoints" / "kenya_gradient_boosting.joblib"
METADATA_PATH = Path(__file__).resolve().parents[3] / "data" / "metadata" / "kenya_model.json"


def load_rows(limit: int | None = None) -> list[ObservationRow]:
    with SessionLocal() as session:
        statement = (
            select(
                TrafficObservation.observed_at,
                TrafficObservation.road_segment_id,
                TrafficObservation.average_speed_kmh,
                TrafficObservation.congestion_level,
                RoadSegment.road_class,
                RoadSegment.speed_limit_kmh,
            )
            .join(RoadSegment, RoadSegment.id == TrafficObservation.road_segment_id)
            .order_by(TrafficObservation.observed_at)
        )
        if limit:
            statement = statement.limit(limit)
        return [
            ObservationRow(
                observed_at=row.observed_at,
                road_segment_id=row.road_segment_id,
                average_speed_kmh=row.average_speed_kmh,
                congestion_level=row.congestion_level,
                road_class=row.road_class,
                speed_limit_kmh=row.speed_limit_kmh,
            )
            for row in session.execute(statement).all()
        ]


def iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Report readiness without training.")
    parser.add_argument("--force", action="store_true", help="Train even if readiness thresholds are not met.")
    args = parser.parse_args()

    rows = load_rows()
    readiness = evaluate_readiness(rows)
    printable = {**readiness, "first_observed_at": iso(readiness["first_observed_at"]), "last_observed_at": iso(readiness["last_observed_at"])}
    print(json.dumps(printable, indent=2, default=str))

    if not readiness["ready_for_training"] and not args.force:
        print("\nNot training: the data does not yet cover enough time and roads.")
        print("Keep app.jobs.collect_traffic_flow running, then try again.")
        return 1
    if args.dry_run:
        return 0

    train_rows, validation_rows = chronological_split(rows)
    train_x, train_y = build_training_matrix(train_rows)
    validation_x, validation_y = build_training_matrix(validation_rows)
    if len(train_x) < 2 or not validation_x:
        print("\nNot training: a chronological split leaves nothing to validate on.")
        return 1

    model = GradientBoostingRegressor(random_state=0)
    model.fit(train_x, train_y)
    predicted = model.predict(validation_x)
    baseline = sum(train_y) / len(train_y)
    baseline_mae = mean_absolute_error(validation_y, [baseline] * len(validation_y))
    metrics = {
        "validation_rows": len(validation_x),
        "mae_kmh": round(float(mean_absolute_error(validation_y, predicted)), 3),
        "rmse_kmh": round(float(root_mean_squared_error(validation_y, predicted)), 3),
        "baseline_mae_kmh": round(float(baseline_mae), 3),
    }

    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, CHECKPOINT_PATH)
    metadata = {
        "model": "kenya-gradient-boosting",
        "is_kenya_model": True,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "training_source": "TomTom Flow captured into traffic_observations",
        "observations": readiness["observations"],
        "roads": readiness["roads"],
        "days": readiness["days"],
        "hours_of_day": readiness["hours_of_day"],
        "first_observed_at": iso(readiness["first_observed_at"]),
        "last_observed_at": iso(readiness["last_observed_at"]),
        "feature_names": list(FEATURE_NAMES),
        "target": "average_speed_kmh",
        "metrics": metrics,
        "disclaimer": (
            "Trained on a limited Kenyan sample. Report its validation error "
            "alongside any prediction; it is not a substitute for live traffic."
        ),
    }
    METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print("\nTrained and saved:")
    print(f"  checkpoint {CHECKPOINT_PATH}")
    print(f"  metadata   {METADATA_PATH}")
    print(f"  MAE {metrics['mae_kmh']} km/h · baseline {metrics['baseline_mae_kmh']} km/h")
    return 0


if __name__ == "__main__":
    sys.exit(main())
