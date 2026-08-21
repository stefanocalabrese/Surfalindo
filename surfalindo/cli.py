"""Command-line entry point. Wires the pipeline together."""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import forecast, mailer, render, state
from .config import Config, ConfigError, load_config
from .geo import coast_bearing, shore_normal_from_coast
from .score import Hour, Session, group_sessions

logger = logging.getLogger("surfalindo")

DEFAULT_CONFIG = Path(os.environ.get("SURFALINDO_SPOTS", "spots.yaml"))
DEFAULT_STATE = Path(
    os.environ.get(
        "SURFALINDO_STATE",
        Path.home() / ".local" / "state" / "surfalindo" / "alerted.json",
    )
)


def build_report(
    cfg: Config, hours_by_spot: dict[str, list[Hour]], now: datetime | None = None
) -> list[Session]:
    """Score every spot and return every qualifying session. Pure."""
    sessions: list[Session] = []
    for spot in cfg.spots:
        hours = hours_by_spot.get(spot.name)
        if not hours:
            continue
        sessions.extend(group_sessions(hours, spot, cfg.thresholds, now=now))
    return sessions


def cmd_check(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)

    hours_by_spot, failed = forecast.fetch_all(
        list(cfg.spots),
        cfg.timezone,
        cfg.thresholds.horizon_days,
        cfg.thresholds.daylight_margin_min,
    )
    if not hours_by_spot:
        logger.error("every spot failed to fetch")
        if not args.dry_run:
            try:
                mailer.send(
                    cfg.recipient,
                    "Surfalindo: forecast fetch failed",
                    "No spot returned data this run. Check the host and the log.",
                )
            except mailer.MailerError as e:
                logger.error("could not send failure notice: %s", e)
        return 1

    now = datetime.now(ZoneInfo(cfg.timezone))
    sessions = build_report(cfg, hours_by_spot, now=now)

    prior = state.load_state(args.state)
    if args.force:
        fresh = sessions
    else:
        fresh = [s for s in sessions if state.should_alert(s, prior)]

    if not fresh:
        logger.info("%d session(s) found, none new - nothing to send", len(sessions))
        return 0

    spots_by_name = {s.name: s for s in cfg.spots}
    subject = render.render_subject(fresh)
    body = render.render_body(fresh, spots_by_name, failed)
    if os.environ.get("SURFALINDO_LLM", "").lower() in ("1", "true", "yes"):
        from .agent import enhance

        body = enhance(body)

    if args.dry_run:
        print(f"Subject: {subject}\n")
        print(body)
        return 0

    mailer.send(cfg.recipient, subject, body)

    updated = prior
    for s in fresh:
        updated = state.record(s, updated)
    state.save_state(args.state, state.prune(updated, datetime.now(timezone.utc).date()))
    return 0


def cmd_spots(args: argparse.Namespace) -> int:
    from .geo import grid_cell

    cfg = load_config(args.config)
    for s in cfg.spots:
        cell = grid_cell(s.lat, s.lon)
        print(f"{s.name:24} {s.lat:8.4f},{s.lon:8.4f}  cell {cell[0]:.3f},{cell[1]:.3f}"
              f"  faces {s.shore_normal_deg:5.1f}  {s.confidence}")
    return 0


def cmd_bearing(args: argparse.Namespace) -> int:
    def parse(p: str) -> tuple[float, float]:
        lat, lon = p.split(",")
        return float(lat), float(lon)

    a, b = parse(args.point_a), parse(args.point_b)
    coast = coast_bearing(a, b)
    print(f"coast bearing:      {coast:.1f} deg")
    print(f"shore_normal_deg:   {shore_normal_from_coast(coast):.1f}")
    print("(if that faces inland, your two points were given in the wrong order)")
    return 0


def main(argv: list[str] | None = None) -> int:
    # --config and --verbose are defined on a shared parent, included in each
    # subparser rather than the top-level parser, so `surfalindo check
    # --config x -v` works. Defining them on the top-level parser instead
    # forces `surfalindo --config x check -v` and rejects the far more
    # natural post-subcommand ordering with an "unrecognized arguments"
    # error - a plain usage error, not the actionable ConfigError message
    # this tool is supposed to give for a bad config path.
    # Not added to the top-level parser itself: argparse hands each
    # subparser a *copy* of these defaults and overwrites the shared
    # namespace with it after the subcommand runs, so a top-level
    # `--config`/`-v` would be silently discarded the moment a subcommand
    # follows it. Keeping them subparser-only avoids offering an ordering
    # that quietly loses the flag.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    common.add_argument("-v", "--verbose", action="store_true")

    parser = argparse.ArgumentParser(prog="surfalindo")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser(
        "check", help="fetch, score, and email if warranted", parents=[common]
    )
    p_check.add_argument("--dry-run", action="store_true", help="print instead of sending")
    p_check.add_argument("--force", action="store_true", help="ignore dedup")
    p_check.add_argument("--state", type=Path, default=DEFAULT_STATE)
    p_check.set_defaults(func=cmd_check)

    p_spots = sub.add_parser(
        "spots", help="list configured spots and their grid cells", parents=[common]
    )
    p_spots.set_defaults(func=cmd_spots)

    p_bearing = sub.add_parser(
        "bearing", help="derive shore_normal_deg from two coast points", parents=[common]
    )
    p_bearing.add_argument("point_a", help="lat,lon")
    p_bearing.add_argument("point_b", help="lat,lon")
    p_bearing.set_defaults(func=cmd_bearing)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        return args.func(args)
    except ConfigError as e:
        logger.error("%s", e)
        return 2
    except mailer.MailerError as e:
        logger.error("%s", e)
        return 3


if __name__ == "__main__":
    sys.exit(main())
