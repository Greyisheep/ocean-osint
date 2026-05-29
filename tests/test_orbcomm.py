from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import httpx

from ocean_osint.application.services import ingest, live_tracking
from ocean_osint.infrastructure.sources import orbcomm


def _sample_orbcomm_entry() -> dict:
    return {
        "trackid": 0,
        "dynamic": {
            "date": "2026-03-21T13:49:50Z",
            "mmsi": "209336000",
            "vesselCategory": "class A",
            "navStatus": "under way using engine",
            "sog": 7.0,
            "lon": 5.823322,
            "lat": 53.634708,
            "cog": 75.7,
            "trueHeading": 75,
            "sourceCategory": "satellite",
        },
        "static": {
            "date": "2026-03-21T13:40:32Z",
            "mmsi": "209336000",
            "imo": "9128403",
            "callSign": "5BAZ5",
            "type": 70,
            "typeName": "Cargo, all ships of this type",
            "name": "RIX ALLIANCE",
        },
        "voyage": {
            "date": "2026-03-21T13:40:32Z",
            "maxDraught": 4.4,
            "destination": "PLSZZ",
            "eta": "2026-03-23T21:00:00",
        },
    }


def _orbcomm_settings(**overrides):
    values = {
        "orbcomm_api_url": "https://orbcomm.example/api/v3_0",
        "orbcomm_username": "demo.user",
        "orbcomm_password": "demo.password",
        "orbcomm_source_label": "orbcomm",
        "orbcomm_request_timeout_seconds": 40,
        "orbcomm_history_lookback_hours": 72,
        "orbcomm_live_lookback_minutes": 60,
        "orbcomm_history_batch_size": 12,
        "orbcomm_live_batch_size": 6,
        "orbcomm_max_calls_per_hour": 50,
        "orbcomm_min_refresh_seconds": 3600,
        "orbcomm_vessel_list_prefix": "ocean_osint",
        "orbcomm_priority_vessels": "GREAT ABIDJAN",
        "orbcomm_force_pending": False,
        "gfw_api_token": None,
        "http_user_agent": "test-agent",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _patch_queue_ops(monkeypatch, *, queue_by_mode: dict[str, list[dict]], summaries: list[dict] | None = None):
    state = {"synced": [], "marked": []}

    def _sync(source, entries, connection):
        state["synced"].append((source, list(entries)))

    def _list(source, mode, engine=None):
        return list(queue_by_mode.get(mode, []))

    summary_iter = iter(summaries or [])

    def _summary(source, engine=None):
        if summaries:
            try:
                return next(summary_iter)
            except StopIteration:
                return summaries[-1]
        rows = queue_by_mode.get("live") or queue_by_mode.get("history") or []
        unresolved = sum(
            1 for row in rows if not (row.get("matched") and row.get("location_mode") == "live")
        )
        return {
            "total_vessels": len(rows),
            "unresolved_vessels": unresolved,
            "live_vessels": len(rows) - unresolved,
            "updated_at": None,
        }

    def _mark(source, vessel_keys, mode, refreshed_at, success, connection, error=None):
        state["marked"].append(
            {
                "source": source,
                "vessel_keys": list(vessel_keys),
                "mode": mode,
                "success": success,
                "error": error,
            }
        )

    monkeypatch.setattr(live_tracking, "sync_orbcomm_refresh_queue", _sync)
    monkeypatch.setattr(live_tracking, "list_orbcomm_refresh_queue", _list)
    monkeypatch.setattr(live_tracking, "get_orbcomm_refresh_queue_summary", _summary)
    monkeypatch.setattr(live_tracking, "mark_orbcomm_refresh_queue_batch", _mark)
    return state


def test_normalize_vessel_data_maps_orbcomm_payload() -> None:
    normalized = orbcomm.normalize_vessel_data(
        _sample_orbcomm_entry(),
        settings=_orbcomm_settings(),
        received_at=datetime(2026, 3, 21, 14, 0, tzinfo=UTC),
        list_name="ocean_osint_history_mmsi",
        search_metadata={"carrier_source": "grimaldi"},
    )

    assert normalized["position"].source == "orbcomm"
    assert normalized["position"].vessel_mmsi == "209336000"
    assert normalized["position"].destination_text == "PLSZZ"
    assert normalized["vessel"].imo == "9128403"
    assert normalized["vessel"].metadata["orbcomm_source_category"] == "satellite"
    assert normalized["voyage_signal"].eta == datetime(2026, 3, 23, 21, 0, tzinfo=UTC)
    assert normalized["raw"].metadata["list_name"] == "ocean_osint_history_mmsi"


def test_fetch_vessel_data_for_identifiers_uses_vessel_lists() -> None:
    orbcomm._AUTH_CACHE.clear()
    orbcomm._REQUEST_LOGS.clear()
    orbcomm._LIST_CACHE.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/login"):
            return httpx.Response(200, json={"apiKey": "key-123"})
        if request.url.path.endswith("/vesselList/ocean_osint_live_mmsi"):
            return httpx.Response(201, json=["ocean_osint_live_mmsi"])
        if request.url.path.endswith("/vessels/search"):
            payload = {"resultType": "completed", "result": [_sample_orbcomm_entry()]}
            return httpx.Response(200, json=payload)
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        result = orbcomm.fetch_vessel_data_for_identifiers(
            mmsi_values=["209336000"],
            latest_position_only=True,
            lookback_amount=60,
            lookback_unit="minutes",
            settings=_orbcomm_settings(),
            client=client,
        )
    finally:
        client.close()

    assert result["requested_mmsi"] == ["209336000"]
    assert result["requested_imo"] == []
    assert len(result["entries"]) == 1
    assert result["lists"][0]["list_name"] == "ocean_osint_live_mmsi"
    assert result["lists"][0]["mode"] == "mmsi"


def test_ingest_orbcomm_identifier_batch_persists_models(monkeypatch) -> None:
    captured: dict[str, object] = {"positions": [], "voyage_signals": [], "vessels": [], "health": None}
    monkeypatch.setattr(
        ingest,
        "fetch_vessel_data_for_identifiers",
        lambda **kwargs: {
            "source": "orbcomm",
            "entries": [_sample_orbcomm_entry()],
            "lists": [{"list_name": "ocean_osint_history_mmsi", "mode": "mmsi"}],
            "requested_mmsi": ["209336000"],
            "requested_imo": [],
        },
    )
    monkeypatch.setattr(ingest, "_store_raw_record", lambda record, connection: (41, True))
    monkeypatch.setattr(
        ingest,
        "insert_position",
        lambda report, raw_id, connection: captured["positions"].append((report, raw_id)),
    )
    monkeypatch.setattr(
        ingest,
        "insert_voyage_signal",
        lambda signal, raw_id, connection: captured["voyage_signals"].append((signal, raw_id)),
    )
    monkeypatch.setattr(
        ingest,
        "insert_vessel",
        lambda vessel, source, confidence, connection: captured["vessels"].append((vessel, source, confidence)),
    )
    monkeypatch.setattr(ingest, "upsert_source_health", lambda health, connection: captured.update({"health": health}))

    result = ingest.ingest_orbcomm_identifier_batch(
        connection=object(),
        settings=_orbcomm_settings(),
        mmsi_values=["209336000"],
        latest_position_only=False,
        lookback_amount=72,
        lookback_unit="hours",
        context={"carrier_source": "grimaldi"},
    )

    assert result["positions"] == 1
    assert result["voyage_signals"] == 1
    assert result["requested_mmsi"] == ["209336000"]
    assert result["raw_ids"] == [41]
    assert len(captured["positions"]) == 1
    assert len(captured["voyage_signals"]) == 1
    assert captured["vessels"][0][1] == "orbcomm"
    assert captured["health"].source == "orbcomm"


def test_orbcomm_identity_batch_prefers_mmsi_over_imo() -> None:
    mmsi_values, imo_values, names = ingest._orbcomm_targets_from_identities(
        [
            {
                "name": "GREAT ABIDJAN",
                "mmsi": "247341700",
                "imo": "9680712",
                "metadata": {"known_mmsi": ["247341700"]},
            },
            {
                "name": "OCEAN EXPLORER",
                "mmsi": None,
                "imo": "9987809",
                "metadata": {},
            },
        ]
    )

    assert mmsi_values == ["247341700"]
    assert imo_values == ["9987809"]
    assert names == ["GREAT ABIDJAN", "OCEAN EXPLORER"]


def test_orbcomm_select_queue_batch_rotates_across_resolved_fleet() -> None:
    queue_rows = [
        {
            "vessel_key": "247341500",
            "vessel_name": "GREAT COTONOU",
            "vessel_mmsi": "247341500",
            "vessel_imo": "9190154",
            "matched": True,
            "location_mode": "live",
        },
        {
            "vessel_key": "357123000",
            "vessel_name": "GREAT ABIDJAN",
            "vessel_mmsi": "357123000",
            "vessel_imo": "9935040",
            "matched": False,
            "location_mode": "estimated",
        },
        {
            "vessel_key": "9987809",
            "vessel_name": "OCEAN EXPLORER",
            "vessel_mmsi": None,
            "vessel_imo": "9987809",
            "matched": True,
            "location_mode": "live",
        },
    ]

    selected = live_tracking._orbcomm_select_queue_batch(queue_rows, limit=2)

    assert [row["vessel_name"] for row in selected] == ["GREAT ABIDJAN", "GREAT COTONOU"]


def test_refresh_live_carrier_positions_uses_orbcomm_live_queue_batch(monkeypatch) -> None:
    now = datetime(2026, 3, 21, 14, 0, tzinfo=UTC)

    class _DummyBegin:
        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, tb):
            return False

    class _DummyEngine:
        def begin(self):
            return _DummyBegin()

    live_calls: list[list[dict]] = []

    schedule_rows = [
        {
            "source": "grimaldi",
            "service_code": "GRIMALDI_WEST_AFRICA",
            "vessel_name": "GREAT ABIDJAN",
            "destination_text": "LAGOS",
            "eta": now,
            "observed_at": now,
        },
        {
            "source": "grimaldi",
            "service_code": "GRIMALDI_WEST_AFRICA",
            "vessel_name": "GREAT COTONOU",
            "destination_text": "LAGOS",
            "eta": now,
            "observed_at": now,
        },
        {
            "source": "grimaldi",
            "service_code": "GRIMALDI_WEST_AFRICA",
            "vessel_name": "OCEAN EXPLORER",
            "destination_text": "LAGOS",
            "eta": now,
            "observed_at": now,
        },
    ]
    known_targets = {
        live_tracking._normalize_match_name("GREAT ABIDJAN"): {
            "name": "GREAT ABIDJAN",
            "mmsi": "357123000",
            "known_mmsi": ["357123000"],
            "imo": "9935040",
        },
        live_tracking._normalize_match_name("GREAT COTONOU"): {
            "name": "GREAT COTONOU",
            "mmsi": "247341500",
            "known_mmsi": ["247341500"],
            "imo": "9190154",
        },
        live_tracking._normalize_match_name("OCEAN EXPLORER"): {
            "name": "OCEAN EXPLORER",
            "mmsi": None,
            "known_mmsi": [],
            "imo": "9987809",
        },
    }

    pre_orbcomm_items = [
        {"schedule_vessel_name": "GREAT ABIDJAN", "matched": False, "location_mode": "estimated"},
        {"schedule_vessel_name": "GREAT COTONOU", "matched": True, "location_mode": "live"},
        {"schedule_vessel_name": "OCEAN EXPLORER", "matched": True, "location_mode": "live"},
    ]
    post_orbcomm_items = [
        {"schedule_vessel_name": "GREAT ABIDJAN", "matched": True, "location_mode": "live"},
        {"schedule_vessel_name": "GREAT COTONOU", "matched": True, "location_mode": "live"},
        {"schedule_vessel_name": "OCEAN EXPLORER", "matched": True, "location_mode": "live"},
    ]
    item_results = iter([pre_orbcomm_items, post_orbcomm_items])
    queue_state = _patch_queue_ops(
        monkeypatch,
        queue_by_mode={
            "live": [
                {
                    "vessel_key": "247341500",
                    "vessel_name": "GREAT COTONOU",
                    "vessel_mmsi": "247341500",
                    "vessel_imo": "9190154",
                    "matched": True,
                    "location_mode": "live",
                },
                {
                    "vessel_key": "357123000",
                    "vessel_name": "GREAT ABIDJAN",
                    "vessel_mmsi": "357123000",
                    "vessel_imo": "9935040",
                    "matched": False,
                    "location_mode": "estimated",
                },
                {
                    "vessel_key": "9987809",
                    "vessel_name": "OCEAN EXPLORER",
                    "vessel_mmsi": None,
                    "vessel_imo": "9987809",
                    "matched": True,
                    "location_mode": "live",
                },
            ]
        },
        summaries=[
            {"total_vessels": 3, "unresolved_vessels": 1, "live_vessels": 2, "updated_at": now},
            {"total_vessels": 3, "unresolved_vessels": 0, "live_vessels": 3, "updated_at": now},
        ],
    )

    async def _empty_capture(*args, **kwargs):
        return {
            "source": "grimaldi",
            "target_vessels": [],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": [],
            "inspected_messages": 0,
            "matched_messages": [],
            "error": None,
        }

    monkeypatch.setattr(live_tracking, "_ingest_schedule_source", lambda source, connection, settings: {"source": source})
    monkeypatch.setattr(live_tracking, "get_latest_schedule_vessels", lambda source, engine=None: schedule_rows)
    monkeypatch.setattr(live_tracking, "_known_identity_targets", lambda rows, engine=None: known_targets)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_known_mmsi", _empty_capture)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_schedule", _empty_capture)
    monkeypatch.setattr(live_tracking, "live_carrier_positions", lambda *args, **kwargs: next(item_results))
    monkeypatch.setattr(live_tracking, "_learn_schedule_vessel_registry", lambda items, connection: 0)
    monkeypatch.setattr(live_tracking, "orbcomm_enabled", lambda settings: True)
    monkeypatch.setattr(
        live_tracking,
        "_orbcomm_refresh_due",
        lambda source_key, settings, now, force=False: source_key.endswith(":live"),
    )
    monkeypatch.setattr(live_tracking, "_mark_orbcomm_refresh", lambda source_key, now: None)
    monkeypatch.setattr(
        live_tracking,
        "ingest_orbcomm_history_for_identities",
        lambda connection, identities, settings, hours_back, context: {"positions": 0},
    )
    monkeypatch.setattr(
        live_tracking,
        "ingest_orbcomm_live_for_identities",
        lambda connection, identities, settings, lookback_minutes, context: live_calls.append(list(identities)) or {"positions": 2},
    )

    result = live_tracking.refresh_live_carrier_positions(
        "grimaldi",
        engine=_DummyEngine(),
        settings=_orbcomm_settings(orbcomm_live_batch_size=2),
        refresh_schedule=True,
        use_orbcomm=True,
    )

    assert len(live_calls) == 1
    assert {identity["name"] for identity in live_calls[0]} == {"GREAT ABIDJAN", "GREAT COTONOU"}
    assert result["orbcomm"]["live"]["positions"] == 2
    assert result["orbcomm"]["live_batch"] == [
        {
            "name": "GREAT ABIDJAN",
            "mmsi": "357123000",
            "imo": "9935040",
            "matched": False,
            "location_mode": "estimated",
        },
        {
            "name": "GREAT COTONOU",
            "mmsi": "247341500",
            "imo": "9190154",
            "matched": True,
            "location_mode": "live",
        },
    ]
    assert result["orbcomm"]["queue_before"]["total_vessels"] == 3
    assert result["orbcomm"]["queue_after"]["live_vessels"] == 3
    assert queue_state["marked"] == [
        {
            "source": "grimaldi",
            "vessel_keys": ["357123000", "247341500"],
            "mode": "live",
            "success": True,
            "error": None,
        }
    ]
    assert result["items"][0]["matched"] is True


