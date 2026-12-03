"""Build one record per transfer from raw list rows.

The same deal can appear on the buyer's table, the seller's table and in two
national lists. Rows are merged into one deal and never summed. Disagreements
are written to a conflicts table instead of being silently resolved.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date

import pandas as pd

from .fees import FREE, PERMANENT_PAID, PERMANENT_UNDISCLOSED
from .sources.ecb import previous_month, to_eur

MARKET_TYPES = (PERMANENT_PAID, PERMANENT_UNDISCLOSED, FREE)
VALUE_TOLERANCE = 0.10
DATE_TOLERANCE_DAYS = 30
FIRST_MONTH, LAST_MONTH = 3, 10


def normalise_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def club_alias_map(rows: pd.DataFrame, title_qids: dict[str, str]) -> dict[str, str]:
    """Most common QID for each displayed club name, learnt from linked cells."""
    votes: dict[str, Counter] = defaultdict(Counter)
    for side in ("from", "to"):
        for name, link in zip(rows[f"{side}_name"], rows[f"{side}_link"], strict=True):
            if isinstance(link, str) and link in title_qids:
                votes[normalise_name(name)][title_qids[link]] += 1
    return {name: counter.most_common(1)[0][0] for name, counter in votes.items() if name}


def attach_ids(rows: pd.DataFrame, title_qids: dict[str, str]) -> pd.DataFrame:
    """Add stable identifiers; unresolved entities get a ``name:`` identifier."""
    aliases = club_alias_map(rows, title_qids)
    out = rows.copy()

    def player_id(link, name):
        if isinstance(link, str) and link in title_qids:
            return title_qids[link]
        return f"name:{normalise_name(name)}"

    def club_id(link, name):
        if isinstance(link, str) and link in title_qids:
            return title_qids[link]
        norm = normalise_name(name)
        return aliases.get(norm, f"name:{norm}" if norm else None)

    out["player_id"] = [
        player_id(link, name)
        for link, name in zip(out["player_link"], out["player_name"], strict=True)
    ]
    for side in ("from", "to"):
        out[f"{side}_id"] = [
            club_id(link, name)
            for link, name in zip(out[f"{side}_link"], out[f"{side}_name"], strict=True)
        ]
    return out


def _same_deal(a: dict, b: dict) -> bool:
    """Two rows of one player and window describe one deal if a club side agrees.

    A chain (A to B, then B to C) shares neither the origin nor the destination,
    so it stays as two deals.
    """
    return (a["from_id"] is not None and a["from_id"] == b["from_id"]) or (
        a["to_id"] is not None and a["to_id"] == b["to_id"]
    )


def _cluster(rows: list[dict]) -> list[list[dict]]:
    clusters: list[list[dict]] = []
    for row in rows:
        matches = [c for c in clusters if any(_same_deal(row, other) for other in c)]
        merged = [row]
        for cluster in matches:
            merged.extend(cluster)
            clusters.remove(cluster)
        clusters.append(merged)
    return clusters


def _rank(row: dict) -> tuple:
    return (row["date"] is None, str(row["date"]), row["source_page"], row["row_index"])


def merge_rows(cluster: list[dict], rates: dict) -> tuple[dict, list[dict]]:
    """Merge the rows of one deal; return the deal and its conflict records."""
    cluster = sorted(cluster, key=_rank)
    first = cluster[0]
    year = int(first["window_year"])
    valid_days = [r["date"] for r in cluster if r["date"] is not None]
    day = min(valid_days) if valid_days else None
    fx_day = day or date(year, 7, 1)
    paid = [r for r in cluster if r["transfer_type"] == PERMANENT_PAID]
    types = sorted({r["transfer_type"] for r in cluster})
    issues = []

    values = []
    for row in paid:
        values.append(to_eur(row["fee_amount"], row["currency"], row["date"] or fx_day, rates))
    transfer_type = PERMANENT_PAID if paid else types[0]
    if paid and FREE in types:
        issues.append("paid_vs_free")
    if paid and PERMANENT_UNDISCLOSED in types:
        issues.append("paid_vs_undisclosed")
    if values and max(values) / min(values) - 1 > VALUE_TOLERANCE:
        issues.append("fee_value_conflict")
    if len({r["from_id"] for r in cluster}) > 1 or len({r["to_id"] for r in cluster}) > 1:
        issues.append("club_mismatch")
    if valid_days and (max(valid_days) - min(valid_days)).days > DATE_TOLERANCE_DAYS:
        issues.append("date_conflict")
    usable_value = bool(values) and not {"paid_vs_free", "fee_value_conflict"} & set(issues)

    domains = sorted({d for r in cluster for d in str(r["cited_domains"]).split(";") if d})
    deal = {
        "transfer_id": f"{first['player_id']}:{year}:{first['from_id']}>{first['to_id']}",
        "player_id": first["player_id"],
        "player_name": first["player_name"],
        "player_link": next((r["player_link"] for r in cluster if r["player_link"]), None),
        "window_year": year,
        "date": day,
        "from_id": first["from_id"],
        "from_name": first["from_name"],
        "to_id": first["to_id"],
        "to_name": first["to_name"],
        "from_link": next((r.get("from_link") for r in cluster if r.get("from_link")), None),
        "to_link": next((r.get("to_link") for r in cluster if r.get("to_link")), None),
        "season": f"{year}/{(year + 1) % 100:02d}",
        "transfer_type": transfer_type,
        "fee_eur": float(pd.Series(values).median()) if usable_value else None,
        "fee_currency": ";".join(sorted({r["currency"] for r in paid})) or None,
        "qualifier": ";".join(sorted({r["qualifier"] for r in paid})) or None,
        "itemised_addons": any(bool(r["itemised_addons"]) for r in paid),
        "fee_texts": " | ".join(str(r["fee_text"]) for r in cluster),
        "source_values_eur": ";".join(f"{v:.0f}" for v in values) or None,
        "fx_month": previous_month(day or fx_day)
        if any(r["currency"] != "EUR" for r in paid)
        else None,
        "source_revids": ";".join(str(r) for r in sorted({r["revid"] for r in cluster})),
        "source_pages": " | ".join(sorted({r["source_page"] for r in cluster})),
        "has_citation": bool(domains),
        "cited_domains": ";".join(domains),
        "cited_urls": " ".join(
            dict.fromkeys(u for r in cluster for u in str(r.get("cited_urls") or "").split())
        ),
        "source_rows": len(cluster),
        "list_countries": ";".join(sorted({r["list_country"] for r in cluster})),
        "conflicts": ";".join(issues),
    }
    conflicts = []
    if issues:
        for row in cluster:
            conflicts.append(
                {
                    "transfer_id": deal["transfer_id"],
                    "issues": deal["conflicts"],
                    "source_page": row["source_page"],
                    "revid": row["revid"],
                    "fee_text": row["fee_text"],
                    "transfer_type": row["transfer_type"],
                    "from_name": row["from_name"],
                    "to_name": row["to_name"],
                }
            )
    return deal, conflicts


def build_deals(rows: pd.DataFrame, rates: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Deduplicate permanent-transfer rows (paid, undisclosed, free)."""
    market = rows[rows["transfer_type"].isin(MARKET_TYPES)]
    records = market.astype(object).where(market.notna(), None).to_dict("records")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for record in records:
        groups[(record["player_id"], record["window_year"])].append(record)
    deals, conflicts = [], []
    for group_key in sorted(groups, key=str):
        for cluster in _cluster(sorted(groups[group_key], key=_rank)):
            deal, issues = merge_rows(cluster, rates)
            deals.append(deal)
            conflicts.extend(issues)
    frame = pd.DataFrame(deals).sort_values("transfer_id").reset_index(drop=True)
    return frame, pd.DataFrame(conflicts)


