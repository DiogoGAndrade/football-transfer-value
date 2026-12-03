"""Disclosure control. Synthetic numbers only."""

from transfer_value import disclosure


def cell(value: str, n: int, outside: int, level: float = 0.8) -> dict:
    return {
        "group": "reported fee band",
        "value": value,
        "n": n,
        "level": level,
        "coverage": (n - outside) / n,
    }


def test_a_small_miss_count_hides_both_directions():
    items = [
        {"level": 0.8, "below_lower": 0.2, "above_upper": 0.1},
        {"level": 0.9, "below_lower": 0.13, "above_upper": 0.02},
    ]
    kept, hidden = disclosure.public_intervals(items, 100)
    assert (kept["below_lower"], kept["above_upper"]) == (0.2, 0.1)
    assert (hidden["below_lower"], hidden["above_upper"]) == (None, None)


def test_one_small_coverage_cell_takes_a_second_cell_with_it():
    rows = disclosure.public_coverage([cell("a", 50, 20), cell("b", 50, 2), cell("c", 50, 9)])
    assert [r["coverage"] is None for r in rows] == [False, True, True]


def test_hidden_cells_never_add_up_to_a_small_number():
    rows = disclosure.public_coverage(
        [cell("a", 60, 1), cell("b", 60, 2), cell("c", 60, 12), cell("d", 60, 0)]
    )
    outside = {"a": 1, "b": 2, "c": 12, "d": 0}
    hidden = [r["value"] for r in rows if r["coverage"] is None]
    assert {"a", "b"} <= set(hidden)
    assert sum(outside[v] for v in hidden) >= disclosure.MIN_CELL


def test_breakdowns_without_small_cells_are_untouched():
    rows = [cell("a", 50, 10), cell("b", 50, 0)]
    assert disclosure.public_coverage(rows) == rows


def test_grouping_with_a_small_remainder_is_dropped():
    shown = {"log_mae": 0.5}
    rows = [
        {"group": "linked", "value": "yes", "n": 50} | shown,
        {"group": "linked", "value": "no", "n": 46} | shown,
        {"group": "linked", "value": "missing", "n": 4},
        {"group": "position", "value": "DF", "n": 80} | shown,
        {"group": "position", "value": "GK", "n": 16},
        {"group": "position", "value": "missing", "n": 4},
    ]
    kept = disclosure.public_subgroups(rows, 100)
    assert [(r["group"], r["value"]) for r in kept] == [("position", "DF")]


def test_applying_the_control_twice_changes_nothing():
    result = {
        "counts": {"holdout": 100},
        "results": {"m": {"intervals": [{"level": 0.9, "below_lower": 0.1, "above_upper": 0.01}]}},
        "coverage_by_group": {"m": [cell("a", 50, 2), cell("b", 50, 9)]},
        "subgroups": {"m": [{"group": "g", "value": "x", "n": 3}]},
    }
    once = disclosure.public_results(result)
    assert disclosure.public_results(once) == once
    assert once["hidden_groups"] == {"m": 1}
    assert result["subgroups"]["m"]  # the input is left alone
