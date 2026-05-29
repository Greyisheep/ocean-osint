from __future__ import annotations

from ocean_osint.application.services import ingest
from ocean_osint.infrastructure.sources.local_ais import decode_nmea_sentence


def test_decode_nmea_sentence_accepts_source_label() -> None:
    line = "!AIVDM,1,1,,A,15N:`T001oJr>tpE>R2u?wvl0<1a,0*4D"
    out = decode_nmea_sentence(line, source="nmea_tcp")
    assert out["raw"].source == "nmea_tcp"
    assert out["position"] is not None
    assert out["position"].source == "nmea_tcp"


def test_ingest_nmea_tcp_reads_lines(monkeypatch) -> None:
    line = b"!AIVDM,1,1,,A,15N:`T001oJr>tpE>R2u?wvl0<1a,0*4D\n"

    class FakeSock:
        def __init__(self) -> None:
            self._done = False

        def recv(self, _n: int) -> bytes:
            if self._done:
                return b""
            self._done = True
            return line

        def settimeout(self, _t: float) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(ingest.socket, "create_connection", lambda *a, **k: FakeSock())
    raw_calls: list[int] = []
    pos_calls: list[int] = []

    monkeypatch.setattr(ingest, "insert_raw_record", lambda record, connection: raw_calls.append(1) or 42)
    monkeypatch.setattr(ingest, "insert_position", lambda report, connection, raw_id=None: pos_calls.append(1))
    monkeypatch.setattr(ingest, "upsert_source_health", lambda health, connection: None)

    class S:
        nmea_tcp_host = "127.0.0.1"
        nmea_tcp_port = 5631
        nmea_tcp_source_label = "nmea_tcp"
        nmea_tcp_ingest_max_lines = 100
        nmea_tcp_ingest_timeout_seconds = 5

    result = ingest.ingest_nmea_tcp(connection=object(), settings=S())

    assert result["source"] == "nmea_tcp"
    assert result["positions"] >= 1
    assert raw_calls
    assert pos_calls
