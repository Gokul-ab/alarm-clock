from __future__ import annotations
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

STATE_DIR = Path(os.environ.get("ALARM_CLOCK_STATE_DIR", str(Path.home() / ".alarm-clock")))
SOCK_PATH = STATE_DIR / "alarm.sock"
PID_PATH  = STATE_DIR / "alarm.pid"
TTY_PATH  = STATE_DIR / "alarm.tty"

WEEKDAY_MAP = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_NAMED_REPEATS = {"once", "daily", "weekdays", "weekends"} | set(WEEKDAY_MAP)


def parse_time(s: str) -> str:
    """Parse HH:MM or H:MMam/pm → 'HH:MM' (24h). Raises ValueError on bad input."""
    s = s.strip().lower()
    m = re.match(r"^(\d{1,2}):(\d{2})(am|pm)$", s)
    if m:
        h, mn, period = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (1 <= h <= 12 and 0 <= mn <= 59):
            raise ValueError(f"Invalid time: {s!r}")
        if period == "am":
            h = 0 if h == 12 else h
        else:
            h = h if h == 12 else h + 12
        return f"{h:02d}:{mn:02d}"
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m:
        h, mn = int(m.group(1)), int(m.group(2))
        if not (0 <= h <= 23 and 0 <= mn <= 59):
            raise ValueError(f"Invalid time: {s!r}")
        return f"{h:02d}:{mn:02d}"
    raise ValueError(
        f"Invalid time format: {s!r}. Use HH:MM (e.g. 07:30) or H:MMam/pm (e.g. 7:30am)"
    )


def parse_interval(s: str) -> str:
    """Validate and normalise a repeat string. Raises ValueError on unknown input."""
    s = s.strip().lower()
    if s in _NAMED_REPEATS:
        return s
    if "," in s:
        parts = [p.strip() for p in s.split(",")]
        if all(p in WEEKDAY_MAP for p in parts):
            return ",".join(parts)
    if re.match(r"^every \d+[mh]$", s):
        return s
    valid = sorted(_NAMED_REPEATS) + ["mon,wed,fri (etc.)", "every 30m", "every 2h"]
    raise ValueError(f"Unknown repeat interval: {s!r}. Valid options: {', '.join(valid)}")


@dataclass
class Alarm:
    id: str
    time: str            # "HH:MM" 24h
    label: str
    repeat: str
    snooze_enabled: bool
    snooze_minutes: int
    enabled: bool
    next_fire: datetime
    created_at: datetime

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "time": self.time,
            "label": self.label,
            "repeat": self.repeat,
            "snooze_enabled": self.snooze_enabled,
            "snooze_minutes": self.snooze_minutes,
            "enabled": self.enabled,
            "next_fire": self.next_fire.isoformat(),
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> Alarm:
        return cls(
            id=d["id"],
            time=d["time"],
            label=d["label"],
            repeat=d["repeat"],
            snooze_enabled=d["snooze_enabled"],
            snooze_minutes=d["snooze_minutes"],
            enabled=d["enabled"],
            next_fire=datetime.fromisoformat(d["next_fire"]),
            created_at=datetime.fromisoformat(d["created_at"]),
        )

    def compute_next_fire(self, now: datetime) -> datetime:
        """Return next datetime this alarm should fire, computed from `now`."""
        repeat = self.repeat

        # Relative interval repeats
        m = re.match(r"^every (\d+)m$", repeat)
        if m:
            return now + timedelta(minutes=int(m.group(1)))
        m = re.match(r"^every (\d+)h$", repeat)
        if m:
            return now + timedelta(hours=int(m.group(1)))

        # Wall-clock repeats: find next HH:MM occurrence
        h, mn = map(int, self.time.split(":"))
        candidate = now.replace(hour=h, minute=mn, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)

        if repeat in ("once", "daily"):
            return candidate

        if repeat == "weekdays":
            target = {0, 1, 2, 3, 4}
        elif repeat == "weekends":
            target = {5, 6}
        else:
            target = {WEEKDAY_MAP[d.strip()] for d in repeat.split(",")}

        for _ in range(8):
            if candidate.weekday() in target:
                return candidate
            candidate += timedelta(days=1)

        raise ValueError(f"Cannot compute next_fire for repeat={repeat!r}")


class StateStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (STATE_DIR / "alarms.json")
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> list[Alarm]:
        if not self.path.exists():
            return []
        return [Alarm.from_dict(d) for d in json.loads(self.path.read_text())]

    def save(self, alarms: list[Alarm]) -> None:
        self.path.write_text(json.dumps([a.to_dict() for a in alarms], indent=2))
