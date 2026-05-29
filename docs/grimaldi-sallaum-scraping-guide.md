# Grimaldi And Sallaum Schedule Scraping Guide

## Status

This document is the production-grade target design for carrier schedule scraping in this repo.

The current codebase implements a lighter MVP parser for `Grimaldi` and `Sallaum`. It does not yet implement every hardening step described below, especially the full `Bronze -> Silver -> Gold` promotion workflow. Use this guide as the reference for future scraper upgrades, parser validation, and regression tests.

## Purpose

This guide explains how to build accurate, production-grade scrapers for:

- `Grimaldi` North America -> West Africa schedules
- `Sallaum` USA -> West Africa schedules

It is written so that another engineer can implement the scrapers from scratch and still preserve the same correctness guarantees that the current project relies on.

This is not a generic "use BeautifulSoup and parse a table" document. These sources are deceptively simple and easy to scrape incorrectly. The hard part is not downloading the page. The hard part is preserving:

- vessel-to-voyage mapping
- port normalization
- date correctness
- section boundaries
- West Africa corridor filtering
- degradation visibility
- reproducibility when the upstream site changes

If you follow this guide, you should end up with a scraper that is:

- accurate
- explainable
- regression-testable
- safe to operate in production

## Core Design Principles

### 1. Separate fetch from parse

Do not fetch a page and immediately mutate live business tables from it.

Use a three-stage pipeline:

1. `Bronze`: store raw upstream bytes exactly as received
2. `Silver`: parse raw artifacts into structured rows
3. `Gold`: normalize structured rows into business entities like carrier, vessel, voyage, and port call

This matters because schedule scraping breaks in subtle ways. If you only keep normalized output, you lose the ability to:

- reproduce parser bugs
- compare old and new parser behavior
- prove what the carrier published at a point in time
- recover from a bad parser deploy

### 2. Raw payloads are first-class evidence

Every fetch should record:

- carrier
- source URL
- content type (`html`, `excel`)
- raw bytes
- content hash
- scrape timestamp

Hash deduplication is important. Carriers often leave the same file published for days. A content hash lets you distinguish:

- "the site is healthy but unchanged"
- "the site changed"
- "the parser failed"

### 3. Never trust a successful HTTP response by itself

A `200 OK` response does not mean the schedule is usable.

Always validate for:

- expected section markers
- realistic date values
- expected number of rows
- expected vessel and voyage patterns

If validation fails, the scrape should be marked degraded even if the request itself succeeded.

### 4. Prefer explicit structure over positional assumptions

When HTML exposes reliable attributes such as `headers`, `id`, or repeated table groupings, use them.

Only fall back to positional parsing when explicit structure is missing.

This is especially important for `Sallaum`, where the same visual table can shift columns or render concatenated date text.

### 5. Degrade loudly, never silently

If a source changes shape, your system should:

- keep the last known good snapshot
- mark new data as degraded or stale
- stop promoting broken rows into normalized tables
- alert operators

It should not quietly return partial or wrong data as if nothing happened.

## Shared Architecture

## Acquisition Layer

For both carriers, the acquisition layer should:

- perform HTTP fetches with a real user agent
- apply timeouts
- retry transient network failures
- store raw bytes before parsing
- record source health

Recommended fields for source health:

- `last_attempt_at`
- `last_success_at`
- `last_changed_at`
- `consecutive_failures`
- `degraded_reason`
- `stale_after`
- `parser_version`

## Parsing Layer

The parser should emit row-shaped records with fields like:

- `vessel_name`
- `voyage_number`
- `pol_raw`
- `pod_raw`
- `eta_raw`
- `etd_raw`
- `cutoff_raw`
- `destination_etas_raw`

Keep raw strings at this stage. Do not over-normalize too early.

## Normalization Layer

Later, convert row-level parsed values into:

- canonical ports
- parsed dates
- vessel entities
- voyage entities
- port-call sequences

This separation makes it much easier to compare parser output before and after a code change.

## Shared Hardening Rules

### Timeouts

Use request timeouts. A hanging request should not block the whole pipeline.

