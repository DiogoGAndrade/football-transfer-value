"""Baselines, selection, metrics and intervals, as set by the evaluation protocol.

The final holdout is removed at load time. Nothing in this module can score it:
the single frozen run lives in :mod:`transfer_value.final`.
"""

from __future__ import annotations

import itertools
import tomllib

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from . import config
from .features import CATEGORICAL, model_matrix

MEDIAN, CONDITIONED = "historical_median", "conditioned_median"
RIDGE, BOOSTING = "ridge", "hist_gradient_boosting"
LEARNED = (RIDGE, BOOSTING)
# Variant name -> whether destination information is available.
PLAYER_ORIGIN, WITH_DESTINATION = "player_and_origin", "known_destination"
VARIANTS = {PLAYER_ORIGIN: False, WITH_DESTINATION: True}

AGE_EDGES = [0, 22, 26, 30, 99]
AGE_LABELS = ["<22", "22–25", "26–29", "30+"]
FEE_EDGES = [0, 1e6, 5e6, 15e6, 40e6, np.inf]
FEE_LABELS = ["<€1m", "€1–5m", "€5–15m", "€15–40m", "€40m+"]


class HoldoutLocked(RuntimeError):
    pass


def load_settings() -> dict:
    return tomllib.loads((config.CONFIGS / "evaluation.toml").read_text(encoding="utf-8"))


def key(family: str, variant: str | None = None) -> str:
    return family if family == MEDIAN or variant is None else f"{family} | {variant}"


def candidates() -> list[tuple[str, str]]:
    """Every pre-registered model as ``(family, variant)``. There are no others."""
    out = [(MEDIAN, PLAYER_ORIGIN)]
    for variant in VARIANTS:
        out += [(family, variant) for family in (CONDITIONED, *LEARNED)]
    return out


def primary_cohort(deals: pd.DataFrame) -> pd.DataFrame:
    return deals[deals["exclusion_reason"].isna()]


def split(frame: pd.DataFrame, years: list[int]) -> pd.DataFrame:
    return (
        frame[frame["window_year"].isin(years)].sort_values("transfer_id").reset_index(drop=True)
    )


def development_splits(deals: pd.DataFrame, settings: dict) -> dict[str, pd.DataFrame]:
    """Primary-cohort deals for train, validation and calibration only."""
    usable = primary_cohort(deals)
    names = ("train", "validation", "calibration")
    return {name: split(usable, settings["splits"][name]) for name in names}


def assert_not_holdout(frame: pd.DataFrame, settings: dict) -> None:
    if frame["window_year"].isin(settings["splits"]["holdout"]).any():
        raise HoldoutLocked("holdout windows are only scored by the frozen final run")


def target(frame: pd.DataFrame) -> np.ndarray:
    return np.log(frame["fee_eur"].to_numpy(dtype=float))


class ConditionedMedian(RegressorMixin, BaseEstimator):
    """Training median for the age band, position and club country.

    Groups smaller than ``min_group_size`` fall back to a coarser group:
    age and position, then age alone, then the overall median.
    """

    def __init__(self, league: str = "origin_country", min_group_size: int = 10):
        self.league = league
        self.min_group_size = min_group_size

    @property
    def levels(self) -> list[list[str]]:
        return [
            ["age_band", "position_group", self.league],
            ["age_band", "position_group"],
            ["age_band"],
        ]

    @staticmethod
    def _prepare(matrix: pd.DataFrame) -> pd.DataFrame:
        bands = pd.cut(matrix["age"], AGE_EDGES, right=False, labels=AGE_LABELS)
        return matrix.assign(age_band=bands.astype(str))

    def fit(self, matrix: pd.DataFrame, values: np.ndarray) -> ConditionedMedian:
        data = self._prepare(matrix).assign(y=values)
        self.overall_ = float(np.median(values))
        self.tables_ = []
        for columns in self.levels:
            grouped = data.groupby(columns)["y"].agg(["median", "size"])
            kept = grouped[grouped["size"] >= self.min_group_size]["median"]
            self.tables_.append(
                {k if isinstance(k, tuple) else (k,): v for k, v in kept.to_dict().items()}
            )
        return self

    def predict(self, matrix: pd.DataFrame) -> np.ndarray:
        data = self._prepare(matrix)
        out = np.full(len(data), np.nan)
        for columns, table in zip(self.levels, self.tables_, strict=True):
            keys = zip(*(data[c] for c in columns), strict=True)
            found = np.array([table.get(k, np.nan) for k in keys])
            out = np.where(np.isnan(out), found, out)
        return np.where(np.isnan(out), self.overall_, out)


