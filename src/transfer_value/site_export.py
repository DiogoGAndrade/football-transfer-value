"""Aggregate numbers for the static site. It fits, scores and selects nothing.

Inputs are the committed results and reports, plus the local holdout predictions,
which are only counted into groups. No player, club or deal leaves this module,
and results pass the rule in :mod:`transfer_value.disclosure` first.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import config, disclosure, final, modelling, report

SITE_DATA = config.ROOT / "site" / "data.js"
AGGREGATES = config.REPORTS / "site_aggregates.md"
PREFIX = "window.SITE_DATA = "

MIN_CELL = disclosure.MIN_CELL
FACTORS = (3, 2, 1.5, 1.25)
RATIO_LABELS = (
    "below ÷3",
    "÷3 to ÷2",
    "÷2 to ÷1.5",
    "÷1.5 to ÷1.25",
    "÷1.25 to the expectation",
    "expectation to ×1.25",
    "×1.25 to ×1.5",
    "×1.5 to ×2",
    "×2 to ×3",
    "above ×3",
)
DISCLOSURE = {
    "By national list": "national list",
    "By season": "season",
    "By destination country (top)": "destination country (top)",
    "By age group": "age group",
    "By position (current Wikidata)": "position (current Wikidata)",
    "By player prominence quartile": "player prominence quartile",
}
# Dimensions with a single published value say nothing and are left out.
SINGLE_VALUE_GROUPS = ("career history", "option loan at the buyer")


class ExportRefused(RuntimeError):
    pass


def markdown_table(text: str, heading: str) -> list[dict[str, str]]:
    """The first table under ``heading``, before any later heading."""
    lines = text.splitlines()
    try:
        start = lines.index(heading) + 1
    except ValueError:
        raise ValueError(f"heading not found: {heading}") from None
    rows: list[list[str]] = []
    for line in lines[start:]:
        if line.startswith("|"):
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
        elif rows or line.startswith("#"):
            break
    if len(rows) < 3:
        raise ValueError(f"no table under: {heading}")
    header = rows[0]
    return [dict(zip(header, row, strict=True)) for row in rows[2:]]


def check_predictions(predictions: pd.DataFrame, result: dict) -> None:
    """Refuse saved predictions that do not belong to the reported results."""
    expected_rows = result["counts"]["holdout"]
    if len(predictions) != expected_rows:
        raise ExportRefused(f"{len(predictions)} prediction rows, results report {expected_rows}")
    for variant, name in result["selected"].items():
        error = np.abs(np.log(predictions["fee_eur"] / predictions[f"expected_eur | {variant}"]))
        reported = result["results"][name]["log_mae"]
        if not np.isclose(error.mean(), reported, rtol=0, atol=1e-6):
            raise ExportRefused(
                f"saved predictions give log MAE {error.mean():.6f} for {name}, "
                f"results report {reported:.6f}"
            )


def check_no_identifiers(text: str, predictions: pd.DataFrame) -> None:
    """Refuse output that contains a player, club or deal identifier."""
    for column in ("player_name", "from_name", "to_name", "transfer_id"):
        for value in predictions[column].dropna().unique():
            if re.search(rf"(?<!\w){re.escape(str(value))}(?!\w)", text):
                raise ExportRefused(f"output contains an identifying value from {column}")


def ratio_bins(predictions: pd.DataFrame, variant: str, min_cell: int = MIN_CELL) -> list[dict]:
    """How many held-out reported fees sit at each distance from the expectation.

    The total is published, so if any bin needs hiding a second one goes with it.
    """
    ratio = np.log(predictions["fee_eur"] / predictions[f"expected_eur | {variant}"])
    steps = np.log(FACTORS)
    edges = [-np.inf, *(-steps), 0.0, *steps[::-1], np.inf]
    counts = [int(c) for c in np.histogram(ratio, edges)[0]]
    hidden = {i for i, c in enumerate(counts) if disclosure.small(c, min_cell)}
    others = sorted((i for i in range(len(counts)) if i not in hidden and counts[i]),
                    key=lambda i: counts[i])
    while hidden and others and (len(hidden) < 2 or sum(counts[i] for i in hidden) < min_cell):
        hidden.add(others.pop(0))
    return [
        {"label": label, "n": None if i in hidden else counts[i]}
        for i, label in enumerate(RATIO_LABELS)
    ]


def _holdout(predictions: pd.DataFrame, result: dict) -> dict:
    """Everything computed from the saved predictions: counts and shares only."""
    check_predictions(predictions, result)
    outside = report.outside_rows(predictions, result)
    out: dict = {"closeness": {}, "ratio_bins": {}, "outside": {}}
    for variant in result["selected"]:
        out["closeness"][variant] = report.closeness(predictions, variant)
        out["ratio_bins"][variant] = ratio_bins(predictions, variant)
        out["outside"][variant] = [
            {
                "interval": row["interval"],
                "inside": int(row["inside"]),
                "above": row["reported above model expectation"],
                "below": row["reported below model expectation"],
            }
            for row in outside[outside["variant"] == variant].to_dict("records")
        ]
    return out


def _models(result: dict, selection: dict) -> list[dict]:
    out = []
    for family, variant in modelling.candidates():
        name = modelling.key(family, variant)
        entry = {"name": name, "family": family, "variant": variant}
        for split, values, boot in (
            ("validation", selection["validation"], selection["bootstrap"]),
            ("holdout", result["results"], result["bootstrap"]),
        ):
            wanted = (
                "n",
                "log_mae",
                "log_rmse",
                "log_r2",
                "mae_eur",
                "median_ae_eur",
                "median_ratio",
            )
            entry[split] = {k: values[name][k] for k in wanted} | {"ci": boot[name]["log_mae_ci"]}
        out.append(entry)
    return out


def _values(result: dict, selection: dict, data: dict, bias_md: str) -> dict[str, str]:
    """Formatted numbers used inside the page's sentences."""
    counts = result["counts"]
    primary = result["primary"]
    variant = primary.split(" | ")[1]
    chosen = result["results"][primary]
    other = result["selected"][modelling.PLAYER_ORIGIN]
    low, high = result["bootstrap"][primary]["difference_ci"][other]
    gain = chosen["log_mae"] - result["results"][other]["log_mae"]
    conditioned = modelling.key(modelling.CONDITIONED, modelling.WITH_DESTINATION)
    ridge = modelling.key(modelling.RIDGE, modelling.WITH_DESTINATION)
    disclosed = re.search(r"Only (\d+\.\d%) of non-free", bias_md)
    if not disclosed:
        raise ExportRefused("overall disclosure share not found in the cohort report")
    first, second = chosen["intervals"]
    bands = {
        r["value"]: r for r in result["subgroups"][primary] if r["group"] == "reported fee band"
    }
    coverage = {
        (r["value"], r["level"]): r["coverage"]
        for r in result["coverage_by_group"][primary]
        if r["group"] == "reported fee band"
    }
    under, over = bands[modelling.FEE_LABELS[0]], bands[modelling.FEE_LABELS[-1]]
    funnel = {row["stage"]: int(row["count"]) for row in data["funnel"]}
    sensitivity = data["sensitivity"]

    def signed(value: float) -> str:
        return f"{value:+.2f}".replace("-", "−")

    return {
        "disclosed_share": disclosed.group(1),
        "primary_rows": f"{funnel['primary cohort (model rows)']:,}",
        "numeric_deals": f"{funnel['unique deals with a numeric fee']:,}",
        "holdout_n": f"{counts['holdout']:,}",
        "holdout_players": f"{counts['holdout_players']:,}",
        "holdout_unseen": f"{counts['holdout_unseen_player_rows']:,}",
        "fitting_n": f"{counts['fitting']:,}",
        "calibration_n": f"{counts['calibration']:,}",
        "primary_log_mae": f"{chosen['log_mae']:.2f}",
        "validation_log_mae": f"{selection['validation'][primary]['log_mae']:.2f}",
        "median_log_mae": f"{result['results'][modelling.MEDIAN]['log_mae']:.2f}",
        "conditioned_log_mae": f"{result['results'][conditioned]['log_mae']:.2f}",
        "ridge_log_mae": f"{result['results'][ridge]['log_mae']:.2f}",
        "origin_log_mae": f"{result['results'][other]['log_mae']:.2f}",
        "destination_gain": signed(gain),
        "destination_gain_low": signed(low),
        "destination_gain_high": signed(high),
        "median_ratio": f"{chosen['median_ratio']:.2f}",
        "mean_error_m": f"€{abs(chosen['mean_signed_error_eur']) / 1e6:.1f}m",
        "within_1_5": f"{data['closeness'][variant]['×1.5']:.0%}",
        "within_2": f"{data['closeness'][variant]['×2']:.0%}",
        "factor80": f"{first['fee_factor']:.1f}",
        "factor90": f"{second['fee_factor']:.1f}",
        "coverage80": f"{first['coverage']:.1%}",
        "coverage90": f"{second['coverage']:.1%}",
        "width80": f"€{first['median_width_eur'] / 1e6:.0f}m",
        "width90": f"€{second['median_width_eur'] / 1e6:.0f}m",
        "under1_n": f"{under['n']}",
        "under1_ratio": f"{under['median_ratio']:.1f}",
        "under1_coverage80": f"{coverage[(under['value'], 0.8)]:.0%}",
        "over40_ratio": f"{over['median_ratio']:.2f}",
        "career_all_buyer": f"{sensitivity[modelling.WITH_DESTINATION]['all']:.2f}",
        "career_none_buyer": f"{sensitivity[modelling.WITH_DESTINATION]['without_career']:.2f}",
        "career_all_origin": f"{sensitivity[modelling.PLAYER_ORIGIN]['all']:.2f}",
        "career_none_origin": f"{sensitivity[modelling.PLAYER_ORIGIN]['without_career']:.2f}",
        "rolling": ", ".join(f"{r['log_mae']:.2f}" for r in data["rolling"]),
        "code_commit": result["code_commit"][:7],
    }


