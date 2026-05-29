from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.engine import Engine

from ocean_osint.application.services.live_tracking import live_carrier_positions
from ocean_osint.infrastructure.db.repository import count_recent_live_positions, get_latest_schedule_vessels, get_source_health
from ocean_osint.settings import get_settings


def live_readiness_summary(
    source: str,
    *,
    engine: Engine | None = None,
    ais_lookback_hours: int = 72,
    now: datetime | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    now = now or datetime.now(UTC)
    observed_after = now - timedelta(hours=ais_lookback_hours)

    schedule_rows = get_latest_schedule_vessels(source, engine=engine)
    live_items = live_carrier_positions(source, engine=engine, ais_lookback_hours=ais_lookback_hours, now=now)
    matched_count = sum(1 for item in live_items if item["matched"])
    source_health_rows = {row["source"]: row for row in get_source_health(engine=engine)}
    source_health = source_health_rows.get(source)
    ais_health = source_health_rows.get("aisstream")
    nmea_label = getattr(settings, "nmea_tcp_source_label", "nmea_tcp")
    nmea_tcp_health = source_health_rows.get(nmea_label)
    local_ais_health = source_health_rows.get("local_ais")
    orbcomm_health = source_health_rows.get(getattr(settings, "orbcomm_source_label", "orbcomm"))
    recent_live_positions = count_recent_live_positions(observed_after=observed_after, engine=engine)

    blockers: list[str] = []
    if not schedule_rows:
        blockers.append("No real schedule vessels are currently ingested for this carrier.")
    if source_health and source_health["source_status"] != "healthy":
        reason = source_health.get("degraded_reason")
        blockers.append(
            f"{source} source health is {source_health['source_status']}"
            + (f": {reason}" if reason else ".")
        )
    if not settings.aisstream_api_key:
        blockers.append("AISSTREAM_API_KEY is not configured.")
    if ais_health and ais_health["source_status"] != "healthy":
        reason = ais_health.get("degraded_reason")
        blockers.append(
            "aisstream source health is "
            f"{ais_health['source_status']}" + (f": {reason}" if reason else ".")
        )
    if getattr(settings, "orbcomm_username", None) and orbcomm_health and orbcomm_health["source_status"] != "healthy":
        reason = orbcomm_health.get("degraded_reason")
        blockers.append(
            "orbcomm source health is "
            f"{orbcomm_health['source_status']}" + (f": {reason}" if reason else ".")
        )
    if recent_live_positions == 0:
        blockers.append("No real AIS positions have been ingested in the current lookback window.")
    if schedule_rows and recent_live_positions > 0 and matched_count == 0:
        blockers.append("Carrier schedule vessels are present, but none matched current real AIS positions.")

    return {
        "source": source,
        "schedule_vessel_count": len(schedule_rows),
        "recent_live_position_count": recent_live_positions,
        "matched_vessel_count": matched_count,
        "unmatched_vessel_count": max(len(live_items) - matched_count, 0),
        "source_health": source_health,
        "aisstream_health": ais_health,
        "nmea_tcp_health": nmea_tcp_health,
        "local_ais_health": local_ais_health,
        "orbcomm_health": orbcomm_health,
        "blockers": blockers,
    }
