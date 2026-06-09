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
