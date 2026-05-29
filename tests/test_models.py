from datetime import UTC, datetime

from ocean_osint.models import SourceClass, SourceHealth, SourceStatus, Vessel


def test_vessel_normalizes_identifiers() -> None:
    vessel = Vessel(imo=" imo9935040 ", mmsi=" 357123000 ", name=" great  abidjan ")
    assert vessel.imo == "IMO9935040"
    assert vessel.mmsi == "357123000"
    assert vessel.name == "GREAT ABIDJAN"


def test_source_health_stale_detection() -> None:
    health = SourceHealth(
        source="sallaum",
        source_class=SourceClass.PUBLIC_API_TERMS,
        source_status=SourceStatus.HEALTHY,
        last_success_at=datetime(2026, 3, 20, 0, 0, tzinfo=UTC),
        stale_after_seconds=3600,
    )
    assert health.is_stale(datetime(2026, 3, 20, 2, 0, tzinfo=UTC))
