"""Configuration loading. Spots are config, never code."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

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
    min_wave_m: float = 0.6
    min_period_s: float = 4.0
    min_session_hours: int = 2
    horizon_days: int = 3


@dataclass(frozen=True)
class Config:
    recipient: str
    timezone: str
    thresholds: Thresholds
    spots: tuple[Spot, ...]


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
    for i, s in enumerate(raw_spots):
        name = s.get("name") or f"spot[{i}]"
        for key in ("lat", "lon", "shore_normal_deg"):
            if key not in s:
                raise ConfigError(f"{name}: missing required key '{key}'")
        bearing = float(s["shore_normal_deg"])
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
                lat=float(s["lat"]),
                lon=float(s["lon"]),
                shore_normal_deg=bearing,
                confidence=confidence,
                notes=(s.get("notes") or "").strip(),
            )
        )

    t = raw.get("thresholds") or {}
    thresholds = Thresholds(
        min_wave_m=float(t.get("min_wave_m", 0.6)),
        min_period_s=float(t.get("min_period_s", 4.0)),
        min_session_hours=int(t.get("min_session_hours", 2)),
        horizon_days=int(t.get("horizon_days", 3)),
    )

    return Config(
        recipient=recipient,
        timezone=raw.get("timezone", "UTC"),
        thresholds=thresholds,
        spots=tuple(spots),
    )
