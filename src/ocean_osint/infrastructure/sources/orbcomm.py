from __future__ import annotations

import gzip
import json
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any

import httpx

from ocean_osint.domain.models import PositionReport, RawIngestRecord, SourceClass, Vessel, VoyageSignal
from ocean_osint.infrastructure.sources.common import ensure_utc, payload_hash
from ocean_osint.settings import AppSettings, get_settings

DEFAULT_BASE_URL = "https://globalais3.orbcomm.net/api/v3_0"
DEFAULT_TIMEOUT_SECONDS = 40
DEFAULT_MAX_CALLS_PER_HOUR = 10
DEFAULT_LIST_PREFIX = "ocean_osint"


class OrbcommError(RuntimeError):
    """Base exception for ORBCOMM adapter errors."""


class OrbcommRateLimitError(OrbcommError):
    """Raised when ORBCOMM rate limits should prevent a request."""


@dataclass(slots=True)
class _AuthState:
    api_key: str
    issued_at: datetime


_AUTH_CACHE: dict[str, _AuthState] = {}
_REQUEST_LOGS: dict[str, deque[datetime]] = {}
_LIST_CACHE: dict[tuple[str, str], tuple[str, ...]] = {}
_CACHE_LOCK = Lock()


def _settings_value(settings: AppSettings, name: str, default: Any) -> Any:
    return getattr(settings, name, default)


def _auth_key(settings: AppSettings) -> str:
    return f"{_settings_value(settings, 'orbcomm_api_url', DEFAULT_BASE_URL).rstrip('/')}|{_settings_value(settings, 'orbcomm_username', '') or ''}"


def _base_url(settings: AppSettings) -> str:
    return str(_settings_value(settings, "orbcomm_api_url", DEFAULT_BASE_URL)).rstrip("/")


