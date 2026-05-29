from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from ocean_osint.domain.models import (
    Claim,
    PortEvent,
    PositionReport,
    RawIngestRecord,
    RiskMatch,
    SourceHealth,
    TrackingCase,
    TrackedService,
    TrackedVoyage,
    Vessel,
    VoyageSignal,
)
from ocean_osint.infrastructure.db.engine import build_engine, connect


def _to_jsonable(model: Any) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    return dict(model)


def _json_string(value: Any) -> str:
    return json.dumps(value)


def _normalize_name(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(str(value).upper().split())


def _merge_aliases(*values: Any) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value is None:
            continue
        if isinstance(value, list):
            items = value
        else:
            items = [value]
        for item in items:
            normalized = _normalize_name(item)
            if normalized and normalized not in seen:
                seen.add(normalized)
                merged.append(normalized)
    return merged


def upsert_source_health(health: SourceHealth, *, connection: Connection) -> None:
    connection.execute(
        text(
            """
            INSERT INTO source_health (
                source, source_class, source_status, last_success_at, stale_after_seconds,
                parser_version, degraded_reason
            ) VALUES (
                :source, :source_class, :source_status, :last_success_at, :stale_after_seconds,
                :parser_version, :degraded_reason
            )
            ON CONFLICT (source) DO UPDATE SET
                source_class = EXCLUDED.source_class,
                source_status = EXCLUDED.source_status,
                last_success_at = EXCLUDED.last_success_at,
                stale_after_seconds = EXCLUDED.stale_after_seconds,
                parser_version = EXCLUDED.parser_version,
                degraded_reason = EXCLUDED.degraded_reason,
                updated_at = NOW()
            """
        ),
        _to_jsonable(health),
    )


def upsert_watcher_status(status: dict[str, Any], *, connection: Connection) -> None:
    payload = dict(status)
    payload["capture_errors"] = _json_string(payload.get("capture_errors") or [])
    connection.execute(
        text(
            """
            INSERT INTO watcher_status (
                source,
                round_number,
                refresh_schedule,
                total_scheduled_vessels,
                known_identity_targets,
                matched_live_positions,
                capture_inspected_messages,
                capture_errors
            ) VALUES (
                :source,
                :round_number,
                :refresh_schedule,
                :total_scheduled_vessels,
                :known_identity_targets,
                :matched_live_positions,
                :capture_inspected_messages,
                CAST(:capture_errors AS jsonb)
            )
            ON CONFLICT (source) DO UPDATE SET
                round_number = EXCLUDED.round_number,
                refresh_schedule = EXCLUDED.refresh_schedule,
                total_scheduled_vessels = EXCLUDED.total_scheduled_vessels,
                known_identity_targets = EXCLUDED.known_identity_targets,
                matched_live_positions = EXCLUDED.matched_live_positions,
                capture_inspected_messages = EXCLUDED.capture_inspected_messages,
                capture_errors = EXCLUDED.capture_errors,
                updated_at = NOW()
            """
        ),
        payload,
    )


def insert_raw_record(record: RawIngestRecord, *, connection: Connection) -> int:
    payload = _to_jsonable(record)
    payload["metadata"] = _json_string(payload.get("metadata", {}))
    result = connection.execute(
        text(
            """
            INSERT INTO ais_raw (
                source, source_class, observed_at, received_at, payload_format, payload_hash, payload, metadata
            ) VALUES (
                :source, :source_class, :observed_at, :received_at, :payload_format, :payload_hash, :payload, CAST(:metadata AS jsonb)
            )
            RETURNING id
            """
        ),
        payload,
    )
    return int(result.scalar_one())


def insert_vessel(vessel: Vessel, *, source: str, confidence: float, connection: Connection) -> None:
    payload = _to_jsonable(vessel)
    payload.update({"source": source, "confidence": confidence})
    payload["name"] = _normalize_name(payload.get("name"))
    merged_aliases = _merge_aliases(payload.get("name"), payload.get("aliases", []))
    payload["aliases"] = _json_string(merged_aliases)
    payload["metadata"] = payload.get("metadata") or {}

    lookup_conditions: list[str] = []
    lookup_params: dict[str, Any] = {}
    if payload.get("mmsi"):
        lookup_conditions.append("mmsi = :mmsi")
        lookup_params["mmsi"] = payload["mmsi"]
    if payload.get("imo"):
        lookup_conditions.append("imo = :imo")
        lookup_params["imo"] = payload["imo"]
    if payload.get("name"):
        lookup_conditions.append("UPPER(COALESCE(name, '')) = :name")
        lookup_params["name"] = payload["name"]

    existing = None
    if lookup_conditions:
        existing = connection.execute(
            text(
                f"""
                SELECT id, name, aliases, metadata
                FROM vessel_identity
                WHERE {" OR ".join(lookup_conditions)}
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
                """
            ),
            lookup_params,
        ).mappings().first()

    if existing:
        existing_aliases = existing.get("aliases") or []
        aliases = _merge_aliases(existing.get("name"), existing_aliases, merged_aliases)
        merged_metadata = {**(existing.get("metadata") or {}), **payload["metadata"]}
        connection.execute(
            text(
                """
                UPDATE vessel_identity
                SET imo = COALESCE(:imo, imo),
                    mmsi = COALESCE(:mmsi, mmsi),
                    callsign = COALESCE(:callsign, callsign),
                    name = COALESCE(NULLIF(:name, ''), name),
                    aliases = CAST(:aliases AS jsonb),
                    flag = COALESCE(:flag, flag),
                    operator = COALESCE(:operator, operator),
                    vessel_type = COALESCE(:vessel_type, vessel_type),
                    metadata = CAST(:metadata AS jsonb),
                    source = :source,
                    confidence = GREATEST(confidence, :confidence),
                    updated_at = NOW()
                WHERE id = :id
                """
            ),
            {
                **payload,
                "aliases": _json_string(aliases),
                "metadata": _json_string(merged_metadata),
                "id": existing["id"],
            },
        )
        return

    connection.execute(
        text(
            """
            INSERT INTO vessel_identity (
                imo, mmsi, callsign, name, aliases, flag, operator, vessel_type, metadata, source, confidence
            ) VALUES (
                :imo, :mmsi, :callsign, :name, CAST(:aliases AS jsonb), :flag, :operator, :vessel_type, CAST(:metadata AS jsonb), :source, :confidence
            )
            """
        ),
        {**payload, "metadata": _json_string(payload["metadata"])},
    )


def upsert_tracked_service(service: TrackedService, *, connection: Connection) -> None:
    connection.execute(
        text(
            """
            INSERT INTO tracked_service (code, carrier, origin_region, destination_region, cargo_signal, description)
            VALUES (:code, :carrier, :origin_region, :destination_region, :cargo_signal, :description)
            ON CONFLICT (code) DO UPDATE SET
                carrier = EXCLUDED.carrier,
                origin_region = EXCLUDED.origin_region,
                destination_region = EXCLUDED.destination_region,
                cargo_signal = EXCLUDED.cargo_signal,
                description = EXCLUDED.description
            """
        ),
        _to_jsonable(service),
    )


def upsert_tracked_voyage(voyage: TrackedVoyage, *, connection: Connection) -> None:
    connection.execute(
        text(
            """
            INSERT INTO tracked_voyage (
                reference, service_code, origin_port, destination_port, eta, assigned_imo, assigned_mmsi
            ) VALUES (
                :reference, :service_code, :origin_port, :destination_port, :eta, :assigned_imo, :assigned_mmsi
            )
            ON CONFLICT (reference) DO UPDATE SET
                service_code = EXCLUDED.service_code,
                origin_port = EXCLUDED.origin_port,
                destination_port = EXCLUDED.destination_port,
                eta = EXCLUDED.eta,
                assigned_imo = EXCLUDED.assigned_imo,
                assigned_mmsi = EXCLUDED.assigned_mmsi,
                updated_at = NOW()
            """
        ),
        _to_jsonable(voyage),
    )


def upsert_tracking_case(case: TrackingCase, *, connection: Connection) -> None:
    connection.execute(
        text(
            """
            INSERT INTO tracking_case (
                case_id, title, tracked_service_code, tracked_voyage_reference, tracked_imo,
                tracked_mmsi, status, notes
            ) VALUES (
                :case_id, :title, :tracked_service_code, :tracked_voyage_reference, :tracked_imo,
                :tracked_mmsi, :status, :notes
            )
            ON CONFLICT (case_id) DO UPDATE SET
                title = EXCLUDED.title,
                tracked_service_code = EXCLUDED.tracked_service_code,
                tracked_voyage_reference = EXCLUDED.tracked_voyage_reference,
                tracked_imo = EXCLUDED.tracked_imo,
                tracked_mmsi = EXCLUDED.tracked_mmsi,
                status = EXCLUDED.status,
                notes = EXCLUDED.notes,
                updated_at = NOW()
            """
        ),
        _to_jsonable(case),
    )


def insert_voyage_signal(signal: VoyageSignal, *, connection: Connection, raw_id: int | None = None) -> None:
    payload = _to_jsonable(signal)
    payload["metadata"] = _json_string(payload.get("metadata", {}))
    payload["raw_id"] = raw_id
    connection.execute(
        text(
            """
            INSERT INTO voyage_signal (
                source, observed_at, vessel_imo, vessel_mmsi, service_code, destination_text, eta, status, metadata, raw_id
            ) VALUES (
                :source, :observed_at, :vessel_imo, :vessel_mmsi, :service_code, :destination_text, :eta, :status, CAST(:metadata AS jsonb), :raw_id
            )
            """
        ),
        payload,
    )


def insert_position(report: PositionReport, *, connection: Connection, raw_id: int | None = None) -> None:
    payload = _to_jsonable(report)
    payload["raw_id"] = raw_id
    connection.execute(
        text(
            """
            INSERT INTO ais_position (
                source, observed_at, vessel_imo, vessel_mmsi, vessel_name, latitude, longitude,
                speed_knots, course_degrees, heading_degrees, nav_status, destination_text, raw_id
            ) VALUES (
                :source, :timestamp, :vessel_imo, :vessel_mmsi, :vessel_name, :latitude, :longitude,
                :speed_knots, :course_degrees, :heading_degrees, :nav_status, :destination_text, :raw_id
            )
            """
        ),
        payload,
    )


def insert_port_event(event: PortEvent, *, connection: Connection, raw_id: int | None = None) -> None:
    payload = _to_jsonable(event)
    payload["metadata"] = _json_string(payload.get("metadata", {}))
    payload["raw_id"] = raw_id
    connection.execute(
        text(
            """
            INSERT INTO port_event (
                source, observed_at, vessel_imo, vessel_mmsi, vessel_name, port_name, terminal, event_type, eta, metadata, raw_id
            ) VALUES (
                :source, :observed_at, :vessel_imo, :vessel_mmsi, :vessel_name, :port_name, :terminal, :event_type, :eta, CAST(:metadata AS jsonb), :raw_id
            )
            """
        ),
        payload,
    )


def insert_risk_match(match: RiskMatch, *, connection: Connection) -> None:
    payload = _to_jsonable(match)
    payload["evidence"] = _json_string(payload.get("evidence", {}))
    connection.execute(
        text(
            """
            INSERT INTO vessel_watchlist_hit (
                source, list_name, vessel_imo, vessel_mmsi, vessel_name, matched_on, match_score, evidence
            ) VALUES (
                :source, :list_name, :vessel_imo, :vessel_mmsi, :vessel_name, :matched_on, :match_score, CAST(:evidence AS jsonb)
            )
            """
        ),
        payload,
    )


def insert_official_sanctions_record(
    record: dict[str, Any],
    *,
    source: str,
    list_name: str,
    connection: Connection,
    raw_id: int | None = None,
) -> None:
    payload = {
        "source": source,
        "list_name": list_name,
        "name": record.get("name") or record.get("Name"),
        "imo": record.get("imo") or record.get("IMO"),
        "mmsi": record.get("mmsi") or record.get("MMSI"),
        "record": _json_string(record),
        "raw_id": raw_id,
    }
    connection.execute(
        text(
            """
            INSERT INTO official_sanctions_record (
                source, list_name, name, imo, mmsi, record, raw_id
            ) VALUES (
                :source, :list_name, :name, :imo, :mmsi, CAST(:record AS jsonb), :raw_id
            )
            """
        ),
        payload,
    )


def insert_claim(claim: Claim, *, connection: Connection) -> None:
    payload = _to_jsonable(claim)
    payload["details"] = _json_string(payload.get("details", {}))
    connection.execute(
        text(
            """
            INSERT INTO claim (
                claim_type, subject_type, subject_ref, confidence, source, observed_at, details
            ) VALUES (
                :claim_type, :subject_type, :subject_ref, :confidence, :source, :observed_at, CAST(:details AS jsonb)
            )
            """
        ),
        payload,
    )


def get_source_health(*, engine: Engine | None = None) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(text("SELECT * FROM source_health ORDER BY source"))
        return [dict(row) for row in result.mappings()]


def get_tracking_case(case_id: str, *, engine: Engine | None = None) -> dict[str, Any] | None:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(text("SELECT * FROM tracking_case WHERE case_id = :case_id"), {"case_id": case_id})
        row = result.mappings().first()
        return dict(row) if row else None


def get_case_timeline(case_id: str, *, engine: Engine | None = None) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    case = get_tracking_case(case_id, engine=engine)
    if not case:
        return []

    queries = [
        (
            """
            SELECT observed_at AS ts, 'voyage_signal' AS kind, source, destination_text AS summary
            FROM voyage_signal
            WHERE service_code = :service_code
               OR vessel_mmsi = :tracked_mmsi
               OR vessel_imo = :tracked_imo
            """,
            {
                "service_code": case["tracked_service_code"],
                "tracked_mmsi": case["tracked_mmsi"],
                "tracked_imo": case["tracked_imo"],
            },
        ),
        (
            """
            SELECT observed_at AS ts, 'position' AS kind, source,
                   CONCAT(latitude, ',', longitude) AS summary
            FROM ais_position
            WHERE vessel_mmsi = :tracked_mmsi
               OR vessel_imo = :tracked_imo
            """,
            {"tracked_mmsi": case["tracked_mmsi"], "tracked_imo": case["tracked_imo"]},
        ),
        (
            """
            SELECT observed_at AS ts, 'port_event' AS kind, source,
                   CONCAT(port_name, ' ', COALESCE(terminal, ''), ' ', event_type) AS summary
            FROM port_event
            WHERE vessel_mmsi = :tracked_mmsi
               OR vessel_imo = :tracked_imo
               OR vessel_name = (SELECT title FROM tracking_case WHERE case_id = :case_id)
            """,
            {"tracked_mmsi": case["tracked_mmsi"], "tracked_imo": case["tracked_imo"], "case_id": case_id},
        ),
        (
            """
            SELECT observed_at AS ts, 'claim' AS kind, source,
                   CONCAT(claim_type, ' ', confidence) AS summary
            FROM claim
            WHERE subject_ref = :case_id
            """,
            {"case_id": case_id},
        ),
    ]

    timeline: list[dict[str, Any]] = []
    with connect(engine=engine) as connection:
        for sql, params in queries:
            result = connection.execute(text(sql), params)
            timeline.extend([dict(row) for row in result.mappings()])
    return sorted(timeline, key=lambda row: row["ts"])


def find_raw_record_id_by_hash(source: str, payload_hash: str, *, connection: Connection) -> int | None:
    result = connection.execute(
        text(
            """
            SELECT id
            FROM ais_raw
            WHERE source = :source AND payload_hash = :payload_hash
            ORDER BY id DESC
            LIMIT 1
            """
        ),
        {"source": source, "payload_hash": payload_hash},
    )
    value = result.scalar_one_or_none()
    return int(value) if value is not None else None


def get_latest_schedule_vessels(source: str, *, engine: Engine | None = None) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                """
                SELECT DISTINCT ON (UPPER(COALESCE(metadata->>'vessel_name', '')))
                    source,
                    observed_at,
                    service_code,
                    destination_text,
                    eta,
                    status,
                    metadata->>'vessel_name' AS vessel_name,
                    metadata
                FROM voyage_signal
                WHERE source = :source
                  AND raw_id IS NOT NULL
                  AND COALESCE(metadata->>'vessel_name', '') <> ''
                ORDER BY UPPER(COALESCE(metadata->>'vessel_name', '')), observed_at DESC
                """
            ),
            {"source": source},
        )
        return [dict(row) for row in result.mappings()]


