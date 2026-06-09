# Alarm Clock — Design Spec

**Date:** 2026-06-10  
**Status:** Approved

---

## Problem

Need a Python CLI alarm clock that: supports multiple named alarms, persists across restarts, plays sound and prints notification on fire, supports recurring schedules, and offers per-alarm snooze.

---

## Architecture

Two processes communicating over a Unix socket:

**Daemon** (`alarm/daemon.py`)
- Long-running background process
- Owns scheduler loop and alarm firing
- Serves CLI commands via Unix socket at `~/.alarm-clock/alarm.sock`
- Reads/writes state from `~/.alarm-clock/alarms.json`
- Saves originating tty on start; writes notifications there only (no broadcast)

**CLI client** (`alarm/cli.py`)
- Thin argparse wrapper
- Connects to socket, sends JSON command, prints response
- Prints `"Daemon not running. Start with: alarm daemon start"` if socket unavailable

**Supporting modules:**
- `alarm/models.py` — Alarm dataclass, serialization, scheduling logic
- `alarm/sound.py` — playsound wrapper with terminal bell fallback

---

## Data Model

```python
@dataclass
class Alarm:
    id: str              # short hex (e.g. "a1b2c3")
    time: str            # "HH:MM" normalized 24h
    label: str
    repeat: str          # see Repeat Formats below
    snooze_enabled: bool # default True
    snooze_minutes: int  # default 5
    enabled: bool        # disable without deleting
    next_fire: datetime  # recomputed after each fire
    created_at: datetime
```

State file: `~/.alarm-clock/alarms.json` — JSON array of alarm dicts.

---

## Repeat Formats

| Input | Meaning |
|-------|---------|
| `once` | Fire once at next occurrence of HH:MM, then remove |
| `daily` | Every day at HH:MM |
| `weekdays` | Mon–Fri at HH:MM |
| `weekends` | Sat–Sun at HH:MM |
| `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun` | Specific weekday at HH:MM |
| `mon,wed,fri` | Multiple specific weekdays |
| `every 30m` | Every 30 minutes from last fire |
| `every 2h` | Every 2 hours from last fire |

On daemon restart: if `next_fire` is in the past, recompute from now — missed alarms are not fired retroactively.

---

## CLI Commands

```
alarm daemon start                     # fork daemon to background
alarm daemon stop                      # graceful shutdown
alarm daemon status                    # running/stopped + pid

alarm add <time> [options]
  --label TEXT                         # display name
  --repeat INTERVAL                    # default: once
  --snooze on|off                      # default: on
  --snooze-minutes N                   # default: 5

alarm list                             # table: id, label, time, repeat, next_fire, status
alarm delete <id>
alarm enable <id>
alarm disable <id>
alarm snooze <id>                      # snooze a firing alarm by snooze_minutes
```

Time input: `HH:MM` (24h) or `H:MMam/pm` — e.g. `07:30`, `7:30am`.

---

## Alarm Firing

When an alarm fires:
1. `sound.play_sound()` — plays `assets/beep.wav` via playsound; falls back to `\a` bell on error
2. Writes notification to saved tty:
   ```
   🔔 [07:30] Wake up  (snooze: alarm snooze a1b2c3)
   ```
3. Recomputes `next_fire`; removes alarm if `repeat=once`
4. Saves state

---

## IPC Protocol

JSON over Unix socket. Request: `{"cmd": "add", ...}`. Response: `{"ok": true, "data": ...}` or `{"ok": false, "error": "..."}`.

---

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Invalid time format | Error message listing accepted formats, exit 1 |
| Unknown repeat interval | Error + list valid options |
| Sound playback fails | Fall back to `\a` bell, continue |
| Stale pid file (daemon crashed) | CLI detects, prints recovery instructions |
| Socket connection refused | "Daemon not running" message |

---

## Dependencies

- `playsound` — audio playback (only pip dependency)
- Everything else: Python stdlib (`argparse`, `socket`, `json`, `threading`, `pathlib`, `dataclasses`)

---

## Testing

- `test_models.py`: `compute_next_fire` for each repeat type, serialization round-trip, `parse_time`, `parse_interval`
- `test_intervals.py`: edge cases — midnight wrap, weekday boundary, `every` string parsing
- `test_daemon.py`: integration — start daemon subprocess, add alarm 3s in future, assert tty output; mock `play_sound`
