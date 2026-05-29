from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from bs4 import BeautifulSoup

from ocean_osint.domain.models import SourceClass, SourceHealth, SourceStatus, TrackedService, VoyageSignal

VESSEL_PATTERN = re.compile(r"\b(?:GREAT|GRANDE)\s+[A-Z]+\b")


def parse_public_context(html: str, *, observed_at: datetime | None = None) -> dict[str, Any]:
    observed_at = observed_at or datetime.now(UTC)
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True).upper()
    vessel_names = sorted(set(VESSEL_PATTERN.findall(text)))
    lagos_relevant = "LAGOS" in text or "PTML" in text

    signals: list[VoyageSignal] = []
    if lagos_relevant:
        for vessel in vessel_names or ["UNKNOWN"]:
            signals.append(
                VoyageSignal(
                    source="grimaldi",
                    observed_at=observed_at,
                    service_code="GRIMALDI_WEST_AFRICA",
                    destination_text="LAGOS / PTML",
                    status="context",
                    metadata={"vessel_name": vessel},
                )
            )

    return {
        "service": TrackedService(
            code="GRIMALDI_WEST_AFRICA",
            carrier="GRIMALDI",
            origin_region="US",
            destination_region="WEST AFRICA",
            description="Parsed from public Grimaldi context pages.",
        ),
        "signals": signals,
        "vessel_names": vessel_names,
        "lagos_relevant": lagos_relevant,
    }


def build_health(*, last_success_at: datetime | None, lagos_relevant: bool, parser_version: str = "1") -> SourceHealth:
    return SourceHealth(
        source="grimaldi",
        source_class=SourceClass.PUBLIC_API_TERMS,
        source_status=SourceStatus.HEALTHY if lagos_relevant else SourceStatus.DEGRADED,
        last_success_at=last_success_at,
        stale_after_seconds=60 * 60 * 24 * 7,
        parser_version=parser_version,
        degraded_reason=None if lagos_relevant else "No Lagos or PTML context found in parsed page.",
    )
