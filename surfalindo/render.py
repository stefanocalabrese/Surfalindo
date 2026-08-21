"""Plain-text email rendering. Pure: takes data, returns strings.

Read on a phone at 06:00. Numbers, not layout.
"""
from __future__ import annotations

from collections import OrderedDict

from .config import Spot
from .score import Session

# Below this, model disagreement is noise, not signal - the spread is
# suppressed so the line does not clutter every session with a fraction of
# a centimetre.
MIN_DISPLAYED_SPREAD_M = 0.1


def _spread_suffix(s: Session) -> str:
    """` (models 0.46-0.72m)` when the ensemble spread is worth showing.

    Empty string when there is no spread (single model, or fields left at
    their default) or the spread is under MIN_DISPLAYED_SPREAD_M.
    """
    if s.spread_min_m is None or s.spread_max_m is None:
        return ""
    if s.spread_max_m - s.spread_min_m < MIN_DISPLAYED_SPREAD_M:
        return ""
    return f" (models {s.spread_min_m:.2f}-{s.spread_max_m:.2f}m)"


def _compass(deg: float) -> str:
    points = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
              "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return points[int((deg % 360) / 22.5 + 0.5) % 16]


def render_subject(sessions: list[Session]) -> str:
    if not sessions:
        return "Surfalindo: nothing to report"
    best = max(sessions, key=lambda s: s.peak_score)
    return (
        f"Surf: {best.spot_name} "
        f"{best.start.strftime('%a %H:%M')} "
        f"{best.min_wave_m:.1f}-{best.max_wave_m:.1f}m"
    )


def _collapse_key(s: Session) -> tuple:
    """Sessions sharing this key are byte-identical forecasts (same grid
    point) and are rendered as one entry naming every spot, rather than as
    separate rows that read like independent confirmations.
    """
    return (
        s.start, s.end, s.hours_count, s.min_wave_m, s.max_wave_m,
        s.peak_period_s, s.swell_dir_deg, s.wind_speed_kmh, s.wind_from_deg,
        s.peak_score, s.confidence,
    )


def render_body(sessions: list[Session], spots: dict[str, Spot], failed: list[str]) -> str:
    lines: list[str] = []
    ranked = sorted(sessions, key=lambda s: s.peak_score, reverse=True)

    groups: "OrderedDict[tuple, list[Session]]" = OrderedDict()
    for s in ranked:
        groups.setdefault(_collapse_key(s), []).append(s)

    for group in groups.values():
        first = group[0]
        label = ", ".join(g.spot_name for g in group)
        if first.confidence == "low":
            label += "  [low confidence - cove or estimated orientation]"
        lines.append(label)
        lines.append(
            f"  {first.start.strftime('%a %d %b  %H:%M')}-{first.end.strftime('%H:%M')}"
            f"   ({first.hours_count}h)"
        )
        lines.append(
            f"  {first.min_wave_m:.1f}-{first.max_wave_m:.1f}m{_spread_suffix(first)}"
            f"  @ {first.peak_period_s:.1f}s"
            f"   swell {_compass(first.swell_dir_deg)} {first.swell_dir_deg:.0f}deg"
        )
        lines.append(
            f"  wind {first.wind_speed_kmh:.0f}km/h from {_compass(first.wind_from_deg)}"
            f"   score {first.peak_score:.0f}/100"
        )
        if len(group) > 1:
            lines.append("  same forecast grid point, not independent readings")
            for g in group:
                spot = spots.get(g.spot_name)
                if spot is not None and spot.notes:
                    lines.append(f"  note ({g.spot_name}): {spot.notes}")
        else:
            spot = spots.get(first.spot_name)
            if spot is not None and spot.notes:
                lines.append(f"  note: {spot.notes}")
        lines.append("")

    if failed:
        lines.append(f"Data unavailable for: {', '.join(sorted(failed))}")
        lines.append("")

    lines.append("--")
    lines.append("Surfalindo. Forecast from Open-Meteo.")
    return "\n".join(lines)