def get_watcher_statuses(*, engine: Engine | None = None) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                """
                SELECT
                    source,
                    round_number,
                    refresh_schedule,
                    total_scheduled_vessels,
                    known_identity_targets,
                    matched_live_positions,
                    capture_inspected_messages,
                    capture_errors,
                    updated_at
                FROM watcher_status
                ORDER BY source
                """
            )
        )
        return [dict(row) for row in result.mappings()]


def _orbcomm_refresh_column(mode: str) -> str:
    if mode == "history":
        return "last_history_refresh_at"
    if mode == "live":
        return "last_live_refresh_at"
    raise ValueError("mode must be 'history' or 'live'")


def sync_orbcomm_refresh_queue(
    source: str,
    entries: list[dict[str, Any]],
    *,
    connection: Connection,
) -> None:
    normalized_entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        vessel_key = str(entry.get("vessel_key") or "").strip()
        if not vessel_key or vessel_key in seen:
            continue
        seen.add(vessel_key)
        normalized_entries.append(
            {
                "source": source,
                "vessel_key": vessel_key,
                "vessel_name": _normalize_name(entry.get("vessel_name")),
                "vessel_mmsi": str(entry.get("vessel_mmsi") or "").strip() or None,
                "vessel_imo": str(entry.get("vessel_imo") or "").strip() or None,
                "priority_rank": int(entry.get("priority_rank") or 0),
                "matched": bool(entry.get("matched")),
                "location_mode": str(entry.get("location_mode") or "").strip() or None,
                "last_position_observed_at": entry.get("last_position_observed_at"),
            }
        )

    for payload in normalized_entries:
        connection.execute(
            text(
                """
                INSERT INTO orbcomm_refresh_queue (
                    source,
                    vessel_key,
                    vessel_name,
                    vessel_mmsi,
                    vessel_imo,
                    priority_rank,
                    matched,
                    location_mode,
                    last_position_observed_at
                ) VALUES (
                    :source,
                    :vessel_key,
                    :vessel_name,
                    :vessel_mmsi,
                    :vessel_imo,
                    :priority_rank,
                    :matched,
                    :location_mode,
                    :last_position_observed_at
                )
                ON CONFLICT (source, vessel_key) DO UPDATE SET
                    vessel_name = EXCLUDED.vessel_name,
                    vessel_mmsi = EXCLUDED.vessel_mmsi,
                    vessel_imo = EXCLUDED.vessel_imo,
                    priority_rank = EXCLUDED.priority_rank,
                    matched = EXCLUDED.matched,
                    location_mode = EXCLUDED.location_mode,
                    last_position_observed_at = EXCLUDED.last_position_observed_at,
                    updated_at = NOW()
                """
            ),
            payload,
        )

    if normalized_entries:
        params: dict[str, Any] = {"source": source}
        placeholders: list[str] = []
        for index, payload in enumerate(normalized_entries):
            key = f"vessel_key_{index}"
            params[key] = payload["vessel_key"]
            placeholders.append(f":{key}")
        connection.execute(
            text(
                f"""
                DELETE FROM orbcomm_refresh_queue
                WHERE source = :source
                  AND vessel_key NOT IN ({", ".join(placeholders)})
                """
            ),
            params,
        )
    else:
        connection.execute(
            text(
                """
                DELETE FROM orbcomm_refresh_queue
                WHERE source = :source
                """
            ),
            {"source": source},
        )


