# Open Data Guide

## Source Classes

Every source in this project should be labeled with one of these classes:

- `open_data`
- `public_api_terms`
- `noncommercial_or_license_limited`
- `analyst_reference_only`

This prevents the codebase from quietly treating all public-looking sources as equally safe for product use.

## Core Product Sources

### `AISstream`

- class: `public_api_terms`
- role: best-effort live AIS bootstrap
- notes: useful for MVP experimentation and live movement, but not guaranteed infrastructure

### Nigerian Ports Authority Shipping Position

- class: `analyst_reference_only` initially
- role: Lagos corroboration
- notes: can move toward cautious automation only after parser stability and update cadence are validated

### `Sallaum` Public Schedules

- class: `public_api_terms` or `analyst_reference_only`, depending on implementation approach
- role: route intent
- notes: scraper-based and fragile; schedule claims must become stale when parsing fails

### `Grimaldi` Public Fleet And Service Pages

- class: `public_api_terms` or `analyst_reference_only`, depending on implementation approach
- role: route and fleet context
- notes: useful but weaker than direct operational feeds

### Official Sanctions Lists

- class: `open_data` or `public_api_terms`, depending on publisher
- role: business-safe risk enrichment
- examples: `OFAC`, `EU`, `UN`, `UK`

### `OpenSanctions`

- class: `noncommercial_or_license_limited`
- role: optional research-oriented enrichment
- notes: useful for aggregation, but not the default business-safe path

### `Global Fishing Watch`

- class: `public_api_terms`
- role: derived presence, events, and SAR corroboration
- notes: good escalation and research value; not a raw global AIS replacement

### `MarineCadastre`

- class: `open_data`
- role: historical AIS training and backfill in U.S. waters

### `Digitraffic` And `BarentsWatch`

- class: `open_data` or `public_api_terms`
- role: exemplars of high-quality public regional feeds
- notes: useful for learning and expansion, but not core to the Lagos MVP

## Excluded From The Open-Only MVP

- `LRIT`
- restricted fisheries `VMS`
- paid satellite AIS
- paid imagery
- contract-only maritime data platforms

## Source Use Policy

The core product should prefer sources that are:

- legally clear for business use
- technically stable enough to monitor
- capable of provenance capture
- capable of source health monitoring

Analyst-only sources remain valuable, but should be surfaced as research aids rather than hidden machine dependencies.
