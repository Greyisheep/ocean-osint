from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ocean_osint.application.services import live_tracking


class _DummyBegin:
    def __enter__(self):
        return object()

    def __exit__(self, exc_type, exc, tb):
        return False


class _DummyEngine:
    def begin(self):
        return _DummyBegin()


def _patch_optional_enrichment(monkeypatch) -> None:
    monkeypatch.setattr(live_tracking, "get_latest_port_event_for_vessel", lambda **kwargs: None)
    monkeypatch.setattr(live_tracking, "get_latest_gfw_gap_event_for_vessel", lambda **kwargs: None)
    monkeypatch.setattr(live_tracking, "get_recent_positions_for_vessel", lambda **kwargs: [])
    monkeypatch.setattr(live_tracking, "build_vessel_history_track", lambda **kwargs: [])
    monkeypatch.setattr(live_tracking, "list_real_vessel_identities", lambda engine=None: [])
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_identity",
        lambda known_mmsi=None, known_imo=None, observed_after=None, engine=None: [],
    )


def test_live_carrier_positions_resolves_exact_match(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "GRIMALDI_WEST_AFRICA",
                "vessel_name": "GREAT ABIDJAN",
                "destination_text": "LAGOS / PTML",
                "eta": datetime(2026, 3, 21, 0, 0, tzinfo=UTC),
                "observed_at": now,
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [
            {
                "source": "aisstream",
                "vessel_mmsi": "357123000",
                "vessel_imo": "9935040",
                "vessel_name": vessel_name,
                "position_observed_at": now,
                "latitude": 5.25,
                "longitude": 3.85,
                "speed_knots": 14.2,
                "course_degrees": 92.5,
                "heading_degrees": 91.0,
                "nav_status": "0",
                "destination_text": "LAGOS",
                "destination_eta": None,
                "operator": "GRIMALDI",
                "vessel_type": "RORO",
            }
        ],
    )

    items = live_tracking.live_carrier_positions("grimaldi", now=now)

    assert len(items) == 1
    item = items[0]
    assert item["matched"] is True
    assert item["vessel_mmsi"] == "357123000"
    assert item["latitude"] == 5.25
    assert item["match_confidence"] >= 0.9
    assert "exact vessel name match" in item["match_rationale"]


def test_live_carrier_positions_reports_unresolved_when_no_candidate(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "SALLAUM_US_WEST_AFRICA",
                "vessel_name": "SILVER GLORY",
                "destination_text": "LAGOS",
                "eta": datetime(2026, 3, 22, 0, 0, tzinfo=UTC),
                "observed_at": now,
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [],
    )

    items = live_tracking.live_carrier_positions("sallaum", now=now)

    assert len(items) == 1
    item = items[0]
    assert item["matched"] is False
    assert item["vessel_mmsi"] is None
    assert item["match_confidence"] == 0.0


def test_live_carrier_positions_treats_grande_and_great_as_same_vessel(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "GRIMALDI_WEST_AFRICA",
                "vessel_name": "GRANDE ABIDJAN",
                "destination_text": "LAGOS / PTML",
                "eta": None,
                "observed_at": now,
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [
            {
                "source": "aisstream",
                "vessel_mmsi": "357123000",
                "vessel_imo": "9935040",
                "vessel_name": "GREAT ABIDJAN",
                "position_observed_at": now,
                "latitude": 5.25,
                "longitude": 3.85,
                "speed_knots": 14.2,
                "course_degrees": 92.5,
                "heading_degrees": 91.0,
                "nav_status": "0",
                "destination_text": "LAGOS",
                "destination_eta": None,
                "operator": "GRIMALDI",
                "vessel_type": "RORO",
            }
        ],
    )

    items = live_tracking.live_carrier_positions("grimaldi", now=now)

    assert len(items) == 1
    assert items[0]["matched"] is True
    assert items[0]["match_confidence"] >= 0.9


