from __future__ import annotations

import asyncio
import base64
import json
import socket
import time
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from ocean_osint.domain.models import RawIngestRecord, SourceClass, SourceHealth, SourceStatus
from ocean_osint.domain.services.identity import normalize_vessel_name
from ocean_osint.infrastructure.db.repository import (
    find_raw_record_id_by_hash,
    insert_claim,
    insert_official_sanctions_record,
    insert_port_event,
    insert_position,
    insert_raw_record,
    insert_vessel,
    insert_voyage_signal,
    list_real_vessel_identities,
    upsert_source_health,
    upsert_tracked_service,
    upsert_tracked_voyage,
)
from ocean_osint.infrastructure.sources.aisstream import normalize_message
from ocean_osint.infrastructure.sources.aisstream_client import capture_aisstream_messages as capture_aisstream_messages_client
from ocean_osint.infrastructure.sources.local_ais import decode_nmea_sentence
from ocean_osint.infrastructure.sources.common import payload_hash
from ocean_osint.infrastructure.sources.gfw import normalize_gap_event, normalize_port_visit_event, normalize_vessel_entry
from ocean_osint.infrastructure.sources.orbcomm import (
    fetch_vessel_data_for_identifiers,
    normalize_identifier_list,
    normalize_vessel_data as normalize_orbcomm_vessel_data,
    orbcomm_enabled,
)
from ocean_osint.infrastructure.sources.grimaldi import build_health as build_grimaldi_health
from ocean_osint.infrastructure.sources.grimaldi import parse_public_context
from ocean_osint.infrastructure.sources.nigerian_ports import build_health as build_npa_health
from ocean_osint.infrastructure.sources.nigerian_ports import parse_shipping_position_page
from ocean_osint.infrastructure.sources.sallaum import build_health as build_sallaum_health
from ocean_osint.infrastructure.sources.sallaum import parse_schedule_page
from ocean_osint.infrastructure.sources.sanctions import load_official_sanctions_csv
from ocean_osint.settings import AppSettings, get_settings


def _now() -> datetime:
    return datetime.now(UTC)


GRIMALDI_EXCEL_URL_TEMPLATE = (
    "https://www.gnet.grimaldi-eservice.com/webdata/Published_Sched_Fleetpos/sched_NW_WEEK{week}.xls"
)


