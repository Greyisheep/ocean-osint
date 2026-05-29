CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS source_health (
    source TEXT PRIMARY KEY,
    source_class TEXT NOT NULL,
    source_status TEXT NOT NULL,
    last_success_at TIMESTAMPTZ,
    stale_after_seconds INTEGER NOT NULL DEFAULT 0,
    parser_version TEXT,
    degraded_reason TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS watcher_status (
    source TEXT PRIMARY KEY,
    round_number INTEGER NOT NULL DEFAULT 0,
    refresh_schedule BOOLEAN NOT NULL DEFAULT FALSE,
    total_scheduled_vessels INTEGER NOT NULL DEFAULT 0,
    known_identity_targets INTEGER NOT NULL DEFAULT 0,
    matched_live_positions INTEGER NOT NULL DEFAULT 0,
    capture_inspected_messages INTEGER NOT NULL DEFAULT 0,
    capture_errors JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS orbcomm_refresh_queue (
    source TEXT NOT NULL,
    vessel_key TEXT NOT NULL,
    vessel_name TEXT,
    vessel_mmsi TEXT,
    vessel_imo TEXT,
    priority_rank INTEGER NOT NULL DEFAULT 0,
    matched BOOLEAN NOT NULL DEFAULT FALSE,
    location_mode TEXT,
    last_position_observed_at TIMESTAMPTZ,
    last_history_refresh_at TIMESTAMPTZ,
    last_live_refresh_at TIMESTAMPTZ,
    last_history_success_at TIMESTAMPTZ,
    last_live_success_at TIMESTAMPTZ,
    last_error TEXT,
    last_error_at TIMESTAMPTZ,
    error_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source, vessel_key)
);

CREATE INDEX IF NOT EXISTS idx_orbcomm_refresh_queue_source_live
    ON orbcomm_refresh_queue (source, priority_rank DESC, last_live_refresh_at ASC, updated_at ASC);
CREATE INDEX IF NOT EXISTS idx_orbcomm_refresh_queue_source_history
    ON orbcomm_refresh_queue (source, priority_rank DESC, last_history_refresh_at ASC, updated_at ASC);

CREATE TABLE IF NOT EXISTS ais_raw (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    source_class TEXT NOT NULL,
    observed_at TIMESTAMPTZ,
    received_at TIMESTAMPTZ NOT NULL,
    payload_format TEXT NOT NULL,
    payload_hash TEXT,
    payload TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_ais_raw_source_received ON ais_raw (source, received_at DESC);

CREATE TABLE IF NOT EXISTS vessel_identity (
    id BIGSERIAL PRIMARY KEY,
    imo TEXT,
    mmsi TEXT,
    callsign TEXT,
    name TEXT,
    aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
    flag TEXT,
    operator TEXT,
    vessel_type TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    source TEXT NOT NULL,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 1.000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE vessel_identity ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE INDEX IF NOT EXISTS idx_vessel_identity_imo ON vessel_identity (imo);
CREATE INDEX IF NOT EXISTS idx_vessel_identity_mmsi ON vessel_identity (mmsi);

CREATE TABLE IF NOT EXISTS tracked_service (
    code TEXT PRIMARY KEY,
    carrier TEXT NOT NULL,
    origin_region TEXT,
    destination_region TEXT,
    cargo_signal TEXT NOT NULL DEFAULT 'unknown',
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tracked_voyage (
    reference TEXT PRIMARY KEY,
    service_code TEXT REFERENCES tracked_service(code),
    origin_port TEXT,
    destination_port TEXT,
    eta TIMESTAMPTZ,
    assigned_imo TEXT,
    assigned_mmsi TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tracking_case (
    case_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    tracked_service_code TEXT REFERENCES tracked_service(code),
    tracked_voyage_reference TEXT REFERENCES tracked_voyage(reference),
    tracked_imo TEXT,
    tracked_mmsi TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS voyage_signal (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    vessel_imo TEXT,
    vessel_mmsi TEXT,
    service_code TEXT,
    destination_text TEXT,
    eta TIMESTAMPTZ,
    status TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_id BIGINT REFERENCES ais_raw(id)
);

CREATE INDEX IF NOT EXISTS idx_voyage_signal_vessel_time ON voyage_signal (vessel_mmsi, observed_at DESC);

CREATE TABLE IF NOT EXISTS ais_position (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    vessel_imo TEXT,
    vessel_mmsi TEXT,
    vessel_name TEXT,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    geom GEOMETRY(POINT, 4326) GENERATED ALWAYS AS (
        ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    ) STORED,
    speed_knots DOUBLE PRECISION,
    course_degrees DOUBLE PRECISION,
    heading_degrees DOUBLE PRECISION,
    nav_status TEXT,
    destination_text TEXT,
    raw_id BIGINT REFERENCES ais_raw(id)
);

CREATE INDEX IF NOT EXISTS idx_ais_position_vessel_time ON ais_position (vessel_mmsi, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_ais_position_geom ON ais_position USING GIST (geom);

CREATE TABLE IF NOT EXISTS port_event (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    vessel_imo TEXT,
    vessel_mmsi TEXT,
    vessel_name TEXT,
    port_name TEXT NOT NULL,
    terminal TEXT,
    event_type TEXT NOT NULL,
    eta TIMESTAMPTZ,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_id BIGINT REFERENCES ais_raw(id)
);

CREATE INDEX IF NOT EXISTS idx_port_event_vessel_time ON port_event (vessel_name, observed_at DESC);

CREATE TABLE IF NOT EXISTS vessel_watchlist_hit (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    list_name TEXT NOT NULL,
    vessel_imo TEXT,
    vessel_mmsi TEXT,
    vessel_name TEXT,
    matched_on TEXT NOT NULL,
    match_score DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_watchlist_hit_lookup ON vessel_watchlist_hit (vessel_imo, vessel_mmsi, list_name);

CREATE TABLE IF NOT EXISTS official_sanctions_record (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    list_name TEXT NOT NULL,
    name TEXT,
    imo TEXT,
    mmsi TEXT,
    record JSONB NOT NULL DEFAULT '{}'::jsonb,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    raw_id BIGINT REFERENCES ais_raw(id)
);

CREATE INDEX IF NOT EXISTS idx_official_sanctions_lookup ON official_sanctions_record (list_name, imo, mmsi);

CREATE TABLE IF NOT EXISTS claim (
    id BIGSERIAL PRIMARY KEY,
    claim_type TEXT NOT NULL,
    subject_type TEXT NOT NULL,
    subject_ref TEXT NOT NULL,
    confidence DOUBLE PRECISION NOT NULL,
    source TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_claim_subject ON claim (subject_type, subject_ref, observed_at DESC);

CREATE TABLE IF NOT EXISTS evidence_link (
    id BIGSERIAL PRIMARY KEY,
    claim_id BIGINT NOT NULL REFERENCES claim(id) ON DELETE CASCADE,
    evidence_type TEXT NOT NULL,
    source TEXT NOT NULL,
    raw_ref TEXT,
    description TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);
