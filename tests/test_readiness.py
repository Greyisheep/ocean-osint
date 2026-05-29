from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from ocean_osint.application.services import readiness


def test_live_readiness_summary_reports_missing_ais_key(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)

    monkeypatch.setattr(readiness, "get_settings", lambda: SimpleNamespace(aisstream_api_key=None))
    monkeypatch.setattr(
        readiness,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [{"source": source, "vessel_name": "GRANDE ABIDJAN"}],
    )
    monkeypatch.setattr(
        readiness,
        "live_carrier_positions",
        lambda source, engine=None, ais_lookback_hours=72, now=None: [{"matched": False}],
    )
    monkeypatch.setattr(readiness, "get_source_health", lambda engine=None: [])
    monkeypatch.setattr(readiness, "count_recent_live_positions", lambda observed_after, engine=None: 0)

    summary = readiness.live_readiness_summary("grimaldi", now=now)

    assert summary["schedule_vessel_count"] == 1
    assert summary["recent_live_position_count"] == 0
    assert any("AISSTREAM_API_KEY" in blocker for blocker in summary["blockers"])


def test_live_readiness_summary_reports_unmatched_live_flow(monkeypatch) -> None:
    now = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)

    monkeypatch.setattr(readiness, "get_settings", lambda: SimpleNamespace(aisstream_api_key="set"))
    monkeypatch.setattr(
        readiness,
        "get_latest_schedule_vessels",
        lambda source, engine=None: [{"source": source, "vessel_name": "GRANDE ABIDJAN"}],
    )
    monkeypatch.setattr(
        readiness,
        "live_carrier_positions",
        lambda source, engine=None, ais_lookback_hours=72, now=None: [{"matched": False}],
    )
    monkeypatch.setattr(
        readiness,
        "get_source_health",
        lambda engine=None: [
            {"source": "grimaldi", "source_status": "healthy", "degraded_reason": None},
            {"source": "aisstream", "source_status": "healthy", "degraded_reason": None},
        ],
    )
    monkeypatch.setattr(readiness, "count_recent_live_positions", lambda observed_after, engine=None: 5)

    summary = readiness.live_readiness_summary("grimaldi", now=now)

    assert summary["matched_vessel_count"] == 0
    assert any("none matched current real AIS positions" in blocker for blocker in summary["blockers"])
