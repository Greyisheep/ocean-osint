from __future__ import annotations

from datetime import UTC, datetime

import httpx

from ocean_osint.models import SourceClass
from ocean_osint.services.ingest import build_raw_record, fetch_text


def test_build_raw_record_hash_and_metadata() -> None:
    record = build_raw_record(
        source="sallaum",
        source_class=SourceClass.PUBLIC_API_TERMS,
        payload="<html></html>",
        payload_format="html",
        observed_at=datetime(2026, 3, 20, 0, 0, tzinfo=UTC),
        metadata={"url": "https://example.com"},
    )
    assert record.source == "sallaum"
    assert record.payload_hash
    assert record.metadata["url"] == "https://example.com"


def test_fetch_text_with_mock_client() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="ok"))
    client = httpx.Client(transport=transport)
    try:
        assert fetch_text("https://example.com", client=client) == "ok"
    finally:
        client.close()
