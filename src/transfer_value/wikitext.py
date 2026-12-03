"""Minimal parser for the wikitable markup used by Wikipedia transfer lists.

Only the constructs those pages use are handled: tables with ``rowspan`` /
``colspan``, links, sorting templates, flag icons and ``<ref>`` citations.
Anything the parser does not understand is left in the text so that downstream
validation can flag it instead of silently dropping it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urlparse

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_REF = re.compile(
    r"<ref(?P<attrs>[^>/]*(?:/(?!>)[^>/]*)*)(?:/>|>(?P<body>.*?)</ref\s*>)", re.S | re.I
)
_REF_NAME = re.compile(r"""name\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s/>]+))""", re.I)
_URL = re.compile(r"\|\s*url\s*=\s*(https?://[^\s|}<]+)|\[(https?://[^\s\]]+)", re.I)
_ARCHIVE = re.compile(r"\|\s*archive-?url\s*=\s*(https?://[^\s|}<]+)", re.I)
_LINK = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]")
_ATTR = re.compile(r"""(rowspan|colspan)\s*=\s*["']?(\d+)""", re.I)
_DIRECTION = re.compile(r"^\s*(?:in|out)\s*:?\s*$", re.I)
_HEADING = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$", re.M)


@dataclass
class Cell:
    """One table cell with its cleaned text, first link target and cited domains."""

    raw: str
    text: str
    link: str | None = None
    domains: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    is_header: bool = False
    colspan: int = 1


def _urls(blob: str) -> list[str]:
    """Cited addresses, followed by any archive copies."""
    cited = [match.group(1) or match.group(2) for match in _URL.finditer(blob)]
    return cited + [match.group(1) for match in _ARCHIVE.finditer(blob)]


def _domains(blob: str) -> list[str]:
    found = []
    for match in _URL.finditer(blob):
        url = match.group(1) or match.group(2)
        host = (urlparse(url).hostname or "").lower()
        if host:
            found.append(host.removeprefix("www."))
    return found


Citation = tuple[list[str], list[str]]  # cited domains, cited and archive URLs


def extract_refs(wikitext: str) -> tuple[str, dict[str, Citation]]:
    """Replace each ``<ref>`` with a placeholder and return what it cites.

    Named references are resolved page-wide, so a reuse such as
    ``<ref name="x"/>`` carries the sources of the original definition.
    """
    wikitext = _COMMENT.sub("", wikitext)
    named: dict[str, Citation] = {}
    for match in _REF.finditer(wikitext):
        name = _REF_NAME.search(match.group("attrs") or "")
        if name and match.group("body"):
            key = next(g for g in name.groups() if g is not None)
            body = match.group("body")
            named.setdefault(key, (_domains(body), _urls(body)))

    table: dict[str, Citation] = {}

    def replace(match: re.Match[str]) -> str:
        name = _REF_NAME.search(match.group("attrs") or "")
        body = match.group("body") or ""
        cited: Citation = (_domains(body), _urls(body))
        if not cited[0] and name:
            cited = named.get(next(g for g in name.groups() if g is not None), cited)
        token = f"\x00R{len(table)}\x00"
        table[token] = cited
        return token

    return _REF.sub(replace, wikitext), table


def split_top_level(text: str, separator: str) -> list[str]:
    """Split on ``separator`` only outside ``{{ }}`` and ``[[ ]]``."""
    parts: list[str] = []
    depth = 0
    start = 0
    i = 0
    n = len(text)
    while i < n:
        pair = text[i : i + 2]
        if pair in ("{{", "[["):
            depth += 1
            i += 2
        elif pair in ("}}", "]]"):
            depth = max(depth - 1, 0)
            i += 2
        elif depth == 0 and text.startswith(separator, i):
            parts.append(text[start:i])
            i += len(separator)
            start = i
        else:
            i += 1
    parts.append(text[start:])
    return parts


def _render_template(name: str, args: list[str]) -> str:
    name = name.strip().lower()
    positional = [a for a in args if "=" not in a]
    if name == "sortname" and len(positional) >= 2:
        first, last = positional[0].strip(), positional[1].strip()
        display = f"{first} {last}".strip()
        dab = [a.split("=", 1)[1].strip() for a in args if a.strip().startswith("dab=")]
        target = positional[2].strip() if len(positional) > 2 and positional[2].strip() else display
        if dab and target == display:
            target = f"{display} ({dab[0]})"
        return f"[[{target}|{display}]]"
    if name == "sort" and len(positional) >= 2:
        return positional[1]
    if name in ("dts", "date table sorting"):
        values = [p.strip() for p in positional if p.strip()]
        if len(values) >= 3 and all(v.isdigit() for v in values[:3]):
            year, month, day = (int(v) for v in values[:3])
            return f"{year:04d}-{month:02d}-{day:02d}"
        return values[0] if values else ""
    if name in ("nts", "ntsh0", "formatnum"):
        return positional[0] if positional else ""
    if name in ("nowrap", "small", "center", "nobr"):
        return "|".join(args)
    if name in ("€", "£", "$"):
        return name + (positional[0] if positional else "")
    return ""  # flags, sort keys, citation-needed and other decorations


