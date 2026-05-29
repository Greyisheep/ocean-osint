from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PortReference:
    name: str
    latitude: float
    longitude: float
    country: str
    aliases: tuple[str, ...] = ()


PORT_REFERENCES: tuple[PortReference, ...] = (
    PortReference("Lagos", 6.4310, 3.3873, "Nigeria", ("LAGOS / PTML", "PTML", "TIN CAN", "TINCAN", "APAPA", "NGLOS")),
    PortReference("Cotonou", 6.3572, 2.4397, "Benin"),
    PortReference("Lome", 6.1375, 1.2897, "Togo", ("LOMÉ",)),
    PortReference("Tema", 5.6500, -0.0167, "Ghana"),
    PortReference("Takoradi", 4.8920, -1.7554, "Ghana"),
    PortReference("Dakar", 14.6928, -17.4467, "Senegal"),
    PortReference("Porto Grande", 16.8947, -24.9875, "Cape Verde", ("MINDELO", "PORTO GRANDE / MINDELO", "CVMIN")),
    PortReference("Abidjan", 5.3097, -4.0127, "Ivory Coast"),
    PortReference("Conakry", 9.5092, -13.7122, "Guinea"),
    PortReference("Douala", 4.0483, 9.7043, "Cameroon"),
    PortReference("Pointe Noire", -4.7847, 11.8460, "Congo"),
    PortReference("Libreville", 0.3901, 9.4544, "Gabon"),
    PortReference("Durban", -29.8713, 31.0262, "South Africa"),
    PortReference("Port Elizabeth", -33.9617, 25.6200, "South Africa"),
    PortReference("Cape Town", -33.9180, 18.4219, "South Africa"),
    PortReference("New York (Red Hook)", 40.6765, -74.0179, "USA", ("NEW YORK", "RED HOOK")),
    PortReference("Baltimore (Dundalk)", 39.2498, -76.5292, "USA", ("BALTIMORE", "DUNDALK")),
    PortReference("Baltimore (Amports)", 39.2522, -76.5315, "USA", ("AMPORTS",)),
    PortReference("Baltimore (South Locust)", 39.2659, -76.5980, "USA", ("SOUTH LOCUST",)),
    PortReference("Baltimore (Tradepoint)", 39.2208, -76.4463, "USA", ("TRADEPOINT",)),
    PortReference("Jacksonville", 30.3897, -81.4408, "USA"),
    PortReference("Brunswick", 31.1499, -81.4965, "USA"),
    PortReference("Freeport TX", 28.9493, -95.3138, "USA", ("FREEPORT",)),
    PortReference("Davisville", 41.5770, -71.4110, "USA"),
    PortReference("Providence", 41.8070, -71.4023, "USA"),
    PortReference("Halifax", 44.6488, -63.5752, "Canada"),
    PortReference("Wilmington DE", 39.7150, -75.5280, "USA", ("WILMINGTON",)),
    PortReference("Newark", 40.6844, -74.1426, "USA"),
    PortReference("Altamira", 22.4034, -97.8714, "Mexico"),
    PortReference("Tuxpan", 20.9552, -97.3467, "Mexico"),
    PortReference("Veracruz", 19.2013, -96.1342, "Mexico"),
    PortReference("Suape", -8.3931, -34.9605, "Brazil"),
)


def _normalize_lookup(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip().upper()


PORT_LOOKUP: dict[str, PortReference] = {}
for port in PORT_REFERENCES:
    for alias in (port.name, *port.aliases):
        PORT_LOOKUP[_normalize_lookup(alias)] = port


def port_reference(name: str | None) -> PortReference | None:
    if not name:
        return None
    normalized = _normalize_lookup(name)
    if normalized in PORT_LOOKUP:
        return PORT_LOOKUP[normalized]
    for alias, port in PORT_LOOKUP.items():
        if alias and alias in normalized:
            return port
    return None


def all_ports() -> list[PortReference]:
    return list(PORT_REFERENCES)


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_nm = 3440.065
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return radius_nm * c


def nearest_port(latitude: float | None, longitude: float | None) -> dict[str, float | str] | None:
    if latitude is None or longitude is None:
        return None
    ranked = sorted(
        (
            (
                port,
                haversine_nm(latitude, longitude, port.latitude, port.longitude),
            )
            for port in PORT_REFERENCES
        ),
        key=lambda item: item[1],
    )
    if not ranked:
        return None
    port, distance_nm = ranked[0]
    return {
        "name": port.name,
        "latitude": port.latitude,
        "longitude": port.longitude,
        "country": port.country,
        "distance_nm": round(distance_nm, 1),
    }


def coordinates_for_port(name: str | None) -> dict[str, float | str] | None:
    port = port_reference(name)
    if port is None:
        return None
    return {
        "name": port.name,
        "latitude": port.latitude,
        "longitude": port.longitude,
        "country": port.country,
    }
