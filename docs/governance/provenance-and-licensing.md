# Provenance And Licensing

## Provenance Rules

Every connector and derived claim must preserve:

- source name
- source class
- observed time
- received time
- raw payload or captured snapshot reference
- parser version
- content hash when possible

Derived claims should never exist without a path back to evidence.

## Minimum Evidence Standard

A claim such as `bound_for_lagos` or `watchlist_match` should be traceable to one or more of:

- raw AIS payload
- normalized AIS position
- stored schedule snapshot
- stored Lagos page snapshot
- sanctions list record
- analyst note

## Source Health Metadata

Every source should record:

- `last_success_at`
- `source_status`
- `stale_after`
- `parser_version`
- `degraded_reason`

This metadata should be queryable and visible to the user-facing layer.

## Licensing Policy

The project distinguishes software licensing from data licensing.

### Software

Prefer open-source libraries and tools with clear permissive or acceptable copyleft terms for local development and deployment.

### Data

Treat data terms independently. Public access does not always mean unrestricted business use.

## Business-Safe Default Path

For the core business workflow, prefer:

- official government sanctions lists
- public portals with documented terms
- public APIs with explicit attribution and usage rules

Use `OpenSanctions` and similar enrichments only when the deployment context fits the data terms.

## Scraping Policy

Scrapers must:

- respect rate limits
- store the last successful snapshot
- expose stale state when parsing fails
- avoid silent failure

## Product Language

The application and docs should never imply:

- guaranteed global real-time tracking
- navigation-grade reliability
- certainty where only probabilistic linkage exists

The system should be explicit when a conclusion is inferred rather than directly observed.
