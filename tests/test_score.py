import math
from datetime import datetime, timedelta, timezone

import pytest

from surfalindo.config import Spot, Thresholds
from surfalindo.score import (
    MAX_SESSION_HOURS,
    PERIOD_MAX_S,
    SIZE_MAX_M,
    Hour,
    passes_gate,
    score_hour,
    group_sessions,
)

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
    # Pin the floor explicitly: the default moved to 0.4 when the gate became
    # quality-based, and this test is about the floor, not the default.
    t = Thresholds(min_wave_m=0.6, min_score=0.0)
    assert not passes_gate(hour(h=0.59), SPOT, t)
    assert passes_gate(hour(h=0.60), SPOT, t)


def test_gate_accepts_exactly_at_wave_minimum():
    assert passes_gate(hour(h=0.6), SPOT, T)


def test_gate_rejects_below_period_minimum():
    t = Thresholds(min_period_s=4.0, min_score=0.0)
    assert not passes_gate(hour(p=3.99), SPOT, t)
    assert passes_gate(hour(p=4.00), SPOT, t)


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


def test_wind_ranking_onshore_then_calm_then_offshore():
    """Calm is good; a light offshore is better; onshore is worst.

    Two earlier models got this wrong in opposite directions. The first
    scored dead calm at 0.5, a neutral midpoint, which let a messy 1.2m
    outrank a glassy 0.5m. The fix for that overshot and made calm tie
    with offshore. A light offshore grooms the face, so it wins.
    """
    offshore = 155.0 + 180.0
    calm = score_hour(hour(wind_kmh=0, wind_from=offshore), SPOT, T)
    light_off = score_hour(hour(wind_kmh=12, wind_from=offshore), SPOT, T)
    strong_on = score_hour(hour(wind_kmh=25, wind_from=155.0), SPOT, T)
    assert strong_on < calm < light_off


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


# --- now / past-hour filtering ----------------------------------------------

def test_past_hours_are_dropped_when_now_is_given():
    hours = [hour(0), hour(1), hour(2), hour(3)]
    now = hour(2).time
    sessions = group_sessions(hours, SPOT, T, now=now)
    assert len(sessions) == 1
    assert sessions[0].start == hour(2).time
    assert sessions[0].hours_count == 2


def test_same_hours_are_kept_when_now_is_none():
    hours = [hour(0), hour(1), hour(2), hour(3)]
    sessions = group_sessions(hours, SPOT, T, now=None)
    assert sessions[0].start == hour(0).time
    assert sessions[0].hours_count == 4


def test_hour_exactly_equal_to_now_is_kept():
    hours = [hour(0), hour(1)]
    now = hour(0).time
    sessions = group_sessions(hours, SPOT, T, now=now)
    assert len(sessions) == 1
    assert sessions[0].start == hour(0).time
    assert sessions[0].hours_count == 2


# --- clock-time grouping -----------------------------------------------------

def test_missing_hours_in_the_middle_are_not_welded_together():
    # hours 2, 3, 4 are absent (e.g. dropped by parse_hours for a null row),
    # not present as failing rows - the gap must still break the run.
    hours = [hour(0), hour(1), hour(5), hour(6)]
    sessions = group_sessions(hours, SPOT, T)
    assert len(sessions) == 2
    assert sessions[0].end == hour(1).time
    assert sessions[1].start == hour(5).time
    assert sessions[1].end == hour(6).time


def test_hours_crossing_midnight_split_into_two_sessions():
    # offsets 15..20 from the 06:00 UTC base on 2026-08-19 run
    # 21:00, 22:00, 23:00, 00:00 (Aug 20), 01:00, 02:00 - contiguous
    # clock-wise but the local calendar date rolls over mid-run.
    hours = [hour(i) for i in range(15, 21)]
    sessions = group_sessions(hours, SPOT, T)
    assert len(sessions) == 2
    assert sessions[0].hours_count == 3
    assert sessions[1].hours_count == 3
    assert sessions[0].end == hour(17).time
    assert sessions[1].start == hour(18).time
    assert sessions[0].end.date() != sessions[1].start.date()


def test_unsorted_input_matches_sorted_and_never_inverts():
    ordered = [hour(0), hour(1), hour(2), hour(3)]
    shuffled = [ordered[2], ordered[0], ordered[3], ordered[1]]
    sessions_ordered = group_sessions(ordered, SPOT, T)
    sessions_shuffled = group_sessions(shuffled, SPOT, T)
    assert sessions_shuffled == sessions_ordered
    for s in sessions_shuffled:
        assert s.end >= s.start


# --- session length cap ------------------------------------------------------

