"""Configuration loading. Spots are config, never code."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml


class ConfigError(Exception):
    """Raised when spots.yaml is missing or malformed."""


@dataclass(frozen=True)
class Spot:
    name: str
    lat: float
    lon: float
    shore_normal_deg: float
    confidence: str = "high"
    notes: str = ""


@dataclass(frozen=True)
class Thresholds:
    # Absolute floors meaning "not flat" - quality judgements live in
    # min_score, not here.
    min_wave_m: float = 0.4
    min_period_s: float = 3.5
    min_session_hours: int = 2
    horizon_days: int = 3
    daylight_only: bool = True
    daylight_margin_min: int = 30
    # Overall-quality cutoff, 0..100. This is the alert trigger's main dial.
    min_score: float = 50.0


@dataclass(frozen=True)
class Config:
    recipient: str
    timezone: str
    thresholds: Thresholds
    spots: tuple[Spot, ...]


MAX_HORIZON_DAYS = 8  # Open-Meteo's marine API accepts at most 8 forecast days.


def _as_float(value: object, context: str) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ConfigError(f"{context}: expected a number, got {value!r}") from None


def _as_int(value: object, context: str) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ConfigError(f"{context}: expected an integer, got {value!r}") from None


def load_config(path: Path) -> Config:
    if not path.exists():
        raise ConfigError(
            f"No config at {path}. Copy spots.example.yaml to spots.yaml and edit it."
        )

    raw = yaml.safe_load(path.read_text()) or {}

    recipient = raw.get("recipient")
    if not recipient:
        raise ConfigError("spots.yaml must set 'recipient'")

    raw_spots = raw.get("spots") or []
    if not raw_spots:
        raise ConfigError("spots.yaml must list at least one spot under 'spots'")

    spots = []
    seen_names: set[str] = set()
    for i, s in enumerate(raw_spots):
        if not isinstance(s, dict):
            raise ConfigError(
                f"spots[{i}]: each entry under 'spots' must be a mapping with keys "
                f"like name/lat/lon/shore_normal_deg, got {type(s).__name__}: {s!r}"
            )
        name = s.get("name") or f"spot[{i}]"
        if "|" in name:
            raise ConfigError(
                f"{name}: spot names may not contain '|' - it is reserved as a "
                "separator in the internal dedup key"
            )
        if name in seen_names:
            raise ConfigError(
                f"duplicate spot name {name!r}: spot names must be unique"
            )
        seen_names.add(name)
        for key in ("lat", "lon", "shore_normal_deg"):
            if key not in s:
                raise ConfigError(f"{name}: missing required key '{key}'")
        bearing = _as_float(s["shore_normal_deg"], f"{name}: shore_normal_deg")
        if not 0 <= bearing < 360:
            raise ConfigError(
                f"{name}: shore_normal_deg must be 0..359, got {bearing}"
            )
        confidence = s.get("confidence", "high")
        if confidence not in ("high", "low"):
            raise ConfigError(f"{name}: confidence must be 'high' or 'low'")
        spots.append(
            Spot(
                name=name,
                lat=_as_float(s["lat"], f"{name}: lat"),
                lon=_as_float(s["lon"], f"{name}: lon"),
                shore_normal_deg=bearing,
                confidence=confidence,
                notes=(s.get("notes") or "").strip(),
            )
        )

    timezone = raw.get("timezone", "UTC")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ConfigError(f"invalid timezone {timezone!r}: {e}") from None

    t = raw.get("thresholds") or {}
    thresholds = Thresholds(
        min_wave_m=_as_float(t.get("min_wave_m", 0.4), "thresholds: min_wave_m"),
        min_period_s=_as_float(t.get("min_period_s", 3.5), "thresholds: min_period_s"),
        min_session_hours=_as_int(
            t.get("min_session_hours", 2), "thresholds: min_session_hours"
        ),
        horizon_days=_as_int(t.get("horizon_days", 3), "thresholds: horizon_days"),
        daylight_only=bool(t.get("daylight_only", True)),
        daylight_margin_min=_as_int(
            t.get("daylight_margin_min", 30), "thresholds: daylight_margin_min"
        ),
        min_score=_as_float(t.get("min_score", 50.0), "thresholds: min_score"),
    )
    if thresholds.min_wave_m < 0:
        raise ConfigError(
            f"thresholds: min_wave_m must be >= 0, got {thresholds.min_wave_m}"
        )
    if thresholds.min_period_s < 0:
        raise ConfigError(
            f"thresholds: min_period_s must be >= 0, got {thresholds.min_period_s}"
        )
    if not 0 <= thresholds.min_score <= 100:
        raise ConfigError(
            f"thresholds: min_score must be 0..100, got {thresholds.min_score}"
        )
    if not 1 <= thresholds.horizon_days <= MAX_HORIZON_DAYS:
        raise ConfigError(
            "thresholds: horizon_days must be between 1 and "
            f"{MAX_HORIZON_DAYS} (Open-Meteo's marine API limit), "
            f"got {thresholds.horizon_days}"
        )
    if thresholds.daylight_margin_min < 0:
        raise ConfigError(
            "thresholds: daylight_margin_min must be >= 0, "
            f"got {thresholds.daylight_margin_min}"
        )

    return Config(
        recipient=recipient,
        timezone=timezone,
        thresholds=thresholds,
        spots=tuple(spots),
    )
