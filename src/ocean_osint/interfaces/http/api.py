from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ocean_osint.application.services.cases import case_snapshot
from ocean_osint.application.services.ingest import (
    ingest_orbcomm_history_for_vessel,
    ingest_orbcomm_live_for_vessel,
    ingest_scraped_vessel_history,
)
from ocean_osint.application.services.live_tracking import (
    live_carrier_positions,
    live_map_snapshot,
    refresh_live_carrier_positions,
)
from ocean_osint.application.services.readiness import live_readiness_summary
from ocean_osint.application.services.vessel_history import build_vessel_history_track
from ocean_osint.infrastructure.db.engine import build_engine, schema_path
from ocean_osint.infrastructure.db.repository import get_source_health, get_watcher_statuses, upsert_watcher_status
from ocean_osint.settings import get_settings

app = FastAPI(title="Open Maritime OSINT", version="0.1.0")
ROOT = Path(__file__).resolve().parents[4]
WEB_DIR = ROOT / "web"
WEB_DIST_DIR = WEB_DIR / "dist"
WEB_ASSETS_DIR = WEB_DIST_DIR / "assets"
_LIVE_MAP_REFRESH_LOCK = Lock()

if WEB_ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=WEB_ASSETS_DIR), name="web-assets")


def _as_utc_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _watcher_status_map(*, engine) -> dict[str, dict]:
    return {item["source"]: item for item in get_watcher_statuses(engine=engine)}


def _watcher_is_stale(status: dict | None, *, now: datetime, stale_after_seconds: int) -> bool:
    if not status:
        return True
    updated_at = _as_utc_datetime(status.get("updated_at"))
    if updated_at is None:
        return True
    return now - updated_at >= timedelta(seconds=stale_after_seconds)


def _persist_refresh_summary(*, engine, source: str, refresh_schedule: bool, refresh_result: dict) -> None:
    items = refresh_result.get("items") or []
    capture = refresh_result.get("capture") or {}
    orbcomm = refresh_result.get("orbcomm") or {}
    existing = _watcher_status_map(engine=engine).get(source) or {}
    with engine.begin() as connection:
        upsert_watcher_status(
            {
                "source": source,
                "round_number": int(existing.get("round_number") or 0) + 1,
                "refresh_schedule": refresh_schedule,
                "total_scheduled_vessels": len(items),
                "known_identity_targets": len(refresh_result.get("known_identity_targets") or []),
                "matched_live_positions": sum(1 for item in items if item.get("matched")),
                "capture_inspected_messages": int(capture.get("inspected_messages") or 0),
                "capture_errors": [
                    *list(capture.get("errors") or []),
                    *list(orbcomm.get("errors") or []),
                ],
            },
            connection=connection,
        )


def _maybe_refresh_live_map_sources(
    *,
    engine,
    settings,
    sources: tuple[str, ...],
    ais_lookback_hours: int,
    refresh_if_stale: bool,
) -> dict[str, object]:
    if not refresh_if_stale:
        return {"requested": False, "refreshed_sources": [], "skipped_sources": []}
    if not _LIVE_MAP_REFRESH_LOCK.acquire(blocking=False):
        return {"requested": True, "refreshed_sources": [], "skipped_sources": list(sources), "busy": True}

    try:
        now = datetime.now(UTC)
        stale_after_seconds = int(getattr(settings, "frontend_refresh_stale_seconds", 360) or 360)
        watcher_status = _watcher_status_map(engine=engine)
        refreshed_sources: list[str] = []
        skipped_sources: list[str] = []

        for source in sources:
            status = watcher_status.get(source)
            if not _watcher_is_stale(status, now=now, stale_after_seconds=stale_after_seconds):
                skipped_sources.append(source)
                continue
            refresh_schedule = status is None
            refresh_result = refresh_live_carrier_positions(
                source,
                engine=engine,
                settings=settings,
                refresh_schedule=refresh_schedule,
                ais_lookback_hours=ais_lookback_hours,
                use_orbcomm=True,
            )
            _persist_refresh_summary(
                engine=engine,
                source=source,
                refresh_schedule=refresh_schedule,
                refresh_result=refresh_result,
            )
            refreshed_sources.append(source)
        return {"requested": True, "refreshed_sources": refreshed_sources, "skipped_sources": skipped_sources}
    finally:
        _LIVE_MAP_REFRESH_LOCK.release()


@app.get("/health")
def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "database": settings.postgres_db,
        "host": settings.postgres_host,
    }


@app.get("/meta")
def meta() -> dict[str, str]:
    return {"schema_path": str(schema_path())}


@app.get("/docs-index")
def docs_index() -> dict[str, list[str]]:
    docs = [str(path.relative_to(ROOT)) for path in sorted((ROOT / "docs").rglob("*.md"))]
    return {"docs": docs}


@app.get("/source-health")
def source_health() -> dict[str, list[dict[str, str]]]:
    return {"items": [dict(row) for row in get_source_health(engine=build_engine())]}


@app.get("/cases/{case_id}")
def case_detail(case_id: str) -> dict:
    snapshot = case_snapshot(case_id, engine=build_engine())
    if not snapshot["case"]:
        raise HTTPException(status_code=404, detail="Case not found")
    return snapshot


@app.get("/live/carriers/{source}")
def live_carrier_detail(source: str, ais_lookback_hours: int = 72) -> dict[str, list[dict]]:
    return {
        "items": live_carrier_positions(
            source,
            engine=build_engine(),
            ais_lookback_hours=ais_lookback_hours,
        )
    }


