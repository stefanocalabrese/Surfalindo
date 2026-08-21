"""Plain-text email rendering. Pure: takes data, returns strings.

Read on a phone at 06:00. Numbers, not layout.
"""
from __future__ import annotations

from collections import OrderedDict

from .config import Spot
from .score import Session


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
            f"  {first.min_wave_m:.1f}-{first.max_wave_m:.1f}m  @ {first.peak_period_s:.1f}s"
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
