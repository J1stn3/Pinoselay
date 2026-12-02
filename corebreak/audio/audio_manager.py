"""Generated tones. The match stays playable when no audio device exists."""

from __future__ import annotations

import math
import wave
from array import array

import pygame

from corebreak.core.settings_manager import SettingsManager
from corebreak.utilities.logger import get_logger
from corebreak.utilities.paths import asset_dir, user_data_root

log = get_logger("corebreak.audio")


class AudioManager:
    def __init__(self, settings: SettingsManager) -> None:
        self.settings = settings
        self.enabled = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.current_track = ""
        try:
            pygame.mixer.init(22050, -16, 1, 512)
            pygame.mixer.set_num_channels(16)
            self.enabled = True
        except pygame.error as exc:
            log.warning("Audio disabled: %s", exc)
            return
        specs = {
            "ui": (660, 40, 0.2, "sine"),
            "shoot": (880, 50, 0.18, "square"),
            "hit": (180, 70, 0.22, "square"),
            "core_pickup": (520, 120, 0.24, "sine"),
            "core_deliver": (740, 180, 0.28, "sine"),
            "down": (110, 180, 0.25, "square"),
            "go": (990, 90, 0.22, "sine"),
            "ability": (440, 90, 0.2, "square"),
        }
        folder = asset_dir() / "sound_effects"
        for name, (freq, ms, volume, kind) in specs.items():
            path = folder / f"{name}.wav"
            try:
                if path.exists():
                    self.sounds[name] = pygame.mixer.Sound(str(path))
                else:
                    self.sounds[name] = _tone(freq, ms, volume, kind)
            except pygame.error:
                log.warning("Could not create sound %s", name)
        self._write_music()
        self.apply()

    def apply(self) -> None:
        if not self.enabled:
            return
        audio = self.settings.audio()
        volume = 0 if audio["muted"] else audio["master"] * audio["music"]
        pygame.mixer.music.set_volume(volume)

    def play(self, name: str, category: str = "sfx") -> None:
        if not self.enabled or name not in self.sounds:
            return
        audio = self.settings.audio()
        if audio["muted"]:
            return
        group = audio["ui"] if category == "ui" else audio["sfx"]
        channel = pygame.mixer.find_channel(True)
        if channel is None:
            return
        channel.set_volume(audio["master"] * group)
        channel.play(self.sounds[name])

    def loop(self, track: str) -> None:
        if not self.enabled or track == self.current_track:
            return
        bundled = asset_dir() / "music" / f"{track}.wav"
        path = bundled if bundled.exists() else user_data_root() / "exports" / f"{track}.wav"
        if not path.exists():
            return
        try:
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.play(-1)
            self.current_track = track
            self.apply()
        except pygame.error as exc:
            log.warning("Music skipped: %s", exc)

    def stop_music(self) -> None:
        if self.enabled:
            pygame.mixer.music.stop()
            self.current_track = ""

    def _write_music(self) -> None:
        folder = user_data_root() / "exports"
        folder.mkdir(parents=True, exist_ok=True)
        for name, notes in {
            "menu": (220, 247, 294, 247, 196, 247, 330, 294),
            "match": (196, 233, 196, 175, 233, 196, 147, 175),
        }.items():
            path = folder / f"{name}.wav"
            if path.exists():
                continue
            samples = array("h")
            rate = 22050
            for note in notes:
                count = int(rate * 0.28)
                for index in range(count):
                    env = min(1.0, index / 200, (count - index) / 400)
                    value = math.sin(2 * math.pi * note * index / rate) * env * 0.18
                    samples.append(int(value * 32767))
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(rate)
                handle.writeframes(samples.tobytes())


def _tone(freq: float, ms: int, volume: float, kind: str) -> pygame.mixer.Sound:
    rate = 22050
    count = max(1, int(rate * ms / 1000))
    frames = array("h")
    for index in range(count):
        env = min(1.0, index / 30, (count - index) / 50)
        if kind == "square":
            sample = 1.0 if math.sin(2 * math.pi * freq * index / rate) >= 0 else -1.0
        else:
            sample = math.sin(2 * math.pi * freq * index / rate)
        frames.append(int(max(-32767, min(32767, sample * env * volume * 32767))))
    return pygame.mixer.Sound(buffer=frames.tobytes())
