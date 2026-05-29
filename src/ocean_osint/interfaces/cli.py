from __future__ import annotations

import json
from pathlib import Path

import typer

from ocean_osint.application.services.cases import case_snapshot
from ocean_osint.application.services.carrier_registry import seed_curated_carrier_registry
from ocean_osint.application.services.demo_seed import seed_demo_case
from ocean_osint.application.services.analyst_history import seed_curated_port_trails
from ocean_osint.application.services.ingest import (
    ingest_aisstream,
    ingest_gfw_gap_events_for_vessel,
    ingest_gfw_gap_event,
    ingest_gfw_identity_match,
    ingest_gfw_port_visits_for_vessel,
    ingest_grimaldi,
    ingest_nigerian_ports,
    ingest_nmea_tcp,
    ingest_official_sanctions,
    ingest_orbcomm_history_for_vessel,
    ingest_orbcomm_live_for_vessel,
    ingest_sallaum,
    ingest_scraped_vessel_history,
)
from ocean_osint.application.services.live_tracking import (
    harvest_live_carrier_identities,
    live_carrier_positions,
    refresh_live_carrier_positions,
    watch_live_carriers,
)
from ocean_osint.application.services.readiness import live_readiness_summary
from ocean_osint.infrastructure.db.engine import apply_schema, build_engine, schema_path
from ocean_osint.infrastructure.db.repository import get_source_health
from ocean_osint.settings import get_settings

app = typer.Typer(help="Open Maritime OSINT CLI.")


@app.command("info")
def info() -> None:
    settings = get_settings()
    typer.echo(f"database={settings.postgres_db}")
    typer.echo(f"host={settings.postgres_host}:{settings.postgres_port}")
    typer.echo(f"schema={schema_path()}")


@app.command("init-db")
def init_db() -> None:
    apply_schema()
    typer.echo("Database schema applied.")


@app.command("seed-demo")
def seed_demo() -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    with engine.begin() as connection:
        case_id = seed_demo_case(connection=connection)
    typer.echo(f"Seeded demo case: {case_id}")


@app.command("seed-carrier-registry")
def seed_carrier_registry() -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    with engine.begin() as connection:
        result = seed_curated_carrier_registry(connection=connection)
    typer.echo(json.dumps(result, indent=2))


@app.command("seed-port-trails")
def seed_port_trails() -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    with engine.begin() as connection:
        result = seed_curated_port_trails(connection=connection)
    typer.echo(json.dumps(result, indent=2))


@app.command("timeline")
def timeline(case_id: str) -> None:
    snapshot = case_snapshot(case_id, engine=build_engine())
    if not snapshot["case"]:
        raise typer.Exit(code=1)
    typer.echo(f"case={snapshot['case']['case_id']} title={snapshot['case']['title']}")
    for item in snapshot["timeline"]:
        typer.echo(f"{item['ts']} [{item['kind']}] {item['summary']}")


@app.command("source-health")
def source_health() -> None:
    for row in get_source_health(engine=build_engine()):
        typer.echo(f"{row['source']}: {row['source_status']} last_success_at={row['last_success_at']}")


