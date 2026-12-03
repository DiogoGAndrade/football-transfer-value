from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from transfer_value import extract, fees
from transfer_value.cohort import (
    add_club_history,
    attach_ids,
    build_deals,
    exclusion_reason,
    merge_rows,
    repeated_listings,
)
from transfer_value.schema import SchemaError, validate_deals, validate_rows

FIXTURES = Path(__file__).parent / "fixtures"
RATES = {("GBP", "2018-06"): 0.8, ("GBP", "2018-05"): 0.5}
QIDS = {
    "Ann Alpha": "Q1",
    "North Town F.C.": "Q10",
    "South City F.C.": "Q20",
}


def rows_from(name: str, country: str = "Testland") -> list[dict]:
    source = (FIXTURES / name).read_text(encoding="utf-8")
    return extract.extract_rows(source, f"page {name}", 1, country, 2018)


def test_flat_table_rowspan_refs_and_templates():
    rows = {r["player_name"]: r for r in rows_from("flat_list.wiki")}
    assert rows["Ann Alpha"]["date"] == rows["Bo Beta"]["date"] == date(2018, 7, 1)
    assert rows["Bo Beta"]["player_link"] == "Bo Beta (footballer)"
    assert rows["Ann Alpha"]["from_link"] == "North Town F.C."
    # a reused named reference keeps its domain
    assert rows["Bo Beta"]["cited_domains"] == "example.org"
    assert rows["Flo Zeta"]["fee_amount"] == 27_500_000  # footnote not glued on
    assert rows["Di Delta"]["transfer_type"] == fees.LOAN
    validate_rows(extract.rows_frame(list(rows.values())))


def test_section_club_fills_the_missing_side():
    rows = rows_from("club_sections.wiki")
    incoming, loan_return, outgoing = rows
    assert (incoming["to_name"], incoming["side"]) == ("South City", "buyer")
    assert (outgoing["from_name"], outgoing["side"]) == ("North Town", "seller")
    assert loan_return["transfer_type"] == fees.LOAN_RETURN


def test_same_deal_on_three_tables_is_one_record_not_a_sum():
    rows = extract.rows_frame(rows_from("flat_list.wiki") + rows_from("club_sections.wiki"))
    deals, conflicts = build_deals(attach_ids(rows, QIDS), RATES)
    ann = deals[deals["player_id"] == "Q1"]
    assert len(ann) == 1
    record = ann.iloc[0]
    assert record["source_rows"] == 3
    # £2.5m at 0.8 GBP per EUR = €3.125m, versus €2.8m twice: 11.6% apart
    assert "fee_value_conflict" in record["conflicts"]
    assert pd.isna(record["fee_eur"])
    assert len(conflicts[conflicts["transfer_id"] == record["transfer_id"]]) == 3
    assert record["transfer_type"] == fees.PERMANENT_PAID
    validate_deals(deals)


def test_undisclosed_and_free_have_no_fee():
    rows = attach_ids(extract.rows_frame(rows_from("flat_list.wiki")), QIDS)
    deals, _ = build_deals(rows, RATES)
    without = deals[deals["transfer_type"] != fees.PERMANENT_PAID]
    assert len(without) == 2
    assert without["fee_eur"].isna().all()
    assert "loan" not in set(deals["transfer_type"])


def _row(**changes):
    base = {
        "player_id": "Q1", "player_name": "Ann Alpha", "player_link": "Ann Alpha",
        "window_year": 2018, "date": date(2018, 7, 1), "from_id": "Q10", "from_name": "N",
        "to_id": "Q20", "to_name": "S", "transfer_type": fees.PERMANENT_PAID,
        "fee_amount": 10_000_000, "currency": "EUR", "qualifier": "exact",
        "itemised_addons": False, "cited_domains": "example.org", "list_country": "x",
        "source_page": "p", "revid": 1, "row_index": 1, "fee_text": "x",
    }  # fmt: skip
    return base | changes


