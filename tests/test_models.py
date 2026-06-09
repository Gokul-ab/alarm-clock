import pytest
from datetime import datetime
from alarm.models import Alarm, parse_time, parse_interval


class TestParseTime:
    def test_24h_padded(self):
        assert parse_time("07:30") == "07:30"

    def test_24h_unpadded(self):
        assert parse_time("7:30") == "07:30"

    def test_midnight_24h(self):
        assert parse_time("00:00") == "00:00"

    def test_am_morning(self):
        assert parse_time("7:30am") == "07:30"

    def test_pm(self):
        assert parse_time("7:30pm") == "19:30"

    def test_12am_is_midnight(self):
        assert parse_time("12:00am") == "00:00"

    def test_12pm_is_noon(self):
        assert parse_time("12:00pm") == "12:00"

    def test_invalid_hour_raises(self):
        with pytest.raises(ValueError, match="Invalid time"):
            parse_time("25:00")

    def test_invalid_format_raises(self):
        with pytest.raises(ValueError):
            parse_time("not-a-time")

    def test_invalid_minute_raises(self):
        with pytest.raises(ValueError):
            parse_time("07:60")

    def test_13am_raises(self):
        with pytest.raises(ValueError, match="Invalid time"):
            parse_time("13:30am")


class TestParseInterval:
    def test_once(self):
        assert parse_interval("once") == "once"

    def test_daily(self):
        assert parse_interval("daily") == "daily"

    def test_weekdays(self):
        assert parse_interval("weekdays") == "weekdays"

    def test_weekends(self):
        assert parse_interval("weekends") == "weekends"

    def test_single_day(self):
        assert parse_interval("mon") == "mon"

    def test_multiple_days(self):
        assert parse_interval("mon,wed,fri") == "mon,wed,fri"

    def test_every_minutes(self):
        assert parse_interval("every 30m") == "every 30m"

    def test_every_hours(self):
        assert parse_interval("every 2h") == "every 2h"

    def test_invalid_raises(self):
        with pytest.raises(ValueError, match="Unknown repeat"):
            parse_interval("biweekly")

    def test_unknown_day_raises(self):
        with pytest.raises(ValueError):
            parse_interval("xyz")


def make_alarm(**overrides):
    defaults = dict(
        id="abc123",
        time="07:30",
        label="Test alarm",
        repeat="once",
        snooze_enabled=True,
        snooze_minutes=5,
        enabled=True,
        next_fire=datetime(2026, 6, 10, 7, 30),
        created_at=datetime(2026, 6, 10, 0, 0),
    )
    defaults.update(overrides)
    return Alarm(**defaults)


class TestSerialization:
    def test_round_trip(self):
        a = make_alarm()
        assert Alarm.from_dict(a.to_dict()) == a

    def test_disabled_alarm_round_trip(self):
        a = make_alarm(enabled=False, snooze_enabled=False)
        assert Alarm.from_dict(a.to_dict()) == a


