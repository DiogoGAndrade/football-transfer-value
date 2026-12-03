"""Career statistics as they stood *before* each transfer.

For every transfer the player's Wikipedia article is read as it was at a cut-off
before the summer window. A date earlier than the recorded transfer date is not
enough on its own, because deals are often announced earlier, so:

* the cut-off is 31 May of the window year, and never later than 30 days before
  the recorded date;
* a permanent infobox spell at the destination club starting in the cut-off year
  is removed before anything is counted;
* only infobox numbers and position are read, never article prose.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import config
from ..cohort import normalise_name
from ..http import get_json, sha256_bytes
from ..wikitext import expand_templates, extract_refs, split_top_level

API = "https://en.wikipedia.org/w/api.php"
PINS = config.CONFIGS / "player_revisions.json"
WINDOW_CUTOFF = (5, 31)
MIN_BUFFER_DAYS = 30
_CLUB_NOISE = {"fc", "afc", "cf", "sc", "cd", "ud", "rc", "sd", "club", "football", "calcio"}


def cutoff_for(transfer_day: date, window_year: int) -> date:
    return min(date(window_year, *WINDOW_CUTOFF), transfer_day - timedelta(days=MIN_BUFFER_DAYS))


def club_key(name: str | None) -> frozenset:
    """Comparable tokens of a club name, without legal-form abbreviations."""
    if not isinstance(name, str):
        return frozenset()
    tokens = normalise_name(name).split()
    return frozenset(t for t in tokens if len(t) > 1 and t not in _CLUB_NOISE)


def _linked_names(value: str) -> list[str]:
    names = []
    for target, label in re.findall(r"\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]", value):
        names += [target.split("#")[0], label or target]
    return names or [value.replace("→", "").replace("(loan)", "")]


def key(title: str, cutoff: date) -> str:
    return f"{title}|{cutoff.isoformat()}"


def cache_path(revid: int) -> Path:
    return config.RAW / "player_history" / f"{revid}.wiki"


def _base(**params: str) -> dict:
    return {"action": "query", "format": "json", "formatversion": "2", "maxlag": "5", **params}


def load_pins(path: Path = PINS) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_pins(pins: dict, path: Path = PINS) -> None:
    lines = [f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(pins[k])}" for k in sorted(pins)]
    path.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8", newline="\n")


def _store(revid: int, content: str) -> str:
    path = cache_path(revid)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
    path.write_bytes(data)
    return sha256_bytes(data)


def fetch_asof(title: str, cutoff: date) -> dict:
    """Latest revision at or before ``cutoff``; ``revid`` is ``None`` if none existed."""
    payload = get_json(
        API,
        _base(
            titles=title,
            redirects="1",
            prop="revisions",
            rvlimit="1",
            rvdir="older",
            rvstart=f"{cutoff.isoformat()}T23:59:59Z",
            rvprop="ids|timestamp|content",
            rvslots="main",
        ),
    )
    pages = payload.get("query", {}).get("pages", [])
    revisions = pages[0].get("revisions", []) if pages else []
    if not revisions or "content" not in revisions[0].get("slots", {}).get("main", {}):
        return {"revid": None}
    revision = revisions[0]
    digest = _store(revision["revid"], revision["slots"]["main"]["content"])
    return {"revid": revision["revid"], "timestamp": revision["timestamp"], "sha256": digest}


def fetch_all(requests: list[tuple[str, date]], progress: bool = False) -> dict:
    """Pin and cache every requested ``(title, cutoff)``. Safe to interrupt and rerun."""
    pins = load_pins()
    # Pinned but not cached (fresh checkout): fetch by revision id in batches.
    missing = sorted(
        {p["revid"] for p in pins.values() if p["revid"] and not cache_path(p["revid"]).exists()}
    )
    for start in range(0, len(missing), 20):
        payload = get_json(
            API,
            _base(
                revids="|".join(map(str, missing[start : start + 20])),
                prop="revisions",
                rvprop="ids|content",
                rvslots="main",
            ),
        )
        for page in payload["query"]["pages"]:
            for revision in page.get("revisions", []):
                content = revision.get("slots", {}).get("main", {}).get("content")
                if content is not None:
                    _store(revision["revid"], content)
    todo = [(t, c) for t, c in requests if key(t, c) not in pins]
    todo += [
        (t, c)
        for t, c in requests
        if key(t, c) in pins
        and pins[key(t, c)]["revid"]
        and not cache_path(pins[key(t, c)]["revid"]).exists()
    ]
    queue = sorted(set(todo))
    try:
        for count, (title, cutoff) in enumerate(queue, start=1):
            pins[key(title, cutoff)] = fetch_asof(title, cutoff)
            if count % 20 == 0:
                save_pins(pins)
                if progress:
                    print(f"  player history {count}/{len(queue)}", flush=True)
    finally:
        save_pins(pins)  # an interrupted run resumes where it stopped
    return pins


def _number(text: str) -> float | None:
    match = re.search(r"-?\d+", text.replace(",", "").replace("−", "-"))
    return float(match.group(0)) if match else None


def infobox_fields(source: str) -> dict[str, str]:
    """Return the parameters of the football-biography infobox, if present."""
    text, _ = extract_refs(source)
    start = re.search(r"\{\{\s*Infobox[ _]+football[ _]+biography", text, re.I)
    if not start:
        return {}
    depth, i = 0, start.start()
    while i < len(text) - 1:
        pair = text[i : i + 2]
        if pair == "{{":
            depth += 1
            i += 2
        elif pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                break
        else:
            i += 1
    body = text[start.start() + 2 : i - 2]
    fields: dict[str, str] = {}
    for part in split_top_level(body, "|")[1:]:
        name, separator, value = part.partition("=")
        if separator:
            value = re.sub(r"\x00R\d+\x00", "", value)
            fields[name.strip().lower()] = value.strip()
    return fields


def position_group(text: str) -> str | None:
    lowered = text.lower()
    patterns = [
        ("GK", r"goalkeeper|keeper"),
        ("DF", r"defender|back|sweeper|defence"),
        ("MF", r"midfield|playmaker"),
        ("FW", r"forward|striker|winger|attack"),
    ]
    found = []
    for group, pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            found.append((match.start(), group))
    return min(found)[1] if found else None


def _template_date(value: str) -> str | None:
    match = re.search(
        r"\{\{\s*birth[ _-]date[^|}]*\|(?:[^|}]*=[^|}]*\|)*\s*(\d{4})\|(\d{1,2})\|(\d{1,2})",
        value,
        re.I,
    )
    if not match:
        return None
    year, month, day = (int(g) for g in match.groups())
    return f"{year:04d}-{month:02d}-{day:02d}"


def _stats_date(fields: dict) -> str | None:
    """The date the infobox says its club statistics were last updated."""
    value = fields.get("club-update") or fields.get("pcupdate") or ""
    match = re.search(r"(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})", value)
    if not match:
        return None
    try:
        return datetime.strptime(" ".join(match.groups()), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def _spells(fields: dict, cutoff: date, destination: set[frozenset]) -> tuple[list[dict], bool]:
    """Senior spells known at the cut-off, and whether a destination spell was removed."""
    spells, removed = [], False
    for index in range(1, 41):
        club = fields.get(f"clubs{index}", "")
        if not club:
            continue
        years = expand_templates(fields.get(f"years{index}", ""))
        found = re.search(r"(?:19|20)\d{2}", years)
        start = int(found.group(0)) if found else None
        if start and start > cutoff.year:
            continue
        loan = "→" in club or "loan" in club.lower()
        at_destination = any(club_key(n) in destination for n in _linked_names(club) if club_key(n))
        if at_destination and not loan and start == cutoff.year:
            removed = True  # the move being predicted, announced before the cut-off
            continue
        spells.append(
            {
                "start": start,
                "loan": loan,
                "apps": _number(expand_templates(fields.get(f"caps{index}", ""))),
                "goals": _number(expand_templates(fields.get(f"goals{index}", ""))),
            }
        )
    return spells, removed


def _complete_sum(values: list) -> float | None:
    """Sum only when every value is present; a gap is not a zero."""
    return None if not values or any(v is None for v in values) else float(sum(values))


def career_features(source: str, cutoff: date, destination: Iterable[str | None] = ()) -> dict:
    """Summarise senior career rows of one pre-window article revision.

    ``destination`` holds names of the buying club, used only to remove a leaked
    spell and to count how often the article already mentioned the club.
    Youth rows are ignored. Missing numbers stay missing.
    """
    keys = {club_key(name) for name in destination} - {frozenset()}
    mentioned = any(
        club_key(target) in keys
        for target in re.findall(r"\[\[([^\[\]|#]+)", source)
        if club_key(target)
    )
    fields = infobox_fields(source)
    out: dict = {"has_infobox": bool(fields), "destination_linked_in_article": mentioned}
    if not fields:
        return out
    position = fields.get("position", "")
    position = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", position)
    out["position_group"] = position_group(position)
    out["infobox_dob"] = _template_date(fields.get("birth_date", ""))
    out["stats_reference_date"] = _stats_date(fields)
    spells, removed = _spells(fields, cutoff, keys)
    out["destination_spell_removed"] = removed
    if not spells:
        return out
    apps = _complete_sum([s["apps"] for s in spells])
    goals = _complete_sum([s["goals"] for s in spells])
    starts = [s["start"] for s in spells if s["start"] is not None]
    latest = spells[-1]
    out.update(
        {
            "career_apps": apps,
            "career_goals": goals,
            "latest_spell_apps": latest["apps"],
            "latest_spell_goals": latest["goals"],
            "senior_spells": len(spells),
            "parent_clubs": sum(not s["loan"] for s in spells),
            "years_since_debut": cutoff.year - min(starts) if starts else None,
        }
    )
    if apps and goals is not None:
        out["goals_per_app"] = goals / apps
    caps, gap = 0.0, False
    for index in range(1, 11):
        team = fields.get(f"nationalteam{index}", "")
        if not team or re.search(r"U-?\d{2}|under-?\d{2}|olympic|youth|\bB\b", team, re.I):
            continue
        number = _number(expand_templates(fields.get(f"nationalcaps{index}", "")))
        gap = gap or number is None
        caps += number or 0.0
    # No senior national team listed means none recorded; a listed one without a number is unknown.
    out["national_caps"] = None if gap else caps
    return out
