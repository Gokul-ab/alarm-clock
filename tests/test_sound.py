from unittest.mock import patch, MagicMock
from pathlib import Path
import pytest


class TestPlaySound:
    def test_plays_default_beep_when_no_path_given(self):
        from alarm.sound import play_sound, DEFAULT_BEEP
        with patch("alarm.sound.playsound") as mock_ps:
            play_sound()
            mock_ps.assert_called_once_with(str(DEFAULT_BEEP))

    def test_plays_custom_path(self, tmp_path):
        from alarm.sound import play_sound
        custom = tmp_path / "custom.wav"
        custom.touch()
        with patch("alarm.sound.playsound") as mock_ps:
            play_sound(str(custom))
            mock_ps.assert_called_once_with(str(custom))

    def test_falls_back_to_bell_on_exception(self, capsys):
        from alarm.sound import play_sound
        with patch("alarm.sound.playsound", side_effect=Exception("no audio")):
            play_sound()
        # bell character written to stdout
        captured = capsys.readouterr()
        assert "\a" in captured.out

    def test_ring_bell_writes_bell_char(self, capsys):
        from alarm.sound import ring_bell
        ring_bell()
        assert "\a" in capsys.readouterr().out
