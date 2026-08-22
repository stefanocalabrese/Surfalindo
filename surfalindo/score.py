"""Scoring. Pure functions only: no I/O, no clock, no network.

The gate is the alert trigger. The score only ranks and describes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from .config import Spot, Thresholds
from .geo import angular_diff

# Score saturation points: a wave at or above SIZE_MAX_M contributes full
# size credit, likewise PERIOD_MAX_S for organisation.
SIZE_MAX_M = 1.5
PERIOD_MAX_S = 9.0

# Below GLASSY_KMH the sea is clean regardless of wind direction - dead calm
# scores best, not neutral. Above it, direction increasingly decides, fully
# biting WIND_SATURATION_KMH above GLASSY_KMH.
GLASSY_KMH = 8.0
WIND_SATURATION_KMH = 20.0
CALM_BASE = 0.95            # dead calm is very good, but not the ideal
OFFSHORE_BONUS = 0.05       # a light offshore grooms the face
OFFSHORE_IDEAL_KMH = 12.0   # where the offshore bonus saturates

# Quality beats size: wind (is it clean?) and period (is it organised?)
# outweigh raw height.
W_SIZE, W_PERIOD, W_WIND = 0.25, 0.35, 0.40

# Longest a single session is ever reported as. A run longer than this is
# reduced to its best contiguous MAX_SESSION_HOURS-hour stretch rather than
# reported as one all-day blob - nobody surfs for 20 hours.
MAX_SESSION_HOURS = 6


@dataclass(frozen=True)
class Hour:
    time: datetime
    wave_height_m: float
    wave_period_s: float
    swell_dir_deg: float
    wind_speed_kmh: float
    wind_from_deg: float
    daylight: bool = True
    # Ensemble spread across wave models, display only - does not affect
    # the gate or the score. None when only one model contributed.
    wave_height_min_m: float | None = None
    wave_height_max_m: float | None = None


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
    # Ensemble spread at the peak hour, display only.
    spread_min_m: float | None = None
    spread_max_m: float | None = None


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
    """Is this hour rideable at all? This is the alert trigger.

    Quality-based, not just a size floor: a clean small swell can pass
    while a bigger messy one does not. min_wave_m/min_period_s only rule
    out flat water; score_hour() decides the rest via t.min_score.
    """
    if t.daylight_only and not hour.daylight:
        return False
    return (
        hour.wave_height_m >= t.min_wave_m
        and hour.wave_period_s >= t.min_period_s
        and exposure(hour, spot) > 0.0
        and score_hour(hour, spot, t) >= t.min_score
    )


def score_hour(hour: Hour, spot: Spot, t: Thresholds) -> float:
    """Quality 0..100. Used for ranking, wording, and the min_score gate."""
    size_range = SIZE_MAX_M - t.min_wave_m
    size = 0.0 if size_range <= 0 else _clamp((hour.wave_height_m - t.min_wave_m) / size_range)
    period_range = PERIOD_MAX_S - t.min_period_s
    period = (
        0.0
        if period_range <= 0
        else _clamp((hour.wave_period_s - t.min_period_s) / period_range)
    )

    # Wind: a disturbance model, not a speed model. Offshore wind leaves the
    # surface clean at any speed - it never degrades the score. Onshore wind
    # wrecks it, ramping in as speed builds past GLASSY_KMH. Below GLASSY_KMH
    # the sea is glassy regardless of direction, so strength floors at 0 and
    # wind stays at 1.0.
    offshore_dir = (spot.shore_normal_deg + 180.0) % 360.0
    align = math.cos(math.radians(angular_diff(hour.wind_from_deg, offshore_dir)))
    # Onshore disturbs the surface; offshore leaves it clean at any speed, so
    # the penalty scales with the onshore component, never with speed alone.
    strength = _clamp((hour.wind_speed_kmh - GLASSY_KMH) / WIND_SATURATION_KMH)
    onshore_penalty = strength * (1.0 - align) / 2.0
    # A light offshore grooms the face, so it beats dead calm rather than
    # merely tying with it. The bonus saturates around OFFSHORE_IDEAL_KMH.
    offshore_bonus = OFFSHORE_BONUS * max(0.0, align) * min(
        hour.wind_speed_kmh / OFFSHORE_IDEAL_KMH, 1.0
    )
    wind = _clamp(CALM_BASE + offshore_bonus - onshore_penalty)

    base = W_SIZE * size + W_PERIOD * period + W_WIND * wind
    return round(100.0 * exposure(hour, spot) * base, 1)


def _best_window(run: list[Hour], spot: Spot, t: Thresholds, window: int) -> list[Hour]:
    """The contiguous `window`-hour stretch of `run` with the highest mean score.

    `run` is assumed already sorted and hour-contiguous. If it is no longer
    than `window`, it is returned unchanged.
    """
    if len(run) <= window:
        return run
    best = run[:window]
    best_mean = -1.0
    for i in range(len(run) - window + 1):
        candidate = run[i : i + window]
        scores = [score_hour(h, spot, t) for h in candidate]
        mean = sum(scores) / len(scores)
        if mean > best_mean:
            best_mean = mean
            best = candidate
    return best


def group_sessions(
    hours: list[Hour], spot: Spot, t: Thresholds, now: datetime | None = None
) -> list[Session]:
    """Group contiguous, same-calendar-day, gate-passing hours into sessions.

    - Hours before `now` are dropped (an hour equal to `now` is kept). When
      `now` is None, no time filtering happens.
    - Input is sorted by time first: ordering is never assumed.
    - A run breaks when the next qualifying hour is not exactly one hour
      after the previous one, or falls on a different local calendar date -
      this stops a hole in the data (parse_hours drops rows with a null
      value) from welding two separate windows into one, and stops a
      session from being reported as spanning into "yesterday".
    - A run longer than MAX_SESSION_HOURS is reduced to its best
      MAX_SESSION_HOURS-hour stretch rather than reported as one blob.
    - Runs shorter than t.min_session_hours are discarded: a one-hour blip
      is not worth a drive. t.min_session_hours below 1 is treated as 1.
    """
    min_session_hours = max(1, t.min_session_hours)

    ordered = sorted(
        (h for h in hours if now is None or h.time >= now), key=lambda h: h.time
    )

    sessions: list[Session] = []
    run: list[Hour] = []

    def flush() -> None:
        nonlocal run
        if not run:
            return
        candidate = _best_window(run, spot, t, MAX_SESSION_HOURS)
        if len(candidate) >= min_session_hours:
            scores = [score_hour(h, spot, t) for h in candidate]
            peak_idx = scores.index(max(scores))
            sessions.append(
                Session(
                    spot_name=spot.name,
                    confidence=spot.confidence,
                    start=candidate[0].time,
                    end=candidate[-1].time,
                    hours_count=len(candidate),
                    peak_score=max(scores),
                    min_wave_m=min(h.wave_height_m for h in candidate),
                    max_wave_m=max(h.wave_height_m for h in candidate),
                    peak_period_s=candidate[peak_idx].wave_period_s,
                    swell_dir_deg=candidate[peak_idx].swell_dir_deg,
                    wind_speed_kmh=candidate[peak_idx].wind_speed_kmh,
                    wind_from_deg=candidate[peak_idx].wind_from_deg,
                    spread_min_m=candidate[peak_idx].wave_height_min_m,
                    spread_max_m=candidate[peak_idx].wave_height_max_m,
                )
            )
        run = []

    for h in ordered:
        if not passes_gate(h, spot, t):
            flush()
            continue
        if run and (
            h.time - run[-1].time != timedelta(hours=1)
            or h.time.date() != run[-1].time.date()
        ):
            flush()
        run.append(h)
    flush()
    return sessions