def exclusion_reason(
    deal: dict,
    domain_patterns: list[str],
    allow_addons: bool = False,
    allow_uncited: bool = False,
) -> str | None:
    """First reason a deal is outside the cohort, else ``None``.

    The defaults give the primary cohort: one cited, unambiguous reported amount.
    The two flags define the documented sensitivity cohorts.
    """
    if deal["transfer_type"] != PERMANENT_PAID:
        return "not_a_disclosed_paid_transfer"
    if any(p in str(deal["cited_domains"]) for p in domain_patterns):
        return "excluded_citation_domain"
    conflicts = str(deal["conflicts"])
    if "fee_value_conflict" in conflicts or "paid_vs_free" in conflicts:
        return "conflicting_sources"
    if deal["qualifier"] != "exact":
        return "bound_or_range_not_a_point_value"
    if deal["itemised_addons"] and not allow_addons:
        return "fixed_plus_addons_definition"
    if not deal["has_citation"] and not allow_uncited:
        return "no_citation"
    if deal["date"] is None or pd.isna(deal["date"]):
        return "no_transfer_date"
    day = pd.Timestamp(deal["date"])
    if not (day.year == deal["window_year"] and FIRST_MONTH <= day.month <= LAST_MONTH):
        return "date_outside_summer_window"
    if str(deal["player_id"]).startswith("name:"):
        return "player_not_identified"
    if not deal.get("from_id") or not deal.get("to_id"):
        return "club_missing"
    if not deal.get("is_footballer", True):
        return "identity_unverified"
    if deal.get("dob") is None or pd.isna(deal.get("dob")):
        return "date_of_birth_missing"
    if not 15 <= deal["age"] <= 42:
        return "implausible_age"
    return None


def repeated_listings(deals: pd.DataFrame) -> set[str]:
    """Later copies of one paid deal listed again in a following year.

    Same player, same clubs, consecutive windows and fees within tolerance: for
    example a loan with an obligation to buy that two years' pages both report.
    """
    paid = deals[(deals["transfer_type"] == PERMANENT_PAID) & deals["fee_eur"].notna()]
    repeats: set[str] = set()
    for _, group in paid.groupby(["player_id", "from_id", "to_id"]):
        ordered = group.sort_values("window_year")
        for earlier, later in zip(
            ordered.itertuples(), ordered.iloc[1:].itertuples(), strict=False
        ):
            gap = max(earlier.fee_eur, later.fee_eur) / min(earlier.fee_eur, later.fee_eur) - 1
            if later.window_year - earlier.window_year == 1 and gap <= VALUE_TOLERANCE:
                repeats.add(later.transfer_id)
    return repeats


def add_club_history(deals: pd.DataFrame, usable: pd.Series) -> pd.DataFrame:
    """Club spending and selling record from *earlier windows only*."""
    out = deals.copy()
    paid = out[usable]
    for column, side in (("dest", "to_id"), ("origin", "from_id")):
        counts, medians = [], []
        by_club = {club: group for club, group in paid.groupby(side)}
        for club, year in zip(out[side], out["window_year"], strict=True):
            group = by_club.get(club)
            past = group[group["window_year"] < year] if group is not None else None
            n = 0 if past is None else len(past)
            counts.append(n)
            medians.append(past["fee_eur"].median() if n else float("nan"))
        out[f"{column}_prior_paid_count"] = counts
        out[f"{column}_prior_median_fee"] = medians
    return out
