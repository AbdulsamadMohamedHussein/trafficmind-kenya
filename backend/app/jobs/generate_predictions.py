"""Generate and store benchmark predictions for all Nairobi road segments.

This demonstrates the full prediction pipeline end-to-end: load a benchmark
model, generate predictions for every road segment, and persist them to the
traffic_predictions table. Every stored row carries a benchmark model version
so it can never be mistaken for a Kenyan prediction.

Each run replaces the previous snapshot for the model family it writes, so the
table holds one live batch per family instead of growing by 9,630 rows every
time the job is re-run.

Run from the backend directory:
    .venv\\Scripts\\python.exe -m app.jobs.generate_predictions --model lstm

Model families: gradient-boosting (default), lstm, stgcn.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models import RoadSegment
from app.services.prediction import (
    AVAILABLE_MODELS,
    BenchmarkPredictionService,
    PredictionResult,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate and store benchmark predictions.")
    parser.add_argument(
        "--model",
        choices=AVAILABLE_MODELS,
        default="gradient-boosting",
        help="Forecaster family whose checkpoints are served (default: gradient-boosting)",
    )
    args = parser.parse_args()

    session = SessionLocal()
    service = BenchmarkPredictionService(model_name=args.model)
    service.load()
    print(f"Using model: {args.model}")

    try:
        segments = session.execute(select(RoadSegment.id, RoadSegment.speed_limit_kmh)).all()
        now = datetime.now(timezone.utc)

        # Generate the whole batch before deleting anything. The stored snapshot is
        # the only thing the API can serve, so a failure part-way through inference
        # must not leave this family with its old rows removed and nothing to show.
        batch: list[tuple[int, list[PredictionResult]]] = []
        for segment_id, speed_limit in segments:
            reference_speed = speed_limit if speed_limit and speed_limit > 0 else 40.0
            batch.append(
                (
                    segment_id,
                    service.predict(
                        reference_speed=reference_speed,
                        speed_limit=speed_limit,
                        reference_time=now,
                    ),
                )
            )
        print(f"Generated predictions for {len(batch)} segments.")

        # One transaction covers the delete and the inserts: a failure at any point
        # rolls the whole replacement back, so the family keeps serving its previous
        # snapshot instead of a half-written one.
        replaced, inserted = service.replace_predictions(
            session,
            batch=batch,
            prediction_timestamp=now,
        )
        print(
            f"Done. Model {args.model}: processed {len(batch)} segments, "
            f"replaced {replaced} previous predictions with {inserted} new ones."
        )
    finally:
        # Closing rolls back an uncommitted replacement and releases its row locks
        # immediately, instead of waiting for the process to exit.
        session.close()


if __name__ == "__main__":
    main()
