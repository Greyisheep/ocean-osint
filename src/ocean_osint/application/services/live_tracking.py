from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any

from sqlalchemy.engine import Connection
from sqlalchemy.engine import Engine
import websockets

from ocean_osint.application.services.ingest import (
    ingest_aisstream,
    ingest_gfw_gap_events_for_vessel,
    ingest_gfw_identity_match,
    ingest_gfw_port_visits_for_vessel,
    ingest_grimaldi,
    ingest_orbcomm_history_for_identities,
    ingest_orbcomm_live_for_identities,
    ingest_sallaum,
)
from ocean_osint.application.services.ports import coordinates_for_port, haversine_nm, nearest_port, port_reference
from ocean_osint.application.services.vessel_history import build_vessel_history_track
from ocean_osint.domain.models import Vessel
from ocean_osint.domain.services.eta import destination_matches_lagos, normalize_destination_text
from ocean_osint.domain.services.identity import normalize_vessel_name
from ocean_osint.domain.services.position import (
    estimate_position_from_track,
    estimate_position_from_voyage,
    position_confidence,
    validate_position_report,
)
from ocean_osint.infrastructure.db.repository import (
    get_orbcomm_refresh_queue_summary,
    get_latest_gfw_gap_event_for_vessel,
    get_latest_port_event_for_vessel,
    get_latest_ais_candidates_for_identity,
    get_latest_ais_candidates_for_vessel_name,
    get_latest_schedule_vessels,
    list_orbcomm_refresh_queue,
    mark_orbcomm_refresh_queue_batch,
    get_recent_positions_for_vessel,
    sync_orbcomm_refresh_queue,
    upsert_watcher_status,
    insert_vessel,
    list_real_vessel_identities,
)
from ocean_osint.infrastructure.sources.aisstream import AISSTREAM_MAX_FILTERS_SHIP_MMSI
from ocean_osint.infrastructure.sources.aisstream_client import (
    build_live_subscription,
    recv_json_line,
    send_subscription,
    websocket_connect_kwargs,
)
from ocean_osint.infrastructure.sources.orbcomm import orbcomm_enabled, priority_vessel_names
from ocean_osint.settings import AppSettings, get_settings

_ORBCOMM_REFRESH_LOCK = Lock()
_ORBCOMM_LAST_REFRESH: dict[str, datetime] = {}


def _chunk_mmsi_for_aisstream_filters(mmsi_values: Iterable[str]) -> list[list[str]]:
    seen: list[str] = []
    lookup: set[str] = set()
    for item in mmsi_values:
        text = str(item).strip()
        if text and text not in lookup:
            lookup.add(text)
            seen.append(text)
    return [
        seen[i : i + AISSTREAM_MAX_FILTERS_SHIP_MMSI]
        for i in range(0, len(seen), AISSTREAM_MAX_FILTERS_SHIP_MMSI)
    ]


def _carrier_label(source: str) -> str:
    return source.replace("_", " ").upper()


def _normalize_match_name(name: str | None) -> str:
    normalized = normalize_vessel_name(name)
    return re.sub(r"^(GRANDE|GREAT)\b", "GRIMALDI_PREFIX", normalized)


def _schedule_targets(schedule_rows: list[dict[str, Any]]) -> dict[str, str]:
    targets: dict[str, str] = {}
    for row in schedule_rows:
        vessel_name = row.get("vessel_name")
        normalized = _normalize_match_name(vessel_name)
        if normalized and normalized not in targets:
            targets[normalized] = vessel_name
    return targets


def _capture_target_name(message: dict[str, Any], *, targets: dict[str, str]) -> str | None:
    ship_name = message.get("MetaData", {}).get("ShipName") or message.get("Message", {}).get("ShipStaticData", {}).get("Name")
    normalized = _normalize_match_name(ship_name)
    return normalized if normalized in targets else None


def _candidate_query_names(name: str | None) -> list[str]:
    normalized = normalize_vessel_name(name)
    if not normalized:
        return []
    candidates = {normalized}
    if normalized.startswith("GRANDE "):
        candidates.add(f"GREAT {normalized.removeprefix('GRANDE ')}")
    elif normalized.startswith("GREAT "):
        candidates.add(f"GRANDE {normalized.removeprefix('GREAT ')}")
    return sorted(candidates)


def _match_payload_key(message: dict[str, Any]) -> str:
    return json.dumps(message, sort_keys=True)


