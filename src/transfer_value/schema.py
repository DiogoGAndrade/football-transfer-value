"""Schema and invariant checks. A violation stops the pipeline."""

from __future__ import annotations

import pandas as pd

from . import fees

ROW_COLUMNS = [
    "source_page", "revid", "list_country", "window_year", "side", "date", "player_name",
    "player_link", "from_name", "from_link", "to_name", "to_link", "fee_text", "cited_domains",
    "transfer_type", "fee_amount", "currency", "qualifier", "itemised_addons",
]  # fmt: skip
DEAL_COLUMNS = [
    "transfer_id", "player_id", "window_year", "date", "from_id", "to_id", "transfer_type",
    "fee_eur", "conflicts",
]  # fmt: skip
TRANSFER_TYPES = {
    fees.PERMANENT_PAID, fees.PERMANENT_UNDISCLOSED, fees.FREE, fees.LOAN, fees.LOAN_RETURN,
    fees.EXCHANGE, fees.NON_MARKET, fees.UNKNOWN,
}  # fmt: skip


class SchemaError(ValueError):
    pass


def _require(frame: pd.DataFrame, columns: list[str], name: str) -> None:
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise SchemaError(f"{name}: missing columns {missing}")
    if frame.empty:
        raise SchemaError(f"{name}: no rows")


def validate_rows(rows: pd.DataFrame) -> None:
    _require(rows, ROW_COLUMNS, "rows")
    unknown = set(rows["transfer_type"]) - TRANSFER_TYPES
    if unknown:
        raise SchemaError(f"rows: unknown transfer types {unknown}")
    paid = rows["transfer_type"] == fees.PERMANENT_PAID
    if rows.loc[paid, "fee_amount"].isna().any() or (rows.loc[paid, "fee_amount"] <= 0).any():
        raise SchemaError("rows: a paid transfer has no positive amount")
    if rows.loc[~paid, "fee_amount"].notna().any():
        raise SchemaError("rows: a non-paid row carries a transfer fee")
    if not rows.loc[paid, "currency"].isin(["EUR", "GBP", "USD"]).all():
        raise SchemaError("rows: unsupported currency")


def validate_deals(deals: pd.DataFrame) -> None:
    _require(deals, DEAL_COLUMNS, "deals")
    if deals["transfer_id"].duplicated().any():
        raise SchemaError("deals: duplicate transfer_id")
    paid = deals["transfer_type"] == fees.PERMANENT_PAID
    if deals.loc[~paid, "fee_eur"].notna().any():
        raise SchemaError("deals: a non-paid deal carries a fee")
    if (deals.loc[paid, "fee_eur"].dropna() <= 0).any():
        raise SchemaError("deals: non-positive fee")
