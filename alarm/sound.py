import sys
from pathlib import Path

ASSETS_DIR = Path(__file__).parent / "assets"
DEFAULT_BEEP = ASSETS_DIR / "beep.wav"

try:
    from playsound import playsound as _playsound
except ImportError:
    _playsound = None


def playsound(path: str) -> None:
    if _playsound is None:
        raise RuntimeError("playsound not installed")
    _playsound(path)


def ring_bell() -> None:
    sys.stdout.write("\a")
    sys.stdout.flush()


def play_sound(path: str | None = None) -> None:
    target = Path(path) if path else DEFAULT_BEEP
    try:
        playsound(str(target))
    except Exception:
        ring_bell()
