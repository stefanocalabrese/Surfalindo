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

    def fake_fetch_cell(client, lat, lon, tz, days, margin_min=30):
        recorded.append((lat, lon))
        return []

    monkeypatch.setattr(forecast, "fetch_cell", fake_fetch_cell)
    forecast.fetch_all([spot], "UTC", 3)

    assert recorded == [(spot.lat, spot.lon)]


def test_fetch_all_dedups_colocated_spots_to_one_fetch_cell_call(monkeypatch):
    a = Spot(name="A", lat=40.0100, lon=1.0100, shore_normal_deg=155)
    b = Spot(name="B", lat=40.0300, lon=1.0400, shore_normal_deg=150)
    calls = []

    def fake_fetch_cell(client, lat, lon, tz, days, margin_min=30):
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

    def fake_fetch_cell(client, lat, lon, tz, days, margin_min=30):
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


# --- daylight -----------------------------------------------------------------

def _daily_block(date="2026-08-19", sunrise="2026-08-19T06:00", sunset="2026-08-19T18:00"):
    return {"time": [date], "sunrise": [sunrise], "sunset": [sunset]}


def _hourly(times, height=1.0, period=6.0, swell=155):
    return {
        "time": times,
        "wave_height": [height] * len(times),
        "wave_period": [period] * len(times),
        "swell_wave_direction": [swell] * len(times),
    }


def _wind_hourly(times, speed=10.0, direction=335):
    return {
        "time": times,
        "wind_speed_10m": [speed] * len(times),
        "wind_direction_10m": [direction] * len(times),
    }


def test_parse_hours_marks_before_sunrise_as_night_and_midday_as_daylight():
    times = ["2026-08-19T05:00", "2026-08-19T12:00"]
    marine = {"hourly": _hourly(times)}
    wind = {
        "hourly": _wind_hourly(times),
        "daily": _daily_block(sunrise="2026-08-19T06:00", sunset="2026-08-19T18:00"),
    }
    hours = parse_hours(marine, wind, margin_min=0)
    by_hour = {h.time.hour: h for h in hours}
    assert by_hour[5].daylight is False
    assert by_hour[12].daylight is True


def test_parse_hours_margin_widens_the_window_at_both_ends():
    times = ["2026-08-19T04:00", "2026-08-19T05:00"]
    marine = {"hourly": _hourly(times)}
    wind = {
        "hourly": _wind_hourly(times),
        "daily": _daily_block(sunrise="2026-08-19T05:13", sunset="2026-08-19T18:44"),
    }
    hours = parse_hours(marine, wind, margin_min=30)
    by_hour = {h.time.hour: h for h in hours}
    assert by_hour[5].daylight is True
    assert by_hour[4].daylight is False


def test_parse_hours_missing_daily_block_defaults_to_daylight_true():
    times = ["2026-08-19T01:00", "2026-08-19T12:00"]
    marine = {"hourly": _hourly(times)}
    wind = {"hourly": _wind_hourly(times)}  # no "daily" key at all
    hours = parse_hours(marine, wind)
    assert all(h.daylight is True for h in hours)


def test_parse_hours_date_absent_from_daily_defaults_to_daylight_true():
    times = ["2026-08-20T01:00"]  # date not present in the daily block below
    marine = {"hourly": _hourly(times)}
    wind = {
        "hourly": _wind_hourly(times),
        "daily": _daily_block(date="2026-08-19", sunrise="2026-08-19T06:00", sunset="2026-08-19T18:00"),
    }
    hours = parse_hours(marine, wind)
    assert all(h.daylight is True for h in hours)


def test_fetch_cell_wind_request_includes_daily_sunrise_sunset(monkeypatch):
    recorded = []

    def fake_get(client, url, params):
        recorded.append((url, params))
        if url == forecast.MARINE_URL:
            return {"hourly": _hourly([])}
        return {"hourly": _wind_hourly([]), "daily": _daily_block()}

    monkeypatch.setattr(forecast, "_get", fake_get)
    forecast.fetch_cell(object(), 40.0, 1.0, "UTC", 3)

    wind_calls = [params for url, params in recorded if url == forecast.WIND_URL]
    assert len(wind_calls) == 1
    assert wind_calls[0]["daily"] == "sunrise,sunset"


def test_fetch_all_forwards_the_configured_margin_to_fetch_cell(monkeypatch):
    """A non-default daylight_margin_min must actually reach fetch_cell.

    Regression guard: the option was previously parsed and validated by
    config.py but never plumbed through, so setting it in spots.yaml
    silently did nothing.
    """
    seen = {}

    def fake_fetch_cell(client, lat, lon, tz, days, margin_min=30):
        seen["margin_min"] = margin_min
        return []

    monkeypatch.setattr(forecast, "fetch_cell", fake_fetch_cell)
    forecast.fetch_all(
        [Spot(name="A", lat=40.0, lon=1.0, shore_normal_deg=155)],
        "UTC",
        1,
        margin_min=75,
    )
    assert seen["margin_min"] == 75