def list_orbcomm_refresh_queue(
    source: str,
    *,
    mode: str,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    refresh_column = _orbcomm_refresh_column(mode)
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT
                    source,
                    vessel_key,
                    vessel_name,
                    vessel_mmsi,
                    vessel_imo,
                    priority_rank,
                    matched,
                    location_mode,
                    last_position_observed_at,
                    last_history_refresh_at,
                    last_live_refresh_at,
                    last_history_success_at,
                    last_live_success_at,
                    last_error,
                    last_error_at,
                    error_count,
                    created_at,
                    updated_at
                FROM orbcomm_refresh_queue
                WHERE source = :source
                ORDER BY priority_rank DESC,
                    COALESCE({refresh_column}, TIMESTAMPTZ 'epoch') ASC,
                    updated_at ASC,
                    vessel_name ASC
                """
            ),
            {"source": source},
        )
        return [dict(row) for row in result.mappings()]


def mark_orbcomm_refresh_queue_batch(
    source: str,
    vessel_keys: list[str],
    *,
    mode: str,
    refreshed_at,
    success: bool,
    error: str | None = None,
    connection: Connection,
) -> None:
    if not vessel_keys:
        return
    refresh_column = _orbcomm_refresh_column(mode)
    success_column = "last_history_success_at" if mode == "history" else "last_live_success_at"
    params: dict[str, Any] = {
        "source": source,
        "refreshed_at": refreshed_at,
        "error": error,
    }
    placeholders: list[str] = []
    for index, vessel_key in enumerate(vessel_keys):
        key = f"vessel_key_{index}"
        params[key] = vessel_key
        placeholders.append(f":{key}")
    success_update = f"{success_column} = :refreshed_at," if success else ""
    connection.execute(
        text(
            f"""
            UPDATE orbcomm_refresh_queue
            SET {refresh_column} = :refreshed_at,
                {success_update}
                last_error = :error,
                last_error_at = CASE WHEN :error IS NULL THEN NULL ELSE :refreshed_at END,
                error_count = CASE WHEN :error IS NULL THEN 0 ELSE error_count + 1 END,
                updated_at = NOW()
            WHERE source = :source
              AND vessel_key IN ({", ".join(placeholders)})
            """
        ),
        params,
    )


def get_orbcomm_refresh_queue_summary(
    source: str,
    *,
    engine: Engine | None = None,
) -> dict[str, Any]:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_vessels,
                    COUNT(*) FILTER (
                        WHERE NOT (matched IS TRUE AND COALESCE(location_mode, '') = 'live')
                    ) AS unresolved_vessels,
                    COUNT(*) FILTER (
                        WHERE matched IS TRUE AND COALESCE(location_mode, '') = 'live'
                    ) AS live_vessels,
                    MAX(updated_at) AS updated_at
                FROM orbcomm_refresh_queue
                WHERE source = :source
                """
            ),
            {"source": source},
        ).mappings().one()
        return dict(result)


