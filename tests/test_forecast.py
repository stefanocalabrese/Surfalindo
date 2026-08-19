import json
from pathlib import Path

import pytest

from surfalindo.config import Spot
from surfalindo.forecast import parse_hours, cells_for_spots

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_merges_marine_and_wind_into_hours():
    marine = json.loads((FIXTURES / "marine.json").read_text())
    wind = json.loads((FIXTURES / "wind.json").read_text())
    hours = parse_hours(marine, wind)
    assert len(hours) > 0
    h = hours[0]
    assert h.time.tzinfo is not None
    assert isinstance(h.wave_height_m, float)
    assert isinstance(h.wind_speed_kmh, float)


def test_parse_skips_hours_with_missing_values():
    marine = {"hourly": {"time": ["2026-08-19T00:00", "2026-08-19T01:00"],
                         "wave_height": [1.0, None],
                         "wave_period": [6.0, 6.0],
                         "swell_wave_direction": [155, 155]}}
    wind = {"hourly": {"time": ["2026-08-19T00:00", "2026-08-19T01:00"],
                       "wind_speed_10m": [10.0, 10.0],
                       "wind_direction_10m": [335, 335]}}
    hours = parse_hours(marine, wind)
    assert len(hours) == 1


def test_parse_attaches_the_requested_timezone_not_utc():
    marine = {"hourly": {"time": ["2026-08-19T06:00"], "wave_height": [1.0],
                         "wave_period": [6.0], "swell_wave_direction": [155]}}
    wind = {"hourly": {"time": ["2026-08-19T06:00"], "wind_speed_10m": [10.0],
                       "wind_direction_10m": [335]}}
    hours = parse_hours(marine, wind, tz="Europe/Madrid")
    assert hours[0].time.hour == 6
    assert hours[0].time.utcoffset().total_seconds() != 0


def test_colocated_spots_share_one_cell():
    a = Spot(name="A", lat=40.0100, lon=1.0100, shore_normal_deg=155)
    b = Spot(name="B", lat=40.0300, lon=1.0400, shore_normal_deg=150)
    far = Spot(name="C", lat=41.0, lon=2.0, shore_normal_deg=150)
    cells = cells_for_spots([a, b, far])
    assert len(cells) == 2
    assert cells_for_spots([a])[0][0] == cells_for_spots([b])[0][0]
