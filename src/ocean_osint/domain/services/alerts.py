from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from ocean_osint.domain.models import Claim, ClaimType, PortEvent, PositionReport, SourceHealth, SourceStatus, VoyageSignal
from ocean_osint.domain.services.eta import destination_matches_lagos, eta_drift_hours, eta_is_late


def detect_ais_gap(
    reports: Iterable[PositionReport],
    *,
    now: datetime,
    threshold_hours: float = 6.0,
    subject_ref: str = "unknown",
) -> Claim | None:
    ordered = sorted(reports, key=lambda report: report.timestamp)
    if not ordered:
        return None
    last_report = ordered[-1]
    if now - last_report.timestamp <= timedelta(hours=threshold_hours):
        return None
    return Claim(
        claim_type=ClaimType.WENT_DARK,
        subject_type="vessel",
        subject_ref=subject_ref,
        confidence=0.7,
        source=last_report.source,
        observed_at=now,
        details={"last_seen_at": last_report.timestamp.isoformat(), "threshold_hours": threshold_hours},
    )


def detect_schedule_stale(
    source_health: SourceHealth,
    *,
    now: datetime,
    subject_ref: str,
) -> Claim | None:
    if source_health.source_status not in {SourceStatus.DEGRADED, SourceStatus.STALE} and not source_health.is_stale(now):
        return None
    return Claim(
        claim_type=ClaimType.SCHEDULE_STALE,
        subject_type="tracking_case",
        subject_ref=subject_ref,
        confidence=0.95,
        source=source_health.source,
        observed_at=now,
        details={"degraded_reason": source_health.degraded_reason},
    )


def detect_destination_change(
    previous_signal: VoyageSignal | None,
    current_signal: VoyageSignal | None,
    *,
    subject_ref: str,
) -> Claim | None:
    if not previous_signal or not current_signal:
        return None
    previous = (previous_signal.destination_text or "").strip().upper()
    current = (current_signal.destination_text or "").strip().upper()
    if not previous or not current or previous == current:
        return None
    return Claim(
        claim_type=ClaimType.DESTINATION_CHANGED,
        subject_type="tracking_case",
        subject_ref=subject_ref,
        confidence=0.75,
        source=current_signal.source,
        observed_at=current_signal.observed_at,
        details={"previous_destination": previous, "current_destination": current},
    )


def detect_late_arrival(
    schedule_signal: VoyageSignal | None,
    *,
    now: datetime,
    subject_ref: str,
) -> Claim | None:
    if not schedule_signal or not schedule_signal.eta:
        return None
    if not eta_is_late(schedule_signal.eta, now):
        return None
    return Claim(
        claim_type=ClaimType.LATE_ARRIVAL,
        subject_type="tracking_case",
        subject_ref=subject_ref,
        confidence=0.8,
        source=schedule_signal.source,
        observed_at=now,
        details={"scheduled_eta": schedule_signal.eta.isoformat()},
    )


def detect_lagos_bound(signal: VoyageSignal, *, subject_ref: str) -> Claim | None:
    if not destination_matches_lagos(signal.destination_text):
        return None
    return Claim(
        claim_type=ClaimType.BOUND_FOR_LAGOS,
        subject_type="tracking_case",
        subject_ref=subject_ref,
        confidence=0.7,
        source=signal.source,
        observed_at=signal.observed_at,
        details={"destination_text": signal.destination_text},
    )


def detect_berthed(events: Iterable[PortEvent], *, subject_ref: str) -> Claim | None:
    ordered = sorted(events, key=lambda event: event.observed_at, reverse=True)
    if not ordered:
        return None
    latest = ordered[0]
    if latest.event_type.lower() != "berthed":
        return None
    return Claim(
        claim_type=ClaimType.BERTHED,
        subject_type="tracking_case",
        subject_ref=subject_ref,
        confidence=0.95,
        source=latest.source,
        observed_at=latest.observed_at,
        details={"terminal": latest.terminal, "port_name": latest.port_name},
    )


def drift_summary(expected_eta: datetime | None, observed_eta: datetime | None) -> dict[str, float | None]:
    return {"eta_drift_hours": eta_drift_hours(expected_eta, observed_eta)}