@app.command("ingest-source")
def ingest_source(
    source: str,
    validated: bool = typer.Option(False, help="Treat manual-first sources as validated automation inputs."),
    messages: int = typer.Option(1, min=1, help="Number of AISstream messages to capture."),
    mmsi: list[str] | None = typer.Option(None, help="Optional MMSI filters for AISstream."),
    query: str | None = typer.Option(None, help="GFW vessel lookup query, usually a vessel name or IMO."),
    imo: str | None = typer.Option(None, help="Optional IMO for GFW identity and event lookups."),
    vessel_id: str | None = typer.Option(None, help="Optional GFW vesselId for GFW event lookups."),
    days_back: int = typer.Option(30, min=1, help="How far back to request GFW events."),
    lookback_hours: int | None = typer.Option(None, min=1, help="How far back to request ORBCOMM history."),
    lookback_minutes: int | None = typer.Option(None, min=1, help="How far back to request ORBCOMM live positions."),
    subject_ref: str = typer.Option("unknown", help="Subject reference for GFW gap events."),
    nmea_host: str | None = typer.Option(None, help="NMEA TCP host (defaults to NMEA_TCP_HOST)."),
    nmea_port: int | None = typer.Option(None, help="NMEA TCP port (defaults to NMEA_TCP_PORT)."),
) -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    with engine.begin() as connection:
        if source == "sallaum":
            result = ingest_sallaum(connection=connection)
        elif source == "grimaldi":
            result = ingest_grimaldi(connection=connection)
        elif source == "nigerian_ports":
            result = ingest_nigerian_ports(connection=connection, validated=validated)
        elif source == "official_sanctions":
            result = ingest_official_sanctions(connection=connection)
        elif source == "aisstream":
            result = ingest_aisstream(connection=connection, message_count=messages, ship_mmsi=mmsi or None)
        elif source == "nmea_tcp":
            result = ingest_nmea_tcp(connection=connection, host=nmea_host, port=nmea_port)
        elif source == "gfw_identity":
            result = ingest_gfw_identity_match(connection=connection, vessel_name=query, imo=imo)
        elif source == "gfw_port_visits":
            result = ingest_gfw_port_visits_for_vessel(
                connection=connection,
                vessel_id=vessel_id,
                vessel_name=query,
                imo=imo,
                days_back=days_back,
            )
        elif source == "gfw_gap":
            if vessel_id or query or imo:
                result = ingest_gfw_gap_events_for_vessel(
                    connection=connection,
                    vessel_id=vessel_id,
                    vessel_name=query,
                    imo=imo,
                    subject_ref=None if subject_ref == "unknown" else subject_ref,
                    days_back=days_back,
                )
            else:
                result = ingest_gfw_gap_event(connection=connection, subject_ref=subject_ref)
        elif source == "orbcomm_history":
            result = ingest_orbcomm_history_for_vessel(
                connection=connection,
                mmsi=mmsi[0] if mmsi else None,
                imo=imo,
                vessel_name=query,
                hours_back=lookback_hours,
            )
        elif source == "orbcomm_live":
            result = ingest_orbcomm_live_for_vessel(
                connection=connection,
                mmsi=mmsi[0] if mmsi else None,
                imo=imo,
                vessel_name=query,
                lookback_minutes=lookback_minutes,
            )
        elif source == "scrape_history":
            if not mmsi:
                raise typer.BadParameter("--mmsi is required for scrape_history source.")
            result = ingest_scraped_vessel_history(mmsi=mmsi[0], connection=connection)
        else:
            raise typer.BadParameter(
                "source must be one of: sallaum, grimaldi, nigerian_ports, official_sanctions, aisstream, nmea_tcp, gfw_identity, gfw_port_visits, gfw_gap, orbcomm_history, orbcomm_live, scrape_history"
            )
    typer.echo(result)


@app.command("docs")
def docs() -> None:
    root = Path(__file__).resolve().parents[3]
    for path in sorted((root / "docs").rglob("*.md")):
        typer.echo(path.relative_to(root))


@app.command("live-carrier")
def live_carrier(
    source: str,
    ais_lookback_hours: int = typer.Option(72, min=1, help="How far back to search live AIS positions."),
) -> None:
    result = {
        "source": source,
        "items": live_carrier_positions(
            source,
            engine=build_engine(),
            ais_lookback_hours=ais_lookback_hours,
        ),
    }
    typer.echo(json.dumps(result, default=str, indent=2))


@app.command("refresh-live-carrier")
def refresh_live_carrier(
    source: str,
    ais_lookback_hours: int = typer.Option(72, min=1, help="How far back to search live AIS positions."),
    max_messages: int = typer.Option(5000, min=1, help="Maximum AISstream messages to inspect during refresh."),
    timeout_seconds: int = typer.Option(180, min=1, help="Maximum seconds to wait for scheduled vessel matches."),
    refresh_schedule: bool = typer.Option(True, help="Refresh the carrier schedule before AIS capture."),
    use_orbcomm: bool = typer.Option(True, help="Allow ORBCOMM batch enrichment/fallback during refresh."),
    force_orbcomm: bool = typer.Option(False, help="Bypass ORBCOMM refresh pacing for this run."),
) -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    result = refresh_live_carrier_positions(
        source,
        engine=engine,
        settings=get_settings(),
        refresh_schedule=refresh_schedule,
        ais_lookback_hours=ais_lookback_hours,
        max_messages=max_messages,
        timeout_seconds=timeout_seconds,
        use_orbcomm=use_orbcomm,
        force_orbcomm=force_orbcomm,
    )
    typer.echo(json.dumps(result, default=str, indent=2))