@app.get("/live/readiness/{source}")
def live_readiness_detail(source: str, ais_lookback_hours: int = 72) -> dict:
    return live_readiness_summary(
        source,
        engine=build_engine(),
        ais_lookback_hours=ais_lookback_hours,
    )


@app.get("/live/map")
def live_map_detail(
    ais_lookback_hours: int = 72,
    sources: str = "grimaldi,sallaum",
    refresh_if_stale: bool | None = None,
) -> dict:
    settings = get_settings()
    engine = build_engine()
    seen: set[str] = set()
    selected_sources = tuple(
        source
        for source in (item.strip().lower() for item in sources.split(","))
        if source in {"grimaldi", "sallaum"} and not (source in seen or seen.add(source))
    )
    if not selected_sources:
        raise HTTPException(status_code=400, detail="At least one supported carrier source is required.")
    auto_refresh = _maybe_refresh_live_map_sources(
        engine=engine,
        settings=settings,
        sources=selected_sources,
        ais_lookback_hours=ais_lookback_hours,
        refresh_if_stale=getattr(settings, "frontend_refresh_if_stale", True)
        if refresh_if_stale is None
        else refresh_if_stale,
    )
    snapshot = live_map_snapshot(
        engine=engine,
        ais_lookback_hours=ais_lookback_hours,
        sources=selected_sources,
    )
    snapshot["readiness"] = {
        source: live_readiness_summary(
            source,
            engine=engine,
            ais_lookback_hours=ais_lookback_hours,
        )
        for source in selected_sources
    }
    snapshot["watcher_status"] = {
        item["source"]: item for item in get_watcher_statuses(engine=engine) if item.get("source") in selected_sources
    }
    snapshot["auto_refresh"] = auto_refresh
    return snapshot


@app.get("/vessels/track")
def vessel_track(
    mmsi: str | None = None,
    imo: str | None = None,
    name: str | None = None,
    hours_back: int = 168,
    limit: int = 2000,
) -> dict:
    if not any([mmsi, imo, name]):
        raise HTTPException(status_code=400, detail="At least one of mmsi, imo, or name is required.")
    points = build_vessel_history_track(
        vessel_mmsi=mmsi,
        vessel_imo=imo,
        vessel_name=name,
        hours_back=hours_back,
        limit=limit,
        engine=build_engine(),
    )
    return {
        "mmsi": mmsi,
        "imo": imo,
        "name": name,
        "hours_back": hours_back,
        "count": len(points),
        "track": points,
    }


@app.post("/vessels/scrape-history")
def scrape_vessel_history(mmsi: str) -> dict:
    if not mmsi or not mmsi.strip():
        raise HTTPException(status_code=400, detail="mmsi is required.")
    engine = build_engine()
    with engine.begin() as connection:
        result = ingest_scraped_vessel_history(mmsi=mmsi.strip(), connection=connection)
    return result


@app.post("/orbcomm/history")
def orbcomm_history(mmsi: str | None = None, imo: str | None = None, name: str | None = None, hours_back: int = 72) -> dict:
    if not any([mmsi, imo, name]):
        raise HTTPException(status_code=400, detail="At least one of mmsi, imo, or name is required.")
    engine = build_engine()
    with engine.begin() as connection:
        return ingest_orbcomm_history_for_vessel(
            connection=connection,
            mmsi=mmsi.strip() if mmsi else None,
            imo=imo.strip() if imo else None,
            vessel_name=name.strip() if name else None,
            hours_back=hours_back,
        )


@app.post("/orbcomm/live")
def orbcomm_live(mmsi: str | None = None, imo: str | None = None, name: str | None = None, lookback_minutes: int = 60) -> dict:
    if not any([mmsi, imo, name]):
        raise HTTPException(status_code=400, detail="At least one of mmsi, imo, or name is required.")
    engine = build_engine()
    with engine.begin() as connection:
        return ingest_orbcomm_live_for_vessel(
            connection=connection,
            mmsi=mmsi.strip() if mmsi else None,
            imo=imo.strip() if imo else None,
            vessel_name=name.strip() if name else None,
            lookback_minutes=lookback_minutes,
        )


@app.post("/live/carriers/{source}/refresh")
def refresh_live_carrier_detail(
    source: str,
    ais_lookback_hours: int = 72,
    max_messages: int = 5000,
    timeout_seconds: int = 180,
    refresh_schedule: bool = True,
    use_orbcomm: bool = True,
    force_orbcomm: bool = False,
) -> dict:
    engine = build_engine()
    return refresh_live_carrier_positions(
        source,
        engine=engine,
        refresh_schedule=refresh_schedule,
        ais_lookback_hours=ais_lookback_hours,
        max_messages=max_messages,
        timeout_seconds=timeout_seconds,
        use_orbcomm=use_orbcomm,
        force_orbcomm=force_orbcomm,
    )


@app.get("/frontend-config")
def frontend_config() -> dict[str, int | str | bool]:
    settings = get_settings()
    return {
        "googleMapsApiKey": settings.google_maps_api_key or "",
        "pollIntervalMs": settings.frontend_poll_interval_ms,
        "defaultAisLookbackHours": 72,
        "refreshIfStale": settings.frontend_refresh_if_stale,
    }


@app.get("/")
def index() -> FileResponse:
    index_path = WEB_DIST_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=503, detail="Frontend bundle not built yet.")
    return FileResponse(index_path)
