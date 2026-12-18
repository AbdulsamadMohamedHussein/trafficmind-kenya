"""Capture real TomTom flow readings into traffic_observations.

This is the honest way to build Kenyan traffic history: every row is a
provider reading taken at a known time, never a synthetic value. Run it from
the backend folder, ideally from Task Scheduler / cron every few minutes:

    .\\.venv\\Scripts\\python.exe -m app.jobs.collect_traffic_flow --limit 40

Use --loop-minutes to keep the process alive between runs, and --dry-run to
see what would be stored without writing.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import RoadSegment, TrafficObservation
from app.services.tomtom import fetch_segment_flow, tomtom_configured

# Only the roads that carry real traffic are sampled; local streets would burn
# quota without telling anyone anything.
MONITORED_ROAD_CLASSES = ("highway", "major", "secondary")
DATA_SOURCE = "TomTom Flow"
# Provider errors quote the request URL, and that URL carries the API key.
_KEY_IN_MESSAGE = re.compile(r"key=[^&\s'\"]+")


def redact(message: str) -> str:
    """Strip the API key from anything the job prints."""
    return _KEY_IN_MESSAGE.sub("key=***", message)


def build_observation(segment_id: int, reading: dict[str, Any], observed_at: datetime) -> TrafficObservation:
    """Map one provider reading to a stored row without inventing fields.

    Vehicle count and occupancy have no source here, so they stay NULL rather
    than being estimated.
    """
    current = reading.get("current_speed_kmh")
    congestion = reading.get("congestion")
    if not isinstance(current, (int, float)) or not isinstance(congestion, str):
        raise ValueError("Reading is missing a current speed or congestion band.")
    return TrafficObservation(
        road_segment_id=segment_id,
        observed_at=observed_at,
        average_speed_kmh=float(current),
        congestion_level=congestion,
        vehicle_count=None,
        occupancy=None,
        data_source=DATA_SOURCE,
        # A closure is a fact worth flagging; everything else is a normal reading.
        quality_flag="road_closure" if reading.get("road_closure") else None,
    )


def monitored_segments(session: Session, limit: int) -> list[tuple[int, str, float, float]]:
    """Pick the longest major roads and return a mid-point for each.

    The mid-point is computed by PostGIS, so the provider is asked about the
    middle of the segment the row actually describes.
    """
    midpoint = func.ST_LineInterpolatePoint(RoadSegment.geometry, 0.5)
    rows = session.execute(
        select(
            RoadSegment.id,
            RoadSegment.road_name,
            func.ST_Y(midpoint).label("latitude"),
            func.ST_X(midpoint).label("longitude"),
        )
        .where(RoadSegment.road_class.in_(MONITORED_ROAD_CLASSES))
        .where(RoadSegment.geometry.isnot(None))
        .order_by(RoadSegment.length_km.desc().nulls_last(), RoadSegment.id)
        .limit(limit)
    ).all()
    return [(row.id, row.road_name, float(row.latitude), float(row.longitude)) for row in rows]


async def collect_once(
    limit: int,
    dry_run: bool,
    pause_seconds: float,
    session: Session | None = None,
) -> tuple[int, int, int, list[tuple[str, str]]]:
    """One pass over the monitored roads.

    Returns (stored, skipped, failed, failures). A provider error on one road
    never stops the pass; that road is reported and the rest continue.
    """
    own_session = session is None
    db = session or SessionLocal()
    stored = 0
    skipped = 0
    failures: list[tuple[str, str]] = []
    try:
        segments = monitored_segments(db, limit)
        if not segments:
            return 0, 0, 0, [("database", "No monitored road segments found.")]

        # One timestamp per pass: readings in a pass are a single observation
        # moment, and the unique key keeps a re-run from double-writing it.
        observed_at = datetime.now(timezone.utc).replace(microsecond=0)

        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            for index, (segment_id, road_name, latitude, longitude) in enumerate(segments):
                try:
                    reading = await fetch_segment_flow(client, latitude, longitude)
                    observation = build_observation(segment_id, reading, observed_at)
                except Exception as exc:  # provider or payload problem for this road only
                    failures.append((road_name, redact(str(exc))))
                    continue

                if dry_run:
                    print(
                        f"{road_name}: {observation.average_speed_kmh} km/h, "
                        f"{observation.congestion_level}"
                        f"{' (closed)' if observation.quality_flag else ''}"
                    )
                    continue

                exists = db.scalar(
                    select(TrafficObservation.id).where(
                        TrafficObservation.road_segment_id == segment_id,
                        TrafficObservation.observed_at == observed_at,
                        TrafficObservation.data_source == DATA_SOURCE,
                    )
                )
                if exists:
                    skipped += 1
                else:
                    db.add(observation)
                    db.commit()
                    stored += 1

                if pause_seconds > 0 and index < len(segments) - 1:
                    await asyncio.sleep(pause_seconds)
        return stored, skipped, len(failures), failures
    finally:
        if own_session:
            db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture real TomTom traffic readings for Nairobi roads.")
    parser.add_argument("--limit", type=int, default=40, help="How many monitored roads to read per pass")
    parser.add_argument("--pause", type=float, default=0.25, help="Seconds between provider calls")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and print without writing")
    parser.add_argument("--loop-minutes", type=float, default=0, help="Repeat every N minutes (0 = one pass)")
    args = parser.parse_args()

    if not tomtom_configured():
        raise SystemExit("TOMTOM_API_KEY is not set, so there is nothing real to capture.")

    while True:
        started = time.time()
        stored, skipped, failed, failures = asyncio.run(
            collect_once(max(1, args.limit), args.dry_run, max(0.0, args.pause))
        )
        print(
            f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] "
            f"stored={stored} skipped={skipped} failed={failed}"
        )
        for road_name, reason in failures:
            print(f"  {road_name}: {reason}")

        if args.loop_minutes <= 0:
            return
        # Keep the cadence stable even when a pass is slow, but never run more
        # often than the configured interval.
        remaining = args.loop_minutes * 60 - (time.time() - started)
        try:
            time.sleep(max(5.0, remaining))
        except KeyboardInterrupt:
            print("Stopped.")
            return


if __name__ == "__main__":
    main()