@app.command("harvest-live-carrier")
def harvest_live_carrier(
    source: str,
    cycles: int = typer.Option(6, min=1, help="How many refresh cycles to run."),
    delay_seconds: int = typer.Option(30, min=0, help="Seconds to wait between cycles."),
    refresh_schedule_every: int = typer.Option(1, min=1, help="Refresh the carrier schedule every N cycles."),
    ais_lookback_hours: int = typer.Option(72, min=1, help="How far back to search live AIS positions."),
    max_messages: int = typer.Option(5000, min=1, help="Maximum AISstream messages to inspect during each cycle."),
    timeout_seconds: int = typer.Option(180, min=1, help="Maximum seconds to wait for scheduled vessel matches per cycle."),
    use_orbcomm: bool = typer.Option(True, help="Allow ORBCOMM batch enrichment/fallback during each cycle."),
    force_orbcomm: bool = typer.Option(False, help="Bypass ORBCOMM refresh pacing for each cycle."),
    completion_mode: str = typer.Option(
        "live_positions",
        help="Stop when all vessels have live positions (`live_positions`) or when all have known identities (`identity_registry`).",
    ),
) -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    result = harvest_live_carrier_identities(
        source,
        engine=engine,
        settings=get_settings(),
        cycles=cycles,
        delay_seconds=delay_seconds,
        refresh_schedule_every=refresh_schedule_every,
        ais_lookback_hours=ais_lookback_hours,
        max_messages=max_messages,
        timeout_seconds=timeout_seconds,
        use_orbcomm=use_orbcomm,
        force_orbcomm=force_orbcomm,
        completion_mode=completion_mode,
    )
    typer.echo(json.dumps(result, default=str, indent=2))


@app.command("watch-live-carriers")
def watch_live_carriers_command(
    sources: str = typer.Option("grimaldi,sallaum", help="Comma-separated carrier sources to refresh continuously."),
    interval_seconds: int = typer.Option(300, min=0, help="Seconds to wait between refresh rounds."),
    refresh_schedule_every: int = typer.Option(1, min=1, help="Refresh schedules every N rounds."),
    ais_lookback_hours: int = typer.Option(72, min=1, help="How far back to search live AIS positions."),
    max_messages: int = typer.Option(5000, min=1, help="Maximum AISstream messages to inspect during each round."),
    timeout_seconds: int = typer.Option(180, min=1, help="Maximum seconds to wait for scheduled vessel matches per round."),
    use_orbcomm: bool = typer.Option(True, help="Allow ORBCOMM batch enrichment/fallback during watcher rounds."),
    force_orbcomm: bool = typer.Option(False, help="Bypass ORBCOMM refresh pacing for every watcher round."),
    rounds: int = typer.Option(0, min=0, help="How many rounds to run. Use 0 to keep running indefinitely."),
) -> None:
    engine = build_engine()
    apply_schema(engine=engine)
    selected_sources = [item.strip().lower() for item in sources.split(",") if item.strip()]
    if not selected_sources:
        raise typer.BadParameter("At least one source is required.")
    result = watch_live_carriers(
        sources=selected_sources,
        engine=engine,
        settings=get_settings(),
        interval_seconds=interval_seconds,
        refresh_schedule_every=refresh_schedule_every,
        ais_lookback_hours=ais_lookback_hours,
        max_messages=max_messages,
        timeout_seconds=timeout_seconds,
        use_orbcomm=use_orbcomm,
        force_orbcomm=force_orbcomm,
        rounds=None if rounds == 0 else rounds,
        per_round_callback=lambda round_result: typer.echo(json.dumps(round_result, default=str)),
    )
    typer.echo(json.dumps(result, default=str, indent=2))


@app.command("live-readiness")
def live_readiness(
    source: str,
    ais_lookback_hours: int = typer.Option(72, min=1, help="How far back to assess live AIS coverage."),
) -> None:
    result = live_readiness_summary(
        source,
        engine=build_engine(),
        ais_lookback_hours=ais_lookback_hours,
    )
    typer.echo(json.dumps(result, default=str, indent=2))
