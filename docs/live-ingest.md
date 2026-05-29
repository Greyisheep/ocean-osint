# Live Ingest Guide

## Goal

Move from fixture-seeded demo data to real public/live source ingestion while keeping:

- provenance
- source health
- stale-data behavior
- manual-first Lagos corroboration

For production-grade carrier schedule scraping design, see:

- [Grimaldi And Sallaum Scraping Guide](grimaldi-sallaum-scraping-guide.md)

## Configuration

Start by creating `.env` from `.env.example`.

Important variables:

- `AISSTREAM_API_KEY`
- optional AISStream tuning: `AISSTREAM_PING_INTERVAL_SECONDS`, `AISSTREAM_MAX_RECONNECT_ATTEMPTS`, `AISSTREAM_FILTER_MESSAGE_TYPES` (comma-separated)
- `NMEA_TCP_HOST`, `NMEA_TCP_PORT`, `NMEA_TCP_SOURCE_LABEL` for raw NMEA over TCP (e.g. Norwegian open AIS)
- `SALLAUM_SCHEDULE_URL`
- `GRIMALDI_CONTEXT_URL`
- `NIGERIAN_PORTS_URL`
- `OFAC_CSV_URL`
- `GFW_API_TOKEN`
- `GFW_GAP_EVENTS_URL`

`GFW` is the recommended offshore enrichment source in this project:

- use it to resolve vessel identity and historical MMSIs
- use it to land higher-confidence `port_event` records
- use it to surface explicit AIS gap events when `AISstream` coverage is stale offshore

## Commands

Initialize the DB first:

```bash
.venv/bin/ocean-osint init-db
```

Or inside the Docker app container:

```bash
docker compose exec app ocean-osint init-db
```

Ingest carrier schedule and context:

```bash
.venv/bin/ocean-osint ingest-source sallaum
.venv/bin/ocean-osint ingest-source grimaldi
```

Ingest Lagos corroboration in manual-first mode:

```bash
.venv/bin/ocean-osint ingest-source nigerian_ports
```

If you have validated the source operationally and want it treated as automated:

```bash
.venv/bin/ocean-osint ingest-source nigerian_ports --validated
```

Ingest official sanctions:

```bash
.venv/bin/ocean-osint ingest-source official_sanctions
```

Capture live AISstream messages:

```bash
.venv/bin/ocean-osint ingest-source aisstream --messages 5
```

Or constrain by MMSI:

```bash
.venv/bin/ocean-osint ingest-source aisstream --messages 5 --mmsi 357123000
```

Ingest positions from an NMEA/AIVDM TCP stream (set `NMEA_TCP_HOST` first; Norwegian open feed is a common example):

```bash
.venv/bin/ocean-osint ingest-source nmea_tcp
```

Optionally ingest a configured GFW gap event endpoint:

```bash
.venv/bin/ocean-osint ingest-source gfw_gap --subject-ref case-grimaldi-lagos-demo
```

Resolve a vessel against GFW identity and store the returned registry metadata:

```bash
.venv/bin/ocean-osint ingest-source gfw_identity --query "GREAT ABIDJAN"
```

Pull GFW port visits or AIS gap events for a specific vessel:

```bash
.venv/bin/ocean-osint ingest-source gfw_port_visits --query "GREAT ABIDJAN" --days-back 30
.venv/bin/ocean-osint ingest-source gfw_gap --query "GREAT ABIDJAN" --days-back 14
```

Resolve current carrier schedule vessels to latest live AIS positions:

```bash
.venv/bin/ocean-osint live-carrier grimaldi
.venv/bin/ocean-osint live-carrier sallaum
```

Refresh the real carrier schedule, listen to AISstream for the currently scheduled vessels, ingest only matching live AIS messages, then resolve the whole carrier set:

```bash
docker compose exec app ocean-osint refresh-live-carrier grimaldi
docker compose exec app ocean-osint refresh-live-carrier sallaum
```

When `GFW_API_TOKEN` is set, refresh also enriches scheduled vessels with GFW identity, port visits, and recent gap events before targeted `AISstream` capture.

Use the container path for live/public ingestion when host networking differs from the app container.

To automate fleet discovery over time instead of checking vessels manually one by one:

```bash
docker compose exec app ocean-osint harvest-live-carrier grimaldi --cycles 12 --delay-seconds 60
docker compose exec app ocean-osint harvest-live-carrier sallaum --cycles 12 --delay-seconds 60
```

This repeats carrier refreshes, learns new vessel identities as they appear in AIS, and stops early if the scheduled fleet is fully covered.

For an always-on Docker worker that keeps refreshing both carriers in the background:

```bash
docker compose up -d live-watcher
docker compose logs -f live-watcher
```

Tune the worker with these environment variables:

- `LIVE_WATCH_SOURCES`
- `LIVE_WATCH_INTERVAL_SECONDS`
- `LIVE_WATCH_REFRESH_SCHEDULE_EVERY`
- `LIVE_WATCH_AIS_LOOKBACK_HOURS`
- `LIVE_WATCH_MAX_MESSAGES`
- `LIVE_WATCH_TIMEOUT_SECONDS`

## What Lands In The Database

Each ingest command should:

- store a raw payload in `ais_raw`
- store normalized records where applicable
- update `source_health`

Source-specific behavior:

- `sallaum`: tracked service, tracked voyages, voyage signals, source health
- `grimaldi`: tracked service, voyage signals, source health
- `nigerian_ports`: port events, source health, raw snapshot
- `official_sanctions`: sanctions records, source health, raw CSV snapshot
- `aisstream`: raw messages, positions, voyage signals, source health
- `nmea_tcp`: raw NMEA lines in `ais_raw`, decoded `ais_position` rows, source health (`NMEA_TCP_SOURCE_LABEL`)
- `gfw_gap`: raw JSON and claim event
- `gfw_identity`: raw identity payload plus `vessel_identity` enrichment
- `gfw_port_visits`: raw JSON plus normalized `port_event` records

## Safety Rules

- scraper-based sources are expected to degrade sometimes
- stale schedule data must be surfaced as stale, not silently trusted
- `Nigerian Ports` remains manual-first unless explicitly validated
- official sanctions remain the default business-safe risk path
- carrier schedule scrapers should preserve raw snapshots and fail visibly when structure changes

## Review Loop

After each ingest run, check:

```bash
.venv/bin/ocean-osint source-health
```

And inspect the current API:

- `http://127.0.0.1:8001/source-health`
- `http://127.0.0.1:8001/cases/case-grimaldi-lagos-demo`
- `http://127.0.0.1:8001/live/carriers/grimaldi`
- `http://127.0.0.1:8001/live/carriers/sallaum`