def build(
    result: dict,
    selection: dict,
    predictions: pd.DataFrame,
    bias_md: str,
    evaluation_md: str,
) -> dict:
    result = disclosure.public_results(result)
    primary = result["primary"]
    selected = result["selected"]
    boosting = {
        variant: {
            row["run"]: row["log_mae"]
            for row in rows
            if row["model"] == modelling.BOOSTING
        }
        for variant, rows in selection["diagnostics"].items()
    }
    data = {
        "meta": {
            "primary_variant": primary.split(" | ")[1],
            "levels": [i["level"] for i in result["results"][primary]["intervals"]],
            "min_cell": MIN_CELL,
            "fee_bands": list(modelling.FEE_LABELS),
        },
        "funnel": markdown_table(bias_md, "## 1. Funnel"),
        "splits": markdown_table(evaluation_md, "## 1. Splits"),
        "disclosure": {
            label: [
                {
                    "value": row[column],
                    "non_free": int(row["non-free deals"]),
                    "share": float(row["fee disclosed"].rstrip("%")) / 100,
                    "disclosed": int(row["disclosed deals"]),
                }
                for row in markdown_table(bias_md, f"### {label}")
            ]
            for label, column in DISCLOSURE.items()
        },
        "models": _models(result, selection),
        "rolling": [
            {"window": r["test_window"], "log_mae": r["log_mae"]}
            for r in selection["rolling_origin"]
            if r["model"] == primary
        ],
        "sensitivity": {
            variant: {
                "all": runs["all inputs, primary cohort"],
                "without_career": runs["without career features"],
            }
            for variant, runs in boosting.items()
        },
        "intervals": {v: result["results"][n]["intervals"] for v, n in selected.items()},
        "coverage_by_group": {v: result["coverage_by_group"][n] for v, n in selected.items()},
        "subgroups": {
            v: [r for r in result["subgroups"][n] if r["group"] not in SINGLE_VALUE_GROUPS]
            for v, n in selected.items()
        },
        "hidden_groups": {v: result["hidden_groups"][n] for v, n in selected.items()},
        "importance": {v: result["importance"][n] for v, n in selected.items()},
    }
    data |= _holdout(predictions, result)
    data["values"] = _values(result, selection, data, bias_md)
    return data


