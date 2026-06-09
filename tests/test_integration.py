"""Integration test: start daemon in-process, add alarm, verify it fires."""
import json
import os
import socket
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest


def _send(sock_path: Path, req: dict) -> dict:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(str(sock_path))
    s.sendall(json.dumps(req).encode())
    s.shutdown(socket.SHUT_WR)
    data = b""
    while chunk := s.recv(4096):
        data += chunk
    s.close()
    return json.loads(data.decode())


@pytest.fixture()
def daemon(tmp_path, monkeypatch):
    """Start DaemonServer.run_foreground() in a background thread with temp state dir."""
    monkeypatch.setenv("ALARM_CLOCK_STATE_DIR", str(tmp_path))

    # Reload modules so STATE_DIR/SOCK_PATH pick up the env var
    import importlib
    import alarm.models as m

    # Save original class objects before any reloads so we can restore them
    # afterwards, keeping the module dict consistent for other test modules
    # that imported these classes at collection time.
    _orig_alarm = m.Alarm
    _orig_state_store = m.StateStore

    importlib.reload(m)
    import alarm.sound as snd
    importlib.reload(snd)
    import alarm.daemon as d
    importlib.reload(d)

    sock_path = m.SOCK_PATH

    # Patch playsound for the lifetime of the entire test (monkeypatch tears down after yield)
    monkeypatch.setattr(snd, "playsound", lambda path: None)

    server = d.DaemonServer()
    t = threading.Thread(target=server.run_foreground, daemon=True)
    t.start()

    # Wait until socket is ready
    for _ in range(30):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(str(sock_path))
            s.close()
            break
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(0.1)
    else:
        raise RuntimeError("Daemon socket never became available")

    yield server, sock_path

    try:
        _send(sock_path, {"cmd": "stop"})
    except Exception:
        pass
    t.join(timeout=3)

    # Restore alarm.models to its canonical state.  We explicitly remove the
    # env var before reloading so STATE_DIR resolves to the default home path
    # (monkeypatch would restore it after our teardown code runs, too late).
    os.environ.pop("ALARM_CLOCK_STATE_DIR", None)
    importlib.reload(m)
    importlib.reload(snd)
    importlib.reload(d)

    # Patch the original class objects back into the module dict so that any
    # test module that did `from alarm.models import Alarm` at import time
    # still gets consistent class identity for equality checks.
    m.Alarm = _orig_alarm
    m.StateStore = _orig_state_store


class TestDaemonIntegration:
    def test_list_empty_on_start(self, daemon):
        _, sock_path = daemon
        resp = _send(sock_path, {"cmd": "list"})
        assert resp["ok"]
        assert resp["data"] == []

    def test_add_alarm_appears_in_list(self, daemon):
        _, sock_path = daemon
        next_fire = (datetime.now() + timedelta(seconds=60)).isoformat()
        resp = _send(sock_path, {
            "cmd": "add", "id": "aaa111", "time": "09:00", "label": "Test",
            "repeat": "daily", "snooze_enabled": True, "snooze_minutes": 5,
            "next_fire": next_fire,
        })
        assert resp["ok"]
        listed = _send(sock_path, {"cmd": "list"})
        assert any(a["id"] == "aaa111" for a in listed["data"])

    def test_once_alarm_removed_after_firing(self, daemon):
        _, sock_path = daemon
        # Alarm fires in 2 seconds (playsound is mocked by fixture)
        next_fire = (datetime.now() + timedelta(seconds=2)).isoformat()
        resp = _send(sock_path, {
            "cmd": "add", "id": "fire01", "time": "00:00", "label": "Fire test",
            "repeat": "once", "snooze_enabled": False, "snooze_minutes": 5,
            "next_fire": next_fire,
        })
        assert resp["ok"]

        time.sleep(3.5)  # wait for scheduler to fire it

        listed = _send(sock_path, {"cmd": "list"})
        ids = [a["id"] for a in listed["data"]]
        assert "fire01" not in ids, f"once alarm should be removed after firing, got: {ids}"

    def test_delete_alarm(self, daemon):
        _, sock_path = daemon
        next_fire = (datetime.now() + timedelta(seconds=60)).isoformat()
        _send(sock_path, {
            "cmd": "add", "id": "del01", "time": "08:00", "label": "Delete me",
            "repeat": "once", "snooze_enabled": True, "snooze_minutes": 5,
            "next_fire": next_fire,
        })
        resp = _send(sock_path, {"cmd": "delete", "id": "del01"})
        assert resp["ok"]
        listed = _send(sock_path, {"cmd": "list"})
        assert not any(a["id"] == "del01" for a in listed["data"])

    def test_enable_disable_alarm(self, daemon):
        _, sock_path = daemon
        next_fire = (datetime.now() + timedelta(seconds=60)).isoformat()
        _send(sock_path, {
            "cmd": "add", "id": "tog01", "time": "08:00", "label": "Toggle",
            "repeat": "daily", "snooze_enabled": True, "snooze_minutes": 5,
            "next_fire": next_fire,
        })
        _send(sock_path, {"cmd": "disable", "id": "tog01"})
        listed = _send(sock_path, {"cmd": "list"})
        a = next(x for x in listed["data"] if x["id"] == "tog01")
        assert not a["enabled"]

        _send(sock_path, {"cmd": "enable", "id": "tog01"})
        listed = _send(sock_path, {"cmd": "list"})
        a = next(x for x in listed["data"] if x["id"] == "tog01")
        assert a["enabled"]

    def test_snooze_bumps_next_fire(self, daemon):
        _, sock_path = daemon
        next_fire = (datetime.now() + timedelta(seconds=60)).isoformat()
        _send(sock_path, {
            "cmd": "add", "id": "snz01", "time": "08:00", "label": "Snooze me",
            "repeat": "daily", "snooze_enabled": True, "snooze_minutes": 5,
            "next_fire": next_fire,
        })
        before = datetime.now()
        resp = _send(sock_path, {"cmd": "snooze", "id": "snz01"})
        assert resp["ok"]
        listed = _send(sock_path, {"cmd": "list"})
        a = next(x for x in listed["data"] if x["id"] == "snz01")
        new_nf = datetime.fromisoformat(a["next_fire"])
        assert new_nf > before + timedelta(minutes=4)

    def test_persistence_survives_daemon_restart(self, tmp_path, monkeypatch):
        """Alarms written to JSON survive daemon process restart."""
        monkeypatch.setenv("ALARM_CLOCK_STATE_DIR", str(tmp_path))
        import importlib
        import alarm.models as m

        # Save originals before reloading so we can restore class identity.
        _orig_alarm = m.Alarm
        _orig_state_store = m.StateStore

        importlib.reload(m)
        import alarm.daemon as d
        importlib.reload(d)

        store = m.StateStore()
        now = datetime.now()
        alarm = m.Alarm(
            id="persist01", time="07:00", label="Persistent",
            repeat="daily", snooze_enabled=True, snooze_minutes=5,
            enabled=True, next_fire=now + timedelta(hours=1), created_at=now,
        )
        store.save([alarm])

        loaded = store.load()
        assert len(loaded) == 1
        assert loaded[0].id == "persist01"

        # Restore module to its original state.
        os.environ.pop("ALARM_CLOCK_STATE_DIR", None)
        importlib.reload(m)
        importlib.reload(d)

        # Put original class objects back so other tests get consistent types.
        m.Alarm = _orig_alarm
        m.StateStore = _orig_state_store