def build_raw_record(
    *,
    source: str,
    source_class: SourceClass,
    payload: str,
    payload_format: str,
    observed_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> RawIngestRecord:
    now = _now()
    return RawIngestRecord(
        source=source,
        source_class=source_class,
        observed_at=observed_at,
        received_at=now,
        payload_format=payload_format,
        payload_hash=payload_hash(payload),
        payload=payload,
        metadata=metadata or {},
    )


def build_raw_record_bytes(
    *,
    source: str,
    source_class: SourceClass,
    payload: bytes,
    payload_format: str,
    observed_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> RawIngestRecord:
    encoded = base64.b64encode(payload).decode("ascii")
    extra_metadata = dict(metadata or {})
    extra_metadata.setdefault("payload_encoding", "base64")
    extra_metadata.setdefault("byte_length", len(payload))
    return build_raw_record(
        source=source,
        source_class=source_class,
        payload=encoded,
        payload_format=payload_format,
        observed_at=observed_at,
        metadata=extra_metadata,
    )


def _client(settings: AppSettings) -> httpx.Client:
    return httpx.Client(
        timeout=settings.http_timeout_seconds,
        headers={"User-Agent": settings.http_user_agent},
        follow_redirects=True,
    )


def fetch_text(
    url: str,
    *,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
    headers: dict[str, str] | None = None,
) -> str:
    settings = settings or get_settings()
    if client is not None:
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.text
    with _client(settings) as owned_client:
        response = owned_client.get(url, headers=headers)
        response.raise_for_status()
        return response.text


def fetch_bytes(
    url: str,
    *,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
    headers: dict[str, str] | None = None,
) -> bytes:
    settings = settings or get_settings()
    if client is not None:
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.content
    with _client(settings) as owned_client:
        response = owned_client.get(url, headers=headers)
        response.raise_for_status()
        return response.content


def fetch_json(
    url: str,
    *,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    if client is not None:
        response = client.get(url, headers=headers, params=params)
        response.raise_for_status()
        return response.json()
    with _client(settings) as owned_client:
        response = owned_client.get(url, headers=headers, params=params)
        response.raise_for_status()
        return response.json()


def _store_raw_record(record: RawIngestRecord, *, connection) -> tuple[int, bool]:
    if record.payload_hash:
        existing_id = find_raw_record_id_by_hash(record.source, record.payload_hash, connection=connection)
        if existing_id is not None:
            return existing_id, False
    return insert_raw_record(record, connection=connection), True


def _gfw_headers(settings: AppSettings) -> dict[str, str]:
    if not settings.gfw_api_token:
        raise ValueError("GFW_API_TOKEN is required for Global Fishing Watch requests.")
    return {
        "User-Agent": settings.http_user_agent,
        "Authorization": f"Bearer {settings.gfw_api_token}",
    }


def _gfw_url(settings: AppSettings, path: str) -> str:
    return f"{settings.gfw_api_base_url.rstrip('/')}/{path.lstrip('/')}"


def _gfw_entries(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [entry for entry in payload if isinstance(entry, dict)]
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get("entries"), list):
        return [entry for entry in payload["entries"] if isinstance(entry, dict)]
    if isinstance(payload.get("data"), list):
        return [entry for entry in payload["data"] if isinstance(entry, dict)]
    return [payload]


def _fetch_gfw_entries(
    path: str,
    *,
    settings: AppSettings,
    params: dict[str, Any] | None = None,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    payload = fetch_json(
        _gfw_url(settings, path),
        settings=settings,
        client=client,
        headers=_gfw_headers(settings),
        params=params,
    )
    return _gfw_entries(payload)


def _normalize_lookup_query(vessel_name: str | None = None, imo: str | None = None) -> str | None:
    for value in (imo, vessel_name):
        text = str(value or "").strip()
        if text:
            return text
    return None


def _schedule_headers() -> dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "DNT": "1",
    }


def _candidate_grimaldi_weeks(now: datetime) -> list[int]:
    current_week = now.isocalendar()[1]
    return [week for week in (current_week, current_week - 1, current_week + 1) if 1 <= week <= 53]


def _capture_grimaldi_excel_artifacts(*, connection, settings: AppSettings, observed_at: datetime) -> list[int]:
    raw_ids: list[int] = []
    for week in _candidate_grimaldi_weeks(observed_at):
        url = GRIMALDI_EXCEL_URL_TEMPLATE.format(week=week)
        try:
            content = fetch_bytes(
                url,
                settings=settings,
                headers={
                    **_schedule_headers(),
                    "Accept": "application/vnd.ms-excel,application/octet-stream,*/*;q=0.8",
                },
            )
        except httpx.HTTPError:
            continue
        if len(content) < 1000:
            continue
        raw_id, _ = _store_raw_record(
            build_raw_record_bytes(
                source="grimaldi",
                source_class=SourceClass.PUBLIC_API_TERMS,
                payload=content,
                payload_format="excel_b64",
                observed_at=observed_at,
                metadata={"url": url, "week": week},
            ),
            connection=connection,
        )
        raw_ids.append(raw_id)
    return raw_ids


def ingest_sallaum(*, connection, settings: AppSettings | None = None, html: str | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    observed_at = _now()
    try:
        html = html if html is not None else fetch_text(
            settings.sallaum_schedule_url,
            settings=settings,
            headers=_schedule_headers(),
        )
    except httpx.HTTPError as exc:
        health = SourceHealth(
            source="sallaum",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.DEGRADED,
            last_success_at=None,
            stale_after_seconds=60 * 60 * 24 * 3,
            parser_version="1",
            degraded_reason=f"Fetch failed: {exc}",
        )
        upsert_source_health(health, connection=connection)
        return {"source": "sallaum", "voyages": 0, "raw_id": None, "error": str(exc)}
    raw_id, _ = _store_raw_record(
        build_raw_record(
            source="sallaum",
            source_class=SourceClass.PUBLIC_API_TERMS,
            payload=html,
            payload_format="html",
            observed_at=observed_at,
            metadata={"url": settings.sallaum_schedule_url},
        ),
        connection=connection,
    )
    parsed = parse_schedule_page(html, observed_at=observed_at)
    upsert_tracked_service(parsed["service"], connection=connection)
    for voyage in parsed["voyages"]:
        upsert_tracked_voyage(voyage, connection=connection)
    for signal in parsed["signals"]:
        insert_voyage_signal(signal, connection=connection, raw_id=raw_id)
    health = build_sallaum_health(last_success_at=observed_at, parsed_voyages=len(parsed["voyages"]))
    upsert_source_health(health, connection=connection)
    return {"source": "sallaum", "voyages": len(parsed["voyages"]), "raw_id": raw_id}


def ingest_grimaldi(*, connection, settings: AppSettings | None = None, html: str | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    observed_at = _now()
    excel_raw_ids = _capture_grimaldi_excel_artifacts(connection=connection, settings=settings, observed_at=observed_at)
    try:
        html = html if html is not None else fetch_text(
            settings.grimaldi_context_url,
            settings=settings,
            headers=_schedule_headers(),
        )
    except httpx.HTTPError as exc:
        health = SourceHealth(
            source="grimaldi",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.DEGRADED,
            last_success_at=None,
            stale_after_seconds=60 * 60 * 24 * 7,
            parser_version="1",
            degraded_reason=f"Fetch failed: {exc}",
        )
        upsert_source_health(health, connection=connection)
        return {
            "source": "grimaldi",
            "signals": 0,
            "raw_id": None,
            "excel_raw_ids": excel_raw_ids,
            "error": str(exc),
        }
    raw_id, _ = _store_raw_record(
        build_raw_record(
            source="grimaldi",
            source_class=SourceClass.PUBLIC_API_TERMS,
            payload=html,
            payload_format="html",
            observed_at=observed_at,
            metadata={"url": settings.grimaldi_context_url},
        ),
        connection=connection,
    )
    parsed = parse_public_context(html, observed_at=observed_at)
    upsert_tracked_service(parsed["service"], connection=connection)
    for signal in parsed["signals"]:
        insert_voyage_signal(signal, connection=connection, raw_id=raw_id)
    health = build_grimaldi_health(last_success_at=observed_at, lagos_relevant=parsed["lagos_relevant"])
    upsert_source_health(health, connection=connection)
    return {
        "source": "grimaldi",
        "signals": len(parsed["signals"]),
        "raw_id": raw_id,
        "excel_raw_ids": excel_raw_ids,
    }


def ingest_nigerian_ports(
    *,
    connection,
    settings: AppSettings | None = None,
    html: str | None = None,
    validated: bool = False,
) -> dict[str, Any]:
    settings = settings or get_settings()
    html = html if html is not None else fetch_text(settings.nigerian_ports_url, settings=settings)
    observed_at = _now()
    source_class = SourceClass.PUBLIC_API_TERMS if validated else SourceClass.ANALYST_REFERENCE_ONLY
    raw_id = insert_raw_record(
        build_raw_record(
            source="nigerian_ports",
            source_class=source_class,
            payload=html,
            payload_format="html",
            observed_at=observed_at,
            metadata={"url": settings.nigerian_ports_url, "validated": validated},
        ),
        connection=connection,
    )
    events = parse_shipping_position_page(html, observed_at=observed_at)
    for event in events:
        insert_port_event(event, connection=connection, raw_id=raw_id)
    health = build_npa_health(last_success_at=observed_at, validated=validated, parsed_events=len(events))
    upsert_source_health(health, connection=connection)
    return {"source": "nigerian_ports", "events": len(events), "raw_id": raw_id, "validated": validated}


def ingest_official_sanctions(
    *,
    connection,
    settings: AppSettings | None = None,
    csv_text: str | None = None,
    list_name: str = "OFAC_SDN",
) -> dict[str, Any]:
    settings = settings or get_settings()
    csv_text = csv_text if csv_text is not None else fetch_text(settings.ofac_csv_url, settings=settings)
    observed_at = _now()
    raw_id = insert_raw_record(
        build_raw_record(
            source="official_sanctions",
            source_class=SourceClass.OPEN_DATA,
            payload=csv_text,
            payload_format="csv",
            observed_at=observed_at,
            metadata={"url": settings.ofac_csv_url, "list_name": list_name},
        ),
        connection=connection,
    )
    records = load_official_sanctions_csv(csv_text, list_name=list_name)
    for record in records:
        insert_official_sanctions_record(record, source="official_sanctions", list_name=list_name, connection=connection, raw_id=raw_id)
    upsert_source_health(
        SourceHealth(
            source="official_sanctions",
            source_class=SourceClass.OPEN_DATA,
            source_status=SourceStatus.HEALTHY,
            last_success_at=observed_at,
            stale_after_seconds=60 * 60 * 24,
            parser_version="1",
        ),
        connection=connection,
    )
    return {"source": "official_sanctions", "records": len(records), "raw_id": raw_id}


async def capture_aisstream_messages(
    *,
    settings: AppSettings | None = None,
    message_count: int = 1,
    ship_mmsi: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    settings = settings or get_settings()
    return await capture_aisstream_messages_client(
        settings=settings,
        message_count=message_count,
        ship_mmsi=list(ship_mmsi) if ship_mmsi else None,
    )


def ingest_aisstream(
    *,
    connection,
    settings: AppSettings | None = None,
    messages: list[dict[str, Any]] | None = None,
    message_count: int = 1,
    ship_mmsi: Iterable[str] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    observed_at = _now()
    capture_error: str | None = None
    if messages is None:
        try:
            messages = asyncio.run(
                capture_aisstream_messages(settings=settings, message_count=message_count, ship_mmsi=ship_mmsi)
            )
        except Exception as exc:
            capture_error = str(exc)
            messages = []
    raw_ids: list[int] = []
    inserted_positions = 0
    inserted_signals = 0
    for message in messages:
        normalized = normalize_message(message, received_at=observed_at)
        raw_id = insert_raw_record(normalized["raw"], connection=connection)
        raw_ids.append(raw_id)
        for vessel in normalized["vessels"]:
            insert_vessel(vessel, source="aisstream", confidence=0.8, connection=connection)
        for signal in normalized["voyage_signals"]:
            insert_voyage_signal(signal, connection=connection, raw_id=raw_id)
            inserted_signals += 1
        for report in normalized["positions"]:
            insert_position(report, connection=connection, raw_id=raw_id)
            inserted_positions += 1
    healthy = bool(messages) and capture_error is None
    upsert_source_health(
        SourceHealth(
            source="aisstream",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY if healthy else SourceStatus.DEGRADED,
            last_success_at=observed_at if messages else None,
            stale_after_seconds=60 * 60,
            parser_version="2",
            degraded_reason=None if healthy else (capture_error or "No AISstream messages captured."),
        ),
        connection=connection,
    )
    result: dict[str, Any] = {
        "source": "aisstream",
        "messages": len(messages),
        "positions": inserted_positions,
        "voyage_signals": inserted_signals,
        "raw_ids": raw_ids,
    }
    if capture_error:
        result["error"] = capture_error
    return result


def ingest_nmea_tcp(
    *,
    connection,
    settings: AppSettings | None = None,
    host: str | None = None,
    port: int | None = None,
    max_lines: int | None = None,
    timeout_seconds: int | None = None,
    source_label: str | None = None,
) -> dict[str, Any]:
    """Read newline-delimited NMEA/AIVDM from a TCP socket (e.g. Norwegian open AIS)."""
    settings = settings or get_settings()
    resolved_host = host or settings.nmea_tcp_host
    if not resolved_host:
        raise ValueError("NMEA_TCP_HOST is required (or pass host=).")
    resolved_port = int(port if port is not None else settings.nmea_tcp_port)
    label = source_label or settings.nmea_tcp_source_label
    line_limit = int(max_lines if max_lines is not None else settings.nmea_tcp_ingest_max_lines)
    read_timeout = float(timeout_seconds if timeout_seconds is not None else settings.nmea_tcp_ingest_timeout_seconds)
    observed_at = _now()

    sock = socket.create_connection((resolved_host, resolved_port), timeout=min(30.0, read_timeout))
    sock.settimeout(5.0)
    buffer = b""
    lines_seen = 0
    decoded_lines = 0
    inserted_positions = 0
    raw_ids: list[int] = []
    deadline = time.monotonic() + read_timeout

    try:
        while lines_seen < line_limit and time.monotonic() < deadline:
            try:
                chunk = sock.recv(8192)
            except socket.timeout:
                continue
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                raw_line, buffer = buffer.split(b"\n", 1)
                text = raw_line.decode("ascii", errors="ignore").strip()
                lines_seen += 1
                if not text.startswith("!"):
                    continue
                try:
                    normalized = decode_nmea_sentence(text, received_at=observed_at, source=label)
                except Exception:
                    continue
                decoded_lines += 1
                raw_id = insert_raw_record(normalized["raw"], connection=connection)
                raw_ids.append(raw_id)
                if normalized.get("position"):
                    insert_position(normalized["position"], connection=connection, raw_id=raw_id)
                    inserted_positions += 1
    finally:
        sock.close()

    upsert_source_health(
        SourceHealth(
            source=label,
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY if inserted_positions or decoded_lines else SourceStatus.DEGRADED,
            last_success_at=observed_at if (inserted_positions or decoded_lines) else None,
            stale_after_seconds=60 * 30,
            parser_version="1",
            degraded_reason=None if (inserted_positions or decoded_lines) else "No decodable AIS positions from NMEA TCP stream.",
        ),
        connection=connection,
    )
    return {
        "source": label,
        "host": resolved_host,
        "port": resolved_port,
        "lines_seen": lines_seen,
        "decoded_lines": decoded_lines,
        "positions": inserted_positions,
        "raw_ids": raw_ids,
    }


def _select_best_gfw_vessel(
    entries: list[dict[str, Any]],
    *,
    vessel_name: str | None = None,
    imo: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, float]:
    normalized_name = " ".join(str(vessel_name or "").upper().split())
    normalized_imo = str(imo or "").strip().upper()
    best_entry: dict[str, Any] | None = None
    best_normalized: dict[str, Any] | None = None
    best_score = 0.0

    for entry in entries:
        normalized = normalize_vessel_entry(entry, query=_normalize_lookup_query(vessel_name, imo))
        vessel = normalized["vessel"]
        score = 0.0
        if normalized_imo and vessel.imo == normalized_imo:
            score += 1.0
        if normalized_name and vessel.name:
            if vessel.name == normalized_name:
                score += 0.9
            elif normalized_name in vessel.name or vessel.name in normalized_name:
                score += 0.55
        if normalized["gfw_vessel_id"]:
            score += 0.1
        if vessel.mmsi:
            score += 0.05
        if score > best_score:
            best_entry = entry
            best_normalized = normalized
            best_score = score
    return best_entry, best_normalized, min(best_score, 1.0)


def ingest_gfw_identity_match(
    *,
    connection,
    settings: AppSettings | None = None,
    vessel_name: str | None = None,
    imo: str | None = None,
    payload: dict[str, Any] | list[dict[str, Any]] | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    lookup_query = _normalize_lookup_query(vessel_name, imo)
    if payload is None:
        if not lookup_query:
            raise ValueError("A vessel_name or imo is required for GFW identity lookups.")
        payload = _fetch_gfw_entries(
            "vessels/search",
            settings=settings,
            client=client,
            params={
                "query": lookup_query,
                "datasets[0]": settings.gfw_vessels_dataset,
                "includes[0]": "OWNERSHIP",
                "limit": 5,
            },
        )
    entries = _gfw_entries(payload)
    entry, normalized, score = _select_best_gfw_vessel(entries, vessel_name=vessel_name, imo=imo)
    if not entry or normalized is None:
        return {
            "source": "global_fishing_watch",
            "matched": False,
            "query": lookup_query,
            "gfw_vessel_id": None,
            "raw_id": None,
        }

    raw_id, _ = _store_raw_record(normalized["raw"], connection=connection)
    confidence = max(round(score, 3), 0.7)
    insert_vessel(normalized["vessel"], source="global_fishing_watch", confidence=confidence, connection=connection)
    upsert_source_health(
        SourceHealth(
            source="global_fishing_watch",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY,
            last_success_at=_now(),
            stale_after_seconds=60 * 60 * 24,
            parser_version="2",
        ),
        connection=connection,
    )
    vessel = normalized["vessel"]
    return {
        "source": "global_fishing_watch",
        "matched": True,
        "query": lookup_query,
        "gfw_vessel_id": normalized["gfw_vessel_id"],
        "raw_id": raw_id,
        "confidence": confidence,
        "vessel_name": vessel.name,
        "vessel_imo": vessel.imo,
        "vessel_mmsi": vessel.mmsi,
        "known_mmsi": (vessel.metadata or {}).get("known_mmsi") or [],
    }


def ingest_gfw_port_visits_for_vessel(
    *,
    connection,
    settings: AppSettings | None = None,
    vessel_id: str | None = None,
    vessel_name: str | None = None,
    imo: str | None = None,
    days_back: int = 30,
    payload: dict[str, Any] | list[dict[str, Any]] | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    vessel_context: dict[str, Any] = {
        "gfw_vessel_id": vessel_id,
        "name": vessel_name,
        "imo": imo,
    }
    if payload is None and not vessel_id:
        identity_result = ingest_gfw_identity_match(
            connection=connection,
            settings=settings,
            vessel_name=vessel_name,
            imo=imo,
            client=client,
        )
        if not identity_result.get("matched"):
            return {"source": "global_fishing_watch", "events": 0, "raw_ids": [], "gfw_vessel_id": None}
        vessel_id = identity_result.get("gfw_vessel_id")
        vessel_context.update(
            {
                "gfw_vessel_id": vessel_id,
                "name": identity_result.get("vessel_name"),
                "imo": identity_result.get("vessel_imo"),
                "mmsi": identity_result.get("vessel_mmsi"),
            }
        )
    if payload is None:
        if not vessel_id:
            raise ValueError("A GFW vessel_id or vessel lookup is required for GFW port visits.")
        observed_after = (_now() - timedelta(days=days_back)).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = _fetch_gfw_entries(
            "events",
            settings=settings,
            client=client,
            params={
                "vessels[0]": vessel_id,
                "datasets[0]": settings.gfw_port_visits_dataset,
                "start-date": observed_after,
                "limit": 50,
            },
        )
    entries = _gfw_entries(payload)
    raw_ids: list[int] = []
    inserted_events = 0
    for entry in entries:
        try:
            normalized = normalize_port_visit_event(entry, vessel=vessel_context)
        except ValueError:
            continue
        raw_id, created = _store_raw_record(normalized["raw"], connection=connection)
        raw_ids.append(raw_id)
        if created:
            insert_port_event(normalized["event"], connection=connection, raw_id=raw_id)
            inserted_events += 1
    upsert_source_health(
        SourceHealth(
            source="global_fishing_watch",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY,
            last_success_at=_now(),
            stale_after_seconds=60 * 60 * 24,
            parser_version="2",
        ),
        connection=connection,
    )
    return {
        "source": "global_fishing_watch",
        "events": inserted_events,
        "raw_ids": raw_ids,
        "gfw_vessel_id": vessel_id,
    }


def ingest_gfw_gap_events_for_vessel(
    *,
    connection,
    settings: AppSettings | None = None,
    vessel_id: str | None = None,
    vessel_name: str | None = None,
    imo: str | None = None,
    subject_ref: str | None = None,
    days_back: int = 14,
    payload: dict[str, Any] | list[dict[str, Any]] | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    vessel_context: dict[str, Any] = {
        "gfw_vessel_id": vessel_id,
        "name": vessel_name,
        "imo": imo,
    }
    if payload is None and not vessel_id:
        identity_result = ingest_gfw_identity_match(
            connection=connection,
            settings=settings,
            vessel_name=vessel_name,
            imo=imo,
            client=client,
        )
        if not identity_result.get("matched"):
            return {"source": "global_fishing_watch", "claims": 0, "raw_ids": [], "gfw_vessel_id": None}
        vessel_id = identity_result.get("gfw_vessel_id")
        vessel_context.update(
            {
                "gfw_vessel_id": vessel_id,
                "name": identity_result.get("vessel_name"),
                "imo": identity_result.get("vessel_imo"),
                "mmsi": identity_result.get("vessel_mmsi"),
            }
        )
    if payload is None:
        if not vessel_id:
            raise ValueError("A GFW vessel_id or vessel lookup is required for GFW gap events.")
        observed_after = (_now() - timedelta(days=days_back)).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = _fetch_gfw_entries(
            "events",
            settings=settings,
            client=client,
            params={
                "vessels[0]": vessel_id,
                "datasets[0]": settings.gfw_gap_events_dataset,
                "start-date": observed_after,
                "limit": 50,
            },
        )
    entries = _gfw_entries(payload)
    raw_ids: list[int] = []
    inserted_claims = 0
    for entry in entries:
        normalized = normalize_gap_event(
            entry,
            subject_ref=subject_ref,
            subject_type="vessel",
            vessel=vessel_context,
        )
        raw_id, created = _store_raw_record(normalized["raw"], connection=connection)
        raw_ids.append(raw_id)
        if created:
            insert_claim(normalized["claim"], connection=connection)
            inserted_claims += 1
    upsert_source_health(
        SourceHealth(
            source="global_fishing_watch",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY,
            last_success_at=_now(),
            stale_after_seconds=60 * 60 * 24,
            parser_version="2",
        ),
        connection=connection,
    )
    return {
        "source": "global_fishing_watch",
        "claims": inserted_claims,
        "raw_ids": raw_ids,
        "gfw_vessel_id": vessel_id,
    }


def ingest_gfw_gap_event(
    *,
    connection,
    settings: AppSettings | None = None,
    payload: dict[str, Any] | list[dict[str, Any]] | None = None,
    subject_ref: str = "unknown",
) -> dict[str, Any]:
    settings = settings or get_settings()
    if payload is None:
        if not settings.gfw_gap_events_url:
            raise ValueError("GFW_GAP_EVENTS_URL is required when no payload is provided.")
        payload = fetch_json(
            settings.gfw_gap_events_url,
            settings=settings,
            headers={"Authorization": f"Bearer {settings.gfw_api_token}"} if settings.gfw_api_token else None,
        )
    entries = _gfw_entries(payload)
    raw_ids: list[int] = []
    inserted_claims = 0
    for entry in entries:
        normalized = normalize_gap_event(entry, subject_ref=subject_ref, subject_type="tracking_case")
        raw_id, created = _store_raw_record(normalized["raw"], connection=connection)
        raw_ids.append(raw_id)
        if created:
            insert_claim(normalized["claim"], connection=connection)
            inserted_claims += 1
    upsert_source_health(
        SourceHealth(
            source="global_fishing_watch",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY,
            last_success_at=_now(),
            stale_after_seconds=60 * 60 * 24,
            parser_version="2",
        ),
        connection=connection,
    )
    return {"source": "global_fishing_watch", "claims": inserted_claims, "raw_ids": raw_ids}


def _orbcomm_source_label(settings: AppSettings) -> str:
    return str(getattr(settings, "orbcomm_source_label", "orbcomm") or "orbcomm")


def _orbcomm_stale_after(settings: AppSettings) -> int:
    min_refresh = int(getattr(settings, "orbcomm_min_refresh_seconds", 3600) or 3600)
    return max(min_refresh * 2, 3600)


def _orbcomm_health(
    *,
    settings: AppSettings,
    status: SourceStatus,
    reason: str | None = None,
    last_success_at: datetime | None = None,
) -> SourceHealth:
    return SourceHealth(
        source=_orbcomm_source_label(settings),
        source_class=SourceClass.NONCOMMERCIAL_OR_LICENSE_LIMITED,
        source_status=status,
        last_success_at=last_success_at,
        stale_after_seconds=_orbcomm_stale_after(settings),
        parser_version="1",
        degraded_reason=reason,
    )


def _orbcomm_targets_from_identities(
    identities: Iterable[dict[str, Any]],
) -> tuple[list[str], list[str], list[str]]:
    mmsi_values: list[str] = []
    imo_values: list[str] = []
    names: list[str] = []
    for identity in identities:
        metadata = identity.get("metadata") or {}
        names.append(str(identity.get("name") or ""))
        vessel_mmsi = normalize_identifier_list(
            [
                identity.get("mmsi"),
                *(identity.get("known_mmsi") or []),
                *(metadata.get("known_mmsi") or []),
                *(metadata.get("alternate_mmsi") or []),
            ]
        )
        if vessel_mmsi:
            mmsi_values.extend(vessel_mmsi)
        else:
            imo_values.append(identity.get("imo"))
    return normalize_identifier_list(mmsi_values), normalize_identifier_list(imo_values), normalize_identifier_list(names)


def _resolve_identity_by_name(vessel_name: str, *, connection) -> dict[str, Any] | None:
    normalized_target = normalize_vessel_name(vessel_name)
    if not normalized_target:
        return None
    for identity in list_real_vessel_identities(engine=connection.engine):
        candidate_names = [identity.get("name"), *(identity.get("aliases") or [])]
        if any(normalize_vessel_name(name) == normalized_target for name in candidate_names):
            return identity
    return None


def _persist_orbcomm_entries(
    *,
    entries: list[dict[str, Any]],
    connection,
    settings: AppSettings,
    search_context: dict[str, Any],
) -> dict[str, Any]:
    inserted_positions = 0
    inserted_voyage_signals = 0
    raw_ids: list[int] = []
    matched_vessels: set[str] = set()

    for entry in entries:
        normalized = normalize_orbcomm_vessel_data(
            entry,
            settings=settings,
            received_at=_now(),
            search_metadata=search_context,
        )
        raw_id, created = _store_raw_record(normalized["raw"], connection=connection)
        raw_ids.append(raw_id)

        vessel = normalized["vessel"]
        if vessel.mmsi or vessel.imo or vessel.name:
            insert_vessel(
                vessel,
                source=_orbcomm_source_label(settings),
                confidence=0.92 if normalized["position"] else 0.85,
                connection=connection,
            )
            matched_vessels.add(vessel.mmsi or vessel.imo or vessel.name or "")

        if created and normalized["position"] is not None:
            insert_position(normalized["position"], raw_id=raw_id, connection=connection)
            inserted_positions += 1
        if created and normalized["voyage_signal"] is not None:
            insert_voyage_signal(normalized["voyage_signal"], raw_id=raw_id, connection=connection)
            inserted_voyage_signals += 1

    return {
        "raw_ids": raw_ids,
        "positions": inserted_positions,
        "voyage_signals": inserted_voyage_signals,
        "matched_vessels": sorted(item for item in matched_vessels if item),
    }


def ingest_orbcomm_identifier_batch(
    *,
    connection,
    settings: AppSettings | None = None,
    mmsi_values: Iterable[str | None] = (),
    imo_values: Iterable[str | None] = (),
    latest_position_only: bool = False,
    lookback_amount: int | None = None,
    lookback_unit: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    if not orbcomm_enabled(settings):
        result = {
            "source": _orbcomm_source_label(settings),
            "enabled": False,
            "positions": 0,
            "voyage_signals": 0,
            "raw_ids": [],
            "requested_mmsi": [],
            "requested_imo": [],
            "lists": [],
        }
        upsert_source_health(
            _orbcomm_health(
                settings=settings,
                status=SourceStatus.DEGRADED,
                reason="ORBCOMM credentials are not configured.",
            ),
            connection=connection,
        )
        return result

    resolved_lookback_amount = (
        lookback_amount
        if lookback_amount is not None
        else int(getattr(settings, "orbcomm_live_lookback_minutes", 60) if latest_position_only else getattr(settings, "orbcomm_history_lookback_hours", 72))
    )
    resolved_lookback_unit = lookback_unit or ("minutes" if latest_position_only else "hours")
    context = dict(context or {})

    try:
        fetched = fetch_vessel_data_for_identifiers(
            mmsi_values=mmsi_values,
            imo_values=imo_values,
            latest_position_only=latest_position_only,
            lookback_amount=resolved_lookback_amount,
            lookback_unit=resolved_lookback_unit,
            settings=settings,
        )
        persisted = _persist_orbcomm_entries(
            entries=fetched["entries"],
            connection=connection,
            settings=settings,
            search_context={
                **context,
                "latest_position_only": latest_position_only,
                "lookback_amount": resolved_lookback_amount,
                "lookback_unit": resolved_lookback_unit,
            },
        )
        upsert_source_health(
            _orbcomm_health(
                settings=settings,
                status=SourceStatus.HEALTHY if fetched["entries"] else SourceStatus.DEGRADED,
                reason=None if fetched["entries"] else "ORBCOMM returned no vessel data for the requested identifiers.",
                last_success_at=_now() if fetched["entries"] else None,
            ),
            connection=connection,
        )
        return {
            "source": _orbcomm_source_label(settings),
            "enabled": True,
            "latest_position_only": latest_position_only,
            "lookback_amount": resolved_lookback_amount,
            "lookback_unit": resolved_lookback_unit,
            "requested_mmsi": fetched["requested_mmsi"],
            "requested_imo": fetched["requested_imo"],
            "lists": [
                {
                    key: value
                    for key, value in item.items()
                    if key != "entries"
                }
                for item in fetched["lists"]
            ],
            **persisted,
        }
    except Exception as exc:
        upsert_source_health(
            _orbcomm_health(
                settings=settings,
                status=SourceStatus.DEGRADED,
                reason=str(exc),
            ),
            connection=connection,
        )
        raise


def ingest_orbcomm_history_for_vessel(
    *,
    connection,
    settings: AppSettings | None = None,
    mmsi: str | None = None,
    imo: str | None = None,
    vessel_name: str | None = None,
    hours_back: int | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    mmsi_values = normalize_identifier_list([mmsi])
    imo_values = [] if mmsi_values else normalize_identifier_list([imo])
    resolved_identity = None
    if not mmsi_values and not imo_values and vessel_name:
        resolved_identity = _resolve_identity_by_name(vessel_name, connection=connection)
        if resolved_identity:
            mmsi_values, imo_values, _names = _orbcomm_targets_from_identities([resolved_identity])
    if not mmsi_values and not imo_values:
        raise ValueError("ORBCOMM history requires an MMSI, an IMO, or a resolvable vessel name.")
    result = ingest_orbcomm_identifier_batch(
        connection=connection,
        settings=settings,
        mmsi_values=mmsi_values,
        imo_values=imo_values,
        latest_position_only=False,
        lookback_amount=hours_back,
        lookback_unit="hours",
        context={
            "scope": "single_vessel_history",
            "vessel_name": vessel_name,
            "resolved_name": resolved_identity.get("name") if resolved_identity else None,
        },
    )
    result["resolved_identity"] = {
        "name": resolved_identity.get("name"),
        "mmsi": resolved_identity.get("mmsi"),
        "imo": resolved_identity.get("imo"),
    } if resolved_identity else None
    return result


def ingest_orbcomm_live_for_vessel(
    *,
    connection,
    settings: AppSettings | None = None,
    mmsi: str | None = None,
    imo: str | None = None,
    vessel_name: str | None = None,
    lookback_minutes: int | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    mmsi_values = normalize_identifier_list([mmsi])
    imo_values = [] if mmsi_values else normalize_identifier_list([imo])
    resolved_identity = None
    if not mmsi_values and not imo_values and vessel_name:
        resolved_identity = _resolve_identity_by_name(vessel_name, connection=connection)
        if resolved_identity:
            mmsi_values, imo_values, _names = _orbcomm_targets_from_identities([resolved_identity])
    if not mmsi_values and not imo_values:
        raise ValueError("ORBCOMM live refresh requires an MMSI, an IMO, or a resolvable vessel name.")
    result = ingest_orbcomm_identifier_batch(
        connection=connection,
        settings=settings,
        mmsi_values=mmsi_values,
        imo_values=imo_values,
        latest_position_only=True,
        lookback_amount=lookback_minutes,
        lookback_unit="minutes",
        context={
            "scope": "single_vessel_live",
            "vessel_name": vessel_name,
            "resolved_name": resolved_identity.get("name") if resolved_identity else None,
        },
    )
    result["resolved_identity"] = {
        "name": resolved_identity.get("name"),
        "mmsi": resolved_identity.get("mmsi"),
        "imo": resolved_identity.get("imo"),
    } if resolved_identity else None
    return result


def ingest_orbcomm_history_for_identities(
    *,
    connection,
    identities: Iterable[dict[str, Any]],
    settings: AppSettings | None = None,
    hours_back: int | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    mmsi_values, imo_values, names = _orbcomm_targets_from_identities(identities)
    result = ingest_orbcomm_identifier_batch(
        connection=connection,
        settings=settings,
        mmsi_values=mmsi_values,
        imo_values=imo_values,
        latest_position_only=False,
        lookback_amount=hours_back,
        lookback_unit="hours",
        context={**(context or {}), "scope": "identity_batch_history", "target_names": names},
    )
    result["target_names"] = names
    return result


def ingest_orbcomm_live_for_identities(
    *,
    connection,
    identities: Iterable[dict[str, Any]],
    settings: AppSettings | None = None,
    lookback_minutes: int | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    mmsi_values, imo_values, names = _orbcomm_targets_from_identities(identities)
    result = ingest_orbcomm_identifier_batch(
        connection=connection,
        settings=settings,
        mmsi_values=mmsi_values,
        imo_values=imo_values,
        latest_position_only=True,
        lookback_amount=lookback_minutes,
        lookback_unit="minutes",
        context={**(context or {}), "scope": "identity_batch_live", "target_names": names},
    )
    result["target_names"] = names
    return result


def ingest_scraped_vessel_history(
    *,
    mmsi: str,
    connection,
    timeout: int = 20,
) -> dict[str, Any]:
    """Scrape vessel position history from open internet sources and store in DB."""
    from ocean_osint.infrastructure.sources.vessel_history import (
        normalize_scraped_positions,
        scrape_vessel_positions,
    )

    positions = scrape_vessel_positions(mmsi, timeout=timeout)
    if not positions:
        return {"source": "scraped", "mmsi": mmsi, "inserted": 0, "positions_found": 0}

    normalized = normalize_scraped_positions(positions, mmsi=mmsi)
    inserted = 0
    for item in normalized:
        raw_id, created = _store_raw_record(item["raw"], connection=connection)
        if created:
            insert_position(item["position"], raw_id=raw_id, connection=connection)
            inserted += 1

    upsert_source_health(
        SourceHealth(
            source="scraped_web",
            source_class=SourceClass.ANALYST_REFERENCE_ONLY,
            source_status=SourceStatus.HEALTHY,
            last_success_at=_now(),
            stale_after_seconds=60 * 60 * 6,
            parser_version="1",
        ),
        connection=connection,
    )
    return {"source": "scraped", "mmsi": mmsi, "inserted": inserted, "positions_found": len(positions)}