Recommended:

- connect timeout: `10s`
- read timeout: `30s`

### Retries

Retry only transient failures:

- timeout
- connection reset
- temporary DNS/network failures

Do not aggressively retry:

- `404`
- `403`
- obvious bot blocks

### Rate limiting

Even if these pages are public, scrape conservatively.

Recommended:

- 1 fetch per source per scheduled run
- at least a few seconds between retries
- no burst scraping of many historical weeks unless absolutely necessary

### Validation before promotion

A parsed artifact should only move forward if it passes checks such as:

- schedule section found
- at least one recognized loading port
- at least one recognized vessel
- dates within a realistic window
- voyage codes match expected patterns

### Regression protection

Compare the current parsed row count to the last successful parse.

Large drops in row count often indicate:

- upstream layout change
- parser logic regression
- stale or empty schedule file

Treat a sudden drop as suspicious until explained.

## Shared Data Normalization Rules

## Port normalization

Carrier schedule pages are not consistent enough to use raw port text directly.

Build a canonical port normalization function that collapses variants like:

- `New York`, `Red Hook` -> `New York (Red Hook)`
- `Baltimore` -> `Baltimore (Dundalk)` unless a more specific terminal appears
- `Baltimore South Locust` -> `Baltimore (South Locust)`
- `Baltimore Tradepoint` -> `Baltimore (Tradepoint)`
- `Freeport` -> `Freeport TX`
- `Wilmington` -> `Wilmington DE`

For Grimaldi and Sallaum, normalize both loading and discharge ports into a canonical key set. This is required for:

- deduplication
- routing logic
- destination ETA comparison
- user-facing search

### Recommended canonical loading ports

- `New York (Red Hook)`
- `Baltimore (Dundalk)`
- `Baltimore (Amports)`
- `Baltimore (South Locust)`
- `Baltimore (Tradepoint)`
- `Jacksonville`
- `Brunswick`
- `Freeport TX`
- `Davisville`
- `Providence`
- `Wilmington DE`
- `Newark`
- `Altamira`
- `Tuxpan`

### Recommended canonical discharge ports

- `Lagos`
- `Cotonou`
- `Lome`
- `Tema`
- `Dakar`
- `Abidjan`
- `Durban`
- `Takoradi`
- `Conakry`
- `Douala`
- `Pointe Noire`
- `Libreville`
- `Port Elizabeth`
- `Cape Town`

### Continuation ports

Treat continuation ports separately from primary West Africa discharge calls:

- `Paranagua`
- `Santos`
- `Suape`
- `Cartagena`
- `Veracruz`

Do not let them contaminate "direct West Africa recommendation" logic.

## Date parsing

You need a shared date parser that supports both:

- slash dates like `13/03`
- month-name dates like `17January2026` or `January 17`

The parser must support carrier-specific slash interpretation:

- `Grimaldi`: `DD/MM`
- `Sallaum`: usually month-name strings, but keep support for slash parsing if encountered

### Smart year inference

Schedules often omit the year. Use a rolling window strategy:

- if parsed month/day is more than about `90 days` in the past, assume next year
- if parsed month/day is more than about `180 days` in the future, assume previous year

This avoids the common year-boundary bug where January sailings scraped in December get assigned to the wrong year.

### Extract only the first date token

Some cells contain concatenated dates like:

- `7February202621February20267March2026`
- `22December202529December2025`

Your helper must extract the first valid date token, not the whole cell text.

If you do not do this, you will silently store impossible cutoff or ETA strings.

## Grimaldi: Source Characteristics

## URLs

Observed sources:

- HTML schedule page: `https://www.gnet.grimaldi-eservice.com/webdata/Published_Sched_Fleetpos/sched_nw.htm`
- Excel weekly file: `https://www.gnet.grimaldi-eservice.com/webdata/Published_Sched_Fleetpos/sched_NW_WEEK{week}.xls`

## Why Grimaldi needs two acquisition paths

Grimaldi is best scraped with:

1. `Excel first`
2. `HTML fallback`

Reasons:

