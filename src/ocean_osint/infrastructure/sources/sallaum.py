from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from bs4 import BeautifulSoup
from dateutil import parser

from ocean_osint.domain.models import SourceClass, SourceHealth, SourceStatus, TrackedService, TrackedVoyage, VoyageSignal
from ocean_osint.infrastructure.sources.common import first_non_empty, html_tables

SALLAUM_SERVICE_CODE = "SALLAUM_US_WEST_AFRICA"
SALLAUM_VOYAGE_CODE_RE = re.compile(r"^\d{2}[A-Z]{2}\d{2}$")
SALLAUM_VOYAGE_CODE_ANY_RE = re.compile(r"(\d{2}[A-Z]{2}\d{2})")
SALLAUM_LOADING_FIELD_RE = re.compile(r"(\d{2}[A-Z]{2}\d{2})-(cutoff|date)", re.IGNORECASE)
SALLAUM_DISCHARGE_FIELD_RE = re.compile(r"(\d{2}[A-Z]{2}\d{2})-date", re.IGNORECASE)
SALLAUM_SLASH_DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})")
SALLAUM_MONTH_NAME_RE = re.compile(
    r"(?:(?P<day>\d{1,2})\s*(?:st|nd|rd|th)?\s*"
    r"(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"(?:\s*(?P<year>\d{4}))?"
    r"|(?P<month_first>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s*"
    r"(?P<day_first>\d{1,2})(?:\s*(?P<year_first>\d{4}))?)",
    re.IGNORECASE,
)
SALLAUM_FULL_MONTH_TOKEN_RE = re.compile(
    r"(\d{1,2}(?:January|February|March|April|May|June|July|August|September|October|November|December)\d{4})",
    re.IGNORECASE,
)

MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

KNOWN_DISCHARGE_PORTS = {
    "Lagos",
    "Cotonou",
    "Lome",
    "Tema",
    "Dakar",
    "Abidjan",
    "Durban",
    "Takoradi",
    "Conakry",
    "Douala",
    "Pointe Noire",
    "Libreville",
    "Port Elizabeth",
    "Cape Town",
}
KNOWN_DISCHARGE_PORTS_LOWER = {port.lower() for port in KNOWN_DISCHARGE_PORTS}

SKIP_HEADER_TEXTS = {
    "",
    "route",
    "cut-off",
    "cutoff",
    "eta",
    "ports",
    "ports of loading",
    "ports of discharge",
    "us to west africa",
}


def _smart_date(month: int, day: int, *, observed_at: datetime) -> datetime | None:
    year = observed_at.year
    try:
        candidate = datetime(year, month, day, tzinfo=UTC)
    except ValueError:
        return None
    diff = (candidate - observed_at).days
    if diff < -90:
        candidate = candidate.replace(year=year + 1)
    elif diff > 180:
        candidate = candidate.replace(year=year - 1)
    return candidate


