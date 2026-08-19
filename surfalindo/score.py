"""Scoring. Pure functions only: no I/O, no clock, no network.

The gate is the alert trigger. The score only ranks and describes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from .config import Spot, Thresholds
from .geo import angular_diff

# Score saturation points: a wave at or above SIZE_MAX_M contributes full
# size credit, likewise PERIOD_MAX_S for organisation.
SIZE_MAX_M = 1.8
PERIOD_MAX_S = 9.0
WIND_SATURATION_KMH = 25.0


@dataclass(frozen=True)
class Hour:
    time: datetime
    wave_height_m: float
    wave_period_s: float
    swell_dir_deg: float
    wind_speed_kmh: float
    wind_from_deg: float


@dataclass(frozen=True)
class Session:
    spot_name: str
    confidence: str
    start: datetime
    end: datetime
    hours_count: int
    peak_score: float
    min_wave_m: float
    max_wave_m: float
    peak_period_s: float
    swell_dir_deg: float
    wind_speed_kmh: float
    wind_from_deg: float


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def exposure(hour: Hour, spot: Spot) -> float:
    """How much of the swell reaches this beach, 0..1.

    Multiplicative, not additive: a swell arriving perpendicular to the
    shore does not reach it and no amount of size compensates.

    Offsets at or beyond 90 degrees return exactly 0.0 rather than relying
    on math.cos(math.radians(90.0)), which is a tiny nonzero float
    (~6e-17) rather than exact zero and would otherwise leak through the
    passes_gate() strict ``> 0.0`` check.
    """
    offset = angular_diff(hour.swell_dir_deg, spot.shore_normal_deg)
    if offset >= 90.0:
        return 0.0
    return math.cos(math.radians(offset))


def passes_gate(hour: Hour, spot: Spot, t: Thresholds) -> bool:
    """Is this hour rideable at all? This is the alert trigger."""
    return (
        hour.wave_height_m >= t.min_wave_m
        and hour.wave_period_s >= t.min_period_s
        and exposure(hour, spot) > 0.0
    )


def score_hour(hour: Hour, spot: Spot, t: Thresholds) -> float:
    """Quality 0..100. Used for ranking and wording, never for the decision."""
    size = _clamp((hour.wave_height_m - t.min_wave_m) / (SIZE_MAX_M - t.min_wave_m))
    period = _clamp((hour.wave_period_s - t.min_period_s) / (PERIOD_MAX_S - t.min_period_s))

    offshore_dir = (spot.shore_normal_deg + 180.0) % 360.0
    wind_alignment = math.cos(math.radians(angular_diff(hour.wind_from_deg, offshore_dir)))
    strength = min(hour.wind_speed_kmh / WIND_SATURATION_KMH, 1.0)
    wind = _clamp(0.5 + 0.5 * wind_alignment * strength)

    base = 0.45 * size + 0.35 * period + 0.20 * wind
    return round(100.0 * exposure(hour, spot) * base, 1)


def group_sessions(hours: list[Hour], spot: Spot, t: Thresholds) -> list[Session]:
    """Group contiguous gate-passing hours into sessions.

    Runs shorter than t.min_session_hours are discarded: a one-hour blip is
    not worth a drive.
    """
    sessions: list[Session] = []
    run: list[Hour] = []

    def flush() -> None:
        if len(run) < t.min_session_hours:
            run.clear()
            return
        scores = [score_hour(h, spot, t) for h in run]
        peak_idx = scores.index(max(scores))
        sessions.append(
            Session(
                spot_name=spot.name,
                confidence=spot.confidence,
                start=run[0].time,
                end=run[-1].time,
                hours_count=len(run),
                peak_score=max(scores),
                min_wave_m=min(h.wave_height_m for h in run),
                max_wave_m=max(h.wave_height_m for h in run),
                peak_period_s=run[peak_idx].wave_period_s,
                swell_dir_deg=run[peak_idx].swell_dir_deg,
                wind_speed_kmh=run[peak_idx].wind_speed_kmh,
                wind_from_deg=run[peak_idx].wind_from_deg,
            )
        )
        run.clear()

    for h in hours:
        if passes_gate(h, spot, t):
            run.append(h)
        else:
            flush()
    flush()
    return sessions
