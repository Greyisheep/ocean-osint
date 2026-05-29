from ocean_osint.sources.nigerian_ports import build_health, parse_shipping_position_page


def test_parse_nigerian_ports_page(load_text) -> None:
    html = load_text("sources", "nigerian_ports.html")
    events = parse_shipping_position_page(html)
    assert len(events) == 2
    assert {event.event_type for event in events} == {"expected", "berthed"}


def test_nigerian_ports_health_manual_first() -> None:
    health = build_health(last_success_at=None, validated=False, parsed_events=0)
    assert health.source_status == "manual"
