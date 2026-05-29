# Free and OSINT Maritime Position Feeds for Higher-Frequency Vessel Tracking

## Executive summary

Your core problem (hours between updates) is usually not an “API polling” issue—it is an *AIS coverage + AIS transmission cadence* issue. AIS is a VHF broadcast system; when a vessel is out of line-of-sight of terrestrial receivers, updates depend on whichever satellite/receiver network your provider has, and open-ocean gaps (signal loss) are widely observed in practice. citeturn3search30turn15search19

In 2026, there is **no fully free, fully reliable, real-time, global AIS feed** with a published uptime/SLA. The closest “free + global-ish + streamable” option is **AISStream (aisstream.io)**, but it is explicitly in **BETA with no SLA** and imposes practical constraints (API key, backpressure, subscription timing, filtering ceilings). citeturn14view1turn7view0

So the realistic OSINT-first strategy for “more frequent + more reliable” coverage is a **multi-source architecture**:
- Keep your current global websocket source (AISStream), but reduce its failure modes (filters, reconnection discipline, buffering/backpressure). citeturn14view1  
- Add **high-authority governmental open AIS** where available (notably Norway and Finland). These feeds are genuinely near-real-time and legally re-usable under explicit open licences, but **they are geographically limited**. citeturn9view1turn11view0turn7view3  
- For a step-change in *reliability and latency where you care most* (you’re in **entity["city","Lagos","lagos, nigeria"]**), the most practical low-cost OSINT move is to **deploy your own AIS receivers** (RTL‑SDR / dedicated AIS receiver) in strategic coastal locations and (optionally) join a feeder programme—because “free global minute-level coverage” typically requires somebody’s infrastructure. citeturn5search1turn7view2turn15search19  

Assumptions used in this report: global vessel tracking goal; free/OSINT-first; integrate into an existing Python ingestion pipeline; streaming (WebSocket/MQTT/TCP) preferred; you can also ingest REST/CSV where it helps.

## Ranked shortlist of practical options

Below are the **top 8** sources/options ranked by (a) ability to improve update frequency/coverage in practice, (b) cost, (c) integration feasibility, and (d) OSINT credibility. “Integration effort” is your requested scale: quick (<1 day), moderate (1–3 days), heavy (>3 days).

### Ranked shortlist

1) **AISStream global websocket (keep, but “harden” it)**  
A free websocket stream positioned as global and real-time, supporting bounding boxes and MMSI/message-type filters. It is a straightforward fit for your existing websocket ingestion pattern, but it is **BETA with no SLA**, and you must handle backpressure (they may close connections if your receive queue grows). It also requires sending a subscription within 3 seconds and caps MMSI filters (max 50). Best used as your *global baseline* plus other sources to fill holes. **Effort: quick** (you already integrate a similar stream; focus on reliability and filters). citeturn14view1turn7view1turn14view0

2) **Deploy your own coastal AIS receivers (RTL‑SDR / AIS receiver) + stream into your pipeline**  
This is the cheapest way to guarantee *sub-minute updates* in your priority region (e.g., Gulf of Guinea approaches), because you control the receiver uptime and can place antennas where you need coverage. This is OSINT in the strictest sense (you receive the public VHF broadcast yourself). It won’t make you global overnight, but it eliminates “hours between updates” for vessels you care about near your receivers. X threads show hobbyist/OSINT operators running home AIS reception pipelines with SDR hardware. **Effort: heavy** (hardware, siting, ops), but the payoff is large for local reliability. citeturn5search1turn15search19

3) **Norwegian open AIS TCP feed (raw NMEA over TCP, no registration)**  
**entity["organization","Norwegian Coastal Administration","kystverket maritime admin"]** publishes open real-time AIS accessible via a TCP endpoint (raw NMEA sentences, IEC 62320‑1). It is free, explicitly open-licensed, and high-credibility. Geographic coverage is Norwegian waters (and associated zones) and excludes certain small vessel categories. Great for improving quality in a key region and for validating/benchmarking your anomaly detection. **Effort: quick** (TCP client + NMEA decode). citeturn9view1turn9view3turn7view4turn13view3

