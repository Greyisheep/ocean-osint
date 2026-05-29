from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.engine import Connection
from sqlalchemy import text

from ocean_osint.domain.models import PortEvent
from ocean_osint.infrastructure.db.repository import insert_port_event


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


CURATED_PORT_TRAILS: tuple[PortEvent, ...] = (
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-06-21T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Veracruz",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-03T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Brunswick",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-09T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Davisville",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-14T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Baltimore (Dundalk)",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-19T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Wilmington DE",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-29T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Dakar",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-03T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Cotonou",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-04T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Lagos",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-07T12:00:00"),
        vessel_imo="9680712",
        vessel_mmsi="247341700",
        vessel_name="GRANDE ABIDJAN",
        port_name="Tema",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-06-22T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Baltimore (Dundalk)",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-10T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Dakar",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-16T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Cotonou",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-18T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Lagos",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-21T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Tema",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-09-03T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Davisville",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-09-04T12:00:00"),
        vessel_imo="9680724",
        vessel_mmsi="247341900",
        vessel_name="GRANDE DAKAR",
        port_name="Providence",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-06-25T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Tema",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-27T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Veracruz",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-04T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Brunswick",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-09T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Baltimore (Dundalk)",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-18T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Davisville",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-31T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Dakar",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-09-05T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Lagos",
        terminal="Apapa",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-09-08T12:00:00"),
        vessel_imo="9672088",
        vessel_mmsi="247341100",
        vessel_name="GRANDE LAGOS",
        port_name="Cotonou",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-07-20T12:00:00"),
        vessel_imo="9245598",
        vessel_mmsi="247065500",
        vessel_name="GRANDE PORTOGALLO",
        port_name="Davisville",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-01T12:00:00"),
        vessel_imo="9245598",
        vessel_mmsi="247065500",
        vessel_name="GRANDE PORTOGALLO",
        port_name="Tuxpan",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-21T12:00:00"),
        vessel_imo="9245598",
        vessel_mmsi="247065500",
        vessel_name="GRANDE PORTOGALLO",
        port_name="Davisville",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-25T12:00:00"),
        vessel_imo="9245598",
        vessel_mmsi="247065500",
        vessel_name="GRANDE PORTOGALLO",
        port_name="Baltimore (Dundalk)",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2025-08-29T12:00:00"),
        vessel_imo="9245598",
        vessel_mmsi="247065500",
        vessel_name="GRANDE PORTOGALLO",
        port_name="Halifax",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
    PortEvent(
        source="analyst_reference_trail",
        observed_at=_dt("2026-03-19T12:00:00"),
        vessel_imo="9672090",
        vessel_mmsi="247341300",
        vessel_name="GRANDE TEMA",
        port_name="Suape",
        event_type="observed_port_call",
        metadata={"carrier_source": "grimaldi", "reference": "manual_research_2026_03_21"},
    ),
)


def seed_curated_port_trails(*, connection: Connection) -> dict[str, int]:
    inserted = 0
    for event in CURATED_PORT_TRAILS:
        exists = connection.execute(
            text(
                """
                SELECT 1
                FROM port_event
                WHERE source = :source
                  AND observed_at = :observed_at
                  AND COALESCE(vessel_mmsi, '') = COALESCE(:vessel_mmsi, '')
                  AND COALESCE(vessel_imo, '') = COALESCE(:vessel_imo, '')
                  AND UPPER(COALESCE(vessel_name, '')) = UPPER(COALESCE(:vessel_name, ''))
                  AND UPPER(port_name) = UPPER(:port_name)
                LIMIT 1
                """
            ),
            {
                "source": event.source,
                "observed_at": event.observed_at,
                "vessel_mmsi": event.vessel_mmsi,
                "vessel_imo": event.vessel_imo,
                "vessel_name": event.vessel_name,
                "port_name": event.port_name,
            },
        ).first()
        if exists:
            continue
        insert_port_event(event, connection=connection)
        inserted += 1
    return {"seeded_port_events": inserted}
