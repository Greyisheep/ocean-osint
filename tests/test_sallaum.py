from ocean_osint.sources.sallaum import build_health, parse_schedule_page


def test_parse_sallaum_schedule(load_text) -> None:
    html = load_text("sources", "sallaum_schedule.html")
    parsed = parse_schedule_page(html)
    assert parsed["service"].carrier == "SALLAUM"
    assert len(parsed["voyages"]) == 1
    assert parsed["signals"][0].destination_text == "Lagos"


def test_sallaum_health_degraded_without_voyages() -> None:
    health = build_health(last_success_at=None, parsed_voyages=0)
    assert health.source_status == "degraded"


def test_parse_sallaum_matrix_schedule(load_text) -> None:
    html = load_text("sources", "sallaum_schedule_matrix.html")
    parsed = parse_schedule_page(html)

    assert parsed["service"].carrier == "SALLAUM"
    assert len(parsed["voyages"]) == 2

    by_vessel = {signal.metadata["vessel_name"]: signal for signal in parsed["signals"]}
    assert "SILVER GLORY" in by_vessel
    assert "SILVER MOON" in by_vessel

    glory = by_vessel["SILVER GLORY"]
    assert glory.destination_text == "Lagos"
    assert glory.metadata["voyage_number"] == "26SL26"
    assert glory.metadata["loading_ports"] == ["Baltimore (Dundalk)", "Jacksonville"]
    assert glory.metadata["destination_etas"]["Lagos"].startswith("2026-02-07")

    moon = by_vessel["SILVER MOON"]
    assert moon.destination_text == "Lagos"
    assert moon.metadata["voyage_number"] == "27SL26"
    assert moon.metadata["destination_etas"]["Cotonou"].startswith("2026-02-11")
