# Architecture Notes

## Intentional Choices

This codebase started as a pragmatic MVP for a corridor-focused maritime OSINT tool, not as a textbook DDD sample.

Two choices were intentional from the start:

- use a layered ingest-first design before a full domain refactor
- use `SQLAlchemy Core` for engine/connection management while keeping SQL explicit

That second point matters: the project does use `SQLAlchemy`, but it uses the Core layer instead of the ORM. That was deliberate because the system is heavy on:

- append-oriented ingest
- explicit provenance storage
- PostGIS-friendly SQL
- predictable bulk inserts and read models

For an OSINT pipeline, explicit SQL is often easier to reason about than a deep ORM model graph.

## Canonical Structure

The canonical directory structure is now implemented as:

```text
src/ocean_osint/
  domain/
    models.py
    services/
  application/
    services/
  infrastructure/
    db/
    sources/
  interfaces/
    cli.py
    http/
```

Layer responsibilities:

- `domain`: entities, value objects, and pure business logic
- `application`: use-case orchestration such as ingesting a source or building a case snapshot
- `infrastructure`: database access, raw source adapters, external APIs
- `interfaces`: CLI and HTTP entrypoints

## Backwards Compatibility

Existing modules such as `ocean_osint.models`, `ocean_osint.services`, `ocean_osint.sources`, and `ocean_osint.storage` are still kept as compatibility shims so the current code and tests do not break while imports move toward the canonical layers.

## What This Means For Next Refactors

The next clean step is not "introduce ORM everywhere." It is:

1. keep SQLAlchemy Core in the repository layer
2. continue changing internal imports toward `domain`, `application`, `infrastructure`, and `interfaces`
3. add more explicit repository interfaces and adapter contracts where the OSINT workflows grow more complex
4. keep CLI/API thin and application-driven

That shape fits maritime OSINT better than a CRUD-first web app structure.
