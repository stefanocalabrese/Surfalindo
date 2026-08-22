from datetime import date, datetime, timedelta, timezone

from surfalindo.config import Config, Spot, Thresholds
from surfalindo.score import Hour
from surfalindo.cli import build_report, filter_hours

NOW = datetime(2026, 8, 19, 6, tzinfo=timezone.utc)
CFG = Config(
    recipient="me@example.com", timezone="UTC", thresholds=Thresholds(),
    spots=(Spot(name="North Beach", lat=40.0, lon=1.0, shore_normal_deg=155),),
)


def good_hours(n=4):
    return [
        Hour(time=NOW + timedelta(hours=i), wave_height_m=1.2, wave_period_s=7.0,
             swell_dir_deg=155.0, wind_speed_kmh=8.0, wind_from_deg=335.0)
        for i in range(n)
    ]


def flat_hours(n=4):
    return [
        Hour(time=NOW + timedelta(hours=i), wave_height_m=0.2, wave_period_s=3.0,
             swell_dir_deg=155.0, wind_speed_kmh=8.0, wind_from_deg=335.0)
        for i in range(n)
    ]


def test_good_conditions_produce_sessions():
    sessions = build_report(CFG, {"North Beach": good_hours()})
    assert len(sessions) == 1
    assert sessions[0].spot_name == "North Beach"


def test_flat_conditions_produce_nothing():
    assert build_report(CFG, {"North Beach": flat_hours()}) == []


def test_missing_spot_data_is_skipped_not_fatal():
    assert build_report(CFG, {}) == []


def test_build_report_with_now_after_all_hours_returns_nothing():
    hours = good_hours()
    now = hours[-1].time + timedelta(hours=1)
    assert build_report(CFG, {"North Beach": hours}, now=now) == []


# --- evening run: morning-only window on a single day --------------------

def _h(day, hour):
    return Hour(
        time=datetime(2026, 8, day, hour, tzinfo=timezone.utc),
        wave_height_m=1.0, wave_period_s=6.0, swell_dir_deg=155.0,
        wind_speed_kmh=5.0, wind_from_deg=335.0,
    )


def test_window_keeps_only_hours_inside_it():
    hours = [_h(21, h) for h in (5, 6, 11, 12, 20)]
    kept = [x.time.hour for x in filter_hours(hours, window=(6, 12))]
    assert kept == [6, 11]


def test_day_offset_one_keeps_only_tomorrow():
    hours = [_h(21, 8), _h(22, 8), _h(23, 8)]
    kept = filter_hours(hours, day_offset=1, today=date(2026, 8, 21))
    assert [x.time.day for x in kept] == [22]


def test_window_and_day_offset_combine():
    hours = [_h(21, 8), _h(22, 5), _h(22, 8), _h(22, 20), _h(23, 8)]
    kept = filter_hours(hours, window=(6, 12), day_offset=1, today=date(2026, 8, 21))
    assert [(x.time.day, x.time.hour) for x in kept] == [(22, 8)]


def test_no_filters_is_identity():
    hours = [_h(21, 8), _h(22, 20)]
    assert filter_hours(hours) == hours


# --- within_hours: BUG 2, "surfable soon" cannot be expressed today -------


def test_within_hours_keeps_near_drops_far():
    now = datetime(2026, 8, 22, 6, tzinfo=timezone.utc)
    near = _h(22, 9)  # now + 3h
    far = _h(22, 15)  # now + 9h
    kept = filter_hours([near, far], within_hours=6, now=now)
    assert kept == [near]


def test_within_hours_boundaries_are_inclusive():
    now = datetime(2026, 8, 22, 6, tzinfo=timezone.utc)
    at_now = Hour(time=now, wave_height_m=1.0, wave_period_s=6.0, swell_dir_deg=155.0,
                  wind_speed_kmh=5.0, wind_from_deg=335.0)
    at_edge = Hour(time=now + timedelta(hours=6), wave_height_m=1.0, wave_period_s=6.0,
                   swell_dir_deg=155.0, wind_speed_kmh=5.0, wind_from_deg=335.0)
    past_edge = Hour(time=now + timedelta(hours=6, minutes=1), wave_height_m=1.0,
                      wave_period_s=6.0, swell_dir_deg=155.0, wind_speed_kmh=5.0,
                      wind_from_deg=335.0)
    kept = filter_hours([at_now, at_edge, past_edge], within_hours=6, now=now)
    assert kept == [at_now, at_edge]


def test_within_hours_none_changes_nothing():
    hours = [_h(21, 8), _h(22, 20)]
    assert filter_hours(hours, within_hours=None) == hours
