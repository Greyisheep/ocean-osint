from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from ocean_osint.application.services import ingest
from ocean_osint.infrastructure.sources import gfw


def test_normalize_vessel_entry_collects_known_mmsi_from_nested_payload() -> None:
    normalized = gfw.normalize_vessel_entry(
        {
            "vesselId": "gfw-vessel-123",
            "shipName": "Great Abidjan",
            "imo": "9935040",
            "selfReportedInfo": {"mmsi": ["357123000", "636018145"]},
            "registry": {"callsign": "3EMN8", "flag": "Panama"},
        },
        received_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
        query="Great Abidjan",
    )

    vessel = normalized["vessel"]
    assert vessel.name == "GREAT ABIDJAN"
    assert vessel.imo == "9935040"
    assert vessel.mmsi == "357123000"
    assert vessel.metadata["gfw_vessel_id"] == "gfw-vessel-123"
    assert vessel.metadata["known_mmsi"] == ["357123000", "636018145"]


def test_normalize_port_visit_event_maps_gfw_payload_to_port_event() -> None:
    normalized = gfw.normalize_port_visit_event(
        {
            "id": "port-visit-1",
            "eventType": "PORT_VISIT",
            "start": "2026-03-20T08:00:00Z",
            "end": "2026-03-21T08:00:00Z",
            "port": {"name": "Lagos"},
            "terminal": "PTML",
        },
        vessel={
            "gfw_vessel_id": "gfw-vessel-123",
            "mmsi": "357123000",
            "imo": "9935040",
            "name": "GREAT ABIDJAN",
        },
        received_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
    )

    event = normalized["event"]
    assert event.source == "global_fishing_watch"
    assert event.vessel_name == "GREAT ABIDJAN"
    assert event.vessel_mmsi == "357123000"
    assert event.port_name == "Lagos"
    assert event.terminal == "PTML"
    assert event.metadata["gfw_vessel_id"] == "gfw-vessel-123"


def test_normalize_gap_event_promotes_searchable_details() -> None:
    normalized = gfw.normalize_gap_event(
        {
            "id": "gap-1",
            "eventType": "gap",
            "start": "2026-03-20T10:00:00Z",
            "end": "2026-03-20T18:00:00Z",
            "mmsi": "357123000",
        },
        received_at=datetime(2026, 3, 20, 12, 0, tzinfo=UTC),
    )

    claim = normalized["claim"]
    assert claim.subject_type == "vessel"
    assert claim.details["vessel_mmsi"] == "357123000"
    assert claim.details["event_type"] == "gap"
    assert claim.details["start"] == "2026-03-20T10:00:00Z"


def test_ingest_gfw_identity_match_inserts_best_match(monkeypatch) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        ingest,
        "_fetch_gfw_entries",
        lambda path, settings, params=None, client=None: [
            {"vesselId": "noise-1", "shipName": "OTHER VESSEL", "imo": "1234567", "mmsi": "111111111"},
            {"vesselId": "gfw-vessel-123", "shipName": "GREAT ABIDJAN", "imo": "9935040", "mmsi": "357123000"},
        ],
    )
    monkeypatch.setattr(ingest, "_store_raw_record", lambda record, connection: (17, True))
    monkeypatch.setattr(
        ingest,
        "insert_vessel",
        lambda vessel, source, confidence, connection: captured.update(
            {"vessel": vessel, "source": source, "confidence": confidence}
        ),
    )
    monkeypatch.setattr(ingest, "upsert_source_health", lambda health, connection: None)

    result = ingest.ingest_gfw_identity_match(
        connection=object(),
        settings=SimpleNamespace(gfw_vessels_dataset="public-global-vessel-identity:latest"),
        vessel_name="Great Abidjan",
    )

    assert result["matched"] is True
    assert result["gfw_vessel_id"] == "gfw-vessel-123"
    assert captured["source"] == "global_fishing_watch"
    assert captured["vessel"].metadata["gfw_vessel_id"] == "gfw-vessel-123"
    assert captured["vessel"].mmsi == "357123000"


def test_ingest_gfw_port_visits_for_vessel_stores_new_events(monkeypatch) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        ingest,
        "_fetch_gfw_entries",
        lambda path, settings, params=None, client=None: [
            {
                "id": "port-visit-1",
                "eventType": "PORT_VISIT",
                "start": "2026-03-20T08:00:00Z",
                "end": "2026-03-21T08:00:00Z",
                "port": {"name": "Lagos"},
            }
        ],
    )
    monkeypatch.setattr(ingest, "_store_raw_record", lambda record, connection: (31, True))
    monkeypatch.setattr(
        ingest,
        "insert_port_event",
        lambda event, connection, raw_id=None: captured.update({"event": event, "raw_id": raw_id}),
    )
    monkeypatch.setattr(ingest, "upsert_source_health", lambda health, connection: None)

    result = ingest.ingest_gfw_port_visits_for_vessel(
        connection=object(),
        settings=SimpleNamespace(gfw_port_visits_dataset="public-global-port-visits-c2-events:latest"),
        vessel_id="gfw-vessel-123",
        vessel_name="Great Abidjan",
        imo="9935040",
    )

    assert result["events"] == 1
    assert captured["event"].port_name == "Lagos"
    assert captured["event"].vessel_imo == "9935040"
    assert captured["raw_id"] == 31
