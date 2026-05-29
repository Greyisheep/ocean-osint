from __future__ import annotations

from typing import Any

from sqlalchemy.engine import Engine

from ocean_osint.application.services.ports import coordinates_for_port
from ocean_osint.infrastructure.db.repository import get_port_event_history_for_vessel, get_vessel_track


def _normalize_ais_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "lat": point["latitude"],
            "lng": point["longitude"],
            "ts": point["observed_at"],
            "source": point.get("source") or "ais",
            "kind": "ais_position",
        }
        for point in points
        if point.get("latitude") is not None and point.get("longitude") is not None
    ]


def _normalize_port_event_points(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    last_key: tuple[float, float] | None = None
    for event in events:
        coords = coordinates_for_port(event.get("port_name"))
        if not coords:
            continue
        key = (round(float(coords["latitude"]), 4), round(float(coords["longitude"]), 4))
        if key == last_key:
            continue
        last_key = key
        points.append(
            {
                "lat": float(coords["latitude"]),
                "lng": float(coords["longitude"]),
                "ts": event.get("observed_at"),
                "source": event.get("source") or "port_event",
                "kind": "port_event",
                "port_name": coords["name"],
                "event_type": event.get("event_type"),
            }
        )
    return points


def build_vessel_history_track(
    *,
    vessel_mmsi: str | None = None,
    vessel_imo: str | None = None,
    vessel_name: str | None = None,
    hours_back: int = 168,
    limit: int = 2000,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    ais_points = _normalize_ais_points(
        get_vessel_track(
            vessel_mmsi=vessel_mmsi,
            vessel_imo=vessel_imo,
            vessel_name=vessel_name,
            hours_back=hours_back,
            limit=limit,
            engine=engine,
        )
    )
    if len(ais_points) > 1:
        return ais_points

    port_event_points = _normalize_port_event_points(
        get_port_event_history_for_vessel(
            vessel_mmsi=vessel_mmsi,
            vessel_imo=vessel_imo,
            vessel_name=vessel_name,
            limit=min(limit, 100),
            engine=engine,
        )
    )
    if not port_event_points:
        return ais_points

    if not ais_points:
        return port_event_points

    last_ais = ais_points[-1]
    last_port = port_event_points[-1]
    if (
        round(float(last_ais["lat"]), 4) == round(float(last_port["lat"]), 4)
        and round(float(last_ais["lng"]), 4) == round(float(last_port["lng"]), 4)
    ):
        return port_event_points
    return port_event_points + ais_points
