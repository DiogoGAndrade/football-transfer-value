"""Cohort funnel, selection bias, temporal availability and the audit sample.

None of this reads a model result. Fee levels are never summarised for the
holdout windows; only counts, shares and missingness are.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, modelling
from .features import CAREER_NUMERIC, model_matrix
from .fees import FREE, PERMANENT_PAID, PERMANENT_UNDISCLOSED
from .quality import split_names, table

SPLIT_ORDER = ["train", "validation", "calibration", "holdout"]
# First failing rule wins, so the funnel subtracts them in this order.
REASON_ORDER = [
    "excluded_citation_domain",
    "conflicting_sources",
    "bound_or_range_not_a_point_value",
    "fixed_plus_addons_definition",
    "no_citation",
    "no_transfer_date",
    "date_outside_summer_window",
    "player_not_identified",
    "club_missing",
    "identity_unverified",
    "date_of_birth_missing",
    "implausible_age",
    "repeat_listing_of_earlier_deal",
    "identity_birth_date_mismatch",
    "announced_before_cutoff",
]
AUDIT_SEED = 20261204

FEATURES = [
    # name, original source, reference period, available from, transformation, missing
    ("age", "Wikidata date of birth", "static", "birth", "years at 31 May of the window year",
     "row excluded if no single day-precision date"),
    ("window_year", "list page title", "static", "before the window", "calendar year", "never"),
    ("origin_country, dest_country", "Wikidata P17 (UK split by ground or office)", "static",
     "club's existence", "category", "category 'missing'"),
    ("origin_big5, dest_big5", "derived from club country", "static", "club's existence",
     "flag", "false if the country is unknown"),
    ("*_prior_paid_per_window", "primary-cohort deals of the club", "earlier windows only",
     "end of the previous window", "count divided by earlier windows", "zero means none listed"),
    ("*_prior_median_log_fee", "primary-cohort deals of the club", "earlier windows only",
     "end of the previous window", "log of median fee", "missing if no earlier deal"),
    ("position_group", "player article infobox", "as of the cut-off", "revision timestamp",
     "first listed position", "category 'missing'"),
    ("career_apps, career_goals", "player article infobox", "senior spells up to the cut-off",
     "revision timestamp", "sum, only if every spell has a number", "missing"),
    ("goals_per_app", "as above", "as above", "revision timestamp", "goals / appearances",
     "missing"),
    ("latest_spell_apps, latest_spell_goals", "player article infobox",
     "last senior spell before the move", "revision timestamp", "as printed", "missing"),
    ("senior_spells, parent_clubs", "player article infobox", "up to the cut-off",
     "revision timestamp", "count of rows (parent: not loans)", "missing"),
    ("years_since_debut", "player article infobox", "up to the cut-off", "revision timestamp",
     "cut-off year minus first start year", "missing"),
    ("national_caps", "player article infobox", "up to the cut-off", "revision timestamp",
     "sum of senior national rows", "missing if a listed team has no number"),
]  # fmt: skip


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = pd.read_csv(config.INTERIM / "list_rows.csv")
    deals = pd.read_csv(config.PROCESSED / "transfers.csv")
    deals["split"] = deals["window_year"].map(split_names())
    deals["primary"] = deals["exclusion_reason"].isna()
    return rows, deals


def _pct(value: float) -> str:
    return "–" if pd.isna(value) else f"{value:.1%}"


# --- funnel and selection bias ---------------------------------------------


def funnel(rows: pd.DataFrame, deals: pd.DataFrame) -> pd.DataFrame:
    paid_rows = rows[rows["transfer_type"] == PERMANENT_PAID]
    paid = deals[deals["transfer_type"] == PERMANENT_PAID]
    steps = [
        ("table rows parsed", len(rows)),
        ("– rows: loans and loan returns", rows["transfer_type"].str.startswith("loan").sum()),
        ("– rows: free", (rows["transfer_type"] == FREE).sum()),
        ("– rows: undisclosed", (rows["transfer_type"] == PERMANENT_UNDISCLOSED).sum()),
        ("– rows: numeric permanent fee", len(paid_rows)),
        (
            "– rows: other (exchange, non-market, unknown)",
            rows["transfer_type"].isin(["exchange", "non_market", "unknown"]).sum(),
        ),
        ("unique permanent-transfer records (paid, undisclosed, free)", len(deals)),
        ("– unique free", (deals["transfer_type"] == FREE).sum()),
        ("– unique undisclosed", (deals["transfer_type"] == PERMANENT_UNDISCLOSED).sum()),
        ("unique deals with a numeric fee", len(paid)),
    ]
    remaining = len(paid)
    for reason in REASON_ORDER:
        lost = int((paid["exclusion_reason"] == reason).sum())
        remaining -= lost
        steps.append((f"after removing {reason} (−{lost})", remaining))
    primary = deals[deals["primary"]]
    if remaining != len(primary):
        raise ValueError("an exclusion reason is missing from REASON_ORDER")
    steps += [
        ("primary cohort (model rows)", len(primary)),
        ("– distinct players", primary["player_id"].nunique()),
        ("– rows with a pre-cut-off career table", (primary["history_status"] == "ok").sum()),
        ("wider sensitivity cohort", deals["sensitivity_reason"].isna().sum()),
    ]
    return pd.DataFrame(steps, columns=["stage", "count"])


def _rates(frame: pd.DataFrame, by: pd.Series, name: str) -> pd.DataFrame:
    """Disclosure among non-free permanent deals and inclusion among disclosed ones."""
    scope = frame.assign(group=by.astype(str))
    out = []
    for value, group in scope.groupby("group"):
        non_free = group[group["transfer_type"].isin([PERMANENT_PAID, PERMANENT_UNDISCLOSED])]
        paid = group[group["transfer_type"] == PERMANENT_PAID]
        out.append(
            {
                name: value,
                "non-free deals": len(non_free),
                "fee disclosed": _pct((non_free["transfer_type"] == PERMANENT_PAID).mean()),
                "disclosed deals": len(paid),
                "in primary cohort": _pct(paid["primary"].mean()),
                "primary rows": int(group["primary"].sum()),
            }
        )
    return pd.DataFrame(out)


def compare(first: pd.DataFrame, second: pd.DataFrame, labels: tuple[str, str]) -> pd.DataFrame:
    """Shared characteristics of two groups, with standardised differences."""
    measures = {
        "age at 31 May": lambda f: f["age_at_reference"],
        "destination in a big-five league": lambda f: f["dest_big5"].astype(float),
        "origin in a big-five league": lambda f: f["origin_big5"].astype(float),
        "Wikipedia language editions today": lambda f: f["sitelinks_current"],
        "window year": lambda f: f["window_year"],
        "deals listed for the destination club": lambda f: f["dest_club_deals"],
        "goalkeeper": lambda f: (f["wikidata_position_group"] == "GK").astype(float),
        "forward": lambda f: (f["wikidata_position_group"] == "FW").astype(float),
    }
    out = []
    for name, get in measures.items():
        a, b = get(first).astype(float).dropna(), get(second).astype(float).dropna()
        pooled = np.sqrt((a.var() + b.var()) / 2)
        out.append(
            {
                "characteristic": name,
                labels[0]: round(float(a.mean()), 2),
                labels[1]: round(float(b.mean()), 2),
                "standardised difference": round(float((a.mean() - b.mean()) / pooled), 2)
                if pooled > 0
                else 0.0,
            }
        )
    return pd.DataFrame(out)


def selection_report(rows: pd.DataFrame, deals: pd.DataFrame) -> str:
    involved = pd.concat([deals["from_id"], deals["to_id"]]).value_counts()
    deals = deals.assign(dest_club_deals=deals["to_id"].map(involved))
    non_free = deals[deals["transfer_type"].isin([PERMANENT_PAID, PERMANENT_UNDISCLOSED])]
    paid = deals[deals["transfer_type"] == PERMANENT_PAID]
    undisclosed = deals[deals["transfer_type"] == PERMANENT_UNDISCLOSED]
    primary = deals[deals["primary"]]
    dropped = paid[~paid["primary"]]
    sample = deals[deals["bias_sample"]]

    out = [
        "# Cohort and selection bias",
        "",
        "Generated by `python scripts/audit.py`. Counts only; no model result and no",
        "holdout fee level appears here.",
        "",
        "## 1. Funnel",
        "",
        table(funnel(rows, deals)),
        "",
        "## 2. Primary cohort by split",
        "",
    ]
    by_split = primary.groupby("split").agg(
        rows=("transfer_id", "size"),
        players=("player_id", "nunique"),
        with_career_table=("history_status", lambda s: int((s == "ok").sum())),
    )
    out += [table(by_split.reindex(SPLIT_ORDER), "split")]

    out += ["", "## 3. Who publishes a fee, and who is kept", ""]
    ages = pd.cut(
        deals["age_at_reference"],
        modelling.AGE_EDGES,
        right=False,
        labels=modelling.AGE_LABELS,
    ).astype(object)
    sitelinks = pd.qcut(
        deals["sitelinks_current"].rank(method="first"), 4, labels=["1 (few)", "2", "3", "4 (many)"]
    ).astype(object)
    volume = pd.qcut(
        deals["dest_club_deals"].rank(method="first"), 4, labels=["1 (few)", "2", "3", "4 (many)"]
    ).astype(object)
    groups = [
        ("season", deals["season"]),
        ("national list", deals["list_countries"].str.split(";").str[0]),
        ("destination country (top)", _top(deals["dest_country"], 12)),
        ("age group", ages.fillna("unknown")),
        ("position (current Wikidata)", deals["wikidata_position_group"].fillna("unknown")),
        ("player prominence quartile", sitelinks.fillna("unknown")),
        ("destination club listing-volume quartile", volume.fillna("unknown")),
    ]
    for name, by in groups:
        out += [f"### By {name}", "", table(_rates(deals, by, name)), ""]
    out += [
        "Prominence is the number of Wikipedia language editions **today**. It reflects",
        "later careers, so it describes the sample and is never a model input.",
        "",
        "## 4. Included against excluded",
        "",
        "A standardised difference above about 0.1 is a noticeable imbalance.",
        "",
        "### Disclosed fee against undisclosed",
        "",
        table(compare(paid, undisclosed, ("disclosed", "undisclosed"))),
        "",
        "### Disclosed deals: kept against dropped by the cohort rules",
        "",
        table(compare(primary, dropped, ("kept", "dropped"))),
        "",
        "## 5. Article richness: disclosed against undisclosed",
        "",
        f"A seeded sample of {len(sample)} undisclosed deals had their pre-window articles",
        "read in the same way as the primary cohort.",
        "",
    ]
    richness = []
    for label, frame in (("primary cohort", primary), ("undisclosed sample", sample)):
        richness.append(
            {
                "group": label,
                "n": len(frame),
                "article existed at cut-off": _pct(
                    (frame["history_status"] != "no_article_before_cutoff").mean()
                ),
                "career table": _pct((frame["history_status"] == "ok").mean()),
                "career appearances complete": _pct(frame["career_apps"].notna().mean()),
                "position given": _pct(frame["position_group"].notna().mean()),
                "median language editions today": frame["sitelinks_current"].median(),
            }
        )
    out += [table(pd.DataFrame(richness))]
    out += [
        "",
        "## 6. What this limits",
        "",
        f"- Only {_pct((non_free['transfer_type'] == PERMANENT_PAID).mean())} of non-free",
        "  permanent deals have a published amount. Results describe *disclosed* fees.",
        "- Nothing here shows that the model would be right for undisclosed or free",
        "  transfers, and it is not offered for them.",
        "- Disclosure is strongly selective. Among non-free deals it is far more",
        "  common for players who are prominent today, and it differs greatly",
        "  between national lists and buying countries (section 3). The model",
        "  learns from that group.",
        "- Prominence today partly reflects what happened after the transfer, so it",
        "  shows who is in the sample, not why a fee was published.",
        "- Players in the undisclosed sample also have thinner articles (section 5):",
        "  their inputs would be missing more often.",
        "- Older windows lose many more disclosed deals to the citation rule, so the",
        "  training years are a filtered sample in a different way from later years.",
        "- Which national lists have a fee column changes by year, so the league mix",
        "  of each split differs.",
    ]
    return "\n".join(out) + "\n"


def _top(series: pd.Series, n: int) -> pd.Series:
    keep = series.value_counts().head(n).index
    return series.where(series.isin(keep), "other or unknown")


# --- temporal availability --------------------------------------------------


def temporal_checks(deals: pd.DataFrame) -> dict:
    """Hard checks raise; the rest are counts for the report."""
    primary = deals[deals["primary"]]
    history = primary.dropna(subset=["history_timestamp"])
    revision = pd.to_datetime(history["history_timestamp"].str[:10])
    cutoff = pd.to_datetime(history["feature_cutoff"])
    moved = pd.to_datetime(history["date"])
    if (revision > cutoff).any():
        raise ValueError("an article revision is later than its cut-off")
    if ((moved - cutoff).dt.days < 30).any():
        raise ValueError("a cut-off is closer than 30 days to the transfer")
    stats = pd.to_datetime(history["stats_reference_date"], errors="coerce")
    linked = primary["destination_linked_in_article"].astype(str) == "True"
    removed = primary["destination_spell_removed"].astype(str) == "True"
    return {
        "article revisions used": len(history),
        "revision later than cut-off": 0,
        "minimum days, revision to transfer": int((moved - revision).dt.days.min()),
        "median days, revision to transfer": float((moved - revision).dt.days.median()),
        "median days, revision to cut-off": float((cutoff - revision).dt.days.median()),
        "rows with a statistics date in the infobox": int(stats.notna().sum()),
        "statistics dated after the cut-off": int((stats > cutoff).sum()),
        "median days, statistics date to cut-off": float((cutoff - stats).dt.days.median()),
        "destination club spell removed before counting": int(removed.sum()),
        "article links the destination club (any reason)": int(linked.sum()),
        "share linking the destination": _pct(float(linked.mean())),
    }


def announcements(deals: pd.DataFrame) -> pd.DataFrame:
    """Disclosed deals affected by what was already known at the cut-off."""
    paid = deals[deals["transfer_type"] == PERMANENT_PAID]
    groups = {
        "removed from the primary cohort: move already agreed": paid["exclusion_reason"]
        == "announced_before_cutoff",
        "kept in the primary cohort: loan with an option to buy": paid["primary"]
        & (paid["announcement_status"] == "option_loan_at_buyer"),
    }
    out = []
    for label, mask in groups.items():
        # By split, some of these counts would be very small, so only two periods.
        held_out = int((paid[mask]["split"] == "holdout").sum())
        total = int(mask.sum())
        row = {"group": label, "all": total}
        row |= {"2015–2023": total - held_out, "holdout": held_out}
        out.append(row)
    return pd.DataFrame(out)


def temporal_report(deals: pd.DataFrame) -> str:
    primary = deals[deals["primary"]]
    checks = temporal_checks(deals)
    out = [
        "# Temporal feature-availability audit",
        "",
        "Generated by `python scripts/audit.py`.",
        "",
        "## 1. Cut-off",
        "",
        "For a transfer in window year *Y* recorded on date *D*, article features come",
        "from the last revision at or before **min(31 May Y, D − 30 days)**. A",
        "permanent spell at the buying club that starts in the cut-off year is removed.",
        "Only infobox numbers and position are read, never article text.",
        "",
        "## 2. Features",
        "",
    ]
    columns = ["feature", "source", "reference period", "available from", "transformation"]
    out += [table(pd.DataFrame(FEATURES, columns=[*columns, "missingness"])), ""]
    out += [
        "## 3. Moves already known at the cut-off",
        "",
        "A date buffer does not catch moves agreed months ahead, and a text screen",
        "showed that many were. Every article whose pre-cut-off text mentions a",
        "signing or agreement near the buying club (205 articles) was then read, and",
        "the result is recorded in `configs/announcement_review.csv` (private, not",
        "published), tied to the article revision. Deals with an agreed, announced or",
        "obligatory permanent move at the cut-off, or whose infobox already showed the",
        "spell, are removed from **both** cohorts.",
        "",
        table(announcements(deals)),
        "",
        "Loans with only an *option* to buy are kept: the move was not yet decided,",
        "although a price may have been written into the loan. They are reported as",
        "their own subgroup.",
        "",
    ]
    out += ["## 4. Checks on the primary cohort", ""]
    out += [table(pd.DataFrame({"check": checks.keys(), "result": map(str, checks.values())}))]

    inputs = model_matrix(primary)
    missing = pd.DataFrame(
        {
            name: inputs[primary["split"] == name].replace("missing", np.nan).isna().mean()
            for name in SPLIT_ORDER
        }
    ).map(_pct)
    out += [
        "",
        "A statistics date later than the cut-off is the date the editor typed (for",
        "example a season end); the revision holding the numbers is itself earlier,",
        "so the numbers cannot include later matches.",
    ]
    out += ["", "## 5. Missing model inputs by split", "", table(missing, "input")]

    coverage = primary.groupby("split").agg(
        rows=("transfer_id", "size"),
        career_table=("history_status", lambda s: _pct((s == "ok").mean())),
        links_destination=(
            "destination_linked_in_article",
            lambda s: _pct((s.astype(str) == "True").mean()),
        ),
    )
    out += ["", "## 6. Coverage by split", "", table(coverage.reindex(SPLIT_ORDER), "split")]
    out += ["", "## 7. Status of the career history", ""]
    status = primary["history_status"].value_counts().rename("rows").to_frame()
    out += [table(status, "status")]
    out += [
        "",
        "## 8. Residual risks",
        "",
        "- The screen only finds what the article said. A move reported elsewhere",
        "  before the cut-off but not yet written into the article is missed, and so",
        "  may be a sentence without a year. Its recall was not measured.",
        "- Article statistics are the editor's latest numbers, which can lag.",
        "- A link to the buying club can be innocent (a former club, a past opponent).",
        "  Those rows are reported separately and a training run without them is part",
        "  of the pre-registered sensitivity runs.",
        "- Club countries are current Wikidata values. They do not change with a",
        "  transfer, but they are not historical snapshots.",
        "- List pages were edited after the transfers; fees for earlier windows may",
        "  have been added later than the window they describe.",
        f"- Career inputs missing: {', '.join(CAREER_NUMERIC)} stay missing when the",
        "  article has no complete number; nothing is inferred.",
    ]
    return "\n".join(out) + "\n"


# --- manual extraction audit sample ----------------------------------------


def audit_sample(deals: pd.DataFrame) -> pd.DataFrame:
    """A seeded sample: a simple random block plus targeted strata.

    Only the random block supports a statement about the primary cohort. The
    targeted strata look for particular failure modes.
    """
    deals = deals.sort_values("transfer_id")
    primary = deals[deals["primary"]]
    paid = deals[deals["transfer_type"] == PERMANENT_PAID]
    low, high = primary["fee_eur"].quantile([0.1, 0.9])
    reason = paid["exclusion_reason"]
    identity = ["player_not_identified", "identity_unverified", "identity_birth_date_mismatch"]
    strata = [
        ("random primary", primary, 24),
        ("high fee", primary[primary["fee_eur"] >= high], 5),
        ("low fee", primary[primary["fee_eur"] <= low], 5),
        ("non-euro fee", primary[primary["fee_currency"] != "EUR"], 4),
        ("merged from several rows", primary[primary["source_rows"] > 1], 4),
        ("excluded: add-ons", paid[reason == "fixed_plus_addons_definition"], 3),
        ("excluded: conflicting sources", paid[reason == "conflicting_sources"], 3),
        ("excluded: bound or range", paid[reason == "bound_or_range_not_a_point_value"], 2),
        ("excluded: no citation", paid[reason == "no_citation"], 3),
        ("excluded: identity", paid[reason.isin(identity)], 4),
        ("excluded: repeat listing", paid[reason == "repeat_listing_of_earlier_deal"], 2),
    ]
    taken: set[str] = set()
    picked = []
    for number, (name, frame, size) in enumerate(strata):
        pool = frame[~frame["transfer_id"].isin(taken)]
        chosen = pool.sample(min(size, len(pool)), random_state=AUDIT_SEED + number)
        taken |= set(chosen["transfer_id"])
        picked.append(chosen.assign(stratum=name, stratum_pool=len(pool)))
    columns = [
        "stratum", "stratum_pool", "transfer_id", "player_name", "player_link", "player_id",
        "dob", "from_name", "to_name", "date", "window_year", "fee_eur", "fee_currency",
        "fee_texts", "exclusion_reason", "source_pages", "source_revids", "has_citation",
        "cited_urls",
    ]  # fmt: skip
    return pd.concat(picked)[columns].reset_index(drop=True)


def run() -> None:
    rows, deals = load()
    config.REPORTS.mkdir(exist_ok=True)
    for name, text in (
        ("cohort_and_selection_bias.md", selection_report(rows, deals)),
        ("temporal_audit.md", temporal_report(deals)),
    ):
        (config.REPORTS / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote reports/{name}")
    sample = audit_sample(deals)
    sample.to_csv(config.PROCESSED / "manual_audit_sample.csv", index=False)
    print(f"audit sample: {len(sample)} records")
