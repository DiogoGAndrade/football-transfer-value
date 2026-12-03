"""Turn transfer-list wikitext into one record per table row."""

from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

from . import wikitext
from .fees import parse_fee

_GENERIC_HEADINGS = {"in", "out", "loans", "transfers", "in:", "out:", "loan returns"}
_DATE_FORMATS = ("%Y-%m-%d", "%d %B %Y", "%B %d, %Y", "%d %b %Y", "%B %d %Y")


def parse_date(text: str) -> date | None:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _columns(header: list[str]) -> dict[str, int] | None:
    """Map a header row to column indices; ``None`` if it is not a fee table."""
    mapping: dict[str, int] = {}
    for index, raw in enumerate(header):
        name = raw.lower().strip(" .:")
        if name == "date":
            mapping["date"] = index
        elif name in ("name", "player"):
            mapping["player"] = index
        elif name == "from" or name.startswith("moving from"):
            mapping["from"] = index
        elif name == "to" or name.startswith("moving to"):
            mapping["to"] = index
        elif name == "type":
            mapping["type"] = index
        elif name.startswith("fee"):
            mapping["fee"] = index
    if {"player", "fee"} <= mapping.keys() and ({"from", "to"} & mapping.keys()):
        return mapping
    return None


def _section_club(headings: list[wikitext.Cell]) -> wikitext.Cell | None:
    for cell in reversed(headings):
        if cell.text and cell.text.lower() not in _GENERIC_HEADINGS:
            return cell
    return None


def extract_rows(source: str, title: str, revid: int, country: str, year: int) -> list[dict]:
    """Return raw records from every fee table of one page revision."""
    records: list[dict] = []
    for table_index, table in enumerate(wikitext.parse_tables(source)):
        columns = None
        for row_index, row in enumerate(table.rows):
            if all(cell.is_header for cell in row):
                found = _columns([cell.text for cell in row])
                columns = found or columns
                continue
            if columns is None or len(row) <= max(columns["player"], columns["fee"]):
                continue

            def get(name: str, row=row, columns=columns) -> wikitext.Cell | None:
                index = columns.get(name)
                return row[index] if index is not None and index < len(row) else None

            player, fee, kind = get("player"), get("fee"), get("type")
            origin, destination = get("from"), get("to")
            side = "both"
            if origin is None or destination is None:
                club = _section_club(table.headings)
                if destination is None:  # an "In" table: the section club buys
                    destination, side = club, "buyer"
                else:  # an "Out" table: the section club sells
                    origin, side = club, "seller"
            if not player.text:
                continue
            domains = sorted({d for cell in row for d in cell.domains})
            urls = list(dict.fromkeys(u for cell in row for u in cell.urls))
            date_cell = get("date")
            # colspan makes "Loan" fill both the type and fee columns.
            type_text = "" if kind is None else kind.text
            record = {
                "source_page": title,
                "revid": revid,
                "list_country": country,
                "window_year": year,
                "table_index": table_index,
                "row_index": row_index,
                "side": side,
                "date_text": "" if date_cell is None else date_cell.text,
                "date": None if date_cell is None else parse_date(date_cell.text),
                "player_name": player.text,
                "player_link": player.link,
                "from_name": "" if origin is None else origin.text,
                "from_link": None if origin is None else origin.link,
                "to_name": "" if destination is None else destination.text,
                "to_link": None if destination is None else destination.link,
                "type_text": type_text,
                "fee_text": fee.text,
                "cited_domains": ";".join(domains),
                "cited_urls": " ".join(urls),
            }
            record.update(parse_fee(fee.text, type_text).as_dict())
            records.append(record)
    return records


def rows_frame(records: list[dict]) -> pd.DataFrame:
    return pd.DataFrame.from_records(records)