4) **Finland Digitraffic Marine AIS (MQTT-over-WebSocket streaming + REST fallback)**  
**entity["company","Fintraffic","traffic management finland"]** provides open marine AIS data with both REST and near-real-time push via MQTT over WebSockets (topics per MMSI; separate metadata/location messages; CC BY 4.0 licensing). This is unusually developer-friendly for official AIS and fits your streaming pipeline well. It filters certain AIS categories (e.g., all fishing vessels type 30) and imposes rate-limiting/request discipline. **Effort: moderate** (MQTT/WebSocket client + topic strategy + normalisation). citeturn8view0turn9view0turn11view0turn12view1

5) **BarentsWatch Live AIS API (official, authenticated, streaming HTTP)**  
**entity["organization","BarentsWatch","norwegian maritime open data"]** exposes streaming endpoints for AIS (including GeoJSON output) and “latest positions” endpoints. Data is collected from terrestrial stations, offshore stations organised by **entity["company","Equinor","norway energy company"]**, and Norwegian satellites, but only within defined Norwegian zones and with vessel-category exclusions. Terms require authentication and attribution, and they may charge fees in high-load scenarios. **Effort: moderate** (OAuth2 client credentials + streaming ingestion). citeturn7view3turn21view0turn13view0

6) **AISHub contributor programme (reciprocal access; requires you feed real AIS)**  
**entity["organization","AISHub","ais data exchange platform"]** is not a “take for free” public feed; it is a reciprocal model: you must provide at least one raw AIS NMEA feed, meet uptime/quality conditions, and then you can use aggregated data. They explicitly forbid contributing scraped/public-site data. Their own terms state contributors may use aggregated data for free, but community discussion suggests their previous “all-stations NMEA stream” changed around mid‑2024 (legacy access may still exist). Strong option if you’re willing to operate receivers and want broader access without paying commercial satellite rates. **Effort: heavy** (hardware + ops + onboarding). citeturn7view2turn19search3

7) **MarineTraffic receiver-station ecosystem (low-cost if you can feed; otherwise paid APIs)**  
**entity["company","MarineTraffic","ais tracking platform"]** offers commercial AIS APIs (paid) and a receiver-station ecosystem (you feed AIS data and get benefits). If you can become a feeder (own antenna + receiver), this can be a practical way to improve access; if not, it is mostly a paid path. **Effort: heavy** if via feeder route; otherwise not “free”. citeturn4search19turn16search5turn1search5

8) **Public community “single-station” NMEA endpoints and dashboards (opportunistic, brittle)**  
A living OSINT vein exists: individual stations publish TCP/SSE endpoints (often undocumented, sometimes unstable). The most cited example is the Embry‑Riddle station feed (Florida) and a set of AIS-catcher community dashboards/endpoints. Practically: good for experiments and occasional gap-filling in specific areas; unreliable as a backbone, and you must treat ToS/permissions carefully. **Effort: moderate** (endpoint wrangling + monitoring + frequent breakage handling). citeturn17view0turn19search0turn19search6

### Comparison table of key metrics