- the Excel artifact is usually cleaner to parse
- the HTML page is a useful fallback when the weekly file is absent or stale
- both should still be archived because they are evidence

## High-level table shape

The Grimaldi schedule is not a simple flat table.

It is organized in groups:

1. a section header
2. a vessel-name row
3. a voyage-code row
4. an `ETA / ETS` marker row
5. many port rows

Each vessel occupies two adjacent columns:

- first column: `ETA`
- second column: `ETS`

Each port row begins with the port name in column `0`.

## Critical Grimaldi rule: exclude Mexico Loop when extracting West Africa service

This is one of the easiest mistakes to make.

You may encounter a header like:

- `North America - West Africa Service - Mexico Loop - Week 09`

This is not the canonical West Africa section you want for normal corridor logic.

Your West Africa section matcher should require:

- contains `north america - west africa service`
- does not contain `mexico loop`

If you do not filter this correctly, you will leak Mexico Loop voyages such as `GPO...` into West Africa recommendations.

## Grimaldi parsing algorithm

### Step 1: Try Excel first

Build candidate weekly URLs around the current ISO week, for example:

- current week
- previous week
- next week

This helps when the published file lags or updates early.

### Step 2: Validate the Excel is not stale

Do not assume a readable workbook is current.

Before trusting the Excel file:

1. load it as a 2-D grid
2. scan recognized port rows
3. parse date cells using `DD/MM`
4. confirm at least one date is within a realistic window, for example:
   - not older than `30 days`
   - not farther than `180 days` in the future

If no valid upcoming dates exist, treat the workbook as stale.

### Step 3: Convert both Excel and HTML into the same grid model

This is a major simplification step.

Regardless of source format, convert to:

`List[List[str]]`

For HTML:

- decode bytes to text
- repair malformed `td` and `th` tags if needed
- parse with BeautifulSoup
- find the relevant table
- expand `colspan` into empty placeholder cells

For Excel:

- load workbook with no header
- cast cells to strings
- replace missing values with empty strings

Once you have a common 2-D grid, the real parser can be shared.

### Step 4: Locate the canonical West Africa section

Search rows until a row matches the canonical West Africa header.

Then search forward until the next major section header appears, such as another row containing:

- `north america`
- `service`

That defines the West Africa slice of the grid.

### Step 5: Identify vessel group rows

Within the West Africa slice, identify rows containing vessel names that start with:

- `Grande `

These rows mark the start of a vessel group.

Each group should capture:

- row index
- vessel column indices
- vessel names

### Step 6: Detect voyage code row

Immediately after a vessel row, inspect the next row.

At the same vessel column positions, read possible voyage codes.

Accept a code only if it matches the Grimaldi voyage pattern:

- uppercase letters followed by four digits

Examples:

- `GCT0226`
- `GLG0326`
- `GTE0426`

If the row does not contain valid codes, leave voyage codes empty rather than inventing them.

### Step 7: Skip the ETA/ETS marker row

If the next row contains markers like:

- `ETA`
- `ETS`

skip it before reading data rows.

### Step 8: Parse port rows

For each subsequent row until the next vessel group or section end:

1. take column `0` as the raw port name
2. canonicalize it
3. for each vessel:
   - read ETA from the vessel column
   - read ETS from the adjacent column
4. emit a parsed row only if ETA or ETS is present

Recommended Silver output fields:

- `vessel_name`
- `voyage_number`
- `pol_raw`
- `pod_raw = "West Africa"`
- `eta_raw`
- `etd_raw`
- `cutoff_raw = None`
- `destination_etas_raw = None`

## Grimaldi-specific validations

### Voyage code allow-listing

If your business logic only expects specific prefixes, validate them.

Examples of expected prefixes:

- `GCT`
- `GLG`
- `GTE`
- `GAB`
- `GDK`
- `GPO`

If a voyage code suddenly appears with a new prefix, do not silently accept it into user-facing flows without review.

### Vessel allow-listing

Known core West Africa vessels may include:

- `Grande Cotonou`
- `Grande Lagos`
- `Grande Tema`
- `Grande Abidjan`
- `Grande Dakar`

