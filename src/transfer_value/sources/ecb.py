"""ECB euro reference rates (monthly averages), free to reuse with attribution."""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config
from ..http import Manifest, get_bytes

URL = "https://data-api.ecb.europa.eu/service/data/EXR/M.GBP+USD.EUR.SP00.A"
PARAMS = {"startPeriod": "2014-01", "endPeriod": "2025-12", "format": "csvdata"}
LICENCE = "ESCB statistics reuse policy: free reuse with source acknowledged"


def cache_path() -> Path:
    return config.RAW / "ecb" / "exr_monthly.csv"


def fetch(manifest: Manifest) -> None:
    path = cache_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(get_bytes(URL, PARAMS))
    manifest.record(
        path.relative_to(config.ROOT).as_posix(),
        path.read_bytes(),
        URL,
        "2014-01..2025-12",
        LICENCE,
    )


def load_rates(source: str | bytes | None = None) -> dict[tuple[str, str], float]:
    """Return ``{(currency, 'YYYY-MM'): units of currency per euro}``."""
    if source is None:
        source = cache_path().read_bytes()
    if isinstance(source, bytes):
        source = source.decode("utf-8")
    frame = pd.read_csv(io.StringIO(source))
    return {
        (row.CURRENCY, str(row.TIME_PERIOD)): float(row.OBS_VALUE)
        for row in frame.itertuples(index=False)
    }


def previous_month(day: date) -> str:
    year, month = (day.year, day.month - 1) if day.month > 1 else (day.year - 1, 12)
    return f"{year:04d}-{month:02d}"


def to_eur(amount: float, currency: str, day: date, rates: dict) -> float:
    """Convert with the last full month before ``day``, so no later rate is used."""
    if currency == "EUR":
        return float(amount)
    return float(amount) / rates[(currency, previous_month(day))]
