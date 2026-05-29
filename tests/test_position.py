from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ocean_osint.domain.services.position import (
    dead_reckon,
    detect_impossible_speed,
    detect_position_loop,
    estimate_position_from_track,
    estimate_position_from_voyage,
    great_circle_interpolate,
    position_confidence,
    validate_position_report,
)


# --- dead_reckon ---


def test_dead_reckon_north() -> None:
    result = dead_reckon(0.0, 0.0, 0.0, 10.0, 1.0)
    assert result is not None
    assert result["latitude"] > 0.0, "should move north"
    assert abs(result["longitude"]) < 0.01, "should stay near meridian"
    assert result["projected_distance_nm"] == 10.0


def test_dead_reckon_east() -> None:
    result = dead_reckon(0.0, 0.0, 90.0, 12.0, 2.0)
    assert result is not None
    assert result["longitude"] > 0.0, "should move east"
    assert abs(result["latitude"]) < 0.01, "should stay near equator"
    assert result["projected_distance_nm"] == 24.0


def test_dead_reckon_refuses_zero_speed() -> None:
    assert dead_reckon(5.0, 10.0, 90.0, 0.0, 1.0) is None


def test_dead_reckon_refuses_no_course() -> None:
    assert dead_reckon(5.0, 10.0, None, 10.0, 1.0) is None


def test_dead_reckon_refuses_excessive_elapsed() -> None:
    assert dead_reckon(5.0, 10.0, 90.0, 10.0, 100.0) is None


def test_dead_reckon_wraps_longitude() -> None:
    result = dead_reckon(0.0, 179.0, 90.0, 120.0, 1.0)
    assert result is not None
    assert -180 <= result["longitude"] <= 180


# --- great_circle_interpolate ---


def test_gc_interpolate_endpoints() -> None:
    start = great_circle_interpolate(0.0, 0.0, 10.0, 20.0, 0.0)
    assert start["latitude"] == 0.0
    assert start["longitude"] == 0.0

    end = great_circle_interpolate(0.0, 0.0, 10.0, 20.0, 1.0)
    assert abs(end["latitude"] - 10.0) < 0.001
    assert abs(end["longitude"] - 20.0) < 0.001


def test_gc_interpolate_midpoint() -> None:
    mid = great_circle_interpolate(0.0, 0.0, 0.0, 10.0, 0.5)
    assert abs(mid["longitude"] - 5.0) < 0.01


def test_gc_interpolate_clamps_fraction() -> None:
    beyond = great_circle_interpolate(0.0, 0.0, 10.0, 10.0, 1.5)
    at_end = great_circle_interpolate(0.0, 0.0, 10.0, 10.0, 1.0)
    assert abs(beyond["latitude"] - at_end["latitude"]) < 0.001


# --- position_confidence ---


def test_confidence_at_zero_is_one() -> None:
    assert position_confidence(0.0) == 1.0


def test_confidence_decays() -> None:
    assert position_confidence(6.0) < 1.0
    assert position_confidence(6.0) > position_confidence(12.0)


def test_confidence_at_halflife_is_half() -> None:
    from ocean_osint.domain.services.position import CONFIDENCE_HALFLIFE_HOURS
    assert abs(position_confidence(CONFIDENCE_HALFLIFE_HOURS) - 0.5) < 0.01


# --- estimate_position_from_track ---


def test_estimate_from_track_with_course_and_speed() -> None:
    now = datetime(2026, 3, 21, 12, 0, 0, tzinfo=UTC)
    track = [
        {
            "observed_at": now - timedelta(hours=2),
            "latitude": 6.0,
            "longitude": -20.0,
            "speed_knots": 14.0,
            "course_degrees": 90.0,
        },
    ]
    result = estimate_position_from_track(track, now=now)
    assert result is not None
    assert result["method"] == "dead_reckoning"
    assert result["longitude"] > -20.0, "should have moved east"
    assert result["confidence"] < 1.0
    assert result["confidence"] > 0.0


def test_estimate_from_track_recent_returns_last_known() -> None:
    now = datetime(2026, 3, 21, 12, 0, 0, tzinfo=UTC)
    track = [
        {
            "observed_at": now,
            "latitude": 6.0,
            "longitude": -20.0,
            "speed_knots": 14.0,
            "course_degrees": 90.0,
        },
    ]
    result = estimate_position_from_track(track, now=now)
    assert result is not None
    assert result["method"] == "last_known"
    assert result["confidence"] == 1.0


def test_estimate_from_empty_track_returns_none() -> None:
    now = datetime(2026, 3, 21, 12, 0, 0, tzinfo=UTC)
    assert estimate_position_from_track([], now=now) is None