def test_live_carrier_positions_queries_grande_and_great_variants(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    seen_query_names: list[str] = []
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "GRIMALDI_WEST_AFRICA",
                "vessel_name": "GRANDE COTONOU",
                "destination_text": "LAGOS / PTML",
                "eta": None,
                "observed_at": now,
            }
        ],
    )

    def _fake_candidates(vessel_name, observed_after, engine=None):
        seen_query_names.append(vessel_name)
        if vessel_name == "GREAT COTONOU":
            return [
                {
                    "source": "aisstream",
                    "vessel_mmsi": "247341500",
                    "vessel_imo": "9190154",
                    "vessel_name": "GREAT COTONOU",
                    "position_observed_at": now,
                    "latitude": 39.24,
                    "longitude": -76.52,
                    "speed_knots": 0.0,
                    "course_degrees": 0.0,
                    "heading_degrees": 0.0,
                    "nav_status": "5",
                    "destination_text": "LAGOS",
                    "destination_eta": None,
                    "operator": "GRIMALDI",
                    "vessel_type": "RORO",
                }
            ]
        return []

    monkeypatch.setattr(live_tracking, "get_latest_ais_candidates_for_vessel_name", _fake_candidates)

    items = live_tracking.live_carrier_positions("grimaldi", now=now)

    assert items[0]["matched"] is True
    assert "GRANDE COTONOU" in seen_query_names
    assert "GREAT COTONOU" in seen_query_names


def test_live_carrier_positions_enriches_nearest_port_and_derived_lagos_eta(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "GRIMALDI_WEST_AFRICA",
                "vessel_name": "GREAT LAGOS",
                "destination_text": "LAGOS / PTML",
                "eta": None,
                "observed_at": now,
                "metadata": {},
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [
            {
                "source": "aisstream",
                "vessel_mmsi": "111111111",
                "vessel_imo": "9999999",
                "vessel_name": vessel_name,
                "position_observed_at": now,
                "latitude": 5.25,
                "longitude": 3.85,
                "speed_knots": 12.0,
                "course_degrees": 88.0,
                "heading_degrees": 87.0,
                "nav_status": "0",
                "destination_text": "LAGOS",
                "destination_eta": None,
                "operator": "GRIMALDI",
                "vessel_type": "RORO",
            }
        ],
    )

    item = live_tracking.live_carrier_positions("grimaldi", now=now)[0]

    assert item["location_mode"] == "live"
    assert item["nearest_port"]["name"] == "Lagos"
    assert item["eta_to_lagos"]["provenance"] == "derived"
    assert item["eta_to_lagos"]["eta"] is not None


def test_live_carrier_positions_uses_estimated_marker_when_only_schedule_eta_exists(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "SALLAUM_US_WEST_AFRICA",
                "vessel_name": "SILVER GLORY",
                "destination_text": "Lagos",
                "eta": None,
                "observed_at": now,
                "metadata": {
                    "destination_etas": {"Lagos": "2026-03-23T00:00:00+00:00"},
                    "loading_ports": ["Baltimore (Dundalk)"],
                },
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [],
    )

    item = live_tracking.live_carrier_positions("sallaum", now=now)[0]

    assert item["matched"] is False
    assert item["location_mode"] == "estimated"
    assert item["position"]["latitude"] == 6.4310
    assert item["eta_to_lagos"]["provenance"] == "source"


def test_live_carrier_positions_flags_slowdown_away_from_port(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "GRIMALDI_WEST_AFRICA",
                "vessel_name": "GREAT TEMA",
                "destination_text": "LAGOS",
                "eta": None,
                "observed_at": now,
                "metadata": {},
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [
            {
                "source": "aisstream",
                "vessel_mmsi": "222222222",
                "vessel_imo": "8888888",
                "vessel_name": vessel_name,
                "position_observed_at": now,
                "latitude": 2.0,
                "longitude": -10.0,
                "speed_knots": 0.4,
                "course_degrees": 180.0,
                "heading_degrees": 180.0,
                "nav_status": "0",
                "destination_text": "LAGOS",
                "destination_eta": None,
                "operator": "GRIMALDI",
                "vessel_type": "RORO",
            }
        ],
    )

    item = live_tracking.live_carrier_positions("grimaldi", now=now)[0]

    assert any(anomaly["code"] == "slowdown" for anomaly in item["anomalies"])


