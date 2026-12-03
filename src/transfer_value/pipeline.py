"""End-to-end ingestion: fetch, parse, identify, deduplicate, add features."""

from __future__ import annotations

import json
import warnings
from datetime import date
from pathlib import Path

import pandas as pd

from . import config, extract
from .cohort import (
    add_club_history,
    attach_ids,
    build_deals,
    exclusion_reason,
    repeated_listings,
)
from .fees import PERMANENT_PAID, PERMANENT_UNDISCLOSED
from .http import Manifest
from .schema import validate_deals, validate_rows
from .sources import ecb, player_history, wikidata, wikipedia

# Leagues, by club nation. The Welsh clubs in these lists mostly play in the
# English league system. A UK club whose nation is unresolved is not counted.
BIG_FIVE = {"England", "Wales", "Spain", "Italy", "Germany", "France"}
# Age is measured at this month and day of the window year, so that it does not
# depend on the transfer date, which is unknown at the feature cut-off.
AGE_REFERENCE = (5, 31)
# Undisclosed deals whose articles are also read, to compare article coverage.
BIAS_SAMPLE_SIZE = 400
BIAS_SAMPLE_SEED = 20261203


def read_rows(settings: dict) -> pd.DataFrame:
    pins = json.loads(config.REVISIONS.read_text(encoding="utf-8"))
    wiki = settings["wikipedia"]
    records: list[dict] = []
    for country in wiki["countries"]:
        for year in wiki["years"]:
            title = wiki["title_template"].format(country=country, year=year)
            revid = pins[title]["revid"]
            if revid is None:
                continue
            source = wikipedia.cache_path(revid).read_text(encoding="utf-8")
            records.extend(extract.extract_rows(source, title, revid, country, year))
    return extract.rows_frame(records)


def page_coverage(settings: dict, rows: pd.DataFrame) -> pd.DataFrame:
    """One line per configured page, including pages that yield nothing."""
    pins = json.loads(config.REVISIONS.read_text(encoding="utf-8"))
    wiki = settings["wikipedia"]
    counts = rows.groupby(["list_country", "window_year"]).size()
    paid = rows[rows["transfer_type"] == PERMANENT_PAID]
    paid_counts = paid.groupby(["list_country", "window_year"]).size()
    out = []
    for country in wiki["countries"]:
        for year in wiki["years"]:
            title = wiki["title_template"].format(country=country, year=year)
            revid = pins[title]["revid"]
            n = int(counts.get((country, year), 0))
            status = "page_missing" if revid is None else ("parsed" if n else "no_fee_table")
            out.append(
                {
                    "list_country": country,
                    "window_year": year,
                    "status": status,
                    "rows": n,
                    "paid_rows": int(paid_counts.get((country, year), 0)),
                }
            )
    return pd.DataFrame(out)


def _age(dob, day) -> float | None:
    if dob is None or day is None:
        return None
    return round((pd.Timestamp(day) - pd.Timestamp(dob)).days / 365.25, 2)


def add_entities(deals: pd.DataFrame, manifest: Manifest) -> pd.DataFrame:
    wanted = deals[deals["transfer_type"].isin([PERMANENT_PAID, PERMANENT_UNDISCLOSED])]
    player_info = wikidata.players(
        [p for p in wanted["player_id"] if str(p).startswith("Q")], manifest
    )
    club_ids = [c for side in ("from_id", "to_id") for c in deals[side] if str(c).startswith("Q")]
    club_info = wikidata.clubs(club_ids, manifest)

    out = deals.copy()
    dobs, positions, ages, footballer, sitelinks, reference_ages = [], [], [], [], [], []
    for player, day, year in zip(out["player_id"], out["date"], out["window_year"], strict=True):
        info = player_info.get(player)
        # Two different birth dates are a conflict: leave the value missing.
        dob = info["dob"][0] if info and len(info["dob"]) == 1 else None
        dobs.append(dob)
        ages.append(_age(dob, day))
        reference_ages.append(_age(dob, date(int(year), *AGE_REFERENCE)))
        footballer.append(info["footballer"] if info else None)
        sitelinks.append(info["sitelinks"] if info else None)
        groups = [player_history.position_group(p) for p in (info or {}).get("positions", [])]
        groups = [g for g in groups if g]
        positions.append(max(sorted(set(groups)), key=groups.count) if groups else None)
    out["dob"] = dobs
    out["age"] = ages
    out["age_at_reference"] = reference_ages
    out["wikidata_position_group"] = positions
    out["is_footballer"] = footballer
    out["sitelinks_current"] = sitelinks
    for side, column in (("from_id", "origin_country"), ("to_id", "dest_country")):
        out[column] = [club_info.get(c, {}).get("country") for c in out[side]]
    return out


