"""Polite, cached HTTP access with a provenance manifest.

Requests are strictly sequential and throttled. The default User-Agent carries
no personal details, so Wikimedia requests are slowed to its limit for
unidentified clients. Set ``TRANSFER_VALUE_USER_AGENT`` to a string with a
contact address or URL, as the Wikimedia policy asks.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_USER_AGENT = "generic-research-bot/0.1 (low-volume non-commercial research)"
MIN_INTERVAL_SECONDS = 1.0
UNIDENTIFIED_INTERVAL_SECONDS = 6.5  # about 9 requests a minute
# Waits between attempts, long enough to ride out a short network or DNS outage.
BACKOFF_SECONDS = (5, 15, 45, 120, 300)
_last_request = 0.0


def is_wikimedia(url: str) -> bool:
    host = urllib.parse.urlparse(url).hostname or ""
    return host.endswith(("wikipedia.org", "wikimedia.org", "wikidata.org"))


def user_agent(url: str) -> str:
    """Contact details from the environment are sent to Wikimedia hosts only."""
    if not is_wikimedia(url):
        return DEFAULT_USER_AGENT
    return os.environ.get("TRANSFER_VALUE_USER_AGENT", DEFAULT_USER_AGENT)


def min_interval(url: str, agent: str) -> float:
    """Seconds between requests.

    Wikimedia allows clients without contact details in their User-Agent only
    10 requests a minute, against 200 for identified ones.
    """
    identified = "@" in agent or "://" in agent
    if is_wikimedia(url) and not identified:
        return UNIDENTIFIED_INTERVAL_SECONDS
    return MIN_INTERVAL_SECONDS


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_bytes(url: str, params: dict[str, str] | None = None) -> bytes:
    """GET with throttling, gzip and ``Retry-After`` handling.

    Only transient statuses are retried. A refusal (401/403) is raised at once:
    the pipeline never tries to work around an access control.
    """
    global _last_request
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    for attempt, pause in enumerate((*BACKOFF_SECONDS, None)):
        agent = user_agent(url)
        wait = min_interval(url, agent) - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(
            url, headers={"User-Agent": agent, "Accept-Encoding": "gzip"}
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                _last_request = time.monotonic()
                return body
        except urllib.error.HTTPError as error:
            _last_request = time.monotonic()
            if error.code not in (429, 500, 502, 503, 504) or pause is None:
                raise
            retry_after = error.headers.get("Retry-After", "")
            time.sleep(max(int(retry_after), pause) if retry_after.isdigit() else pause)
        except (urllib.error.URLError, TimeoutError):
            _last_request = time.monotonic()
            if pause is None:
                raise
            print(f"  network error, retry {attempt + 1} in {pause}s", flush=True)
            time.sleep(pause)
    raise RuntimeError(f"no response from {url}")


def get_json(url: str, params: dict[str, str]) -> dict:
    """GET a MediaWiki-style JSON response, backing off while the server lags."""
    for pause in (*BACKOFF_SECONDS, None):
        payload = json.loads(get_bytes(url, params))
        error = payload.get("error", {})
        if error.get("code") != "maxlag":
            if error:
                raise RuntimeError(f"API error: {error}")
            return payload
        if pause is None:
            break
        print(f"  server is lagging, waiting {pause}s", flush=True)
        time.sleep(pause)
    raise RuntimeError("server lag did not clear")


class Manifest:
    """Source manifest: one entry per cached file, keyed by its relative path."""

    def __init__(self, path: Path):
        self.path = path
        self.entries: dict[str, dict] = {}
        if path.exists():
            self.entries = json.loads(path.read_text(encoding="utf-8"))["files"]

    def record(self, key: str, data: bytes, url: str, version: str, licence: str) -> None:
        digest = sha256_bytes(data)
        previous = self.entries.get(key)
        if previous and previous["sha256"] == digest and previous["version"] == version:
            return
        self.entries[key] = {
            "url": url,
            "version": version,
            "licence": licence,
            "retrieved_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "bytes": len(data),
            "sha256": digest,
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"files": dict(sorted(self.entries.items()))}
        text = json.dumps(payload, indent=1, ensure_ascii=False) + "\n"
        self.path.write_text(text, encoding="utf-8", newline="\n")

    def verify(self, root: Path) -> list[str]:
        """Return problems for cached files that are missing or altered."""
        problems = []
        for key, entry in self.entries.items():
            path = root / key
            if not path.exists():
                problems.append(f"missing: {key}")
            elif sha256_bytes(path.read_bytes()) != entry["sha256"]:
                problems.append(f"fingerprint mismatch: {key}")
        return problems