def test_long_run_is_capped_to_the_best_max_session_hours_window():
    base = datetime(2026, 8, 19, 0, tzinfo=timezone.utc)

    def h(i, height):
        return Hour(
            time=base + timedelta(hours=i),
            wave_height_m=height,
            wave_period_s=6.0,
            swell_dir_deg=155.0,
            wind_speed_kmh=0.0,
            wind_from_deg=0.0,
        )

    hours = [h(i, 1.0) for i in range(20)]
    for i in range(10, 16):  # unambiguously the best 6-hour stretch
        hours[i] = h(i, 1.8)

    sessions = group_sessions(hours, SPOT, T)
    assert len(sessions) == 1
    s = sessions[0]
    assert s.hours_count == MAX_SESSION_HOURS
    assert s.start == base + timedelta(hours=10)
    assert s.end == base + timedelta(hours=15)


# --- BUG 4: threshold edge cases must not raise ------------------------------

def test_min_wave_equal_to_size_max_does_not_raise():
    t = Thresholds(min_wave_m=SIZE_MAX_M)
    s = score_hour(hour(h=2.0), SPOT, t)
    assert math.isfinite(s)


def test_min_period_equal_to_period_max_does_not_raise():
    t = Thresholds(min_period_s=PERIOD_MAX_S)
    s = score_hour(hour(p=10.0), SPOT, t)
    assert math.isfinite(s)


def test_min_session_hours_zero_does_not_raise():
    t = Thresholds(min_session_hours=0)
    hours = [hour(0)]
    sessions = group_sessions(hours, SPOT, t)
    assert len(sessions) == 1
    assert sessions[0].hours_count == 1


# --- daylight gate -----------------------------------------------------------

def test_night_hour_fails_gate_when_daylight_only():
    t = Thresholds(daylight_only=True)
    night_hour = Hour(
        time=datetime(2026, 8, 19, 1, tzinfo=timezone.utc),
        wave_height_m=1.0,
        wave_period_s=6.0,
        swell_dir_deg=155.0,
        wind_speed_kmh=0.0,
        wind_from_deg=0.0,
        daylight=False,
    )
    assert not passes_gate(night_hour, SPOT, t)


def test_night_hour_passes_gate_when_daylight_only_is_off():
    t = Thresholds(daylight_only=False)
    night_hour = Hour(
        time=datetime(2026, 8, 19, 1, tzinfo=timezone.utc),
        wave_height_m=1.0,
        wave_period_s=6.0,
        swell_dir_deg=155.0,
        wind_speed_kmh=0.0,
        wind_from_deg=0.0,
        daylight=False,
    )
    assert passes_gate(night_hour, SPOT, t)


def test_hour_without_daylight_argument_defaults_to_true():
    h = Hour(
        time=datetime(2026, 8, 19, 1, tzinfo=timezone.utc),
        wave_height_m=1.0,
        wave_period_s=6.0,
        swell_dir_deg=155.0,
        wind_speed_kmh=0.0,
        wind_from_deg=0.0,
    )
    assert h.daylight is True


# --- quality over size: rebalanced weights and wind term --------------------
#
# Operator's real complaint: "glassy 0.5 that is ok, with a longboard is
# doable, it is not only the size, it is the general condition." A messy
# 1.2m used to outrank a glassy 0.5m. It must not any more.

OFFSHORE = SPOT.shore_normal_deg + 180.0  # wind from behind the beach
ONSHORE = SPOT.shore_normal_deg  # wind blowing straight in
CROSS = SPOT.shore_normal_deg + 90.0  # wind side-on


def test_glassy_small_swell_outranks_messy_bigger_swell():
    glassy = score_hour(hour(h=0.5, p=6.0, wind_kmh=3, wind_from=OFFSHORE), SPOT, T)
    messy = score_hour(hour(h=1.2, p=4.5, wind_kmh=25, wind_from=CROSS), SPOT, T)
    assert glassy > messy


def test_dead_calm_beats_strong_onshore_at_equal_size_and_period():
    calm = score_hour(hour(wind_kmh=0, wind_from=ONSHORE), SPOT, T)
    strong_onshore = score_hour(hour(wind_kmh=25, wind_from=ONSHORE), SPOT, T)
    assert calm > strong_onshore


def test_light_offshore_beats_dead_calm():
    """The classic ideal is a light offshore, not glass with no wind."""
    calm = score_hour(hour(wind_kmh=0, wind_from=OFFSHORE), SPOT, T)
    light_offshore = score_hour(hour(wind_kmh=8, wind_from=OFFSHORE), SPOT, T)
    assert light_offshore > calm


def test_score_bounded_across_a_sweep_of_conditions():
    for h in (0.0, 0.2, 0.4, 0.8, 1.5, 3.0):
        for p in (0.0, 2.0, 3.5, 6.0, 9.0, 15.0):
            for wind_kmh in (0.0, 4.0, 8.0, 15.0, 25.0, 40.0):
                for wind_from in (0.0, 90.0, 180.0, 270.0):
                    s = score_hour(
                        hour(h=h, p=p, wind_kmh=wind_kmh, wind_from=wind_from), SPOT, T
                    )
                    assert 0.0 <= s <= 100.0


