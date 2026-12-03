"""Render the holdout report from the saved results. It fits and scores nothing.

Only aggregates are written, under the rule in :mod:`transfer_value.disclosure`.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config, disclosure, final, modelling
from .quality import table

OUTPUT = config.REPORTS / "final_evaluation.md"
MILLION = 1e6


def metric_rows(result: dict) -> pd.DataFrame:
    rows = []
    for name, m in result["results"].items():
        boot = result["bootstrap"][name]
        low, high = boot["log_mae_ci"]
        rows.append(
            {
                "model": name,
                "log MAE": f"{m['log_mae']:.3f}",
                "95% CI": f"{low:.3f} to {high:.3f}",
                "log RMSE": f"{m['log_rmse']:.3f}",
                "log R²": f"{m['log_r2']:.2f}",
                "MAE EUR m": f"{m['mae_eur'] / MILLION:.2f}",
                "median AE EUR m": f"{m['median_ae_eur'] / MILLION:.2f}",
                "RMSE EUR m": f"{m['rmse_eur'] / MILLION:.2f}",
                "mean error EUR m": f"{m['mean_signed_error_eur'] / MILLION:+.2f}",
                "mean log error": f"{m['mean_log_error']:+.2f}",
                "median expected ÷ reported": f"{m['median_ratio']:.2f}",
            }
        )
    return pd.DataFrame(rows)


def difference_rows(result: dict) -> pd.DataFrame:
    """Log MAE of each model minus each reference; negative is better."""
    rows = []
    for name in result["selected"].values():
        boot = result["bootstrap"][name]
        for other, (low, high) in boot["difference_ci"].items():
            point = result["results"][name]["log_mae"] - result["results"][other]["log_mae"]
            rows.append(
                {
                    "model": name,
                    "compared with": other,
                    "difference": f"{point:+.3f}",
                    "95% CI": f"{low:+.3f} to {high:+.3f}",
                }
            )
    return pd.DataFrame(rows)


def seen_rows(result: dict) -> pd.DataFrame:
    rows = []
    for name, m in result["results"].items():
        row = {"model": name}
        for label, group in (("unseen", m["unseen_players"]), ("seen", m["seen_players"])):
            row[f"{label} n"] = group["n"] if group else 0
            row[f"{label} log MAE"] = f"{group['log_mae']:.3f}" if group else "–"
        rows.append(row)
    return pd.DataFrame(rows)


def _share(value: float | None, places: int = 1) -> str:
    """A share, or a dash where disclosure control removed it."""
    return "–" if value is None else f"{value:.{places}%}"


def interval_rows(result: dict) -> pd.DataFrame:
    rows = []
    for name in result["selected"].values():
        for item in result["results"][name]["intervals"]:
            rows.append(
                {
                    "model": name,
                    "nominal": f"{item['level']:.0%}",
                    "holdout coverage": f"{item['coverage']:.1%}",
                    "reported below": _share(item["below_lower"]),
                    "reported above": _share(item["above_upper"]),
                    "expectation × or ÷": f"{item['fee_factor']:.2f}",
                    "median width EUR m": f"{item['median_width_eur'] / MILLION:.1f}",
                }
            )
    return pd.DataFrame(rows)


def subgroup_rows(result: dict, name: str) -> pd.DataFrame:
    rows, small = [], 0
    for item in result["subgroups"][name]:
        if "log_mae" not in item:
            small += 1
            continue
        rows.append(
            {
                "group": item["group"],
                "value": item["value"],
                "n": item["n"],
                "log MAE": f"{item['log_mae']:.2f}",
                "mean log error": f"{item['mean_log_error']:+.2f}",
                "median expected ÷ reported": f"{item['median_ratio']:.2f}",
                "median AE EUR m": f"{item['median_ae_eur'] / MILLION:.1f}",
            }
        )
    small = result.get("hidden_groups", {}).get(name, small)
    rows.append({"group": f"{small} groups below the minimum size", "value": "not shown"})
    return pd.DataFrame(rows).fillna("–")


def outside_rows(predictions: pd.DataFrame, result: dict) -> pd.DataFrame:
    """How many held-out fees fall outside the intervals, by direction.

    Where either direction holds only a few deals, both are left out: the number
    inside is still given.
    """
    rows = []
    fee = predictions["fee_eur"]
    for variant in result["selected"]:
        for percent in (80, 90):
            low = predictions[f"low{percent} | {variant}"]
            high = predictions[f"high{percent} | {variant}"]
            above, below = int((fee > high).sum()), int((fee < low).sum())
            hide = disclosure.small(above) or disclosure.small(below)
            rows.append(
                {
                    "variant": variant,
                    "interval": f"{percent}%",
                    "inside": int(fee.between(low, high).sum()),
                    "reported above model expectation": None if hide else above,
                    "reported below model expectation": None if hide else below,
                }
            )
    return pd.DataFrame(rows, dtype=object)


def closeness(predictions: pd.DataFrame, variant: str) -> dict[str, float]:
    ratio = np.abs(np.log(predictions["fee_eur"] / predictions[f"expected_eur | {variant}"]))
    return {f"×{factor}": float((ratio <= np.log(factor)).mean()) for factor in (1.25, 1.5, 2, 3)}


def split_profile(deals: pd.DataFrame, splits: dict) -> pd.DataFrame:
    """What differs between the periods: size, fee level and league mix."""
    primary = modelling.primary_cohort(deals)
    rows = []
    for name, years in splits.items():
        part = modelling.split(primary, years)
        fee = part["fee_eur"]

        def share(mask: pd.Series) -> str:
            return "–" if disclosure.small(int(mask.sum())) else f"{mask.mean():.0%}"

        rows.append(
            {
                "split": name,
                "windows": f"{min(years)}–{max(years)}" if len(years) > 1 else str(years[0]),
                "rows": len(part),
                "players": part["player_id"].nunique(),
                "median fee EUR m": f"{fee.median() / MILLION:.1f}",
                "under EUR 1m": share(fee < MILLION),
                "to England": share(part["dest_country"] == "England"),
                "to Spain": share(part["dest_country"] == "Spain"),
                "to Italy": share(part["dest_country"] == "Italy"),
            }
        )
    return pd.DataFrame(rows)


def render(result: dict, selection: dict, predictions: pd.DataFrame, deals: pd.DataFrame) -> str:
    counts = result["counts"]
    primary = result["primary"]
    variant = primary.split(" | ")[1]
    validation = selection["validation"]
    out = [
        "# Final model evaluation",
        "",
        "Generated by `python scripts/report.py` from `final_results.json`. The models",
        "scored the holdout (summer windows 2024 and 2025) **once**, from code commit",
        f"`{result['code_commit'][:7]}`, under the",
        "[evaluation protocol](../docs/evaluation_protocol.md). Input fingerprints are",
        "in `configs/frozen_model.json`. Nothing was tuned or selected afterwards.",
        "",
        "**The holdout was not blind.** While the data was built and checked, before",
        "any model was fitted, the assistant doing the work saw some raw fees from",
        "2024 and 2025 (parser examples, the extraction audit, the review of announced",
        "moves). No holdout statistic was computed and no rule depends on an amount,",
        "but this is weaker than a test on data nobody had seen.",
        "",
        "Target: the natural log of the **reported headline fee** in nominal euros of a",
        "disclosed, paid, permanent summer transfer.",
        "",
        "## 1. Splits",
        "",
        table(split_profile(deals, result["splits"])),
        "",
        f"Refit on {counts['fitting']} rows (train and validation), interval quantiles from",
        f"{counts['calibration']}, scored on {counts['holdout']} rows of "
        f"{counts['holdout_players']} players, {counts['holdout_unseen_player_rows']} of them",
        "rows of players not in the fitting data.",
        "",
        "**The periods differ.** Fees are higher and the league mix is different in the",
        "later splits, largely because which national lists publish fees changes by",
        "year (`figures/disclosure_by_list.png`).",
        "",
        "## 2. Models and baselines",
        "",
        f"Primary model, chosen on 2022 before this run: **{primary}**.",
        "",
        table(metric_rows(result)),
        "",
        "Log R² is the share of variation in the **logarithm** of reported fees that",
        "the expectation accounts for. It is not accuracy in euros: see the euro",
        "columns for that.",
        "",
        f"The primary model's log MAE was {validation[primary]['log_mae']:.3f} on validation",
        f"and {result['results'][primary]['log_mae']:.3f} on the holdout. A log error is a",
        "ratio: these shares of held-out fees lie within a factor of the expectation.",
        "",
        table(
            pd.DataFrame(
                [{k: f"{v:.0%}" for k, v in closeness(predictions, variant).items()}]
            )
        ),
        "",
        "![Model comparison](figures/model_comparison.png)",
        "",
        "## 3. Differences from the references",
        "",
        "Log MAE minus the reference's; negative favours the model. Intervals resample",
        "whole players. They do not cover uncertainty from data collection, disclosure",
        "or a different future period.",
        "",
        table(difference_rows(result)),
        "",
        "## 4. Seen and unseen players",
        "",
        table(seen_rows(result)),
        "",
        "## 5. Prediction intervals",
        "",
        "Split-conformal intervals, quantiles from 2023.",
        "",
        table(interval_rows(result)),
        "",
        table(outside_rows(predictions, result).fillna("–")),
        "",
        "A dash means the figure is withheld because it, or what it would reveal,",
        "concerns fewer than five deals.",
        "",
        "![Coverage](figures/holdout_coverage.png)",
    ]
    out += ["", "## 6. Errors by group"]
    for name in result["selected"].values():
        out += ["", f"### {name}", "", table(subgroup_rows(result, name))]
    coverage = pd.DataFrame(result["coverage_by_group"][primary])
    coverage["coverage"] = [_share(None if pd.isna(v) else v, 0) for v in coverage["coverage"]]
    coverage["level"] = coverage["level"].map(lambda v: f"{v:.0%}")
    out += [
        "",
        "A positive mean log error means the model expected more than was reported.",
        "Grouping by reported fee conditions on the outcome, so the pattern across fee",
        "bands is partly what any model with error produces.",
        "",
        "![Fee bands](figures/holdout_by_fee_band.png)",
        "",
        f"## 7. Coverage by group: {primary}",
        "",
        table(coverage),
        "",
        "## 8. Wider cohort",
        "",
        f"{counts['holdout_wider_only']} holdout rows are in the wider sensitivity cohort"
        " only (add-on fixed parts, uncited rows),",
        "so the pre-registered scoring of those rows has nothing to report."
        if counts["holdout_wider_only"] == 0
        else "and their metrics are in `final_results.json`.",
        "",
        "Interpretation, importances and limitations are in",
        "[explainability_and_errors.md](explainability_and_errors.md).",
    ]
    return "\n".join(out) + "\n"


def run() -> None:
    result = disclosure.public_results(json.loads(final.RESULT.read_text(encoding="utf-8")))
    selection = json.loads((config.REPORTS / "model_selection.json").read_text(encoding="utf-8"))
    predictions = pd.read_csv(config.PROCESSED / "holdout_predictions.csv")
    deals = pd.read_csv(config.PROCESSED / "transfers.csv")
    OUTPUT.write_text(
        render(result, selection, predictions, deals), encoding="utf-8", newline="\n"
    )
