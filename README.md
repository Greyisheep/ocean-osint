# Open Maritime OSINT

Open Maritime OSINT is an open-data-first vessel tracking and maritime intelligence project focused on a practical business problem: monitoring third-party ro-ro carriers on the `US -> West Africa -> Lagos` corridor.

The project is designed around two goals:

- learn maritime OSINT by building a real system
- solve shipment visibility problems for carriers such as `Sallaum` and `Grimaldi`

## Scope

This repository is intentionally opinionated:

- `Docker Compose` is the default local development workflow
- `PostgreSQL + PostGIS` is the default database
- public and free sources come first
- provenance is mandatory
- the initial product tracks a corridor, not the whole world

## What This Is

- a docs-first maritime OSINT guide
- a Python/PostGIS application for vessel tracking
- a source-normalization and evidence system
- a corridor-focused monitoring tool with alerts and case timelines

## What This Is Not

- a navigation system
- a guaranteed global real-time tracker
- a replacement for paid satellite AIS or proprietary maritime intelligence platforms

## Key Constraints

- public AIS is incomplete and uneven
- free live feeds should be treated as best-effort
- some public websites are analyst references, not automation-safe connectors
- sanctions data must be handled with clear licensing and provenance rules
- commercial AIS, if ever used, is a fallback lane and not the architectural spine

## Documentation

- [Sea OSINT Guide](docs/sea-osint-guide.md)
- [Architecture Notes](docs/architecture.md)
- [Open Data Guide](docs/open-data-guide.md)
- [Build Guide](docs/build-guide.md)
- [Grimaldi And Sallaum Scraping Guide](docs/grimaldi-sallaum-scraping-guide.md)
- [Live Ingest Guide](docs/live-ingest.md)
- [US -> West Africa -> Lagos Playbook](docs/use-cases/us-west-africa-lagos.md)
- [Provenance And Licensing](docs/governance/provenance-and-licensing.md)
- [Source Catalog](docs/governance/source-catalog.md)
- [Learning Roadmap](docs/learning-roadmap.md)

## Initial Product Questions

The first useful version should answer:

- `Where is this carrier vessel now?`
- `Is it likely the vessel tied to my tracked service or shipment?`
- `Has Lagos or PTML acknowledged it yet?`
- `Is the ETA drifting from the declared service expectation?`
- `Did a schedule source or AIS source degrade?`

## Development Principles

- store raw upstream payloads before normalization
- model voyages and services separately from hull identity
- show source health and stale warnings instead of hiding failures
- prefer official and business-safe sources for the core product
- keep investigation workflows explainable before adding heavier ML

## Project Structure

The canonical code layout is:

- `domain` for entities and pure business rules
- `application` for use-case orchestration
- `infrastructure` for databases and source adapters
- `interfaces` for CLI and HTTP entrypoints

The repository still keeps older top-level modules as compatibility shims so existing imports and scripts continue to work while development uses that structure directly.

## Live Source Commands

Copy `.env.example` to `.env` and fill in any source credentials you need, especially `AISSTREAM_API_KEY`.

Then use:

```bash
docker compose up -d
.venv/bin/ocean-osint init-db
.venv/bin/ocean-osint ingest-source sallaum
.venv/bin/ocean-osint ingest-source grimaldi
.venv/bin/ocean-osint ingest-source nigerian_ports
.venv/bin/ocean-osint ingest-source official_sanctions
.venv/bin/ocean-osint ingest-source aisstream --messages 5
.venv/bin/ocean-osint live-carrier grimaldi
.venv/bin/ocean-osint source-health
```

Optional:

```bash
.venv/bin/ocean-osint ingest-source aisstream --messages 3 --mmsi 357123000
```
