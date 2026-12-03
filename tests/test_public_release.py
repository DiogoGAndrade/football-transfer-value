"""Behaviour that matters when private inputs are absent. Synthetic data only."""

import pandas as pd
import pytest

from transfer_value import pipeline, quality


def test_a_missing_announcement_review_warns_loudly(tmp_path):
    with pytest.warns(UserWarning, match="may include leaked moves"):
        review = pipeline.load_review(tmp_path / "announcement_review.csv")
    assert review.empty
    assert list(review.columns) == ["transfer_id", "history_revid", "status"]


def test_the_named_cross_check_is_skipped_without_its_input(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, "CROSSCHECK", tmp_path / "official_crosscheck.csv")
    assert quality.crosscheck_report(pd.DataFrame()) is None