| Source / option | Update frequency (typical) | Coverage | Access method | Auth required | Cost | Notes |
|---|---:|---|---|---|---|---|
| AISStream (global baseline) citeturn14view1turn14view0 | Streaming; “real-time” (provider claim) | Global network claim | WebSocket (JSON) | API key | Free | BETA, no SLA; must send subscription within 3s; max 50 MMSIs; backpressure can close connection. citeturn14view1 |
| Your own AIS receivers citeturn5search1turn15search19 | Seconds–tens of seconds (local terrestrial) | Local (where antennas see VHF) | RF → NMEA (TCP/UDP/MQTT/HTTP) | No | Low-cost hardware | Most reliable way to stop “hours between updates” in your priority region; requires siting/ops. |
| Norwegian open TCP feed citeturn9view1turn7view4turn9view3 | Real-time stream | Coastal Norway + zones | TCP (raw NMEA / IEC 62320‑1) | No | Free | Open access; excludes small fishing/recreational categories; useful benchmark feed. citeturn9view1turn13view3 |
| Finland Digitraffic (marine AIS) citeturn8view0turn11view0 | Streaming (MQTT) + REST | Finnish/Baltic region | MQTT over WebSocket + REST | No (but rate limits) | Free | CC BY 4.0; topic-per-MMSI; fishing vessels filtered (type 30). citeturn9view0turn12view1 |
| BarentsWatch Live AIS API citeturn7view3turn21view0 | Streaming HTTP | Norwegian zones | HTTP streaming + REST-style endpoints | Yes (OpenID Connect) | Free (but high-load may incur fees) | Includes satellites + offshore stations; explicit legal terms and attribution. citeturn13view0turn7view3 |
| AISHub contributor model citeturn7view2turn19search3 | Near-real-time if you qualify | Aggregated network (varies) | Usually UDP/TCP NMEA + API | Yes (account/API key; requires contributing feed) | “Free” if contributing | Requires minimum coverage/uptime; strict ban on using scraped/public feeds as input. citeturn7view2 |
| MarineTraffic ecosystem citeturn1search5turn16search5turn4search19 | Provider-dependent | Global (commercial) | Paid REST APIs; feeder programmes | Yes | Mostly paid (unless feeder benefits) | Use if you can justify cost or become a feeder; ToS-driven. |
| Community endpoints list (opportunistic) citeturn17view0turn19search0 | Variable | Local to each station | TCP/SSE/audio SDR → decode | Usually none | Free | Unstable; permissions unclear; treat as best-effort only. |

## Deep catalogue starting with x.com and github.com

This section lists the **free/OSINT maritime position sources and integration-relevant projects** found by prioritising github.com and x.com first, then expanding into official/government and community references. It is not possible to guarantee a complete list of every AIS-related post/repo on the internet; instead, this is a *maximally inclusive catalogue of the distinct sources and “feeds that actually exist”* surfaced in the research and validated by primary pages.

### GitHub-first: concrete feeds + reference implementations

**AISStream official GitHub organisation + examples**  
The official account describes AISStream as a free websocket API and links to examples and data models. Useful for (a) canonical subscription payload, (b) message-type filtering, (c) OpenAPI models. citeturn7view0turn7view1turn14view1

**Norwegian open feed reference implementations**  
Multiple repos document connecting to the Norwegian TCP feed and decoding raw NMEA AIS sentences, including a .NET receiver and a Python microservice approach. These are valuable because they show expected throughput and operational patterns (rolling logs, observable pipelines). citeturn7view4turn16search0turn16search14

**Digitraffic MQTT ingestion examples and downstream integrations**  
The Digitraffic marine page itself provides a Python MQTT/WebSocket example and exact topic patterns; additional GitHub projects demonstrate “subscribe → parse → forward to another system” patterns. citeturn8view0turn4search16turn6search9

**AIS-catcher ecosystem (open-source receiver pipeline)**  
AIS-catcher docs and discussions (and community references) indicate it is used to receive/decode AIS and can output via MQTT; discussions also track changes in community feed availability. citeturn4search13turn19search3turn17view0

### X-first: OSINT operator signals and undocumented-feed breadcrumbs

**DIY AIS reception in the wild (hardware + where to upload feeds)**  
Posts show operators running home AIS reception using SDR hardware and explicitly name the usual destinations (AIS-catcher, AISHub, MarineTraffic, etc.). This matters because it confirms the “feeder” path is alive, and that the practical way to increase update frequency in a region is still: *receive locally, then share/aggregate*. citeturn5search0turn5search1turn5search2turn5search3

### Official/government sources (highest OSINT credibility)

**Norwegian open AIS access (raw TCP + developer APIs)**  
The Norwegian Coastal Administration describes open AIS access, its legal basis (NLOD), and gives the TCP endpoint; it also points to BarentsWatch developer endpoints and indicates data are updated automatically in their services. citeturn9view1turn7view3turn13view3

**BarentsWatch Live AIS API (streaming endpoints and examples)**  
BarentsWatch provides explicit examples for continuous streams, “latest position”, and tracks, plus option for GeoJSON output with richer vessel fields. citeturn21view0turn13view0turn7view3

