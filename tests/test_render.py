from datetime import datetime, timedelta, timezone

from surfalindo.config import Spot
from surfalindo.score import Session
from surfalindo.render import render_body, render_subject

NOW = datetime(2026, 8, 19, 7, tzinfo=timezone.utc)
SPOTS = {
    "North Beach": Spot(name="North Beach", lat=40.0, lon=1.0, shore_normal_deg=155,
                        notes="Wants east swell."),
    "South Cove": Spot(name="South Cove", lat=40.2, lon=1.3, shore_normal_deg=120,
                       confidence="low"),
}


def s(name="North Beach", score=62.0, conf="high"):
    return Session(
        spot_name=name, confidence=conf, start=NOW, end=NOW + timedelta(hours=3),
        hours_count=4, peak_score=score, min_wave_m=0.8, max_wave_m=1.3,
        peak_period_s=6.5, swell_dir_deg=150.0, wind_speed_kmh=12.0, wind_from_deg=335.0,
    )


def test_body_lists_the_numbers():
    body = render_body([s()], SPOTS, failed=[])
    assert "North Beach" in body
    assert "0.8" in body and "1.3" in body
    assert "6.5" in body


def test_sessions_are_ranked_best_first():
    body = render_body([s(score=20.0), s(name="South Cove", score=80.0, conf="low")], SPOTS, failed=[])
    assert body.index("South Cove") < body.index("North Beach")


def test_low_confidence_spot_is_labelled():
    body = render_body([s(name="South Cove", conf="low")], SPOTS, failed=[])
    assert "low confidence" in body.lower()


def test_spot_notes_are_included_verbatim():
    body = render_body([s()], SPOTS, failed=[])
    assert "Wants east swell." in body


def test_failed_spots_are_reported_not_hidden():
    body = render_body([s()], SPOTS, failed=["South Cove"])
    assert "South Cove" in body
    assert "unavailable" in body.lower()


def test_subject_names_the_best_spot():
    subject = render_subject([s(score=20.0), s(name="South Cove", score=80.0, conf="low")])
    assert "South Cove" in subject