def get_latest_port_event_for_vessel(
    *,
    vessel_mmsi: str | None = None,
    vessel_imo: str | None = None,
    vessel_name: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any] | None:
    engine = engine or build_engine()
    conditions: list[str] = []
    params: dict[str, Any] = {}
    if vessel_mmsi:
        conditions.append("vessel_mmsi = :vessel_mmsi")
        params["vessel_mmsi"] = vessel_mmsi
    if vessel_imo:
        conditions.append("vessel_imo = :vessel_imo")
        params["vessel_imo"] = vessel_imo
    if vessel_name:
        conditions.append("UPPER(COALESCE(vessel_name, '')) = :vessel_name")
        params["vessel_name"] = str(vessel_name).upper()
    if not conditions:
        return None

    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT source, observed_at, vessel_imo, vessel_mmsi, vessel_name, port_name, terminal, event_type, eta, metadata
                FROM port_event
                WHERE {" OR ".join(conditions)}
                ORDER BY observed_at DESC
                LIMIT 1
                """
            ),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None


def get_port_event_history_for_vessel(
    *,
    vessel_mmsi: str | None = None,
    vessel_imo: str | None = None,
    vessel_name: str | None = None,
    limit: int = 100,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    conditions: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if vessel_mmsi:
        conditions.append("vessel_mmsi = :vessel_mmsi")
        params["vessel_mmsi"] = vessel_mmsi
    if vessel_imo:
        conditions.append("vessel_imo = :vessel_imo")
        params["vessel_imo"] = vessel_imo
    if vessel_name:
        conditions.append("UPPER(COALESCE(vessel_name, '')) = :vessel_name")
        params["vessel_name"] = str(vessel_name).upper()
    if not conditions:
        return []

    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT source, observed_at, vessel_imo, vessel_mmsi, vessel_name, port_name, terminal, event_type, eta, metadata
                FROM port_event
                WHERE {" OR ".join(conditions)}
                ORDER BY observed_at ASC
                LIMIT :limit
                """
            ),
            params,
        )
        return [dict(row) for row in result.mappings()]