def test_refresh_live_carrier_positions_uses_orbcomm_history_queue_batch(monkeypatch) -> None:
    now = datetime(2026, 3, 21, 14, 0, tzinfo=UTC)

    class _DummyBegin:
        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, tb):
            return False

    class _DummyEngine:
        def begin(self):
            return _DummyBegin()

    history_calls: list[list[dict]] = []

    schedule_rows = [
        {
            "source": "grimaldi",
            "service_code": "GRIMALDI_WEST_AFRICA",
            "vessel_name": "GREAT ABIDJAN",
            "destination_text": "LAGOS",
            "eta": now,
            "observed_at": now,
        },
        {
            "source": "grimaldi",
            "service_code": "GRIMALDI_WEST_AFRICA",
            "vessel_name": "GREAT COTONOU",
            "destination_text": "LAGOS",
            "eta": now,
            "observed_at": now,
        },
    ]
    known_targets = {
        live_tracking._normalize_match_name("GREAT ABIDJAN"): {
            "name": "GREAT ABIDJAN",
            "mmsi": "357123000",
            "known_mmsi": ["357123000"],
            "imo": "9935040",
        },
        live_tracking._normalize_match_name("GREAT COTONOU"): {
            "name": "GREAT COTONOU",
            "mmsi": "247341500",
            "known_mmsi": ["247341500"],
            "imo": "9190154",
        },
    }

    pre_orbcomm_items = [
        {"schedule_vessel_name": "GREAT ABIDJAN", "matched": False, "location_mode": "estimated"},
        {"schedule_vessel_name": "GREAT COTONOU", "matched": True, "location_mode": "live"},
    ]
    post_orbcomm_items = [
        {"schedule_vessel_name": "GREAT ABIDJAN", "matched": False, "location_mode": "estimated"},
        {"schedule_vessel_name": "GREAT COTONOU", "matched": True, "location_mode": "live"},
    ]
    item_results = iter([pre_orbcomm_items, post_orbcomm_items, post_orbcomm_items])
    queue_state = _patch_queue_ops(
        monkeypatch,
        queue_by_mode={
            "history": [
                {
                    "vessel_key": "357123000",
                    "vessel_name": "GREAT ABIDJAN",
                    "vessel_mmsi": "357123000",
                    "vessel_imo": "9935040",
                    "matched": False,
                    "location_mode": "estimated",
                },
                {
                    "vessel_key": "247341500",
                    "vessel_name": "GREAT COTONOU",
                    "vessel_mmsi": "247341500",
                    "vessel_imo": "9190154",
                    "matched": True,
                    "location_mode": "live",
                },
            ]
        },
        summaries=[
            {"total_vessels": 2, "unresolved_vessels": 1, "live_vessels": 1, "updated_at": now},
            {"total_vessels": 2, "unresolved_vessels": 1, "live_vessels": 1, "updated_at": now},
        ],
    )

    async def _empty_capture(*args, **kwargs):
        return {
            "source": "grimaldi",
            "target_vessels": [],
            "matched_schedule_vessels": [],
            "unmatched_schedule_vessels": [],
            "inspected_messages": 0,
            "matched_messages": [],
            "error": None,
        }

    monkeypatch.setattr(live_tracking, "_ingest_schedule_source", lambda source, connection, settings: {"source": source})
    monkeypatch.setattr(live_tracking, "get_latest_schedule_vessels", lambda source, engine=None: schedule_rows)
    monkeypatch.setattr(live_tracking, "_known_identity_targets", lambda rows, engine=None: known_targets)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_known_mmsi", _empty_capture)
    monkeypatch.setattr(live_tracking, "capture_aisstream_messages_for_schedule", _empty_capture)
    monkeypatch.setattr(live_tracking, "live_carrier_positions", lambda *args, **kwargs: next(item_results))
    monkeypatch.setattr(live_tracking, "_learn_schedule_vessel_registry", lambda items, connection: 0)
    monkeypatch.setattr(live_tracking, "orbcomm_enabled", lambda settings: True)
    monkeypatch.setattr(
        live_tracking,
        "_orbcomm_refresh_due",
        lambda source_key, settings, now, force=False: source_key.endswith(":history"),
    )
    monkeypatch.setattr(live_tracking, "_mark_orbcomm_refresh", lambda source_key, now: None)
    monkeypatch.setattr(
        live_tracking,
        "ingest_orbcomm_history_for_identities",
        lambda connection, identities, settings, hours_back, context: history_calls.append(list(identities)) or {"positions": 1},
    )
    monkeypatch.setattr(
        live_tracking,
        "ingest_orbcomm_live_for_identities",
        lambda connection, identities, settings, lookback_minutes, context: {"positions": 0},
    )

    result = live_tracking.refresh_live_carrier_positions(
        "grimaldi",
        engine=_DummyEngine(),
        settings=_orbcomm_settings(orbcomm_history_batch_size=1),
        refresh_schedule=True,
        use_orbcomm=True,
    )

    assert len(history_calls) == 1
    assert {identity["name"] for identity in history_calls[0]} == {"GREAT ABIDJAN"}
    assert result["orbcomm"]["history"]["positions"] == 1
    assert result["orbcomm"]["history_batch"] == [
        {
            "name": "GREAT ABIDJAN",
            "mmsi": "357123000",
            "imo": "9935040",
            "matched": False,
            "location_mode": "estimated",
        }
    ]
    assert queue_state["marked"] == [
        {
            "source": "grimaldi",
            "vessel_keys": ["357123000"],
            "mode": "history",
            "success": True,
            "error": None,
        }
    ]
