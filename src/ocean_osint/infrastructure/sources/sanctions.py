from __future__ import annotations

from typing import Any

from ocean_osint.domain.models import RiskMatch, Vessel
from ocean_osint.infrastructure.sources.common import parse_csv_rows


def load_official_sanctions_csv(text: str, *, list_name: str) -> list[dict[str, Any]]:
    rows = parse_csv_rows(text)
    return [{**row, "list_name": list_name} for row in rows]


def match_vessel_against_records(
    vessel: Vessel,
    records: list[dict[str, Any]],
    *,
    source: str = "official_sanctions",
) -> list[RiskMatch]:
    matches: list[RiskMatch] = []
    vessel_name = (vessel.name or "").upper()
    for record in records:
        record_name = (record.get("name") or record.get("Name") or "").upper()
        record_imo = (record.get("imo") or record.get("IMO") or "").upper()
        record_mmsi = (record.get("mmsi") or record.get("MMSI") or "").upper()

        matched_on = None
        score = 0.0
        if vessel.imo and record_imo and vessel.imo.upper() == record_imo:
            matched_on = "imo"
            score = 1.0
        elif vessel.mmsi and record_mmsi and vessel.mmsi.upper() == record_mmsi:
            matched_on = "mmsi"
            score = 0.95
        elif vessel_name and record_name and vessel_name == record_name:
            matched_on = "name_exact"
            score = 0.75

        if matched_on:
            matches.append(
                RiskMatch(
                    source=source,
                    list_name=record["list_name"],
                    vessel_imo=vessel.imo,
                    vessel_mmsi=vessel.mmsi,
                    vessel_name=vessel.name,
                    matched_on=matched_on,
                    match_score=score,
                    evidence=record,
                )
            )
    return matches