**Fintraffic Digitraffic Marine AIS (REST + MQTT over WebSocket)**  
Digitraffic provides exact REST endpoints, the MQTT broker address, topic schema, and message formats; it is CC BY 4.0 licensed. It also documents request limiting and caching, which matters for reliability engineering. citeturn8view0turn11view0turn12view1turn9view0

### Community-maintained indices and “single-station” feeds

**OpenNauticalChart “AIS-Sources” living page**  
A maintained list of AIS reception sources including the Norwegian TCP feed, the Embry‑Riddle station feed (Florida, TCP 4000), and multiple community dashboards/endpoints (some including an SSE pattern and a command-line extraction example). Consider this a watchlist rather than a stable dependency. citeturn17view0turn19search1

**Embry‑Riddle / SSIA AIS feed (Florida)**  
Widely referenced as an accessible TCP feed for AIS in the Daytona Beach area, but the station’s own page currently indicates receiver trouble, so treat it as unreliable until you can confirm it is repaired. citeturn19search0turn19search6

## Integration notes, preprocessing, legal risks, and confidence scoring

### Practical ingestion guidance by protocol

**WebSocket feeds (AISStream)**  
Use bounding boxes and MMSI filters aggressively to keep message rates manageable; the documentation explicitly warns you need bandwidth/CPU to process high message volumes if you subscribe world-wide, and the service may close connections if your queue grows. citeturn14view1  
Also: AISStream caps MMSI filters at 50 and throttles subscription updates (max 1/sec). citeturn14view1

**MQTT-over-WebSocket feeds (Digitraffic)**  
Digitraffic is unusually well-specified: connect to the documented broker address and subscribe to `vessels-v2/#` or to per-MMSI topics. Location messages and metadata messages have different timestamp units (seconds vs milliseconds)—you must normalise. citeturn8view0  
Digitraffic also documents request limits and caching; while those notes are written for HTTP, they hint at the broader operating model: do not reconnect/poll aggressively; subscribe to relevant status topics to avoid disconnects. citeturn12view1turn12view0

**Raw TCP NMEA feeds (Norwegian open feed; some community stations)**  
Raw NMEA (AIVDM/AIVDO/variants) is efficient and easy to integrate if you already have an AIS decoder library. The Norwegian provider explicitly states the TCP endpoint and that the stream is IEC 62320‑1 encoded; third-party examples show how to decode and log. citeturn9view1turn9view3turn7view4

### Normalisation and deduping checklist

**Minimum “normalised position event” fields** (recommended):
- `source_id` (feed name + key)
- `source_type` (official/community/self_rx/commercial)
- `mmsi` (string)
- `imo` (optional)
- `ts_utc` (datetime, UTC)
- `lat`, `lon` (float)
- `sog`, `cog`, `heading` (optional)
- `nav_status` (optional)
- `raw_payload` (optional, for audit)

**Timezone and timestamp pitfalls**
- Digitraffic: metadata timestamp is milliseconds; location `time` is seconds; normalise both to UTC seconds. citeturn8view0  
- BarentsWatch examples use ISO timestamps with offsets; parse to UTC consistently. citeturn21view0  
- AISStream shows message metadata `time_utc` and embedded message fields; treat metadata time as the canonical ingest timestamp when present. citeturn14view1  

**Deduping heuristics (practical)**
- Primary key candidate: `(mmsi, ts_utc_rounded_to_1s, lat_rounded_5dp, lon_rounded_5dp, source_id)`  
- Cross-source dedupe: if two sources report within ±10 seconds and within (say) 50–150 metres for the same MMSI, treat as duplicates and keep the higher-confidence source version (see scoring below).

### Legal/terms and privacy risks

**Do not build on Terms-of-Service violations as a “data source.”**  
Many AIS map sites are consumer UIs, not data feeds. Scraping them can violate ToS and can get your IPs blocked; it may also contaminate your downstream redistribution rights. AISHub explicitly forbids contributors from providing scraped/public-source AIS data. citeturn7view2  