def get_latest_gfw_gap_event_for_vessel(
    *,
    vessel_mmsi: str | None = None,
    vessel_imo: str | None = None,
    vessel_name: str | None = None,
    gfw_vessel_id: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any] | None:
    engine = engine or build_engine()
    conditions: list[str] = []
    params: dict[str, Any] = {}
    if vessel_mmsi:
        conditions.append("details->>'vessel_mmsi' = :vessel_mmsi")
        params["vessel_mmsi"] = vessel_mmsi
    if vessel_imo:
        conditions.append("details->>'vessel_imo' = :vessel_imo")
        params["vessel_imo"] = vessel_imo
    if gfw_vessel_id:
        conditions.append("details->>'gfw_vessel_id' = :gfw_vessel_id")
        params["gfw_vessel_id"] = gfw_vessel_id
    if vessel_name:
        conditions.append("UPPER(COALESCE(details->>'vessel_name', '')) = :vessel_name")
        params["vessel_name"] = str(vessel_name).upper()
    if not conditions:
        return None

    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT claim_type, subject_type, subject_ref, confidence, source, observed_at, details
                FROM claim
                WHERE source = 'global_fishing_watch'
                  AND claim_type = 'went_dark'
                  AND ({' OR '.join(conditions)})
                ORDER BY observed_at DESC
                LIMIT 1
                """
            ),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None


def get_recent_positions_for_vessel(
    *,
    vessel_mmsi: str | None = None,
    vessel_imo: str | None = None,
    vessel_name: str | None = None,
    limit: int = 12,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    conditions: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if vessel_mmsi:
        conditions.append("vessel_mmsi = :vessel_mmsi")
        params["vessel_mmsi"] = vessel_mmsi
    if vessel_imo:
        conditions.append("vessel_imo = :vessel_imo")
        params["vessel_imo"] = vessel_imo
    if vessel_name:
        conditions.append("UPPER(COALESCE(vessel_name, '')) = :vessel_name")
        params["vessel_name"] = str(vessel_name).upper()
    if not conditions:
        return []

    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT observed_at, latitude, longitude, speed_knots, course_degrees, heading_degrees, nav_status
                FROM ais_position
                WHERE raw_id IS NOT NULL
                  AND ({ " OR ".join(conditions) })
                ORDER BY observed_at DESC
                LIMIT :limit
                """
            ),
            params,
        )
        rows = [dict(row) for row in result.mappings()]
        return list(reversed(rows))


