from __future__ import annotations

from datetime import datetime

LAGOS_TERMS = {"LAGOS", "TIN CAN", "TINCAN", "PTML", "APAPA", "NGLOS"}


def normalize_destination_text(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(text.upper().split())


def destination_matches_lagos(text: str | None) -> bool:
    normalized = normalize_destination_text(text)
    return any(term in normalized for term in LAGOS_TERMS)


def infer_bound_for_lagos(*, destination_text: str | None, latitude: float | None = None, longitude: float | None = None) -> bool:
    if destination_matches_lagos(destination_text):
        return True
    if latitude is None or longitude is None:
        return False
    return 4.0 <= latitude <= 7.5 and 2.0 <= longitude <= 5.5


def eta_drift_hours(expected_eta: datetime | None, observed_eta: datetime | None) -> float | None:
    if not expected_eta or not observed_eta:
        return None
    return round((observed_eta - expected_eta).total_seconds() / 3600, 2)


def eta_is_late(expected_eta: datetime | None, now: datetime, tolerance_hours: float = 12.0) -> bool:
    if not expected_eta:
        return False
    return (now - expected_eta).total_seconds() > tolerance_hours * 3600
