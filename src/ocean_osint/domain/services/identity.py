from __future__ import annotations

from collections.abc import Iterable

from ocean_osint.domain.models import ScheduleAssignment, TrackedService, TrackedVoyage, Vessel


def normalize_vessel_name(name: str | None) -> str:
    if not name:
        return ""
    return " ".join(name.upper().split())


def vessel_identity_score(vessel: Vessel) -> float:
    score = 0.0
    if vessel.imo:
        score += 0.5
    if vessel.mmsi:
        score += 0.2
    if vessel.callsign:
        score += 0.1
    if vessel.name:
        score += 0.1
    if vessel.operator:
        score += 0.1
    return min(score, 1.0)


def resolve_vessel_identity(candidates: Iterable[Vessel]) -> Vessel | None:
    ordered = sorted(candidates, key=vessel_identity_score, reverse=True)
    return ordered[0] if ordered else None


def score_vessel_for_voyage(
    vessel: Vessel,
    voyage: TrackedVoyage | None = None,
    service: TrackedService | None = None,
) -> float:
    score = vessel_identity_score(vessel)
    if voyage and voyage.assigned_imo and vessel.imo == voyage.assigned_imo:
        score += 0.5
    if voyage and voyage.assigned_mmsi and vessel.mmsi == voyage.assigned_mmsi:
        score += 0.35
    if service and vessel.operator and service.carrier.upper() in vessel.operator.upper():
        score += 0.15
    return min(score, 1.0)


def resolve_case_assignment(
    candidates: Iterable[Vessel],
    *,
    voyage: TrackedVoyage | None = None,
    service: TrackedService | None = None,
) -> ScheduleAssignment | None:
    ranked = sorted(
        candidates,
        key=lambda vessel: score_vessel_for_voyage(vessel, voyage=voyage, service=service),
        reverse=True,
    )
    if not ranked:
        return None
    winner = ranked[0]
    confidence = score_vessel_for_voyage(winner, voyage=voyage, service=service)
    rationale_parts = []
    if voyage and voyage.assigned_imo and winner.imo == voyage.assigned_imo:
        rationale_parts.append("IMO matched voyage assignment")
    if voyage and voyage.assigned_mmsi and winner.mmsi == voyage.assigned_mmsi:
        rationale_parts.append("MMSI matched voyage assignment")
    if service and winner.operator and service.carrier.upper() in winner.operator.upper():
        rationale_parts.append("operator aligned with service carrier")
    if not rationale_parts:
        rationale_parts.append("best available identity completeness")
    return ScheduleAssignment(
        voyage_reference=voyage.reference if voyage else service.code if service else "unscoped",
        candidate_vessel=winner,
        confidence=confidence,
        rationale=", ".join(rationale_parts),
    )
