# Challenge Resource Pack

This pack is meant to help an engineer rebuild a corridor-focused maritime OSINT system without giving away the full implementation.

## Included Resources

- `tests/fixtures/challenge_resource_pack.json`
  - synthetic shipment records
  - synthetic live vessel positions
  - synthetic vessel history points and events
  - malformed and stale payload examples
- `tests/fixtures/challenge_live_stack_snapshot.json`
  - non-sensitive snapshot of the running Docker stack
  - real API/DB sample shapes
  - real observed failure modes from the local environment
- `tests/fixtures/challenge_malicious_payload.json`
  - one safe-to-store, safe-to-parse malicious input for defensive testing
- `docs/challenge-source-policy-guide.md`
  - source classification and operational policy

## Intended Use

Use these resources to test whether a candidate solution can:

- correlate a shipment to a likely vessel
- show current vessel state with provenance
- build a track from history points
- detect stale or malformed upstream data
- handle hostile input safely
- classify data sources consistently
- reason about real operational degradation, not just happy-path fixtures

## What This Pack Intentionally Omits

- exact database schema
- exact repository contracts
- exact matching heuristics
- exact API response shape
- exact refresh cadence
- production source credentials

## Notes On The Live Stack Snapshot

- The live stack snapshot is intentionally limited to non-sensitive fields.
- It is a point-in-time example, not a contract.
- Candidates should treat it as a realistic reference for shapes, statuses, and failure handling rather than something to hardcode against.

## Expected Candidate Behaviors

- raw payloads should be persisted before normalization
- invalid payloads should be rejected or quarantined with a reason
- stale payloads should not silently overwrite fresher data
- hostile strings should be stored as inert text and escaped on output
- source policy should affect automation, health scoring, and fallback behavior