def bias_sample(deals: pd.DataFrame) -> pd.Series:
    """A seeded sample of undisclosed deals, comparable with the modelled ones."""
    day = pd.to_datetime(deals["date"])
    eligible = deals[
        (deals["transfer_type"] == PERMANENT_UNDISCLOSED)
        & deals["player_id"].astype(str).str.startswith("Q")
        & deals["player_link"].notna()
        & deals["dob"].notna()
        & (day.dt.year == deals["window_year"])
        & day.dt.month.between(3, 10)
    ].sort_values("transfer_id")
    picked = eligible.sample(min(BIAS_SAMPLE_SIZE, len(eligible)), random_state=BIAS_SAMPLE_SEED)
    return deals.index.to_series().isin(picked.index)


def add_history(deals: pd.DataFrame, wanted: pd.Series, offline: bool) -> pd.DataFrame:
    """Join pre-window career statistics to the ``wanted`` deals."""
    selected = deals[wanted]
    requests = []
    for link, day, year in zip(
        selected["player_link"], selected["date"], selected["window_year"], strict=True
    ):
        cutoff = player_history.cutoff_for(pd.Timestamp(day).date(), int(year))
        requests.append((link, cutoff))
    pins = player_history.load_pins() if offline else player_history.fetch_all(requests, True)
    features: dict[str, dict] = {}
    for row, (title, cutoff) in zip(selected.itertuples(), requests, strict=True):
        pin = pins.get(player_history.key(title, cutoff))
        record: dict = {"history_status": "not_fetched"}
        if pin is not None and pin["revid"] is None:
            record = {"history_status": "no_article_before_cutoff"}
        elif pin is not None and player_history.cache_path(pin["revid"]).exists():
            source = player_history.cache_path(pin["revid"]).read_text(encoding="utf-8")
            record = player_history.career_features(source, cutoff, (row.to_name, row.to_link))
            usable = record.get("senior_spells") is not None
            record["history_status"] = "ok" if usable else "no_career_table"
            record["history_revid"] = pin["revid"]
            record["history_timestamp"] = pin["timestamp"]
            if pin["timestamp"][:10] > cutoff.isoformat():
                raise ValueError(f"revision after cut-off for {title}")
        record["feature_cutoff"] = cutoff.isoformat()
        features[row.transfer_id] = record
    table = pd.DataFrame.from_dict(features, orient="index")
    out = deals.join(table, on="transfer_id")
    for column in ("position_group", "infobox_dob"):
        if column not in out:
            out[column] = None
    # Position comes only from the pre-cut-off article; the current Wikidata
    # value would carry hindsight, so it is kept for description alone.
    return out


def announcement_status(deals: pd.DataFrame, review: pd.DataFrame) -> pd.Series:
    """What the pre-cut-off article already said about the move.

    ``agreed_before_cutoff``: a permanent move to the buyer was already agreed,
    announced or obligatory. ``option_loan_at_buyer``: the player was on loan
    there with an option to buy, so a price may have been fixed. The review was
    read by hand and is tied to the article revision it was read from.
    """
    revids = deals.get("history_revid", pd.Series(None, index=deals.index))
    read = {(r.transfer_id, int(r.history_revid)): r.status for r in review.itertuples()}
    status = pd.Series(
        [
            None if pd.isna(revid) else read.get((transfer, int(revid)))
            for transfer, revid in zip(deals["transfer_id"], revids, strict=True)
        ],
        index=deals.index,
        dtype=object,
    )
    # The infobox already showed the permanent spell at the buyer.
    removed = deals.get("destination_spell_removed", pd.Series(False, index=deals.index))
    return status.mask(removed.astype(str) == "True", "agreed_before_cutoff")


