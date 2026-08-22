import json
from datetime import datetime, timedelta, timezone

from surfalindo.score import Session
from surfalindo.state import session_key, should_alert, prune, load_state, save_state, record

NOW = datetime(2026, 8, 19, 6, tzinfo=timezone.utc)


def session(score=50.0, start=NOW, name="North Beach"):
    return Session(
        spot_name=name, confidence="high", start=start, end=start + timedelta(hours=3),
        hours_count=3, peak_score=score, min_wave_m=0.8, max_wave_m=1.2,
        peak_period_s=6.0, swell_dir_deg=155.0, wind_speed_kmh=5.0, wind_from_deg=335.0,
    )


def test_first_sighting_alerts():
    assert should_alert(session(), {}) is True


def test_identical_repeat_is_suppressed():
    s = session(score=50.0)
    state = {session_key(s): 50.0}
    assert should_alert(s, state) is False


def test_improvement_of_fifteen_realerts():
    s = session(score=65.0)
    state = {session_key(s): 50.0}
    assert should_alert(s, state) is True


def test_improvement_of_fourteen_does_not():
    s = session(score=64.0)
    state = {session_key(s): 50.0}
    assert should_alert(s, state) is False


def test_a_worse_forecast_does_not_realert():
    s = session(score=30.0)
    state = {session_key(s): 50.0}
    assert should_alert(s, state) is False


def test_key_separates_spots_and_start_times():
    a = session(name="North Beach")
    b = session(name="South Cove")
    c = session(start=NOW + timedelta(days=1))
    assert len({session_key(a), session_key(b), session_key(c)}) == 3


def test_prune_drops_entries_older_than_seven_days():
    old = "North Beach|2026-08-01|06"
    fresh = "North Beach|2026-08-19|06"
    pruned = prune({old: 50.0, fresh: 50.0}, today=NOW.date())
    assert old not in pruned
    assert fresh in pruned


def test_corrupt_state_file_reads_as_empty(tmp_path):
    p = tmp_path / "alerted.json"
    p.write_text("{ this is not json")
    assert load_state(p) == {}


def test_state_roundtrips(tmp_path):
    p = tmp_path / "sub" / "alerted.json"
    save_state(p, {"a": 1.0})
    assert load_state(p) == {"a": 1.0}


# --- regression: BUG 1, the 2-hourly cron advancing a session's start hour ---


def test_advancing_start_hour_does_not_resend():
    """A continuous surfable window has its `start` advance every run, as
    earlier hours drop out of the forecast. The dedup key must depend only
    on spot and date, not on the start hour, or the same window re-alerts
    forever as the cron marches forward."""
    first = session(score=50.0, start=datetime(2026, 8, 19, 9, tzinfo=timezone.utc))
    later_state = record(first, {})

    for hour in (11, 13, 15):
        later = session(score=50.0, start=datetime(2026, 8, 19, hour, tzinfo=timezone.utc))
        assert should_alert(later, later_state) is False


def test_different_dates_still_produce_different_keys():
    a = session(start=datetime(2026, 8, 19, 9, tzinfo=timezone.utc))
    b = session(start=datetime(2026, 8, 20, 9, tzinfo=timezone.utc))
    assert session_key(a) != session_key(b)


def test_different_spots_still_produce_different_keys():
    a = session(name="North Beach")
    b = session(name="South Cove")
    assert session_key(a) != session_key(b)


def test_prune_drops_entries_older_than_seven_days_two_part_key():
    old = "North Beach|2026-08-01"
    fresh = "North Beach|2026-08-19"
    pruned = prune({old: 50.0, fresh: 50.0}, today=NOW.date())
    assert old not in pruned
    assert fresh in pruned
