# US To West Africa To Lagos Playbook

## Primary Question

Can the system tell which carrier vessel is relevant to a shipment or service on the `US -> West Africa -> Lagos` corridor, where it likely is, and whether Lagos has operationally acknowledged it?

## Corridor Reality

This use case is not generic global ship tracking. It is a narrower workflow:

- carrier publishes route intent
- a likely hull is assigned to the service
- AIS shows movement
- Lagos sources corroborate expected arrival or berth state

The system must distinguish between:

- a `service`
- a `voyage`
- a `specific hull`

That matters because carriers can rotate vessels.

## Key Sources

### Carrier Intent

- `Sallaum` schedule pages
- `Grimaldi` public fleet and service context

### Movement

- `AISstream`
- future optional local AIS or other open/regional sources

### Destination Corroboration

- Nigerian Ports Authority shipping position pages
- PTML or related public terminal context where available

### Risk

- official sanctions sources

## Core Case States

A tracked case on this corridor may move through these states:

1. `service_identified`
2. `candidate_vessel_identified`
3. `atlantic_transit`
4. `lagos_bound`
5. `lagos_expected`
6. `awaiting_berth`
7. `berthed`
8. `departed`
9. `degraded_source_review`

## Signals To Watch

- declared destination includes `Lagos`, `Tin Can`, `PTML`, `Apapa`, or relevant variants
- route geometry suggests Lagos approach
- schedule ETA and movement ETA drift apart
- AIS goes dark during an important corridor segment
- Lagos corroboration appears before or after AIS expectation
- schedule source becomes stale

## Recommended Alerts

- `late_arrival`
- `destination_changed`
- `ais_gap`
- `schedule_stale`
- `lagos_expected_detected`
- `lagos_awaiting_berth_detected`
- `lagos_berthed_detected`
- `watchlist_match`

## Analyst Workflow

If the case confidence drops:

1. inspect the current hull candidate
2. inspect service-level schedule data
3. compare AIS destination text and movement
4. review Lagos corroboration page manually
5. consult analyst-only tools like `Equasis` or `MarineTraffic`
6. escalate to satellite or GFW corroboration only if needed

## Success Criteria

This playbook succeeds when a user can answer:

- what service am I following?
- what hull is most likely attached right now?
- what evidence supports that?
- is Lagos expecting or handling it?
- is any key source stale or degraded?
