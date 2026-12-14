"""Shared paths and dataset constants for the ML pipeline."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
FEATURES_DIR = DATA_DIR / "features"
METADATA_DIR = DATA_DIR / "metadata"
EXPERIMENTS_DIR = METADATA_DIR / "experiments"
FIGURES_DIR = METADATA_DIR / "figures"
CHECKPOINT_DIR = PROJECT_ROOT / "ml_training" / "checkpoints"

INTERVAL_MINUTES = 5

DATASETS = {
    "metr-la": {
        "url": "https://zenodo.org/records/5146275/files/METR-LA.csv?download=1",
        "md5": "d3adaa79856bf610f25558fc242c7190",
        "path": RAW_DATA_DIR / "METR-LA.csv",
        "adjacency": None,
        "license": "CC BY 4.0",
        "citation": "Li, Y., Yu, R., Shahabi, C., Liu, Y. (2018). Diffusion Convolutional Recurrent Neural Network. ICLR.",
        "region": "Los Angeles, United States",
    },
    "pems-bay": {
        "url": "https://zenodo.org/records/5146275/files/PEMS-BAY.csv?download=1",
        "md5": "c8dea58987a5882e946217c22fdb8256",
        "path": RAW_DATA_DIR / "PEMS-BAY.csv",
        "adjacency": RAW_DATA_DIR / "adj_mx_bay.pkl",
        "license": "CC BY 4.0",
        "citation": "Li, Y., Yu, R., Shahabi, C., Liu, Y. (2018). Diffusion Convolutional Recurrent Neural Network. ICLR.",
        "region": "San Francisco Bay Area, United States",
    },
}

# 5, 15 and 30 minute horizons expressed in 5-minute steps.
DEFAULT_HORIZONS = (1, 3, 6)
