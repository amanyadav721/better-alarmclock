#!/usr/bin/env python3
"""
Better Alarm Clock — feature-rich CLI alarm clock with timezone awareness.

Design choices (30-min exercise scope):
- Single file, stdlib + zoneinfo; JSON file persistence (no DB).
- Subcommands via argparse; scheduler loop in `run`.
- Per-alarm and default IANA timezones; repeat rules without cron syntax.
- Terminal bell + clear messages for firing (no GUI/audio deps).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, available_timezones

Repeat = Literal["once", "daily", "weekdays", "weekends"]
REPEAT_CHOICES: tuple[Repeat, ...] = ("once", "daily", "weekdays", "weekends")

DEFAULT_DATA = Path.home() / ".better-alarmclock" / "alarms.json"
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
RELATIVE_RE = re.compile(r"^\+?(\d+)(m|h|min|mins|hours?|hr|hrs)$", re.I)


@dataclass
class Config:
    default_timezone: str = "Asia/Kolkata"
    snooze_minutes: int = 9


@dataclass
class Alarm:
    id: str
    time: str  # HH:MM (24h) in alarm's timezone
    label: str = ""
    timezone: str = "local"  # "local" or IANA name
    repeat: Repeat = "once"
    enabled: bool = True
    snooze_until: str | None = None  # ISO datetime in alarm TZ context

    @staticmethod
    def new(time: str, **kwargs: Any) -> Alarm:
        return Alarm(id=uuid.uuid4().hex[:8], time=time, **kwargs)


@dataclass
class Store:
    config: Config = field(default_factory=Config)
    alarms: list[Alarm] = field(default_factory=list)


def resolve_zone(name: str) -> ZoneInfo:
    if name == "local":
        return datetime.now().astimezone().tzinfo  # type: ignore[return-value]
    try:
        return ZoneInfo(name)
    except Exception as e:
        raise SystemExit(f"Unknown timezone: {name}") from e


def parse_time(s: str) -> tuple[int, int]:
    m = TIME_RE.match(s.strip())
    if not m:
        raise SystemExit(f"Invalid time '{s}'. Use HH:MM (24-hour), e.g. 07:30")
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        raise SystemExit(f"Invalid time '{s}'. Hour must be 0-23, minute 0-59")
    return h, mi


def parse_relative(s: str, tz: ZoneInfo) -> str:
    m = RELATIVE_RE.match(s.strip())
    if not m:
        raise SystemExit(f"Invalid relative time '{s}'. Use +30m, 2h, 45min")
    n, unit = int(m.group(1)), m.group(2).lower()
    minutes = n if unit.startswith("m") else n * 60
    target = datetime.now(tz) + timedelta(minutes=minutes)
    return f"{target.hour:02d}:{target.minute:02d}"


def load_store(path: Path) -> Store:
    if not path.exists():
        return Store()
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise SystemExit(f"Corrupt data file {path}: {e}") from e
    cfg_raw = raw.get("config", {})
    cfg_fields = {k: v for k, v in cfg_raw.items() if k in Config.__dataclass_fields__}
    cfg = Config(**cfg_fields)
    alarms = [Alarm(**a) for a in raw.get("alarms", [])]
    return Store(config=cfg, alarms=alarms)


def save_store(path: Path, store: Store) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "config": asdict(store.config),
        "alarms": [asdict(a) for a in store.alarms],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")


def alarm_zone(alarm: Alarm, config: Config) -> ZoneInfo:
    tz_name = alarm.timezone if alarm.timezone != "local" else config.default_timezone
    return resolve_zone(tz_name)


def weekday_ok(repeat: Repeat, d: date) -> bool:
    wd = d.weekday()  # Mon=0
    if repeat == "daily":
        return True
    if repeat == "weekdays":
        return wd < 5
    if repeat == "weekends":
        return wd >= 5
    return True  # once — day check handled separately


def next_fire(
    alarm: Alarm,
    config: Config,
    *,
    after: datetime | None = None,
) -> datetime | None:
    if not alarm.enabled:
        return None
    tz = alarm_zone(alarm, config)
    now = after.astimezone(tz) if after else datetime.now(tz)

    if alarm.snooze_until:
        try:
            snooze_dt = datetime.fromisoformat(alarm.snooze_until)
            if snooze_dt.tzinfo is None:
                snooze_dt = snooze_dt.replace(tzinfo=tz)
            else:
                snooze_dt = snooze_dt.astimezone(tz)
            if snooze_dt > now:
                return snooze_dt
        except ValueError:
            pass

    hour, minute = parse_time(alarm.time)

    for day_offset in range(366):
        d = now.date() + timedelta(days=day_offset)
        if not weekday_ok(alarm.repeat, d):
            continue
        fire = datetime(d.year, d.month, d.day, hour, minute, tzinfo=tz)
        if fire > now:
            return fire
    return None


def fmt_delta(dt: datetime) -> str:
    secs = int((dt - datetime.now(dt.tzinfo)).total_seconds())
    if secs < 0:
        return "overdue"
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def beep(times: int = 5) -> None:
    for _ in range(times):
        sys.stdout.write("\a")
        sys.stdout.flush()
        time.sleep(0.35)


def cmd_now(args: argparse.Namespace, store: Store, path: Path) -> None:
    zones = {store.config.default_timezone, "UTC"}
    for a in store.alarms:
        if a.timezone != "local":
            zones.add(a.timezone)
        elif store.config.default_timezone != "local":
            zones.add(store.config.default_timezone)
    local = datetime.now().astimezone()
    print(f"Local:  {local.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    for z in sorted(zones):
        if z == "local":
            continue
        try:
            tz = ZoneInfo(z)
            t = datetime.now(tz)
            print(f"{z:28} {t.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        except Exception:
            print(f"{z:28} (invalid)")


def cmd_tz(args: argparse.Namespace, store: Store, path: Path) -> None:
    if args.set:
        resolve_zone(args.set)
        store.config.default_timezone = args.set
        save_store(path, store)
        print(f"Default timezone set to {args.set}")
        return
    if args.list:
        for name in sorted(available_timezones()):
            print(name)
        return
    print(f"Default timezone: {store.config.default_timezone}")
    print("Use: alarmclock tz --set America/New_York | alarmclock tz --list")


def cmd_add(args: argparse.Namespace, store: Store, path: Path) -> None:
    tz_name = args.timezone or store.config.default_timezone
    tz = resolve_zone(tz_name)

    if RELATIVE_RE.match(args.when):
        when = parse_relative(args.when, tz)
    else:
        when = args.when
        parse_time(when)

    alarm = Alarm.new(
        time=when,
        label=args.label or "",
        timezone=args.timezone or "local",
        repeat=args.repeat,
    )
    store.alarms.append(alarm)
    save_store(path, store)
    nf = next_fire(alarm, store.config)
    print(f"Added alarm [{alarm.id}] {when} ({alarm.repeat})" + (f" — {alarm.label}" if alarm.label else ""))
    if nf:
        print(f"  Next rings: {nf.strftime('%Y-%m-%d %H:%M %Z')} ({fmt_delta(nf)})")


def cmd_list(args: argparse.Namespace, store: Store, path: Path) -> None:
    if not store.alarms:
        print("No alarms. Add one: alarmclock add 07:30 --label 'Wake up'")
        return
    print(f"{'ID':<10} {'TIME':<7} {'REPEAT':<10} {'ON':<4} {'NEXT':<22} {'LABEL'}")
    print("-" * 72)
    for a in store.alarms:
        nf = next_fire(a, store.config)
        next_s = nf.strftime("%Y-%m-%d %H:%M %Z") if nf else "—"
        if nf:
            next_s += f" ({fmt_delta(nf)})"
        tz = a.timezone if a.timezone != "local" else store.config.default_timezone
        on = "yes" if a.enabled else "no"
        label = a.label or "—"
        extra = f" [{tz}]" if tz != "local" else ""
        print(f"{a.id:<10} {a.time:<7} {a.repeat:<10} {on:<4} {next_s:<22} {label}{extra}")


def _find(store: Store, alarm_id: str) -> Alarm:
    for a in store.alarms:
        if a.id == alarm_id or a.id.startswith(alarm_id):
            return a
    raise SystemExit(f"Alarm not found: {alarm_id}")


def cmd_remove(args: argparse.Namespace, store: Store, path: Path) -> None:
    a = _find(store, args.id)
    store.alarms = [x for x in store.alarms if x.id != a.id]
    save_store(path, store)
    print(f"Removed alarm [{a.id}]")


def cmd_enable(args: argparse.Namespace, store: Store, path: Path) -> None:
    a = _find(store, args.id)
    a.enabled = True
    a.snooze_until = None
    save_store(path, store)
    print(f"Enabled [{a.id}]")


def cmd_disable(args: argparse.Namespace, store: Store, path: Path) -> None:
    a = _find(store, args.id)
    a.enabled = False
    save_store(path, store)
    print(f"Disabled [{a.id}]")


def cmd_snooze_cfg(args: argparse.Namespace, store: Store, path: Path) -> None:
    if args.minutes is not None:
        store.config.snooze_minutes = args.minutes
        save_store(path, store)
        print(f"Default snooze: {args.minutes} minutes")
    else:
        print(f"Default snooze: {store.config.snooze_minutes} minutes")


def fire_alarm(alarm: Alarm, store: Store, path: Path, *, interactive: bool) -> None:
    tz = alarm_zone(alarm, store.config)
    now = datetime.now(tz)
    alarm.snooze_until = None
    line = "=" * 50
    print(f"\n{line}\n  ALARM: {alarm.label or '(no label)'} [{alarm.id}]\n  {now.strftime('%H:%M:%S %Z')}\n{line}\n")
    beep()

    if alarm.repeat == "once":
        alarm.enabled = False

    if interactive and sys.stdin.isatty():
        try:
            ans = input(f"Snooze {store.config.snooze_minutes}m? [Y/n/dismiss] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "n"
        if ans in ("", "y", "yes"):
            until = now + timedelta(minutes=store.config.snooze_minutes)
            alarm.snooze_until = until.isoformat()
            alarm.enabled = True
            print(f"Snoozed until {until.strftime('%H:%M')}")
        elif ans in ("d", "dismiss"):
            alarm.snooze_until = None
            print("Dismissed.")
        else:
            alarm.snooze_until = None
            print("Stopped.")
    else:
        alarm.snooze_until = None

    save_store(path, store)


def cmd_run(args: argparse.Namespace, store: Store, path: Path) -> None:
    enabled = [a for a in store.alarms if a.enabled]
    if not enabled:
        print("No enabled alarms. Add: alarmclock add 07:30")
        return
    print("Alarm clock running. Ctrl+C to stop.")
    cmd_list(argparse.Namespace(), store, path)
    fired: set[str] = set()
    try:
        while True:
            store = load_store(path)
            for alarm in store.alarms:
                if not alarm.enabled:
                    continue
                nf = next_fire(alarm, store.config)
                if not nf:
                    continue
                now_local = datetime.now(nf.tzinfo)
                slot = (alarm.id, nf.year, nf.month, nf.day, nf.hour, nf.minute)
                if (
                    now_local.year,
                    now_local.month,
                    now_local.day,
                    now_local.hour,
                    now_local.minute,
                ) == (nf.year, nf.month, nf.day, nf.hour, nf.minute):
                    if slot not in fired:
                        fired.add(slot)
                        fire_alarm(alarm, store, path, interactive=not args.no_input)
                        store = load_store(path)
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopped.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="alarmclock",
        description="CLI alarm clock with timezone-aware scheduling.",
    )
    p.add_argument(
        "--data",
        default=None,
        help=f"JSON data file (default: {DEFAULT_DATA})",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("now", help="Show current time (local + configured zones)")

    tz = sub.add_parser("tz", help="Default timezone")
    tz.add_argument("--set", metavar="ZONE", help="IANA timezone, e.g. America/Chicago")
    tz.add_argument("--list", action="store_true", help="List all IANA timezones")

    add = sub.add_parser("add", help="Add alarm (HH:MM or +30m / 2h)")
    add.add_argument("when", help="Time HH:MM or relative +30m, 2h")
    add.add_argument("--label", "-l", default="", help="Alarm label")
    add.add_argument("--timezone", "-z", help="IANA zone (default: config default)")
    add.add_argument("--repeat", "-r", choices=REPEAT_CHOICES, default="daily")

    sub.add_parser("list", help="List all alarms")

    rm = sub.add_parser("remove", aliases=["rm"], help="Remove alarm")
    rm.add_argument("id")

    en = sub.add_parser("enable", help="Enable alarm")
    en.add_argument("id")

    dis = sub.add_parser("disable", help="Disable alarm")
    dis.add_argument("id")

    sn = sub.add_parser("snooze", help="Default snooze duration")
    sn.add_argument("minutes", type=int, nargs="?", help="Set snooze minutes")

    run = sub.add_parser("run", help="Run alarm loop (leave terminal open)")
    run.add_argument("--no-input", action="store_true", help="Non-interactive (no snooze prompt)")

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    path = Path(args.data) if args.data else DEFAULT_DATA
    store = load_store(path)

    handlers = {
        "now": cmd_now,
        "tz": cmd_tz,
        "add": cmd_add,
        "list": cmd_list,
        "remove": cmd_remove,
        "rm": cmd_remove,
        "enable": cmd_enable,
        "disable": cmd_disable,
        "snooze": cmd_snooze_cfg,
        "run": cmd_run,
    }
    handlers[args.command](args, store, path)


if __name__ == "__main__":
    main()
