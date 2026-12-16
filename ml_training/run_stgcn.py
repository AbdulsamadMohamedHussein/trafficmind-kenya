"""Train and evaluate the STGCN forecaster on METR-LA / PEMS-BAY.

Reuses the same data loading, feature construction and chronological splitting
as ``run_baselines.py`` and ``run_deep.py`` so the STGCN's metrics are directly
comparable to the tabular and LSTM baselines.

The adjacency matrix is loaded from the dataset's published graph (PEMS-BAY) or
estimated from training-speed correlations (METR-LA, which ships no graph).

Run from the project root:
    backend\\.venv\\Scripts\\python.exe -m ml_training.run_stgcn --dataset metr-la
"""

from __future__ import annotations

import argparse
import json
import pickle
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch

from ml_training.config import (
    CHECKPOINT_DIR,
    DATASETS,
    DEFAULT_HORIZONS,
    EXPERIMENTS_DIR,
    FIGURES_DIR,
    INTERVAL_MINUTES,
)
from ml_training.evaluation.metrics import evaluate
from ml_training.feature_engineering.build import (
    build_supervised,
    chronological_split,
    feature_columns,
    select_sensors,
)
from ml_training.preprocessing.metr_la import (
    compute_md5,
    load_speed_frame,
    summarize_quality,
    verify_dataset,
    write_provenance,
)
from ml_training.training.stgcn import (
    STGCNConfig,
    STGCNForecaster,
    build_stgcn_tensor,
    correlation_adjacency,
    normalize_adjacency,
    predict_stgcn,
    train_stgcn,
)

STGCN_FEATURE_COLS = [
    "speed_t", "speed_t_1", "speed_t_2", "speed_t_3",
    "hour_sin", "hour_cos", "dow_sin", "dow_cos", "is_weekend",
]


def load_adjacency(dataset_name: str, sensors: list[str], train_frame: pd.DataFrame) -> np.ndarray:
    """Return a normalized adjacency matrix aligned to *sensors*."""
    cfg = DATASETS[dataset_name]
    adj_path = cfg.get("adjacency")
    if adj_path and Path(adj_path).exists():
        with Path(adj_path).open("rb") as handle:
            payload = pickle.load(handle, encoding="latin1")  # noqa: S301
        sensor_ids, _id_to_index, adjacency = payload
        matrix = adjacency.toarray() if hasattr(adjacency, "toarray") else np.asarray(adjacency)
        id_to_pos = {str(s): i for i, s in enumerate(sensor_ids)}
        indices = [id_to_pos[s] for s in sensors if s in id_to_pos]
        sub = matrix[np.ix_(indices, indices)]
    else:
        # No published graph (METR-LA): estimate from training-speed correlations.
        pivot = train_frame.pivot_table(index="timestamp", columns="sensor_id", values="speed_t")
        pivot = pivot[sensors].replace(0.0, np.nan).ffill().fillna(0.0)
        sub = correlation_adjacency(pivot.to_numpy())
    return normalize_adjacency(sub)


