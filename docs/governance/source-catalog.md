# Source Catalog

## Purpose

This catalog defines how each source should be treated by the product.

## Fields

Each source entry should eventually map to code and operational metadata:

- `name`
- `source_class`
- `automation_safety`
- `business_safe_default`
- `role`
- `health_expectation`
- `fallback_behavior`

## Source Entries

### AISstream

- source_class: `public_api_terms`
- automation_safety: `moderate`
- business_safe_default: `yes`, with caution
- role: live AIS bootstrap
- health_expectation: best-effort, replaceable
- fallback_behavior: mark movement freshness low if feed is stale

### Sallaum Schedule Pages

- source_class: `public_api_terms`
- automation_safety: `fragile_scraper`
- business_safe_default: `yes`, if rate-limited and monitored
- role: route intent
- health_expectation: parser break risk
- fallback_behavior: retain last snapshot, mark schedule claims stale, continue voyage and AIS tracking

### Grimaldi Public Pages

- source_class: `public_api_terms`
- automation_safety: `fragile_scraper`
- business_safe_default: `yes`, if rate-limited and monitored
- role: route and fleet context
- health_expectation: parser break risk
- fallback_behavior: same as schedule scrapers

### Nigerian Ports Authority Shipping Position

- source_class: `analyst_reference_only` initially
- automation_safety: `validation_required`
- business_safe_default: `manual_first`
- role: Lagos corroboration
- health_expectation: useful but structurally fragile
- fallback_behavior: keep manual corroboration workflow until measured reliable

### Official Sanctions Lists

- source_class: `open_data` or `public_api_terms`
- automation_safety: `high`
- business_safe_default: `yes`
- role: core risk enrichment
- health_expectation: stable official updates
- fallback_behavior: surface last refresh date clearly

### OpenSanctions

- source_class: `noncommercial_or_license_limited`
- automation_safety: `high`
- business_safe_default: `no`
- role: optional research enrichment
- health_expectation: technically stable, licensing-sensitive
- fallback_behavior: not required for core product

### Global Fishing Watch

- source_class: `public_api_terms`
- automation_safety: `high`
- business_safe_default: `yes`
- role: derived events and SAR corroboration
- health_expectation: stable token-based access
- fallback_behavior: investigation layer degrades, not core movement layer

### MarineCadastre

- source_class: `open_data`
- automation_safety: `high`
- business_safe_default: `yes`
- role: historical backfill and test fixtures
- health_expectation: stable archive
- fallback_behavior: none required for live tracking

### Equasis

- source_class: `analyst_reference_only`
- automation_safety: `human_in_loop`
- business_safe_default: `manual`
- role: identity and ownership research
- health_expectation: analyst workflow
- fallback_behavior: not required for core automation

### IMO GISIS

- source_class: `analyst_reference_only`
- automation_safety: `human_in_loop`
- business_safe_default: `manual`
- role: identity and inspection research
- health_expectation: analyst workflow
- fallback_behavior: not required for core automation
