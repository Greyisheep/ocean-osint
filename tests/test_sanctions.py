from ocean_osint.models import Vessel
from ocean_osint.sources.sanctions import load_official_sanctions_csv, match_vessel_against_records


def test_match_vessel_against_official_records(load_text) -> None:
    records = load_official_sanctions_csv(load_text("sanctions", "ofac_sample.csv"), list_name="OFAC_SDN")
    vessel = Vessel(imo="9935040", mmsi="357123000", name="GREAT ABIDJAN")
    matches = match_vessel_against_records(vessel, records)
    assert len(matches) == 1
    assert matches[0].matched_on == "imo"
