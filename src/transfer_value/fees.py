"""Fee parsing and transfer-type classification.

Rules that must never be broken:

* an undisclosed or unknown fee has no amount (never zero);
* a loan fee is not a transfer fee;
* conditional add-ons are kept apart from the fixed component;
* bounds ("up to", "-plus") and ranges are not point values.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

PERMANENT_PAID = "permanent_paid"
PERMANENT_UNDISCLOSED = "permanent_undisclosed"
FREE = "free"
LOAN = "loan"
LOAN_RETURN = "loan_return"
EXCHANGE = "exchange"
NON_MARKET = "non_market"
UNKNOWN = "unknown"

_CURRENCY = {"€": "EUR", "£": "GBP", "$": "USD", "eur": "EUR", "gbp": "GBP", "usd": "USD"}
_NUMBER = r"\d{1,3}(?:[ .,]\d{3})+(?!\d)|\d+(?:[.,]\d+)?"
_UNIT = r"(?:billion|bn|million|mln|m|thousand|k)(?![a-z])"
_SYMBOL = r"[€£$]"
_AMOUNT = re.compile(
    rf"(?P<pre>{_SYMBOL})?\s*(?P<num>{_NUMBER})\s*(?P<unit>{_UNIT})?\s*(?P<post>{_SYMBOL})?", re.I
)
_RANGE = re.compile(rf"(?:{_NUMBER})\s*(?:{_UNIT})?\s*(?:-|–|—|\bto\b|/)\s*{_SYMBOL}?\s*\d", re.I)


@dataclass(frozen=True)
class FeeRecord:
    transfer_type: str
    fee_amount: float | None = None
    fee_addons: float | None = None
    currency: str | None = None
    qualifier: str | None = None  # exact | approximate | lower_bound | upper_bound | range
    itemised_addons: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


def _to_number(num: str, unit: str | None) -> float:
    if re.fullmatch(r"\d{1,3}(?:[ .,]\d{3})+", num) and not (unit and re.search(r"[.,]", num)):
        value = float(re.sub(r"[ .,]", "", num))
    else:
        value = float(num.replace(",", "."))
    unit = (unit or "").lower()
    if unit in ("m", "million", "mln"):
        value *= 1_000_000
    elif unit in ("k", "thousand"):
        value *= 1_000
    elif unit in ("bn", "billion"):
        value *= 1_000_000_000
    return round(value, 2)


def _classify_words(fee: str, kind: str) -> str | None:
    """Return a type decided by wording alone, or ``None`` to parse an amount."""
    both = f"{kind} | {fee}"
    if re.search(r"loan return|end of (?:the )?loan|return(?:ed)? from loan", both):
        return LOAN_RETURN
    if re.search(r"\bloan", both):
        return LOAN
    if re.search(r"\bswap|exchange|\btrade\b|part of", both):
        return EXCHANGE
    if re.search(r"compensation|retired|promoted|reserve team|career break", both):
        return NON_MARKET
    if re.search(r"\bfree\b|released|end of contract|contract termina|unattached", both):
        return FREE
    return None


def parse_fee(fee_text: str, type_text: str = "") -> FeeRecord:
    """Classify one fee cell, using the table's ``type`` column when present."""
    fee = re.sub(r"\s+", " ", (fee_text or "")).strip()
    lowered = fee.lower()
    kind = (type_text or "").strip().lower()
    decided = _classify_words(lowered, kind)
    if decided:
        return FeeRecord(decided)
    if re.search(r"und[a-z]*closed|not disclosed|unknown fee", lowered):
        return FeeRecord(PERMANENT_UNDISCLOSED)

    # "+ <player name>" means part of the price was paid in kind.
    if re.search(r"\+\s*(?!add|bonus|var)(?![€£$]?\s?\d)[^\W\d_]{3,}", lowered):
        return FeeRecord(EXCHANGE)

    currency = None
    symbol = re.search(r"[€£$]|\b(?:eur|gbp|usd)\b", lowered)
    if symbol:
        currency = _CURRENCY[symbol.group(0)]
    match = _AMOUNT.search(lowered)
    if not currency or not match:
        return FeeRecord(UNKNOWN)

    head, _, tail = lowered.partition("+")
    itemised = bool(re.search(r"\d|add|bonus|var", tail)) and "+" in lowered
    qualifier = "exact"
    if re.search(r"up to|rising|potential|could|max", head):
        qualifier = "upper_bound"
    elif re.search(r"plus|more than|over|at least|in excess", lowered):
        qualifier = "lower_bound"
    elif re.search(r"[~≈]|around|about|approx|circa|\bc\.|reported|nearly|almost", lowered):
        qualifier = "approximate"
    if _RANGE.search(lowered):
        qualifier = "range"

    match = _AMOUNT.search(head) or match
    unit = match.group("unit")
    tail_match = _AMOUNT.search(tail) if itemised else None
    # "€14+5M": the unit written after the add-on applies to both parts.
    shared_unit = tail_match.group("unit") if tail_match else None
    if not unit and shared_unit and _to_number(match.group("num"), None) < 1000:
        unit = shared_unit
    value = _to_number(match.group("num"), unit)
    if value <= 0:
        return FeeRecord(UNKNOWN)
    if value < 1000:
        # A bare "€5" with no unit is not interpretable.
        return FeeRecord(UNKNOWN)

    addons = None
    if tail_match:
        addons = _to_number(tail_match.group("num"), tail_match.group("unit") or unit)
        if addons < 1000:
            addons = None
    return FeeRecord(PERMANENT_PAID, value, addons, currency, qualifier, itemised)
