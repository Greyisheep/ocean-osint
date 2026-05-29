from __future__ import annotations

from collections.abc import Iterable

from ocean_osint.domain.models import PortEvent
from ocean_osint.domain.services.eta import destination_matches_lagos

LAGOS_PORT_TERMS = {"LAGOS", "TIN CAN", "APAPA", "PTML", "LEKKI"}


def is_lagos_port_event(event: PortEvent) -> bool:
    target = f"{event.port_name} {event.terminal or ''}".upper()
    return any(term in target for term in LAGOS_PORT_TERMS)


def latest_port_event(events: Iterable[PortEvent]) -> PortEvent | None:
    ordered = sorted(events, key=lambda event: event.observed_at, reverse=True)
    return ordered[0] if ordered else None


def summarize_port_state(events: Iterable[PortEvent]) -> str:
    latest = latest_port_event(events)
    return latest.event_type if latest else "unknown"


def likely_lagos_case(events: Iterable[PortEvent], destination_text: str | None = None) -> bool:
    if destination_matches_lagos(destination_text):
        return True
    return any(is_lagos_port_event(event) for event in events)
