# Build Guide

## Objective

Build the first useful corridor-focused maritime OSINT system as a multi-signal corridor monitor with:

- `Docker Compose`
- `PostgreSQL + PostGIS`
- Python services
- automated tests from the start

## Milestone Order

### 1. Docs And Governance

Write the docs package that defines:

- source classes
- provenance rules
- source health rules
- corridor scope
- analyst-only versus automation-safe boundaries

### 2. Bootstrap The Runtime

Create:

- `docker-compose.yml`
- Python project metadata
- `src/ocean_osint/`
- layered directories for `domain`, `application`, `infrastructure`, and `interfaces`
- database schema
- test harness

Expected outcome:

- a reproducible local stack starts with one command
- tests run locally and in containers

### 3. Implement The Core Model

Build tables and models for:

- raw ingest
- vessel identity
- tracked services
- tracked voyages
- tracking cases
- claims and evidence
- source health

Expected outcome:

- the schema can represent both a specific hull and a shipment-relevant service

### 4. Add Corridor Connectors

Start with:

- `Sallaum`
- `Grimaldi`
- `AISstream`
- official sanctions sources
- manual-first `NPA`

Carrier schedule scrapers should follow the dedicated `Grimaldi And Sallaum Scraping Guide` so raw snapshots, degradation handling, and parser regressions are treated as first-class concerns.

Expected outcome:

- normalized records with provenance
- stale-data behavior for fragile sources
- CLI-driven ingest commands so each source can be fetched and reviewed deliberately
- source adapters that follow `fetch -> raw blob -> normalized events -> health update`
- schedule scrapers that degrade visibly and keep raw snapshots for review

### 5. Add Corridor Logic

Implement:

- identity resolution
- service-to-vessel association
- Lagos-bound inference
- ETA drift checks
- schedule stale warnings
- arrival and berth logic

### 6. Ship CLI And API

Provide:

- watch a service or hull
- refresh sources
- inspect case timelines
- inspect evidence and source health

## Testing Expectations

Tests are not optional. Add them from the beginning:

- schema smoke tests
- parser unit tests
- normalization snapshot tests
- identity resolution tests
- alert logic tests
- degraded source tests

## Review Checkpoints

Pause after:

1. docs package
2. Docker/Postgres bootstrap plus schema/tests
3. first connectors
4. first heuristics
5. first CLI/API flow

At each checkpoint, summarize:

- what works
- what is still manual
- what broke
- what comes next
