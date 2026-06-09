from __future__ import annotations
import json
import os
import socket
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .models import Alarm, StateStore, STATE_DIR, SOCK_PATH, PID_PATH, TTY_PATH
from .sound import play_sound


class DaemonServer:
    def __init__(self) -> None:
        self.store = StateStore()
        self.alarms: list[Alarm] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._tty = None

    # ------------------------------------------------------------------ public

    def start(self) -> None:
        """Fork daemon to background. Parent prints pid and returns; child runs."""
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        try:
            TTY_PATH.write_text(os.ctermid())
        except Exception:
            TTY_PATH.write_text("")

        child_pid = os.fork()
        if child_pid > 0:
            PID_PATH.write_text(str(child_pid))
            print(f"Daemon started (pid {child_pid})")
            return

        # ---- child process ----
        os.setsid()
        devnull = os.open("/dev/null", os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(devnull, fd)
        os.close(devnull)
        self._run()
        sys.exit(0)

    def run_foreground(self) -> None:
        """Run without forking — used by integration tests."""
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        PID_PATH.write_text(str(os.getpid()))
        self._run()

    # ----------------------------------------------------------------- private

    def _run(self) -> None:
        self._load_alarms()
        self._open_tty()

        scheduler = threading.Thread(target=self._scheduler_loop, daemon=True)
        scheduler.start()

        if SOCK_PATH.exists():
            SOCK_PATH.unlink()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(SOCK_PATH))
        srv.listen(5)
        srv.settimeout(1.0)

        while not self._stop.is_set():
            try:
                conn, _ = srv.accept()
                threading.Thread(
                    target=self._handle_conn, args=(conn,), daemon=True
                ).start()
            except socket.timeout:
                continue

        srv.close()
        for p in (SOCK_PATH, PID_PATH):
            if p.exists():
                p.unlink()

    def _load_alarms(self) -> None:
        now = datetime.now()
        alarms = self.store.load()
        changed = False
        for a in alarms:
            if a.next_fire <= now:
                a.next_fire = a.compute_next_fire(now)
                changed = True
        if changed:
            self.store.save(alarms)
        with self._lock:
            self.alarms = alarms

    def _open_tty(self) -> None:
        tty = TTY_PATH.read_text().strip() if TTY_PATH.exists() else ""
        try:
            self._tty = open(tty, "w") if tty else None
        except Exception:
            self._tty = None

    def _write_tty(self, msg: str) -> None:
        if self._tty:
            try:
                self._tty.write(msg)
                self._tty.flush()
            except Exception:
                pass

    def _scheduler_loop(self) -> None:
        while not self._stop.is_set():
            now = datetime.now()
            with self._lock:
                to_fire = [a for a in self.alarms if a.enabled and a.next_fire <= now]
            for alarm in to_fire:
                self._fire_alarm(alarm)
            time.sleep(1)

    def _fire_alarm(self, alarm: Alarm) -> None:
        play_sound()
        msg = f"\n\U0001F514 [{alarm.time}] {alarm.label}"
        if alarm.snooze_enabled:
            msg += f"  (snooze: alarm snooze {alarm.id})"
        self._write_tty(msg + "\n")

        now = datetime.now()
        with self._lock:
            alarms = self.store.load()
            alarms = [a for a in alarms if a.id != alarm.id]
            if alarm.repeat != "once":
                alarm.next_fire = alarm.compute_next_fire(now)
                alarms.append(alarm)
            self.store.save(alarms)
            self.alarms = alarms

    def _handle_conn(self, conn: socket.socket) -> None:
        try:
            data = b""
            while chunk := conn.recv(4096):
                data += chunk
            resp = self._dispatch(json.loads(data.decode()))
        except Exception as exc:
            resp = {"ok": False, "error": str(exc)}
        finally:
            conn.sendall(json.dumps(resp).encode())
            conn.close()

    def _dispatch(self, req: dict) -> dict:
        cmd = req.get("cmd")
        now = datetime.now()

        if cmd == "stop":
            self._stop.set()
            return {"ok": True, "data": "Stopping"}

        if cmd == "list":
            with self._lock:
                return {"ok": True, "data": [a.to_dict() for a in self.alarms]}

        if cmd == "add":
            alarm = Alarm(
                id=req["id"],
                time=req["time"],
                label=req["label"],
                repeat=req["repeat"],
                snooze_enabled=req["snooze_enabled"],
                snooze_minutes=req["snooze_minutes"],
                enabled=True,
                next_fire=datetime.fromisoformat(req["next_fire"]),
                created_at=now,
            )
            with self._lock:
                alarms = self.store.load()
                alarms.append(alarm)
                self.store.save(alarms)
                self.alarms = alarms
            return {"ok": True, "data": alarm.to_dict()}

        if cmd in ("enable", "disable", "delete", "snooze"):
            alarm_id = req["id"]
            with self._lock:
                alarms = self.store.load()
                target = next((a for a in alarms if a.id == alarm_id), None)
                if target is None:
                    return {"ok": False, "error": f"Alarm {alarm_id!r} not found"}
                if cmd == "enable":
                    target.enabled = True
                elif cmd == "disable":
                    target.enabled = False
                elif cmd == "delete":
                    alarms = [a for a in alarms if a.id != alarm_id]
                elif cmd == "snooze":
                    if not target.snooze_enabled:
                        return {"ok": False, "error": "Snooze is disabled for this alarm"}
                    target.next_fire = now + timedelta(minutes=target.snooze_minutes)
                self.store.save(alarms)
                self.alarms = alarms
            return {"ok": True, "data": f"{cmd} ok"}

        return {"ok": False, "error": f"Unknown command: {cmd!r}"}
