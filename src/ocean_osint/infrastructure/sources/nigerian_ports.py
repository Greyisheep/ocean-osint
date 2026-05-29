from __future__ import annotations

from datetime import UTC, datetime

from bs4 import BeautifulSoup
from dateutil import parser

from ocean_osint.domain.models import PortEvent, SourceClass, SourceHealth, SourceStatus

EVENT_KEYWORDS = {
    "EXPECTED": "expected",
    "AWAITING BERTH": "awaiting_berth",
    "AT BERTH": "berthed",
    "DEPARTED": "departed",
}


def _parse_datetime(value: str | None, fallback: datetime) -> datetime:
    if not value:
        return fallback
    try:
        dt = parser.parse(value)
    except (ValueError, TypeError):
        return fallback
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _detect_event_type(label: str) -> str:
    upper = label.upper()
    for keyword, event_type in EVENT_KEYWORDS.items():
        if keyword in upper:
            return event_type
    return "observed"


def parse_shipping_position_page(html: str, *, observed_at: datetime | None = None) -> list[PortEvent]:
    observed_at = observed_at or datetime.now(UTC)
    soup = BeautifulSoup(html, "html.parser")
    events: list[PortEvent] = []

    for table in soup.find_all("table"):
        header = table.find_previous(["h1", "h2", "h3", "h4", "h5", "h6"])
        event_type = _detect_event_type(header.get_text(" ", strip=True) if header else "")

        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        columns = [cell.get_text(" ", strip=True) for cell in rows[0].find_all(["th", "td"])]
        for row in rows[1:]:
            values = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            if not values:
                continue
            entry = dict(zip(columns, values, strict=False))
            vessel_name = entry.get("Ship") or entry.get("Vessel Name") or entry.get("Vessel")
            terminal = entry.get("Terminal") or entry.get("Berth")
            eta = entry.get("Expected Time (ETA)") or entry.get("ETD")
            if not vessel_name:
                continue
            port_name = "Lagos"
            if terminal and "TINCAN" in terminal.upper():
                port_name = "Lagos - Tincan"
            elif terminal and "APAPA" in terminal.upper():
                port_name = "Lagos - Apapa"
            events.append(
                PortEvent(
                    source="nigerian_ports",
                    observed_at=observed_at,
                    vessel_imo=entry.get("IMO NUMBER") or entry.get("IMO Number"),
                    vessel_name=vessel_name,
                    port_name=port_name,
                    terminal=terminal,
                    event_type=event_type,
                    eta=_parse_datetime(eta, observed_at),
                    metadata=entry,
                )
            )
    return events


def build_health(*, last_success_at: datetime | None, validated: bool, parsed_events: int, parser_version: str = "1") -> SourceHealth:
    if not validated:
        return SourceHealth(
            source="nigerian_ports",
            source_class=SourceClass.ANALYST_REFERENCE_ONLY,
            source_status=SourceStatus.MANUAL,
            last_success_at=last_success_at,
            stale_after_seconds=60 * 60 * 24,
            parser_version=parser_version,
            degraded_reason="Manual-first source pending automation validation.",
        )
    return SourceHealth(
        source="nigerian_ports",
        source_class=SourceClass.PUBLIC_API_TERMS,
        source_status=SourceStatus.HEALTHY if parsed_events > 0 else SourceStatus.DEGRADED,
        last_success_at=last_success_at,
        stale_after_seconds=60 * 60 * 24,
        parser_version=parser_version,
        degraded_reason=None if parsed_events > 0 else "No Lagos port events parsed.",
    )
