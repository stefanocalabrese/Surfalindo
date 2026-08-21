from datetime import datetime, timedelta, timezone

from surfalindo.config import Config, Spot, Thresholds
from surfalindo.score import Hour
from surfalindo.cli import build_report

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