def orbcomm_enabled(settings: AppSettings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(_settings_value(settings, "orbcomm_username", None) and _settings_value(settings, "orbcomm_password", None))


def normalize_identifier_list(values: Iterable[str | None]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if text and text not in seen:
            seen.add(text)
            normalized.append(text)
    return normalized


def priority_vessel_names(settings: AppSettings | None = None) -> set[str]:
    settings = settings or get_settings()
    raw = str(_settings_value(settings, "orbcomm_priority_vessels", "") or "")
    return {item.strip().upper() for item in raw.split(",") if item.strip()}


def _client(settings: AppSettings) -> httpx.Client:
    return httpx.Client(
        timeout=_settings_value(settings, "orbcomm_request_timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
        headers={"User-Agent": _settings_value(settings, "http_user_agent", "open-maritime-osint/0.1")},
        follow_redirects=True,
    )


def _parse_datetime(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return ensure_utc(datetime.fromisoformat(text))
    except ValueError:
        return None


def _json_error(response: httpx.Response) -> tuple[str | None, str | None]:
    try:
        payload = response.json()
    except ValueError:
        return None, response.text.strip() or None
    if not isinstance(payload, dict):
        return None, None
    return payload.get("errorTag"), payload.get("errorDescription")


def _record_request(settings: AppSettings) -> None:
    key = _auth_key(settings)
    now = datetime.now(UTC)
    limit = int(_settings_value(settings, "orbcomm_max_calls_per_hour", DEFAULT_MAX_CALLS_PER_HOUR))
    window_start = now - timedelta(hours=1)
    with _CACHE_LOCK:
        log = _REQUEST_LOGS.setdefault(key, deque())
        while log and log[0] < window_start:
            log.popleft()
        if len(log) >= max(limit, 1):
            raise OrbcommRateLimitError(
                f"ORBCOMM call budget exhausted for the last hour ({len(log)}/{limit}); try again later."
            )
        log.append(now)


def clear_cached_session(settings: AppSettings | None = None) -> None:
    settings = settings or get_settings()
    key = _auth_key(settings)
    with _CACHE_LOCK:
        _AUTH_CACHE.pop(key, None)


def login(*, settings: AppSettings | None = None, client: httpx.Client | None = None, force: bool = False) -> str:
    settings = settings or get_settings()
    if not orbcomm_enabled(settings):
        raise OrbcommError("ORBCOMM credentials are not configured.")
    key = _auth_key(settings)
    with _CACHE_LOCK:
        cached = _AUTH_CACHE.get(key)
    if cached and not force:
        return cached.api_key

    owns_client = client is None
    request_client = client or _client(settings)
    try:
        _record_request(settings)
        response = request_client.post(
            f"{_base_url(settings)}/login",
            json={
                "username": _settings_value(settings, "orbcomm_username", None),
                "password": _settings_value(settings, "orbcomm_password", None),
            },
        )
        if response.status_code == 200:
            payload = response.json()
            api_key = str(payload.get("apiKey") or "").strip()
            if not api_key:
                raise OrbcommError("ORBCOMM login succeeded but no apiKey was returned.")
            with _CACHE_LOCK:
                _AUTH_CACHE[key] = _AuthState(api_key=api_key, issued_at=datetime.now(UTC))
            return api_key
        if response.status_code == 429:
            tag, description = _json_error(response)
            raise OrbcommRateLimitError(description or tag or "ORBCOMM rate limit reached.")
        tag, description = _json_error(response)
        raise OrbcommError(description or tag or f"ORBCOMM login failed with HTTP {response.status_code}.")
    finally:
        if owns_client:
            request_client.close()


def logout(*, settings: AppSettings | None = None, client: httpx.Client | None = None) -> bool:
    settings = settings or get_settings()
    key = _auth_key(settings)
    with _CACHE_LOCK:
        cached = _AUTH_CACHE.pop(key, None)
    if not cached:
        return False

    owns_client = client is None
    request_client = client or _client(settings)
    try:
        _record_request(settings)
        response = request_client.post(
            f"{_base_url(settings)}/logout",
            headers={"authentication": cached.api_key},
        )
        if response.status_code in {200, 401}:
            return True
        return False
    finally:
        if owns_client:
            request_client.close()


def _request(
    method: str,
    path: str,
    *,
    settings: AppSettings,
    client: httpx.Client,
    auth_required: bool = True,
    retry_auth: bool = True,
    **kwargs,
) -> httpx.Response:
    headers = dict(kwargs.pop("headers", {}) or {})
    if auth_required:
        headers["authentication"] = login(settings=settings, client=client)
    _record_request(settings)
    response = client.request(method, f"{_base_url(settings)}/{path.lstrip('/')}", headers=headers, **kwargs)
    if response.status_code == 401 and auth_required and retry_auth:
        tag, _description = _json_error(response)
        if tag == "API_KEY_INVALID":
            clear_cached_session(settings)
            headers["authentication"] = login(settings=settings, client=client, force=True)
            return _request(
                method,
                path,
                settings=settings,
                client=client,
                auth_required=False,
                retry_auth=False,
                headers=headers,
                **kwargs,
            )
    if response.status_code == 429:
        tag, description = _json_error(response)
        raise OrbcommRateLimitError(description or tag or "ORBCOMM rate limit reached.")
    if response.is_error:
        tag, description = _json_error(response)
        raise OrbcommError(description or tag or f"ORBCOMM request failed with HTTP {response.status_code}.")
    return response


def build_search_body(
    *,
    list_name: str,
    latest_position_only: bool,
    lookback_amount: int,
    lookback_unit: str,
    force_pending: bool = False,
) -> dict[str, Any]:
    return {
        "listName": list_name,
        "dates": {"lookBack": int(lookback_amount), "unit": lookback_unit},
        "latestPosition": bool(latest_position_only),
        "forcePending": bool(force_pending),
        "outputFormat": "json",
    }


def ensure_vessel_list(
    list_name: str,
    *,
    identifiers: Iterable[str | None],
    mode: str,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    normalized = tuple(normalize_identifier_list(identifiers))
    if not normalized:
        raise OrbcommError("Cannot create an empty ORBCOMM vessel list.")
    if mode not in {"mmsi", "imo"}:
        raise OrbcommError("mode must be 'mmsi' or 'imo'.")

    cache_key = (_auth_key(settings), list_name)
    with _CACHE_LOCK:
        cached = _LIST_CACHE.get(cache_key)
    if cached == normalized:
        return {"list_name": list_name, "created": False, "updated": False, "count": len(normalized), "cached": True}

    body = {"mmsiList": list(normalized)} if mode == "mmsi" else {"imoList": list(normalized)}
    owns_client = client is None
    request_client = client or _client(settings)
    try:
        response = _request(
            "PUT",
            f"vesselList/{list_name}",
            settings=settings,
            client=request_client,
            json=body,
        )
        with _CACHE_LOCK:
            _LIST_CACHE[cache_key] = normalized
        return {
            "list_name": list_name,
            "created": response.status_code == 201,
            "updated": response.status_code == 200,
            "count": len(normalized),
            "cached": False,
        }
    finally:
        if owns_client:
            request_client.close()


def delete_vessel_list(
    list_name: str,
    *,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
) -> bool:
    settings = settings or get_settings()
    owns_client = client is None
    request_client = client or _client(settings)
    try:
        response = _request("DELETE", f"vesselList/{list_name}", settings=settings, client=request_client)
        with _CACHE_LOCK:
            _LIST_CACHE.pop((_auth_key(settings), list_name), None)
        return response.status_code == 200
    except OrbcommError:
        return False
    finally:
        if owns_client:
            request_client.close()


def _download_pending_results(
    query_token: str,
    *,
    settings: AppSettings,
    client: httpx.Client,
) -> list[dict[str, Any]]:
    response = _request("GET", f"vessels/download/{query_token}", settings=settings, client=client)
    content = gzip.decompress(response.content)
    payload = json.loads(content.decode("utf-8"))
    if isinstance(payload, dict):
        result = payload.get("result")
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def _wait_for_pending_results(
    pending: dict[str, Any],
    *,
    settings: AppSettings,
    client: httpx.Client,
) -> list[dict[str, Any]]:
    query_token = str(pending.get("queryToken") or "").strip()
    if not query_token:
        raise OrbcommError("ORBCOMM pending query response did not include a queryToken.")

    status_interval = max(int(pending.get("statusQueryInterval") or 15), 15)
    deadline = datetime.now(UTC) + timedelta(minutes=10)
    current = pending
    while datetime.now(UTC) < deadline:
        status = str(current.get("queryStatus") or "").lower()
        if status == "ready for download":
            return _download_pending_results(query_token, settings=settings, client=client)
        if status in {"aborted by user", "aborted due to error", "deleted"}:
            raise OrbcommError(current.get("errorMsg") or f"ORBCOMM pending query ended with status '{status}'.")
        current = _request(
            "GET",
            f"vessels/queryStatus/{query_token}",
            settings=settings,
            client=client,
        ).json()
        # The server asks for 15s minimum intervals; keep that promise.
        import time

        time.sleep(status_interval)
    raise OrbcommError("Timed out waiting for ORBCOMM pending query results.")


def search_vessel_list(
    list_name: str,
    *,
    latest_position_only: bool,
    lookback_amount: int,
    lookback_unit: str,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
    force_pending: bool | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    owns_client = client is None
    request_client = client or _client(settings)
    try:
        response = _request(
            "POST",
            "vessels/search",
            settings=settings,
            client=request_client,
            json=build_search_body(
                list_name=list_name,
                latest_position_only=latest_position_only,
                lookback_amount=lookback_amount,
                lookback_unit=lookback_unit,
                force_pending=bool(
                    _settings_value(settings, "orbcomm_force_pending", False)
                    if force_pending is None
                    else force_pending
                ),
            ),
        )
        payload = response.json()
        result_type = str(payload.get("resultType") or "completed")
        if result_type == "pending":
            entries = _wait_for_pending_results(payload.get("result") or {}, settings=settings, client=request_client)
        else:
            result = payload.get("result") or []
            entries = [item for item in result if isinstance(item, dict)]
        return {
            "list_name": list_name,
            "result_type": result_type,
            "entries": entries,
            "latest_position_only": latest_position_only,
            "lookback_amount": lookback_amount,
            "lookback_unit": lookback_unit,
        }
    finally:
        if owns_client:
            request_client.close()


def fetch_vessel_data_for_identifiers(
    *,
    mmsi_values: Iterable[str | None] = (),
    imo_values: Iterable[str | None] = (),
    latest_position_only: bool,
    lookback_amount: int,
    lookback_unit: str,
    settings: AppSettings | None = None,
    client: httpx.Client | None = None,
    list_name_prefix: str | None = None,
    force_pending: bool | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    normalized_mmsi = normalize_identifier_list(mmsi_values)
    normalized_imo = normalize_identifier_list(imo_values)
    if not normalized_mmsi and not normalized_imo:
        return {
            "source": _settings_value(settings, "orbcomm_source_label", "orbcomm"),
            "entries": [],
            "lists": [],
            "requested_mmsi": [],
            "requested_imo": [],
        }

    prefix = str(list_name_prefix or _settings_value(settings, "orbcomm_vessel_list_prefix", DEFAULT_LIST_PREFIX)).strip()
    mode_label = "live" if latest_position_only else "history"
    owns_client = client is None
    request_client = client or _client(settings)
    searches: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    try:
        for mode, values in (("mmsi", normalized_mmsi), ("imo", normalized_imo)):
            if not values:
                continue
            list_name = f"{prefix}_{mode_label}_{mode}"
            ensure_result = ensure_vessel_list(
                list_name,
                identifiers=values,
                mode=mode,
                settings=settings,
                client=request_client,
            )
            search_result = search_vessel_list(
                list_name,
                latest_position_only=latest_position_only,
                lookback_amount=lookback_amount,
                lookback_unit=lookback_unit,
                settings=settings,
                client=request_client,
                force_pending=force_pending,
            )
            searches.append({**ensure_result, **search_result, "mode": mode, "requested": values})
            entries.extend(search_result["entries"])
        return {
            "source": _settings_value(settings, "orbcomm_source_label", "orbcomm"),
            "entries": entries,
            "lists": searches,
            "requested_mmsi": normalized_mmsi,
            "requested_imo": normalized_imo,
            "latest_position_only": latest_position_only,
            "lookback_amount": lookback_amount,
            "lookback_unit": lookback_unit,
        }
    finally:
        if owns_client:
            request_client.close()


def normalize_vessel_data(
    entry: dict[str, Any],
    *,
    settings: AppSettings | None = None,
    received_at: datetime | None = None,
    list_name: str | None = None,
    search_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    received_at = ensure_utc(received_at) or datetime.now(UTC)
    dynamic = entry.get("dynamic") if isinstance(entry.get("dynamic"), dict) else {}
    static = entry.get("static") if isinstance(entry.get("static"), dict) else {}
    voyage = entry.get("voyage") if isinstance(entry.get("voyage"), dict) else {}

    source = _settings_value(settings, "orbcomm_source_label", "orbcomm")
    vessel_name = static.get("name")
    vessel_mmsi = str(dynamic.get("mmsi") or static.get("mmsi") or "").strip() or None
    vessel_imo = str(static.get("imo") or "").strip() or None
    observed_at = (
        _parse_datetime(dynamic.get("date"))
        or _parse_datetime(static.get("date"))
        or _parse_datetime(voyage.get("date"))
        or received_at
    )

    raw_metadata = {
        "trackid": entry.get("trackid"),
        "list_name": list_name,
        "search": search_metadata or {},
        "source_category": dynamic.get("sourceCategory"),
        "vessel_category": dynamic.get("vesselCategory"),
    }
    payload = json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str)
    raw_record = RawIngestRecord(
        source=source,
        source_class=SourceClass.NONCOMMERCIAL_OR_LICENSE_LIMITED,
        observed_at=observed_at,
        received_at=received_at,
        payload_format="json",
        payload_hash=payload_hash(payload),
        payload=payload,
        metadata=raw_metadata,
    )

    vessel = Vessel(
        imo=vessel_imo,
        mmsi=vessel_mmsi,
        callsign=static.get("callSign"),
        name=vessel_name,
        flag=None,
        operator="ORBCOMM",
        vessel_type=static.get("typeName"),
        metadata={
            "orbcomm_trackid": entry.get("trackid"),
            "orbcomm_type_code": static.get("type"),
            "orbcomm_source_category": dynamic.get("sourceCategory"),
            "orbcomm_vessel_category": dynamic.get("vesselCategory"),
        },
    )

    position = None
    if dynamic.get("lat") is not None and dynamic.get("lon") is not None:
        position = PositionReport(
            source=source,
            timestamp=_parse_datetime(dynamic.get("date")) or observed_at,
            vessel_imo=vessel_imo,
            vessel_mmsi=vessel_mmsi,
            vessel_name=vessel_name,
            latitude=float(dynamic["lat"]),
            longitude=float(dynamic["lon"]),
            speed_knots=dynamic.get("sog"),
            course_degrees=dynamic.get("cog"),
            heading_degrees=dynamic.get("trueHeading"),
            nav_status=dynamic.get("navStatus"),
            destination_text=voyage.get("destination"),
        )

    voyage_signal = None
    if voyage:
        voyage_signal = VoyageSignal(
            source=source,
            observed_at=_parse_datetime(voyage.get("date")) or observed_at,
            vessel_imo=vessel_imo,
            vessel_mmsi=vessel_mmsi,
            destination_text=voyage.get("destination"),
            eta=_parse_datetime(voyage.get("eta")),
            status=dynamic.get("navStatus"),
            metadata={
                "max_draught": voyage.get("maxDraught"),
                "orbcomm_trackid": entry.get("trackid"),
            },
        )

    return {
        "raw": raw_record,
        "position": position,
        "vessel": vessel,
        "voyage_signal": voyage_signal,
        "observed_at": observed_at,
    }
