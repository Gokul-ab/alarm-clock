from __future__ import annotations
import argparse
import json
import os
import secrets
import socket
import sys
from datetime import datetime
from pathlib import Path

from .models import Alarm, STATE_DIR, SOCK_PATH, PID_PATH, parse_time, parse_interval


# ------------------------------------------------------------------ socket client

class SocketClient:
    def send(self, req: dict) -> dict:
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(str(SOCK_PATH))
            s.sendall(json.dumps(req).encode())
            s.shutdown(socket.SHUT_WR)
            data = b""
            while chunk := s.recv(4096):
                data += chunk
            s.close()
            return json.loads(data.decode())
        except (ConnectionRefusedError, FileNotFoundError):
            print("Daemon not running. Start with: alarm daemon start", file=sys.stderr)
            sys.exit(1)


# ------------------------------------------------------------------ formatting

def format_list(alarms: list[dict]) -> str:
    if not alarms:
        return "No alarms set."
    headers = ["ID", "TIME", "LABEL", "REPEAT", "NEXT FIRE", "STATUS"]
    rows = []
    for a in alarms:
        nf = datetime.fromisoformat(a["next_fire"]).strftime("%Y-%m-%d %H:%M")
        status = "enabled" if a["enabled"] else "disabled"
        rows.append([a["id"], a["time"], a["label"], a["repeat"], nf, status])
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    sep = "  ".join("-" * w for w in widths)
    fmt_row = lambda cells: "  ".join(c.ljust(w) for c, w in zip(cells, widths))
    return "\n".join([fmt_row(headers), sep, *[fmt_row(r) for r in rows]])


# ------------------------------------------------------------------ handlers

def _handle_daemon(args: argparse.Namespace) -> None:
    from .daemon import DaemonServer

    if args.daemon_cmd == "start":
        if PID_PATH.exists():
            pid = PID_PATH.read_text().strip()
            try:
                os.kill(int(pid), 0)
                print(f"Daemon already running (pid {pid})")
                return
            except ProcessLookupError:
                pass  # stale pid
        DaemonServer().start()

    elif args.daemon_cmd == "stop":
        resp = SocketClient().send({"cmd": "stop"})
        print(resp.get("data", "Stopped"))

    elif args.daemon_cmd == "status":
        if not PID_PATH.exists():
            print("Stopped")
            return
        pid = PID_PATH.read_text().strip()
        try:
            os.kill(int(pid), 0)
            print(f"Running (pid {pid})")
        except ProcessLookupError:
            print(f"Stopped (stale pid file — rm {PID_PATH})")


def _handle_add(args: argparse.Namespace) -> None:
    try:
        time_str = parse_time(args.time)
        repeat = parse_interval(args.repeat)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    now = datetime.now()
    label = args.label or time_str
    snooze_enabled = args.snooze == "on"

    tmp = Alarm(
        id="tmp", time=time_str, label=label, repeat=repeat,
        snooze_enabled=snooze_enabled, snooze_minutes=args.snooze_minutes,
        enabled=True, next_fire=now, created_at=now,
    )
    next_fire = tmp.compute_next_fire(now)

    resp = SocketClient().send({
        "cmd": "add",
        "id": secrets.token_hex(3),
        "time": time_str,
        "label": label,
        "repeat": repeat,
        "snooze_enabled": snooze_enabled,
        "snooze_minutes": args.snooze_minutes,
        "next_fire": next_fire.isoformat(),
    })
    if resp["ok"]:
        a = resp["data"]
        nf = datetime.fromisoformat(a["next_fire"]).strftime("%Y-%m-%d %H:%M")
        print(f"Added alarm {a['id']}: {a['label']} at {a['time']} ({a['repeat']})")
        print(f"Next fire: {nf}")
    else:
        print(f"Error: {resp['error']}", file=sys.stderr)
        sys.exit(1)


def _handle_list() -> None:
    resp = SocketClient().send({"cmd": "list"})
    if resp["ok"]:
        print(format_list(resp["data"]))
    else:
        print(f"Error: {resp['error']}", file=sys.stderr)
        sys.exit(1)


def _handle_simple(cmd: str, alarm_id: str) -> None:
    resp = SocketClient().send({"cmd": cmd, "id": alarm_id})
    if resp["ok"]:
        print(resp.get("data", f"{cmd} ok"))
    else:
        print(f"Error: {resp['error']}", file=sys.stderr)
        sys.exit(1)


# ------------------------------------------------------------------ entry point

def main() -> None:
    parser = argparse.ArgumentParser(prog="alarm", description="CLI alarm clock")
    sub = parser.add_subparsers(dest="command", required=True)

    # daemon
    dp = sub.add_parser("daemon", help="Manage the alarm daemon")
    dsub = dp.add_subparsers(dest="daemon_cmd", required=True)
    dsub.add_parser("start")
    dsub.add_parser("stop")
    dsub.add_parser("status")

    # add
    ap = sub.add_parser("add", help="Add a new alarm")
    ap.add_argument("time", help="Time in HH:MM or H:MMam/pm format")
    ap.add_argument("--label", default=None, help="Display name")
    ap.add_argument("--repeat", default="once",
                    help="once|daily|weekdays|weekends|mon|mon,wed,fri|every 30m|every 2h")
    ap.add_argument("--snooze", choices=["on", "off"], default="on")
    ap.add_argument("--snooze-minutes", type=int, default=5, dest="snooze_minutes")

    # list / delete / enable / disable / snooze
    sub.add_parser("list", help="List all alarms")
    for name in ("delete", "enable", "disable", "snooze"):
        p = sub.add_parser(name)
        p.add_argument("id", help="Alarm ID")

    args = parser.parse_args()

    if args.command == "daemon":
        _handle_daemon(args)
    elif args.command == "add":
        _handle_add(args)
    elif args.command == "list":
        _handle_list()
    elif args.command in ("delete", "enable", "disable", "snooze"):
        _handle_simple(args.command, args.id)


if __name__ == "__main__":
    main()
