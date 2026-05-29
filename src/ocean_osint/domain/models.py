from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SourceClass(StrEnum):
    OPEN_DATA = "open_data"
    PUBLIC_API_TERMS = "public_api_terms"
    NONCOMMERCIAL_OR_LICENSE_LIMITED = "noncommercial_or_license_limited"
    ANALYST_REFERENCE_ONLY = "analyst_reference_only"


class SourceStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    STALE = "stale"
    MANUAL = "manual"
    DISABLED = "disabled"


class ClaimType(StrEnum):
    BOUND_FOR_LAGOS = "bound_for_lagos"
    ARRIVED_PTML = "arrived_ptml"
    WENT_DARK = "went_dark"
    WATCHLIST_MATCH = "watchlist_match"
    LATE_ARRIVAL = "late_arrival"
    SCHEDULE_STALE = "schedule_stale"
    DESTINATION_CHANGED = "destination_changed"
    BERTHED = "berthed"


class EvidenceType(StrEnum):
    AIS_RAW = "ais_raw"
    AIS_POSITION = "ais_position"
    SCHEDULE_SNAPSHOT = "schedule_snapshot"
    PORT_SNAPSHOT = "port_snapshot"
    SANCTIONS_RECORD = "sanctions_record"
    ANALYST_NOTE = "analyst_note"


class CargoSignal(StrEnum):
    RORO = "roro"
    CONTAINER = "container"
    BULK = "bulk"
    UNKNOWN = "unknown"


class BaseDomainModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)


class Vessel(BaseDomainModel):
    imo: str | None = None
    mmsi: str | None = None
    callsign: str | None = None
    name: str | None = None
    aliases: list[str] = Field(default_factory=list)
    flag: str | None = None
    operator: str | None = None
    vessel_type: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("imo", "mmsi", "callsign", mode="before")
    @classmethod
    def normalize_identifiers(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip().upper()
        return text or None

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = " ".join(str(value).strip().upper().split())
        return text or None


class TrackedService(BaseDomainModel):
    code: str
    carrier: str
    origin_region: str | None = None
    destination_region: str | None = None
    cargo_signal: CargoSignal = CargoSignal.UNKNOWN
    description: str | None = None


class TrackedVoyage(BaseDomainModel):
    service_code: str | None = None
    reference: str
    origin_port: str | None = None
    destination_port: str | None = None
    eta: datetime | None = None
    assigned_imo: str | None = None
    assigned_mmsi: str | None = None


class TrackingCase(BaseDomainModel):
    case_id: str
    title: str
    tracked_service_code: str | None = None
    tracked_voyage_reference: str | None = None
    tracked_imo: str | None = None
    tracked_mmsi: str | None = None
    status: str = "open"
    notes: str | None = None


class VoyageSignal(BaseDomainModel):
    source: str
    observed_at: datetime
    vessel_imo: str | None = None
    vessel_mmsi: str | None = None
    service_code: str | None = None
    destination_text: str | None = None
    eta: datetime | None = None
    status: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PositionReport(BaseDomainModel):
    source: str
    timestamp: datetime
    vessel_imo: str | None = None
    vessel_mmsi: str | None = None
    vessel_name: str | None = None
    latitude: float
    longitude: float
    speed_knots: float | None = None
    course_degrees: float | None = None
    heading_degrees: float | None = None
    nav_status: str | None = None
    destination_text: str | None = None


class PortEvent(BaseDomainModel):
    source: str
    observed_at: datetime
    vessel_imo: str | None = None
    vessel_mmsi: str | None = None
    vessel_name: str | None = None
    port_name: str
    terminal: str | None = None
    event_type: str
    eta: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RiskMatch(BaseDomainModel):
    source: str
    list_name: str
    vessel_imo: str | None = None
    vessel_mmsi: str | None = None
    vessel_name: str | None = None
    matched_on: str
    match_score: float = 1.0
    evidence: dict[str, Any] = Field(default_factory=dict)


class Claim(BaseDomainModel):
    claim_type: ClaimType
    subject_type: str
    subject_ref: str
    confidence: float = Field(ge=0.0, le=1.0)
    source: str
    observed_at: datetime
    details: dict[str, Any] = Field(default_factory=dict)


class EvidenceLink(BaseDomainModel):
    claim_ref: str
    evidence_type: EvidenceType
    source: str
    raw_ref: str | None = None
    description: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceHealth(BaseDomainModel):
    source: str
    source_class: SourceClass
    source_status: SourceStatus
    last_success_at: datetime | None = None
    stale_after_seconds: int = 0
    parser_version: str | None = None
    degraded_reason: str | None = None

    def is_stale(self, now: datetime) -> bool:
        if not self.last_success_at or self.stale_after_seconds <= 0:
            return False
        delta = now - self.last_success_at
        return delta.total_seconds() > self.stale_after_seconds


class RawIngestRecord(BaseDomainModel):
    source: str
    source_class: SourceClass
    observed_at: datetime | None = None
    received_at: datetime
    payload_format: str
    payload_hash: str | None = None
    payload: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ScheduleAssignment(BaseDomainModel):
    voyage_reference: str
    candidate_vessel: Vessel
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