**Respect vessel-category exclusions**  
Norwegian open access excludes fishing vessels under 15m and recreational craft under 45m, and BarentsWatch documents similar exclusions in its open AIS scope. Digitraffic filters some vessel types (e.g., fishing vessel type 30) and modifies vessel-type codes. These are privacy/regulatory and must propagate into your product expectations (“coverage gaps” may be policy). citeturn9view1turn7view3turn9view0

**Open licences and attribution obligations**
- BarentsWatch data is generally made available under NLOD and requires attribution; it also warns about potential fees if you generate high server load. citeturn13view0turn13view3  
- Digitraffic is CC BY 4.0 licensed and provides explicit attribution text. citeturn11view0  

### Suggested confidence scoring heuristics

A simple but effective model is:  
`confidence = source_weight × freshness_weight × kinematics_weight × corroboration_weight`

**Source weights (starting point)**
- Official governmental open feeds: 0.9–1.0 (e.g., Norway TCP, BarentsWatch, Digitraffic). citeturn9view1turn11view0turn7view3  
- Large aggregator BETA/no-SLA feeds: 0.6–0.85 (AISStream). citeturn14view1  
- Community single-station endpoints: 0.2–0.6 (variable uptime/unknown governance). citeturn17view0turn19search6  
- Self-received AIS (your own receivers): 0.8–1.0 locally (but 0.0 outside the RF footprint). citeturn15search19turn5search1  

**Freshness weight**
- Exponential decay (you already use this idea): half-life 5–30 minutes for “live tracking”, longer for “strategic monitoring”. (Your current half-life of hours is appropriate for gap-filling; not for “live”.)

**Kinematics weight**
- Penalise impossible implied speeds and repeated fixed-point loops (you already implemented these detectors).  
- Add penalties for implausible turn rates and “teleport” jumps when signals resume after a gap.

**Corroboration weight**
- Boost if ≥2 independent sources agree within time/space tolerances.
- Penalise if sources disagree strongly (keep both, but lower confidence and flag anomaly).

### Example payloads and ingestion snippets for top sources

Below are Python-oriented patterns that fit your existing pipeline approach (websocket + ingestion + normalisation).

#### AISStream ingestion (WebSocket)

```python
import asyncio
import json
import websockets
from datetime import datetime, timezone

AISSTREAM_URL = "wss://stream.aisstream.io/v0/stream"

async def ingest_aisstream(api_key: str, mmsi_filter: list[str] | None = None):
    async with websockets.connect(AISSTREAM_URL, ping_interval=20, ping_timeout=20) as ws:
        sub = {
            "APIKey": api_key,
            "BoundingBoxes": [[[-90, -180], [90, 180]]],  # tighten if possible
            "FilterMessageTypes": ["PositionReport"],
        }
        if mmsi_filter:
            sub["FiltersShipMMSI"] = mmsi_filter[:50]  # documented MMSI cap
        await ws.send(json.dumps(sub))

        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("MessageType") != "PositionReport":
                continue
            pr = (msg.get("Message") or {}).get("PositionReport") or {}
            meta = msg.get("MetaData") or {}

            event = {
                "source": "aisstream",
                "mmsi": str(pr.get("UserID") or meta.get("MMSI") or ""),
                "ts_utc": meta.get("time_utc") or datetime.now(timezone.utc).isoformat(),
                "lat": pr.get("Latitude") or meta.get("latitude"),
                "lon": pr.get("Longitude") or meta.get("longitude"),
                "sog": pr.get("Sog"),
                "cog": pr.get("Cog"),
                "heading": pr.get("TrueHeading"),
                "raw": msg,
            }
            # TODO: validate, normalise, dedupe, write to your bus/storage
            print(event)

asyncio.run(ingest_aisstream(api_key="YOUR_KEY", mmsi_filter=None))
```

Key operational notes (directly from documentation): send the subscription quickly, keep up with message rates, and use filters (bounding boxes / MMSIs / message types) to avoid your queue growing until the server drops you. citeturn14view1

#### Digitraffic Marine ingestion (MQTT over WebSocket)

