"""Train and evaluate baseline forecasters on METR-LA / PEMS-BAY.

Run from the project root:
    backend\\.venv\\Scripts\\python.exe -m ml_training.run_baselines --dataset metr-la --download
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from ml_training.config import (
    CHECKPOINT_DIR,
    DATASETS,
    DEFAULT_HORIZONS,
    EXPERIMENTS_DIR,
    FIGURES_DIR,
    INTERVAL_MINUTES,
    PROJECT_ROOT,
)
from ml_training.evaluation.metrics import evaluate
from ml_training.feature_engineering.build import (
    build_supervised,
    chronological_split,
    encode_sensor_ids,
    feature_columns,
    select_sensors,
)
from ml_training.preprocessing.adjacency import load_adjacency
from ml_training.preprocessing.metr_la import (
    compute_md5,
    load_speed_frame,
    summarize_quality,
    verify_dataset,
    write_provenance,
)
from ml_training.training.baselines import (
    build_gradient_boosting,
    build_random_forest,
    build_ridge,
    fit_historical_mean,
    historical_mean_predict,
    persistence_predict,
)

LEARNED_MODELS = {"ridge", "random-forest", "gradient-boosting"}


def download_dataset(name: str) -> Path:
    dataset = DATASETS[name]
    path = Path(dataset["path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {name} from {dataset['url']}")
    with urllib.request.urlopen(dataset["url"], timeout=120) as response, path.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
    print(f"Saved {path} ({path.stat().st_size / (1024 * 1024):.1f} MB)")
    return path


def _write_horizon_figures(
    dataset_name: str,
    horizon_minutes: int,
    test: pd.DataFrame,
    predictions_by_model: dict[str, np.ndarray],
    plot_dir: Path,
) -> None:
    from ml_training.evaluation.plots import (
        plot_actual_vs_predicted,
        plot_error_by_hour,
        plot_error_distribution,
    )

    actual = test["target"].to_numpy()
    best_model = min(predictions_by_model, key=lambda name: np.mean(np.abs(actual - predictions_by_model[name])))
    frame = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(test["target_timestamp"]),
            "actual": actual,
            "predicted": predictions_by_model[best_model],
        }
    )
    aggregated = frame.groupby("timestamp", as_index=False)[["actual", "predicted"]].mean().sort_values("timestamp")
    title = f"{dataset_name} {horizon_minutes} min - {best_model}"

    plot_actual_vs_predicted(
        aggregated["timestamp"],
        aggregated["actual"].to_numpy(),
        aggregated["predicted"].to_numpy(),
        plot_dir / f"{dataset_name}_h{horizon_minutes}_actual_vs_predicted.png",
        f"{title}: actual vs predicted (test)",
    )
    plot_error_by_hour(
        aggregated["timestamp"],
        aggregated["actual"].to_numpy(),
        aggregated["predicted"].to_numpy(),
        plot_dir / f"{dataset_name}_h{horizon_minutes}_error_by_hour.png",
        f"{title}: mean absolute error by hour of day",
    )
    plot_error_distribution(
        frame["actual"].to_numpy() - frame["predicted"].to_numpy(),
        plot_dir / f"{dataset_name}_h{horizon_minutes}_error_distribution.png",
        f"{title}: absolute error distribution",
    )
    print(f"  figures written for best model {best_model} to {plot_dir}")


def train_one_horizon(
    frame: pd.DataFrame,
    dataset_name: str,
    sensors: list[str],
    horizon_steps: int,
    model_names: list[str],
    train_fraction: float,
    validation_fraction: float,
    seed: int,
    plot_dir: Path | None = None,
    neighbour_lookup: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    dataset = build_supervised(frame, horizon_steps, sensors, neighbour_lookup=neighbour_lookup)
    features = feature_columns(neighbour_lookup is not None)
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

    model_results: dict[str, Any] = {}
    test_predictions_by_model: dict[str, np.ndarray] = {}
    for model_name in model_names:
        started = time.perf_counter()
        if model_name == "persistence":
            validation_predictions = persistence_predict(validation)
            test_predictions = persistence_predict(test)
            model = None
        elif model_name == "historical-mean":
            profile = fit_historical_mean(train)
            validation_predictions = historical_mean_predict(profile, validation)
            test_predictions = historical_mean_predict(profile, test)
            model = profile
        elif model_name == "ridge":
            model = build_ridge()
            model.fit(train[features], train["target"])
            validation_predictions = model.predict(validation[features])
            test_predictions = model.predict(test[features])
        elif model_name == "random-forest":
            model = build_random_forest(random_state=seed)
            model.fit(train[features], train["target"])
            validation_predictions = model.predict(validation[features])
            test_predictions = model.predict(test[features])
        elif model_name == "gradient-boosting":
            model = build_gradient_boosting(random_state=seed)
            model.fit(train[features], train["target"])
            validation_predictions = model.predict(validation[features])
            test_predictions = model.predict(test[features])
        else:
            raise ValueError(f"Unknown model: {model_name}")

        model_path = None
        if model is not None and model_name in LEARNED_MODELS:
            CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
            checkpoint = CHECKPOINT_DIR / f"{dataset_name}_{model_name}_h{horizon_minutes}.joblib"
            joblib.dump(
                {
                    "model": model,
                    "features": features,
                    "sensor_mapping": sensor_mapping,
                    "horizon_steps": horizon_steps,
                    "dataset": dataset_name,
                },
                checkpoint,
            )
            model_path = str(checkpoint)

        validation_metrics = evaluate(validation["target"].to_numpy(), np.asarray(validation_predictions))
        test_metrics = evaluate(test["target"].to_numpy(), np.asarray(test_predictions))
        test_predictions_by_model[model_name] = np.asarray(test_predictions, dtype="float64")
        elapsed = time.perf_counter() - started
        model_results[model_name] = {
            "validation": validation_metrics,
            "test": test_metrics,
            "model_path": model_path,
            "seconds": round(elapsed, 2),
        }
        print(
            f"  {model_name:<16} validation MAE={validation_metrics['mae']:.2f} "
            f"test MAE={test_metrics['mae']:.2f} WAPE={test_metrics['wape']:.1f}% ({elapsed:.1f}s)"
        )

    if plot_dir is not None and test_predictions_by_model:
        _write_horizon_figures(dataset_name, horizon_minutes, test, test_predictions_by_model, plot_dir)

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
        "models": model_results,
    }


def register_experiments(experiments: list[dict[str, Any]], run_id: str) -> None:
    """Optionally record runs in the model_experiments table."""
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))
    try:
        from app.database import SessionLocal  # noqa: PLC0415
        from app.models import ModelExperiment  # noqa: PLC0415
    except Exception as exc:  # pragma: no cover - database is optional here
        print(f"Skipping database registration: {exc}")
        return

    session = SessionLocal()
    inserted = 0
    try:
        for experiment in experiments:
            for model_name, payload in experiment["models"].items():
                experiment_id = f"{run_id}-{experiment['dataset']}-{model_name}-h{experiment['horizon_minutes']}m"
                if session.get(ModelExperiment, experiment_id) is not None:
                    continue
                session.add(
                    ModelExperiment(
                        experiment_id=experiment_id,
                        model_name=model_name,
                        dataset_version=f"{experiment['dataset']}@{run_id}",
                        training_parameters={"rows": experiment["rows"], "horizon_minutes": experiment["horizon_minutes"]},
                        epochs=None,
                        validation_metrics=payload["validation"],
                        test_metrics=payload["test"],
                        model_path=payload.get("model_path"),
                    )
                )
                inserted += 1
        session.commit()
        print(f"Registered {inserted} experiment rows in model_experiments.")
    except Exception as exc:  # pragma: no cover - database is optional here
        session.rollback()
        print(f"Database registration failed: {exc}")
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train baseline traffic forecasters.")
    parser.add_argument("--dataset", choices=sorted(DATASETS), default="metr-la")
    parser.add_argument("--data-path", default=None, help="Use a custom CSV (for example a verified subset)")
    parser.add_argument("--download", action="store_true", help="Download the dataset if missing")
    parser.add_argument("--sensors", type=int, default=10, help="Number of highest-coverage sensors to use")
    parser.add_argument("--horizons", default=",".join(str(value) for value in DEFAULT_HORIZONS), help="Comma separated horizons in 5-minute steps")
    parser.add_argument("--models", default="persistence,historical-mean,ridge,random-forest,gradient-boosting")
    parser.add_argument("--train-fraction", type=float, default=0.7)
    parser.add_argument("--validation-fraction", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--plots", action="store_true", help="Write evaluation charts to data/metadata/figures")
    parser.add_argument("--no-neighbours", action="store_true", help="Disable sensor graph features (A/B comparison)")
    parser.add_argument("--register-db", action="store_true", help="Insert metrics into the model_experiments table")
    args = parser.parse_args()

    dataset_config = DATASETS[args.dataset]
    if args.download and not args.data_path:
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
        print("WARNING: custom data path used. Treat these metrics as a partial or derived run.")
    else:
        if not Path(dataset_config["path"]).exists():
            raise SystemExit(
                f"{dataset_config['path']} is missing. Re-run with --download or place the file manually."
            )
        verification = verify_dataset(args.dataset)
        if not verification["md5_matches"]:
            print("WARNING: dataset checksum does not match the published MD5. Results may not be reproducible.")
    print(f"Dataset {args.dataset}: {verification['size_mb']} MB, md5={verification['md5']}")

    frame = load_speed_frame(Path(verification["path"]))
    quality = summarize_quality(frame)
    provenance_path = write_provenance(args.dataset, quality, verification)
    print(f"Rows={quality['rows']:,} sensors={quality['sensors']} interval={quality['interval_minutes']} min")
    print(f"Zero-encoded missing values: {quality['zero_encoded_missing_percent']}%")
    print(f"Provenance saved to {provenance_path}")

    sensors = select_sensors(frame, args.sensors)
    print(f"Using {len(sensors)} sensors with the highest coverage")

    neighbour_lookup = None
    adjacency_path = None if args.no_neighbours else dataset_config.get("adjacency")
    if adjacency_path:
        adjacency_path = Path(adjacency_path)
        if adjacency_path.exists():
            neighbour_lookup = load_adjacency(adjacency_path)
            print(f"Loaded sensor graph for {len(neighbour_lookup)} sensors from {adjacency_path.name}")
        else:
            print(f"Adjacency file {adjacency_path} is missing; training without neighbour features.")

    horizons = [int(value) for value in args.horizons.split(",") if value.strip()]
    models = [value.strip() for value in args.models.split(",") if value.strip()]

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    experiments = [
        train_one_horizon(
            frame=frame,
            dataset_name=args.dataset,
            sensors=sensors,
            horizon_steps=horizon,
            model_names=models,
            train_fraction=args.train_fraction,
            validation_fraction=args.validation_fraction,
            seed=args.seed,
            plot_dir=FIGURES_DIR if args.plots else None,
            neighbour_lookup=neighbour_lookup,
        )
        for horizon in horizons
    ]

    EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = EXPERIMENTS_DIR / f"{args.dataset}_{run_id}.json"
    payload = {
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": args.dataset,
        "verification": verification,
        "quality": quality,
        "config": {
            "sensors": sensors,
            "horizons": horizons,
            "models": models,
            "train_fraction": args.train_fraction,
            "validation_fraction": args.validation_fraction,
            "seed": args.seed,
            "neighbour_features": neighbour_lookup is not None,
        },
        "experiments": experiments,
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nExperiment results saved to {output_path}")

    if args.plots:
        from ml_training.evaluation.plots import plot_model_comparison

        comparison_path = plot_model_comparison(
            experiments,
            FIGURES_DIR / f"{args.dataset}_model_comparison.png",
            args.dataset,
        )
        print(f"Comparison chart saved to {comparison_path}")

    if args.register_db:
        register_experiments(experiments, run_id)


if __name__ == "__main__":
    main()
