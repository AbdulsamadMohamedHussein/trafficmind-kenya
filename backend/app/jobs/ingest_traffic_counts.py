"""Ingest published Nairobi traffic counts into traffic_observations.

A count is only accepted when it names its publisher, its count type and a
source URL. Numbers without provenance are refused rather than collected: an
unattributed count is indistinguishable from an invented one, and this project
does not invent traffic data.

CSV contract (header required, one row per count):

    road_name,observed_at,vehicle_count,average_speed_kmh,count_type,source,source_url,osm_way_id

    road_name          Road name as stored in road_segments, e.g. "Mombasa Road"
    observed_at        ISO date or datetime; a bare date is read as UTC midnight
    vehicle_count      Vehicles counted for the period, or empty
    average_speed_kmh  Mean speed for the period, or empty
    count_type         AADT | peak_hour | hourly | classified
    source             Publisher, e.g. KeNHA, KURA, NaMATA
    source_url         Where the number was published (required)
    osm_way_id         Optional; matches that exact segment when present

At least one of vehicle_count or average_speed_kmh must be present.

Keep the CSV itself in data/raw/counts/ so the provenance stays auditable; the
database stores the publisher and count type, not the URL.

Run from the backend folder:
    .\\.venv\\Scripts\\python.exe -m app.jobs.ingest_traffic_counts --csv ..\\data\\raw\\counts\\nairobi.csv
    .\\.venv\\Scripts\\python.exe -m app.jobs.ingest_traffic_counts --csv ... --dry-run
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.models import RoadSegment, TrafficObservation

COUNT_TYPES = frozenset({"AADT", "peak_hour", "hourly", "classified"})
REQUIRED_COLUMNS = ("road_name", "observed_at", "count_type", "source", "source_url")
# A count above this on a single Kenyan road is a typo, not a measurement.
MAX_VEHICLE_COUNT = 1_000_000
MAX_SPEED_KMH = 200.0


class CountRowError(ValueError):
    """A row that cannot be ingested without guessing."""


@dataclass(frozen=True)
class CountRow:
    road_name: str
    observed_at: datetime
    vehicle_count: int | None
    average_speed_kmh: float | None
    count_type: str
    source: str
    source_url: str
    osm_way_id: int | None


def normalise_road_name(name: str) -> str:
    """Compare road names loosely enough for real spelling differences.

    OSM writes "Mombasa Road" while a report may write "MOMBASA RD.", so case,
    punctuation and the road suffix are normalised away before matching.
    """
    cleaned = "".join(character if character.isalnum() else " " for character in name.lower())
    words = [word for word in cleaned.split() if word]
    if words and words[-1] in {"road", "rd", "street", "st", "highway", "hwy", "avenue", "ave"}:
        words = words[:-1]
    return " ".join(words)


def parse_observed_at(raw: str) -> datetime:
    """Read an ISO date or datetime, treating a bare date as UTC midnight."""
    text = raw.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise CountRowError(f"observed_at '{raw}' is not an ISO date or datetime") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_count_row(row: dict[str, str], line: int) -> CountRow:
    """Validate one CSV row, refusing anything that would need a guess."""
    road_name = (row.get("road_name") or "").strip()
    if not road_name:
        raise CountRowError("road_name is empty")

    observed_at = parse_observed_at(row.get("observed_at") or "")

    count_type = (row.get("count_type") or "").strip()
    if count_type not in COUNT_TYPES:
        raise CountRowError(
            f"count_type '{count_type}' is not one of {', '.join(sorted(COUNT_TYPES))}"
        )

    source = (row.get("source") or "").strip()
    if not source:
        raise CountRowError("source is empty, so the number has no publisher")

    source_url = (row.get("source_url") or "").strip()
    if not source_url.startswith(("http://", "https://")):
        raise CountRowError("source_url must be an http(s) link to where the number was published")

    raw_count = (row.get("vehicle_count") or "").strip()
    vehicle_count: int | None = None
    if raw_count:
        try:
            vehicle_count = int(float(raw_count))
        except ValueError as exc:
            raise CountRowError(f"vehicle_count '{raw_count}' is not a number") from exc
        if vehicle_count < 0 or vehicle_count > MAX_VEHICLE_COUNT:
            raise CountRowError(f"vehicle_count {vehicle_count} is outside 0..{MAX_VEHICLE_COUNT}")

    raw_speed = (row.get("average_speed_kmh") or "").strip()
    average_speed_kmh: float | None = None
    if raw_speed:
        try:
            average_speed_kmh = float(raw_speed)
        except ValueError as exc:
            raise CountRowError(f"average_speed_kmh '{raw_speed}' is not a number") from exc
        if average_speed_kmh <= 0 or average_speed_kmh > MAX_SPEED_KMH:
            raise CountRowError(f"average_speed_kmh {average_speed_kmh} is outside 0..{MAX_SPEED_KMH}")

    if vehicle_count is None and average_speed_kmh is None:
        raise CountRowError("a row needs a vehicle_count or an average_speed_kmh")

    raw_way_id = (row.get("osm_way_id") or "").strip()
    osm_way_id: int | None = None
    if raw_way_id:
        try:
            osm_way_id = int(raw_way_id)
        except ValueError as exc:
            raise CountRowError(f"osm_way_id '{raw_way_id}' is not an integer") from exc

    return CountRow(
        road_name=road_name,
        observed_at=observed_at,
        vehicle_count=vehicle_count,
        average_speed_kmh=average_speed_kmh,
        count_type=count_type,
        source=source,
        source_url=source_url,
        osm_way_id=osm_way_id,
    )


def read_counts(path: Path) -> tuple[list[CountRow], list[str]]:
    """Parse the whole file, collecting every problem instead of stopping at the first."""
    rows: list[CountRow] = []
    problems: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise CountRowError(f"CSV is missing required column(s): {', '.join(missing)}")
        for line, row in enumerate(reader, start=2):
            try:
                rows.append(parse_count_row(row, line))
            except CountRowError as exc:
                problems.append(f"line {line}: {exc}")
    return rows, problems


def build_segment_index(segments: list[RoadSegment]) -> dict[str, list[int]]:
    """Index segments by normalised name, so one road can match several segments."""
    index: dict[str, list[int]] = {}
    for segment in segments:
        key = normalise_road_name(segment.road_name)
        index.setdefault(key, []).append(segment.id)
    return index


def match_rows(
    rows: list[CountRow],
    index: dict[str, list[int]],
    way_ids: dict[int, int],
) -> tuple[list[tuple[CountRow, int]], list[str]]:
    """Attach each count to one segment; names that match nothing are reported."""
    matched: list[tuple[CountRow, int]] = []
    unmatched: list[str] = []
    for row in rows:
        if row.osm_way_id is not None and row.osm_way_id in way_ids:
            matched.append((row, way_ids[row.osm_way_id]))
            continue
        segment_ids = index.get(normalise_road_name(row.road_name), [])
        if not segment_ids:
            unmatched.append(row.road_name)
            continue
        # One count covers the whole road, so it is recorded on every segment of
        # that road rather than silently on whichever one happened to be first.
        for segment_id in segment_ids:
            matched.append((row, segment_id))
    return matched, unmatched


def store(matched: list[tuple[CountRow, int]]) -> tuple[int, int]:
    """Insert the observations, skipping any that are already recorded."""
    inserted = 0
    skipped = 0
    session = SessionLocal()
    try:
        existing: set[tuple[int, datetime, str]] = set()
        segment_ids = {segment_id for _, segment_id in matched}
        if segment_ids:
            for observation in session.scalars(
                select(TrafficObservation).where(TrafficObservation.road_segment_id.in_(segment_ids))
            ):
                existing.add((observation.road_segment_id, observation.observed_at, observation.data_source or ""))

        for row, segment_id in matched:
            key = (segment_id, row.observed_at, row.source)
            if key in existing:
                skipped += 1
                continue
            session.add(
                TrafficObservation(
                    road_segment_id=segment_id,
                    observed_at=row.observed_at,
                    average_speed_kmh=row.average_speed_kmh,
                    vehicle_count=row.vehicle_count,
                    congestion_level=None,
                    data_source=row.source,
                    quality_flag=row.count_type,
                )
            )
            existing.add(key)
            inserted += 1
        session.commit()
    finally:
        session.close()
    return inserted, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest published Nairobi traffic counts.")
    parser.add_argument("--csv", required=True, help="Path to the counts CSV")
    parser.add_argument("--dry-run", action="store_true", help="Validate and match without writing")
    parser.add_argument(
        "--allow-unmatched",
        action="store_true",
        help="Skip rows whose road is unknown instead of aborting the run",
    )
    args = parser.parse_args()

    path = Path(args.csv)
    if not path.exists():
        raise SystemExit(f"CSV not found: {path}")

    try:
        rows, problems = read_counts(path)
    except CountRowError as exc:
        raise SystemExit(f"Cannot read {path}: {exc}") from exc

    for problem in problems:
        print(f"  rejected {problem}")
    print(f"parsed {len(rows)} accepted row(s), {len(problems)} rejected")

    session = SessionLocal()
    try:
        segments = list(session.scalars(select(RoadSegment)))
        way_ids = {
            segment.osm_way_id: segment.id
            for segment in segments
            if segment.osm_way_id is not None
        }
        index = build_segment_index(segments)
    finally:
        session.close()

    matched, unmatched = match_rows(rows, index, way_ids)
    if unmatched:
        unique_names = sorted(set(unmatched))
        print(f"  unknown road name(s): {', '.join(unique_names)}")
        if not args.allow_unmatched:
            raise SystemExit(
                "Aborting before writing: fix the road names or pass --allow-unmatched to skip them."
            )
        print(f"  skipped {len(unmatched)} row(s) whose road is not in the dataset")

    print(f"matched {len(matched)} count observation(s) across {len({s for _, s in matched})} segment(s)")
    if args.dry_run:
        for row, segment_id in matched[:5]:
            print(
                f"  segment {segment_id}: {row.road_name} {row.observed_at.date()} "
                f"{row.vehicle_count if row.vehicle_count is not None else '-'} vehicles "
                f"({row.count_type}, {row.source})"
            )
        print("dry run: nothing written")
        return

    inserted, skipped = store(matched)
    print(f"inserted={inserted} skipped={skipped}")


if __name__ == "__main__":
    main()
