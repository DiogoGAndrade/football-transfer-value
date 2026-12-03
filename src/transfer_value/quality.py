"""Automated data-quality report.

Fee statistics are computed on development windows only; for the final holdout
the report shows counts and missingness, never fee values.
"""

from __future__ import annotations

import tomllib

import pandas as pd

from . import config
from .cohort import normalise_name
from .disclosure import MIN_CELL
from .features import NUMERIC
from .fees import PERMANENT_PAID, PERMANENT_UNDISCLOSED
from .modelling import AGE_EDGES, AGE_LABELS
from .sources import wyscout


def table(frame: pd.DataFrame, index_name: str | None = None) -> str:
    """Markdown table without an extra dependency."""
    data = frame.copy()
    if index_name is not None:
        data.insert(0, index_name, data.index)

    def fmt(value) -> str:
        if isinstance(value, float):
            if pd.isna(value):
                return "–"
            return f"{value:,.0f}" if abs(value) >= 1000 or value == int(value) else f"{value:.2f}"
        return str(value)

    def row_line(cells) -> str:
        # Model names contain "|", which would otherwise start a new column.
        return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"

    lines = [row_line(map(str, data.columns))]
    lines.append("|" + "---|" * len(data.columns))
    for row in data.itertuples(index=False):
        lines.append(row_line(fmt(v) for v in row))
    return "\n".join(lines)


def split_names() -> dict[int, str]:
    settings = tomllib.loads((config.CONFIGS / "evaluation.toml").read_text(encoding="utf-8"))
    return {year: name for name, years in settings["splits"].items() for year in years}


def _counts(series: pd.Series, name: str) -> str:
    frame = series.value_counts().rename("n").to_frame()
    frame["share"] = (frame["n"] / frame["n"].sum()).map("{:.1%}".format)
    return table(frame, name)


def _disclosure(deals: pd.DataFrame, column: str) -> str:
    scope = deals[deals["transfer_type"].isin([PERMANENT_PAID, PERMANENT_UNDISCLOSED])]
    grouped = scope.groupby(column, dropna=False)["transfer_type"]
    frame = pd.DataFrame(
        {
            "permanent non-free deals": grouped.size(),
            "fee disclosed": grouped.apply(lambda s: f"{(s == PERMANENT_PAID).mean():.1%}"),
        }
    )
    return table(frame, column)


def official_crosscheck(deals: pd.DataFrame, official: pd.DataFrame) -> pd.DataFrame:
    """Set official disclosures beside the list records. Nothing is overwritten."""
    names = deals["player_name"].map(normalise_name)
    out = []
    for item in official.itertuples(index=False):
        wanted = set(normalise_name(item.player_name).split())
        match = deals[
            (deals["window_year"] == item.window_year)
            & names.map(lambda n, wanted=wanted: wanted <= set(n.split()))
        ]
        row = {"player": item.player_name, "window": item.window_year}
        row["official EUR m"] = item.official_fee_eur / 1e6
        if len(match) != 1:
            row |= {"list record": "not in cohort sources" if match.empty else "ambiguous"}
            row |= {"list EUR m": float("nan"), "difference": "–"}
        else:
            record = match.iloc[0]
            fee = record["fee_eur"]
            row["list record"] = record["transfer_type"]
            row["list EUR m"] = fee / 1e6 if pd.notna(fee) else float("nan")
            row["difference"] = f"{fee / item.official_fee_eur - 1:+.1%}" if pd.notna(fee) else "–"
        row["official definition"] = item.official_definition
        out.append(row)
    return pd.DataFrame(out)


CROSSCHECK = config.CONFIGS / "official_crosscheck.csv"  # private, not published


def crosscheck_report(deals: pd.DataFrame) -> str | None:
    """The named comparison, for local use. None when the private input is absent."""
    if not CROSSCHECK.exists():
        return None
    out = ["# Cross-check against official club disclosures", ""]
    out += ["Private. The source does not permit republication.", ""]
    out += [table(official_crosscheck(deals, pd.read_csv(CROSSCHECK)))]
    return "\n".join(out) + "\n"


def _list_combinations(series: pd.Series) -> pd.Series:
    """Group the rare combinations of national lists."""
    sizes = series.map(series.value_counts())
    return series.where(~sizes.lt(MIN_CELL), "other combinations")


