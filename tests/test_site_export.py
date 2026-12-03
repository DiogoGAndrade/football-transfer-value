"""The aggregate export behind the static site. Synthetic inputs only."""

import numpy as np
import pandas as pd
import pytest

from transfer_value import site_export

VARIANT = "known_destination"


def predictions(fees: list[float], expected: list[float]) -> pd.DataFrame:
    n = len(fees)
    return pd.DataFrame(
        {
            "transfer_id": [f"Q{1000 + i}:2024:Q1>Q2" for i in range(n)],
            "player_name": [f"Synthetic Person {i}" for i in range(n)],
            "from_name": "Invented Origin FC",
            "to_name": "Invented Buyer FC",
            "window_year": 2024,
            "fee_eur": fees,
            f"expected_eur | {VARIANT}": expected,
        }
    )


def test_markdown_table_reads_the_first_table_under_a_heading():
    text = "## 1. A\n\nwords\n\n| x | y |\n|---|---|\n| a | 1 |\n| b | 2 |\n\n## 2. B\n| z |\n"
    assert site_export.markdown_table(text, "## 1. A") == [
        {"x": "a", "y": "1"},
        {"x": "b", "y": "2"},
    ]


def test_markdown_table_never_borrows_a_table_from_the_next_section():
    text = "## 1. A\n\nno table here\n\n## 2. B\n\n| z |\n|---|\n| 1 |\n"
    with pytest.raises(ValueError, match="no table"):
        site_export.markdown_table(text, "## 1. A")


def test_ratio_bins_count_reported_relative_to_expectation():
    expected = [10.0] * 6
    fees = [2.0, 7.0, 9.0, 11.0, 14.0, 40.0]  # ×0.2, 0.7, 0.9, 1.1, 1.4, 4
    bins = site_export.ratio_bins(predictions(fees, expected), VARIANT, min_cell=1)
    assert [b["n"] for b in bins] == [1, 0, 0, 1, 1, 1, 1, 0, 0, 1]
    assert bins[0]["label"] == "below ÷3"
    assert bins[-1]["label"] == "above ×3"


def test_a_small_bin_is_withheld_together_with_a_second_one():
    expected = [10.0] * 20
    fees = [2.0] * 2 + [9.0] * 6 + [11.0] * 12  # two deals far below the expectation
    bins = site_export.ratio_bins(predictions(fees, expected), VARIANT, min_cell=5)
    counts = [b["n"] for b in bins]
    assert counts[0] is None  # two deals
    assert counts[4] is None  # protects it: otherwise 20 - 12 gives it away
    assert counts[5] == 12
    assert counts[1] == 0


def test_predictions_must_reproduce_the_reported_error():
    frame = predictions([1e6, 4e6], [2e6, 2e6])
    result = {
        "selected": {VARIANT: "m"},
        "counts": {"holdout": 2},
        "results": {"m": {"log_mae": float(np.log(2))}},
    }
    site_export.check_predictions(frame, result)
    result["results"]["m"]["log_mae"] = 0.5
    with pytest.raises(site_export.ExportRefused, match="log MAE"):
        site_export.check_predictions(frame, result)


@pytest.mark.parametrize(
    "leak", ["Synthetic Person 1", "Invented Origin FC", "Invented Buyer FC", "Q1001:2024:Q1>Q2"]
)
def test_export_refuses_any_name_or_deal_identifier(leak):
    frame = predictions([1e6, 2e6], [1e6, 2e6])
    site_export.check_no_identifiers('{"a": "England"}', frame)
    with pytest.raises(site_export.ExportRefused, match="identif"):
        site_export.check_no_identifiers(f'{{"a": "{leak}"}}', frame)


def test_a_club_name_inside_a_longer_word_is_not_a_leak():
    frame = predictions([1e6], [1e6]).assign(to_name="Roma")
    site_export.check_no_identifiers('{"country": "Romania"}', frame)
