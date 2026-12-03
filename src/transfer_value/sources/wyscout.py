"""Wyscout open data (Pappalardo et al. 2019, CC BY 4.0), season 2017/18.

Used to audit whether transfers can be joined to pre-transfer match data. One
season is too short for a chronological model, so it is not a model input.
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from collections import defaultdict

import pandas as pd

from .. import config
from ..cohort import normalise_name
from ..http import Manifest, get_bytes

TOP_FLIGHTS = ("England", "France", "Germany", "Italy", "Spain")


def cache_path(name: str):
    return config.RAW / "wyscout" / name


def fetch(settings: dict, manifest: Manifest) -> None:
    for name, spec in settings["wyscout"]["files"].items():
        path = cache_path(name)
        if not path.exists():
            data = get_bytes(spec["url"])
            if hashlib.md5(data).hexdigest() != spec["md5"]:
                raise ValueError(f"{name}: checksum differs from the figshare record")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        manifest.record(
            path.relative_to(config.ROOT).as_posix(),
            path.read_bytes(),
            spec["url"],
            spec["version"],
            settings["wyscout"]["licence"],
        )


def unescape(text: str) -> str:
    """The files store non-ASCII names as literal ``\\uXXXX`` sequences."""
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text or "")


def player_table() -> pd.DataFrame:
    players = json.loads(cache_path("players.json").read_text(encoding="utf-8"))
    rows = []
    for p in players:
        names = " ".join(unescape(p.get(k, "")) for k in ("firstName", "lastName", "shortName"))
        rows.append(
            {
                "wy_id": p["wyId"],
                "dob": p.get("birthDate"),
                "tokens": {t for t in normalise_name(names).split() if len(t) > 1},
            }
        )
    return pd.DataFrame(rows)


def season_minutes(matches: list[dict]) -> dict[int, dict]:
    """Appearances, approximate minutes and goals per player from line-ups."""
    totals: dict[int, dict] = defaultdict(lambda: {"apps": 0, "minutes": 0, "goals": 0})
    for match in matches:
        for team in match["teamsData"].values():
            formation = team.get("formation") or {}
            subs = formation.get("substitutions")
            subs = subs if isinstance(subs, list) else []
            on = {s["playerIn"]: min(s["minute"], 90) for s in subs}
            off = {s["playerOut"]: min(s["minute"], 90) for s in subs}
            starters = {p["playerId"] for p in formation.get("lineup") or []}
            for entry in (formation.get("lineup") or []) + (formation.get("bench") or []):
                player = entry["playerId"]
                if player not in starters and player not in on:
                    continue
                start = 0 if player in starters else on[player]
                end = off.get(player, 90)
                record = totals[player]
                record["apps"] += 1
                record["minutes"] += max(end - start, 0)
                goals = str(entry.get("goals", "0"))
                record["goals"] += int(goals) if goals.isdigit() else 0
    return dict(totals)


def load_top_flight_matches() -> list[dict]:
    matches: list[dict] = []
    with zipfile.ZipFile(cache_path("matches.zip")) as archive:
        for country in TOP_FLIGHTS:
            matches.extend(json.loads(archive.read(f"matches_{country}.json")))
    return matches


def match_players(deals: pd.DataFrame, players: pd.DataFrame) -> list[int | None]:
    """Exact date of birth plus a shared name token, accepted only if unique."""
    by_dob = {dob: group for dob, group in players.groupby("dob")}
    matched: list[int | None] = []
    for name, dob in zip(deals["player_name"], deals["dob"], strict=True):
        group = by_dob.get(dob)
        tokens = set(normalise_name(name).split())
        hits = [] if group is None else [r.wy_id for r in group.itertuples() if tokens & r.tokens]
        matched.append(hits[0] if len(hits) == 1 else None)
    return matched


def join_audit(deals: pd.DataFrame) -> dict:
    """Join summer 2018 paid deals to the 2017/18 top-five league line-ups."""
    countries = {"United Kingdom", "Spain", "Italy", "Germany", "France"}
    scope = deals[(deals["window_year"] == 2018) & (deals["transfer_type"] == "permanent_paid")]
    players = player_table()
    stats = season_minutes(load_top_flight_matches())
    ids = match_players(scope, players)
    in_lineups = [i for i in ids if i in stats]
    big = scope["origin_country"].isin(countries)
    big_matched = [i for i, flag in zip(ids, big, strict=True) if flag and i in stats]
    minutes = pd.Series([stats[i]["minutes"] for i in in_lineups], dtype=float)
    return {
        "summer_2018_paid_deals": int(len(scope)),
        "with_date_of_birth": int(scope["dob"].notna().sum()),
        "matched_to_wyscout_player": int(sum(i is not None for i in ids)),
        "with_top_flight_minutes_2017_18": len(in_lineups),
        "origin_in_big_five_country": int(big.sum()),
        "origin_big_five_with_top_flight_minutes": len(big_matched),
        "median_minutes_when_joined": None if minutes.empty else float(minutes.median()),
    }
