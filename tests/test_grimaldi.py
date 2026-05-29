from ocean_osint.sources.grimaldi import parse_public_context


def test_parse_grimaldi_context(load_text) -> None:
    html = load_text("sources", "grimaldi_context.html")
    parsed = parse_public_context(html)
    assert parsed["lagos_relevant"] is True
    assert "GREAT ABIDJAN" in parsed["vessel_names"]
