"""Stable identifiers (Wikidata QIDs) and static entity attributes (CC0).

Responses are cached under ``data/raw/wikidata``. Wikidata is a live source, so
a rebuild at a later date can differ; the manifest records what was used.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from .. import config
from ..http import Manifest, get_json

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
LICENCE = "CC0 1.0"
UNITED_KINGDOM = "United Kingdom"
UK_NATIONS = {"Q21": "England", "Q22": "Scotland", "Q25": "Wales", "Q26": "Northern Ireland"}


def _cache(name: str, keys: list[str]) -> Path:
    digest = hashlib.sha256("\n".join(keys).encode("utf-8")).hexdigest()[:16]
    return config.RAW / "wikidata" / f"{name}-{digest}.json"


def _cached(
    name: str, keys: list[str], url: str, params: dict, manifest: Manifest, licence: str
) -> dict:
    path = _cache(name, keys)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    payload = get_json(url, params)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    path.write_bytes(data)
    manifest.record(
        path.relative_to(config.ROOT).as_posix(), data, url, f"query {path.stem}", licence
    )
    return payload


def resolve_titles(titles: Iterable[str], manifest: Manifest) -> dict[str, str]:
    """Map article titles (following redirects) to Wikidata QIDs."""
    wanted = sorted({t for t in titles if t and "|" not in t})
    result: dict[str, str] = {}
    for start in range(0, len(wanted), 50):
        batch = wanted[start : start + 50]
        payload = _cached(
            "titles",
            batch,
            WIKIPEDIA_API,
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "maxlag": "5",
                "prop": "pageprops",
                "ppprop": "wikibase_item",
                "redirects": "1",
                "titles": "|".join(batch),
            },
            manifest,
            "CC BY-SA 4.0 (page metadata)",
        )
        query = payload.get("query", {})
        normalised = {n["from"]: n["to"] for n in query.get("normalized", [])}
        redirects = {r["from"]: r["to"] for r in query.get("redirects", [])}
        items = {
            p["title"]: p.get("pageprops", {}).get("wikibase_item") for p in query.get("pages", [])
        }
        for title in batch:
            target = normalised.get(title, title)
            target = redirects.get(target, target)
            if items.get(target):
                result[title] = items[target]
    return result


def _sparql(name: str, ids: list[str], query: str, manifest: Manifest) -> list[dict]:
    payload = _cached(name, ids, SPARQL, {"format": "json", "query": query}, manifest, LICENCE)
    return [
        {key: value["value"] for key, value in row.items()}
        for row in payload["results"]["bindings"]
    ]


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def players(qids: Iterable[str], manifest: Manifest) -> dict[str, dict]:
    """Date of birth, position, football-player flag and sitelink count per QID.

    The sitelink count is a *current* prominence proxy for the selection-bias
    analysis only. It is never a model input.
    """
    wanted = sorted(set(qids))
    out: dict[str, dict] = {
        q: {"dob": set(), "positions": set(), "footballer": False, "sitelinks": None}
        for q in wanted
    }
    for start in range(0, len(wanted), 200):
        batch = wanted[start : start + 200]
        values = " ".join(f"wd:{q}" for q in batch)
        query = f"""SELECT ?item ?dob ?precision ?positionLabel ?footballer ?sitelinks WHERE {{
          VALUES ?item {{ {values} }}
          OPTIONAL {{ ?item wikibase:sitelinks ?sitelinks . }}
          BIND(EXISTS {{ ?item wdt:P31 wd:Q5 ; wdt:P106 wd:Q937857 }} AS ?footballer)
          OPTIONAL {{ ?item p:P569/psv:P569 [ wikibase:timeValue ?dob ;
                                              wikibase:timePrecision ?precision ] . }}
          OPTIONAL {{ ?item wdt:P413 ?position .
                     ?position rdfs:label ?positionLabel .
                     FILTER(LANG(?positionLabel) = "en") }}
        }}"""
        for row in _sparql("players", batch, query, manifest):
            record = out[_qid(row["item"])]
            # precision 11 = day; coarser dates would give a wrong age.
            if "dob" in row and int(row.get("precision", 0)) >= 11:
                record["dob"].add(row["dob"][:10])
            if "positionLabel" in row:
                record["positions"].add(row["positionLabel"].lower())
            record["footballer"] = record["footballer"] or row.get("footballer") == "true"
            if "sitelinks" in row:
                record["sitelinks"] = int(row["sitelinks"])
    return {
        q: r | {"dob": sorted(r["dob"]), "positions": sorted(r["positions"])}
        for q, r in out.items()
    }


def _uk_nations(qids: list[str], manifest: Manifest) -> dict[str, str]:
    """Constituent nation of UK clubs, from where their ground or office is.

    P17 says "United Kingdom" for English and Scottish clubs alike, which would
    merge two very different leagues.
    """
    nations = " ".join(f"wd:{q}" for q in UK_NATIONS)
    found: dict[str, set[str]] = {}
    for start in range(0, len(qids), 100):
        batch = qids[start : start + 100]
        values = " ".join(f"wd:{q}" for q in batch)
        query = f"""SELECT DISTINCT ?item ?nation WHERE {{
          VALUES ?item {{ {values} }}
          VALUES ?nation {{ {nations} }}
          ?item (wdt:P115|wdt:P159|wdt:P131)/wdt:P131* ?nation .
        }}"""
        for row in _sparql("uk-nations", batch, query, manifest):
            found.setdefault(_qid(row["item"]), set()).add(UK_NATIONS[_qid(row["nation"])])
    # Two different answers are a conflict: keep the unresolved country.
    return {club: next(iter(names)) for club, names in found.items() if len(names) == 1}


def clubs(qids: Iterable[str], manifest: Manifest) -> dict[str, dict]:
    """Country of each club (P17, with UK clubs split into nations)."""
    wanted = sorted(set(qids))
    out: dict[str, dict] = {}
    for start in range(0, len(wanted), 200):
        batch = wanted[start : start + 200]
        values = " ".join(f"wd:{q}" for q in batch)
        query = f"""SELECT ?item ?countryLabel WHERE {{
          VALUES ?item {{ {values} }}
          ?item wdt:P17 ?country .
          ?country rdfs:label ?countryLabel . FILTER(LANG(?countryLabel) = "en")
        }}"""
        for row in _sparql("clubs", batch, query, manifest):
            out.setdefault(_qid(row["item"]), {"country": row["countryLabel"]})
    british = sorted(q for q, r in out.items() if r["country"] == UNITED_KINGDOM)
    for club, nation in _uk_nations(british, manifest).items():
        out[club] = {"country": nation}
    return out