def build() -> str:
    rows = pd.read_csv(config.INTERIM / "list_rows.csv")
    coverage = pd.read_csv(config.INTERIM / "page_coverage.csv")
    conflicts_path = config.INTERIM / "conflicts.csv"
    conflicts = pd.read_csv(conflicts_path)
    deals = pd.read_csv(config.PROCESSED / "transfers.csv")
    names = split_names()
    deals["split"] = deals["window_year"].map(names)
    deals["age_band"] = pd.cut(
        deals["age_at_reference"], AGE_EDGES, right=False, labels=AGE_LABELS
    )
    usable = deals[deals["exclusion_reason"].isna()]
    development = usable[usable["split"] != "holdout"]
    paid = deals[deals["transfer_type"] == PERMANENT_PAID]

    out: list[str] = ["# Data quality report", ""]
    out += [
        "Generated by `python scripts/quality_report.py`. Source: pinned Wikipedia",
        "transfer lists (CC BY-SA 4.0), Wikidata (CC0), ECB rates, Wyscout open data",
        "(CC BY 4.0). Fee statistics exclude the final holdout windows.",
        "",
        "## 1. Sample size",
        "",
        f"- Table rows parsed: **{len(rows):,}**",
        f"- Deduplicated permanent-transfer records (paid, undisclosed, free): **{len(deals):,}**",
        f"- Deals with a disclosed paid fee: **{len(paid):,}**",
        f"- Primary modelling cohort: **{len(usable):,}**",
        f"- Wider sensitivity cohort (adds add-on fixed parts and uncited fees): "
        f"**{int(deals['sensitivity_reason'].isna().sum()):,}**",
        "",
        "### Usable deals by split",
        "",
    ]
    split_table = usable.groupby("split").agg(
        deals=("transfer_id", "size"), players=("player_id", "nunique")
    )
    out += [table(split_table.reindex(["train", "validation", "calibration", "holdout"]), "split")]

    out += ["", "### Why disclosed or other records were not used", ""]
    excluded = deals.loc[deals["exclusion_reason"].notna(), "exclusion_reason"]
    out += [_counts(excluded, "reason")]

    out += ["", "## 2. Temporal coverage", ""]
    yearly = deals.groupby("window_year").agg(
        records=("transfer_id", "size"),
        paid=("transfer_type", lambda s: int((s == PERMANENT_PAID).sum())),
        usable=("exclusion_reason", lambda s: int(s.isna().sum())),
    )
    out += [table(yearly, "window")]

    out += ["", "### Page coverage (rows parsed per list and window)", ""]
    pivot = coverage.pivot(index="list_country", columns="window_year", values="rows")
    status = coverage.pivot(index="list_country", columns="window_year", values="status")
    shown = pivot.astype(object)
    shown[status == "page_missing"] = "missing"
    shown[status == "no_fee_table"] = "no fees"
    out += [table(shown, "list")]
    out += [
        "",
        "German and French lists are squad lists without a fee column and are not",
        "configured as sources at all.",
    ]

    out += ["", "## 3. Fee-type distribution (table rows, before deduplication)", ""]
    out += [_counts(rows["transfer_type"], "transfer type")]
    paid_rows = rows[rows["transfer_type"] == PERMANENT_PAID]
    out += ["", "### Paid rows: currency", "", _counts(paid_rows["currency"], "currency")]
    out += ["", "### Paid rows: amount qualifier", "", _counts(paid_rows["qualifier"], "qualifier")]
    out += [f"\nPaid rows with itemised add-ons: {int(paid_rows['itemised_addons'].sum())}."]

    out += ["", "### Fee level, usable development deals (nominal EUR)", ""]
    level = development.groupby("window_year")["fee_eur"].describe()[
        ["count", "25%", "50%", "75%"]
    ]
    out += [table(level, "window")]

    out += ["", "## 4. Duplicates and conflicting sources", ""]
    merged = int((deals["source_rows"] > 1).sum())
    out += [
        f"- Records built from more than one row: {merged:,} "
        f"({int(deals['source_rows'].sum() - len(deals)):,} duplicate rows merged, none summed).",
        f"- Records with a recorded disagreement: {int(deals['conflicts'].notna().sum()):,} "
        f"({len(conflicts):,} source rows kept in `data/interim/conflicts.csv`).",
        "",
    ]
    issues = deals["conflicts"].dropna().str.split(";").explode()
    out += [_counts(issues, "disagreement")] if len(issues) else []

    out += ["", "## 5. Source coverage", ""]
    cited = usable["has_citation"].mean()
    out += [f"- Usable deals with at least one citation: {cited:.1%}."]
    excluded_domain = int((deals["exclusion_reason"] == "excluded_citation_domain").sum())
    out += [f"- Deals excluded for citing an excluded domain: {excluded_domain}.", ""]
    domains = usable["cited_domains"].dropna().str.split(";").explode().value_counts().head(12)
    out += [table(domains.rename("usable deals").to_frame(), "cited domain")]
    out += ["", "### Usable deals by national list", ""]
    out += [_counts(_list_combinations(usable["list_countries"]), "list(s)")]

    out += ["", "## 6. Join rates (disclosed paid deals)", ""]
    joins = {
        "player Wikidata id": paid["player_id"].astype(str).str.startswith("Q").mean(),
        "date of birth": paid["dob"].notna().mean(),
        "origin club id": paid["from_id"].astype(str).str.startswith("Q").mean(),
        "destination club id": paid["to_id"].astype(str).str.startswith("Q").mean(),
        "origin country": paid["origin_country"].notna().mean(),
        "destination country": paid["dest_country"].notna().mean(),
    }
    out += [
        table(pd.DataFrame({"join": joins.keys(), "rate": [f"{v:.1%}" for v in joins.values()]}))
    ]  # noqa: E501
    out += ["", "### Pre-transfer career history (primary cohort)", ""]
    out += [_counts(usable["history_status"], "status")]
    out += ["", _counts(usable["position_group"].fillna("missing"), "position (pre-cut-off)")]

    if wyscout.cache_path("matches.zip").exists():
        audit = wyscout.join_audit(deals)
        out += ["", "### Wyscout 2017/18 join audit (summer 2018 paid deals)", ""]
        out += [table(pd.DataFrame({"measure": audit.keys(), "value": audit.values()}))]
        out += [
            "",
            "Only one season of line-ups exists in that source, so it supports a single",
            "window and cannot feed a chronologically split model.",
        ]

    out += ["", "## 7. Missingness of model inputs (usable deals, by split)", ""]
    inputs = NUMERIC + [
        "dest_prior_median_fee",
        "origin_prior_median_fee",
        "position_group",
        "origin_country",
        "dest_country",
    ]
    missing = pd.DataFrame(
        {
            name: usable[usable["split"] == name][inputs].isna().mean().map("{:.1%}".format)
            for name in ["train", "validation", "calibration", "holdout"]
        }
    )
    out += [table(missing, "input")]
    out += ["", "Contract length, wages and clauses are not available at all."]

    out += ["", "## 8. Selection bias: who has a disclosed fee?", ""]
    out += ["Share of non-free permanent deals with a published amount.", ""]
    out += [_disclosure(deals, "window_year"), ""]
    out += [
        _disclosure(deals.assign(list=deals["list_countries"].str.split(";").str[0]), "list"),
        "",
    ]  # noqa: E501
    out += [_disclosure(deals, "age_band"), ""]
    out += [_disclosure(deals, "wikidata_position_group")]
    out += [
        "",
        "Disclosure is far from random across lists and years, so the model describes",
        "*disclosed* fees. It cannot be assumed to hold for undisclosed ones.",
    ]

    out += ["", "## 9. Leakage audit", ""]
    history = usable.dropna(subset=["history_timestamp"])
    gap = (
        pd.to_datetime(history["date"]) - pd.to_datetime(history["history_timestamp"].str[:10])
    ).dt.days
    out += [
        f"- Article revisions used: {len(history):,}; minimum gap to transfer: "
        f"{int(gap.min())} days; median: {int(gap.median())} days.",
        "- The per-feature audit is in `temporal_audit.md`.",
        "",
        "### Repeated players",
        "",
    ]
    per_player = usable.groupby("player_id").size()
    out += [f"- Players with more than one usable deal: {int((per_player > 1).sum()):,}."]
    train_players = set(usable[usable["split"] == "train"]["player_id"])
    for name in ["validation", "calibration", "holdout"]:
        part = usable[usable["split"] == name]
        out += [
            f"- {name}: {int(part['player_id'].isin(train_players).sum())} of {len(part)} deals "
            "involve a player also in training."
        ]

    out += [
        "",
        "## 10. Known limitations",
        "",
        "- Fees are community-compiled *reported* fees; definitions (fixed, add-ons,",
        "  instalments) are usually unstated.",
        "- Coverage follows which national lists have a fee column in a given year, so",
        "  the mix of leagues changes over time.",
        "- Germany and France appear only as counterparties.",
        "- Some rows have no citation; some fees may derive from sources not visible here.",
        "- Article statistics can lag reality; goalkeepers' goals are not informative.",
        "- Age is measured at 31 May of the window year.",
        "- Summer windows only; winter transfers are not covered.",
        "- Euros are nominal.",
    ]
    return "\n".join(out) + "\n"
