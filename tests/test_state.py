import json
from datetime import datetime, timedelta, timezone

from surfalindo.score import Session
from surfalindo.state import session_key, should_alert, prune, load_state, save_state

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
