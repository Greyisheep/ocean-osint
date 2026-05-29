from ocean_osint.application.services.ports import nearest_port


def test_nearest_port_prefers_porto_grande_for_grande_dakar_fix() -> None:
    port = nearest_port(16.38411, -31.81493)

    assert port is not None
    assert port["name"] == "Porto Grande"
    assert port["country"] == "Cape Verde"
    assert abs(port["distance_nm"] - 393.9) < 1.0
