from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any


EARTH_RADIUS_NM = 3440.065

MAX_PLAUSIBLE_SPEED_KNOTS = 50.0

POSITION_LOOP_THRESHOLD_M = 10.0

MAX_DEAD_RECKON_HOURS = 48.0

CONFIDENCE_HALFLIFE_HOURS = 6.0


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return EARTH_RADIUS_NM * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return haversine_nm(lat1, lon1, lat2, lon2) * 1852.0


def dead_reckon(
    latitude: float,
    longitude: float,
    course_degrees: float | None,
    speed_knots: float | None,
    elapsed_hours: float,
    *,
    max_hours: float = MAX_DEAD_RECKON_HOURS,
) -> dict[str, Any] | None:
    """Project a position forward using last known course and speed.

    Returns None if inputs are insufficient or projection would exceed max_hours.
    Uses rhumb-line (constant bearing) projection which is accurate enough
    for the distances and time windows involved in AIS gap filling.
    """
    if speed_knots is None or speed_knots < 0.5:
        return None
    if course_degrees is None:
        return None
    if elapsed_hours <= 0 or elapsed_hours > max_hours:
        return None

    distance_nm = speed_knots * elapsed_hours
    bearing_rad = math.radians(course_degrees)
    lat_rad = math.radians(latitude)
    lon_rad = math.radians(longitude)

    angular_distance = distance_nm / EARTH_RADIUS_NM

    new_lat_rad = lat_rad + angular_distance * math.cos(bearing_rad)

    new_lat_rad = max(min(new_lat_rad, math.radians(89.9)), math.radians(-89.9))

    dphi = math.log(math.tan(new_lat_rad / 2 + math.pi / 4) / math.tan(lat_rad / 2 + math.pi / 4))
    q = angular_distance * math.cos(bearing_rad) / dphi if abs(dphi) > 1e-12 else math.cos(lat_rad)
    new_lon_rad = lon_rad + angular_distance * math.sin(bearing_rad) / q

    new_lat = math.degrees(new_lat_rad)
    new_lon = math.degrees(new_lon_rad)
    if new_lon > 180:
        new_lon -= 360
    elif new_lon < -180:
        new_lon += 360

    return {
        "latitude": round(new_lat, 6),
        "longitude": round(new_lon, 6),
        "projected_distance_nm": round(distance_nm, 1),
        "elapsed_hours": round(elapsed_hours, 2),
    }


def great_circle_interpolate(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    fraction: float,
) -> dict[str, float]:
    """Interpolate along a great circle between two points.

    fraction=0.0 returns point 1, fraction=1.0 returns point 2.
    """
    fraction = max(0.0, min(1.0, fraction))

    phi1, lam1 = math.radians(lat1), math.radians(lon1)
    phi2, lam2 = math.radians(lat2), math.radians(lon2)

    dphi = phi2 - phi1
    dlam = lam2 - lam1
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    delta = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    if delta < 1e-10:
        return {"latitude": round(lat1, 6), "longitude": round(lon1, 6)}

    sin_delta = math.sin(delta)
    a_coeff = math.sin((1 - fraction) * delta) / sin_delta
    b_coeff = math.sin(fraction * delta) / sin_delta

    x = a_coeff * math.cos(phi1) * math.cos(lam1) + b_coeff * math.cos(phi2) * math.cos(lam2)
    y = a_coeff * math.cos(phi1) * math.sin(lam1) + b_coeff * math.cos(phi2) * math.sin(lam2)
    z = a_coeff * math.sin(phi1) + b_coeff * math.sin(phi2)

    new_lat = math.degrees(math.atan2(z, math.sqrt(x * x + y * y)))
    new_lon = math.degrees(math.atan2(y, x))

    return {"latitude": round(new_lat, 6), "longitude": round(new_lon, 6)}


