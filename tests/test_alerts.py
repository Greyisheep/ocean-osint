from datetime import UTC, datetime

from ocean_osint.analysis.alerts import (
    detect_ais_gap,
    detect_destination_change,
    detect_lagos_bound,
    detect_schedule_stale,
)
from ocean_osint.models import PositionReport, SourceClass, SourceHealth, SourceStatus, VoyageSignal


def test_detect_ais_gap() -> None:
    report = PositionReport(
        source="aisstream",
        timestamp=datetime(2026, 3, 20, 0, 0, tzinfo=UTC),
        latitude=5.0,
        longitude=3.0,
        vessel_mmsi="357123000",
    )
    claim = detect_ais_gap([report], now=datetime(2026, 3, 20, 8, 0, tzinfo=UTC), subject_ref="case-1")
    assert claim is not None
    assert claim.claim_type == "went_dark"


def test_detect_schedule_stale() -> None:
    health = SourceHealth(
        source="sallaum",
        source_class=SourceClass.PUBLIC_API_TERMS,
        source_status=SourceStatus.DEGRADED,
        parser_version="1",
        degraded_reason="parser failed",
    )
    claim = detect_schedule_stale(health, now=datetime(2026, 3, 20, 8, 0, tzinfo=UTC), subject_ref="case-1")
    assert claim is not None
    assert claim.claim_type == "schedule_stale"


def test_detect_destination_change() -> None:
    previous = VoyageSignal(source="sallaum", observed_at=datetime(2026, 3, 20, 0, 0, tzinfo=UTC), destination_text="Lagos")
    current = VoyageSignal(source="aisstream", observed_at=datetime(2026, 3, 20, 1, 0, tzinfo=UTC), destination_text="Tema")
    claim = detect_destination_change(previous, current, subject_ref="case-1")
    assert claim is not None
    assert claim.details["current_destination"] == "TEMA"


def test_detect_lagos_bound() -> None:
    signal = VoyageSignal(source="sallaum", observed_at=datetime(2026, 3, 20, 0, 0, tzinfo=UTC), destination_text="Lagos")
    claim = detect_lagos_bound(signal, subject_ref="case-1")
    assert claim is not None
