# alarm-clock

Python CLI alarm clock with a background daemon, multiple alarms, file persistence, and recurring schedules.

## Requirements

- Python 3.10+
- Linux/macOS (uses Unix sockets and `os.fork`)

## Install

```bash
pip install -e .
```

## Usage

### Daemon

```bash
alarm daemon start    # start background daemon
alarm daemon status   # check if running
alarm daemon stop     # stop daemon
```

### Add alarms

```bash
alarm add 07:30 --label "Wake up" --repeat weekdays
alarm add 7:30am --label "Morning" --repeat daily
alarm add 19:00 --label "Evening" --repeat mon,wed,fri
alarm add 09:00 --label "Standup" --repeat weekdays --snooze off
alarm add 09:00 --label "Check-in" --repeat every 30m
alarm add 08:00 --label "One-time" --repeat once
```

**Time formats:** `HH:MM` (24h) or `H:MMam/pm` — e.g. `07:30`, `7:30am`

**Repeat options:**

| Value | Meaning |
|-------|---------|
| `once` | Fire once, then remove |
| `daily` | Every day |
| `weekdays` | Mon–Fri |
| `weekends` | Sat–Sun |
| `mon`, `tue`, … `sun` | Specific weekday |
| `mon,wed,fri` | Multiple weekdays |
| `every 30m` | Every 30 minutes from last fire |
| `every 2h` | Every 2 hours from last fire |

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--label TEXT` | time string | Display name |
| `--repeat INTERVAL` | `once` | Recurrence pattern |
| `--snooze on\|off` | `on` | Enable snooze |
| `--snooze-minutes N` | `5` | Snooze duration |

### Manage alarms

```bash
alarm list              # show all alarms
alarm delete <id>       # remove alarm
alarm enable <id>       # re-enable disabled alarm
alarm disable <id>      # disable without deleting
alarm snooze <id>       # snooze a firing alarm
```

## How it works

- **Daemon** runs in the background, wakes every second to check for alarms
- **Notifications** print to the terminal that started the daemon + play a beep sound
- **State** persists in `~/.alarm-clock/alarms.json` — survives restarts
- **Sound** uses `playsound`; falls back to terminal bell (`\a`) if audio unavailable
- **IPC** via Unix socket at `~/.alarm-clock/alarm.sock`

## Development

```bash
pip install -e .
pytest tests/
```

## Project structure

```
alarm/
  models.py     # Alarm dataclass, scheduling logic, state persistence
  sound.py      # Audio playback with bell fallback
  daemon.py     # Background scheduler and socket server
  cli.py        # argparse CLI and socket client
  assets/
    beep.wav    # Bundled default alarm sound
tests/
  test_models.py       # Unit tests: parsing, scheduling, serialization
  test_sound.py        # Unit tests: sound module
  test_integration.py  # Integration tests: daemon lifecycle
```
