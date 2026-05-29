from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pyais import decode

from ocean_osint.domain.models import PositionReport, RawIngestRecord, SourceClass
from ocean_osint.infrastructure.sources.common import payload_hash


def decode_nmea_sentence(
    sentence: str,
    *,
    received_at: datetime | None = None,
    source: str = "local_ais",
) -> dict[str, Any]:
    received_at = received_at or datetime.now(UTC)
    message = decode(sentence)
    raw = RawIngestRecord(
        source=source,
        source_class=SourceClass.PUBLIC_API_TERMS,
        observed_at=received_at,
        received_at=received_at,
        payload_format="nmea_aivdm",
        payload_hash=payload_hash(sentence),
        payload=sentence,
    )
    as_dict = message.asdict()
    position = None
    if "lat" in as_dict and "lon" in as_dict:
        position = PositionReport(
            source=source,
            timestamp=received_at,
            vessel_mmsi=str(as_dict.get("mmsi") or ""),
            latitude=float(as_dict["lat"]),
            longitude=float(as_dict["lon"]),
            speed_knots=float(as_dict.get("speed")) if as_dict.get("speed") is not None else None,
            course_degrees=float(as_dict.get("course")) if as_dict.get("course") is not None else None,
            heading_degrees=float(as_dict.get("heading")) if as_dict.get("heading") is not None else None,
            nav_status=str(as_dict.get("status")) if as_dict.get("status") is not None else None,
        )
    return {"raw": raw, "decoded": as_dict, "position": position}
