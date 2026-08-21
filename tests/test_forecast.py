import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from surfalindo import forecast
from surfalindo.config import Spot
from surfalindo.forecast import ForecastError, cells_for_spots, parse_hours
from surfalindo.score import Hour

FIXTURES = Path(__file__).parent / "fixtures"


def _response(status_code: int, url: str = "https://example.test/x") -> httpx.Response:
    return httpx.Response(status_code, request=httpx.Request("GET", url), json={})


class _StubClient:
    """Duck-types httpx.Client.get() and returns a canned sequence of responses."""

    def __init__(self, responses: list[httpx.Response]):
        self._responses = list(responses)
        self.calls = 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        return self._responses[min(self.calls - 1, len(self._responses) - 1)]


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


def test_fetch_all_queries_the_spot_not_the_bin_corner(monkeypatch):
    # 40.05, 1.05 is deliberately off the grid edges so the bin corner
    # (a multiple of GRID_DEG) differs from the spot's own coordinates.
    spot = Spot(name="North Beach", lat=40.05, lon=1.05, shore_normal_deg=155)
    recorded = []

    def fake_fetch_cell(client, lat, lon, tz, days):
        recorded.append((lat, lon))
        return []

    monkeypatch.setattr(forecast, "fetch_cell", fake_fetch_cell)
    forecast.fetch_all([spot], "UTC", 3)

    assert recorded == [(spot.lat, spot.lon)]


def test_fetch_all_dedups_colocated_spots_to_one_fetch_cell_call(monkeypatch):
    a = Spot(name="A", lat=40.0100, lon=1.0100, shore_normal_deg=155)
    b = Spot(name="B", lat=40.0300, lon=1.0400, shore_normal_deg=150)
    calls = []

    def fake_fetch_cell(client, lat, lon, tz, days):
        calls.append((lat, lon))
        return [
            Hour(
                time=datetime(2026, 8, 19, 6, tzinfo=timezone.utc),
                wave_height_m=1.0,
                wave_period_s=8.0,
                swell_dir_deg=155.0,
                wind_speed_kmh=10.0,
                wind_from_deg=335.0,
            )
        ]

    monkeypatch.setattr(forecast, "fetch_cell", fake_fetch_cell)
    by_spot, failed = forecast.fetch_all([a, b], "UTC", 3)

    assert len(calls) == 1
    assert by_spot["A"] and by_spot["B"]
    assert failed == []


def test_fetch_all_marks_empty_cell_as_failed_not_missing(monkeypatch):
    spot = Spot(name="Inland Spot", lat=41.60, lon=1.60, shore_normal_deg=155)

    def fake_fetch_cell(client, lat, lon, tz, days):
        return []

    monkeypatch.setattr(forecast, "fetch_cell", fake_fetch_cell)
    by_spot, failed = forecast.fetch_all([spot], "UTC", 3)

    assert "Inland Spot" not in by_spot
    assert failed == ["Inland Spot"]


def test_get_does_not_retry_a_4xx(monkeypatch):
    monkeypatch.setattr(forecast.time, "sleep", lambda s: None)
    client = _StubClient([_response(400)])

    with pytest.raises(ForecastError):
        forecast._get(client, "https://example.test/x", {})

    assert client.calls == 1


def test_get_does_retry_a_5xx(monkeypatch):
    monkeypatch.setattr(forecast.time, "sleep", lambda s: None)
    client = _StubClient([_response(500), _response(500), _response(500)])

    with pytest.raises(ForecastError):
        forecast._get(client, "https://example.test/x", {})

    assert client.calls > 1