If a new vessel appears:

- log it
- store the raw evidence
- decide whether to allow or quarantine it

This protects downstream logic from bad parses that turn random header text into vessel names.

### Freshness

Even if parsing succeeds, the content can still be stale.

A stale but syntactically valid schedule should be marked as such. It should not be treated as current truth.

## Common Grimaldi failure modes

### 1. Mexico Loop leakage

Symptom:

- `Grande Portogallo` or `GPO...` appears in West Africa output when it should not

Cause:

- parser selected the wrong section header

Fix:

- require `north america - west africa service`
- reject headers containing `mexico loop`

### 2. Broken colspan handling

Symptom:

- ETA and ETS values shift into wrong vessels

Cause:

- HTML parser ignored `colspan`

Fix:

- expand every `colspan` into placeholder cells in the grid representation

### 3. Silent stale file acceptance

Symptom:

- parser returns rows but all sailings are old

Cause:

- workbook validity checked only by file readability, not by date freshness

Fix:

- validate dates against a realistic recency window before promotion

## Sallaum: Source Characteristics

## URL

Observed schedule page:

- `https://sallaumlines.com/schedules/us-to-west-africa/`

## High-level shape

Sallaum uses a pivot-table layout.

The important sections are:

- `Ports of Loading`
- `Ports of Discharge`

The page is conceptually vessel-column oriented:

- vessels appear across the header
- ports appear down the rows

But the physical DOM is more complicated than it looks, so naive column indexing is risky.

## Important Sallaum semantics

### Loading section

For each vessel, loading rows generally expose:

- `cut-off`
- loading `ETA`

So loading rows often act like two fields per vessel.

### Discharge section

Discharge rows represent destination ETAs by vessel.

This is where many incorrect scrapers fail. The rendered table can contain structural hints like `headers` attributes and voyage-specific IDs. Use those first.

Do not assume the visual appearance guarantees a stable simple offset.

## Sallaum parsing algorithm

### Step 1: Fetch and archive HTML

Sallaum currently behaves as an HTML-only schedule source.

On fetch:

- store the raw bytes
- check for obvious block or error pages
- verify the page contains schedule markers before accepting it as valid

Useful markers:

- `ports of loading`
- `cut-off`
- `ports of discharge`

### Step 2: Repair malformed table markup

As with Grimaldi, malformed or unclosed cell tags can cause BeautifulSoup with the default parser to nest cells incorrectly.

Before parsing:

- decode bytes with error tolerance
- repair suspicious `td` and `th` opening tags if required

Then parse with BeautifulSoup.

### Step 3: Locate the schedule table

Scan all tables until one contains text like:

- `ports of loading`
- `cut-off`

If no such table exists, the scrape should fail validation.

### Step 4: Find the `Ports of Loading` row boundary

This row is the key split point:

- everything before it is header material
- everything after it begins loading data

If you cannot find `Ports of Loading`, do not try to "best guess" the structure.

Fail visibly instead.

### Step 5: Extract vessel names from header rows

Inspect all rows before `Ports of Loading`.

From header cells:

- skip generic labels like `route`, `cut-off`, `eta`, `ports`
- skip empty strings
- skip obvious voyage codes
- skip cells beginning with labels like `ports of` or `last updated`

What remains are candidate vessel names.

### Step 6: Build voyage-to-vessel mapping

This mapping is essential.

Use two techniques:

1. inspect cell attributes such as `id` for embedded voyage codes
2. inspect subsequent header rows for explicit voyage code cells

Sallaum voyage code pattern should be validated, for example:

- two digits
- two uppercase letters
- two digits

If you have vessel names but no voyage mapping, downstream normalization becomes weaker and more error-prone.

### Step 7: Split loading and discharge sections

Find the row containing `Ports of Discharge`.

Then split:

- `loading_rows = rows between loading marker and discharge marker`
- `discharge_rows = rows after discharge marker`

### Step 8: Parse discharge rows first

This is the safest order because the discharge section produces the per-vessel destination ETA matrix that later loading rows will reuse.