def make_model(family: str, columns: list[str], params: dict, seed: int) -> Pipeline:
    categorical = [c for c in CATEGORICAL if c in columns]
    numeric = [c for c in columns if c not in CATEGORICAL]
    if family == MEDIAN:
        return Pipeline([("model", DummyRegressor(strategy="median"))])
    if family == CONDITIONED:
        league = "dest_country" if "dest_country" in columns else "origin_country"
        return ConditionedMedian(league, params["min_group_size"])
    encoder = OneHotEncoder(
        min_frequency=10, handle_unknown="infrequent_if_exist", sparse_output=False
    )
    if family == RIDGE:
        numbers = Pipeline(
            [
                ("impute", SimpleImputer(strategy="median", add_indicator=True)),
                ("scale", StandardScaler()),
            ]
        )
        model = Ridge(**params)
    elif family == BOOSTING:
        numbers = "passthrough"
        model = HistGradientBoostingRegressor(early_stopping=False, random_state=seed, **params)
    else:
        raise ValueError(family)
    prepare = ColumnTransformer([("num", numbers, numeric), ("cat", encoder, categorical)])
    return Pipeline([("prepare", prepare), ("model", model)])


class Fitted:
    """A fitted model that remembers which inputs it was given."""

    def __init__(self, model, career: bool, destination: bool):
        self.model, self.career, self.destination = model, career, destination

    def matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        return model_matrix(frame, self.career, self.destination)

    def raw_predict(self, frame: pd.DataFrame) -> np.ndarray:
        """No holdout guard: only :mod:`transfer_value.final` may call this."""
        return self.model.predict(self.matrix(frame))


def fit(
    family: str,
    params: dict,
    train: pd.DataFrame,
    settings: dict,
    variant: str = WITH_DESTINATION,
    career: bool = True,
) -> Fitted:
    assert_not_holdout(train, settings)
    destination = VARIANTS[variant]
    matrix = model_matrix(train, career, destination)
    model = make_model(family, list(matrix.columns), params, settings["seed"])
    model.fit(matrix, target(train))
    return Fitted(model, career, destination)


def predict(fitted: Fitted, frame: pd.DataFrame, settings: dict) -> np.ndarray:
    assert_not_holdout(frame, settings)
    return fitted.raw_predict(frame)


def metrics(actual_log: np.ndarray, predicted_log: np.ndarray) -> dict:
    error = predicted_log - actual_log
    actual, predicted = np.exp(actual_log), np.exp(predicted_log)
    spread = float(np.sum((actual_log - actual_log.mean()) ** 2))
    return {
        "n": int(len(error)),
        "log_mae": float(np.mean(np.abs(error))),
        "log_rmse": float(np.sqrt(np.mean(error**2))),
        "log_median_ae": float(np.median(np.abs(error))),
        "log_r2": float(1 - np.sum(error**2) / spread) if spread > 0 else float("nan"),
        "mae_eur": float(np.mean(np.abs(predicted - actual))),
        "median_ae_eur": float(np.median(np.abs(predicted - actual))),
        "rmse_eur": float(np.sqrt(np.mean((predicted - actual) ** 2))),
        "mean_signed_error_eur": float(np.mean(predicted - actual)),
        "mean_log_error": float(np.mean(error)),
        "median_ratio": float(np.median(predicted / actual)),
    }


def parameter_grid(spec: dict) -> list[dict]:
    keys = list(spec)
    return [dict(zip(keys, values, strict=True)) for values in itertools.product(*spec.values())]