def test_small_differences_merge_and_large_ones_are_recorded():
    close, _ = merge_rows([_row(), _row(fee_amount=10_500_000)], RATES)
    assert close["fee_eur"] == 10_250_000
    assert close["conflicts"] == ""
    far, issues = merge_rows([_row(), _row(fee_amount=15_000_000)], RATES)
    assert far["fee_eur"] is None
    assert far["conflicts"] == "fee_value_conflict"
    assert len(issues) == 2
    free, _ = merge_rows([_row(), _row(transfer_type=fees.FREE, fee_amount=None)], RATES)
    assert "paid_vs_free" in free["conflicts"]


def test_two_moves_in_one_window_stay_separate():
    rows = pd.DataFrame([_row(), _row(from_id="Q20", to_id="Q30", row_index=2)])
    rows["date"] = rows["date"].astype(object)
    deals, _ = build_deals(rows, RATES)
    assert len(deals) == 2


def test_exchange_rate_is_from_the_month_before():
    deal, _ = merge_rows([_row(currency="GBP", fee_amount=8_000_000)], RATES)
    assert deal["fee_eur"] == 10_000_000  # June rate 0.8, not any later rate


def test_exclusion_reasons():
    deal, _ = merge_rows([_row()], RATES)
    deal |= {"dob": "1995-01-01", "age": 23.5, "is_footballer": True}
    assert exclusion_reason(deal, ["transfermarkt."]) is None
    cases = {
        "excluded_citation_domain": {"cited_domains": "transfermarkt.de"},
        "bound_or_range_not_a_point_value": {"qualifier": "lower_bound"},
        "date_outside_summer_window": {"date": date(2018, 1, 31)},
        "fixed_plus_addons_definition": {"itemised_addons": True},
        "no_citation": {"has_citation": False},
        "club_missing": {"to_id": None},
        "identity_unverified": {"is_footballer": False},
        "player_not_identified": {"player_id": "name:ann alpha"},
        "date_of_birth_missing": {"dob": None},
        "implausible_age": {"age": 12.0},
        "conflicting_sources": {"conflicts": "fee_value_conflict"},
        "not_a_disclosed_paid_transfer": {"transfer_type": fees.FREE},
    }
    for reason, change in cases.items():
        assert exclusion_reason(deal | change, ["transfermarkt."]) == reason


def test_sensitivity_flags_admit_addons_and_uncited_rows_only():
    deal, _ = merge_rows([_row(itemised_addons=True, cited_domains="")], RATES)
    deal |= {"dob": "1995-01-01", "age": 23.5, "is_footballer": True}
    assert exclusion_reason(deal, []) == "fixed_plus_addons_definition"
    assert exclusion_reason(deal, [], allow_addons=True, allow_uncited=True) is None


def test_deal_listed_again_the_next_year_is_flagged():
    deals = pd.DataFrame(
        {
            "transfer_id": ["a", "b", "c"],
            "transfer_type": [fees.PERMANENT_PAID] * 3,
            "player_id": ["Q1", "Q1", "Q1"],
            "from_id": ["Q10", "Q10", "Q10"],
            "to_id": ["Q20", "Q20", "Q20"],
            "window_year": [2017, 2018, 2020],
            "fee_eur": [180e6, 180e6, 180e6],
        }
    )
    assert repeated_listings(deals) == {"b"}


def test_rows_far_apart_in_date_are_recorded_as_a_conflict():
    deal, _ = merge_rows([_row(), _row(date=date(2018, 9, 1))], RATES)
    assert "date_conflict" in deal["conflicts"]


def test_club_history_uses_only_earlier_windows():
    deals = pd.DataFrame(
        {
            "to_id": ["A", "A", "A"],
            "from_id": ["B", "C", "D"],
            "window_year": [2016, 2017, 2017],
            "fee_eur": [1e6, 9e6, 5e6],
        }
    )
    out = add_club_history(deals, pd.Series([True, True, True]))
    assert out["dest_prior_paid_count"].tolist() == [0, 1, 1]
    assert out["dest_prior_median_fee"].tolist()[1:] == [1e6, 1e6]
    assert pd.isna(out["dest_prior_median_fee"][0])


def test_schema_rejects_a_zero_filled_undisclosed_fee():
    frame = extract.rows_frame(rows_from("flat_list.wiki"))
    frame.loc[frame["transfer_type"] == fees.PERMANENT_UNDISCLOSED, "fee_amount"] = 0.0
    with pytest.raises(SchemaError):
        validate_rows(frame)
