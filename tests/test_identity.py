from ocean_osint.analysis.identity import resolve_case_assignment, resolve_vessel_identity
from ocean_osint.models import TrackedService, TrackedVoyage, Vessel


def test_resolve_vessel_identity_prefers_more_complete_record() -> None:
    weak = Vessel(name="GREAT ABIDJAN")
    strong = Vessel(imo="IMO9935040", mmsi="357123000", name="GREAT ABIDJAN")
    resolved = resolve_vessel_identity([weak, strong])
    assert resolved == strong


def test_resolve_case_assignment_prefers_voyage_assigned_imo() -> None:
    voyage = TrackedVoyage(reference="VOY-1", assigned_imo="IMO9935040")
    service = TrackedService(code="GRIMALDI_WA", carrier="GRIMALDI")
    assignment = resolve_case_assignment(
        [
            Vessel(imo="IMO1234567", operator="GRIMALDI"),
            Vessel(imo="IMO9935040", operator="GRIMALDI"),
        ],
        voyage=voyage,
        service=service,
    )
    assert assignment is not None
    assert assignment.candidate_vessel.imo == "IMO9935040"