```python
import json
import ssl
import uuid
import paho.mqtt.client as mqtt
from datetime import datetime, timezone

BROKER = "meri.digitraffic.fi"
PORT = 443

APP_NAME = "your-org/your-app 1.0"

def on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:
        # Subscribe narrowly if possible:
        # client.subscribe("vessels-v2/123456789/locations")
        client.subscribe("vessels-v2/+/locations")
        client.subscribe("vessels-v2/+/metadata")
    else:
        print("Connect failed:", reason_code)

def on_message(client, userdata, msg):
    topic = msg.topic
    payload = json.loads(msg.payload.decode("utf-8"))

    # Normalise timestamps:
    if topic.endswith("/metadata"):
        ts = payload.get("timestamp")  # milliseconds
        ts_utc = datetime.fromtimestamp(ts / 1000, tz=timezone.utc) if ts else None
    else:
        ts = payload.get("time")       # seconds
        ts_utc = datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None

    event = {
        "source": "digitraffic",
        "topic": topic,
        "ts_utc": ts_utc.isoformat() if ts_utc else None,
        "lat": payload.get("lat"),
        "lon": payload.get("lon"),
        "sog": payload.get("sog"),
        "cog": payload.get("cog"),
        "raw": payload,
    }
    print(event)

client_id = f"{APP_NAME}; {uuid.uuid4()}"
client = mqtt.Client(
    client_id=client_id,
    transport="websockets",
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
)
client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT)
client.loop_forever()
```

Digitraffic specifies the broker address, the topic schema, and that metadata timestamps are in milliseconds while location timestamps are in seconds. citeturn8view0  
It also documents request limiting and recommends subscribing to status topics to avoid disconnect patterns when topics are idle. citeturn12view1turn12view0

#### Norwegian open TCP feed ingestion (raw NMEA)

```python
from pyais.stream import TCPConnection

HOST = "153.44.253.27"
PORT = 5631

def ingest_norway_tcp():
    for msg in TCPConnection(HOST, port=PORT):
        decoded = msg.decode()  # pyais converts AIS payload into a message object
        # decoded.asdict() can be used for normalised JSON
        print(decoded)

if __name__ == "__main__":
    ingest_norway_tcp()
```

The TCP endpoint and its “no registration” nature are documented, along with the use of IEC 62320‑1 encoding. citeturn9view1turn9view3

## Recommended multi-source architecture

A resilient OSINT AIS pipeline should treat every feed as fallible, merge them with explicit provenance, and only then build “best current position” views. This is especially important because open-ocean AIS gaps are normal and documented. citeturn3search30

```mermaid
flowchart TD
  subgraph Ingest
    A[AISStream WebSocket\n(global baseline)]
    B[Norway TCP NMEA\n(official open feed)]
    C[Digitraffic MQTT/WS\n(official open feed)]
    D[BarentsWatch HTTP stream\n(official, authenticated)]
    E[Self RX AIS\n(RTL-SDR / AIS receiver)]
    F[Opportunistic community feeds\n(single stations / dashboards)]
  end

  A --> N[Normalise → Canonical Event]
  B --> N
  C --> N
  D --> N
  E --> N
  F --> N

  N --> Q[Quality checks\n(speed/teleport/loop/time sanity)]
  Q --> DD[Dedupe + reconcile\n(spatial/temporal clustering)]
  DD --> CS[Confidence scoring\n(source + freshness + corroboration)]
  CS --> S[(Event store\nappend-only)]
  CS --> L[(Latest position cache\nper MMSI)]
  L --> UI[Map/API]
  S --> H[History / replay / analytics]
  L --> FB[Fallback estimators\n(dead reckoning / route interpolation)]
  FB --> UI
```

**Key design points**
- **Keep all raw events** (append-only) and compute “latest positions” as a derived view; this makes dedupe/scoring explainable and debuggable.
- **Never overwrite a position without provenance**; when sources disagree, store both and let confidence decide what the UI shows.
- **Treat estimated positions as a *layer*** (your current dead reckoning / interpolation tiers are exactly that), not as replacements for raw AIS.

This architecture also aligns with your current anomaly detection direction (impossible speeds, position loops) and adds the missing piece: multi-source corroboration and source-weighted confidence.