def load_review(path: Path | None = None) -> pd.DataFrame:
    """The hand-made announcement review. It is private, so it may be absent."""
    path = path or config.ANNOUNCEMENTS
    if path.exists():
        return pd.read_csv(path)
    warnings.warn(
        f"{path.name} is not available: moves agreed before the feature cut-off are only "
        "removed where the infobox already showed them. The cohort will differ from the "
        "published one and may include leaked moves.",
        stacklevel=2,
    )
    return pd.DataFrame(columns=["transfer_id", "history_revid", "status"])


def finalise_cohort(
    deals: pd.DataFrame, patterns: list[str], review: pd.DataFrame
) -> pd.DataFrame:
    """Apply checks that need the article, then both cohort definitions."""
    out = deals.copy()
    out["announcement_status"] = announcement_status(out, review)
    mismatch = out["infobox_dob"].notna() & out["dob"].notna() & (out["infobox_dob"] != out["dob"])
    out["identity_dob_mismatch"] = mismatch
    repeats = repeated_listings(out)
    records = out.to_dict("records")
    for column, flags in (("exclusion_reason", {}), ("sensitivity_reason", {"allow": True})):
        reasons = []
        for deal, wrong_dob in zip(records, mismatch, strict=True):
            allow = bool(flags)
            reason = exclusion_reason(deal, patterns, allow_addons=allow, allow_uncited=allow)
            if reason is None and deal["transfer_id"] in repeats:
                reason = "repeat_listing_of_earlier_deal"
            if reason is None and wrong_dob:
                reason = "identity_birth_date_mismatch"
            if reason is None and deal["announcement_status"] == "agreed_before_cutoff":
                reason = "announced_before_cutoff"
            reasons.append(reason)
        out[column] = reasons
    return out


def run(offline: bool = False) -> pd.DataFrame:
    settings = config.load_sources()
    manifest = Manifest(config.MANIFEST)
    if not offline:
        print("fetching transfer lists", flush=True)
        wikipedia.fetch_pages(settings, manifest)
        ecb.fetch(manifest)
        manifest.save()

    rows = read_rows(settings)
    validate_rows(rows)
    print(f"parsed {len(rows)} rows", flush=True)

    titles = pd.concat([rows["player_link"], rows["from_link"], rows["to_link"]]).dropna().unique()
    title_qids = wikidata.resolve_titles(titles, manifest)
    manifest.save()
    rows = attach_ids(rows, title_qids)
    deals, conflicts = build_deals(rows, ecb.load_rates())
    print(f"{len(deals)} deduplicated permanent-transfer records", flush=True)

    deals = add_entities(deals, manifest)
    manifest.save()
    patterns = settings["exclusions"]["domain_patterns"]
    candidates = [
        exclusion_reason(d, patterns, allow_addons=True, allow_uncited=True) is None
        for d in deals.to_dict("records")
    ]
    deals["bias_sample"] = bias_sample(deals)
    deals = add_history(
        deals, pd.Series(candidates, index=deals.index) | deals["bias_sample"], offline
    )
    deals = finalise_cohort(deals, patterns, load_review())
    deals = add_club_history(deals, deals["exclusion_reason"].isna())
    deals["origin_big5"] = deals["origin_country"].isin(BIG_FIVE)
    deals["dest_big5"] = deals["dest_country"].isin(BIG_FIVE)
    validate_deals(deals)

    config.INTERIM.mkdir(parents=True, exist_ok=True)
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    rows.to_csv(config.INTERIM / "list_rows.csv", index=False)
    conflicts.to_csv(config.INTERIM / "conflicts.csv", index=False)
    page_coverage(settings, rows).to_csv(config.INTERIM / "page_coverage.csv", index=False)
    deals.to_csv(config.PROCESSED / "transfers.csv", index=False, lineterminator="\n")
    primary = deals["exclusion_reason"].isna().sum()
    wider = deals["sensitivity_reason"].isna().sum()
    print(f"primary cohort: {primary}; with add-on and uncited rows: {wider}", flush=True)
    return deals
