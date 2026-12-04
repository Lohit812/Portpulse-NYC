"""Chronological splitting with purging of labels that mature after a boundary."""

from __future__ import annotations

import numpy as np
import pandas as pd

SPLITS = ("train", "validation", "calibration", "test")


def chronological_split(table: pd.DataFrame, fractions: dict[str, float]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Assign each visit to train/validation/calibration/test by prediction time.

    Boundaries are fixed from the ordered prediction times *before* any modelling.
    A visit whose label (terminal arrival, as confirmed) only became available after
    the next split had started is ``purged``: at the boundary its outcome was not yet
    known, so it may not be used to fit anything evaluated on the later split.
    Returns (table with ``split`` and ``purged`` columns, split summary).
    """
    if abs(sum(fractions[s] for s in SPLITS) - 1.0) > 1e-9:
        raise ValueError("split fractions must sum to 1")
    df = table.sort_values("prediction_time_utc").reset_index(drop=True).copy()
    n = len(df)
    cuts = np.floor(np.cumsum([fractions[s] for s in SPLITS])[:-1] * n).astype(int)
    labels = np.empty(n, dtype=object)
    start = 0
    for name, stop in zip(SPLITS, list(cuts) + [n], strict=True):
        labels[start:stop] = name
        start = stop
    df["split"] = labels
    df["purged"] = False
    starts = df.groupby("split")["prediction_time_utc"].min()
    for earlier, later in zip(SPLITS[:-1], SPLITS[1:], strict=True):
        if later in starts.index:
            late = (df["split"] == earlier) & (df["terminal_arrival_available_utc"] >= starts[later])
            df.loc[late, "purged"] = True
    summary = (df.groupby("split", sort=False)
               .agg(visits=("visit_id", "size"), purged=("purged", "sum"),
                    first_prediction_utc=("prediction_time_utc", "min"),
                    last_prediction_utc=("prediction_time_utc", "max"),
                    last_label_available_utc=("terminal_arrival_available_utc", "max")).reset_index())
    return df, summary


def expanding_folds(df: pd.DataFrame, n_folds: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """Rolling-origin folds over a time-ordered frame: train on the past, validate on the next block.

    Training rows whose label matured after the validation block began are dropped.
    """
    df = df.reset_index(drop=True)
    n = len(df)
    block = n // (n_folds + 1)
    folds = []
    for k in range(1, n_folds + 1):
        val_idx = np.arange(k * block, n if k == n_folds else (k + 1) * block)
        val_start = df.loc[val_idx[0], "prediction_time_utc"]
        tr = np.arange(0, k * block)
        tr = tr[(df.loc[tr, "terminal_arrival_available_utc"] < val_start).to_numpy()]
        folds.append((tr, val_idx))
    return folds