def test_live_carrier_positions_surfaces_gfw_gap_event_for_stale_ais(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "GRIMALDI_WEST_AFRICA",
                "vessel_name": "GREAT ABIDJAN",
                "destination_text": "LAGOS",
                "eta": None,
                "observed_at": now,
                "metadata": {},
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [
            {
                "source": "aisstream",
                "vessel_mmsi": "357123000",
                "vessel_imo": "9935040",
                "vessel_name": vessel_name,
                "position_observed_at": now - timedelta(hours=30),
                "latitude": 1.5,
                "longitude": -8.2,
                "speed_knots": 12.0,
                "course_degrees": 95.0,
                "heading_degrees": 95.0,
                "nav_status": "0",
                "destination_text": "LAGOS",
                "destination_eta": None,
                "operator": "GRIMALDI",
                "vessel_type": "RORO",
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_gfw_gap_event_for_vessel",
        lambda **kwargs: {
            "observed_at": now - timedelta(hours=20),
            "details": {
                "start": "2026-03-19T20:00:00Z",
                "end": "2026-03-20T04:00:00Z",
                "event_type": "gap",
                "gfw_vessel_id": "gfw-vessel-123",
            },
        },
    )

    item = live_tracking.live_carrier_positions("grimaldi", now=now)[0]

    assert any(anomaly["code"] == "gap_event" for anomaly in item["anomalies"])
    assert not any(anomaly["code"] == "stale_position" for anomaly in item["anomalies"])
    assert item["latest_gfw_gap_event"]["gfw_vessel_id"] == "gfw-vessel-123"


def test_live_carrier_positions_cross_references_curated_identity_without_live_match(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "SALLAUM_US_WEST_AFRICA",
                "vessel_name": "OCEAN EXPLORER",
                "destination_text": "Lagos",
                "eta": None,
                "observed_at": now,
                "metadata": {"destination_etas": {"Lagos": "2026-04-02T00:00:00+00:00"}},
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "list_real_vessel_identities",
        lambda engine=None: [
            {
                "imo": "9987809",
                "mmsi": "352003782",
                "callsign": None,
                "name": "OCEAN EXPLORER",
                "aliases": [],
                "flag": "PANAMA",
                "operator": "SALLAUM LINES",
                "vessel_type": "PCTC (LNG)",
                "metadata": {"known_mmsi": ["352003782"], "built_year": 2026},
                "source": "analyst_reference",
                "confidence": 0.99,
                "updated_at": now,
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_identity",
        lambda known_mmsi=None, known_imo=None, observed_after=None, engine=None: [],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [],
    )

    item = live_tracking.live_carrier_positions("sallaum", now=now)[0]

    assert item["matched"] is False
    assert item["registry_identity_matched"] is True
    assert item["vessel_imo"] == "9987809"
    assert item["vessel_mmsi"] == "352003782"
    assert item["flag"] == "PANAMA"
    assert item["location_mode"] == "estimated"


def test_live_carrier_positions_can_match_by_curated_alternate_mmsi(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
    _patch_optional_enrichment(monkeypatch)

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {
                "source": source,
                "service_code": "SALLAUM_US_WEST_AFRICA",
                "vessel_name": "GLOVIS SOLOMON",
                "destination_text": "Lagos",
                "eta": None,
                "observed_at": now,
                "metadata": {},
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "list_real_vessel_identities",
        lambda engine=None: [
            {
                "imo": "9445409",
                "mmsi": "441310000",
                "callsign": "D7GS",
                "name": "GLOVIS SOLOMON",
                "aliases": [],
                "flag": "SOUTH KOREA",
                "operator": "HYUNDAI GLOVIS",
                "vessel_type": "VEHICLES CARRIER",
                "metadata": {"known_mmsi": ["441310000", "538005856"], "alternate_mmsi": ["538005856"]},
                "source": "analyst_reference",
                "confidence": 0.99,
                "updated_at": now,
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_identity",
        lambda known_mmsi=None, known_imo=None, observed_after=None, engine=None: [
            {
                "source": "aisstream",
                "vessel_mmsi": "538005856",
                "vessel_imo": "9445409",
                "vessel_name": "HYUNDAI SOLOMON",
                "position_observed_at": now,
                "latitude": 5.1,
                "longitude": 3.2,
                "speed_knots": 15.0,
                "course_degrees": 95.0,
                "heading_degrees": 93.0,
                "nav_status": "0",
                "destination_text": "LAGOS",
                "destination_eta": None,
                "callsign": "V7HP9",
                "flag": "MARSHALL ISLANDS",
                "operator": "HYUNDAI GLOVIS",
                "vessel_type": "VEHICLES CARRIER",
                "identity_metadata": {"known_mmsi": ["441310000", "538005856"]},
                "identity_source": "analyst_reference",
            }
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_ais_candidates_for_vessel_name",
        lambda vessel_name, observed_after, engine=None: [],
    )

    item = live_tracking.live_carrier_positions("sallaum", now=now)[0]

    assert item["matched"] is True
    assert item["vessel_imo"] == "9445409"
    assert item["vessel_mmsi"] == "538005856"
    assert item["callsign"] == "V7HP9"
    assert item["match_confidence"] >= 0.8


def test_refresh_live_carrier_positions_ingests_matched_messages(monkeypatch) -> None:
    engine = _DummyEngine()
    captured: dict[str, object] = {}

    monkeypatch.setattr(
        live_tracking,
        "_ingest_schedule_source",
        lambda source, connection, settings: {"source": source, "voyages": 2, "raw_id": 10},
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {"source": source, "vessel_name": "SILVER GLORY", "destination_text": "LAGOS", "eta": None, "observed_at": None},
            {"source": source, "vessel_name": "SILVER MOON", "destination_text": "LAGOS", "eta": None, "observed_at": None},
        ],
    )
    monkeypatch.setattr(live_tracking, "list_real_vessel_identities", lambda engine=None: [])

    async def _fake_targeted_capture(source, *, schedule_rows, known_targets, settings=None, timeout_seconds=90):
        assert source == "sallaum"
        assert known_targets == {}
        return {
            "source": source,
            "target_vessels": [],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": [],
            "inspected_messages": 0,
            "matched_messages": [],
        }

    async def _fake_capture(source, *, schedule_rows, settings=None, max_messages=5000, timeout_seconds=180):
        assert source == "sallaum"
        assert len(schedule_rows) == 2
        return {
            "source": source,
            "target_vessels": ["SILVER GLORY", "SILVER MOON"],
            "matched_schedule_vessels": ["SILVER GLORY"],
            "unmatched_schedule_vessels": ["SILVER MOON"],
            "inspected_messages": 12,
            "matched_messages": [{"MetaData": {"ShipName": "SILVER GLORY"}}],
        }

    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_known_mmsi", _fake_targeted_capture)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_schedule", _fake_capture)
    monkeypatch.setattr(live_tracking, "orbcomm_enabled", lambda settings: False)

    def _fake_ingest_aisstream(*, connection, settings=None, messages=None, message_count=1, ship_mmsi=None):
        captured["messages"] = messages
        return {"source": "aisstream", "messages": len(messages or []), "positions": 1, "voyage_signals": 1, "raw_ids": [55]}

    monkeypatch.setattr(live_tracking, "ingest_aisstream", _fake_ingest_aisstream)
    monkeypatch.setattr(
        live_tracking,
        "live_carrier_positions",
        lambda source, engine=None, ais_lookback_hours=72, now=None: [
            {"schedule_vessel_name": "SILVER GLORY", "matched": True, "vessel_mmsi": "123", "vessel_imo": None, "ais_vessel_name": "SILVER GLORY", "operator": None, "match_confidence": 0.9}
        ],
    )
    learned: list[dict[str, object]] = []
    monkeypatch.setattr(live_tracking, "insert_vessel", lambda vessel, source, confidence, connection: learned.append({"vessel": vessel, "source": source}))

    result = live_tracking.refresh_live_carrier_positions("sallaum", engine=engine)

    assert result["schedule_ingest"]["voyages"] == 2
    assert result["known_identity_targets"] == []
    assert result["capture"]["matched_schedule_vessels"] == ["SILVER GLORY"]
    assert result["capture"]["unmatched_schedule_vessels"] == ["SILVER MOON"]
    assert result["ais_ingest"]["messages"] == 1
    assert captured["messages"] == [{"MetaData": {"ShipName": "SILVER GLORY"}}]
    assert result["registry_updates"] == 1
    assert learned[0]["source"] == "carrier_registry"
    assert result["items"][0]["matched"] is True


def test_refresh_live_carrier_positions_uses_gfw_identities_before_targeted_capture(monkeypatch) -> None:
    engine = _DummyEngine()
    known_target_calls = iter(
        [
            {},
            {
                "SILVER GLORY": {
                    "mmsi": "352003782",
                    "imo": "9987809",
                    "metadata": {"gfw_vessel_id": "gfw-vessel-1", "known_mmsi": ["352003782"]},
                }
            },
        ]
    )

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {"source": source, "vessel_name": "SILVER GLORY", "destination_text": "LAGOS", "eta": None, "observed_at": None}
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "_known_identity_targets",
        lambda schedule_rows, engine=None: next(known_target_calls),
    )
    monkeypatch.setattr(
        live_tracking,
        "_enrich_schedule_rows_with_gfw",
        lambda schedule_rows, connection, settings, existing_targets: {
            "enabled": True,
            "resolved": 1,
            "port_events": 2,
            "gap_events": 1,
            "errors": [],
        },
    )

    async def _fake_targeted_capture(source, *, schedule_rows, known_targets, settings=None, timeout_seconds=90):
        assert source == "sallaum"
        assert list(known_targets) == ["SILVER GLORY"]
        assert known_targets["SILVER GLORY"]["mmsi"] == "352003782"
        return {
            "source": source,
            "target_vessels": ["SILVER GLORY"],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": ["SILVER GLORY"],
            "inspected_messages": 0,
            "matched_messages": [],
        }

    async def _fake_capture(source, *, schedule_rows, settings=None, max_messages=5000, timeout_seconds=180):
        return {
            "source": source,
            "target_vessels": ["SILVER GLORY"],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": ["SILVER GLORY"],
            "inspected_messages": 0,
            "matched_messages": [],
        }

    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_known_mmsi", _fake_targeted_capture)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_schedule", _fake_capture)
    monkeypatch.setattr(
        live_tracking,
        "live_carrier_positions",
        lambda source, engine=None, ais_lookback_hours=72, now=None: [],
    )

    result = live_tracking.refresh_live_carrier_positions(
        "sallaum",
        engine=engine,
        settings=type("Settings", (), {"gfw_api_token": "set"})(),
        refresh_schedule=False,
    )

    assert result["gfw_enrichment"]["resolved"] == 1
    assert result["known_identity_targets"] == [
        {"schedule_vessel_name": "SILVER GLORY", "mmsi": "352003782", "imo": "9987809"}
    ]


def test_refresh_live_carrier_positions_skips_ais_ingest_when_no_matches(monkeypatch) -> None:
    engine = _DummyEngine()

    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {"source": source, "vessel_name": "GRANDE ABIDJAN", "destination_text": "LAGOS", "eta": None, "observed_at": None}
        ],
    )

    async def _fake_targeted_capture(source, *, schedule_rows, known_targets, settings=None, timeout_seconds=90):
        assert list(known_targets) == ["GRIMALDI_PREFIX ABIDJAN"]
        return {
            "source": source,
            "target_vessels": ["GRANDE ABIDJAN"],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": ["GRANDE ABIDJAN"],
            "inspected_messages": 2,
            "matched_messages": [],
        }

    async def _fake_capture(source, *, schedule_rows, settings=None, max_messages=5000, timeout_seconds=180):
        return {
            "source": source,
            "target_vessels": ["GRANDE ABIDJAN"],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": ["GRANDE ABIDJAN"],
            "inspected_messages": 50,
            "matched_messages": [],
        }

    monkeypatch.setattr(
        live_tracking,
        "list_real_vessel_identities",
        lambda engine=None: [{"name": "GREAT ABIDJAN", "aliases": [], "mmsi": "357123000", "imo": "9935040", "source": "aisstream"}],
    )
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_known_mmsi", _fake_targeted_capture)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_schedule", _fake_capture)
    monkeypatch.setattr(live_tracking, "orbcomm_enabled", lambda settings: False)
    monkeypatch.setattr(
        live_tracking,
        "live_carrier_positions",
        lambda source, engine=None, ais_lookback_hours=72, now=None: [{"schedule_vessel_name": "GRANDE ABIDJAN", "matched": False}],
    )

    called = {"ais_ingest": False}

    def _unexpected_ingest(**kwargs):
        called["ais_ingest"] = True
        return {}

    monkeypatch.setattr(live_tracking, "ingest_aisstream", _unexpected_ingest)

    result = live_tracking.refresh_live_carrier_positions("grimaldi", engine=engine, refresh_schedule=False)

    assert result["schedule_ingest"] is None
    assert result["known_identity_targets"] == [{"schedule_vessel_name": "GRANDE ABIDJAN", "mmsi": "357123000", "imo": "9935040"}]
    assert result["ais_ingest"] is None
    assert called["ais_ingest"] is False
    assert result["items"][0]["matched"] is False


def test_capture_target_name_uses_static_data_name_fallback() -> None:
    matched = live_tracking._capture_target_name(
        {"Message": {"ShipStaticData": {"Name": "GREAT ABIDJAN"}}},
        targets={"GRIMALDI_PREFIX ABIDJAN": "GRANDE ABIDJAN"},
    )

    assert matched == "GRIMALDI_PREFIX ABIDJAN"


def test_merge_capture_results_preserves_errors() -> None:
    merged = live_tracking._merge_capture_results(
        {
            "source": "grimaldi",
            "target_vessels": ["GRANDE COTONOU"],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": ["GRANDE COTONOU"],
            "inspected_messages": 0,
            "matched_messages": [],
            "error": "targeted failed",
        },
        {
            "source": "grimaldi",
            "target_vessels": ["GRANDE TEMA"],
            "matched_schedule_vessels": ["GRANDE TEMA"],
            "unmatched_schedule_vessels": [],
            "inspected_messages": 10,
            "matched_messages": [],
            "error": None,
        },
    )

    assert merged["matched_schedule_vessels"] == ["GRANDE TEMA"]
    assert merged["unmatched_schedule_vessels"] == ["GRANDE COTONOU"]
    assert merged["errors"] == ["targeted failed"]


def test_harvest_live_carrier_identities_stops_when_live_coverage_complete(monkeypatch) -> None:
    engine = _DummyEngine()
    refresh_calls: list[bool] = []
    sleep_calls: list[int] = []

    monkeypatch.setattr(
        live_tracking,
        "refresh_live_carrier_positions",
        lambda source, engine, settings=None, refresh_schedule=True, ais_lookback_hours=72, max_messages=5000, timeout_seconds=180, **kwargs: (
            refresh_calls.append(refresh_schedule) or {
                "capture": {"inspected_messages": 10, "errors": []},
                "registry_updates": 1,
                "items": [{"matched": True}, {"matched": True}],
            }
        ),
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {"source": source, "vessel_name": "GRANDE COTONOU"},
            {"source": source, "vessel_name": "GRANDE TEMA"},
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "_known_identity_targets",
        lambda schedule_rows, engine=None: {
            "GRIMALDI_PREFIX COTONOU": {"mmsi": "247341500"},
            "GRIMALDI_PREFIX TEMA": {"mmsi": "123456789"},
        },
    )
    monkeypatch.setattr(live_tracking.time, "sleep", lambda seconds: sleep_calls.append(seconds))

    result = live_tracking.harvest_live_carrier_identities(
        "grimaldi",
        engine=engine,
        cycles=5,
        delay_seconds=7,
        refresh_schedule_every=2,
    )

    assert result["cycles_completed"] == 1
    assert result["complete"] is True
    assert result["known_identity_targets"] == 2
    assert result["matched_live_positions"] == 2
    assert result["coverage_ratio"] == 1.0
    assert refresh_calls == [True]
    assert sleep_calls == []


def test_harvest_live_carrier_identities_keeps_running_when_only_identity_coverage_complete(monkeypatch) -> None:
    engine = _DummyEngine()
    refresh_calls: list[bool] = []
    sleep_calls: list[int] = []
    matched_counts = iter([1, 2])

    monkeypatch.setattr(
        live_tracking,
        "refresh_live_carrier_positions",
        lambda source, engine, settings=None, refresh_schedule=True, ais_lookback_hours=72, max_messages=5000, timeout_seconds=180, **kwargs: (
            refresh_calls.append(refresh_schedule) or {
                "capture": {"inspected_messages": 10, "errors": []},
                "registry_updates": 0,
                "items": [{"matched": True}] * next(matched_counts),
            }
        ),
    )
    monkeypatch.setattr(
        live_tracking,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [
            {"source": source, "vessel_name": "GRANDE COTONOU"},
            {"source": source, "vessel_name": "GRANDE TEMA"},
        ],
    )
    monkeypatch.setattr(
        live_tracking,
        "_known_identity_targets",
        lambda schedule_rows, engine=None: {
            "GRIMALDI_PREFIX COTONOU": {"mmsi": "247341500"},
            "GRIMALDI_PREFIX TEMA": {"mmsi": "123456789"},
        },
    )
    monkeypatch.setattr(live_tracking.time, "sleep", lambda seconds: sleep_calls.append(seconds))

    result = live_tracking.harvest_live_carrier_identities(
        "grimaldi",
        engine=engine,
        cycles=5,
        delay_seconds=7,
        refresh_schedule_every=2,
    )

    assert result["cycles_completed"] == 2
    assert result["complete"] is True
    assert result["known_identity_targets"] == 2
    assert result["matched_live_positions"] == 2
    assert result["live_coverage_ratio"] == 1.0
    assert refresh_calls == [True, False]
    assert sleep_calls == [7]


def test_watch_live_carriers_runs_requested_rounds(monkeypatch) -> None:
    engine = _DummyEngine()
    refresh_calls: list[tuple[str, bool]] = []
    sleep_calls: list[int] = []
    round_callbacks: list[dict[str, object]] = []
    persisted_status: list[dict[str, object]] = []

    monkeypatch.setattr(
        live_tracking,
        "refresh_live_carrier_positions",
        lambda source, engine, settings=None, refresh_schedule=True, ais_lookback_hours=72, max_messages=5000, timeout_seconds=180, **kwargs: (
            refresh_calls.append((source, refresh_schedule)) or {
                "capture": {"inspected_messages": 12, "errors": []},
                "known_identity_targets": [{"mmsi": "1"}],
                "items": [{"matched": source == "grimaldi"}],
            }
        ),
    )
    monkeypatch.setattr(live_tracking.time, "sleep", lambda seconds: sleep_calls.append(seconds))
    monkeypatch.setattr(
        live_tracking,
        "upsert_watcher_status",
        lambda status, connection: persisted_status.append(status),
    )

    result = live_tracking.watch_live_carriers(
        sources=["grimaldi", "sallaum"],
        engine=engine,
        rounds=2,
        interval_seconds=11,
        refresh_schedule_every=2,
        per_round_callback=lambda round_result: round_callbacks.append(round_result),
    )

    assert result["rounds_completed"] == 2
    assert refresh_calls == [
        ("grimaldi", True),
        ("sallaum", True),
        ("grimaldi", False),
        ("sallaum", False),
    ]
    assert sleep_calls == [11]
    assert [item["round"] for item in round_callbacks] == [1, 2]
    assert len(persisted_status) == 4


def test_watch_live_carriers_records_source_errors_without_crashing(monkeypatch) -> None:
    engine = _DummyEngine()

    def _fake_refresh(
        source,
        engine,
        settings=None,
        refresh_schedule=True,
        ais_lookback_hours=72,
        max_messages=5000,
        timeout_seconds=180,
        **kwargs,
    ):
        if source == "sallaum":
            raise RuntimeError("db connection dropped")
        return {
            "capture": {"inspected_messages": 8, "errors": []},
            "known_identity_targets": [{"mmsi": "1"}],
            "items": [{"matched": True}],
        }

    monkeypatch.setattr(live_tracking, "refresh_live_carrier_positions", _fake_refresh)
    monkeypatch.setattr(live_tracking, "upsert_watcher_status", lambda status, connection: None)

    result = live_tracking.watch_live_carriers(
        sources=["grimaldi", "sallaum"],
        engine=engine,
        rounds=1,
        interval_seconds=0,
    )

    assert result["rounds_completed"] == 1
    round_result = result["rounds"][0]["sources"]
    assert round_result["grimaldi"]["matched_live_positions"] == 1
    assert round_result["sallaum"]["capture_errors"] == ["watcher round failed: db connection dropped"]
