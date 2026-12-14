"""Loading, validation and provenance tracking for METR-LA / PEMS-BAY style CSV files."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ml_training.config import DATASETS, METADATA_DIR


def compute_md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_dataset(name: str, path: Path | None = None) -> dict[str, Any]:
    """Check that a dataset file exists and matches the published MD5 checksum."""
    if name not in DATASETS:
        raise ValueError(f"Unknown dataset: {name}")
    dataset = DATASETS[name]
    file_path = Path(path) if path else dataset["path"]
    if not file_path.exists():
        raise FileNotFoundError(
            f"{file_path} does not exist. Run: python -m ml_training.run_baselines --dataset {name} --download"
        )
    actual_md5 = compute_md5(file_path)
    return {
        "path": str(file_path),
        "size_mb": round(file_path.stat().st_size / (1024 * 1024), 2),
        "md5": actual_md5,
        "md5_matches": actual_md5 == dataset["md5"],
    }


def load_speed_frame(path: Path) -> pd.DataFrame:
    """Load the wide speed table: one row per timestamp, one column per sensor."""
    frame = pd.read_csv(path)
    if frame.empty:
        raise ValueError(f"The dataset at {path} is empty.")

    timestamp_column = frame.columns[0]
    frame = frame.rename(columns={timestamp_column: "timestamp"})
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    if frame["timestamp"].isna().any():
        raise ValueError("The timestamp column contains values that could not be parsed.")

    frame = frame.set_index("timestamp").sort_index()
    frame = frame[~frame.index.duplicated(keep="first")]
    numeric = frame.apply(pd.to_numeric, errors="coerce")
    numeric.columns = [str(column) for column in numeric.columns]
    return numeric


def summarize_quality(frame: pd.DataFrame) -> dict[str, Any]:
    """Describe coverage. In METR-LA, a speed of 0 encodes a missing reading."""
    total_values = int(frame.size)
    missing_pct = round(float(frame.isna().mean().mean()) * 100, 2)
    zero_pct = round(float((frame == 0).mean().mean()) * 100, 2)
    usable = frame.replace(0.0, pd.NA)
    sensor_coverage = usable.notna().mean()
    return {
        "rows": int(len(frame)),
        "sensors": int(frame.shape[1]),
        "start": frame.index.min().isoformat(),
        "end": frame.index.max().isoformat(),
        "interval_minutes": int(pd.Series(frame.index).diff().dropna().dt.total_seconds().median() // 60),
        "missing_percent": missing_pct,
        "zero_encoded_missing_percent": zero_pct,
        "sensors_above_90_percent_coverage": int((sensor_coverage >= 0.9).sum()),
        "total_values": total_values,
    }


def write_provenance(name: str, quality: dict[str, Any], verification: dict[str, Any]) -> Path:
    """Persist dataset provenance so experiments can cite their exact input."""
    dataset = DATASETS[name]
    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset": name,
        "source_url": dataset["url"],
        "license": dataset["license"],
        "citation": dataset["citation"],
        "region": dataset["region"],
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "verification": verification,
        "quality": quality,
    }
    target = METADATA_DIR / f"{name}_dataset.json"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target
