# Better Alarm Clock

A **timezone-aware**, feature-rich **Python CLI** alarm clock — built as a 30-minute senior engineer exercise. One script, no web UI, no database.

## Requirements & design (how we scoped it)

**Problem:** Ship a credible alarm clock in ~30 minutes that shows engineering judgment, not feature count for its own sake.

**In scope**

| Area | Decision |
|------|----------|
| Interface | `argparse` subcommands — discoverable, testable, no TUI framework |
| Persistence | JSON at `~/.better-alarmclock/alarms.json` — survives restarts, no DB |
| Timezones | `zoneinfo` + optional `tzdata`; per-alarm or default IANA zone |
| Alerting | Terminal bell (`\a`) + clear banner — works everywhere, no audio deps |
| Scheduling | 1s poll loop in `run` — simple and correct for a CLI daemon |

**Out of scope (deliberately)**

- Web UI, GUI, push notifications, MP3/custom sounds
- Cron expressions, calendar sync, multi-user
- Docker/Kubernetes, microservices, plugins

**Features**

- Add alarms: absolute `HH:MM` or relative `+30m`, `2h`
- Repeat: `once`, `daily`, `weekdays`, `weekends`
- Labels, enable/disable, remove
- Default timezone + per-alarm timezone override
- `now` — wall clock across configured zones
- `run` — blocking scheduler with snooze prompt (TTY)
- Snooze duration configurable (default 9 minutes)

## Setup

```bash
python3 -m venv myenv
source myenv/bin/activate   # Windows: myenv\Scripts\activate
pip install -r requirements.txt
chmod +x alarmclock.py
```

## Usage

```bash
# Default timezone is Asia/Kolkata (India); override with:
python alarmclock.py tz --set Asia/Kolkata
python alarmclock.py tz --list

# Current time
python alarmclock.py now

# Alarms
python alarmclock.py add 07:30 --label "Wake up" --repeat daily
python alarmclock.py add +45m --label "Stand up" --repeat once
python alarmclock.py add 09:00 --timezone Europe/London --repeat weekdays

python alarmclock.py list
python alarmclock.py disable <id>
python alarmclock.py enable <id>
python alarmclock.py remove <id>

# Default snooze length (minutes)
python alarmclock.py snooze 10

# Run the clock (keep terminal open)
python alarmclock.py run
```

**Custom data file:** `python alarmclock.py --data ./my-alarms.json list`

## Quick demo (screen recording)

1. Set timezone: `tz --set America/Chicago`
2. Add a relative alarm: `add +2m --label Demo --repeat once`
3. `list` — show countdown
4. `run` — narrate the loop; when it fires, show snooze/dismiss
5. Mention JSON persistence and design tradeoffs

## Architecture

```
alarmclock.py
├── models (Alarm, Config, Store)
├── persistence (load/save JSON)
├── scheduling (next_fire, weekday rules, snooze)
└── CLI (argparse → handlers)
```

## Validation checklist

- [ ] `add 25:00` fails with clear error
- [ ] `tz --set Invalid/Zone` fails
- [ ] `list` shows next fire time and countdown
- [ ] `run` fires within the scheduled minute
- [ ] Snooze postpones; `once` disables after fire
- [ ] Data file updates after add/remove

## License

See [LICENSE](LICENSE).
