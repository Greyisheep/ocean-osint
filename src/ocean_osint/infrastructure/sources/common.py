from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterable
from datetime import UTC, datetime
from io import StringIO

from bs4 import BeautifulSoup


def payload_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_csv_rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(StringIO(text)))


def html_tables(html: str) -> list[list[dict[str, str]]]:
    soup = BeautifulSoup(html, "html.parser")
    tables: list[list[dict[str, str]]] = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        header_cells = [cell.get_text(" ", strip=True) for cell in rows[0].find_all(["th", "td"])]
        if not header_cells:
            continue
        entries: list[dict[str, str]] = []
        for row in rows[1:]:
            values = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            if not values:
                continue
            padded = values + [""] * max(0, len(header_cells) - len(values))
            entries.append(dict(zip(header_cells, padded, strict=False)))
        tables.append(entries)
    return tables


def first_non_empty(mapping: dict[str, str], *keys: str) -> str | None:
    for key in keys:
        value = mapping.get(key)
        if value:
            return value
    return None


def compact(items: Iterable[str | None]) -> list[str]:
    return [item for item in items if item]
