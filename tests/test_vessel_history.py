from __future__ import annotations

from datetime import UTC, datetime

from ocean_osint.application.services import vessel_history


def test_build_vessel_history_track_prefers_multi_point_ais(monkeypatch) -> None:
    monkeypatch.setattr(
        vessel_history,
        "get_vessel_track",
        lambda **kwargs: [
            {"latitude": 1.0, "longitude": 2.0, "observed_at": datetime(2026, 3, 20, 10, 0, tzinfo=UTC), "source": "aisstream"},
            {"latitude": 1.2, "longitude": 2.4, "observed_at": datetime(2026, 3, 20, 11, 0, tzinfo=UTC), "source": "aisstream"},
        ],
    )
    monkeypatch.setattr(vessel_history, "get_port_event_history_for_vessel", lambda **kwargs: [])

    result = vessel_history.build_vessel_history_track(vessel_name="GRANDE ABIDJAN")

    assert len(result) == 2
    assert result[0]["kind"] == "ais_position"
    assert result[1]["source"] == "aisstream"


def test_build_vessel_history_track_falls_back_to_port_events(monkeypatch) -> None:
    monkeypatch.setattr(vessel_history, "get_vessel_track", lambda **kwargs: [])
    monkeypatch.setattr(
        vessel_history,
        "get_port_event_history_for_vessel",
        lambda **kwargs: [
            {"port_name": "Veracruz", "observed_at": datetime(2025, 6, 21, 12, 0, tzinfo=UTC), "source": "analyst_reference_trail", "event_type": "observed_port_call"},
            {"port_name": "Brunswick", "observed_at": datetime(2025, 7, 3, 12, 0, tzinfo=UTC), "source": "analyst_reference_trail", "event_type": "observed_port_call"},
        ],
    )

    result = vessel_history.build_vessel_history_track(vessel_name="GRANDE ABIDJAN")

    assert len(result) == 2
    assert result[0]["kind"] == "port_event"
    assert result[0]["port_name"] == "Veracruz"
    assert result[1]["port_name"] == "Brunswick"