def get_vessel_track(
    *,
    vessel_mmsi: str | None = None,
    vessel_imo: str | None = None,
    vessel_name: str | None = None,
    hours_back: int = 168,
    limit: int = 2000,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    """Return a dense chronological track for a vessel, up to *limit* points."""
    engine = engine or build_engine()
    conditions: list[str] = []
    params: dict[str, Any] = {"limit": limit, "hours_back": hours_back}
    if vessel_mmsi:
        conditions.append("vessel_mmsi = :vessel_mmsi")
        params["vessel_mmsi"] = vessel_mmsi
    if vessel_imo:
        conditions.append("vessel_imo = :vessel_imo")
        params["vessel_imo"] = vessel_imo
    if vessel_name:
        conditions.append("UPPER(COALESCE(vessel_name, '')) = :vessel_name")
        params["vessel_name"] = str(vessel_name).upper()
    if not conditions:
        return []

    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT observed_at, latitude, longitude,
                       speed_knots, course_degrees, heading_degrees, nav_status, source
                FROM ais_position
                WHERE ({ " OR ".join(conditions) })
                  AND observed_at >= NOW() - make_interval(hours => :hours_back)
                ORDER BY observed_at ASC
                LIMIT :limit
                """
            ),
            params,
        )
        return [dict(row) for row in result.mappings()]


def get_latest_ais_candidates_for_vessel_name(
    vessel_name: str,
    *,
    observed_after,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                """
                SELECT DISTINCT ON (COALESCE(p.vessel_mmsi, p.vessel_name))
                    p.source,
                    p.vessel_mmsi,
                    COALESCE(p.vessel_imo, vi.imo) AS vessel_imo,
                    p.vessel_name,
                    p.observed_at AS position_observed_at,
                    p.latitude,
                    p.longitude,
                    p.speed_knots,
                    p.course_degrees,
                    p.heading_degrees,
                    p.nav_status,
                    COALESCE(vs.destination_text, p.destination_text) AS destination_text,
                    vs.eta AS destination_eta,
                    vi.callsign,
                    vi.flag,
                    vi.operator,
                    vi.vessel_type,
                    vi.metadata AS identity_metadata,
                    vi.source AS identity_source
                FROM ais_position p
                LEFT JOIN LATERAL (
                    SELECT destination_text, eta
                    FROM voyage_signal
                    WHERE source IN ('aisstream', 'orbcomm', 'nmea_tcp', 'local_ais')
                      AND raw_id IS NOT NULL
                      AND (
                        vessel_mmsi = p.vessel_mmsi
                        OR (p.vessel_imo IS NOT NULL AND vessel_imo = p.vessel_imo)
                      )
                    ORDER BY observed_at DESC
                    LIMIT 1
                ) vs ON TRUE
                LEFT JOIN LATERAL (
                    SELECT imo, callsign, flag, operator, vessel_type, metadata, source
                    FROM vessel_identity
                    WHERE (p.vessel_mmsi IS NOT NULL AND mmsi = p.vessel_mmsi)
                       OR UPPER(COALESCE(name, '')) = :normalized_name
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT 1
                ) vi ON TRUE
                WHERE UPPER(COALESCE(p.vessel_name, '')) = :normalized_name
                  AND p.raw_id IS NOT NULL
                  AND p.observed_at >= :observed_after
                ORDER BY COALESCE(p.vessel_mmsi, p.vessel_name),
                  CASE COALESCE(p.source, '')
                    WHEN 'nmea_tcp' THEN 0
                    WHEN 'local_ais' THEN 1
                    WHEN 'orbcomm' THEN 2
                    WHEN 'aisstream' THEN 3
                    ELSE 4
                  END,
                  p.observed_at DESC
                """
            ),
            {
                "normalized_name": vessel_name,
                "observed_after": observed_after,
            },
        )
        return [dict(row) for row in result.mappings()]


def get_latest_ais_candidates_for_identity(
    *,
    known_mmsi: list[str] | None = None,
    known_imo: str | None = None,
    observed_after,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    conditions: list[str] = []
    params: dict[str, Any] = {"observed_after": observed_after}
    if known_imo:
        conditions.append("(p.vessel_imo IS NOT NULL AND p.vessel_imo = :known_imo)")
        params["known_imo"] = known_imo
    for index, mmsi in enumerate(known_mmsi or []):
        key = f"known_mmsi_{index}"
        conditions.append(f"(p.vessel_mmsi IS NOT NULL AND p.vessel_mmsi = :{key})")
        params[key] = str(mmsi)
    if not conditions:
        return []

    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                f"""
                SELECT DISTINCT ON (COALESCE(p.vessel_mmsi, p.vessel_name))
                    p.source,
                    p.vessel_mmsi,
                    COALESCE(p.vessel_imo, vi.imo) AS vessel_imo,
                    p.vessel_name,
                    p.observed_at AS position_observed_at,
                    p.latitude,
                    p.longitude,
                    p.speed_knots,
                    p.course_degrees,
                    p.heading_degrees,
                    p.nav_status,
                    COALESCE(vs.destination_text, p.destination_text) AS destination_text,
                    vs.eta AS destination_eta,
                    vi.callsign,
                    vi.flag,
                    vi.operator,
                    vi.vessel_type,
                    vi.metadata AS identity_metadata,
                    vi.source AS identity_source
                FROM ais_position p
                LEFT JOIN LATERAL (
                    SELECT destination_text, eta
                    FROM voyage_signal
                    WHERE source IN ('aisstream', 'orbcomm', 'nmea_tcp', 'local_ais')
                      AND raw_id IS NOT NULL
                      AND (
                        vessel_mmsi = p.vessel_mmsi
                        OR (p.vessel_imo IS NOT NULL AND vessel_imo = p.vessel_imo)
                      )
                    ORDER BY observed_at DESC
                    LIMIT 1
                ) vs ON TRUE
                LEFT JOIN LATERAL (
                    SELECT imo, callsign, flag, operator, vessel_type, metadata, source
                    FROM vessel_identity
                    WHERE (p.vessel_mmsi IS NOT NULL AND mmsi = p.vessel_mmsi)
                       OR (p.vessel_imo IS NOT NULL AND imo = p.vessel_imo)
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT 1
                ) vi ON TRUE
                WHERE ({' OR '.join(conditions)})
                  AND p.raw_id IS NOT NULL
                  AND p.observed_at >= :observed_after
                ORDER BY COALESCE(p.vessel_mmsi, p.vessel_name),
                  CASE COALESCE(p.source, '')
                    WHEN 'nmea_tcp' THEN 0
                    WHEN 'local_ais' THEN 1
                    WHEN 'orbcomm' THEN 2
                    WHEN 'aisstream' THEN 3
                    ELSE 4
                  END,
                  p.observed_at DESC
                """
            ),
            params,
        )
        return [dict(row) for row in result.mappings()]


def count_recent_live_positions(*, observed_after, engine: Engine | None = None) -> int:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM ais_position
                WHERE raw_id IS NOT NULL
                  AND observed_at >= :observed_after
                """
            ),
            {"observed_after": observed_after},
        )
        return int(result.scalar_one())


def list_real_vessel_identities(*, engine: Engine | None = None) -> list[dict[str, Any]]:
    engine = engine or build_engine()
    with connect(engine=engine) as connection:
        result = connection.execute(
            text(
                """
                SELECT
                    imo,
                    mmsi,
                    callsign,
                    name,
                    aliases,
                    flag,
                    operator,
                    vessel_type,
                    metadata,
                    source,
                    confidence,
                    updated_at
                FROM vessel_identity
                WHERE source <> 'demo_seed'
                  AND (mmsi IS NOT NULL OR imo IS NOT NULL)
                ORDER BY updated_at DESC, created_at DESC
                """
            )
        )
        return [dict(row) for row in result.mappings()]
