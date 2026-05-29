from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ocean_osint.domain.models import Claim, ClaimType, SourceClass, SourceHealth, SourceStatus, TrackingCase, TrackedVoyage, Vessel
from ocean_osint.domain.services.alerts import detect_berthed, detect_lagos_bound
from ocean_osint.infrastructure.db.repository import (
    insert_claim,
    insert_port_event,
    insert_position,
    insert_risk_match,
    insert_vessel,
    insert_voyage_signal,
    upsert_source_health,
    upsert_tracked_service,
    upsert_tracked_voyage,
    upsert_tracking_case,
)
from ocean_osint.infrastructure.sources.aisstream import normalize_message
from ocean_osint.infrastructure.sources.grimaldi import build_health as build_grimaldi_health
from ocean_osint.infrastructure.sources.grimaldi import parse_public_context
from ocean_osint.infrastructure.sources.nigerian_ports import build_health as build_npa_health
from ocean_osint.infrastructure.sources.nigerian_ports import parse_shipping_position_page
from ocean_osint.infrastructure.sources.sanctions import load_official_sanctions_csv, match_vessel_against_records
from ocean_osint.settings import AppSettings, get_settings

DEMO_CASE_ID = "case-grimaldi-lagos-demo"


def _fixtures_root(settings: AppSettings) -> Path:
    return settings.project_root / "tests" / "fixtures"


def _load_text(settings: AppSettings, *parts: str) -> str:
    return (_fixtures_root(settings) / Path(*parts)).read_text(encoding="utf-8")


def _load_json(settings: AppSettings, *parts: str) -> dict[str, Any]:
    return json.loads(_load_text(settings, *parts))


def build_demo_bundle(settings: AppSettings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    observed_at = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)

    ais_data = normalize_message(_load_json(settings, "ais", "aisstream_position.json"), received_at=observed_at)
    grimaldi = parse_public_context(_load_text(settings, "sources", "grimaldi_context.html"), observed_at=observed_at)
    npa_events = parse_shipping_position_page(_load_text(settings, "sources", "nigerian_ports.html"), observed_at=observed_at)

    vessel = Vessel(imo="9935040", mmsi="357123000", name="GREAT ABIDJAN", operator="GRIMALDI", vessel_type="RORO")
    voyage = TrackedVoyage(
        reference="GRIMALDI-LAGOS-DEMO",
        service_code=grimaldi["service"].code,
        destination_port="Lagos",
        eta=datetime(2026, 3, 21, 0, 0, tzinfo=UTC),
        assigned_imo=vessel.imo,
        assigned_mmsi=vessel.mmsi,
    )
    tracking_case = TrackingCase(
        case_id=DEMO_CASE_ID,
        title=vessel.name or "GRIMALDI DEMO CASE",
        tracked_service_code=grimaldi["service"].code,
        tracked_voyage_reference=voyage.reference,
        tracked_imo=vessel.imo,
        tracked_mmsi=vessel.mmsi,
        notes="Demo corridor case seeded from local fixtures.",
    )

    records = load_official_sanctions_csv(_load_text(settings, "sanctions", "ofac_sample.csv"), list_name="OFAC_SDN")
    risk_matches = match_vessel_against_records(vessel, records)

    claims: list[Claim] = []
    for signal in grimaldi["signals"]:
        claim = detect_lagos_bound(signal, subject_ref=tracking_case.case_id)
        if claim:
            claims.append(claim)
    berthed_claim = detect_berthed(npa_events, subject_ref=tracking_case.case_id)
    if berthed_claim:
        claims.append(berthed_claim)
    for match in risk_matches:
        claims.append(
            Claim(
                claim_type=ClaimType.WATCHLIST_MATCH,
                subject_type="tracking_case",
                subject_ref=tracking_case.case_id,
                confidence=match.match_score,
                source=match.source,
                observed_at=observed_at,
                details=match.evidence,
            )
        )

    health = [
        build_grimaldi_health(last_success_at=observed_at, lagos_relevant=grimaldi["lagos_relevant"]),
        build_npa_health(last_success_at=observed_at, validated=False, parsed_events=len(npa_events)),
        SourceHealth(
            source="aisstream",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY,
            last_success_at=observed_at,
            stale_after_seconds=3600,
            parser_version="1",
        ),
        SourceHealth(
            source="official_sanctions",
            source_class=SourceClass.OPEN_DATA,
            source_status=SourceStatus.HEALTHY,
            last_success_at=observed_at,
            stale_after_seconds=60 * 60 * 24,
            parser_version="1",
        ),
    ]

    return {
        "service": grimaldi["service"],
        "voyage": voyage,
        "case": tracking_case,
        "vessel": vessel,
        "positions": ais_data["positions"],
        "signals": grimaldi["signals"],
        "port_events": npa_events,
        "risk_matches": risk_matches,
        "claims": claims,
        "health": health,
    }


def seed_demo_case(*, connection, settings: AppSettings | None = None) -> str:
    bundle = build_demo_bundle(settings=settings)
    upsert_tracked_service(bundle["service"], connection=connection)
    upsert_tracked_voyage(bundle["voyage"], connection=connection)
    upsert_tracking_case(bundle["case"], connection=connection)
    insert_vessel(bundle["vessel"], source="demo_seed", confidence=1.0, connection=connection)
    for report in bundle["positions"]:
        insert_position(report, connection=connection)
    for signal in bundle["signals"]:
        insert_voyage_signal(signal, connection=connection)
    for event in bundle["port_events"]:
        insert_port_event(event, connection=connection)
    for match in bundle["risk_matches"]:
        insert_risk_match(match, connection=connection)
    for claim in bundle["claims"]:
        insert_claim(claim, connection=connection)
    for health in bundle["health"]:
        upsert_source_health(health, connection=connection)
    return bundle["case"].case_id