def _extract_first_date(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip()
    month_token = SALLAUM_FULL_MONTH_TOKEN_RE.search(text)
    if month_token:
        return month_token.group(1)
    slash_token = SALLAUM_SLASH_DATE_RE.search(text)
    if slash_token:
        return slash_token.group(0)
    month_match = SALLAUM_MONTH_NAME_RE.search(text)
    if month_match:
        return month_match.group(0)
    return text


def _safe_parse_datetime(value: str | None, *, observed_at: datetime) -> datetime | None:
    if not value:
        return None
    token = _extract_first_date(value)

    slash_match = SALLAUM_SLASH_DATE_RE.search(token)
    if slash_match:
        month = int(slash_match.group(1))
        day = int(slash_match.group(2))
        return _smart_date(month, day, observed_at=observed_at)

    month_match = SALLAUM_MONTH_NAME_RE.search(token)
    if month_match:
        month_name = (month_match.group("month") or month_match.group("month_first") or "")[:3].lower()
        month = MONTHS.get(month_name)
        day = month_match.group("day") or month_match.group("day_first")
        year = month_match.group("year") or month_match.group("year_first")
        if month and day:
            if year:
                return datetime(int(year), month, int(day), tzinfo=UTC)
            return _smart_date(month, int(day), observed_at=observed_at)

    try:
        dt = parser.parse(token)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _clean_port_name(raw: str | None) -> str | None:
    if not raw:
        return None
    text = re.sub(r"\s+", " ", raw.strip())
    lowered = text.lower()

    if lowered.startswith("lagos"):
        return "Lagos"
    if lowered.startswith("cotonou"):
        return "Cotonou"
    if lowered.startswith("lome") or lowered.startswith("lomé"):
        return "Lome"
    if lowered.startswith("tema"):
        return "Tema"
    if lowered.startswith("takoradi"):
        return "Takoradi"
    if lowered.startswith("dakar"):
        return "Dakar"
    if lowered.startswith("abidjan"):
        return "Abidjan"
    if lowered.startswith("conakry"):
        return "Conakry"
    if lowered.startswith("douala"):
        return "Douala"
    if "pointe noire" in lowered:
        return "Pointe Noire"
    if lowered.startswith("libreville"):
        return "Libreville"
    if lowered.startswith("durban"):
        return "Durban"
    if "port elizabeth" in lowered:
        return "Port Elizabeth"
    if "cape town" in lowered:
        return "Cape Town"
    if "new york" in lowered or "red hook" in lowered:
        return "New York (Red Hook)"
    if "wilmington" in lowered:
        return "Wilmington DE"
    if "south locust" in lowered:
        return "Baltimore (South Locust)"
    if "tradepoint" in lowered:
        return "Baltimore (Tradepoint)"
    if "amports" in lowered:
        return "Baltimore (Amports)"
    if "dundalk" in lowered or ("baltimore" in lowered and "south" not in lowered):
        return "Baltimore (Dundalk)"
    if "freeport" in lowered:
        return "Freeport TX"
    if "jacksonville" in lowered:
        return "Jacksonville"
    if "brunswick" in lowered:
        return "Brunswick"
    if "davisville" in lowered:
        return "Davisville"
    if "providence" in lowered:
        return "Providence"
    if "newark" in lowered:
        return "Newark"
    if "altamira" in lowered:
        return "Altamira"
    if "tuxpan" in lowered:
        return "Tuxpan"
    return None


def _flat_table_fallback(html: str, *, observed_at: datetime) -> list[dict[str, Any]]:
    rows_out: list[dict[str, Any]] = []
    for table in html_tables(html):
        for row in table:
            vessel = first_non_empty(row, "Vessel", "Ship", "Vessel Name")
            eta = _safe_parse_datetime(first_non_empty(row, "ETA", "Arrival", "Expected Arrival"), observed_at=observed_at)
            destination = first_non_empty(row, "Destination", "POD", "Port of Discharge")
            if not any([vessel, eta, destination]):
                continue
            rows_out.append(
                {
                    "vessel_name": vessel,
                    "voyage_number": None,
                    "pol_raw": None,
                    "pod_raw": destination,
                    "eta_raw": eta.isoformat() if eta else "",
                    "cutoff_raw": "",
                    "destination_etas_raw": {destination: eta.isoformat()} if destination and eta else None,
                }
            )
    return rows_out


def _matrix_rows(html: str, *, observed_at: datetime) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    schedule_table = None
    for table in soup.find_all("table"):
        text = table.get_text(" ", strip=True).lower()
        if "ports of loading" in text or "cut-off" in text or "cutoff" in text:
            schedule_table = table
            break
    if schedule_table is None:
        return []

    all_rows = schedule_table.find_all("tr")
    pol_row_idx = next(
        (i for i, row in enumerate(all_rows) if "ports of loading" in row.get_text(" ", strip=True).lower()),
        None,
    )
    if pol_row_idx is None:
        return []

    header_rows = all_rows[:pol_row_idx]
    vessel_names: list[str] = []
    voyage_to_vessel: dict[str, str] = {}

    for row in header_rows:
        for cell in row.find_all(["th", "td"]):
            text = re.sub(r"\s+", " ", cell.get_text(" ", strip=True))
            lowered = text.lower()
            if lowered in SKIP_HEADER_TEXTS or lowered.startswith(("ports of", "last updated")):
                continue
            if SALLAUM_VOYAGE_CODE_RE.match(text):
                continue
            if _safe_parse_datetime(text, observed_at=observed_at):
                continue
            if len(text) > 3 and any(character.isalpha() for character in text) and text not in vessel_names:
                vessel_names.append(text)
                cell_id = cell.get("id", "") or ""
                match = SALLAUM_VOYAGE_CODE_ANY_RE.search(cell_id)
                if match:
                    voyage_to_vessel[match.group(1)] = text

    if vessel_names:
        header_texts = []
        for row in header_rows:
            header_texts.extend(re.sub(r"\s+", " ", cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"]))
        codes = [text for text in header_texts if SALLAUM_VOYAGE_CODE_RE.match(text)]
        for index, code in enumerate(codes):
            if index < len(vessel_names) and code not in voyage_to_vessel:
                voyage_to_vessel[code] = vessel_names[index]

    if not vessel_names:
        return []

    pod_row_idx = next(
        (i for i, row in enumerate(all_rows) if "ports of discharge" in row.get_text(" ", strip=True).lower()),
        len(all_rows),
    )
    loading_rows = all_rows[pol_row_idx + 1 : pod_row_idx]
    discharge_rows = all_rows[pod_row_idx + 1 :]

    destination_etas_by_vessel: dict[str, dict[str, str]] = defaultdict(dict)
    for row in discharge_rows:
        cells = row.find_all(["th", "td"])
        if not cells:
            continue
        first_text = cells[0].get_text(" ", strip=True)
        name_match = re.match(r"^([A-Za-z\s]+?)(?:\d|$)", first_text)
        destination = _clean_port_name(name_match.group(1).strip() if name_match else first_text)
        if destination is None or destination.lower() not in KNOWN_DISCHARGE_PORTS_LOWER:
            continue

        matched_any = False
        for cell in cells[1:]:
            headers_raw = cell.get("headers", "")
            if isinstance(headers_raw, list):
                headers_raw = " ".join(headers_raw)
            headers_raw = str(headers_raw)
            if not headers_raw:
                continue
            match = SALLAUM_DISCHARGE_FIELD_RE.search(headers_raw)
            if not match:
                continue
            vessel = voyage_to_vessel.get(match.group(1))
            if not vessel:
                continue
            date_token = _extract_first_date(cell.get_text(" ", strip=True))
            if not date_token:
                continue
            destination_etas_by_vessel[vessel][destination] = date_token
            matched_any = True

        if not matched_any and len(cells) >= 1 + len(vessel_names) * 2:
            for vessel_index, vessel in enumerate(vessel_names):
                eta_cell_index = 1 + vessel_index * 2 + 1
                if eta_cell_index >= len(cells):
                    break
                date_token = _extract_first_date(cells[eta_cell_index].get_text(" ", strip=True))
                if date_token:
                    destination_etas_by_vessel[vessel][destination] = date_token

    rows_out: list[dict[str, Any]] = []
    for row in loading_rows:
        port_cell = row.find("th", class_="port-name") or row.find("th") or row.find("td")
        if port_cell is None:
            continue
        loading_port = _clean_port_name(port_cell.get_text(" ", strip=True))
        if loading_port is None:
            continue

        vessel_data: dict[str, dict[str, str]] = defaultdict(lambda: {"cutoff": "", "eta": ""})
        for cell in row.find_all("td"):
            headers_raw = cell.get("headers", "")
            if isinstance(headers_raw, list):
                headers_raw = " ".join(headers_raw)
            headers_raw = str(headers_raw)
            if headers_raw:
                match = SALLAUM_LOADING_FIELD_RE.search(headers_raw)
                if not match:
                    continue
                vessel = voyage_to_vessel.get(match.group(1))
                if not vessel:
                    continue
                field_type = match.group(2).lower()
                date_token = _extract_first_date(cell.get_text(" ", strip=True))
                if field_type == "cutoff":
                    vessel_data[vessel]["cutoff"] = date_token
                else:
                    vessel_data[vessel]["eta"] = date_token

        if not vessel_data:
            values: list[str] = []
            for cell in row.find_all("td"):
                colspan = int(cell.get("colspan", 1))
                values.append(cell.get_text(" ", strip=True))
                for _ in range(colspan - 1):
                    values.append("")
            for vessel_index, vessel in enumerate(vessel_names):
                cutoff_index = vessel_index * 2
                eta_index = cutoff_index + 1
                cutoff_value = _extract_first_date(values[cutoff_index]) if cutoff_index < len(values) else ""
                eta_value = _extract_first_date(values[eta_index]) if eta_index < len(values) else ""
                if cutoff_value or eta_value:
                    vessel_data[vessel]["cutoff"] = cutoff_value
                    vessel_data[vessel]["eta"] = eta_value

        for vessel, data in vessel_data.items():
            if not (data["cutoff"] or data["eta"]):
                continue
            rows_out.append(
                {
                    "vessel_name": vessel,
                    "voyage_number": next((code for code, name in voyage_to_vessel.items() if name == vessel), None),
                    "pol_raw": loading_port,
                    "pod_raw": "West Africa",
                    "eta_raw": data["eta"],
                    "cutoff_raw": data["cutoff"],
                    "destination_etas_raw": dict(destination_etas_by_vessel.get(vessel, {})) or None,
                }
            )
    return rows_out


def _aggregate_rows(parsed_rows: list[dict[str, Any]], *, observed_at: datetime) -> tuple[list[TrackedVoyage], list[VoyageSignal]]:
    voyages: list[TrackedVoyage] = []
    signals: list[VoyageSignal] = []
    by_vessel: dict[str, dict[str, Any]] = {}

    for row in parsed_rows:
        vessel = row.get("vessel_name")
        if not vessel:
            continue
        entry = by_vessel.setdefault(
            vessel,
            {
                "voyage_number": row.get("voyage_number"),
                "loading_ports": [],
                "loading_eta": None,
                "cutoff": None,
                "destination_etas": {},
            },
        )
        if row.get("pol_raw") and row["pol_raw"] not in entry["loading_ports"]:
            entry["loading_ports"].append(row["pol_raw"])
        if row.get("voyage_number") and not entry["voyage_number"]:
            entry["voyage_number"] = row["voyage_number"]

        loading_eta = _safe_parse_datetime(row.get("eta_raw"), observed_at=observed_at)
        if loading_eta and (entry["loading_eta"] is None or loading_eta < entry["loading_eta"]):
            entry["loading_eta"] = loading_eta

        cutoff = _safe_parse_datetime(row.get("cutoff_raw"), observed_at=observed_at)
        if cutoff and (entry["cutoff"] is None or cutoff < entry["cutoff"]):
            entry["cutoff"] = cutoff

        destination_map = row.get("destination_etas_raw") or {}
        for destination, eta_raw in destination_map.items():
            eta = _safe_parse_datetime(eta_raw, observed_at=observed_at)
            if eta:
                entry["destination_etas"][destination] = eta

    for vessel, entry in by_vessel.items():
        lagos_eta = entry["destination_etas"].get("Lagos")
        primary_eta = lagos_eta or entry["loading_eta"]
        destination_port = "Lagos" if lagos_eta else "West Africa"
        voyage_ref = entry["voyage_number"] or f"SALLAUM-{vessel}-{observed_at.date().isoformat()}"

        voyages.append(
            TrackedVoyage(
                service_code=SALLAUM_SERVICE_CODE,
                reference=voyage_ref,
                origin_port=entry["loading_ports"][0] if entry["loading_ports"] else None,
                destination_port=destination_port,
                eta=primary_eta,
            )
        )
        signals.append(
            VoyageSignal(
                source="sallaum",
                observed_at=observed_at,
                service_code=SALLAUM_SERVICE_CODE,
                destination_text=destination_port,
                eta=primary_eta,
                status="scheduled",
                metadata={
                    "vessel_name": vessel,
                    "voyage_number": entry["voyage_number"],
                    "loading_ports": entry["loading_ports"],
                    "loading_eta": entry["loading_eta"].isoformat() if entry["loading_eta"] else None,
                    "destination_etas": {
                        destination: eta.isoformat() for destination, eta in sorted(entry["destination_etas"].items())
                    },
                    "cutoff": entry["cutoff"].isoformat() if entry["cutoff"] else None,
                },
            )
        )
    return voyages, signals


def parse_schedule_page(html: str, *, observed_at: datetime | None = None) -> dict[str, Any]:
    observed_at = observed_at or datetime.now(UTC)
    links: list[str] = []

    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if "schedule" in href.lower() or href.lower().endswith(".pdf"):
            links.append(href)

    parsed_rows = _matrix_rows(html, observed_at=observed_at)
    if not parsed_rows:
        parsed_rows = _flat_table_fallback(html, observed_at=observed_at)

    voyages, signals = _aggregate_rows(parsed_rows, observed_at=observed_at)

    return {
        "service": TrackedService(
            code=SALLAUM_SERVICE_CODE,
            carrier="SALLAUM",
            origin_region="US",
            destination_region="WEST AFRICA",
            description="Parsed from public Sallaum schedules.",
        ),
        "voyages": voyages,
        "signals": signals,
        "links": sorted(set(links)),
    }


def build_health(
    *,
    last_success_at: datetime | None,
    parsed_voyages: int,
    parser_version: str = "1",
) -> SourceHealth:
    if parsed_voyages > 0:
        return SourceHealth(
            source="sallaum",
            source_class=SourceClass.PUBLIC_API_TERMS,
            source_status=SourceStatus.HEALTHY,
            last_success_at=last_success_at,
            stale_after_seconds=60 * 60 * 24 * 3,
            parser_version=parser_version,
        )
    return SourceHealth(
        source="sallaum",
        source_class=SourceClass.PUBLIC_API_TERMS,
        source_status=SourceStatus.DEGRADED,
        last_success_at=last_success_at,
        stale_after_seconds=60 * 60 * 24 * 3,
        parser_version=parser_version,
        degraded_reason="No voyages parsed from schedule page.",
    )