def expand_templates(text: str) -> str:
    """Expand innermost templates first until none remain."""
    pattern = re.compile(r"\{\{([^{}]*)\}\}")
    for _ in range(10):

        def replace(match: re.Match[str]) -> str:
            parts = split_top_level(match.group(1), "|")
            return _render_template(parts[0], parts[1:])

        text, count = pattern.subn(replace, text)
        if not count:
            break
    return text


def make_cell(source: str, refs: dict[str, Citation], is_header: bool = False) -> Cell:
    """Build a :class:`Cell` from the source of one cell (attributes removed)."""
    domains: list[str] = []
    urls: list[str] = []
    for token in re.findall(r"\x00R\d+\x00", source):
        cited_domains, cited_urls = refs.get(token, ([], []))
        domains.extend(cited_domains)
        urls.extend(cited_urls)
    body = re.sub(r"\x00R\d+\x00", "", source)
    body = expand_templates(body)
    body = re.sub(r"<span[^>]*display\s*:\s*none[^>]*>.*?</span>", "", body, flags=re.S | re.I)
    body = re.sub(r"<sup\b[^>]*>.*?</sup>", "", body, flags=re.S | re.I)
    body = re.sub(r"<br\s*/?>", " ", body, flags=re.I)
    body = re.sub(r"<[^>]+>", "", body)
    link = None
    for match in _LINK.finditer(body):
        target = match.group(1).strip()
        if not target.lower().startswith(("file:", "image:", "category:")):
            link = target.split("#")[0].strip() or None
            break
    body = _LINK.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), body)
    body = body.replace("'''", "").replace("''", "").replace("&nbsp;", " ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", body).strip()
    return Cell(
        raw=source, text=text, link=link, domains=domains, urls=urls, is_header=is_header
    )


def _split_attributes(cell: str) -> tuple[str, str]:
    pieces = split_top_level(cell, "|")
    if len(pieces) >= 2 and re.search(r"=|^\s*$", pieces[0]) and "[[" not in pieces[0]:
        return pieces[0], "|".join(pieces[1:])
    return "", cell


def _table_blocks(text: str) -> Iterator[tuple[int, str]]:
    stack: list[int] = []
    for match in re.finditer(r"^[ \t:]*(\{\||\|\})", text, re.M):
        if match.group(1) == "{|":
            stack.append(match.end())
        elif stack:
            start = stack.pop()
            yield start, text[start : match.start()]


def _rows(block: str) -> Iterator[list[tuple[str, str, bool]]]:
    """Yield rows as lists of ``(attributes, content, is_header)``."""
    current: list[list] = []
    for line in block.split("\n"):
        stripped = line.strip()
        if stripped.startswith("|-"):
            if current:
                yield [tuple(c) for c in current]
            current = []
        elif stripped.startswith("|+"):
            continue
        elif stripped.startswith(("|", "!")):
            header = stripped[0] == "!"
            body = stripped[1:]
            pieces = split_top_level(body, "||")
            if header:
                pieces = [p for piece in pieces for p in split_top_level(piece, "!!")]
            for piece in pieces:
                attrs, content = _split_attributes(piece)
                current.append([attrs, content, header])
        elif current and stripped:
            current[-1][1] += "\n" + line
    if current:
        yield [tuple(c) for c in current]


@dataclass
class Table:
    """A parsed table and the section headings (outermost first) that contain it."""

    headings: list[Cell]
    rows: list[list[Cell]]


def _headings_before(text: str, position: int, refs: dict[str, list[str]]) -> list[Cell]:
    trail: list[tuple[int, str]] = []
    for match in _HEADING.finditer(text, 0, position):
        level, title = len(match.group(1)), match.group(2)
        # Some pages give "In" and "Out" the same level as the club above them:
        # such a heading replaces an earlier direction but not the club.
        direction = bool(_DIRECTION.match(title))
        trail = [
            item
            for item in trail
            if item[0] < level
            or (direction and item[0] == level and not _DIRECTION.match(item[1]))
        ] + [(level, title)]
    return [make_cell(title, refs) for _, title in trail]


def _grid(block: str, refs: dict[str, list[str]]) -> list[list[Cell]]:
    grid: list[list[Cell]] = []
    pending: dict[int, tuple[Cell, int]] = {}
    for row in _rows(block):
        out: list[Cell] = []
        column = 0
        queue = list(row)
        while queue or column in pending:
            if column in pending:
                cell, remaining = pending[column]
                out.append(cell)
                if remaining <= 1:
                    del pending[column]
                else:
                    pending[column] = (cell, remaining - 1)
                column += 1
                continue
            attrs, content, header = queue.pop(0)
            spans = {k.lower(): int(v) for k, v in _ATTR.findall(attrs)}
            cell = make_cell(content, refs, header)
            cell.colspan = max(spans.get("colspan", 1), 1)
            rowspan = max(spans.get("rowspan", 1), 1)
            for _ in range(cell.colspan):
                out.append(cell)
                if rowspan > 1:
                    pending[column] = (cell, rowspan - 1)
                column += 1
        if out:
            grid.append(out)
    return grid


def parse_tables(wikitext: str) -> list[Table]:
    """Return every table, with row and column spans expanded."""
    text, refs = extract_refs(wikitext)
    return [
        Table(headings=_headings_before(text, start, refs), rows=_grid(block, refs))
        for start, block in _table_blocks(text)
    ]
