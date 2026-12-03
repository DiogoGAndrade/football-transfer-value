"""Disclosure control for model results that are published.

Rule: no published number may state, or let a reader work out from other published
numbers, how many scored deals (one to four of them) share a fee band, a group or
an outcome. Pipeline bookkeeping (rows excluded, fields missing) is not covered.

This lowers the risk of singling out a deal. It is not a guarantee of anonymity:
the source records are public and the code that produced the numbers is too.
"""

from __future__ import annotations

import copy

MIN_CELL = 5


def small(count: int, min_cell: int = MIN_CELL) -> bool:
    return 0 < count < min_cell


def public_intervals(intervals: list[dict], n: int) -> list[dict]:
    """Drop the direction of misses where either direction is a small count."""
    out = []
    for item in intervals:
        item = dict(item)
        shares = (item.get("below_lower"), item.get("above_upper"))
        if None not in shares and any(small(round(share * n)) for share in shares):
            item["below_lower"] = item["above_upper"] = None
        out.append(item)
    return out


def _hide(cells: list[dict]) -> set[int]:
    """Which cells of one breakdown to hide, with enough others to protect them.

    The breakdown's total is published, so a lone hidden cell, or hidden cells
    adding up to a small number, could be recovered.
    """
    outside = [round(c["n"] * (1 - c["coverage"])) for c in cells]
    inside = [c["n"] - x for c, x in zip(cells, outside, strict=True)]
    hidden = {
        i for i, (a, b) in enumerate(zip(outside, inside, strict=True)) if small(a) or small(b)
    }
    if not hidden:
        return hidden
    others = sorted(
        (i for i in range(len(cells)) if i not in hidden),
        key=lambda i: (outside[i] == 0, outside[i]),
    )
    while others and (len(hidden) < 2 or sum(outside[i] for i in hidden) < MIN_CELL):
        hidden.add(others.pop(0))
    return hidden


def public_coverage(rows: list[dict]) -> list[dict]:
    out = [dict(row) for row in rows]
    breakdowns: dict[tuple, list[dict]] = {}
    for row in out:
        breakdowns.setdefault((row["group"], row["level"]), []).append(row)
    for cells in breakdowns.values():
        if any(c["coverage"] is None for c in cells):
            continue  # already controlled
        for i in _hide(cells):
            cells[i]["coverage"] = None
    return out


def public_subgroups(rows: list[dict], total: int) -> list[dict]:
    """Keep only groups with metrics, and no breakdown whose remainder is small.

    Groups under the reporting minimum lose their counts altogether. If what is
    left of a grouping adds up to just under the total, the whole grouping goes.
    """
    shown = [row for row in rows if "log_mae" in row]
    sums: dict[str, int] = {}
    for row in shown:
        sums[row["group"]] = sums.get(row["group"], 0) + row["n"]
    return [row for row in shown if not small(total - sums[row["group"]])]


def public_results(result: dict) -> dict:
    """The holdout results as they may be published. Applying it twice changes nothing."""
    out = copy.deepcopy(result)
    n = out["counts"]["holdout"]
    for metrics in out["results"].values():
        metrics["intervals"] = public_intervals(metrics["intervals"], n)
    out["coverage_by_group"] = {
        name: public_coverage(rows) for name, rows in out["coverage_by_group"].items()
    }
    out.setdefault(
        "hidden_groups",
        {name: sum("log_mae" not in r for r in rows) for name, rows in out["subgroups"].items()},
    )
    out["subgroups"] = {name: public_subgroups(rows, n) for name, rows in out["subgroups"].items()}
    return out


def public_selection(selection: dict) -> dict:
    """The same rule for the validation-window subgroups."""
    out = copy.deepcopy(selection)
    out["subgroups"] = public_subgroups(out["subgroups"], out["counts"]["validation"])
    return out
