"""Project paths and configuration loading."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "configs"
DATA = ROOT / "data"
RAW = DATA / "raw"
INTERIM = DATA / "interim"
PROCESSED = DATA / "processed"
REPORTS = ROOT / "reports"
MANIFEST = CONFIGS / "source_manifest.json"
REVISIONS = CONFIGS / "wikipedia_revisions.json"
ANNOUNCEMENTS = CONFIGS / "announcement_review.csv"


def load_sources() -> dict:
    return tomllib.loads((CONFIGS / "sources.toml").read_text(encoding="utf-8"))