For each discharge row:

1. inspect the first cell as a destination label
2. canonicalize the port name
3. ignore rows whose destination is unknown or not in your accepted discharge set

Then map ETA cells to vessels.

#### Preferred mapping method: attribute-based

For each cell after the first:

1. inspect the cell's `headers` attribute
2. extract the voyage code from patterns like:
   - `{VOYAGE}-date`
3. use `voyage_to_vessel` to resolve the vessel
4. extract the first valid date token from the cell text
5. store:
   - `destination_etas_by_vessel[vessel][destination] = date`

This is the most reliable method because it binds a discharge ETA to an explicit voyage reference instead of a fragile positional guess.

#### Fallback method: positional pairing

If attribute-based mapping fails and the row looks structurally complete, fall back to positional extraction.

Recommended fallback:

- assume each vessel may still occupy two logical positions
- use the ETA-side position for each vessel
- extract the first valid date token from that cell

Only use this fallback when the row has enough cells to justify it.

### Step 9: Parse loading rows

For each loading row:

1. identify the port cell
2. canonicalize the loading port
3. extract vessel-specific cutoff and ETA values

#### Preferred loading mapping method: attribute-based

For each `td`:

1. inspect `headers`
2. extract:
   - voyage code
   - field type (`cutoff` or `date`)
3. map voyage code to vessel
4. extract the first valid date token from cell text
5. store under:
   - `vessel_data[vessel]["cutoff"]`
   - `vessel_data[vessel]["eta"]`

#### Fallback loading method: positional

If header attributes are missing:

- walk cells left to right
- respect `colspan`
- assign two slots per vessel:
  - first slot = cutoff
  - second slot = ETA

Again, only use positional fallback if the structure is consistent enough.

### Step 10: Emit loading rows enriched with discharge ETA matrix

For each vessel with at least one loading field:

emit:

- `vessel_name`
- `voyage_number`
- `pol_raw = canonical loading port`
- `pod_raw = "West Africa"`
- `eta_raw = loading ETA`
- `etd_raw = None`
- `cutoff_raw = loading cutoff`
- `destination_etas_raw = destination_etas_by_vessel[vessel] or None`

This is the key output shape that later lets you:

- answer "what are the destination ETAs for Lagos, Cotonou, Lome, etc.?"
- compare carrier-published plan to live AIS reality
- choose routes by origin port and destination

## Common Sallaum failure modes

### 1. Concatenated dates

Symptom:

- a single cell contains text like `22December202529December2025`

Cause:

- adjacent rendered values collapse into one text node

Fix:

- always extract only the first date token for each expected field

### 2. Wrong vessel-to-ETA alignment

Symptom:

- Lagos ETA for vessel A gets assigned to vessel B

Cause:

- parser relied only on visible column order and ignored `headers` or voyage IDs

Fix:

- prefer attribute-based mapping using voyage code references

### 3. Header noise becomes vessel names

Symptom:

- words like `Route`, `Ports`, `Last Updated`, or similar labels appear as vessels

Cause:

- insufficient filtering of header cell text

Fix:

- explicitly skip generic labels and voyage-code cells when harvesting candidate vessel names

### 4. Missing `Ports of Loading` boundary

Symptom:

- parser guesses the wrong table or wrong row start

Cause:

- site layout changed

Fix:

- fail fast and mark degraded rather than attempting speculative parsing

## Recommended Validation Rules

Every parsed artifact should pass a validation phase before being accepted.

## Minimum structural checks

- Grimaldi:
  - canonical West Africa section found
  - at least one vessel group found
  - at least one recognized port row found

- Sallaum:
  - schedule table found
  - `Ports of Loading` found
  - at least one vessel name found
  - at least one loading row parsed

## Minimum semantic checks

- voyage numbers match carrier-specific regexes
- parsed dates are not obviously impossible
- row count is not catastrophically lower than the last successful artifact
- destination ETA maps contain recognized West Africa ports only

## Date sanity windows

Reject or flag rows when dates are:

- too far in the past
- unrealistically far in the future
- internally inconsistent

