from __future__ import annotations

from fastapi.testclient import TestClient

from ocean_osint.interfaces.http import api as api_module


def test_live_map_endpoint_returns_combined_snapshot(monkeypatch) -> None:
    monkeypatch.setattr(api_module, "build_engine", lambda: object())
    monkeypatch.setattr(
        api_module,
        "live_map_snapshot",
        lambda engine, ais_lookback_hours, sources: {
            "generated_at": "2026-03-20T12:00:00+00:00",
            "coverage": {"total_vessels": 2, "live": 1, "estimated": 1, "unmapped": 0, "matched": 1},
            "vessels": [{"id": "grimaldi:1"}, {"id": "sallaum:1"}],
        },
    )
    monkeypatch.setattr(
        api_module,
        "live_readiness_summary",
        lambda source, engine, ais_lookback_hours: {"source": source, "ready": True},
    )
    monkeypatch.setattr(
        api_module,
        "get_watcher_statuses",
        lambda engine: [
            {
                "source": "grimaldi",
                "round_number": 4,
                "refresh_schedule": False,
                "total_scheduled_vessels": 7,
                "known_identity_targets": 7,
                "matched_live_positions": 2,
                "capture_inspected_messages": 5000,
                "capture_errors": [],
                "updated_at": "2026-03-20T12:05:00+00:00",
            }
        ],
    )

    client = TestClient(api_module.app)
    response = client.get("/live/map?sources=grimaldi,sallaum&refresh_if_stale=false")

    assert response.status_code == 200
    payload = response.json()
    assert payload["coverage"]["total_vessels"] == 2
    assert payload["readiness"]["grimaldi"]["ready"] is True
    assert payload["watcher_status"]["grimaldi"]["matched_live_positions"] == 2
    assert payload["vessels"][0]["id"] == "grimaldi:1"


def test_frontend_config_endpoint_exposes_runtime_settings(monkeypatch) -> None:
    class _Settings:
        google_maps_api_key = "test-key"
        frontend_poll_interval_ms = 45000
        frontend_refresh_if_stale = True

    monkeypatch.setattr(api_module, "get_settings", lambda: _Settings())
    client = TestClient(api_module.app)

    response = client.get("/frontend-config")

    assert response.status_code == 200
    assert response.json()["googleMapsApiKey"] == "test-key"
    assert response.json()["pollIntervalMs"] == 45000
    assert response.json()["refreshIfStale"] is True


def test_live_map_endpoint_refreshes_stale_sources(monkeypatch) -> None:
    refresh_calls: list[tuple[str, bool]] = []
    status_rows = [
        {
            "source": "grimaldi",
            "round_number": 1,
            "refresh_schedule": False,
            "total_scheduled_vessels": 5,
            "known_identity_targets": 5,
            "matched_live_positions": 3,
            "capture_inspected_messages": 100,
            "capture_errors": [],
            "updated_at": "2026-03-20T12:00:00+00:00",
        }
    ]

    class _Begin:
        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, tb):
            return False

    class _Engine:
        def begin(self):
            return _Begin()

    class _Settings:
        frontend_refresh_if_stale = True
        frontend_refresh_stale_seconds = 60
        frontend_poll_interval_ms = 30000
        google_maps_api_key = "test-key"

    monkeypatch.setattr(api_module, "build_engine", lambda: _Engine())
    monkeypatch.setattr(api_module, "get_settings", lambda: _Settings())
    monkeypatch.setattr(
        api_module,
        "refresh_live_carrier_positions",
        lambda source, engine, settings, refresh_schedule, ais_lookback_hours, use_orbcomm=True: (
            refresh_calls.append((source, refresh_schedule))
            or {
                "known_identity_targets": [{"mmsi": "1"}],
                "capture": {"inspected_messages": 10, "errors": []},
                "orbcomm": {"errors": []},
                "items": [{"matched": True}],
            }
        ),
    )
    monkeypatch.setattr(
        api_module,
        "upsert_watcher_status",
        lambda status, connection: status_rows.append(
            {
                **status,
                "updated_at": "2026-03-21T12:00:00+00:00",
            }
        ),
    )
    monkeypatch.setattr(api_module, "get_watcher_statuses", lambda engine: list(status_rows))
    monkeypatch.setattr(
        api_module,
        "live_map_snapshot",
        lambda engine, ais_lookback_hours, sources: {"generated_at": "2026-03-21T12:00:00+00:00", "coverage": {}, "vessels": []},
    )
    monkeypatch.setattr(
        api_module,
        "live_readiness_summary",
        lambda source, engine, ais_lookback_hours: {"source": source, "ready": True},
    )

    client = TestClient(api_module.app)
    response = client.get("/live/map?sources=grimaldi,sallaum")

    assert response.status_code == 200
    payload = response.json()
    assert refresh_calls == [("grimaldi", False), ("sallaum", True)]
    assert payload["auto_refresh"]["refreshed_sources"] == ["grimaldi", "sallaum"]


def test_orbcomm_history_endpoint_triggers_ingest(monkeypatch) -> None:
    monkeypatch.setattr(api_module, "build_engine", lambda: object())

    class _Begin:
        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, tb):
            return False

    class _Engine:
        def begin(self):
            return _Begin()

    monkeypatch.setattr(api_module, "build_engine", lambda: _Engine())
    monkeypatch.setattr(
        api_module,
        "ingest_orbcomm_history_for_vessel",
        lambda connection, mmsi, imo, vessel_name, hours_back: {
            "source": "orbcomm",
            "requested_mmsi": [mmsi],
            "lookback_amount": hours_back,
        },
    )

    client = TestClient(api_module.app)
    response = client.post("/orbcomm/history?mmsi=209336000&hours_back=48")

    assert response.status_code == 200
    assert response.json()["requested_mmsi"] == ["209336000"]
