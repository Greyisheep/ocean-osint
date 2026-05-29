from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from dateutil import parser

from ocean_osint.domain.models import Claim, ClaimType, PortEvent, RawIngestRecord, SourceClass, Vessel
from ocean_osint.infrastructure.sources.common import payload_hash


def _json_payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _flatten_scalars(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, dict):
        values: list[str] = []
        for item in value.values():
            values.extend(_flatten_scalars(item))
        return values
    if isinstance(value, list):
        values: list[str] = []
        for item in value:
            values.extend(_flatten_scalars(item))
        return values
    text = str(value).strip()
    return [text] if text else []


def _collect_values(payload: Any, keys: set[str]) -> list[str]:
    values: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            normalized_key = _normalize_key(key)
            if normalized_key in keys:
                values.extend(_flatten_scalars(value))
            values.extend(_collect_values(value, keys))
    elif isinstance(payload, list):
        for item in payload:
            values.extend(_collect_values(item, keys))
    return values


def _first_text(payload: Any, keys: set[str]) -> str | None:
    for value in _collect_values(payload, keys):
        text = str(value).strip()
        if text:
            return text
    return None


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value).strip().upper()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _parse_time(value: str | None, fallback: datetime) -> datetime:
    if not value:
        return fallback
    dt = parser.isoparse(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def normalize_vessel_entry(
    payload: dict[str, Any],
    *,
    received_at: datetime | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    received_at = received_at or datetime.now(UTC)
    raw_text = _json_payload(payload)
    gfw_vessel_id = _first_text(payload, {"vesselid"})
    primary_name = _first_text(
        payload,
        {
            "shipname",
            "vesselname",
            "name",
        },
    )
    known_mmsi = _dedupe(_collect_values(payload, {"mmsi"}))
    aliases = _dedupe(
        [primary_name or "", *_collect_values(payload, {"shipname", "vesselname", "name", "names", "previousnames"})]
    )
    metadata = {
        "gfw_vessel_id": gfw_vessel_id,
        "known_mmsi": known_mmsi,
        "alternate_mmsi": known_mmsi[1:] if len(known_mmsi) > 1 else [],
        "gfw_query": query,
    }
    vessel = Vessel(
        imo=_first_text(payload, {"imo", "imonumber"}),
        mmsi=known_mmsi[0] if known_mmsi else None,
        callsign=_first_text(payload, {"callsign", "callsigns"}),
        name=primary_name,
        aliases=aliases,
        flag=_first_text(payload, {"flag", "flagstate", "flagname"}),
        operator=_first_text(payload, {"operator", "operatorname", "company", "companyname", "owner", "ownername"}),
        vessel_type=_first_text(payload, {"shiptype", "vesseltype"}),
        metadata={key: value for key, value in metadata.items() if value not in (None, [], "")},
    )
    raw = RawIngestRecord(
        source="global_fishing_watch",
        source_class=SourceClass.PUBLIC_API_TERMS,
        observed_at=None,
        received_at=received_at,
        payload_format="json",
        payload_hash=payload_hash(raw_text),
        payload=raw_text,
        metadata={"gfw_kind": "vessel_identity", **({"gfw_query": query} if query else {})},
    )
    return {"raw": raw, "vessel": vessel, "gfw_vessel_id": gfw_vessel_id}


def normalize_port_visit_event(
    payload: dict[str, Any],
    *,
    vessel: dict[str, Any] | Vessel | None = None,
    received_at: datetime | None = None,
) -> dict[str, Any]:
    received_at = received_at or datetime.now(UTC)
    raw_text = _json_payload(payload)
    vessel_context = vessel.model_dump(mode="json") if isinstance(vessel, Vessel) else dict(vessel or {})
    port_name = _first_text(payload, {"portname", "portlabel", "port"})
    if not port_name:
        raise ValueError("GFW port visit event missing port name.")
    observed_at = _parse_time(
        _first_text(payload, {"start", "eventstart", "startdate", "timestamp"}),
        received_at,
    )
    eta_value = _first_text(payload, {"end", "eventend", "enddate", "eta"})
    metadata = {
        "gfw_event_id": _first_text(payload, {"id", "eventid"}),
        "gfw_event_type": _first_text(payload, {"eventtype", "type"}),
        "gfw_vessel_id": vessel_context.get("gfw_vessel_id")
        or _first_text(payload, {"vesselid"}),
        "event_start": _first_text(payload, {"start", "eventstart", "startdate"}),
        "event_end": _first_text(payload, {"end", "eventend", "enddate"}),
    }
    event = PortEvent(
        source="global_fishing_watch",
        observed_at=observed_at,
        vessel_imo=vessel_context.get("imo") or _first_text(payload, {"imo", "imonumber"}),
        vessel_mmsi=vessel_context.get("mmsi") or _first_text(payload, {"mmsi"}),
        vessel_name=vessel_context.get("name") or _first_text(payload, {"shipname", "vesselname", "name"}),
        port_name=port_name,
        terminal=_first_text(payload, {"terminal", "berth"}),
        event_type=_first_text(payload, {"eventtype", "type", "visittype"}) or "port_visit",
        eta=_parse_time(eta_value, observed_at) if eta_value else None,
        metadata={key: value for key, value in metadata.items() if value not in (None, "")},
    )
    raw = RawIngestRecord(
        source="global_fishing_watch",
        source_class=SourceClass.PUBLIC_API_TERMS,
        observed_at=observed_at,
        received_at=received_at,
        payload_format="json",
        payload_hash=payload_hash(raw_text),
        payload=raw_text,
        metadata={"gfw_kind": "port_visit_event"},
    )
    return {"raw": raw, "event": event}


def normalize_gap_event(
    payload: dict[str, Any],
    *,
    received_at: datetime | None = None,
    subject_ref: str | None = None,
    subject_type: str = "vessel",
    vessel: dict[str, Any] | Vessel | None = None,
) -> dict[str, Any]:
    received_at = received_at or datetime.now(UTC)
    raw_text = _json_payload(payload)
    vessel_context = vessel.model_dump(mode="json") if isinstance(vessel, Vessel) else dict(vessel or {})
    raw = RawIngestRecord(
        source="global_fishing_watch",
        source_class=SourceClass.PUBLIC_API_TERMS,
        observed_at=None,
        received_at=received_at,
        payload_format="json",
        payload_hash=payload_hash(raw_text),
        payload=raw_text,
        metadata={"gfw_kind": "gap_event"},
    )
    event_time = _parse_time(
        _first_text(payload, {"start", "eventstart", "startdate", "timestamp"}),
        received_at,
    )
    gfw_vessel_id = vessel_context.get("gfw_vessel_id") or _first_text(payload, {"vesselid"})
    vessel_mmsi = vessel_context.get("mmsi") or _first_text(payload, {"mmsi"})
    vessel_imo = vessel_context.get("imo") or _first_text(payload, {"imo", "imonumber"})
    vessel_name = vessel_context.get("name") or _first_text(payload, {"shipname", "vesselname", "name"})
    derived_subject_ref = (
        subject_ref
        or gfw_vessel_id
        or vessel_imo
        or vessel_mmsi
        or vessel_name
        or "unknown"
    )
    claim = Claim(
        claim_type=ClaimType.WENT_DARK,
        subject_type=subject_type,
        subject_ref=derived_subject_ref,
        confidence=0.75,
        source="global_fishing_watch",
        observed_at=event_time,
        details={
            "gfw_event_id": _first_text(payload, {"id", "eventid"}),
            "gfw_vessel_id": gfw_vessel_id,
            "vessel_imo": vessel_imo,
            "vessel_mmsi": vessel_mmsi,
            "vessel_name": vessel_name,
            "event_type": _first_text(payload, {"eventtype", "type"}) or "gap",
            "start": _first_text(payload, {"start", "eventstart", "startdate"}),
            "end": _first_text(payload, {"end", "eventend", "enddate"}),
            "latitude": _first_text(payload, {"lat", "latitude"}),
            "longitude": _first_text(payload, {"lon", "longitude"}),
            "event": payload,
        },
    )
    return {"raw": raw, "claim": claim}


def normalize_detection(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "latitude": payload.get("lat") or payload.get("latitude"),
        "longitude": payload.get("lon") or payload.get("longitude"),
        "confidence": payload.get("confidence"),
        "timestamp": payload.get("timestamp"),
    }