# --- multi-model wave ensemble ------------------------------------------------

def _multi_model_hour(times, height_by_model, period_by_model, dir_by_model):
    """Build a marine `hourly` block with per-model-suffixed keys."""
    hourly = {"time": times}
    for model, heights in height_by_model.items():
        hourly[f"wave_height_{model}"] = heights
    for model, periods in period_by_model.items():
        hourly[f"wave_period_{model}"] = periods
    for model, dirs in dir_by_model.items():
        hourly[f"swell_wave_direction_{model}"] = dirs
    return hourly


def test_multi_model_payload_yields_median_height_and_spread():
    times = ["2026-08-22T07:00"]
    marine = {
        "hourly": _multi_model_hour(
            times,
            {"ewam": [0.50], "gwam": [0.72], "meteofrance_wave": [0.48]},
            {"ewam": [4.95], "gwam": [5.0], "meteofrance_wave": [5.0]},
            {"ewam": [139], "gwam": [139], "meteofrance_wave": [139]},
        )
    }
    wind = {"hourly": _wind_hourly(times)}
    hours = parse_hours(marine, wind)
    assert len(hours) == 1
    h = hours[0]
    assert h.wave_height_m == pytest.approx(0.5)
    assert h.wave_height_min_m == pytest.approx(0.48)
    assert h.wave_height_max_m == pytest.approx(0.72)


def test_null_model_value_is_excluded_from_median():
    times = ["2026-08-22T07:00"]
    marine = {
        "hourly": _multi_model_hour(
            times,
            {"ewam": [0.50], "gwam": [None], "meteofrance_wave": [0.48]},
            {"ewam": [4.95], "gwam": [None], "meteofrance_wave": [5.0]},
            {"ewam": [139], "gwam": [None], "meteofrance_wave": [139]},
        )
    }
    wind = {"hourly": _wind_hourly(times)}
    hours = parse_hours(marine, wind)
    assert len(hours) == 1
    h = hours[0]
    assert h.wave_height_m == pytest.approx((0.50 + 0.48) / 2)
    assert h.wave_height_min_m == pytest.approx(0.48)
    assert h.wave_height_max_m == pytest.approx(0.50)


def test_hour_null_across_every_model_is_skipped():
    times = ["2026-08-22T07:00"]
    marine = {
        "hourly": _multi_model_hour(
            times,
            {"ewam": [None], "gwam": [None], "meteofrance_wave": [None]},
            {"ewam": [None], "gwam": [None], "meteofrance_wave": [None]},
            {"ewam": [None], "gwam": [None], "meteofrance_wave": [None]},
        )
    }
    wind = {"hourly": _wind_hourly(times)}
    hours = parse_hours(marine, wind)
    assert hours == []


def test_old_unsuffixed_fixture_format_still_parses():
    marine = json.loads((FIXTURES / "marine.json").read_text())
    wind = json.loads((FIXTURES / "wind.json").read_text())
    hours = parse_hours(marine, wind)
    assert len(hours) > 0


def test_fetch_cell_marine_request_includes_all_wave_models(monkeypatch):
    recorded = []

    def fake_get(client, url, params):
        recorded.append((url, params))
        if url == forecast.MARINE_URL:
            return {"hourly": _hourly([])}
        return {"hourly": _wind_hourly([]), "daily": _daily_block()}

    monkeypatch.setattr(forecast, "_get", fake_get)
    forecast.fetch_cell(object(), 40.0, 1.0, "UTC", 3)

    marine_calls = [params for url, params in recorded if url == forecast.MARINE_URL]
    assert len(marine_calls) == 1
    models_param = marine_calls[0]["models"]
    for model in forecast.WAVE_MODELS:
        assert model in models_param


def test_circular_median_handles_the_0_360_wraparound():
    times = ["2026-08-22T07:00"]
    marine = {
        "hourly": _multi_model_hour(
            times,
            {"ewam": [0.5], "gwam": [0.5], "meteofrance_wave": [0.5]},
            {"ewam": [5.0], "gwam": [5.0], "meteofrance_wave": [5.0]},
            {"ewam": [350], "gwam": [10], "meteofrance_wave": [20]},
        )
    }
    wind = {"hourly": _wind_hourly(times)}
    hours = parse_hours(marine, wind)
    assert len(hours) == 1
    result = hours[0].swell_dir_deg
    wraparound_diff = min(abs(result - 0.0), abs(result - 360.0))
    assert wraparound_diff <= 20.0
    # a plain numeric mean/median of these three degrees lands near 126 -
    # exactly backwards, confirming the naive approach would fail this.
    assert abs(result - 126.0) > 20.0
