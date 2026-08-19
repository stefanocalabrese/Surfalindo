from datetime import datetime, timedelta, timezone

import pytest

from surfalindo.config import Spot, Thresholds
from surfalindo.score import Hour, passes_gate, score_hour, group_sessions

SPOT = Spot(name="North Beach", lat=40.0, lon=1.0, shore_normal_deg=155.0)
T = Thresholds()


def hour(t_offset=0, h=1.0, p=6.0, swell=155.0, wind_kmh=0.0, wind_from=0.0):
    return Hour(
        time=datetime(2026, 8, 19, 6, tzinfo=timezone.utc) + timedelta(hours=t_offset),
        wave_height_m=h,
        wave_period_s=p,
        swell_dir_deg=swell,
        wind_speed_kmh=wind_kmh,
        wind_from_deg=wind_from,
    )


# --- gate boundaries -------------------------------------------------------

def test_gate_rejects_below_wave_minimum():
    assert not passes_gate(hour(h=0.59), SPOT, T)


def test_gate_accepts_exactly_at_wave_minimum():
    assert passes_gate(hour(h=0.6), SPOT, T)


def test_gate_rejects_below_period_minimum():
    assert not passes_gate(hour(p=3.99), SPOT, T)


def test_gate_accepts_exactly_at_period_minimum():
    assert passes_gate(hour(p=4.0), SPOT, T)


def test_gate_rejects_swell_blocked_by_land():
    # swell arriving 90 degrees off the shore normal never reaches the beach
    assert not passes_gate(hour(swell=155.0 + 90.0), SPOT, T)


# --- exposure --------------------------------------------------------------

def test_exposure_is_multiplicative_not_additive():
    head_on = score_hour(hour(h=1.8, p=9.0, swell=155.0), SPOT, T)
    oblique = score_hour(hour(h=1.8, p=9.0, swell=155.0 + 60.0), SPOT, T)
    # cos(60) = 0.5, so a perfect swell at 60 degrees scores about half
    assert oblique == pytest.approx(head_on * 0.5, rel=0.02)


def test_size_cannot_compensate_for_blocked_swell():
    assert score_hour(hour(h=5.0, p=15.0, swell=245.0), SPOT, T) == 0.0


# --- wind ------------------------------------------------------------------

def test_offshore_wind_scores_above_onshore():
    offshore = 155.0 + 180.0  # wind coming from behind the beach
    a = score_hour(hour(wind_kmh=25, wind_from=offshore), SPOT, T)
    b = score_hour(hour(wind_kmh=25, wind_from=155.0), SPOT, T)
    assert a > b


def test_calm_wind_is_neutral_between_the_extremes():
    offshore = 155.0 + 180.0
    calm = score_hour(hour(wind_kmh=0, wind_from=offshore), SPOT, T)
    strong_off = score_hour(hour(wind_kmh=25, wind_from=offshore), SPOT, T)
    strong_on = score_hour(hour(wind_kmh=25, wind_from=155.0), SPOT, T)
    assert strong_on < calm < strong_off


def test_score_is_bounded_zero_to_hundred():
    for h in (0.6, 1.0, 3.0):
        for p in (4.0, 8.0, 20.0):
            s = score_hour(hour(h=h, p=p), SPOT, T)
            assert 0.0 <= s <= 100.0


# --- session grouping ------------------------------------------------------

def test_contiguous_hours_form_one_session():
    hours = [hour(i) for i in range(4)]
    sessions = group_sessions(hours, SPOT, T)
    assert len(sessions) == 1
    assert sessions[0].hours_count == 4


def test_session_shorter_than_minimum_is_discarded():
    hours = [hour(0), hour(1, h=0.1), hour(2, h=0.1)]  # only 1 good hour
    assert group_sessions(hours, SPOT, T) == []


def test_gap_splits_into_two_sessions():
    hours = [hour(0), hour(1), hour(2, h=0.1), hour(3), hour(4)]
    sessions = group_sessions(hours, SPOT, T)
    assert len(sessions) == 2


def test_session_records_peak_and_range():
    hours = [hour(0, h=0.8), hour(1, h=1.5), hour(2, h=1.0)]
    s = group_sessions(hours, SPOT, T)[0]
    assert s.min_wave_m == pytest.approx(0.8)
    assert s.max_wave_m == pytest.approx(1.5)
    assert s.spot_name == "North Beach"