def train_one_horizon(
    frame: pd.DataFrame,
    dataset_name: str,
    sensors: list[str],
    horizon_steps: int,
    config: STGCNConfig,
    train_fraction: float,
    validation_fraction: float,
    seed: int,
    plot_dir: Path | None = None,
) -> dict[str, Any]:
    dataset = build_supervised(frame, horizon_steps, sensors)
    if dataset.empty:
        raise RuntimeError(f"No usable rows for horizon {horizon_steps}.")

    train, validation, test = chronological_split(dataset, train_fraction, validation_fraction)
    if train.empty or validation.empty or test.empty:
        raise RuntimeError(f"Chronological split produced an empty subset for horizon {horizon_steps}.")

    horizon_minutes = horizon_steps * INTERVAL_MINUTES
    print(
        f"\nHorizon {horizon_minutes} min | rows train={len(train):,} "
        f"validation={len(validation):,} test={len(test):,}"
    )

    # Build adjacency from training data only (no leakage).
    adjacency = load_adjacency(dataset_name, sensors, train)
    adjacency_t = torch.from_numpy(adjacency)

    train_x, train_y = build_stgcn_tensor(train, sensors, config.seq_len, horizon_steps, STGCN_FEATURE_COLS)
    val_x, val_y = build_stgcn_tensor(validation, sensors, config.seq_len, horizon_steps, STGCN_FEATURE_COLS)
    test_x, test_y = build_stgcn_tensor(test, sensors, config.seq_len, horizon_steps, STGCN_FEATURE_COLS)

    print(f"  STGCN tensor: train={tuple(train_x.shape)} val={tuple(val_x.shape)} test={tuple(test_x.shape)}")

    started = time.perf_counter()
    model, train_metrics = train_stgcn(
        train_x, train_y, val_x, val_y, adjacency_t, config,
        in_features=len(STGCN_FEATURE_COLS),
    )
    elapsed = time.perf_counter() - started

    # Undo the training-time standardisation so metrics are in km/h.
    feature_stats = (
        torch.tensor(train_metrics["feature_mean"], dtype=torch.float32),
        torch.tensor(train_metrics["feature_std"], dtype=torch.float32),
    )
    target_stats = (train_metrics["target_mean"], train_metrics["target_std"])
    val_pred = predict_stgcn(model, val_x, feature_stats=feature_stats, target_stats=target_stats)
    test_pred = predict_stgcn(model, test_x, feature_stats=feature_stats, target_stats=target_stats)
    validation_metrics = evaluate(val_y.numpy().ravel(), val_pred.ravel())
    test_metrics = evaluate(test_y.numpy().ravel(), test_pred.ravel())
    print(
        f"  stgcn            validation MAE={validation_metrics['mae']:.2f} "
        f"test MAE={test_metrics['mae']:.2f} WAPE={test_metrics['wape']:.1f}% ({elapsed:.1f}s) "
        f"pred_std={float(np.std(test_pred)):.2f}"
    )

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    checkpoint_path = CHECKPOINT_DIR / f"{dataset_name}_stgcn_h{horizon_minutes}.joblib"
    joblib.dump(
        {
            "model_state": model.state_dict(),
            "model_type": "stgcn",
            "model_config": {
                "in_features": len(STGCN_FEATURE_COLS),
                "num_sensors": len(sensors),
                "hidden": config.hidden,
                "kernel_size": config.kernel_size,
                "num_blocks": config.num_blocks,
            },
            "adjacency": adjacency,
            "features": STGCN_FEATURE_COLS,
            "feature_stats": {
                "mean": train_metrics["feature_mean"],
                "std": train_metrics["feature_std"],
            },
            "target_stats": {
                "mean": train_metrics["target_mean"],
                "std": train_metrics["target_std"],
            },
            "sensors": sensors,
            "horizon_steps": horizon_steps,
            "dataset": dataset_name,
        },
        checkpoint_path,
    )

    return {
        "dataset": dataset_name,
        "horizon_steps": horizon_steps,
        "horizon_minutes": horizon_minutes,
        "rows": {"train": len(train_x), "validation": len(val_x), "test": len(test_x)},
        "models": {
            "stgcn": {
                "validation": validation_metrics,
                "test": test_metrics,
                "model_path": str(checkpoint_path),
                "seconds": round(elapsed, 2),
                "training": train_metrics,
            }
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the STGCN traffic forecaster.")
    parser.add_argument("--dataset", choices=sorted(DATASETS), default="metr-la")
    parser.add_argument("--data-path", default=None)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--sensors", type=int, default=10)
    parser.add_argument("--horizons", default=",".join(str(v) for v in DEFAULT_HORIZONS))
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--hidden", type=int, default=32)
    parser.add_argument("--seq-len", type=int, default=6)
    parser.add_argument("--train-fraction", type=float, default=0.7)
    parser.add_argument("--validation-fraction", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--plots", action="store_true")
    args = parser.parse_args()

    dataset_config = DATASETS[args.dataset]
    if args.download:
        from ml_training.run_baselines import download_dataset
        download_dataset(args.dataset)

    if args.data_path:
        data_path = Path(args.data_path)
        if not data_path.exists():
            raise SystemExit(f"{data_path} does not exist.")
        verification = {
            "path": str(data_path),
            "size_mb": round(data_path.stat().st_size / (1024 * 1024), 2),
            "md5": compute_md5(data_path),
            "md5_matches": False,
            "note": "Custom path supplied; not compared with the published checksum.",
        }
    else:
        if not Path(dataset_config["path"]).exists():
            raise SystemExit(f"{dataset_config['path']} is missing. Re-run with --download.")
        verification = verify_dataset(args.dataset)

    frame = load_speed_frame(Path(verification["path"]))
    quality = summarize_quality(frame)
    provenance_path = write_provenance(args.dataset, quality, verification)
    print(f"Dataset {args.dataset}: {verification['size_mb']} MB")
    print(f"Rows={quality['rows']:,} sensors={quality['sensors']}")

    sensors = select_sensors(frame, args.sensors)
    print(f"Using {len(sensors)} sensors")

    horizons = [int(v) for v in args.horizons.split(",") if v.strip()]
    config = STGCNConfig(epochs=args.epochs, hidden=args.hidden, seq_len=args.seq_len)
    torch.manual_seed(args.seed)

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    experiments = [
        train_one_horizon(
            frame=frame,
            dataset_name=args.dataset,
            sensors=sensors,
            horizon_steps=horizon,
            config=config,
            train_fraction=args.train_fraction,
            validation_fraction=args.validation_fraction,
            seed=args.seed,
            plot_dir=FIGURES_DIR if args.plots else None,
        )
        for horizon in horizons
    ]

    EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = EXPERIMENTS_DIR / f"{args.dataset}_stgcn_{run_id}.json"
    payload = {
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": args.dataset,
        "verification": verification,
        "quality": quality,
        "config": {
            "model": "stgcn",
            "sensors": sensors,
            "horizons": horizons,
            "epochs": args.epochs,
            "hidden": args.hidden,
            "seq_len": args.seq_len,
            "train_fraction": args.train_fraction,
            "validation_fraction": args.validation_fraction,
            "seed": args.seed,
        },
        "experiments": experiments,
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSTGCN experiment results saved to {output_path}")


if __name__ == "__main__":
    main()
