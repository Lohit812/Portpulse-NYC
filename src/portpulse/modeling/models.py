"""Models A-E for pre-terminal elapsed time (hours)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class GlobalMedian(BaseEstimator, RegressorMixin):
    """Model A: the training-set median."""

    def fit(self, X: pd.DataFrame, y) -> GlobalMedian:
        self.median_ = float(np.median(y))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.full(len(X), self.median_)


class GroupedMedian(BaseEstimator, RegressorMixin):
    """Model B: training-set median per group, global median for unseen groups."""

    def __init__(self, group_col: str = "size_group") -> None:
        self.group_col = group_col

    def fit(self, X: pd.DataFrame, y) -> GroupedMedian:
        y = pd.Series(np.asarray(y), index=X.index)
        self.global_ = float(y.median())
        self.medians_ = y.groupby(X[self.group_col].astype(str)).median().to_dict()
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return X[self.group_col].astype(str).map(self.medians_).fillna(self.global_).to_numpy(float)


def size_group(teu: pd.Series) -> pd.Series:
    """Vessel-size group from nominal capacity (bins fixed a priori, not tuned)."""
    return pd.cut(teu, [-np.inf, 5000, 10000, np.inf], labels=["under_5000_teu", "5000_to_9999_teu", "10000_teu_plus"]
                  ).astype(str).replace("nan", "unknown_size")


def _prep(numeric: list[str], categorical: list[str], scale: bool) -> ColumnTransformer:
    num_steps = [("impute", SimpleImputer(strategy="median"))]
    if scale:
        num_steps.append(("scale", StandardScaler()))
    parts = [("num", Pipeline(num_steps), numeric)]
    if categorical:
        parts.append(("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), categorical))
    return ColumnTransformer(parts, verbose_feature_names_out=False)


def _log_target(regressor) -> TransformedTargetRegressor:
    # log1p target: the outcome is non-negative and strongly right-skewed. Predictions are
    # back-transformed and always scored in hours. A log-target model estimates something
    # close to a conditional median, which suits MAE better than RMSE.
    return TransformedTargetRegressor(regressor=regressor, func=np.log1p, inverse_func=np.expm1)


def ridge(numeric: list[str], categorical: list[str], alpha: float = 1.0):
    return _log_target(Pipeline([("prep", _prep(numeric, categorical, True)), ("model", Ridge(alpha=alpha))]))


def hist_gb(numeric: list[str], categorical: list[str], seed: int):
    return _log_target(Pipeline([("prep", _prep(numeric, categorical, False)),
                                 ("model", HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05,
                                                                         max_leaf_nodes=8, min_samples_leaf=10,
                                                                         random_state=seed))]))


def lightgbm(numeric: list[str], categorical: list[str], seed: int, **params):
    base = dict(objective="regression", n_estimators=300, learning_rate=0.05, num_leaves=8,
                min_child_samples=10, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                reg_lambda=1.0, random_state=seed, n_jobs=1, deterministic=True, force_row_wise=True,
                verbose=-1)
    base.update(params)
    prep = _prep(numeric, categorical, False).set_output(transform="pandas")
    return _log_target(Pipeline([("prep", prep), ("model", LGBMRegressor(**base))]))


def sample_lgbm_params(rng: np.random.Generator) -> dict:
    """One draw from the bounded search space (small trees: a few hundred training rows)."""
    return {
        "num_leaves": int(rng.choice([4, 6, 8, 12, 16])),
        "learning_rate": float(np.round(10 ** rng.uniform(-1.8, -1.0), 4)),
        "n_estimators": int(rng.choice([100, 200, 300, 500])),
        "min_child_samples": int(rng.choice([5, 10, 20, 30])),
        "subsample": float(rng.choice([0.7, 0.85, 1.0])),
        "colsample_bytree": float(rng.choice([0.6, 0.8, 1.0])),
        "reg_lambda": float(rng.choice([0.0, 1.0, 5.0])),
    }
