"""Pure geometry helpers. No I/O."""
from __future__ import annotations

import math

GRID_DEG = 1.0 / 12.0  # Open-Meteo marine grid resolution: 1/12 deg, measured 2026-08-19


def angular_diff(a_deg: float, b_deg: float) -> float:
    """Shortest angle between two bearings, always 0..180."""
    return abs((a_deg - b_deg + 180.0) % 360.0 - 180.0)


def coast_bearing(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Initial great-circle bearing from point a to point b, 0..360."""
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def shore_normal_from_coast(coast_deg: float) -> float:
    """Seaward perpendicular of a coastline bearing.

    Assumes the two points were given walking with the sea on your right.
    """
    return (coast_deg + 90.0) % 360.0


def grid_cell(lat: float, lon: float) -> tuple[float, float]:
    """Snap a coordinate to its Open-Meteo grid cell.

    Bins into fixed-edge cells of width GRID_DEG (edges at multiples of
    GRID_DEG), so any two points inside the same cell resolve to the same
    key regardless of where in the cell they sit. Spots sharing a cell
    receive byte-identical forecasts, so callers deduplicate API calls on
    this key.
    """
    return (
        round(math.floor(lat / GRID_DEG) * GRID_DEG, 4),
        round(math.floor(lon / GRID_DEG) * GRID_DEG, 4),
    )
