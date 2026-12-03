"""The single frozen holdout run (evaluation protocol, section 8).

It refuses to start unless the specification was frozen and committed, the data
still match their recorded fingerprints and no result exists yet. Nothing is
tuned or selected here.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from . import config, modelling
from .http import sha256_bytes

FINGERPRINTED = (
    "data/processed/transfers.csv",
    "configs/evaluation.toml",
    "configs/sources.toml",
    "configs/announcement_review.csv",
    "configs/source_manifest.json",
    "configs/wikipedia_revisions.json",
    "configs/player_revisions.json",
)
COMMITTED = ("src", "scripts", "configs", "docs/evaluation_protocol.md")
FROZEN = config.CONFIGS / "frozen_model.json"
RESULT = config.REPORTS / "final_results.json"


class FinalRunRefused(RuntimeError):
    pass


def fingerprints(root: Path = config.ROOT) -> dict[str, str]:
    """SHA-256 of every input; line endings are normalised so checkouts agree."""
    return {
        name: sha256_bytes((root / name).read_bytes().replace(b"\r\n", b"\n"))
        for name in FINGERPRINTED
    }


def git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=config.ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def check(frozen: dict | None, current: dict, uncommitted: str, result_exists: bool) -> None:
    """Raise unless every precondition of the protocol holds."""
    if result_exists:
        raise FinalRunRefused("the holdout has already been evaluated; it is run once")
    if frozen is None:
        raise FinalRunRefused("no frozen specification; run the selection stage first")
    changed = sorted(k for k, v in current.items() if frozen["fingerprints"].get(k) != v)
    if changed:
        raise FinalRunRefused(f"inputs differ from the frozen fingerprints: {changed}")
    if uncommitted:
        raise FinalRunRefused(f"commit these before the final run:\n{uncommitted}")


def _intervals(
    actual: np.ndarray, predicted: np.ndarray, residuals: np.ndarray, levels: list[float]
) -> list[dict]:
    out = []
    for level in levels:
        q = modelling.conformal_quantile(residuals, level)
        out.append(
            {
                "level": level,
                "log_half_width": q,
                "fee_factor": float(np.exp(q)),
                "coverage": float(np.mean(np.abs(predicted - actual) <= q)),
                "below_lower": float(np.mean(actual < predicted - q)),
                "above_upper": float(np.mean(actual > predicted + q)),
                "median_width_eur": float(np.median(np.exp(predicted + q) - np.exp(predicted - q))),
            }
        )
    return out


def evaluate(deals: pd.DataFrame, frozen: dict, settings: dict) -> tuple[dict, pd.DataFrame]:
    """Refit the frozen models on 2015–2022, calibrate on 2023, score 2024–2025."""
    primary = modelling.primary_cohort(deals)
    splits = settings["splits"]
    fitting = modelling.split(primary, splits["train"] + splits["validation"])
    calibration = modelling.split(primary, splits["calibration"])
    test = modelling.split(primary, splits["holdout"])
    wider_only = modelling.split(
        deals[deals["sensitivity_reason"].isna() & deals["exclusion_reason"].notna()],
        splits["holdout"],
    )
    actual = modelling.target(test)
    # Calibration rows only set interval widths, so they do not make a player "seen".
    seen = set(fitting["player_id"])
    unseen = ~test["player_id"].isin(seen).to_numpy()
    levels = settings["intervals"]["levels"]

    models, predictions, results = {}, {}, {}
    for family, variant in modelling.candidates():
        name = modelling.key(family, variant)
        params = frozen["params"][name]
        fitted = modelling.fit(family, params, fitting, settings, variant)
        residuals = modelling.target(calibration) - modelling.predict(fitted, calibration, settings)
        predicted = fitted.raw_predict(test)
        models[name], predictions[name] = (fitted, residuals), predicted
        results[name] = modelling.metrics(actual, predicted) | {
            "params": params,
            "intervals": _intervals(actual, predicted, residuals, levels),
            "unseen_players": modelling.metrics(actual[unseen], predicted[unseen])
            if unseen.any()
            else None,
            "seen_players": modelling.metrics(actual[~unseen], predicted[~unseen])
            if (~unseen).any()
            else None,
        }

    selected = {v: modelling.key(f, v) for v, f in frozen["selected"].items()}
    primary_name = selected[frozen["primary_variant"]]
    references = (
        modelling.MEDIAN,
        *(modelling.key(modelling.CONDITIONED, v) for v in modelling.VARIANTS),
        selected[modelling.PLAYER_ORIGIN],
    )
    spec = settings["reporting"]
    summary = {
        "counts": {
            "fitting": int(len(fitting)),
            "calibration": int(len(calibration)),
            "holdout": int(len(test)),
            "holdout_players": int(test["player_id"].nunique()),
            "holdout_unseen_player_rows": int(unseen.sum()),
            "holdout_wider_only": int(len(wider_only)),
        },
        "selected": selected,
        "primary": primary_name,
        "results": results,
        "bootstrap": modelling.bootstrap(
            test, predictions, spec["bootstrap_resamples"], settings["seed"], references
        ),
        "subgroups": {},
        "coverage_by_group": {},
        "importance": {},
        "wider_cohort_only": {},
    }

    frame = test[
        ["transfer_id", "player_name", "from_name", "to_name", "window_year", "fee_eur"]
    ].copy()
    for variant, name in selected.items():
        fitted, residuals = models[name]
        predicted = predictions[name]
        summary["subgroups"][name] = modelling.subgroup_table(
            test, predicted, seen, spec["min_subgroup_n"]
        )
        summary["coverage_by_group"][name] = coverage_by_group(
            test, predicted, residuals, levels, spec["min_subgroup_n"]
        )
        summary["importance"][name] = modelling.importance(fitted, test, settings["seed"])
        if len(wider_only):
            summary["wider_cohort_only"][name] = modelling.metrics(
                modelling.target(wider_only), fitted.raw_predict(wider_only)
            )
        frame[f"expected_eur | {variant}"] = np.exp(predicted)
        for level in levels:
            q = modelling.conformal_quantile(residuals, level)
            percent = round(level * 100)
            frame[f"low{percent} | {variant}"] = np.exp(predicted - q)
            frame[f"high{percent} | {variant}"] = np.exp(predicted + q)
    return summary, frame


def coverage_by_group(
    test: pd.DataFrame,
    predicted: np.ndarray,
    residuals: np.ndarray,
    levels: list[float],
    min_n: int,
) -> list[dict]:
    actual = modelling.target(test)
    bands = pd.cut(
        test["fee_eur"], modelling.FEE_EDGES, right=False, labels=modelling.FEE_LABELS
    ).astype(str)
    out = []
    seasons = test["window_year"].astype(str)
    for group, labels in (("season", seasons), ("reported fee band", bands)):
        for value in sorted(labels.unique()):
            mask = (labels == value).to_numpy()
            if mask.sum() < min_n:
                continue
            for item in _intervals(actual[mask], predicted[mask], residuals, levels):
                out.append(
                    {
                        "group": group,
                        "value": value,
                        "n": int(mask.sum()),
                        "level": item["level"],
                        "coverage": item["coverage"],
                    }
                )
    return out


def run() -> dict:
    """Check the preconditions, evaluate once and write the results."""
    settings = modelling.load_settings()
    frozen = json.loads(FROZEN.read_text(encoding="utf-8")) if FROZEN.exists() else None
    check(
        frozen,
        fingerprints(),
        git("status", "--porcelain", "--", *COMMITTED),
        RESULT.exists(),
    )
    commit = git("rev-parse", "HEAD")
    deals = pd.read_csv(config.PROCESSED / "transfers.csv")
    summary, predictions = evaluate(deals, frozen, settings)
    summary = {
        "code_commit": commit,
        "fingerprints": frozen["fingerprints"],
        "splits": settings["splits"],
    } | summary
    config.REPORTS.mkdir(exist_ok=True)
    RESULT.write_text(
        json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    predictions.to_csv(config.PROCESSED / "holdout_predictions.csv", index=False)
    return summary
