"""Open-Meteo fetch. No API key required.

Requests are deduplicated by grid cell: spots inside the same ~9km cell
receive identical data, so they share one call.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from .config import Spot
from .geo import grid_cell
from .score import Hour

logger = logging.getLogger(__name__)

MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
WIND_URL = "https://api.open-meteo.com/v1/forecast"
MAX_ATTEMPTS = 3
TIMEOUT_S = 20.0


class ForecastError(Exception):
    """Raised when a cell's forecast could not be retrieved."""


def cells_for_spots(spots: list[Spot]) -> list[tuple[tuple[float, float], list[Spot]]]:
    """Group spots by grid cell so each cell is fetched once."""
    grouped: dict[tuple[float, float], list[Spot]] = {}
    for s in spots:
        grouped.setdefault(grid_cell(s.lat, s.lon), []).append(s)
    return list(grouped.items())


def _get(client: httpx.Client, url: str, params: dict) -> dict:
    last: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            r = client.get(url, params=params, timeout=TIMEOUT_S)
            if r.status_code >= 500:
                raise httpx.HTTPStatusError("server error", request=r.request, response=r)
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            last = e
            if isinstance(e, httpx.HTTPStatusError) and 400 <= e.response.status_code < 500:
                # Client errors (bad timezone, out-of-range forecast_days, ...)
                # are never transient - retrying just delays the failure.
                raise ForecastError(f"{url} failed: client error: {e}") from e
            if attempt < MAX_ATTEMPTS - 1:
                time.sleep(2**attempt)
    raise ForecastError(f"{url} failed after {MAX_ATTEMPTS} attempts: {last}")


def parse_hours(marine: dict, wind: dict, tz: str = "UTC") -> list[Hour]:
    """Merge marine and wind payloads into Hours, dropping incomplete rows.

    Open-Meteo returns naive timestamps already converted to the requested
    timezone, so attach that zone rather than assuming UTC.
    """
    zone = ZoneInfo(tz)
    m, w = marine.get("hourly", {}), wind.get("hourly", {})
    wind_by_time = {
        t: (s, d)
        for t, s, d in zip(
            w.get("time", []), w.get("wind_speed_10m", []), w.get("wind_direction_10m", [])
        )
    }

    hours: list[Hour] = []
    for t, h, p, sd in zip(
        m.get("time", []),
        m.get("wave_height", []),
        m.get("wave_period", []),
        m.get("swell_wave_direction", []),
    ):
        if h is None or p is None or sd is None:
            continue
        speed, direction = wind_by_time.get(t, (None, None))
        if speed is None or direction is None:
            continue
        hours.append(
            Hour(
                time=datetime.fromisoformat(t).replace(tzinfo=zone),
                wave_height_m=float(h),
                wave_period_s=float(p),
                swell_dir_deg=float(sd),
                wind_speed_kmh=float(speed),
                wind_from_deg=float(direction),
            )
        )
    return hours


def fetch_cell(client: httpx.Client, lat: float, lon: float, tz: str, days: int) -> list[Hour]:
    """Fetch and merge one grid cell's marine and wind forecast."""
    marine = _get(
        client,
        MARINE_URL,
        {
            "latitude": lat,
            "longitude": lon,
            "hourly": "wave_height,wave_period,swell_wave_direction",
            "timezone": tz,
            "forecast_days": days,
        },
    )
    wind = _get(
        client,
        WIND_URL,
        {
            "latitude": lat,
            "longitude": lon,
            "hourly": "wind_speed_10m,wind_direction_10m",
            "timezone": tz,
            "forecast_days": days,
        },
    )
    return parse_hours(marine, wind, tz)


def fetch_all(spots: list[Spot], tz: str, days: int) -> tuple[dict[str, list[Hour]], list[str]]:
    """Fetch every spot's hours. Returns (hours by spot name, failed spot names).

    One cell failing does not abort the run. Each cell is queried using the
    coordinates of one of its member spots (the first one encountered) -
    the grid cell key is a dedup key, not a real coordinate, and querying
    it directly displaces the request to the cell's south-west corner,
    possibly onto a different Open-Meteo grid point entirely.
    """
    by_spot: dict[str, list[Hour]] = {}
    failed: list[str] = []
    with httpx.Client() as client:
        for _cell, cell_spots in cells_for_spots(spots):
            query_spot = cell_spots[0]
            names = [s.name for s in cell_spots]
            try:
                hours = fetch_cell(client, query_spot.lat, query_spot.lon, tz, days)
            except ForecastError as e:
                logger.warning("cell for %s failed: %s", query_spot.name, e)
                failed.extend(names)
                continue
            if not hours:
                # Open-Meteo returns HTTP 200 with all-null values for an
                # inland or dry point instead of erroring - treat that as a
                # failure so the spot surfaces as unavailable instead of
                # silently vanishing from the report.
                logger.warning(
                    "cell for %s returned no data - treating as failed for: %s",
                    query_spot.name,
                    ", ".join(names),
                )
                failed.extend(names)
                continue
            for s in cell_spots:
                by_spot[s.name] = hours
    return by_spot, failed
