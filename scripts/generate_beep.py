"""Generate assets/beep.wav — run once during project setup."""
import math
import struct
import wave
from pathlib import Path

def generate(path: Path, duration: float = 0.5, freq: int = 880,
             sample_rate: int = 44100, volume: float = 0.4) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(sample_rate * duration)
    with wave.open(str(path), "w") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sample_rate)
        for i in range(n):
            t = i / sample_rate
            envelope = math.exp(-3 * t / duration)
            sample = int(volume * 32767 * envelope * math.sin(2 * math.pi * freq * t))
            f.writeframes(struct.pack("<h", sample))
    print(f"Generated {path}")

if __name__ == "__main__":
    generate(Path(__file__).parent.parent / "alarm" / "assets" / "beep.wav")