def to_javascript(data: dict) -> str:
    body = json.dumps(data, indent=1, ensure_ascii=False)
    return (
        "// Generated by scripts/export_site.py. Aggregates only; do not edit.\n"
        f"{PREFIX}{body};\n"
    )


def from_javascript(text: str) -> dict:
    return json.loads(text.split(PREFIX, 1)[1].rstrip().removesuffix(";"))


def aggregates_report(data: dict) -> str:
    """The numbers the site derives from the saved predictions, as a report."""
    names = {
        modelling.WITH_DESTINATION: "known destination",
        modelling.PLAYER_ORIGIN: "player and origin",
    }
    out = [
        "# Aggregates shown by the site",
        "",
        "Generated by `python scripts/export_site.py` from the saved holdout predictions",
        "(local, not published). Nothing is refitted, retuned or reselected. The export",
        "first checks that the predictions reproduce the log MAE in `final_results.json`.",
        "",
        f"A count from 1 to {data['meta']['min_cell'] - 1}, or one that would reveal such a",
        "count, is withheld. A table of expectation band against reported fee band was",
        "removed for the same reason. This lowers the risk of singling out a deal; it is",
        "not a guarantee of anonymity.",
    ]
    for variant, bins in data["ratio_bins"].items():
        out += [
            "",
            f"## {names[variant]}",
            "",
            "Reported fee relative to model expectation:",
            "",
            "| distance | deals |",
            "|---|---|",
            *[f"| {b['label']} | {'withheld' if b['n'] is None else b['n']} |" for b in bins],
        ]
    return "\n".join(out) + "\n"


def run(root: Path = config.ROOT) -> list[Path]:
    def read(name: str) -> str:
        return (root / "reports" / name).read_text(encoding="utf-8")

    result = json.loads(final.RESULT.read_text(encoding="utf-8"))
    selection = json.loads(read("model_selection.json"))
    predictions = pd.read_csv(config.PROCESSED / "holdout_predictions.csv")
    data = build(
        result,
        selection,
        predictions,
        read("cohort_and_selection_bias.md"),
        read("final_evaluation.md"),
    )
    outputs = {SITE_DATA: to_javascript(data), AGGREGATES: aggregates_report(data)}
    for text in outputs.values():
        check_no_identifiers(text, predictions)
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    return list(outputs)