Examples:

- Grimaldi ETA or ETS older than `30 days` from scrape time is suspicious
- a discharge ETA that precedes the earliest loading departure is suspicious

## Recommended test fixtures

Maintain fixtures for both happy paths and known failure modes.

## Grimaldi fixture cases

- valid canonical West Africa HTML section
- HTML containing both Mexico Loop and canonical West Africa section
- valid Excel workbook
- stale Excel workbook
- malformed HTML with broken `td` / `th` tags

## Sallaum fixture cases

- normal table with loading and discharge sections
- concatenated dates
- missing `headers` attributes
- shifted columns requiring positional fallback
- page missing `Ports of Loading`

## Regression tests you should always keep

- extract first date from concatenated cell text
- parse `DD/MM` as `DD/MM` for Grimaldi without silent month/day swaps
- ignore Mexico Loop when parsing canonical Grimaldi West Africa output
- correctly map Sallaum discharge ETAs vessel-by-vessel

## Operational Guidance

## Scheduling

Recommended scrape cadence for schedule pages:

- a few times per day is usually enough
- if schedules change infrequently, even daily may be adequate

Do not confuse schedule freshness needs with live vessel-tracking needs. These are different data classes.

## What to do when parsing breaks

When a parser fails:

1. preserve the new raw artifact
2. do not overwrite last good normalized output blindly
3. mark the source degraded
4. alert operators
5. diff the new raw against the previous good raw
6. update parser logic and rerun against stored raw fixtures

## What to show to downstream users

If the latest scrape is degraded or stale, the product should say so explicitly.

Examples:

- `Last verified schedule snapshot from Grimaldi: 2026-02-26`
- `Sallaum parser degraded; latest published data may be stale`

This is better than pretending current truth when parser confidence is low.

## Reference Pseudocode

```python
def scrape_source():
    raw = fetch_bytes()
    store_raw(raw)
    rows = parse_raw(raw)
    validate(rows)
    normalize(rows)
```

```python
def parse_grimaldi(raw):
    grid = html_or_excel_to_grid(raw)
    section = select_canonical_west_africa_section(grid)
    vessel_groups = find_vessel_groups(section)
    rows = []
    for group in vessel_groups:
        voyage_codes = detect_voyage_codes(group)
        for port_row in iter_port_rows(group):
            port = canonicalize_port(port_row[0])
            for vessel in group.vessels:
                eta, ets = read_eta_ets(port_row, vessel)
                if eta or ets:
                    rows.append(make_row(...))
    return rows
```

```python
def parse_sallaum(raw):
    table = find_schedule_table(raw)
    header_rows, loading_rows, discharge_rows = split_table_sections(table)
    vessel_names = extract_vessel_names(header_rows)
    voyage_to_vessel = build_voyage_mapping(header_rows)
    destination_etas = parse_discharge_matrix(discharge_rows, voyage_to_vessel)
    rows = parse_loading_rows(loading_rows, voyage_to_vessel, destination_etas)
    return rows
```

## Implementation Checklist

- raw bytes stored with content hash
- source URL recorded
- content type recorded
- request timeouts set
- retries only for transient failures
- Grimaldi Excel fetched before HTML fallback
- Grimaldi freshness validation implemented
- Grimaldi Mexico Loop excluded from canonical West Africa parse
- Sallaum table located by semantic markers, not brittle CSS only
- Sallaum voyage-to-vessel mapping built explicitly
- attribute-based mapping used before positional fallback
- first-date extraction used for concatenated date cells
- canonical port normalization implemented
- semantic validation run before promotion
- source health and degradation status recorded
- regression tests added for known failure patterns

## Final Advice

The biggest mistake in carrier schedule scraping is treating HTML tables as stable spreadsheets.

They are not.

To scrape these sources accurately:

- archive first
- parse conservatively
- normalize explicitly
- validate everything
- test the failure modes you have already seen

If you only remember one thing from this guide, remember this:

`The fastest way to get a wrong maritime schedule system is to trust visible column order more than explicit structure, and to trust a 200 response more than validated content.`
