"""Scrape / fetch vessel track history from open internet sources.

Supported backends (tried in order, first success wins):
1. VesselFinder free embed page (public, no key needed)
2. MarineTraffic public vessel page (public, no key needed)

Both return recent position breadcrumbs that can be ingested as ais_position rows.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ocean_osint.domain.models import PositionReport, RawIngestRecord, SourceClass
from ocean_osint.infrastructure.sources.common import payload_hash

logger = logging.getLogger(__name__)

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _safe_float(value: Any) -> float | None:
    try:
        result = float(value)
        return result if not (result != result) else None  # NaN check
    except (TypeError, ValueError):
        return None


def _parse_iso(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError:
        return None


def _scrape_vesselfinder(mmsi: str, *, timeout: int = 20) -> list[dict[str, Any]]:
    """Try to extract position data from VesselFinder's public pages."""
    url = f"https://www.vesselfinder.com/vessels/details/{mmsi}"
    try:
        response = httpx.get(url, headers=_BROWSER_HEADERS, timeout=timeout, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.debug("VesselFinder fetch failed for MMSI %s: %s", mmsi, exc)
        return []

    positions: list[dict[str, Any]] = []
    soup = BeautifulSoup(response.text, "html.parser")

    for script in soup.find_all("script"):
        text = script.string or ""
        for match in re.finditer(
            r'\{[^{}]*"lat"\s*:\s*(-?[\d.]+)[^{}]*"lon"\s*:\s*(-?[\d.]+)[^{}]*\}',
            text,
        ):
            raw = match.group(0)
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            lat = _safe_float(obj.get("lat"))
            lon = _safe_float(obj.get("lon"))
            if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                positions.append({
                    "latitude": lat,
                    "longitude": lon,
                    "speed_knots": _safe_float(obj.get("speed")),
                    "course_degrees": _safe_float(obj.get("course")),
                    "heading_degrees": _safe_float(obj.get("heading")),
                    "timestamp": _parse_iso(obj.get("timestamp") or obj.get("time")),
                    "source_detail": "vesselfinder",
                })

    for match in re.finditer(
        r'\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*(?:,\s*[\d.]+)?\s*\]',
        response.text,
    ):
        lat = _safe_float(match.group(1))
        lon = _safe_float(match.group(2))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            if not any(
                abs(p["latitude"] - lat) < 0.0001 and abs(p["longitude"] - lon) < 0.0001
                for p in positions
            ):
                positions.append({
                    "latitude": lat,
                    "longitude": lon,
                    "speed_knots": None,
                    "course_degrees": None,
                    "heading_degrees": None,
                    "timestamp": None,
                    "source_detail": "vesselfinder",
                })

    return positions


def _scrape_marinetraffic(mmsi: str, *, timeout: int = 20) -> list[dict[str, Any]]:
    """Try to extract position data from MarineTraffic's public pages."""
    url = f"https://www.marinetraffic.com/en/ais/details/ships/mmsi:{mmsi}"
    try:
        response = httpx.get(url, headers=_BROWSER_HEADERS, timeout=timeout, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.debug("MarineTraffic fetch failed for MMSI %s: %s", mmsi, exc)
        return []

    positions: list[dict[str, Any]] = []
    for match in re.finditer(
        r'"latitude"\s*:\s*(-?[\d.]+)\s*,\s*"longitude"\s*:\s*(-?[\d.]+)',
        response.text,
    ):
        lat = _safe_float(match.group(1))
        lon = _safe_float(match.group(2))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            if not any(
                abs(p["latitude"] - lat) < 0.0001 and abs(p["longitude"] - lon) < 0.0001
                for p in positions
            ):
                positions.append({
                    "latitude": lat,
                    "longitude": lon,
                    "speed_knots": None,
                    "course_degrees": None,
                    "heading_degrees": None,
                    "timestamp": None,
                    "source_detail": "marinetraffic",
                })

    for match in re.finditer(
        r'\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*(?:,\s*[\d.]+)?\s*\]',
        response.text,
    ):
        lat = _safe_float(match.group(1))
        lon = _safe_float(match.group(2))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            if not any(
                abs(p["latitude"] - lat) < 0.0001 and abs(p["longitude"] - lon) < 0.0001
                for p in positions
            ):
                positions.append({
                    "latitude": lat,
                    "longitude": lon,
                    "speed_knots": None,
                    "course_degrees": None,
                    "heading_degrees": None,
                    "timestamp": None,
                    "source_detail": "marinetraffic",
                })

    return positions


def scrape_vessel_positions(mmsi: str, *, timeout: int = 20) -> list[dict[str, Any]]:
    """Try all scrapers and return combined unique positions."""
    all_positions: list[dict[str, Any]] = []
    seen: set[tuple[float, float]] = set()
    for scraper in (_scrape_vesselfinder, _scrape_marinetraffic):
        try:
            for pos in scraper(mmsi, timeout=timeout):
                key = (round(pos["latitude"], 4), round(pos["longitude"], 4))
                if key not in seen:
                    seen.add(key)
                    all_positions.append(pos)
        except Exception as exc:
            logger.debug("Scraper %s failed for MMSI %s: %s", scraper.__name__, mmsi, exc)
    return all_positions


def normalize_scraped_positions(
    positions: list[dict[str, Any]],
    *,
    mmsi: str,
    received_at: datetime | None = None,
) -> list[dict[str, Any]]:
    """Convert scraped positions into raw + PositionReport pairs for ingestion."""
    received_at = received_at or datetime.now(UTC)
    results: list[dict[str, Any]] = []
    for pos in positions:
        ts = pos.get("timestamp") or received_at
        source_detail = pos.get("source_detail", "scraped")
        raw_text = json.dumps(pos, default=str, sort_keys=True)
        raw = RawIngestRecord(
            source=f"scraped_{source_detail}",
            source_class=SourceClass.ANALYST_REFERENCE_ONLY,
            observed_at=ts,
            received_at=received_at,
            payload_format="json",
            payload_hash=payload_hash(raw_text),
            payload=raw_text,
            metadata={"mmsi": mmsi, "scraper": source_detail},
        )
        report = PositionReport(
            source=f"scraped_{source_detail}",
            timestamp=ts,
            vessel_mmsi=mmsi,
            latitude=pos["latitude"],
            longitude=pos["longitude"],
            speed_knots=pos.get("speed_knots"),
            course_degrees=pos.get("course_degrees"),
            heading_degrees=pos.get("heading_degrees"),
        )
        results.append({"raw": raw, "position": report})
    return results
