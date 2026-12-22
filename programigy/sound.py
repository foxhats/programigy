"""Small sound effects, made from scratch the first time the game runs."""

import array
import math
import random
import shutil
import subprocess
import time
import wave

from . import config

RATE = 32_000

# name: (notes in Hz, seconds per note, loudness, seconds before it can repeat)
SOUNDS = {
    "crit": ((1760,), 0.035, 0.25, 2.5),
    "finisher": ((220, 330), 0.05, 0.6, 1.0),
    "loot": ((880, 1175), 0.07, 0.6, 6.0),
    "legendary": ((784, 988, 1175, 1568, 1976), 0.09, 0.9, 4.0),
    "level": ((523, 659, 784), 0.08, 0.7, 6.0),
    "boss": ((196, 262, 392), 0.09, 0.8, 10.0),
    "ready": ((988, 1319), 0.10, 0.6, 2.0),
    "right": ((659, 880, 1319), 0.08, 0.9, 0.2),
    "wrong": ((330, 294), 0.12, 0.5, 0.2),
    "egg": ((1047, 1319, 1047, 1568), 0.06, 0.8, 1.0),
    "big": ((392, 523, 659, 784, 1047), 0.11, 1.0, 2.0),
}
MIN_GAP = 0.12          # seconds between any two sounds
MAX_PLAYING = 3


def _make(path, notes, length, loudness):
    samples = array.array("h")
    noise = random.Random(0)
    for n, note in enumerate(notes):
        count = int(RATE * length * (2.5 if n == len(notes) - 1 else 1))
        for i in range(count):
            fade = min(1, i / 60) * (1 - i / count) ** 2
            angle = 2 * math.pi * note * i / RATE
            tone = math.sin(angle) + 0.3 * math.sin(2 * angle) + 0.1 * math.sin(3 * angle)
            samples.append(int(32767 * 0.5 * loudness * fade * (tone / 1.4 + noise.uniform(-0.01, 0.01))))
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.tobytes())


class Sounds:
    def __init__(self, folder, clock=time.monotonic):
        self.folder, self.clock = folder / "sounds", clock
        self.muted = False
        self._last, self._last_any, self._playing = {}, -1.0, []
        self._command = None
        if config.SOUND:
            volume = min(1.0, max(0.0, config.VOLUME))
            if shutil.which("pw-play"):
                # LC_ALL=C because pw-play reads 0.35 as 0 where decimals use a comma.
                # The role is ours alone because the volume is remembered for the whole
                # role, and the default one, Music, is shared with other players.
                self._command = ["env", "LC_ALL=C", "pw-play", "--media-role=Programigy",
                                 f"--volume={volume:.2f}"]
            elif shutil.which("paplay"):
                self._command = ["paplay", f"--volume={int(65536 * volume)}"]
        if self._command:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                for name, (notes, length, loudness, _) in SOUNDS.items():
                    if not (self.folder / f"{name}.wav").exists():
                        _make(self.folder / f"{name}.wav", notes, length, loudness)
            except OSError:
                self._command = None

    def play(self, name):
        now = self.clock()
        self._playing = [p for p in self._playing if p.poll() is None]
        if (self.muted or not self._command or len(self._playing) >= MAX_PLAYING
                or now - self._last_any < MIN_GAP
                or now - self._last.get(name, -99) < SOUNDS[name][3]):
            return
        self._last[name] = self._last_any = now
        try:
            self._playing.append(subprocess.Popen(
                [*self._command, str(self.folder / f"{name}.wav")],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except OSError:
            self._command = None

    def on_event(self, kind, text, data):
        if kind == "crit":
            if config.CRIT_SOUND:
                self.play("crit")
        elif kind == "loot":
            if data["rarity"] >= 4:
                self.play("legendary")
            elif data["rarity"] >= 2:
                self.play("loot")
        elif kind in ("quest", "achievement", "overdrive", "mastery"):
            self.play("level")
        elif kind == "refactor":
            self.play("big")
        elif kind in ("codecheck_ready", "content"):
            self.play("ready")
        elif kind == "pet":
            self.play("egg")
        elif kind in SOUNDS:
            self.play(kind)
