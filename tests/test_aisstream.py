from ocean_osint.sources.aisstream import build_subscription_message, cap_ship_mmsi_list, normalize_message


def test_normalize_aisstream_message(load_json) -> None:
    payload = load_json("ais", "aisstream_position.json")
    normalized = normalize_message(payload)
    assert normalized["raw"].source == "aisstream"
    assert len(normalized["positions"]) == 1
    report = normalized["positions"][0]
    assert report.vessel_mmsi == "357123000"
    assert report.latitude == 5.25


def test_build_subscription_message() -> None:
    payload = build_subscription_message("token", ship_mmsi=["357123000"])
    assert payload["APIKey"] == "token"
    assert payload["FiltersShipMMSI"] == ["357123000"]


def test_cap_ship_mmsi_list_truncates_to_fifty() -> None:
    many = [str(100000000 + i) for i in range(55)]
    capped, overflow = cap_ship_mmsi_list(many)
    assert len(capped) == 50
    assert len(overflow) == 5


def test_build_subscription_message_caps_mmsi_by_default() -> None:
    many = [str(100000000 + i) for i in range(55)]
    payload = build_subscription_message("token", ship_mmsi=many)
    assert len(payload["FiltersShipMMSI"]) == 50


def test_build_subscription_message_no_cap_when_disabled() -> None:
    many = [str(100000000 + i) for i in range(55)]
    payload = build_subscription_message("token", ship_mmsi=many, cap_mmsi=False)
    assert len(payload["FiltersShipMMSI"]) == 55


def test_normalize_aisstream_message_with_non_iso_time() -> None:
    payload = {
        "MetaData": {
            "MMSI": 247341500,
            "ShipName": "GRANDE COTONOU",
            "time_utc": "2026-03-20 12:47:11.327396548 +0000 UTC",
        },
        "Message": {
            "PositionReport": {
                "Latitude": 6.1,
                "Longitude": 3.2,
                "Sog": 12.0,
                "Cog": 90.0,
                "TrueHeading": 89,
                "NavigationalStatus": 0,
            }
        },
    }
    normalized = normalize_message(payload)
    report = normalized["positions"][0]
    assert report.vessel_mmsi == "247341500"
    assert report.timestamp.year == 2026


def test_normalize_aisstream_message_with_eta_object() -> None:
    payload = {
        "MetaData": {
            "MMSI": 247341500,
            "ShipName": "GRANDE COTONOU",
            "time_utc": "2026-03-20 12:47:11.327396548 +0000 UTC",
        },
        "Message": {
            "ShipStaticData": {
                "ImoNumber": 9438065,
                "CallSign": "IBCO",
                "Type": 70,
                "Destination": "LAGOS",
                "Eta": {"Month": 3, "Day": 21, "Hour": 4, "Minute": 30},
            }
        },
    }
    normalized = normalize_message(payload)
    signal = normalized["voyage_signals"][0]
    assert signal.vessel_mmsi == "247341500"
    assert signal.eta.year == 2026
    assert signal.eta.month == 3
    assert signal.eta.day == 21