# --- the gate is quality-based, not just floor checks ------------------------


def test_hour_below_min_score_fails_gate_even_with_floors_cleared():
    # onshore and windy: clears the absolute height/period floors easily,
    # but is poor quality and must not pass a strict min_score.
    t = Thresholds(min_score=95.0)
    h = hour(h=0.6, p=4.0, wind_kmh=20, wind_from=ONSHORE)
    assert h.wave_height_m >= t.min_wave_m
    assert h.wave_period_s >= t.min_period_s
    assert not passes_gate(h, SPOT, t)


def test_hour_at_exactly_min_score_passes_gate():
    h = hour()
    s = score_hour(h, SPOT, Thresholds())
    t = Thresholds(min_score=s)
    assert passes_gate(h, SPOT, t)


def test_raising_min_score_flips_a_passing_hour_to_failing():
    h = hour()
    s = score_hour(h, SPOT, Thresholds())
    low = Thresholds(min_score=s - 1.0)
    high = Thresholds(min_score=s + 1.0)
    assert passes_gate(h, SPOT, low)
    assert not passes_gate(h, SPOT, high)


# --- BUG: wind cliff at the glassy boundary ----------------------------------
#
# Operator's complaint: "clean 0.8m 6s with 10 km/h offshore" produced no
# alert. The old else-branch restarted the wind term from a neutral 0.5 base
# and climbed with raw speed, so a pure-offshore wind scored *worse* just
# above GLASSY_KMH than just below it, then recovered as it strengthened
# further. Offshore wind getting stronger must never make things worse.

SPOT156 = Spot(name="Reef Point", lat=41.0, lon=2.0, shore_normal_deg=156.0)
OFFSHORE156 = (SPOT156.shore_normal_deg + 180.0) % 360.0
ONSHORE156 = SPOT156.shore_normal_deg
CROSS156 = (SPOT156.shore_normal_deg + 90.0) % 360.0


def test_offshore_wind_score_never_dips_as_it_strengthens():
    # Pure offshore wind, swell square onto the beach, size/period held
    # fixed - only wind speed varies, so any dip is the wind term's fault.
    # The old code produced 0.85 (8 km/h) then 0.53 (9 km/h): a cliff right
    # at GLASSY_KMH. This must be monotonically non-decreasing throughout.
    speeds = [0, 4, 8, 9, 10, 15, 20, 25, 30]
    scores = [
        score_hour(hour(h=1.0, p=6.0, swell=155.0, wind_kmh=s, wind_from=OFFSHORE), SPOT, T)
        for s in speeds
    ]
    for prev, cur, s in zip(scores, scores[1:], speeds[1:]):
        assert cur >= prev, f"score dipped at {s} km/h offshore: {prev} -> {cur}"


def test_score_is_continuous_across_the_glassy_boundary():
    just_below = score_hour(hour(wind_kmh=8.0, wind_from=OFFSHORE), SPOT, T)
    just_above = score_hour(hour(wind_kmh=8.1, wind_from=OFFSHORE), SPOT, T)
    assert abs(just_above - just_below) < 1.0


def test_clean_small_offshore_swell_scores_and_passes_the_gate():
    # The operator's exact reported case.
    h = hour(h=0.8, p=6.0, swell=156.0, wind_kmh=10, wind_from=OFFSHORE156)
    t = Thresholds(min_score=50.0)
    s = score_hour(h, SPOT156, t)
    assert s >= 60.0
    assert passes_gate(h, SPOT156, t)


def test_messy_cross_shore_swell_fails_the_gate():
    h = hour(h=1.2, p=4.5, swell=156.0, wind_kmh=25, wind_from=CROSS156)
    t = Thresholds(min_score=50.0)
    s = score_hour(h, SPOT156, t)
    assert s < 50.0
    assert not passes_gate(h, SPOT156, t)


def test_pure_onshore_scores_lower_than_pure_offshore_at_equal_speed():
    onshore = score_hour(hour(wind_kmh=30, wind_from=ONSHORE), SPOT, T)
    offshore = score_hour(hour(wind_kmh=30, wind_from=OFFSHORE), SPOT, T)
    assert onshore < offshore


def test_score_bounded_across_a_sweep_of_speeds_and_directions():
    for wind_kmh in range(0, 61, 10):
        for wind_from in range(0, 360, 30):
            s = score_hour(hour(wind_kmh=wind_kmh, wind_from=wind_from), SPOT, T)
            assert 0.0 <= s <= 100.0
