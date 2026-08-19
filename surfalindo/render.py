"""Plain-text email rendering. Pure: takes data, returns strings.

Read on a phone at 06:00. Numbers, not layout.
"""
from __future__ import annotations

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


def render_body(sessions: list[Session], spots: dict[str, Spot], failed: list[str]) -> str:
    lines: list[str] = []
    ranked = sorted(sessions, key=lambda s: s.peak_score, reverse=True)

    for s in ranked:
        label = f"{s.spot_name}"
        if s.confidence == "low":
            label += "  [low confidence - cove or estimated orientation]"
        lines.append(label)
        lines.append(
            f"  {s.start.strftime('%a %d %b  %H:%M')}-{s.end.strftime('%H:%M')}"
            f"   ({s.hours_count}h)"
        )
        lines.append(
            f"  {s.min_wave_m:.1f}-{s.max_wave_m:.1f}m  @ {s.peak_period_s:.1f}s"
            f"   swell {_compass(s.swell_dir_deg)} {s.swell_dir_deg:.0f}deg"
        )
        lines.append(
            f"  wind {s.wind_speed_kmh:.0f}km/h from {_compass(s.wind_from_deg)}"
            f"   score {s.peak_score:.0f}/100"
        )
        note = spots.get(s.spot_name)
        if note is not None and note.notes:
            lines.append(f"  note: {note.notes}")
        lines.append("")

    if failed:
        lines.append(f"Data unavailable for: {', '.join(sorted(failed))}")
        lines.append("")

    lines.append("--")
    lines.append("Surfalindo. Forecast from Open-Meteo.")
    return "\n".join(lines)