def _empty_capture(
    source: str,
    *,
    target_vessels: list[str] | None = None,
    unmatched_schedule_vessels: list[str] | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    return {
        "source": source,
        "target_vessels": target_vessels or [],
        "matched_schedule_vessels": [],
        "unmatched_schedule_vessels": unmatched_schedule_vessels or list(target_vessels or []),
        "inspected_messages": 0,
        "matched_messages": [],
        "error": error,
    }


def _known_identity_targets(schedule_rows: list[dict[str, Any]], *, engine: Engine | None = None) -> dict[str, dict[str, Any]]:
    identity_index: dict[str, dict[str, Any]] = {}
    for identity in list_real_vessel_identities(engine=engine):
        names = [identity.get("name"), *(identity.get("aliases") or [])]
        for name in names:
            normalized = _normalize_match_name(name)
            if normalized and normalized not in identity_index and identity.get("mmsi"):
                identity_index[normalized] = identity

    matched: dict[str, dict[str, Any]] = {}
    for schedule_row in schedule_rows:
        normalized = _normalize_match_name(schedule_row.get("vessel_name"))
        identity = identity_index.get(normalized)
        if identity:
            known_mmsi = []
            metadata = identity.get("metadata") or {}
            for value in [identity.get("mmsi"), *(metadata.get("known_mmsi") or []), *(metadata.get("alternate_mmsi") or [])]:
                text = str(value or "").strip()
                if text and text not in known_mmsi:
                    known_mmsi.append(text)
            enriched_identity = dict(identity)
            enriched_identity["known_mmsi"] = known_mmsi
            if known_mmsi or enriched_identity.get("imo"):
                matched[normalized] = enriched_identity
    return matched


def _gfw_vessel_id(identity: dict[str, Any] | None) -> str | None:
    metadata = (identity or {}).get("metadata") or {}
    vessel_id = metadata.get("gfw_vessel_id")
    text = str(vessel_id or "").strip()
    return text or None


def _orbcomm_refresh_due(source_key: str, *, settings: AppSettings, now: datetime, force: bool = False) -> bool:
    if force:
        return True
    interval_seconds = int(getattr(settings, "orbcomm_min_refresh_seconds", 3600) or 3600)
    with _ORBCOMM_REFRESH_LOCK:
        last_run = _ORBCOMM_LAST_REFRESH.get(source_key)
    if last_run is None:
        return True
    return (now - last_run).total_seconds() >= interval_seconds


def _mark_orbcomm_refresh(source_key: str, *, now: datetime) -> None:
    with _ORBCOMM_REFRESH_LOCK:
        _ORBCOMM_LAST_REFRESH[source_key] = now


def _orbcomm_vessel_key(identity: dict[str, Any], *, fallback_name: str | None = None) -> str | None:
    for value in (identity.get("mmsi"), identity.get("imo"), fallback_name, identity.get("name")):
        text = str(value or "").strip()
        if text:
            return text.upper()
    return None


def _orbcomm_is_resolved_live(item: dict[str, Any]) -> bool:
    return bool(item.get("matched")) and item.get("location_mode") == "live"


def _orbcomm_queue_entries(
    schedule_rows: list[dict[str, Any]],
    *,
    known_targets: dict[str, dict[str, Any]],
    items: list[dict[str, Any]],
    settings: AppSettings,
) -> list[dict[str, Any]]:
    priority_names = priority_vessel_names(settings)
    items_by_name = {
        _normalize_match_name(item.get("schedule_vessel_name")): item
        for item in items
        if _normalize_match_name(item.get("schedule_vessel_name"))
    }
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in schedule_rows:
        schedule_name = row.get("vessel_name")
        normalized_name = _normalize_match_name(schedule_name)
        identity = known_targets.get(normalized_name)
        if not identity:
            continue
        vessel_key = _orbcomm_vessel_key(identity, fallback_name=schedule_name)
        if not vessel_key or vessel_key in seen:
            continue
        seen.add(vessel_key)
        item = items_by_name.get(normalized_name) or {}
        priority_rank = 100 if str(schedule_name or identity.get("name") or "").upper() in priority_names else 0
        entries.append(
            {
                "vessel_key": vessel_key,
                "vessel_name": schedule_name or identity.get("name"),
                "vessel_mmsi": identity.get("mmsi"),
                "vessel_imo": identity.get("imo"),
                "priority_rank": priority_rank,
                "matched": bool(item.get("matched")),
                "location_mode": item.get("location_mode"),
                "last_position_observed_at": _coerce_datetime(
                    item.get("position_observed_at") or item.get("observed_at")
                ),
            }
        )
    return entries


def _orbcomm_queue_identity(
    queue_row: dict[str, Any],
    *,
    known_targets: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    normalized_name = _normalize_match_name(queue_row.get("vessel_name"))
    identity = known_targets.get(normalized_name)
    if identity:
        return identity
    return {
        "name": queue_row.get("vessel_name"),
        "mmsi": queue_row.get("vessel_mmsi"),
        "imo": queue_row.get("vessel_imo"),
        "metadata": {},
    }


def _orbcomm_select_queue_batch(
    queue_rows: list[dict[str, Any]],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    if limit <= 0 or not queue_rows:
        return []
    # Reserve part of the batch for unresolved vessels, then fill the rest from the full queue
    # so the sweep eventually revisits all tracked vessels instead of starving resolved ones.
    preferred_unresolved = min(len(queue_rows), limit if limit == 1 else max(1, limit // 2))
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in queue_rows:
        if len(selected) >= preferred_unresolved:
            break
        if _orbcomm_is_resolved_live(row):
            continue
        vessel_key = str(row.get("vessel_key") or "")
        if not vessel_key or vessel_key in seen:
            continue
        seen.add(vessel_key)
        selected.append(row)
    for row in queue_rows:
        if len(selected) >= limit:
            break
        vessel_key = str(row.get("vessel_key") or "")
        if not vessel_key or vessel_key in seen:
            continue
        seen.add(vessel_key)
        selected.append(row)
    return selected

def _enrich_schedule_rows_with_gfw(
    schedule_rows: list[dict[str, Any]],
    *,
    connection: Connection,
    settings: AppSettings,
    existing_targets: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if not settings.gfw_api_token:
        return {"enabled": False, "resolved": 0, "port_events": 0, "gap_events": 0, "errors": []}

    resolved = 0
    port_events = 0
    gap_events = 0
    errors: list[str] = []

    for schedule_row in schedule_rows:
        vessel_name = schedule_row.get("vessel_name")
        if not vessel_name:
            continue
        normalized_name = _normalize_match_name(vessel_name)
        identity = existing_targets.get(normalized_name)
        vessel_id = _gfw_vessel_id(identity)
        try:
            if not vessel_id:
                identity_result = ingest_gfw_identity_match(
                    connection=connection,
                    settings=settings,
                    vessel_name=vessel_name,
                )
                if not identity_result.get("matched"):
                    continue
                resolved += 1
                vessel_id = identity_result.get("gfw_vessel_id")
                identity = {
                    "imo": identity_result.get("vessel_imo"),
                    "mmsi": identity_result.get("vessel_mmsi"),
                    "metadata": {
                        "gfw_vessel_id": vessel_id,
                        "known_mmsi": identity_result.get("known_mmsi") or [],
                    },
                }
            if not vessel_id:
                continue
            port_result = ingest_gfw_port_visits_for_vessel(
                connection=connection,
                settings=settings,
                vessel_id=vessel_id,
                vessel_name=vessel_name,
                imo=identity.get("imo") if identity else None,
            )
            gap_result = ingest_gfw_gap_events_for_vessel(
                connection=connection,
                settings=settings,
                vessel_id=vessel_id,
                vessel_name=vessel_name,
                imo=identity.get("imo") if identity else None,
            )
            port_events += int(port_result.get("events") or 0)
            gap_events += int(gap_result.get("claims") or 0)
        except Exception as exc:
            errors.append(f"{vessel_name}: {exc}")

    return {
        "enabled": True,
        "resolved": resolved,
        "port_events": port_events,
        "gap_events": gap_events,
        "errors": errors,
    }


DEFAULT_CRUISE_SPEED_KNOTS = 12.0
PORT_ARRIVAL_THRESHOLD_NM = 12.0
LAST_PORT_NEARBY_THRESHOLD_NM = 25.0
SLOWDOWN_THRESHOLD_KNOTS = 3.0

NAV_STATUS_LABELS = {
    0: "underway",
    1: "at anchor",
    2: "not under command",
    3: "restricted manoeuvrability",
    4: "constrained by draught",
    5: "moored",
    6: "aground",
    7: "engaged in fishing",
    8: "under sail",
}


def _coerce_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    return None


def _nav_status_label(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return NAV_STATUS_LABELS.get(int(value), str(value))
    except (TypeError, ValueError):
        return str(value)


def _metadata(schedule_row: dict[str, Any]) -> dict[str, Any]:
    metadata = schedule_row.get("metadata") or {}
    return metadata if isinstance(metadata, dict) else {}


def _canonical_port_name(port_name: str | None) -> str | None:
    port = port_reference(port_name)
    if port is not None:
        return port.name
    normalized = normalize_destination_text(port_name)
    return normalized or port_name


def _port_coordinates(port_name: str | None) -> dict[str, Any] | None:
    coordinates = coordinates_for_port(port_name)
    if coordinates:
        return coordinates
    canonical = _canonical_port_name(port_name)
    if not canonical:
        return None
    return {"name": canonical, "latitude": None, "longitude": None, "country": None}


def _merge_itinerary_entries(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for entry in entries:
        key = str(entry.get("port") or "").upper()
        if not key:
            continue
        existing = merged.get(key)
        if existing is None:
            merged[key] = dict(entry)
            continue
        existing_eta = _coerce_datetime(existing.get("eta"))
        incoming_eta = _coerce_datetime(entry.get("eta"))
        if existing.get("provenance") != "source" and entry.get("provenance") == "source":
            merged[key] = dict(entry)
            continue
        if existing_eta is None and incoming_eta is not None:
            merged[key] = dict(entry)
            continue
        if existing_eta and incoming_eta and incoming_eta < existing_eta:
            merged[key] = dict(entry)
    return list(merged.values())


def _estimate_eta(
    *,
    latitude: float | None,
    longitude: float | None,
    port_name: str | None,
    speed_knots: float | None,
    now: datetime,
    allow_fallback_speed: bool = True,
) -> tuple[datetime | None, float | None, str | None]:
    port = coordinates_for_port(port_name)
    if not port or latitude is None or longitude is None:
        return None, None, None
    distance_nm = haversine_nm(latitude, longitude, float(port["latitude"]), float(port["longitude"]))
    if distance_nm <= PORT_ARRIVAL_THRESHOLD_NM:
        return now, round(distance_nm, 1), "near_port"
    effective_speed = speed_knots if speed_knots and speed_knots >= 1 else None
    if effective_speed is None and allow_fallback_speed:
        effective_speed = DEFAULT_CRUISE_SPEED_KNOTS
    if not effective_speed:
        return None, round(distance_nm, 1), None
    hours = distance_nm / effective_speed
    return now + timedelta(hours=hours), round(distance_nm, 1), "current_speed" if speed_knots and speed_knots >= 1 else "baseline_speed"


def _build_source_itinerary(schedule_row: dict[str, Any], *, now: datetime) -> list[dict[str, Any]]:
    metadata = _metadata(schedule_row)
    entries: list[dict[str, Any]] = []

    loading_ports = metadata.get("loading_ports") or []
    loading_eta = _coerce_datetime(metadata.get("loading_eta"))
    for index, port_name in enumerate(loading_ports):
        coords = _port_coordinates(port_name)
        eta = loading_eta if index == 0 else None
        entries.append(
            {
                "port": coords["name"] if coords else _canonical_port_name(port_name),
                "eta": eta,
                "provenance": "source" if eta else "unknown",
                "kind": "loading",
                "status": "completed" if eta and eta <= now else "schedule_context",
                "latitude": coords["latitude"] if coords else None,
                "longitude": coords["longitude"] if coords else None,
                "country": coords["country"] if coords else None,
            }
        )

    destination_etas = metadata.get("destination_etas") or {}
    destination_entries: list[dict[str, Any]] = []
    for port_name, eta_value in destination_etas.items():
        coords = _port_coordinates(port_name)
        eta = _coerce_datetime(eta_value)
        destination_entries.append(
            {
                "port": coords["name"] if coords else _canonical_port_name(port_name),
                "eta": eta,
                "provenance": "source" if eta else "unknown",
                "kind": "destination",
                "status": "expected" if eta and eta > now else "completed",
                "latitude": coords["latitude"] if coords else None,
                "longitude": coords["longitude"] if coords else None,
                "country": coords["country"] if coords else None,
            }
        )
    destination_entries.sort(key=lambda item: (_coerce_datetime(item.get("eta")) is None, _coerce_datetime(item.get("eta")) or datetime.max.replace(tzinfo=UTC)))
    entries.extend(destination_entries)

    if schedule_row.get("destination_text"):
        coords = _port_coordinates(schedule_row.get("destination_text"))
        eta = _coerce_datetime(schedule_row.get("eta"))
        entries.append(
            {
                "port": coords["name"] if coords else _canonical_port_name(schedule_row.get("destination_text")),
                "eta": eta,
                "provenance": "source" if eta else "unknown",
                "kind": "destination",
                "status": "expected" if eta and eta > now else "scheduled",
                "latitude": coords["latitude"] if coords else None,
                "longitude": coords["longitude"] if coords else None,
                "country": coords["country"] if coords else None,
            }
        )

    return _merge_itinerary_entries(entries)


def _augment_itinerary_with_derived_eta(
    itinerary: list[dict[str, Any]],
    *,
    latitude: float | None,
    longitude: float | None,
    speed_knots: float | None,
    now: datetime,
) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    has_lagos = False
    for entry in itinerary:
        candidate = dict(entry)
        if normalize_destination_text(candidate.get("port")) == "LAGOS":
            has_lagos = True
        if candidate.get("eta") is None and candidate.get("kind") != "loading":
            eta, distance_nm, basis = _estimate_eta(
                latitude=latitude,
                longitude=longitude,
                port_name=candidate.get("port"),
                speed_knots=speed_knots,
                now=now,
            )
            if eta:
                candidate["eta"] = eta
                candidate["provenance"] = "derived"
                candidate["derivation_basis"] = basis
                candidate["status"] = "expected"
            if distance_nm is not None:
                candidate["distance_nm"] = distance_nm
        enriched.append(candidate)

    if not has_lagos:
        eta, distance_nm, basis = _estimate_eta(
            latitude=latitude,
            longitude=longitude,
            port_name="Lagos",
            speed_knots=speed_knots,
            now=now,
            allow_fallback_speed=latitude is not None and longitude is not None,
        )
        lagos = coordinates_for_port("Lagos")
        enriched.append(
            {
                "port": "Lagos",
                "eta": eta,
                "provenance": "derived" if eta else "unknown",
                "derivation_basis": basis,
                "kind": "destination",
                "status": "expected" if eta else "unknown",
                "latitude": lagos["latitude"] if lagos else None,
                "longitude": lagos["longitude"] if lagos else None,
                "country": lagos["country"] if lagos else None,
                "distance_nm": distance_nm,
            }
        )

    merged = _merge_itinerary_entries(enriched)
    merged.sort(
        key=lambda item: (
            0 if item.get("kind") == "loading" else 1,
            _coerce_datetime(item.get("eta")) is None,
            _coerce_datetime(item.get("eta")) or datetime.max.replace(tzinfo=UTC),
            str(item.get("port")),
        )
    )
    return merged


def _estimated_position_from_itinerary(itinerary: list[dict[str, Any]], *, now: datetime) -> tuple[dict[str, Any] | None, str | None]:
    for entry in itinerary:
        if entry.get("latitude") is None or entry.get("longitude") is None:
            continue
        eta = _coerce_datetime(entry.get("eta"))
        if entry.get("kind") == "destination" and (eta is None or eta >= now):
            return {
                "latitude": entry["latitude"],
                "longitude": entry["longitude"],
                "name": entry.get("port"),
            }, "scheduled_destination"
    for entry in itinerary:
        if entry.get("latitude") is None or entry.get("longitude") is None:
            continue
        return {
            "latitude": entry["latitude"],
            "longitude": entry["longitude"],
            "name": entry.get("port"),
        }, "schedule_port"
    return None, None


def _resolve_estimated_position(
    *,
    track: list[dict[str, Any]],
    itinerary: list[dict[str, Any]],
    schedule_row: dict[str, Any],
    now: datetime,
) -> tuple[dict[str, Any] | None, str, str | None, float | None]:
    """Tiered position estimation when live AIS is unavailable.

    Returns (position_dict, location_mode, estimated_from, confidence).

    Tier 1: Dead-reckon from most recent track point using course + speed.
    Tier 2: Interpolate along great-circle between last completed port and
            next destination using voyage timing.
    Tier 3: Fall back to destination port coordinates (original behavior).
    """
    # --- Tier 1: dead-reckon from track history ---
    dr = estimate_position_from_track(track, now=now)
    if dr is not None:
        return (
            {
                "latitude": dr["latitude"],
                "longitude": dr["longitude"],
                "mode": "dead_reckoning",
            },
            "dead_reckoning",
            f"dead_reckoning from track ({dr['elapsed_hours']:.1f}h ago, {dr.get('speed_knots', '?')} kn, {dr.get('course_degrees', '?')}°)",
            dr["confidence"],
        )

    # --- Tier 2: great-circle voyage interpolation ---
    loading_entries = [e for e in itinerary if e.get("kind") == "loading" and e.get("latitude") is not None]
    dest_entries = [e for e in itinerary if e.get("kind") == "destination" and e.get("latitude") is not None]
    completed_ports = [e for e in loading_entries if e.get("status") == "completed"]
    future_ports = [e for e in dest_entries if _coerce_datetime(e.get("eta")) and _coerce_datetime(e.get("eta")) > now]

    origin = completed_ports[-1] if completed_ports else (loading_entries[-1] if loading_entries else None)
    destination = future_ports[0] if future_ports else (dest_entries[0] if dest_entries else None)

    if origin and destination:
        origin_eta = _coerce_datetime(origin.get("eta"))
        dest_eta = _coerce_datetime(destination.get("eta"))
        if origin_eta and dest_eta and origin.get("latitude") is not None and destination.get("latitude") is not None:
            interp = estimate_position_from_voyage(
                float(origin["latitude"]),
                float(origin["longitude"]),
                float(destination["latitude"]),
                float(destination["longitude"]),
                origin_eta,
                dest_eta,
                now=now,
            )
            if interp is not None:
                return (
                    {
                        "latitude": interp["latitude"],
                        "longitude": interp["longitude"],
                        "mode": "interpolated",
                    },
                    "interpolated",
                    f"voyage interpolation {origin.get('port', '?')} → {destination.get('port', '?')} ({interp['voyage_fraction']:.0%} complete)",
                    interp["confidence"],
                )

    # --- Tier 3: fall back to destination port coordinates ---
    fallback_pos, fallback_from = _estimated_position_from_itinerary(itinerary, now=now)
    if fallback_pos is not None:
        return (
            {
                "latitude": fallback_pos["latitude"],
                "longitude": fallback_pos["longitude"],
                "mode": "estimated",
            },
            "estimated",
            fallback_from,
            0.15,
        )

    return None, "unmapped", None, None


def _last_known_port_context(
    *,
    itinerary: list[dict[str, Any]],
    candidate: dict[str, Any] | None,
    schedule_row: dict[str, Any],
    latitude: float | None,
    longitude: float | None,
    engine: Engine | None = None,
    now: datetime,
) -> tuple[dict[str, Any] | None, str | None]:
    port_event = get_latest_port_event_for_vessel(
        vessel_mmsi=candidate.get("vessel_mmsi") if candidate else None,
        vessel_imo=candidate.get("vessel_imo") if candidate else None,
        vessel_name=candidate.get("vessel_name") if candidate else schedule_row.get("vessel_name"),
        engine=engine,
    )
    if port_event and port_event.get("port_name"):
        coords = _port_coordinates(port_event.get("port_name"))
        return (
            {
                "name": coords["name"] if coords else port_event.get("port_name"),
                "observed_at": port_event.get("observed_at"),
                "event_type": port_event.get("event_type"),
                "latitude": coords["latitude"] if coords else None,
                "longitude": coords["longitude"] if coords else None,
            },
            "port_event",
        )

    completed_entries = [entry for entry in itinerary if _coerce_datetime(entry.get("eta")) and _coerce_datetime(entry.get("eta")) <= now]
    if completed_entries:
        latest = sorted(completed_entries, key=lambda item: _coerce_datetime(item.get("eta")) or datetime.min.replace(tzinfo=UTC))[-1]
        return (
            {
                "name": latest.get("port"),
                "observed_at": latest.get("eta"),
                "latitude": latest.get("latitude"),
                "longitude": latest.get("longitude"),
            },
            "source_itinerary",
        )

    nearby = nearest_port(latitude, longitude)
    if nearby and float(nearby["distance_nm"]) <= LAST_PORT_NEARBY_THRESHOLD_NM:
        return nearby, "nearest_port"

    loading_ports = _metadata(schedule_row).get("loading_ports") or []
    if loading_ports:
        coords = _port_coordinates(loading_ports[-1])
        return (
            {
                "name": coords["name"] if coords else _canonical_port_name(loading_ports[-1]),
                "latitude": coords["latitude"] if coords else None,
                "longitude": coords["longitude"] if coords else None,
            },
            "schedule_loading_port",
        )
    return None, None


def _latest_gfw_gap_context(
    *,
    match: dict[str, Any],
    candidate: dict[str, Any] | None,
    schedule_row: dict[str, Any],
    engine: Engine | None = None,
) -> dict[str, Any] | None:
    identity_metadata = match.get("identity_metadata") or {}
    gap_event = get_latest_gfw_gap_event_for_vessel(
        vessel_mmsi=match.get("vessel_mmsi"),
        vessel_imo=match.get("vessel_imo"),
        vessel_name=(candidate or {}).get("vessel_name") or schedule_row.get("vessel_name"),
        gfw_vessel_id=identity_metadata.get("gfw_vessel_id"),
        engine=engine,
    )
    if not gap_event:
        return None
    details = gap_event.get("details") or {}
    return {
        "observed_at": gap_event.get("observed_at"),
        "start": details.get("start"),
        "end": details.get("end"),
        "event_type": details.get("event_type"),
        "gfw_vessel_id": details.get("gfw_vessel_id"),
        "latitude": details.get("latitude"),
        "longitude": details.get("longitude"),
    }


def _build_anomalies(
    *,
    location_mode: str,
    speed_knots: float | None,
    freshness_hours: float | None,
    nearest_port_context: dict[str, Any] | None,
    eta_to_lagos: dict[str, Any] | None,
    gfw_gap_event: dict[str, Any] | None,
) -> list[dict[str, str]]:
    anomalies: list[dict[str, str]] = []
    if location_mode == "estimated":
        anomalies.append({"code": "estimated_position", "label": "Estimated position only"})
    if freshness_hours is None and gfw_gap_event and location_mode != "live":
        anomalies.append({"code": "gap_event", "label": "GFW reported an AIS gap"})
    if freshness_hours is not None and freshness_hours > 24:
        if gfw_gap_event:
            anomalies.append({"code": "gap_event", "label": "GFW reported an AIS gap"})
        else:
            anomalies.append({"code": "stale_position", "label": "AIS position is stale"})
    if (
        speed_knots is not None
        and speed_knots <= SLOWDOWN_THRESHOLD_KNOTS
        and nearest_port_context
        and float(nearest_port_context.get("distance_nm") or 0.0) > LAST_PORT_NEARBY_THRESHOLD_NM
    ):
        anomalies.append({"code": "slowdown", "label": "Slow speed away from port"})
    if eta_to_lagos and eta_to_lagos.get("provenance") == "derived" and speed_knots is not None and speed_knots < 1:
        anomalies.append({"code": "eta_uncertain", "label": "ETA to Lagos is derived from fallback speed"})
    return anomalies


def _candidate_score(
    schedule_row: dict[str, Any],
    candidate: dict[str, Any],
    *,
    known_identity: dict[str, Any] | None = None,
    now: datetime,
) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    identity_matched = False

    schedule_name = _normalize_match_name(schedule_row.get("vessel_name"))
    candidate_name = _normalize_match_name(candidate.get("vessel_name"))
    if known_identity:
        known_mmsi = {str(item) for item in known_identity.get("known_mmsi") or [] if item}
        candidate_mmsi = str(candidate.get("vessel_mmsi") or "")
        if candidate_mmsi and candidate_mmsi in known_mmsi:
            score += 0.65
            reasons.append("known registry MMSI match")
            identity_matched = True
        if known_identity.get("imo") and candidate.get("vessel_imo") == known_identity.get("imo"):
            score += 0.2
            reasons.append("known registry IMO match")
            identity_matched = True

    if schedule_name and candidate_name:
        if schedule_name == candidate_name:
            score += 0.65
            reasons.append("exact vessel name match")
        elif schedule_name in candidate_name or candidate_name in schedule_name:
            score += 0.45
            reasons.append("partial vessel name match")
        elif not identity_matched:
            return 0.0, reasons
    elif not identity_matched:
        return 0.0, reasons

    if candidate.get("vessel_mmsi"):
        score += 0.1
        reasons.append("candidate has MMSI")
    if candidate.get("vessel_imo"):
        score += 0.1
        reasons.append("candidate has IMO")

    feed = str(candidate.get("source") or "")
    if feed in ("nmea_tcp", "local_ais"):
        score += 0.04
        reasons.append("high-trust terrestrial NMEA feed")
    elif feed == "orbcomm":
        score += 0.03
        reasons.append("ORBCOMM satellite AIS")
    elif feed == "aisstream":
        score += 0.02
        reasons.append("AISstream aggregator")

    operator = (candidate.get("operator") or "").upper()
    if operator and _carrier_label(schedule_row["source"]) in operator:
        score += 0.05
        reasons.append("operator aligns with carrier")

    schedule_destination = normalize_destination_text(schedule_row.get("destination_text"))
    candidate_destination = normalize_destination_text(candidate.get("destination_text"))
    if schedule_destination and candidate_destination:
        if schedule_destination == candidate_destination:
            score += 0.1
            reasons.append("destination text aligned")
        elif destination_matches_lagos(schedule_destination) and destination_matches_lagos(candidate_destination):
            score += 0.1
            reasons.append("both destinations indicate Lagos")

    observed_at = candidate.get("position_observed_at")
    if observed_at:
        age = now - observed_at
        if age <= timedelta(hours=6):
            score += 0.15
            reasons.append("position is fresh")
        elif age <= timedelta(hours=24):
            score += 0.1
            reasons.append("position is recent")
        elif age <= timedelta(hours=72):
            score += 0.05
            reasons.append("position is usable")

    return min(score, 1.0), reasons


def _build_live_match(
    schedule_row: dict[str, Any],
    candidate: dict[str, Any] | None,
    *,
    known_identity: dict[str, Any] | None = None,
    confidence: float = 0.0,
    rationale: str = "",
    now: datetime,
) -> dict[str, Any]:
    identity = known_identity or {}
    position_observed_at = candidate.get("position_observed_at") if candidate else None
    freshness_hours = None
    if position_observed_at:
        freshness_hours = round((now - position_observed_at).total_seconds() / 3600, 2)

    return {
        "carrier_source": schedule_row["source"],
        "service_code": schedule_row.get("service_code"),
        "schedule_vessel_name": schedule_row.get("vessel_name"),
        "schedule_observed_at": schedule_row.get("observed_at"),
        "schedule_destination_text": schedule_row.get("destination_text"),
        "schedule_eta": schedule_row.get("eta"),
        "schedule_status": schedule_row.get("status"),
        "schedule_metadata": _metadata(schedule_row),
        "registry_identity_matched": bool(identity),
        "identity_source": identity.get("source"),
        "identity_metadata": identity.get("metadata") or {},
        "matched": candidate is not None,
        "match_confidence": round(confidence, 3),
        "match_rationale": rationale,
        "ais_source": candidate.get("source") if candidate else None,
        "ais_vessel_name": candidate.get("vessel_name") if candidate else identity.get("name"),
        "vessel_mmsi": candidate.get("vessel_mmsi") if candidate and candidate.get("vessel_mmsi") else identity.get("mmsi"),
        "known_mmsi": identity.get("known_mmsi") or ([identity.get("mmsi")] if identity.get("mmsi") else []),
        "vessel_imo": candidate.get("vessel_imo") if candidate and candidate.get("vessel_imo") else identity.get("imo"),
        "callsign": candidate.get("callsign") if candidate and candidate.get("callsign") else identity.get("callsign"),
        "flag": candidate.get("flag") if candidate and candidate.get("flag") else identity.get("flag"),
        "operator": candidate.get("operator") if candidate and candidate.get("operator") else identity.get("operator"),
        "position_observed_at": position_observed_at,
        "position_freshness_hours": freshness_hours,
        "latitude": candidate.get("latitude") if candidate else None,
        "longitude": candidate.get("longitude") if candidate else None,
        "speed_knots": candidate.get("speed_knots") if candidate else None,
        "course_degrees": candidate.get("course_degrees") if candidate else None,
        "heading_degrees": candidate.get("heading_degrees") if candidate else None,
        "nav_status_label": _nav_status_label(candidate.get("nav_status")) if candidate else None,
        "destination_text": candidate.get("destination_text") if candidate else None,
        "destination_eta": candidate.get("destination_eta") if candidate else None,
        "nav_status": candidate.get("nav_status") if candidate else None,
        "vessel_type": candidate.get("vessel_type") if candidate and candidate.get("vessel_type") else identity.get("vessel_type"),
    }


def _ingest_schedule_source(source: str, *, connection: Connection, settings: AppSettings) -> dict[str, Any]:
    if source == "sallaum":
        return ingest_sallaum(connection=connection, settings=settings)
    if source == "grimaldi":
        return ingest_grimaldi(connection=connection, settings=settings)
    raise ValueError("schedule refresh only supports carrier sources: sallaum, grimaldi")


async def capture_aisstream_messages_for_schedule(
    source: str,
    *,
    schedule_rows: list[dict[str, Any]],
    settings: AppSettings | None = None,
    max_messages: int = 5000,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    settings = settings or get_settings()
    if not settings.aisstream_api_key:
        raise ValueError("AISSTREAM_API_KEY is required for live carrier refresh.")

    targets = _schedule_targets(schedule_rows)
    if not targets:
        return _empty_capture(source)

    subscription = build_live_subscription(settings, bounding_boxes=[[[-90, -180], [90, 180]]], ship_mmsi=None)
    matched_messages: list[dict[str, Any]] = []
    matched_targets: set[str] = set()
    seen_payloads: set[str] = set()
    inspected_messages = 0
    deadline = time.monotonic() + timeout_seconds
    connect_kw = websocket_connect_kwargs(settings)
    subscribe_timeout = settings.aisstream_subscribe_timeout_seconds
    max_attempts = max(1, settings.aisstream_max_reconnect_attempts)

    try:

        async def _one_session() -> None:
            nonlocal inspected_messages
            async with websockets.connect(settings.aisstream_websocket_url, **connect_kw) as websocket:
                await send_subscription(websocket, subscription, subscribe_timeout_seconds=subscribe_timeout)
                while inspected_messages < max_messages and time.monotonic() < deadline and len(matched_targets) < len(
                    targets
                ):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        message = await recv_json_line(websocket, recv_timeout_seconds=min(5.0, max(0.5, remaining)))
                    except TimeoutError:
                        continue

                    inspected_messages += 1
                    payload_key = json.dumps(message, sort_keys=True, default=str)
                    matched_name = _capture_target_name(message, targets=targets)
                    if matched_name is None or payload_key in seen_payloads:
                        continue

                    seen_payloads.add(payload_key)
                    matched_targets.add(matched_name)
                    matched_messages.append(message)

        last_error: BaseException | None = None
        for attempt in range(max_attempts):
            try:
                await _one_session()
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.5 * (attempt + 1))
        if last_error is not None:
            raise last_error
    except Exception as exc:
        return _empty_capture(
            source,
            target_vessels=list(targets.values()),
            unmatched_schedule_vessels=list(targets.values()),
            error=f"AISstream schedule capture failed: {exc}",
        )

    matched_schedule_vessels = [targets[name] for name in sorted(matched_targets)]
    unmatched_schedule_vessels = [targets[name] for name in sorted(set(targets) - matched_targets)]
    return {
        "source": source,
        "target_vessels": list(targets.values()),
        "matched_schedule_vessels": matched_schedule_vessels,
        "unmatched_schedule_vessels": unmatched_schedule_vessels,
        "inspected_messages": inspected_messages,
        "matched_messages": matched_messages,
        "error": None,
    }


async def capture_aisstream_messages_for_known_mmsi(
    source: str,
    *,
    schedule_rows: list[dict[str, Any]],
    known_targets: dict[str, dict[str, Any]],
    settings: AppSettings | None = None,
    timeout_seconds: int = 90,
) -> dict[str, Any]:
    settings = settings or get_settings()
    if not settings.aisstream_api_key:
        raise ValueError("AISSTREAM_API_KEY is required for live carrier refresh.")

    target_schedule_names = _schedule_targets(schedule_rows)
    target_mmsi_map = {
        normalized_name: [str(item) for item in identity.get("known_mmsi") or [] if item]
        for normalized_name, identity in known_targets.items()
        if normalized_name in target_schedule_names and (identity.get("known_mmsi") or identity.get("mmsi"))
    }
    if not target_mmsi_map:
        return _empty_capture(source)

    reverse_mmsi_map = {
        mmsi: normalized_name for normalized_name, known_mmsi in target_mmsi_map.items() for mmsi in known_mmsi
    }
    all_mmsi = sorted({mmsi for known_mmsi in target_mmsi_map.values() for mmsi in known_mmsi})
    mmsi_chunks = _chunk_mmsi_for_aisstream_filters(all_mmsi)
    matched_messages: list[dict[str, Any]] = []
    matched_targets: set[str] = set()
    seen_payloads: set[str] = set()
    inspected_messages = 0
    deadline = time.monotonic() + timeout_seconds
    connect_kw = websocket_connect_kwargs(settings)
    subscribe_timeout = settings.aisstream_subscribe_timeout_seconds
    max_attempts = max(1, settings.aisstream_max_reconnect_attempts)

    chunk_errors: list[str] = []
    try:
        for chunk in mmsi_chunks:
            if time.monotonic() >= deadline or len(matched_targets) >= len(target_mmsi_map):
                break
            subscription = build_live_subscription(settings, ship_mmsi=chunk)
            for attempt in range(max_attempts):
                try:
                    async with websockets.connect(settings.aisstream_websocket_url, **connect_kw) as websocket:
                        await send_subscription(websocket, subscription, subscribe_timeout_seconds=subscribe_timeout)
                        while time.monotonic() < deadline and len(matched_targets) < len(target_mmsi_map):
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                break
                            try:
                                message = await recv_json_line(
                                    websocket, recv_timeout_seconds=min(5.0, max(0.5, remaining))
                                )
                            except TimeoutError:
                                continue

                            inspected_messages += 1
                            mmsi = str(message.get("MetaData", {}).get("MMSI") or "")
                            normalized_name = reverse_mmsi_map.get(mmsi)
                            payload_key = json.dumps(message, sort_keys=True, default=str)
                            if normalized_name is None or payload_key in seen_payloads:
                                continue

                            seen_payloads.add(payload_key)
                            matched_targets.add(normalized_name)
                            matched_messages.append(message)
                    break
                except Exception as exc:
                    if attempt + 1 >= max_attempts:
                        chunk_errors.append(str(exc))
                    if attempt + 1 < max_attempts:
                        await asyncio.sleep(0.5 * (attempt + 1))
    except Exception as exc:
        return _empty_capture(
            source,
            target_vessels=[target_schedule_names[name] for name in sorted(target_mmsi_map)],
            unmatched_schedule_vessels=[target_schedule_names[name] for name in sorted(target_mmsi_map)],
            error=f"AISstream targeted capture failed: {exc}",
        )

    matched_schedule_vessels = [target_schedule_names[name] for name in sorted(matched_targets)]
    unmatched_schedule_vessels = [target_schedule_names[name] for name in sorted(set(target_mmsi_map) - matched_targets)]
    err: str | None = None
    if chunk_errors and not matched_messages:
        err = f"AISstream targeted capture failed: {chunk_errors[0]}"
    return {
        "source": source,
        "target_vessels": [target_schedule_names[name] for name in sorted(target_mmsi_map)],
        "matched_schedule_vessels": matched_schedule_vessels,
        "unmatched_schedule_vessels": unmatched_schedule_vessels,
        "inspected_messages": inspected_messages,
        "matched_messages": matched_messages,
        "error": err,
    }


def _merge_capture_results(*captures: dict[str, Any]) -> dict[str, Any]:
    target_vessels: list[str] = []
    matched_schedule_vessels: list[str] = []
    unmatched_schedule_vessels: list[str] = []
    matched_messages: list[dict[str, Any]] = []
    seen_payloads: set[str] = set()
    inspected_messages = 0
    source = None
    errors: list[str] = []

    for capture in captures:
        if not capture:
            continue
        source = source or capture.get("source")
        inspected_messages += capture.get("inspected_messages", 0)
        if capture.get("error"):
            errors.append(capture["error"])
        for key, bucket in (
            ("target_vessels", target_vessels),
            ("matched_schedule_vessels", matched_schedule_vessels),
            ("unmatched_schedule_vessels", unmatched_schedule_vessels),
        ):
            for item in capture.get(key, []):
                if item not in bucket:
                    bucket.append(item)
        for message in capture.get("matched_messages", []):
            payload_key = _match_payload_key(message)
            if payload_key not in seen_payloads:
                seen_payloads.add(payload_key)
                matched_messages.append(message)

    unmatched_schedule_vessels = [item for item in unmatched_schedule_vessels if item not in matched_schedule_vessels]
    return {
        "source": source,
        "target_vessels": target_vessels,
        "matched_schedule_vessels": matched_schedule_vessels,
        "unmatched_schedule_vessels": unmatched_schedule_vessels,
        "inspected_messages": inspected_messages,
        "matched_messages": matched_messages,
        "errors": errors,
    }


def _learn_schedule_vessel_registry(items: list[dict[str, Any]], *, connection: Connection) -> int:
    learned = 0
    for item in items:
        if not item.get("matched"):
            continue
        if not item.get("vessel_mmsi") and not item.get("vessel_imo"):
            continue
        insert_vessel(
            Vessel(
                imo=item.get("vessel_imo"),
                mmsi=item.get("vessel_mmsi"),
                name=item.get("ais_vessel_name") or item.get("schedule_vessel_name"),
                aliases=[item.get("schedule_vessel_name"), item.get("ais_vessel_name")],
                operator=item.get("operator"),
            ),
            source="carrier_registry",
            confidence=float(item.get("match_confidence") or 0.0),
            connection=connection,
        )
        learned += 1
    return learned


def _enrich_live_match(
    schedule_row: dict[str, Any],
    match: dict[str, Any],
    *,
    candidate: dict[str, Any] | None,
    engine: Engine | None = None,
    now: datetime,
) -> dict[str, Any]:
    raw_latitude = match.get("latitude")
    raw_longitude = match.get("longitude")
    speed_knots = match.get("speed_knots")

    track = get_recent_positions_for_vessel(
        vessel_mmsi=match.get("vessel_mmsi"),
        vessel_imo=match.get("vessel_imo"),
        vessel_name=match.get("ais_vessel_name") or match.get("schedule_vessel_name"),
        engine=engine,
    )

    full_track = build_vessel_history_track(
        vessel_mmsi=match.get("vessel_mmsi"),
        vessel_imo=match.get("vessel_imo"),
        vessel_name=match.get("ais_vessel_name") or match.get("schedule_vessel_name"),
        hours_back=168,
        limit=2000,
        engine=engine,
    )

    itinerary = _augment_itinerary_with_derived_eta(
        _build_source_itinerary(schedule_row, now=now),
        latitude=raw_latitude,
        longitude=raw_longitude,
        speed_knots=speed_knots,
        now=now,
    )

    position_confidence_score = None
    estimated_from = None
    if raw_latitude is not None and raw_longitude is not None:
        position = {
            "latitude": raw_latitude,
            "longitude": raw_longitude,
            "mode": "live",
        }
        location_mode = "live"
        position_confidence_score = 1.0
        freshness = match.get("position_freshness_hours")
        if freshness is not None and freshness > 0:
            position_confidence_score = round(position_confidence(freshness), 3)
    else:
        estimation_track = full_track if full_track else track
        position, location_mode, estimated_from, position_confidence_score = _resolve_estimated_position(
            track=estimation_track,
            itinerary=itinerary,
            schedule_row=schedule_row,
            now=now,
        )

    current_latitude = position.get("latitude") if position else None
    current_longitude = position.get("longitude") if position else None
    nearest_port_context = nearest_port(current_latitude, current_longitude)
    last_known_port, last_known_port_basis = _last_known_port_context(
        itinerary=itinerary,
        candidate=candidate,
        schedule_row=schedule_row,
        latitude=current_latitude,
        longitude=current_longitude,
        engine=engine,
        now=now,
    )

    distance_from_last_known_port_nm = None
    if last_known_port and current_latitude is not None and current_longitude is not None:
        last_latitude = last_known_port.get("latitude")
        last_longitude = last_known_port.get("longitude")
        if last_latitude is not None and last_longitude is not None:
            distance_from_last_known_port_nm = round(
                haversine_nm(current_latitude, current_longitude, float(last_latitude), float(last_longitude)),
                1,
            )

    eta_to_lagos = next(
        (entry for entry in itinerary if normalize_destination_text(entry.get("port")) == "LAGOS"),
        None,
    )
    latest_gfw_gap_event = _latest_gfw_gap_context(
        match=match,
        candidate=candidate,
        schedule_row=schedule_row,
        engine=engine,
    )

    track_anomalies = validate_position_report(track) if track else []

    anomalies = _build_anomalies(
        location_mode=location_mode,
        speed_knots=speed_knots,
        freshness_hours=match.get("position_freshness_hours"),
        nearest_port_context=nearest_port_context,
        eta_to_lagos=eta_to_lagos,
        gfw_gap_event=latest_gfw_gap_event,
    )
    anomalies.extend(track_anomalies)

    return {
        **match,
        "id": f"{match['carrier_source']}:{match.get('vessel_imo') or match.get('vessel_mmsi') or _normalize_match_name(match.get('schedule_vessel_name'))}",
        "carrier": _carrier_label(match["carrier_source"]),
        "position": position,
        "display_latitude": current_latitude,
        "display_longitude": current_longitude,
        "estimated_from": estimated_from,
        "location_mode": location_mode,
        "position_confidence": position_confidence_score,
        "nearest_port": nearest_port_context,
        "last_known_port": last_known_port,
        "last_known_port_basis": last_known_port_basis,
        "distance_from_last_known_port_nm": distance_from_last_known_port_nm,
        "eta_to_lagos": eta_to_lagos,
        "latest_gfw_gap_event": latest_gfw_gap_event,
        "port_itinerary": itinerary,
        "track": track,
        "full_track": full_track,
        "freshness_status": (
            "fresh"
            if match.get("position_freshness_hours") is not None and match["position_freshness_hours"] <= 6
            else "recent"
            if match.get("position_freshness_hours") is not None and match["position_freshness_hours"] <= 24
            else "stale"
            if match.get("position_freshness_hours") is not None
            else "unknown"
        ),
        "speed_state": (
            "moored"
            if speed_knots is not None and speed_knots < 1
            else "slow"
            if speed_knots is not None and speed_knots < 8
            else "underway"
            if speed_knots is not None
            else "unknown"
        ),
        "anomalies": anomalies,
    }


def live_carrier_positions(
    source: str,
    *,
    engine: Engine | None = None,
    ais_lookback_hours: int = 72,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or datetime.now(UTC)
    schedule_rows = get_latest_schedule_vessels(source, engine=engine)
    known_targets = _known_identity_targets(schedule_rows, engine=engine)
    observed_after = now - timedelta(hours=ais_lookback_hours)

    results: list[dict[str, Any]] = []
    for schedule_row in schedule_rows:
        normalized_name = _normalize_match_name(schedule_row.get("vessel_name"))
        known_identity = known_targets.get(normalized_name)
        query_names = _candidate_query_names(schedule_row.get("vessel_name"))
        if not query_names:
            base_match = _build_live_match(
                schedule_row,
                None,
                known_identity=known_identity,
                confidence=0.0,
                rationale="schedule row had no vessel name",
                now=now,
            )
            results.append(
                _enrich_live_match(
                    schedule_row,
                    base_match,
                    candidate=None,
                    engine=engine,
                    now=now,
                )
            )
            continue

        candidates_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
        if known_identity:
            for candidate in get_latest_ais_candidates_for_identity(
                known_mmsi=known_identity.get("known_mmsi"),
                known_imo=known_identity.get("imo"),
                observed_after=observed_after,
                engine=engine,
            ):
                key = (
                    candidate.get("vessel_mmsi"),
                    candidate.get("vessel_imo"),
                    candidate.get("vessel_name"),
                    candidate.get("position_observed_at"),
                )
                candidates_by_key.setdefault(key, candidate)
        for query_name in query_names:
            for candidate in get_latest_ais_candidates_for_vessel_name(
                query_name,
                observed_after=observed_after,
                engine=engine,
            ):
                key = (
                    candidate.get("vessel_mmsi"),
                    candidate.get("vessel_imo"),
                    candidate.get("vessel_name"),
                    candidate.get("position_observed_at"),
                )
                candidates_by_key.setdefault(key, candidate)
        candidates = list(candidates_by_key.values())
        ranked = sorted(
            (
                (
                    candidate,
                    *_candidate_score(schedule_row, candidate, known_identity=known_identity, now=now),
                )
                for candidate in candidates
            ),
            key=lambda item: item[1],
            reverse=True,
        )

        if not ranked or ranked[0][1] < 0.65:
            base_match = _build_live_match(
                schedule_row,
                None,
                known_identity=known_identity,
                confidence=ranked[0][1] if ranked else 0.0,
                rationale="no AIS candidate met the confidence threshold",
                now=now,
            )
            results.append(
                _enrich_live_match(
                    schedule_row,
                    base_match,
                    candidate=None,
                    engine=engine,
                    now=now,
                )
            )
            continue

        winner, confidence, reasons = ranked[0]
        base_match = _build_live_match(
            schedule_row,
            winner,
            known_identity=known_identity,
            confidence=confidence,
            rationale=", ".join(reasons),
            now=now,
        )
        results.append(
            _enrich_live_match(
                schedule_row,
                base_match,
                candidate=winner,
                engine=engine,
                now=now,
            )
        )

    return results


def live_map_snapshot(
    *,
    engine: Engine | None = None,
    ais_lookback_hours: int = 72,
    now: datetime | None = None,
    sources: tuple[str, ...] = ("grimaldi", "sallaum"),
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    vessels: list[dict[str, Any]] = []
    coverage_by_source: dict[str, dict[str, int]] = {}
    for source in sources:
        source_vessels = live_carrier_positions(
            source,
            engine=engine,
            ais_lookback_hours=ais_lookback_hours,
            now=now,
        )
        vessels.extend(source_vessels)
        coverage_by_source[source] = {
            "total": len(source_vessels),
            "live": sum(1 for item in source_vessels if item.get("location_mode") == "live"),
            "estimated": sum(1 for item in source_vessels if item.get("location_mode") == "estimated"),
            "unmapped": sum(1 for item in source_vessels if item.get("location_mode") == "unmapped"),
            "matched": sum(1 for item in source_vessels if item.get("matched")),
        }

    vessels.sort(key=lambda item: (item.get("carrier"), item.get("schedule_vessel_name") or ""))
    return {
        "generated_at": now,
        "coverage": {
            "total_vessels": len(vessels),
            "live": sum(1 for item in vessels if item.get("location_mode") == "live"),
            "estimated": sum(1 for item in vessels if item.get("location_mode") == "estimated"),
            "unmapped": sum(1 for item in vessels if item.get("location_mode") == "unmapped"),
            "matched": sum(1 for item in vessels if item.get("matched")),
            "by_source": coverage_by_source,
        },
        "vessels": vessels,
    }


def refresh_live_carrier_positions(
    source: str,
    *,
    engine: Engine,
    settings: AppSettings | None = None,
    refresh_schedule: bool = True,
    ais_lookback_hours: int = 72,
    max_messages: int = 5000,
    timeout_seconds: int = 180,
    use_orbcomm: bool = True,
    force_orbcomm: bool = False,
) -> dict[str, Any]:
    settings = settings or get_settings()
    schedule_ingest: dict[str, Any] | None = None
    gfw_enrichment: dict[str, Any] | None = None
    orbcomm_refresh: dict[str, Any] | None = None

    if refresh_schedule:
        with engine.begin() as connection:
            schedule_ingest = _ingest_schedule_source(source, connection=connection, settings=settings)

    schedule_rows = get_latest_schedule_vessels(source, engine=engine)
    known_targets = _known_identity_targets(schedule_rows, engine=engine)
    if schedule_rows and settings.gfw_api_token:
        with engine.begin() as connection:
            gfw_enrichment = _enrich_schedule_rows_with_gfw(
                schedule_rows,
                connection=connection,
                settings=settings,
                existing_targets=known_targets,
            )
        known_targets = _known_identity_targets(schedule_rows, engine=engine)
    targeted_capture = asyncio.run(
        capture_aisstream_messages_for_known_mmsi(
            source,
            schedule_rows=schedule_rows,
            known_targets=known_targets,
            settings=settings,
            timeout_seconds=min(timeout_seconds, 90),
        )
    )
    matched_schedule_names = {
        _normalize_match_name(name) for name in targeted_capture.get("matched_schedule_vessels", [])
    }
    remaining_schedule_rows = [
        row for row in schedule_rows if _normalize_match_name(row.get("vessel_name")) not in matched_schedule_names
    ]
    fallback_capture = asyncio.run(
        capture_aisstream_messages_for_schedule(
            source,
            schedule_rows=remaining_schedule_rows,
            settings=settings,
            max_messages=max_messages,
            timeout_seconds=timeout_seconds,
        )
    )
    capture = _merge_capture_results(targeted_capture, fallback_capture)

    ais_ingest: dict[str, Any] | None = None
    matched_messages = capture.pop("matched_messages")
    if matched_messages:
        with engine.begin() as connection:
            ais_ingest = ingest_aisstream(connection=connection, settings=settings, messages=matched_messages)

    pre_orbcomm_items = live_carrier_positions(
        source,
        engine=engine,
        ais_lookback_hours=ais_lookback_hours,
    )
    if use_orbcomm and orbcomm_enabled(settings) and schedule_rows:
        refresh_now = datetime.now(UTC)
        history_due = _orbcomm_refresh_due(f"{source}:history", settings=settings, now=refresh_now, force=force_orbcomm)
        live_due = _orbcomm_refresh_due(f"{source}:live", settings=settings, now=refresh_now, force=force_orbcomm)
        with engine.begin() as connection:
            sync_orbcomm_refresh_queue(
                source,
                _orbcomm_queue_entries(
                    schedule_rows,
                    known_targets=known_targets,
                    items=pre_orbcomm_items,
                    settings=settings,
                ),
                connection=connection,
            )
        history_batch_size = int(getattr(settings, "orbcomm_history_batch_size", 12) or 12)
        live_batch_size = int(getattr(settings, "orbcomm_live_batch_size", 6) or 6)
        orbcomm_refresh = {
            "enabled": True,
            "history_due": history_due,
            "live_due": live_due,
            "history": None,
            "live": None,
            "errors": [],
            "queue_before": get_orbcomm_refresh_queue_summary(source, engine=engine),
            "history_batch": [],
            "live_batch": [],
        }
        if history_due:
            history_queue = list_orbcomm_refresh_queue(source, mode="history", engine=engine)
            history_batch_rows = _orbcomm_select_queue_batch(history_queue, limit=history_batch_size)
            orbcomm_refresh["history_batch"] = [
                {
                    "name": row.get("vessel_name"),
                    "mmsi": row.get("vessel_mmsi"),
                    "imo": row.get("vessel_imo"),
                    "matched": row.get("matched"),
                    "location_mode": row.get("location_mode"),
                }
                for row in history_batch_rows
            ]
            if history_batch_rows:
                history_keys = [str(row.get("vessel_key")) for row in history_batch_rows if row.get("vessel_key")]
                history_identities = [
                    _orbcomm_queue_identity(row, known_targets=known_targets) for row in history_batch_rows
                ]
                try:
                    with engine.begin() as connection:
                        orbcomm_refresh["history"] = ingest_orbcomm_history_for_identities(
                            connection=connection,
                            identities=history_identities,
                            settings=settings,
                            hours_back=getattr(settings, "orbcomm_history_lookback_hours", 72),
                            context={"carrier_source": source, "refresh_stage": "fleet_history_batch"},
                        )
                        mark_orbcomm_refresh_queue_batch(
                            source,
                            history_keys,
                            mode="history",
                            refreshed_at=refresh_now,
                            success=True,
                            connection=connection,
                        )
                    _mark_orbcomm_refresh(f"{source}:history", now=refresh_now)
                    pre_orbcomm_items = live_carrier_positions(
                        source,
                        engine=engine,
                        ais_lookback_hours=ais_lookback_hours,
                    )
                    with engine.begin() as connection:
                        sync_orbcomm_refresh_queue(
                            source,
                            _orbcomm_queue_entries(
                                schedule_rows,
                                known_targets=known_targets,
                                items=pre_orbcomm_items,
                                settings=settings,
                            ),
                            connection=connection,
                        )
                except Exception as exc:
                    orbcomm_refresh["errors"].append(str(exc))
                    with engine.begin() as connection:
                        mark_orbcomm_refresh_queue_batch(
                            source,
                            history_keys,
                            mode="history",
                            refreshed_at=refresh_now,
                            success=False,
                            error=str(exc),
                            connection=connection,
                        )
                    _mark_orbcomm_refresh(f"{source}:history", now=refresh_now)
        if live_due:
            live_queue = list_orbcomm_refresh_queue(source, mode="live", engine=engine)
            live_batch_rows = _orbcomm_select_queue_batch(live_queue, limit=live_batch_size)
            orbcomm_refresh["live_batch"] = [
                {
                    "name": row.get("vessel_name"),
                    "mmsi": row.get("vessel_mmsi"),
                    "imo": row.get("vessel_imo"),
                    "matched": row.get("matched"),
                    "location_mode": row.get("location_mode"),
                }
                for row in live_batch_rows
            ]
            if live_batch_rows:
                live_keys = [str(row.get("vessel_key")) for row in live_batch_rows if row.get("vessel_key")]
                live_identities = [
                    _orbcomm_queue_identity(row, known_targets=known_targets) for row in live_batch_rows
                ]
                try:
                    with engine.begin() as connection:
                        orbcomm_refresh["live"] = ingest_orbcomm_live_for_identities(
                            connection=connection,
                            identities=live_identities,
                            settings=settings,
                            lookback_minutes=getattr(settings, "orbcomm_live_lookback_minutes", 60),
                            context={"carrier_source": source, "refresh_stage": "fleet_live_batch"},
                        )
                        mark_orbcomm_refresh_queue_batch(
                            source,
                            live_keys,
                            mode="live",
                            refreshed_at=refresh_now,
                            success=True,
                            connection=connection,
                        )
                    _mark_orbcomm_refresh(f"{source}:live", now=refresh_now)
                except Exception as exc:
                    orbcomm_refresh["errors"].append(str(exc))
                    with engine.begin() as connection:
                        mark_orbcomm_refresh_queue_batch(
                            source,
                            live_keys,
                            mode="live",
                            refreshed_at=refresh_now,
                            success=False,
                            error=str(exc),
                            connection=connection,
                        )
                    _mark_orbcomm_refresh(f"{source}:live", now=refresh_now)
    elif use_orbcomm:
        orbcomm_refresh = {
            "enabled": False,
            "reason": "ORBCOMM credentials are not configured or no schedule rows are available.",
        }

    items = live_carrier_positions(
        source,
        engine=engine,
        ais_lookback_hours=ais_lookback_hours,
    )
    registry_updates = 0
    if items:
        with engine.begin() as connection:
            registry_updates = _learn_schedule_vessel_registry(items, connection=connection)
            if use_orbcomm and orbcomm_enabled(settings) and schedule_rows:
                sync_orbcomm_refresh_queue(
                    source,
                    _orbcomm_queue_entries(
                        schedule_rows,
                        known_targets=known_targets,
                        items=items,
                        settings=settings,
                    ),
                    connection=connection,
                )
    if orbcomm_refresh and orbcomm_refresh.get("enabled"):
        orbcomm_refresh["queue_after"] = get_orbcomm_refresh_queue_summary(source, engine=engine)

    return {
        "source": source,
        "schedule_ingest": schedule_ingest,
        "gfw_enrichment": gfw_enrichment,
        "known_identity_targets": [
            {
                "schedule_vessel_name": row.get("vessel_name"),
                "mmsi": known_targets[_normalize_match_name(row.get("vessel_name"))]["mmsi"],
                "imo": known_targets[_normalize_match_name(row.get("vessel_name"))].get("imo"),
            }
            for row in schedule_rows
            if _normalize_match_name(row.get("vessel_name")) in known_targets
        ],
        "capture": capture,
        "ais_ingest": ais_ingest,
        "orbcomm": orbcomm_refresh,
        "registry_updates": registry_updates,
        "items": items,
    }


def harvest_live_carrier_identities(
    source: str,
    *,
    engine: Engine,
    settings: AppSettings | None = None,
    cycles: int = 6,
    delay_seconds: int = 30,
    refresh_schedule_every: int = 1,
    ais_lookback_hours: int = 72,
    max_messages: int = 5000,
    timeout_seconds: int = 180,
    use_orbcomm: bool = True,
    force_orbcomm: bool = False,
    completion_mode: str = "live_positions",
) -> dict[str, Any]:
    settings = settings or get_settings()
    cycle_results: list[dict[str, Any]] = []
    final_known_count = 0
    final_matched_count = 0
    final_total_scheduled = 0

    if completion_mode not in {"live_positions", "identity_registry"}:
        raise ValueError("completion_mode must be one of: live_positions, identity_registry")

    for cycle_number in range(1, cycles + 1):
        refresh_schedule = refresh_schedule_every > 0 and (cycle_number == 1 or (cycle_number - 1) % refresh_schedule_every == 0)
        refresh_result = refresh_live_carrier_positions(
            source,
            engine=engine,
            settings=settings,
            refresh_schedule=refresh_schedule,
            ais_lookback_hours=ais_lookback_hours,
            max_messages=max_messages,
            timeout_seconds=timeout_seconds,
            use_orbcomm=use_orbcomm,
            force_orbcomm=force_orbcomm,
        )
        schedule_rows = get_latest_schedule_vessels(source, engine=engine)
        total_scheduled = len(_schedule_targets(schedule_rows))
        known_count = len(_known_identity_targets(schedule_rows, engine=engine))
        matched_count = sum(1 for item in refresh_result["items"] if item.get("matched"))

        cycle_results.append(
            {
                "cycle": cycle_number,
                "refresh_schedule": refresh_schedule,
                "total_scheduled_vessels": total_scheduled,
                "known_identity_targets": known_count,
                "matched_live_positions": matched_count,
                "registry_updates": refresh_result.get("registry_updates", 0),
                "capture_inspected_messages": refresh_result["capture"].get("inspected_messages", 0),
                "capture_errors": refresh_result["capture"].get("errors", []),
                "orbcomm_errors": refresh_result.get("orbcomm", {}).get("errors", [])
                if refresh_result.get("orbcomm")
                else [],
            }
        )

        final_known_count = known_count
        final_matched_count = matched_count
        final_total_scheduled = total_scheduled
        if total_scheduled > 0 and (
            (completion_mode == "live_positions" and matched_count >= total_scheduled)
            or (completion_mode == "identity_registry" and known_count >= total_scheduled)
        ):
            break
        if cycle_number < cycles and delay_seconds > 0:
            time.sleep(delay_seconds)

    identity_coverage_ratio = round(final_known_count / final_total_scheduled, 3) if final_total_scheduled else 0.0
    live_coverage_ratio = round(final_matched_count / final_total_scheduled, 3) if final_total_scheduled else 0.0
    complete = final_total_scheduled > 0 and (
        (completion_mode == "live_positions" and final_matched_count >= final_total_scheduled)
        or (completion_mode == "identity_registry" and final_known_count >= final_total_scheduled)
    )
    return {
        "source": source,
        "completion_mode": completion_mode,
        "cycles_requested": cycles,
        "cycles_completed": len(cycle_results),
        "known_identity_targets": final_known_count,
        "matched_live_positions": final_matched_count,
        "total_scheduled_vessels": final_total_scheduled,
        "identity_coverage_ratio": identity_coverage_ratio,
        "live_coverage_ratio": live_coverage_ratio,
        "coverage_ratio": live_coverage_ratio if completion_mode == "live_positions" else identity_coverage_ratio,
        "complete": complete,
        "cycles": cycle_results,
    }


def watch_live_carriers(
    *,
    sources: list[str],
    engine: Engine,
    settings: AppSettings | None = None,
    interval_seconds: int = 300,
    refresh_schedule_every: int = 1,
    ais_lookback_hours: int = 72,
    max_messages: int = 5000,
    timeout_seconds: int = 180,
    use_orbcomm: bool = True,
    force_orbcomm: bool = False,
    rounds: int | None = None,
    per_round_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    round_results: list[dict[str, Any]] = []
    round_number = 0

    while rounds is None or round_number < rounds:
        round_number += 1
        refresh_schedule = refresh_schedule_every > 0 and (round_number == 1 or (round_number - 1) % refresh_schedule_every == 0)
        sources_summary: dict[str, Any] = {}
        for source in sources:
            try:
                refresh_result = refresh_live_carrier_positions(
                    source,
                    engine=engine,
                    settings=settings,
                    refresh_schedule=refresh_schedule,
                    ais_lookback_hours=ais_lookback_hours,
                    max_messages=max_messages,
                    timeout_seconds=timeout_seconds,
                    use_orbcomm=use_orbcomm,
                    force_orbcomm=force_orbcomm,
                )
                items = refresh_result.get("items") or []
                sources_summary[source] = {
                    "total_scheduled_vessels": len(items),
                    "known_identity_targets": len(refresh_result.get("known_identity_targets") or []),
                    "matched_live_positions": sum(1 for item in items if item.get("matched")),
                    "capture_inspected_messages": refresh_result.get("capture", {}).get("inspected_messages", 0),
                    "capture_errors": refresh_result.get("capture", {}).get("errors", []),
                    "orbcomm_errors": refresh_result.get("orbcomm", {}).get("errors", [])
                    if refresh_result.get("orbcomm")
                    else [],
                }
            except Exception as exc:
                sources_summary[source] = {
                    "total_scheduled_vessels": 0,
                    "known_identity_targets": 0,
                    "matched_live_positions": 0,
                    "capture_inspected_messages": 0,
                    "capture_errors": [f"watcher round failed: {exc}"],
                    "orbcomm_errors": [],
                }
        round_result = {
            "round": round_number,
            "refresh_schedule": refresh_schedule,
            "sources": sources_summary,
        }
        try:
            with engine.begin() as connection:
                for source, summary in sources_summary.items():
                    upsert_watcher_status(
                        {
                            "source": source,
                            "round_number": round_number,
                            "refresh_schedule": refresh_schedule,
                            **summary,
                        },
                        connection=connection,
                    )
        except Exception:
            pass
        round_results.append(round_result)
        if per_round_callback is not None:
            per_round_callback(round_result)
        if rounds is not None and round_number >= rounds:
            break
        if interval_seconds > 0:
            time.sleep(interval_seconds)

    return {
        "sources": sources,
        "rounds_requested": rounds,
        "rounds_completed": len(round_results),
        "interval_seconds": interval_seconds,
        "rounds": round_results,
    }
