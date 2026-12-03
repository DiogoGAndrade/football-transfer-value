"""The committed site against the committed reports. No local data is needed."""

import json
import re
from html.parser import HTMLParser

import pytest

from transfer_value import config, disclosure, site_export

SITE = config.ROOT / "site"
HTML = (SITE / "index.html").read_text(encoding="utf-8")
SCRIPT = (SITE / "app.js").read_text(encoding="utf-8")
DATA = site_export.from_javascript((SITE / "data.js").read_text(encoding="utf-8"))


def report(name: str) -> str:
    return (config.REPORTS / name).read_text(encoding="utf-8")


# The page is held to the publishable form of the results.
RESULT = disclosure.public_results(json.loads(report("final_results.json")))
SELECTION = json.loads(report("model_selection.json"))


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.values: list[str] = []
        self.ids: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "data-v" in attributes:
            self.values.append(attributes["data-v"])
        if "id" in attributes:
            self.ids.append(attributes["id"])
        for name in ("href", "src"):
            if name in attributes:
                self.links.append((tag, attributes[name]))

    def handle_data(self, data):
        self.text.append(data)


PAGE = Page()
PAGE.feed(HTML)
TEXT = " ".join(" ".join(PAGE.text).split())


def test_every_number_the_page_asks_for_exists():
    assert PAGE.values
    assert not set(PAGE.values) - set(DATA["values"])


def test_result_numbers_are_not_typed_into_the_page():
    # Fixed facts that are definitions or come from an audit, each checked below.
    allowed = (
        r"CC BY-SA 4\.0|CC BY 4\.0|CC0",
        r"\b20[12]\d\b",
        r"\b(80|90|95)%",
        r"€1m|€40m",
        r"\b31 May\b|\b30 days\b",
        r"Scientific Data 6 ?, 236",
        r"sections? \d( and \d)?",
        r"differences of about 0\.1",
        r"\b3 of 57\b|\b498\b",
    )
    remaining = TEXT
    for pattern in allowed:
        remaining = re.sub(pattern, "", remaining)
    digits = re.finditer(r"\d", remaining)
    assert [remaining[max(0, m.start() - 20) : m.end() + 20] for m in digits] == []


def test_audit_facts_typed_into_the_page_match_the_audit():
    audit = report("extraction_audit.md")
    assert "three of 57 amounts could be confirmed" in audit
    assert "498 of the\n  1,458 primary rows cite only the BBC" in audit


def test_data_file_matches_the_committed_results():
    primary = RESULT["primary"]
    rebuilt = site_export._models(RESULT, SELECTION)
    assert DATA["models"] == rebuilt
    for variant, name in RESULT["selected"].items():
        assert DATA["intervals"][variant] == RESULT["results"][name]["intervals"]
        assert DATA["importance"][variant] == RESULT["importance"][name]
        assert DATA["coverage_by_group"][variant] == RESULT["coverage_by_group"][name]
    assert DATA["values"]["primary_log_mae"] == f"{RESULT['results'][primary]['log_mae']:.2f}"
    assert DATA["values"]["code_commit"] == RESULT["code_commit"][:7]


def test_report_tables_in_the_data_file_match_the_reports():
    bias = report("cohort_and_selection_bias.md")
    assert DATA["funnel"] == site_export.markdown_table(bias, "## 1. Funnel")
    assert DATA["splits"] == site_export.markdown_table(
        report("final_evaluation.md"), "## 1. Splits"
    )
    assert f"Only {DATA['values']['disclosed_share']} of non-free" in bias


def test_prediction_aggregates_match_the_reports():
    assert report("site_aggregates.md") == site_export.aggregates_report(DATA)
    evaluation = report("final_evaluation.md")
    for variant, rows in DATA["outside"].items():
        for r in rows:
            above, below = ("–" if r[k] is None else r[k] for k in ("above", "below"))
            line = f"| {variant} | {r['interval']} | {r['inside']} | {above} | {below} |"
            assert line in evaluation
    shares = DATA["closeness"][DATA["meta"]["primary_variant"]]
    assert "| " + " | ".join(f"{v:.0%}" for v in shares.values()) + " |" in evaluation


def test_no_small_count_is_published():
    smallest = DATA["meta"]["min_cell"]
    holdout = RESULT["counts"]["holdout"]

    def safe(count):
        return count is None or count == 0 or count >= smallest

    for variant, bins in DATA["ratio_bins"].items():
        assert all(safe(b["n"]) for b in bins)
        assert sum(b["n"] is None for b in bins) != 1  # a lone gap could be filled in
        assert all(safe(r[k]) for r in DATA["outside"][variant] for k in ("above", "below"))
        for item in DATA["intervals"][variant]:
            for share in (item["below_lower"], item["above_upper"]):
                assert share is None or safe(round(share * holdout))
        for row in DATA["coverage_by_group"][variant]:
            if row["coverage"] is not None:
                assert safe(round(row["n"] * (1 - row["coverage"])))
        groups = {r["group"] for r in DATA["subgroups"][variant]}
        for group in groups:
            shown = [r["n"] for r in DATA["subgroups"][variant] if r["group"] == group]
            assert all(safe(n) for n in shown) and safe(holdout - sum(shown))
    assert "matrix" not in DATA


def test_withheld_coverage_cannot_be_worked_back():
    for variant, rows in DATA["coverage_by_group"].items():
        for level in DATA["meta"]["levels"]:
            for group in ("season", "reported fee band"):
                cells = [r for r in rows if r["group"] == group and r["level"] == level]
                assert sum(r["coverage"] is None for r in cells) != 1, (variant, group, level)


@pytest.mark.parametrize("source", [HTML, SCRIPT])
def test_wording_never_passes_a_verdict_on_a_deal(source):
    banned = r"over-?paid|under-?paid|over-?priced|under-?priced|over-?valued|under-?valued"
    assert not re.search(banned + r"|mispriced", source, re.IGNORECASE)


def test_page_states_the_question_is_not_answered():
    assert "Does the transfer market misprice players?" in TEXT
    assert "This study does not answer that." in TEXT
    assert "reported fee" in TEXT
    assert "above model expectation" in TEXT and "below model expectation" in TEXT


def test_page_loads_nothing_from_the_network():
    loaded = [url for tag, url in PAGE.links if tag != "a"]
    assert loaded and not [u for u in loaded if "//" in u]
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon", SCRIPT)


def test_navigation_points_at_sections_that_exist():
    targets = [url[1:] for tag, url in PAGE.links if tag == "a" and url.startswith("#")]
    assert targets and not set(targets) - set(PAGE.ids)
    assert len(PAGE.ids) == len(set(PAGE.ids))
