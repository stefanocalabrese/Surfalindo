"""Alert dedup.

Twice-daily runs over a multi-day horizon would otherwise announce the same
swell repeatedly. Decision logic here is pure; only load/save touch disk.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

from .score import Session

logger = logging.getLogger(__name__)

IMPROVEMENT_POINTS = 15.0
RETENTION_DAYS = 7

State = dict[str, float]


def session_key(s: Session) -> str:
    """Key on spot and date only, not on the start hour.

    A continuous surfable window has its `start` advance every run as
    earlier hours drop out of the forecast (see group_sessions). Keying on
    the start hour made the dedup key change every run, so the same window
    got re-emailed every two hours forever. With a short look-ahead there
    is realistically one window per spot per day, so spot + date is enough.
    """
    return f"{s.spot_name}|{s.start.date().isoformat()}"


def should_alert(s: Session, state: State) -> bool:
    """Alert on a new session, or one that improved materially."""
    previous = state.get(session_key(s))
    if previous is None:
        return True
    return s.peak_score >= previous + IMPROVEMENT_POINTS


def record(s: Session, state: State) -> State:
    """Return a new state with this session's peak score recorded."""
    return {**state, session_key(s): s.peak_score}


def prune(state: State, today: date) -> State:
    """Drop entries whose session date is more than RETENTION_DAYS old."""
    cutoff = today - timedelta(days=RETENTION_DAYS)
    kept: State = {}
    for key, score in state.items():
        try:
            entry_date = datetime.fromisoformat(key.split("|")[1]).date()
        except (IndexError, ValueError):
            continue  # unparseable key: drop it
        if entry_date >= cutoff:
            kept[key] = score
    return kept


def load_state(path: Path) -> State:
    """Read state. A corrupt or missing file reads as empty.

    Fails open on purpose: a duplicate email beats a missed swell.
    """
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("state file unreadable (%s), treating as empty: %s", path, e)
        return {}
    if not isinstance(data, dict):
        logger.warning("state file %s is not a JSON object, treating as empty", path)
        return {}
    return data


def save_state(path: Path, state: State) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True))