def tune(family: str, variant: str, splits: dict, settings: dict) -> tuple[dict, float]:
    """Grid search scored by validation log MAE; fitting uses train only."""
    if family == MEDIAN:
        grid = [{}]
    elif family == CONDITIONED:
        grid = [{"min_group_size": settings["baseline"]["min_group_size"]}]
    else:
        grid = parameter_grid(settings["grid"][family])
    best: tuple[dict, float] | None = None
    for params in grid:
        fitted = fit(family, params, splits["train"], settings, variant)
        predicted = predict(fitted, splits["validation"], settings)
        score = metrics(target(splits["validation"]), predicted)["log_mae"]
        if best is None or score < best[1] - 1e-12:
            best = (params, score)
    return best


def select(scores: dict[str, float], margin: float) -> str:
    """Lowest validation error; ridge wins if it is within ``margin``."""
    best = min(scores, key=scores.get)
    if best != RIDGE and RIDGE in scores and scores[RIDGE] - scores[best] <= margin:
        return RIDGE
    return best


def primary_variant(selected_scores: dict[str, float], margin: float) -> str:
    """Destination information must earn at least ``margin`` to be primary."""
    gain = selected_scores[PLAYER_ORIGIN] - selected_scores[WITH_DESTINATION]
    return WITH_DESTINATION if gain >= margin else PLAYER_ORIGIN


def bootstrap(
    frame: pd.DataFrame,
    predictions: dict[str, np.ndarray],
    resamples: int,
    seed: int,
    references: tuple[str, ...] = (MEDIAN,),
) -> dict:
    """95% intervals for log MAE and its differences, resampling whole players."""
    actual = target(frame)
    groups = list(frame.groupby("player_id").indices.values())
    rng = np.random.default_rng(seed)
    draws = {name: np.empty(resamples) for name in predictions}
    errors = {name: np.abs(p - actual) for name, p in predictions.items()}
    for i in range(resamples):
        picked = rng.integers(0, len(groups), len(groups))
        index = np.concatenate([groups[j] for j in picked])
        for name in predictions:
            draws[name][i] = errors[name][index].mean()

    def interval(values: np.ndarray) -> list[float]:
        return [float(v) for v in np.percentile(values, [2.5, 97.5])]

    out = {}
    for name in predictions:
        out[name] = {"log_mae_ci": interval(draws[name]), "difference_ci": {}}
        for other in references:
            if other != name and other in predictions:
                out[name]["difference_ci"][other] = interval(draws[name] - draws[other])
    return out


def subgroup_table(
    frame: pd.DataFrame, predicted: np.ndarray, seen_players: set, min_n: int
) -> list[dict]:
    actual = target(frame)
    tercile = pd.qcut(
        pd.Series(predicted).rank(method="first"), 3, labels=["low", "middle", "high"]
    ).astype(str)

    def column(name: str) -> pd.Series:
        values = frame.get(name, pd.Series(None, index=frame.index, dtype=object))
        return values.astype(object).where(values.notna(), "missing").astype(str)

    groups = {
        "reported fee band": pd.cut(
            frame["fee_eur"], FEE_EDGES, right=False, labels=FEE_LABELS
        ).astype(str),
        "model-expectation tercile": tercile,
        "season": column("window_year"),
        "position": column("position_group"),
        "age band": pd.cut(
            frame["age_at_reference"], AGE_EDGES, right=False, labels=AGE_LABELS
        ).astype(str),
        "origin country": column("origin_country"),
        "destination country": column("dest_country"),
        "origin big five": column("origin_big5"),
        "destination big five": column("dest_big5"),
        "player seen in fitting data": frame["player_id"].isin(seen_players).astype(str),
        "career history": column("history_status"),
        "article links destination": column("destination_linked_in_article"),
        "option loan at the buyer": column("announcement_status")
        .eq("option_loan_at_buyer")
        .astype(str),
    }
    out = []
    for name, labels in groups.items():
        labels = labels.reset_index(drop=True)
        for value in sorted(labels.unique()):
            mask = (labels == value).to_numpy()
            row = {"group": name, "value": value, "n": int(mask.sum())}
            if mask.sum() >= min_n:
                m = metrics(actual[mask], predicted[mask])
                row |= {
                    k: m[k] for k in ("log_mae", "mean_log_error", "median_ratio", "median_ae_eur")
                }
            out.append(row)
    return out


