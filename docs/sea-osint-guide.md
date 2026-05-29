# Sea OSINT Guide

## Purpose

This guide explains how to build an open-data-first maritime intelligence system that is useful in practice, not just interesting in theory. The target use case is third-party carrier tracking on the `US -> West Africa -> Lagos` corridor, especially for ro-ro operators such as `Sallaum` and `Grimaldi`.

The core discipline is simple:

`receive -> decode -> store -> correlate -> explain`

## The Conceptual Anchor: AIS

Most maritime OSINT starts with `AIS` (Automatic Identification System). Ships broadcast identity and movement data over VHF radio. That broadcast can be received directly by coastal receivers or redistributed through public and commercial services.

AIS is powerful, but it is not complete truth:

- coverage is uneven
- some positions are delayed or missing
- identity fields can be wrong or manipulated
- AIS silence can be technical, normal, or suspicious

Treat AIS as the main public movement signal, not as infallible ground truth.

## The Four Core Identifiers

You should think about vessel identity using a strength ladder:

1. `IMO`: strongest long-term hull identifier
2. `MMSI`: strong operational radio identifier, but it can change
3. `Call sign`: useful but registry-bound
4. `Vessel name`: weakest and easiest to change

For long-running case tracking, `IMO` is the anchor. For live correlation, `MMSI` is often the first field you receive.

## The Product Model

This system is not just "track a dot on a map." It separates several kinds of truth:

- `AIS-observed`: where the vessel appears to be moving
- `carrier-declared`: what the schedule or carrier page says should happen
- `port-confirmed`: what a port source or operational page shows
- `risk-enriched`: sanctions, watchlist, detention, or related warnings
- `analyst-asserted`: a claim a human made from research

The application stores the evidence behind each claim so the user can see why the system believes something.

## The Real Business Problem

The corridor-first constraint matters. The first product should answer:

- which likely vessel is carrying this service or shipment?
- where is it now?
- is it still plausibly bound for Lagos?
- has Lagos, PTML, Tin Can, or another relevant port source acknowledged it?
- is the schedule stale, drifting, or contradicted by movement?

That is much more realistic than trying to become a global tracker for every ship.

## Open-Only Means Honest Trade-Offs

This project uses only:

- open-source software
- public data portals
- public or registration-based APIs
- public websites that can be used carefully
- free public satellite and derived detection products

This project does not assume:

- paid satellite AIS
- LRIT
- restricted VMS
- proprietary fleet databases
- contract-only shipping intelligence feeds

The result is a very useful `best-effort` system, not guaranteed global near-real-time coverage.

## Source Ladder

### 1. Live AIS

Use public or free live AIS sources to get movement data.

Examples:

- `AISstream` for best-effort live AIS bootstrap
- optional future local AIS reception via `AIS-catcher` or `rtl-ais`

### 2. Historical AIS

Use public historical datasets for:

- backfilling tracks
- testing queries
- ETA and route heuristics
- building normalization fixtures

Examples:

- `MarineCadastre` for U.S. waters

### 3. Service And Schedule Context

Carrier sites provide route intent, but they are fragile and often scraper-based.

Examples:

- `Sallaum` schedule pages
- `Grimaldi` public fleet and service context

These should degrade gracefully:

- keep the last verified snapshot
- mark schedule-derived claims as stale
- continue AIS-based tracking

### 4. Port Corroboration

Port and terminal sources matter most near destination.

Examples:

- Nigerian Ports Authority public shipping position pages

These are highly useful, but they should start as validated-manual or cautiously automated inputs until update reliability is proven.

### 5. Risk And Compliance

Business-safe default path:

- official `OFAC`
- official `EU`
- official `UN`
- official `UK`

Optional research enrichment:

- `OpenSanctions`, only where the usage terms fit the deployment context

### 6. Satellite Corroboration

Use satellite and derived detections as escalation logic, not the default backbone.

Examples:

- `Global Fishing Watch` derived presence, events, and SAR detections
- `Copernicus Data Space` manual Sentinel-1 and Sentinel-2 checks

## Automation-Safe Vs Analyst-Only

This distinction prevents fragile systems.

### Automation-Safe Or Core-Friendly

- official sanctions downloads
- `Global Fishing Watch` APIs
- `Copernicus Data Space`
- `OpenStreetMap` and `Overpass`
- validated schedule parsers
- validated Lagos corroboration connectors

### Analyst-Only Or Human-In-The-Loop

- `Equasis`
- `IMO GISIS`
- `MarineTraffic`
- `VesselFinder`
- `MyShipTracking`
- general search and media research

Analyst sources still matter. They just should not silently power the product as if they were stable machine feeds.

## Data Model

The system should model:

- `Vessel`
- `TrackedService`
- `TrackedVoyage`
- `TrackingCase`
- `PositionReport`
- `PortEvent`
- `VoyageSignal`
- `RiskMatch`
- `Claim`
- `EvidenceLink`
- `SourceHealth`
- `RawIngestRecord`

The key design choice is separating `service or voyage tracking` from `specific hull tracking`. A shipment-relevant service may switch vessels, so the product cannot assume the watched object is always one hull.

## Provenance Rules

Every meaningful output should answer:

- what source produced it?
- when was it observed?
- what raw payload or snapshot supports it?
- how current is it?
- what confidence does the system assign?

Raw payload storage is mandatory for reproducibility and analyst trust.

## Source Health Rules

Every connector should expose:

- `last_success_at`
- `source_status`
- `parser_version`
- `stale_after`
- `degraded_reason`

Never silently show stale schedule output as current truth.

## Storage And Runtime

The default local stack should be:

- `Docker Compose`
- `PostgreSQL`
- `PostGIS`
- Python application services

This gives you:

- stable local setup
- good spatial queries
- strong foundation for port geofences and track lookups
- a direct path to API and CLI development

## Build Sequence

### Phase 1

Write the documentation and governance contract first.

### Phase 2

Create the Docker/Postgres/PostGIS project skeleton, schema, and tests.

### Phase 3

Build corridor-first connectors with fixtures and degraded-source behavior.

### Phase 4

Implement corridor logic:

- identity resolution
- voyage/service association
- Lagos-bound inference
- ETA drift
- schedule stale warnings
- arrival and berth state logic

### Phase 5

Ship the first CLI and API workflow before rich UI work.

### Phase 6

Add investigation workflows:

- GFW SAR corroboration
- Sentinel checks
- analyst playbooks

## What Success Looks Like

A useful first build should let a user:

- watch a `Sallaum` or `Grimaldi` service or vessel
- see the most likely linked hull and why
- view the latest AIS-based movement
- compare that movement to carrier-declared route intent
- see Lagos corroboration when present
- understand whether any source is stale or degraded
- inspect sanctions or watchlist evidence

## What To Delay

Do not let these slow the first useful build:

- custom SAR detection pipelines
- Kafka
- ClickHouse
- global ambitions
- natural-language SQL interfaces

Those are valid later, but the corridor product should come first.

## Closing Principle

The goal is not to pretend open maritime OSINT is perfect. The goal is to build an honest, inspectable, useful system that combines:

- movement
- intent
- corroboration
- risk
- evidence

If the system tells the truth about its own uncertainty, it will be far more valuable than a prettier map that overclaims certainty.
