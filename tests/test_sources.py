import json
from datetime import date
from pathlib import Path

import pandas as pd

from transfer_value.http import Manifest, min_interval, user_agent
from transfer_value.sources import ecb, player_history, wyscout

FIXTURES = Path(__file__).parent / "fixtures"


def test_career_features_ignore_youth_and_future_spells():
    source = (FIXTURES / "player.wiki").read_text(encoding="utf-8")
    features = player_history.career_features(source, date(2018, 5, 31))
    assert features["career_apps"] == 100  # the 2020 spell is after the cut-off
    assert features["career_goals"] == 20
    assert features["latest_spell_apps"] == 50
    assert features["senior_spells"] == 3
    assert features["parent_clubs"] == 2
    assert features["years_since_debut"] == 6
    assert features["national_caps"] == 3  # under-21 caps are not senior caps
    assert features["position_group"] == "FW"  # first listed position wins


def test_article_without_infobox_yields_missing_not_zero():
    features = player_history.career_features("Just text.", date(2018, 1, 1))
    assert features == {"has_infobox": False, "destination_linked_in_article": False}


def test_history_cutoff_is_before_the_window_and_before_the_deal():
    assert player_history.cutoff_for(date(2018, 8, 9), 2018) == date(2018, 5, 31)
    assert player_history.cutoff_for(date(2018, 3, 15), 2018) == date(2018, 2, 13)


def _infobox(*extra: str) -> str:
    lines = [
        "{{Infobox football biography",
        "| birth_date = {{birth date and age|1995|3|2|df=y}}",
        "| position = [[Defender (association football)|Defender]]",
        "| club-update = 23:30, 25 May 2018 (UTC)",
        "| years1 = 2014–2018 | clubs1 = [[East Rovers F.C.|East Rovers]]",
        "| caps1 = 80 | goals1 = 2",
        *extra,
        "}}",
    ]
    return chr(10).join(lines)


def test_pre_announced_destination_spell_is_removed():
    source = _infobox("| years2 = 2018– | clubs2 = [[South City F.C.|South City]] | caps2 = 0")
    leaked = player_history.career_features(source, date(2018, 5, 31))
    assert leaked["senior_spells"] == 2  # without knowing the buyer nothing can be removed
    clean = player_history.career_features(source, date(2018, 5, 31), ["South City"])
    assert clean["destination_spell_removed"] is True
    assert clean["destination_linked_in_article"] is True
    assert (clean["senior_spells"], clean["latest_spell_apps"]) == (1, 80)
    assert clean["infobox_dob"] == "1995-03-02"
    assert clean["stats_reference_date"] == "2018-05-25"


def test_loan_at_destination_before_purchase_is_kept():
    source = _infobox(
        "| years2 = 2018 | clubs2 = → [[South City F.C.|South City]] (loan)",
        "| caps2 = 12 | goals2 = 0",
    )
    features = player_history.career_features(source, date(2018, 5, 31), ["South City"])
    assert features["destination_spell_removed"] is False
    assert features["career_apps"] == 92


def test_a_missing_number_is_not_treated_as_zero():
    source = _infobox("| years2 = 2017 | clubs2 = [[West Town]] | caps2 = | goals2 =")
    features = player_history.career_features(source, date(2018, 5, 31))
    assert features["career_apps"] is None
    assert features["career_goals"] is None
    assert "goals_per_app" not in features


def test_club_names_compare_without_legal_form_but_stay_distinct():
    key = player_history.club_key
    assert key("South City F.C.") == key("South City")
    assert key("AC Northport") != key("Inter Northport")


def test_exchange_rates_load_and_convert():
    csv = chr(10).join(["KEY,CURRENCY,TIME_PERIOD,OBS_VALUE", "k,GBP,2017-12,0.88"])
    rates = ecb.load_rates(csv)
    assert ecb.previous_month(date(2018, 1, 15)) == "2017-12"
    assert ecb.to_eur(88, "GBP", date(2018, 1, 15), rates) == 100
    assert ecb.to_eur(5, "EUR", date(2018, 1, 15), rates) == 5


def test_lineup_minutes():
    match = {
        "teamsData": {
            "1": {
                "formation": {
                    "lineup": [{"playerId": 1, "goals": "2"}, {"playerId": 2, "goals": "null"}],
                    "bench": [{"playerId": 3, "goals": "0"}, {"playerId": 4, "goals": "0"}],
                    "substitutions": [{"playerIn": 3, "playerOut": 2, "minute": 60}],
                }
            }
        }
    }
    totals = wyscout.season_minutes([match])
    assert totals[1] == {"apps": 1, "minutes": 90, "goals": 2}
    assert totals[2]["minutes"] == 60
    assert totals[3]["minutes"] == 30
    assert 4 not in totals  # unused substitute


def test_player_matching_needs_birth_date_name_and_uniqueness():
    deals = pd.DataFrame(
        {"player_name": ["Ann Alpha", "Bo Beta"], "dob": ["1995-01-01", "1996-02-02"]}
    )
    players = pd.DataFrame(
        {
            "wy_id": [7, 8, 9],
            "dob": ["1995-01-01", "1996-02-02", "1996-02-02"],
            "tokens": [{"alpha"}, {"beta"}, {"beta"}],
        }
    )
    assert wyscout.match_players(deals, players) == [7, None]
    assert wyscout.unescape("Jos" + chr(92) + "u00e9") == "José"


def test_manifest_detects_altered_files(tmp_path):
    target = tmp_path / "a.txt"
    target.write_bytes(b"abc")
    manifest = Manifest(tmp_path / "manifest.json")
    manifest.record("a.txt", b"abc", "https://example.org", "v1", "CC0")
    manifest.save()
    assert json.loads((tmp_path / "manifest.json").read_text())["files"]["a.txt"]["bytes"] == 3
    assert manifest.verify(tmp_path) == []
    target.write_bytes(b"abd")
    assert manifest.verify(tmp_path) == ["fingerprint mismatch: a.txt"]


def test_unidentified_clients_stay_under_the_wikimedia_limit():
    url = "https://en.wikipedia.org/w/api.php"
    assert 60 / min_interval(url, "generic-bot/0.1") <= 10
    assert min_interval(url, "bot/0.1 (https://example.org/contact)") == 1.0
    assert min_interval("https://data-api.ecb.europa.eu/x", "generic-bot/0.1") == 1.0


def test_contact_details_go_to_wikimedia_only(monkeypatch):
    monkeypatch.setenv("TRANSFER_VALUE_USER_AGENT", "bot/0.1 (https://example.org/me)")
    assert "example.org/me" in user_agent("https://query.wikidata.org/sparql")
    assert "example.org/me" not in user_agent("https://data-api.ecb.europa.eu/x")
    assert "example.org/me" not in user_agent("https://ndownloader.figshare.com/files/1")