def conformal_quantile(residuals: np.ndarray, level: float) -> float:
    """Finite-sample split-conformal quantile of absolute residuals."""
    ordered = np.sort(np.abs(residuals))
    rank = int(np.ceil((len(ordered) + 1) * level))
    if rank > len(ordered):
        return float("inf")
    return float(ordered[rank - 1])


def interval_report(
    family: str, params: dict, splits: dict, settings: dict, variant: str = WITH_DESTINATION
) -> dict:
    spec = settings["intervals"]
    model = fit(family, params, splits["train"], settings, variant)
    residuals = target(splits["calibration"]) - predict(model, splits["calibration"], settings)
    out = {"calibration_n": int(len(residuals)), "calibration": [], "rehearsal": []}
    for level in spec["levels"]:
        q = conformal_quantile(residuals, level)
        out["calibration"].append(
            {"level": level, "log_half_width": q, "fee_factor": float(np.exp(q))}
        )

    development = splits["train"]
    parts = {
        name: development[development["window_year"].isin(spec[f"rehearsal_{name}"])]
        for name in ("train", "calibration", "test")
    }
    model = fit(family, params, parts["train"], settings, variant)
    cal = target(parts["calibration"]) - predict(model, parts["calibration"], settings)
    test = target(parts["test"]) - predict(model, parts["test"], settings)
    for level in spec["levels"]:
        q = conformal_quantile(cal, level)
        out["rehearsal"].append(
            {
                "level": level,
                "test_n": int(len(test)),
                "coverage": float(np.mean(np.abs(test) <= q)),
                "fee_factor": float(np.exp(q)),
            }
        )
    return out


def diagnostics(
    tuned: dict, splits: dict, wider_train: pd.DataFrame, settings: dict, variant: str
) -> list[dict]:
    """Sensitivity runs that never drive model selection."""
    train, validation = splits["train"], splits["validation"]
    linked = (
        train.get("destination_linked_in_article", pd.Series(False, index=train.index))
        .astype(str)
        .eq("True")
    )
    runs = {
        "all inputs, primary cohort": (train, True),
        "without career features": (train, False),
        "train on wider cohort (add-on fixed parts, uncited)": (wider_train, True),
        "train without articles that link the destination": (train[~linked], True),
    }
    out = []
    for label, (subset, career) in runs.items():
        for family in LEARNED:
            params = tuned[key(family, variant)]
            subset = subset.reset_index(drop=True)
            model = fit(family, params, subset, settings, variant, career)
            m = metrics(target(validation), predict(model, validation, settings))
            out.append(
                {
                    "run": label,
                    "model": family,
                    "train_n": int(len(subset)),
                    "log_mae": m["log_mae"],
                    "mean_log_error": m["mean_log_error"],
                }
            )
    return out


def rolling_origin(tuned: dict, splits: dict, settings: dict, years=(2019, 2020, 2021)) -> list:
    out = []
    train = splits["train"]
    for year in years:
        past = train[train["window_year"] < year]
        future = train[train["window_year"] == year]
        for family, variant in candidates():
            name = key(family, variant)
            model = fit(family, tuned[name], past, settings, variant)
            m = metrics(target(future), predict(model, future, settings))
            out.append(
                {
                    "test_window": year,
                    "model": name,
                    "n": m["n"],
                    "log_mae": m["log_mae"],
                    "mean_log_error": m["mean_log_error"],
                }
            )
    return out


def importance(fitted: Fitted, frame: pd.DataFrame, seed: int) -> list[dict]:
    """Permutation importance: what the fitted model relies on, not causation."""
    matrix = fitted.matrix(frame)
    result = permutation_importance(
        fitted.model,
        matrix,
        target(frame),
        scoring="neg_mean_absolute_error",
        n_repeats=20,
        random_state=seed,
    )
    order = np.argsort(result.importances_mean)[::-1]
    return [
        {
            "feature": matrix.columns[i],
            "log_mae_increase": float(result.importances_mean[i]),
            "std": float(result.importances_std[i]),
        }
        for i in order
    ]
