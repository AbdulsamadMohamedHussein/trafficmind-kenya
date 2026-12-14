"""Sensor graph loader for PEMS-BAY.

The published graph (adj_mx_bay.pkl, Zenodo 5146275) is a trusted research artifact.
Never unpickle files from untrusted sources; pickle can execute arbitrary code.
"""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np


def load_adjacency(path: Path, threshold: float = 0.0) -> dict[str, list[str]]:
    """Return neighbour sensor ids per sensor, excluding self-loops."""
    with Path(path).open("rb") as handle:
        payload = pickle.load(handle, encoding="latin1")  # noqa: S301
    sensor_ids, _id_to_index, adjacency = payload
    matrix = adjacency.toarray() if hasattr(adjacency, "toarray") else np.asarray(adjacency)
    mapping: dict[str, list[str]] = {}
    for index, sensor in enumerate(sensor_ids):
        row = matrix[index].astype("float64").copy()
        row[index] = 0.0
        neighbours = np.flatnonzero(row > threshold)
        mapping[str(sensor)] = [str(sensor_ids[position]) for position in neighbours]
    return mapping
