"""Audit helpers and regressions found while auditing. Synthetic data only."""

import inspect
import re
from pathlib import Path

import pandas as pd
import pytest

from transfer_value import audit, cohort, extract, pipeline
from transfer_value.quality import table
from transfer_value.sources import wikidata

FIXTURES = Path(__file__).parent / "fixtures"


def test_funnel_knows_every_exclusion_reason():
    source = inspect.getsource(cohort.exclusion_reason) + inspect.getsource(
        pipeline.finalise_cohort
    )
    reasons = set(re.findall(r'(?:return|reason =) "([a-z_]+)"', source))
    assert reasons - {"not_a_disclosed_paid_transfer"} == set(audit.REASON_ORDER)


def test_citation_addresses_are_kept_for_the_manual_audit():
    text = chr(10).join(
        [
            '{| class="wikitable"',
            "! Date !! Name !! Moving from !! Moving to !! Fee",
            "|-",
            "| 1 July 2018 || [[Ann Alpha]] || [[North Town F.C.|North Town]]"
            " || [[South City F.C.|South City]] || €3m<ref>{{cite web"
            " |url=https://example.org/a |archive-url=https://web.archive.org/b}}</ref>",
            "|}",
        ]
    )
    (row,) = extract.extract_rows(text, "page", 1, "Testland", 2018)
    assert row["cited_urls"] == "https://example.org/a https://web.archive.org/b"
    assert row["cited_domains"] == "example.org"  # archive hosts are not sources


def test_english_and_scottish_clubs_are_not_one_country(monkeypatch):
    def fake(name, ids, query, manifest):
        if name == "clubs":
            return [{"item": f"x/{q}", "countryLabel": "United Kingdom"} for q in ids]
        return [
            {"item": "x/Q1", "nation": "x/Q21"},
            {"item": "x/Q2", "nation": "x/Q22"},
            {"item": "x/Q3", "nation": "x/Q21"},
            {"item": "x/Q3", "nation": "x/Q22"},
        ]

    monkeypatch.setattr(wikidata, "_sparql", fake)
    found = wikidata.clubs(["Q1", "Q2", "Q3", "Q4"], manifest=None)
    assert found["Q1"]["country"] == "England"
    assert found["Q2"]["country"] == "Scotland"
    # conflicting or absent location: stay unresolved rather than guess
    assert found["Q3"]["country"] == found["Q4"]["country"] == "United Kingdom"
    assert "United Kingdom" not in pipeline.BIG_FIVE
    assert "Scotland" not in pipeline.BIG_FIVE


def _history(**changes) -> pd.DataFrame:
    row = {
        "primary": True,
        "history_timestamp": "2018-05-01T00:00:00Z",
        "feature_cutoff": "2018-05-31",
        "date": "2018-08-01",
        "stats_reference_date": "2018-04-28",
        "destination_linked_in_article": False,
        "destination_spell_removed": False,
    }
    return pd.DataFrame([row | changes])


def test_temporal_checks_stop_on_a_late_revision_or_short_buffer():
    assert audit.temporal_checks(_history())["minimum days, revision to transfer"] == 92
    with pytest.raises(ValueError, match="later than its cut-off"):
        audit.temporal_checks(_history(history_timestamp="2018-06-02T00:00:00Z"))
    with pytest.raises(ValueError, match="30 days"):
        audit.temporal_checks(_history(date="2018-06-15"))


def test_in_and_out_headings_at_club_level_keep_the_club():
    table = ['{| class="wikitable"', "! Date !! Player !! From !! Fee", "|-",
             "| 1 July 2022 || Ann Alpha || North Town || €3m", "|}"]
    out = [line.replace("From", "To").replace("North Town", "East Rovers") for line in table]
    text = chr(10).join(
        ["== Some League ==", "===South City===", "=== In ===", *table, "=== Out ===", *out,
         "===West Town===", "=== In ===", *table]
    )
    rows = extract.extract_rows(text, "page", 1, "Testland", 2022)
    assert [(r["from_name"], r["to_name"]) for r in rows] == [
        ("North Town", "South City"),
        ("South City", "East Rovers"),
        ("North Town", "West Town"),
    ]


def test_a_move_already_agreed_at_the_cutoff_is_not_in_the_cohort():
    deals = pd.DataFrame(
        {
            "transfer_id": ["a", "b", "c", "d"],
            "history_revid": [1.0, 2.0, 3.0, None],
            "destination_spell_removed": [False, False, True, None],
        }
    )
    review = pd.DataFrame(
        {
            "transfer_id": ["a", "b"],
            "history_revid": [1, 999],  # b was read at another revision
            "status": ["agreed_before_cutoff", "agreed_before_cutoff"],
        }
    )
    status = pipeline.announcement_status(deals, review)
    assert status.tolist() == ["agreed_before_cutoff", None, "agreed_before_cutoff", None]


def test_table_escapes_pipes_in_cells():
    text = table(pd.DataFrame([{"model": "ridge | known_destination", "n": 1}]))
    assert "ridge \\| known_destination" in text.splitlines()[2]
