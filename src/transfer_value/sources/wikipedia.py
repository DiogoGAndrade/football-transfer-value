"""Retrieve pinned revisions of Wikipedia transfer list pages."""

from __future__ import annotations

import json
from pathlib import Path

from .. import config
from ..http import Manifest, get_json


def page_titles(settings: dict) -> list[str]:
    wiki = settings["wikipedia"]
    return [
        wiki["title_template"].format(country=country, year=year)
        for country in wiki["countries"]
        for year in wiki["years"]
    ]


def _query(api: str, **params: str) -> dict:
    return get_json(
        api, {"action": "query", "format": "json", "formatversion": "2", "maxlag": "5", **params}
    )


def pin_revisions(settings: dict, path: Path | None = None) -> dict:
    """Return pinned ``{title: {revid, timestamp}}``, creating the file once.

    Existing pins are never moved. Delete the file to build a new cohort.
    """
    path = path or config.REVISIONS
    pins = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = [t for t in page_titles(settings) if t not in pins]
    if not todo:
        return pins
    api = settings["wikipedia"]["api"]
    for start in range(0, len(todo), 50):
        batch = todo[start : start + 50]
        data = _query(api, titles="|".join(batch), prop="revisions", rvprop="ids|timestamp")
        for page in data["query"]["pages"]:
            if page.get("missing"):
                pins[page["title"]] = {"revid": None, "timestamp": None}
                continue
            revision = page["revisions"][0]
            pins[page["title"]] = {"revid": revision["revid"], "timestamp": revision["timestamp"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(dict(sorted(pins.items())), indent=1, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return pins


def cache_path(revid: int) -> Path:
    return config.RAW / "wikipedia" / f"{revid}.wiki"


def fetch_pages(settings: dict, manifest: Manifest) -> int:
    """Download any pinned revision that is not already cached."""
    pins = pin_revisions(settings)
    wiki = settings["wikipedia"]
    wanted = {pin["revid"]: title for title, pin in pins.items() if pin["revid"]}
    missing = [revid for revid in wanted if not cache_path(revid).exists()]
    size = wiki["batch_size"]
    queue = [missing[i : i + size] for i in range(0, len(missing), size)]
    fetched = 0
    while queue:
        batch = queue.pop(0)
        data = _query(
            wiki["api"],
            revids="|".join(map(str, batch)),
            prop="revisions",
            rvprop="ids|content",
            rvslots="main",
        )
        received = set()
        for page in data["query"]["pages"]:
            for revision in page.get("revisions", []):
                content = revision.get("slots", {}).get("main", {}).get("content")
                if content is None:
                    continue
                revid = revision["revid"]
                path = cache_path(revid)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode("utf-8"))
                received.add(revid)
                fetched += 1
        left = [r for r in batch if r not in received]
        if left:
            # Responses are size-limited; ask for the remainder separately.
            if not received:
                raise RuntimeError(f"no content returned for revisions {left}")
            queue.insert(0, left)
    for revid, title in wanted.items():
        path = cache_path(revid)
        manifest.record(
            path.relative_to(config.ROOT).as_posix(),
            path.read_bytes(),
            url=f"https://en.wikipedia.org/w/index.php?oldid={revid}",
            version=f"{title} @ {revid}",
            licence=wiki["licence"],
        )
    return fetched
