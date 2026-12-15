"""Train and evaluate the LSTM forecaster on METR-LA / PEMS-BAY.

Reuses the same data loading, feature construction and chronological splitting
as ``run_baselines.py`` so the LSTM's metrics are directly comparable to the
tabular baselines (ridge, random forest, gradient boosting).

Run from the project root:
    backend\\.venv\\Scripts\\python.exe -m ml_training.run_deep --dataset metr-la
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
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
    encode_sensor_ids,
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
from ml_training.training.lstm import LSTMConfig, LSTMForecaster, predict_lstm, train_lstm


def train_one_horizon(
    frame,
    dataset_name: str,
    sensors: list[str],
    horizon_steps: int,
    config: LSTMConfig,
    train_fraction: float,
    validation_fraction: float,
    seed: int,
    plot_dir: Path | None = None,
) -> dict[str, Any]:
    dataset = build_supervised(frame, horizon_steps, sensors)
    features = feature_columns(False)
    if dataset.empty:
        raise RuntimeError(f"No usable rows for horizon {horizon_steps}.")

    train, validation, test = chronological_split(dataset, train_fraction, validation_fraction)
    if train.empty or validation.empty or test.empty:
        raise RuntimeError(f"Chronological split produced an empty subset for horizon {horizon_steps}.")
    train, validation, test, sensor_mapping = encode_sensor_ids(train, validation, test)

    horizon_minutes = horizon_steps * INTERVAL_MINUTES
    print(
        f"\nHorizon {horizon_minutes} min | rows train={len(train):,} "
        f"validation={len(validation):,} test={len(test):,}"
    )

    started = time.perf_counter()
    model, train_metrics = train_lstm(train, validation, config)
    validation_predictions = predict_lstm(model, validation)
    test_predictions = predict_lstm(model, test)
    elapsed = time.perf_counter() - started

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    checkpoint_path = CHECKPOINT_DIR / f"{dataset_name}_lstm_h{horizon_minutes}.joblib"
    joblib.dump(
        {
            "model_state": model.state_dict(),
            "model_type": "lstm",
            "model_config": {
                "input_size": 1,
                "time_feature_size": 5,
                "hidden_size": config.hidden_size,
                "num_layers": config.num_layers,
                "dropout": config.dropout,
            },
            "features": features,
            "sensor_mapping": sensor_mapping,
            "horizon_steps": horizon_steps,
            "dataset": dataset_name,
        },
        checkpoint_path,
    )

    validation_metrics = evaluate(validation["target"].to_numpy(), validation_predictions)
    test_metrics = evaluate(test["target"].to_numpy(), test_predictions)
    print(
        f"  lstm             validation MAE={validation_metrics['mae']:.2f} "
        f"test MAE={test_metrics['mae']:.2f} WAPE={test_metrics['wape']:.1f}% ({elapsed:.1f}s)"
    )

    if plot_dir is not None:
        from ml_training.evaluation.plots import (
            plot_actual_vs_predicted,
            plot_error_distribution,
        )

        actual = test["target"].to_numpy()
        frame = pd_for_plot(test, test_predictions)
        plot_actual_vs_predicted(
            frame["timestamp"],
            frame["actual"].to_numpy(),
            frame["predicted"].to_numpy(),
            plot_dir / f"{dataset_name}_lstm_h{horizon_minutes}_actual_vs_predicted.png",
            f"{dataset_name} LSTM {horizon_minutes} min: actual vs predicted (test)",
        )
        plot_error_distribution(
            frame["actual"].to_numpy() - frame["predicted"].to_numpy(),
            plot_dir / f"{dataset_name}_lstm_h{horizon_minutes}_error_distribution.png",
            f"{dataset_name} LSTM {horizon_minutes} min: absolute error distribution",
        )

    return {
        "dataset": dataset_name,
        "horizon_steps": horizon_steps,
        "horizon_minutes": horizon_minutes,
        "rows": {"train": len(train), "validation": len(validation), "test": len(test)},
        "split": {
            "train_end": str(train["target_timestamp"].max()),
            "validation_end": str(validation["target_timestamp"].max()),
        },
        "sensor_mapping": sensor_mapping,
        "models": {
            "lstm": {
                "validation": validation_metrics,
                "test": test_metrics,
                "model_path": str(checkpoint_path),
                "seconds": round(elapsed, 2),
                "training": train_metrics,
            }
        },
    }


def pd_for_plot(test, predictions):
    import pandas as pd

    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime(test["target_timestamp"]),
            "actual": test["target"].to_numpy(),
            "predicted": predictions,
        }
    ).groupby("timestamp", as_index=False)[["actual", "predicted"]].mean().sort_values("timestamp")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the LSTM traffic forecaster.")
    parser.add_argument("--dataset", choices=sorted(DATASETS), default="metr-la")
    parser.add_argument("--data-path", default=None)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--sensors", type=int, default=10)
    parser.add_argument("--horizons", default=",".join(str(v) for v in DEFAULT_HORIZONS))
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--hidden-size", type=int, default=64)
    parser.add_argument("--num-layers", type=int, default=2)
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
    print(f"Provenance saved to {provenance_path}")

    sensors = select_sensors(frame, args.sensors)
    print(f"Using {len(sensors)} sensors")

    horizons = [int(v) for v in args.horizons.split(",") if v.strip()]
    config = LSTMConfig(
        epochs=args.epochs,
        hidden_size=args.hidden_size,
        num_layers=args.num_layers,
    )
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
    output_path = EXPERIMENTS_DIR / f"{args.dataset}_lstm_{run_id}.json"
    payload = {
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": args.dataset,
        "verification": verification,
        "quality": quality,
        "config": {
            "model": "lstm",
            "sensors": sensors,
            "horizons": horizons,
            "epochs": args.epochs,
            "hidden_size": args.hidden_size,
            "num_layers": args.num_layers,
            "train_fraction": args.train_fraction,
            "validation_fraction": args.validation_fraction,
            "seed": args.seed,
        },
        "experiments": experiments,
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nLSTM experiment results saved to {output_path}")


if __name__ == "__main__":
    main()
