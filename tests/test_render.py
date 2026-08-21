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


# -- Collapsing duplicate-grid-point spots ----------------------------------

WAVE_LINE = "0.8-1.3m  @ 6.5s"

COLLOCATED_SPOTS = {
    "Spot A": Spot(name="Spot A", lat=40.00, lon=1.00, shore_normal_deg=155),
    "Spot B": Spot(name="Spot B", lat=40.01, lon=1.01, shore_normal_deg=155,
                   notes="Beware rocks near the point."),
    "Spot C": Spot(name="Spot C", lat=40.02, lon=1.02, shore_normal_deg=155,
                   notes="Longboard-friendly on small days."),
}


def make_session(name="Spot A", **overrides):
    kwargs = dict(
        spot_name=name, confidence="high", start=NOW, end=NOW + timedelta(hours=3),
        hours_count=4, peak_score=62.0, min_wave_m=0.8, max_wave_m=1.3,
        peak_period_s=6.5, swell_dir_deg=150.0, wind_speed_kmh=12.0, wind_from_deg=335.0,
    )
    kwargs.update(overrides)
    return Session(**kwargs)


def test_identical_sessions_collapse_into_one_entry():
    sessions = [make_session("Spot A"), make_session("Spot B"), make_session("Spot C")]
    body = render_body(sessions, COLLOCATED_SPOTS, failed=[])
    assert "Spot A, Spot B, Spot C" in body
    assert body.count(WAVE_LINE) == 1


def test_collapsed_entry_discloses_shared_grid_point():
    sessions = [make_session("Spot A"), make_session("Spot B"), make_session("Spot C")]
    body = render_body(sessions, COLLOCATED_SPOTS, failed=[])
    assert "same forecast grid point, not independent readings" in body


def test_single_spot_entry_has_no_disclosure_line():
    body = render_body([s()], SPOTS, failed=[])
    assert "same forecast grid point" not in body


def test_sessions_differing_only_in_score_do_not_collapse():
    sessions = [make_session("Spot A", peak_score=60.0), make_session("Spot B", peak_score=61.0)]
    body = render_body(sessions, COLLOCATED_SPOTS, failed=[])
    assert "Spot A, Spot B" not in body
    assert body.count(WAVE_LINE) == 2


def test_sessions_differing_only_in_start_do_not_collapse():
    later = NOW + timedelta(hours=1)
    sessions = [
        make_session("Spot A"),
        make_session("Spot B", start=later, end=later + timedelta(hours=3)),
    ]
    body = render_body(sessions, COLLOCATED_SPOTS, failed=[])
    assert "Spot A, Spot B" not in body
    assert body.count(WAVE_LINE) == 2


def test_collapsed_group_emits_one_note_line_per_noted_spot():
    sessions = [make_session("Spot A"), make_session("Spot B"), make_session("Spot C")]
    body = render_body(sessions, COLLOCATED_SPOTS, failed=[])
    assert "note (Spot B): Beware rocks near the point." in body
    assert "note (Spot C): Longboard-friendly on small days." in body
    assert "note (Spot A):" not in body


def test_single_spot_group_keeps_plain_note_form():
    body = render_body([s()], SPOTS, failed=[])
    assert "note: Wants east swell." in body
    assert "note (" not in body


def test_ranking_preserved_between_single_spot_and_collapsed_group():
    high = s(name="North Beach", score=90.0)
    group = [make_session("Spot A", peak_score=40.0), make_session("Spot B", peak_score=40.0)]
    merged_spots = {**SPOTS, **COLLOCATED_SPOTS}
    body = render_body([high] + group, merged_spots, failed=[])
    assert body.index("North Beach") < body.index("Spot A, Spot B")


# -- Ensemble spread on the wave line ----------------------------------------

def test_wave_line_includes_spread_when_meaningful():
    session = make_session(spread_min_m=0.46, spread_max_m=0.72)
    body = render_body([session], COLLOCATED_SPOTS, failed=[])
    assert "(models 0.46-0.72m)" in body


def test_wave_line_omits_spread_under_the_0_1m_threshold():
    session = make_session(spread_min_m=1.25, spread_max_m=1.30)
    body = render_body([session], COLLOCATED_SPOTS, failed=[])
    assert "(models" not in body
    assert WAVE_LINE in body


def test_wave_line_unchanged_when_spread_is_absent():
    body = render_body([s()], SPOTS, failed=[])
    assert WAVE_LINE in body
    assert "(models" not in body
