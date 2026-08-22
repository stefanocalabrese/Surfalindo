"""Command-line entry point. Wires the pipeline together."""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone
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


def filter_hours(
    hours: list[Hour],
    window: tuple[int, int] | None = None,
    day_offset: int | None = None,
    today: "date | None" = None,
    within_hours: int | None = None,
    now: datetime | None = None,
) -> list[Hour]:
    """Narrow hours to a local hour window and/or a single day. Pure.

    window is (start_hour, end_hour) inclusive of start, exclusive of end.
    day_offset 0 means today, 1 means tomorrow, relative to `today`.
    within_hours keeps only hours with now <= h.time <= now + within_hours,
    both ends inclusive. No clock is read in here: `now` is passed in.
    """
    out = hours
    if window is not None:
        lo, hi = window
        out = [h for h in out if lo <= h.time.hour < hi]
    if day_offset is not None and today is not None:
        target = today + timedelta(days=day_offset)
        out = [h for h in out if h.time.date() == target]
    if within_hours is not None and now is not None:
        cutoff = now + timedelta(hours=within_hours)
        out = [h for h in out if now <= h.time <= cutoff]
    return out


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
    if args.window or args.day_offset is not None or args.within_hours is not None:
        hours_by_spot = {
            name: filter_hours(
                hrs, args.window, args.day_offset, now.date(),
                within_hours=args.within_hours, now=now,
            )
            for name, hrs in hours_by_spot.items()
        }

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


def _parse_window(raw: str) -> tuple[int, int]:
    try:
        lo, hi = raw.split("-")
        lo_i, hi_i = int(lo), int(hi)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected HH-HH, got {raw!r}")
    if not (0 <= lo_i <= 24 and 0 <= hi_i <= 24 and lo_i < hi_i):
        raise argparse.ArgumentTypeError(f"invalid hour range: {raw!r}")
    return lo_i, hi_i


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
    p_check.add_argument(
        "--window",
        type=_parse_window,
        default=None,
        metavar="HH-HH",
        help="only consider hours in this local range, e.g. 06-12",
    )
    p_check.add_argument(
        "--day-offset",
        type=int,
        default=None,
        metavar="N",
        help="only consider one day: 0 today, 1 tomorrow",
    )
    p_check.add_argument(
        "--within-hours",
        type=int,
        default=None,
        metavar="N",
        help="only consider hours between now and N hours from now",
    )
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