class TestComputeNextFire:
    # 2026-06-10 is a Wednesday (weekday=2)
    # 2026-06-12 is a Friday (weekday=4)
    # 2026-06-08 is a Monday (weekday=0)

    def test_once_alarm_before_time_fires_today(self):
        now = datetime(2026, 6, 10, 6, 0)   # Wed 06:00
        a = make_alarm(time="07:30", repeat="once")
        assert a.compute_next_fire(now) == datetime(2026, 6, 10, 7, 30)

    def test_once_alarm_after_time_fires_tomorrow(self):
        now = datetime(2026, 6, 10, 8, 0)   # Wed 08:00, past 07:30
        a = make_alarm(time="07:30", repeat="once")
        assert a.compute_next_fire(now) == datetime(2026, 6, 11, 7, 30)

    def test_daily_before_time(self):
        now = datetime(2026, 6, 10, 6, 0)
        a = make_alarm(time="07:30", repeat="daily")
        assert a.compute_next_fire(now) == datetime(2026, 6, 10, 7, 30)

    def test_daily_after_time(self):
        now = datetime(2026, 6, 10, 8, 0)
        a = make_alarm(time="07:30", repeat="daily")
        assert a.compute_next_fire(now) == datetime(2026, 6, 11, 7, 30)

    def test_weekdays_same_day_before_time(self):
        now = datetime(2026, 6, 10, 6, 0)   # Wed 06:00
        a = make_alarm(time="07:30", repeat="weekdays")
        assert a.compute_next_fire(now) == datetime(2026, 6, 10, 7, 30)

    def test_weekdays_same_day_after_time_advances_to_next_weekday(self):
        now = datetime(2026, 6, 10, 8, 0)   # Wed 08:00
        a = make_alarm(time="07:30", repeat="weekdays")
        result = a.compute_next_fire(now)
        assert result == datetime(2026, 6, 11, 7, 30)   # Thursday
        assert result.weekday() == 3

    def test_weekdays_from_friday_evening_jumps_to_monday(self):
        now = datetime(2026, 6, 12, 20, 0)  # Friday 20:00
        a = make_alarm(time="07:30", repeat="weekdays")
        result = a.compute_next_fire(now)
        assert result.weekday() == 0   # Monday
        assert result == datetime(2026, 6, 15, 7, 30)

    def test_weekends_from_friday_goes_to_saturday(self):
        now = datetime(2026, 6, 12, 8, 0)   # Friday 08:00
        a = make_alarm(time="09:00", repeat="weekends")
        result = a.compute_next_fire(now)
        assert result.weekday() == 5   # Saturday
        assert result == datetime(2026, 6, 13, 9, 0)

    def test_weekends_from_sunday_evening_goes_to_next_saturday(self):
        now = datetime(2026, 6, 14, 20, 0)  # Sunday 20:00 (weekday=6)
        a = make_alarm(time="09:00", repeat="weekends")
        result = a.compute_next_fire(now)
        assert result.weekday() == 5   # Saturday
        assert result == datetime(2026, 6, 20, 9, 0)

    def test_specific_single_day(self):
        now = datetime(2026, 6, 8, 8, 0)    # Monday 08:00
        a = make_alarm(time="07:30", repeat="wed")
        result = a.compute_next_fire(now)
        assert result.weekday() == 2   # Wednesday
        assert result == datetime(2026, 6, 10, 7, 30)

    def test_specific_multiple_days(self):
        now = datetime(2026, 6, 10, 8, 0)   # Wednesday 08:00
        a = make_alarm(time="07:30", repeat="mon,wed,fri")
        result = a.compute_next_fire(now)
        assert result.weekday() == 4   # Friday
        assert result == datetime(2026, 6, 12, 7, 30)

    def test_every_30m(self):
        now = datetime(2026, 6, 10, 8, 0, 0)
        a = make_alarm(repeat="every 30m")
        assert a.compute_next_fire(now) == datetime(2026, 6, 10, 8, 30, 0)

    def test_every_2h(self):
        now = datetime(2026, 6, 10, 8, 0, 0)
        a = make_alarm(repeat="every 2h")
        assert a.compute_next_fire(now) == datetime(2026, 6, 10, 10, 0, 0)

    def test_every_crosses_midnight(self):
        now = datetime(2026, 6, 10, 23, 50, 0)
        a = make_alarm(repeat="every 30m")
        result = a.compute_next_fire(now)
        assert result == datetime(2026, 6, 11, 0, 20, 0)


class TestStateStore:
    def test_load_empty_when_no_file(self, tmp_path):
        from alarm.models import StateStore
        store = StateStore(tmp_path / "alarms.json")
        assert store.load() == []

    def test_save_and_load_round_trip(self, tmp_path):
        from alarm.models import StateStore
        store = StateStore(tmp_path / "alarms.json")
        a = make_alarm()
        store.save([a])
        loaded = store.load()
        assert len(loaded) == 1
        assert loaded[0] == a

    def test_save_multiple(self, tmp_path):
        from alarm.models import StateStore
        store = StateStore(tmp_path / "alarms.json")
        alarms = [make_alarm(id="aaa111"), make_alarm(id="bbb222", label="Second")]
        store.save(alarms)
        loaded = store.load()
        assert len(loaded) == 2
        assert {a.id for a in loaded} == {"aaa111", "bbb222"}

    def test_save_empty_clears_file(self, tmp_path):
        from alarm.models import StateStore
        store = StateStore(tmp_path / "alarms.json")
        store.save([make_alarm()])
        store.save([])
        assert store.load() == []