def test_estimate_from_track_no_speed_returns_none() -> None:
    now = datetime(2026, 3, 21, 12, 0, 0, tzinfo=UTC)
    track = [
        {
            "observed_at": now - timedelta(hours=2),
            "latitude": 6.0,
            "longitude": -20.0,
            "speed_knots": None,
            "course_degrees": 90.0,
        },
    ]
    assert estimate_position_from_track(track, now=now) is None


# --- estimate_position_from_voyage ---


def test_estimate_voyage_midpoint() -> None:
    dep = datetime(2026, 3, 20, 0, 0, 0, tzinfo=UTC)
    arr = datetime(2026, 3, 22, 0, 0, 0, tzinfo=UTC)
    now = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    result = estimate_position_from_voyage(0.0, 0.0, 0.0, 10.0, dep, arr, now=now)
    assert result is not None
    assert result["method"] == "voyage_interpolation"
    assert abs(result["voyage_fraction"] - 0.5) < 0.01
    assert abs(result["longitude"] - 5.0) < 0.1


def test_estimate_voyage_after_arrival() -> None:
    dep = datetime(2026, 3, 18, 0, 0, 0, tzinfo=UTC)
    arr = datetime(2026, 3, 20, 0, 0, 0, tzinfo=UTC)
    now = datetime(2026, 3, 22, 0, 0, 0, tzinfo=UTC)
    result = estimate_position_from_voyage(0.0, 0.0, 0.0, 10.0, dep, arr, now=now)
    assert result is not None
    assert result["voyage_fraction"] == 1.0
    assert abs(result["longitude"] - 10.0) < 0.01


# --- detect_impossible_speed ---


def test_detects_impossible_speed() -> None:
    t0 = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    positions = [
        {"observed_at": t0, "latitude": 0.0, "longitude": 0.0},
        {"observed_at": t0 + timedelta(hours=1), "latitude": 0.0, "longitude": 10.0},
    ]
    anomalies = detect_impossible_speed(positions)
    assert len(anomalies) == 1
    assert anomalies[0]["code"] == "impossible_speed"
    assert anomalies[0]["implied_speed_knots"] > 50


def test_no_anomaly_for_normal_speed() -> None:
    t0 = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    positions = [
        {"observed_at": t0, "latitude": 0.0, "longitude": 0.0},
        {"observed_at": t0 + timedelta(hours=10), "latitude": 0.0, "longitude": 1.0},
    ]
    anomalies = detect_impossible_speed(positions)
    assert len(anomalies) == 0


def test_impossible_speed_needs_two_points() -> None:
    assert detect_impossible_speed([{"observed_at": datetime.now(UTC), "latitude": 0.0, "longitude": 0.0}]) == []


# --- detect_position_loop ---


def test_detects_position_loop() -> None:
    t0 = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    positions = [
        {"observed_at": t0 + timedelta(minutes=i * 10), "latitude": 6.431, "longitude": 3.387}
        for i in range(8)
    ]
    anomalies = detect_position_loop(positions)
    assert len(anomalies) == 1
    assert anomalies[0]["code"] == "position_loop"
    assert anomalies[0]["repeat_count"] == 8


def test_no_loop_with_movement() -> None:
    t0 = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    positions = [
        {"observed_at": t0 + timedelta(minutes=i * 10), "latitude": 6.431 + i * 0.01, "longitude": 3.387}
        for i in range(8)
    ]
    anomalies = detect_position_loop(positions)
    assert len(anomalies) == 0


def test_loop_needs_minimum_repeats() -> None:
    t0 = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    positions = [
        {"observed_at": t0 + timedelta(minutes=i * 10), "latitude": 6.431, "longitude": 3.387}
        for i in range(3)
    ]
    anomalies = detect_position_loop(positions)
    assert len(anomalies) == 0


# --- validate_position_report ---


def test_validate_combines_all_detectors() -> None:
    t0 = datetime(2026, 3, 21, 0, 0, 0, tzinfo=UTC)
    positions = [
        {"observed_at": t0, "latitude": 0.0, "longitude": 0.0},
        {"observed_at": t0 + timedelta(hours=1), "latitude": 0.0, "longitude": 20.0},
    ]
    positions.extend(
        {"observed_at": t0 + timedelta(hours=2, minutes=i), "latitude": 5.0, "longitude": 5.0}
        for i in range(6)
    )
    anomalies = validate_position_report(positions)
    codes = {a["code"] for a in anomalies}
    assert "impossible_speed" in codes
    assert "position_loop" in codes
