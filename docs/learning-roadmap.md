# Learning Roadmap

## Week 1: AIS Fundamentals

Learn:

- what AIS is
- how NMEA sentences look
- the difference between `IMO`, `MMSI`, call sign, and name
- why coverage gaps and spoofing matter

Deliverable:

- explain the `receive -> decode -> store -> query -> visualize -> detect` loop in your own words

## Week 2: Spatial Storage And Runtime

Learn:

- why `PostgreSQL + PostGIS` fits this problem
- how geofences and track lookups work
- how Docker makes the local stack reproducible

Deliverable:

- run the local stack and understand the main schema

## Week 3: Identity, Services, And Voyages

Learn:

- why service tracking differs from hull tracking
- how fleet rotation affects shipment visibility
- how to model evidence and claims

Deliverable:

- describe how a `TrackingCase` can remain valid when the underlying vessel changes

## Week 4: Source Behavior

Learn:

- which sources are product-safe
- which are analyst-only
- how stale data should be surfaced
- why source health matters

Deliverable:

- explain fallback behavior for a broken schedule parser

## Week 5: Corridor Logic

Learn:

- Lagos-bound inference
- ETA drift
- arrival versus berth status
- schedule versus movement contradictions

Deliverable:

- explain the difference between `carrier-declared`, `AIS-observed`, and `port-confirmed`

## Week 6: Investigation Layer

Learn:

- when to escalate to GFW or Sentinel imagery
- how sanctions evidence should be linked
- how to think like an analyst instead of a dashboard consumer

Deliverable:

- produce a case explanation with evidence, uncertainty, and recommended next checks
