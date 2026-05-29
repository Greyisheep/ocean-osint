from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    postgres_db: str = "ocean_osint"
    postgres_user: str = "ocean"
    postgres_password: str = "ocean"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    http_timeout_seconds: int = 30
    http_user_agent: str = "open-maritime-osint/0.1"
    aisstream_api_key: str | None = None
    aisstream_websocket_url: str = "wss://stream.aisstream.io/v0/stream"
    # AISStream hardening: ping, subscribe deadline, reconnects, optional message-type filter (comma-separated).
    aisstream_ping_interval_seconds: int = 20
    aisstream_ping_timeout_seconds: int = 20
    aisstream_close_timeout_seconds: int = 10
    aisstream_open_timeout_seconds: int = 10
    aisstream_subscribe_timeout_seconds: float = 3.0
    aisstream_recv_timeout_seconds: int = 30
    aisstream_max_reconnect_attempts: int = 3
    aisstream_max_message_bytes: int | None = None
    aisstream_filter_message_types: str | None = None
    # Generic NMEA TCP (e.g. Norwegian open AIS); set host to enable CLI ingest.
    nmea_tcp_host: str | None = None
    nmea_tcp_port: int = 5631
    nmea_tcp_source_label: str = "nmea_tcp"
    nmea_tcp_ingest_max_lines: int = 5000
    nmea_tcp_ingest_timeout_seconds: int = 120
    google_maps_api_key: str | None = None
    frontend_poll_interval_ms: int = 30000
    frontend_refresh_if_stale: bool = True
    frontend_refresh_stale_seconds: int = 360
    sallaum_schedule_url: str = "https://sallaumlines.com/schedules/us-to-west-africa/"
    grimaldi_context_url: str = "https://www.gnet.grimaldi-eservice.com/webdata/Published_Sched_Fleetpos/sched_nw.htm"
    nigerian_ports_url: str = "https://shippos.nigerianports.gov.ng/"
    ofac_csv_url: str = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV"
    gfw_api_token: str | None = None
    gfw_api_base_url: str = "https://gateway.api.globalfishingwatch.org/v3"
    gfw_vessels_dataset: str = "public-global-vessel-identity:latest"
    gfw_port_visits_dataset: str = "public-global-port-visits-c2-events:latest"
    gfw_gap_events_dataset: str = "public-global-gaps-events:latest"
    gfw_gap_events_url: str | None = None
    orbcomm_api_url: str = "https://globalais3.orbcomm.net/api/v3_0"
    orbcomm_username: str | None = None
    orbcomm_password: str | None = None
    orbcomm_source_label: str = "orbcomm"
    orbcomm_request_timeout_seconds: int = 40
    orbcomm_history_lookback_hours: int = 72
    orbcomm_live_lookback_minutes: int = 60
    orbcomm_history_batch_size: int = 12
    orbcomm_live_batch_size: int = 6
    orbcomm_max_calls_per_hour: int = 10
    orbcomm_min_refresh_seconds: int = 3600
    orbcomm_vessel_list_prefix: str = "ocean_osint"
    orbcomm_priority_vessels: str | None = None
    orbcomm_force_pending: bool = False
    project_root: Path = Path(__file__).resolve().parents[2]

    @computed_field
    @property
    def sqlalchemy_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @computed_field
    @property
    def schema_path(self) -> Path:
        return self.project_root / "src" / "ocean_osint" / "storage" / "schema.sql"


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    return AppSettings()
