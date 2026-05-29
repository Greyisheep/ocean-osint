from ocean_osint.db import schema_path


def test_schema_contains_expected_tables() -> None:
    schema = schema_path().read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS ais_raw" in schema
    assert "CREATE TABLE IF NOT EXISTS tracked_service" in schema
    assert "CREATE TABLE IF NOT EXISTS tracked_voyage" in schema
    assert "CREATE TABLE IF NOT EXISTS claim" in schema
    assert "CREATE TABLE IF NOT EXISTS orbcomm_refresh_queue" in schema