def estimate_position_from_track(
    track: list[dict[str, Any]],
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Estimate current position from the most recent track point via dead reckoning.

    Returns dict with latitude, longitude, method, confidence, and elapsed_hours,
    or None if dead reckoning is not possible.
    """
    if not track:
        return None

    by_time = sorted(track, key=lambda p: p.get("observed_at") or p.get("timestamp") or datetime.min, reverse=True)
    latest = by_time[0]

    ts = latest.get("observed_at") or latest.get("timestamp")
    lat = latest.get("latitude")
    lon = latest.get("longitude")
    if ts is None or lat is None or lon is None:
        return None

    if hasattr(ts, "timestamp"):
        elapsed_hours = (now - ts).total_seconds() / 3600
    else:
        return None

    if elapsed_hours <= 0:
        return {
            "latitude": lat,
            "longitude": lon,
            "method": "last_known",
            "confidence": 1.0,
            "elapsed_hours": 0.0,
        }

    course = latest.get("course_degrees") or latest.get("course")
    speed = latest.get("speed_knots") or latest.get("speed")

    projected = dead_reckon(lat, lon, course, speed, elapsed_hours)
    if projected:
        confidence = position_confidence(elapsed_hours)
        return {
            "latitude": projected["latitude"],
            "longitude": projected["longitude"],
            "method": "dead_reckoning",
            "confidence": round(confidence, 3),
            "elapsed_hours": round(elapsed_hours, 2),
            "from_position": {"latitude": lat, "longitude": lon},
            "course_degrees": course,
            "speed_knots": speed,
        }

    return None


def estimate_position_from_voyage(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    departure_time: datetime,
    arrival_time: datetime,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Interpolate position along a great-circle route based on voyage timing."""
    total_seconds = (arrival_time - departure_time).total_seconds()
    if total_seconds <= 0:
        return None

    elapsed_seconds = (now - departure_time).total_seconds()
    fraction = elapsed_seconds / total_seconds
    fraction = max(0.0, min(1.0, fraction))

    point = great_circle_interpolate(origin_lat, origin_lon, dest_lat, dest_lon, fraction)

    base_confidence = 0.4
    if 0.1 <= fraction <= 0.9:
        base_confidence = 0.3
    else:
        base_confidence = 0.5

    return {
        "latitude": point["latitude"],
        "longitude": point["longitude"],
        "method": "voyage_interpolation",
        "confidence": round(base_confidence, 3),
        "voyage_fraction": round(fraction, 3),
    }


def position_confidence(elapsed_hours: float) -> float:
    """Compute confidence score for a projected position.

    Decays exponentially with a half-life of CONFIDENCE_HALFLIFE_HOURS.
    """
    if elapsed_hours <= 0:
        return 1.0
    return math.pow(0.5, elapsed_hours / CONFIDENCE_HALFLIFE_HOURS)


def detect_impossible_speed(
    positions: list[dict[str, Any]],
    *,
    max_speed_knots: float = MAX_PLAUSIBLE_SPEED_KNOTS,
) -> list[dict[str, Any]]:
    """Detect consecutive position pairs that imply impossible vessel speeds.

    Returns a list of anomaly dicts for each suspicious pair.
    """
    if len(positions) < 2:
        return []

    by_time = sorted(
        positions,
        key=lambda p: p.get("observed_at") or p.get("timestamp") or datetime.min,
    )

    anomalies: list[dict[str, Any]] = []
    for i in range(len(by_time) - 1):
        p1, p2 = by_time[i], by_time[i + 1]
        t1 = p1.get("observed_at") or p1.get("timestamp")
        t2 = p2.get("observed_at") or p2.get("timestamp")
        lat1, lon1 = p1.get("latitude"), p1.get("longitude")
        lat2, lon2 = p2.get("latitude"), p2.get("longitude")

        if any(v is None for v in (t1, t2, lat1, lon1, lat2, lon2)):
            continue

        dt_hours = (t2 - t1).total_seconds() / 3600
        if dt_hours <= 0:
            continue

        distance = haversine_nm(lat1, lon1, lat2, lon2)
        implied_speed = distance / dt_hours

        if implied_speed > max_speed_knots:
            anomalies.append({
                "code": "impossible_speed",
                "label": f"Implied speed {implied_speed:.0f} kn exceeds {max_speed_knots:.0f} kn maximum",
                "implied_speed_knots": round(implied_speed, 1),
                "distance_nm": round(distance, 1),
                "time_gap_hours": round(dt_hours, 2),
                "from": {"latitude": lat1, "longitude": lon1, "timestamp": t1.isoformat() if hasattr(t1, "isoformat") else str(t1)},
                "to": {"latitude": lat2, "longitude": lon2, "timestamp": t2.isoformat() if hasattr(t2, "isoformat") else str(t2)},
            })

    return anomalies


def detect_position_loop(
    positions: list[dict[str, Any]],
    *,
    threshold_meters: float = POSITION_LOOP_THRESHOLD_M,
    min_repeats: int = 5,
) -> list[dict[str, Any]]:
    """Detect vessels reporting the exact same coordinates repeatedly.

    A common AIS spoofing signature where the transponder reports a fixed
    position while the vessel is actually moving.
    """
    if len(positions) < min_repeats:
        return []

    by_time = sorted(
        positions,
        key=lambda p: p.get("observed_at") or p.get("timestamp") or datetime.min,
    )

    anomalies: list[dict[str, Any]] = []
    run_start = 0
    for i in range(1, len(by_time)):
        p0 = by_time[run_start]
        pi = by_time[i]
        lat0, lon0 = p0.get("latitude"), p0.get("longitude")
        lati, loni = pi.get("latitude"), pi.get("longitude")

        if lat0 is None or lon0 is None or lati is None or loni is None:
            run_start = i
            continue

        dist = _haversine_meters(lat0, lon0, lati, loni)
        if dist > threshold_meters:
            run_length = i - run_start
            if run_length >= min_repeats:
                t_start = p0.get("observed_at") or p0.get("timestamp")
                t_end = by_time[i - 1].get("observed_at") or by_time[i - 1].get("timestamp")
                anomalies.append({
                    "code": "position_loop",
                    "label": f"Vessel reported same position {run_length} times over {_format_duration(t_start, t_end)}",
                    "repeat_count": run_length,
                    "latitude": lat0,
                    "longitude": lon0,
                    "start": t_start.isoformat() if hasattr(t_start, "isoformat") else str(t_start),
                    "end": t_end.isoformat() if hasattr(t_end, "isoformat") else str(t_end),
                })
            run_start = i

    run_length = len(by_time) - run_start
    if run_length >= min_repeats:
        p0 = by_time[run_start]
        t_start = p0.get("observed_at") or p0.get("timestamp")
        t_end = by_time[-1].get("observed_at") or by_time[-1].get("timestamp")
        anomalies.append({
            "code": "position_loop",
            "label": f"Vessel reported same position {run_length} times over {_format_duration(t_start, t_end)}",
            "repeat_count": run_length,
            "latitude": p0.get("latitude"),
            "longitude": p0.get("longitude"),
            "start": t_start.isoformat() if hasattr(t_start, "isoformat") else str(t_start),
            "end": t_end.isoformat() if hasattr(t_end, "isoformat") else str(t_end),
        })

    return anomalies


def _format_duration(start: datetime | None, end: datetime | None) -> str:
    if not start or not end or not hasattr(start, "timestamp") or not hasattr(end, "timestamp"):
        return "unknown duration"
    delta = end - start
    hours = delta.total_seconds() / 3600
    if hours < 1:
        return f"{delta.total_seconds() / 60:.0f}m"
    if hours < 24:
        return f"{hours:.1f}h"
    return f"{hours / 24:.1f}d"


def validate_position_report(
    positions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run all position anomaly detectors and return combined anomaly list."""
    anomalies: list[dict[str, Any]] = []
    anomalies.extend(detect_impossible_speed(positions))
    anomalies.extend(detect_position_loop(positions))
    return anomalies
