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

from sqlalchemy import delete, select

from app.database import SessionLocal
from app.models import RoadSegment, TrafficPrediction
from app.services.prediction import (
    AVAILABLE_MODELS,
    BENCHMARK_DATASET,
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

    # Replace this family's previous snapshot rather than appending a new copy.
    replaced = session.execute(
        delete(TrafficPrediction).where(
            TrafficPrediction.model_version.like(f"{BENCHMARK_DATASET}-{args.model}-%")
        )
    ).rowcount
    session.commit()
    print(f"Replaced {replaced} previous {args.model} predictions.")

    total_inserted = 0
    for processed, (segment_id, predictions) in enumerate(batch, start=1):
        total_inserted += service.store_predictions(
            session,
            road_segment_id=segment_id,
            predictions=predictions,
            prediction_timestamp=now,
        )
        if processed % 500 == 0:
            print(f"  stored {processed}/{len(batch)} segments, inserted {total_inserted} rows...")

    print(
        f"Done. Model {args.model}: processed {len(batch)} segments, "
        f"stored {total_inserted} new predictions."
    )
    session.close()


if __name__ == "__main__":
    main()
