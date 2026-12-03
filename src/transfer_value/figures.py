"""Report figures, drawn only from saved aggregate results and the processed table.

No figure in ``reports/`` names a player or club or plots a single deal. The one
figure that does plot single deals stays with the local data.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

from . import config, final, modelling
from . import disclosure as control
from .fees import PERMANENT_PAID, PERMANENT_UNDISCLOSED

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

BLUE, ORANGE = "#2a78d6", "#eb6834"  # validated pair: CVD-safe, 3:1 on white
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
OUTPUT = config.REPORTS / "figures"
PRIVATE = config.PROCESSED / "figures"  # not committed: one point per deal
LABELS = {
    modelling.MEDIAN: "overall median",
    modelling.CONDITIONED: "age/position/country median",
    modelling.RIDGE: "ridge",
    modelling.BOOSTING: "gradient boosting",
    modelling.PLAYER_ORIGIN: "player + origin",
    modelling.WITH_DESTINATION: "known destination",
}

plt.rcParams.update(
    {
        "font.size": 10,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.edgecolor": GRID,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlesize": 11,
        "axes.titlelocation": "left",
        "grid.color": GRID,
        "legend.frameon": False,
    }
)


def label(name: str) -> str:
    return ", ".join(LABELS.get(part, part) for part in name.split(" | "))


def _save(fig, name: str, folder: Path | None = None) -> Path:
    folder = folder or OUTPUT
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    fig.savefig(path, dpi=160, bbox_inches="tight", metadata={"Software": None})
    plt.close(fig)
    return path


def model_comparison(selection: dict, result: dict) -> Path:
    names = [modelling.key(f, v) for f, v in modelling.candidates()][::-1]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    series = (
        ("validation (2022)", selection["validation"], selection["bootstrap"], BLUE, 0.15, "o"),
        ("holdout (2024–25)", result["results"], result["bootstrap"], ORANGE, -0.15, "s"),
    )
    for text, values, boot, colour, offset, marker in series:
        y = np.arange(len(names)) + offset
        x = np.array([values[n]["log_mae"] for n in names])
        low = np.array([boot[n]["log_mae_ci"][0] for n in names])
        high = np.array([boot[n]["log_mae_ci"][1] for n in names])
        ax.hlines(y, low, high, color=colour, linewidth=2)
        ax.plot(x, y, marker, color=colour, markersize=7, label=text)
    ax.set_yticks(np.arange(len(names)), [label(n) for n in names])
    ax.set_xlabel("log mean absolute error (lower is better), 95% player-bootstrap interval")
    ax.set_title("Model error on the validation window and the holdout, scored once")
    ax.grid(axis="x")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2)
    return _save(fig, "model_comparison.png")


def expected_against_reported(predictions: pd.DataFrame, result: dict) -> Path:
    name = result["primary"]
    variant = name.split(" | ")[1] if " | " in name else modelling.PLAYER_ORIGIN
    expected = predictions[f"expected_eur | {variant}"] / 1e6
    actual = predictions["fee_eur"] / 1e6
    factor = result["results"][name]["intervals"][0]["fee_factor"]
    limits = np.array(
        [min(actual.min(), expected.min()) / 1.2, max(actual.max(), expected.max()) * 1.2]
    )
    fig, ax = plt.subplots(figsize=(5.8, 5.4))
    ax.fill_between(limits, limits / factor, limits * factor, color=GRID, label="80% interval")
    ax.plot(limits, limits, color=MUTED, linewidth=1, label="reported = expected")
    ax.scatter(expected, actual, s=18, color=BLUE, alpha=0.65, edgecolors="white", linewidths=0.5)
    ax.set(xscale="log", yscale="log", xlim=limits, ylim=limits)
    ax.set_xlabel("model expectation (EUR m)")
    ax.set_ylabel("reported fee (EUR m)")
    ax.set_title(f"Holdout: reported fee against expectation\n{label(name)}")
    ax.legend(loc="upper left")
    return _save(fig, "holdout_expected_vs_reported.png", PRIVATE)


def fee_band_errors(result: dict) -> Path:
    name = result["primary"]
    rows = [r for r in result["subgroups"][name] if r["group"] == "reported fee band"]
    rows = {r["value"]: r for r in rows}
    bands = [b for b in modelling.FEE_LABELS if b in rows and "median_ratio" in rows[b]]
    ratios = [rows[b]["median_ratio"] for b in bands]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    x = np.arange(len(bands))
    ax.bar(x, np.log2(ratios), width=0.6, color=[ORANGE if r > 1 else BLUE for r in ratios])
    for i, ratio in enumerate(ratios):
        height = np.log2(ratio)
        ax.annotate(
            f"×{ratio:.2f}",
            (i, height),
            ha="center",
            va="bottom" if height >= 0 else "top",
            xytext=(0, 3 if height >= 0 else -3),
            textcoords="offset points",
        )
    ax.axhline(0, color=MUTED, linewidth=1)
    ax.set_xticks(x, [f"{b}\nn={rows[b]['n']}" for b in bands])
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.margins(y=0.2)
    ax.set_title(
        "Holdout: median of expected ÷ reported, by reported fee band\n"
        "above ×1 the model expects more than was reported; below ×1, less"
    )
    return _save(fig, "holdout_by_fee_band.png")


def coverage(result: dict) -> Path:
    name = result["primary"]
    overall = result["results"][name]["intervals"]
    grouped = result["coverage_by_group"][name]
    seasons = sorted({r["value"] for r in grouped if r["group"] == "season"})
    bands = [
        b
        for b in modelling.FEE_LABELS
        if any(r["group"] == "reported fee band" and r["value"] == b for r in grouped)
    ]
    keys = [("all", "all")] + [("season", s) for s in seasons]
    keys += [("reported fee band", b) for b in bands]
    fig, ax = plt.subplots(figsize=(8, 4))
    x = np.arange(len(keys))
    for position, (level, colour, marker) in enumerate(((0.8, BLUE, "o"), (0.9, ORANGE, "s"))):
        values = []
        for group, value in keys:
            if group == "all":
                values.append(overall[position]["coverage"])
            else:
                values.append(
                    next(
                        r["coverage"]
                        for r in grouped
                        if (r["group"], r["value"], r["level"]) == (group, value, level)
                    )
                )
        values = [np.nan if v is None else v for v in values]  # withheld: not drawn
        ax.axhline(level, color=colour, linewidth=1, alpha=0.5)
        ax.plot(x, values, marker, color=colour, markersize=8, label=f"{level:.0%} interval")
    ax.set_xticks(x, ["all" if g == "all" else v for g, v in keys])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("share of reported fees inside")
    ax.set_title(
        "Holdout interval coverage (lines mark the nominal level)\n"
        "a missing point is withheld because it would reveal a very small count"
    )
    ax.grid(axis="y")
    ax.legend(loc="lower left")
    return _save(fig, "holdout_coverage.png")


def importance(result: dict) -> Path:
    name = result["primary"]
    rows = result["importance"][name][:10][::-1]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    y = np.arange(len(rows))
    ax.barh(
        y,
        [r["log_mae_increase"] for r in rows],
        xerr=[r["std"] for r in rows],
        height=0.6,
        color=BLUE,
        ecolor=MUTED,
    )
    ax.set_yticks(y, [r["feature"].replace("_", " ") for r in rows])
    ax.set_xlabel("increase in holdout log MAE when the input is shuffled")
    ax.set_title(f"What the fitted model relies on (not causes)\n{label(name)}")
    ax.grid(axis="x")
    return _save(fig, "holdout_importance.png")


def disclosure(deals: pd.DataFrame) -> Path:
    scope = deals[deals["transfer_type"].isin([PERMANENT_PAID, PERMANENT_UNDISCLOSED])].copy()
    scope["list"] = scope["list_countries"].str.split(";").str[0]
    scope["paid"] = scope["transfer_type"] == PERMANENT_PAID
    share = scope.pivot_table(index="list", columns="window_year", values="paid", aggfunc="mean")
    size = scope.pivot_table(index="list", columns="window_year", values="paid", aggfunc="size")
    share = share.where(size >= 10)
    ramp = LinearSegmentedColormap.from_list("blues", ["#eef5fd", "#2a78d6", "#0d366b"])
    ramp.set_bad("white")
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.imshow(share.to_numpy(dtype=float), cmap=ramp, vmin=0, vmax=1, aspect="auto")
    for i, j in np.ndindex(share.shape):
        value = share.iat[i, j]
        if pd.notna(value):
            ax.text(
                j,
                i,
                f"{value:.0%}",
                ha="center",
                va="center",
                fontsize=8,
                color="white" if value > 0.45 else INK,
            )
    ax.set_xticks(range(share.shape[1]), share.columns)
    ax.set_yticks(range(share.shape[0]), share.index)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(
        "Share of non-free permanent deals with a published fee\n"
        "by national list and window; blank means fewer than 10 deals"
    )
    return _save(fig, "disclosure_by_list.png")


def run() -> list[Path]:
    selection = json.loads((config.REPORTS / "model_selection.json").read_text(encoding="utf-8"))
    result = control.public_results(json.loads(final.RESULT.read_text(encoding="utf-8")))
    predictions = pd.read_csv(config.PROCESSED / "holdout_predictions.csv")
    deals = pd.read_csv(config.PROCESSED / "transfers.csv")
    return [
        model_comparison(selection, result),
        expected_against_reported(predictions, result),
        fee_band_errors(result),
        coverage(result),
        importance(result),
        disclosure(deals),
    ]
