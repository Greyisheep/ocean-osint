from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from dateutil import parser

from ocean_osint.domain.models import PositionReport, RawIngestRecord, SourceClass, Vessel, VoyageSignal
from ocean_osint.infrastructure.sources.common import ensure_utc, payload_hash

# AISStream documents a maximum of 50 MMSI filters per subscription.
AISSTREAM_MAX_FILTERS_SHIP_MMSI = 50

AISSTREAM_TIME_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2})(?:\.(?P<fraction>\d+))? (?P<offset>[+-]\d{4}) UTC$"
)


def cap_ship_mmsi_list(
    ship_mmsi: list[str] | None,
    *,
    max_count: int = AISSTREAM_MAX_FILTERS_SHIP_MMSI,
) -> tuple[list[str], list[str]]:
    """Return (capped_unique_mmsi, overflow_mmsi) preserving first-seen order."""
    if not ship_mmsi:
        return [], []
    seen: list[str] = []
    lookup: set[str] = set()
    for item in ship_mmsi:
        text = str(item).strip()
        if not text or text in lookup:
            continue
        lookup.add(text)
        seen.append(text)
    return seen[:max_count], seen[max_count:]


def build_subscription_message(
    api_key: str,
    *,
    bounding_boxes: list[list[list[float]]] | None = None,
    message_types: list[str] | None = None,
    ship_mmsi: list[str] | None = None,
    cap_mmsi: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"APIKey": api_key}
    if bounding_boxes:
        payload["BoundingBoxes"] = bounding_boxes
    if message_types:
        payload["FilterMessageTypes"] = message_types
    if ship_mmsi:
        mmsi_list = ship_mmsi
        if cap_mmsi:
            mmsi_list, _overflow = cap_ship_mmsi_list(ship_mmsi)
        payload["FiltersShipMMSI"] = mmsi_list
    return payload


def _parse_time(value: str | None, fallback: datetime) -> datetime:
    if not value:
        return fallback
    if isinstance(value, dict):
        month = value.get("Month") or value.get("month")
        day = value.get("Day") or value.get("day")
        hour = value.get("Hour") or value.get("hour") or 0
        minute = value.get("Minute") or value.get("minute") or 0
        if month and day:
            year = fallback.year
            candidate = datetime(year, int(month), int(day), int(hour), int(minute), tzinfo=UTC)
            if (candidate - fallback).days < -90:
                candidate = candidate.replace(year=year + 1)
            elif (candidate - fallback).days > 180:
                candidate = candidate.replace(year=year - 1)
            return candidate
        return fallback
    match = AISSTREAM_TIME_RE.match(value)
    if match:
        fraction = (match.group("fraction") or "")[:6]
        fraction_part = f".{fraction}" if fraction else ""
        normalized = f"{match.group('date')}T{match.group('time')}{fraction_part}{match.group('offset')}"
        return ensure_utc(parser.isoparse(normalized)) or fallback
    try:
        parsed = parser.isoparse(value)
    except ValueError:
        parsed = parser.parse(value)
    return ensure_utc(parsed) or fallback


def normalize_message(message: dict[str, Any], *, received_at: datetime | None = None) -> dict[str, list[Any] | RawIngestRecord]:
    received_at = ensure_utc(received_at or datetime.now(UTC)) or datetime.now(UTC)
    raw_payload = str(message)
    raw = RawIngestRecord(
        source="aisstream",
        source_class=SourceClass.PUBLIC_API_TERMS,
        observed_at=None,
        received_at=received_at,
        payload_format="json",
        payload_hash=payload_hash(raw_payload),
        payload=raw_payload,
    )

    envelope = message.get("MetaData", {})
    vessel_mmsi = str(envelope.get("MMSI") or "")
    ship_name = envelope.get("ShipName")
    time_utc = _parse_time(envelope.get("time_utc"), received_at)
    content = message.get("Message", {})

    vessels: list[Vessel] = []
    positions: list[PositionReport] = []
    voyage_signals: list[VoyageSignal] = []

    static_data = content.get("ShipStaticData")
    if static_data:
        vessels.append(
            Vessel(
                imo=str(static_data.get("ImoNumber") or "") or None,
                mmsi=vessel_mmsi or None,
                callsign=static_data.get("CallSign"),
                name=ship_name or static_data.get("Name"),
                flag=None,
                operator=None,
                vessel_type=str(static_data.get("Type") or "") or None,
            )
        )
        voyage_signals.append(
            VoyageSignal(
                source="aisstream",
                observed_at=time_utc,
                vessel_imo=str(static_data.get("ImoNumber") or "") or None,
                vessel_mmsi=vessel_mmsi or None,
                destination_text=static_data.get("Destination"),
                eta=_parse_time(static_data.get("Eta"), time_utc) if static_data.get("Eta") else None,
                status="static_data",
                metadata={"ship_name": ship_name},
            )
        )

    position_report = content.get("PositionReport")
    if position_report:
        positions.append(
            PositionReport(
                source="aisstream",
                timestamp=time_utc,
                vessel_mmsi=vessel_mmsi or None,
                vessel_name=ship_name,
                latitude=float(position_report["Latitude"]),
                longitude=float(position_report["Longitude"]),
                speed_knots=float(position_report.get("Sog")) if position_report.get("Sog") is not None else None,
                course_degrees=float(position_report.get("Cog")) if position_report.get("Cog") is not None else None,
                heading_degrees=float(position_report.get("TrueHeading")) if position_report.get("TrueHeading") is not None else None,
                nav_status=str(position_report.get("NavigationalStatus") or "") or None,
                destination_text=None,
            )
        )

    return {"raw": raw, "vessels": vessels, "positions": positions, "voyage_signals": voyage_signals}
