from __future__ import annotations

from typing import Any

from sqlalchemy.engine import Engine

from ocean_osint.infrastructure.db.repository import get_case_timeline, get_source_health, get_tracking_case


def case_snapshot(case_id: str, *, engine: Engine | None = None) -> dict[str, Any]:
    case = get_tracking_case(case_id, engine=engine)
    timeline = get_case_timeline(case_id, engine=engine)
    return {
        "case": case,
        "timeline": timeline,
        "source_health": get_source_health(engine=engine),
    }
