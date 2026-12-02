"""Write bundled pixel art and synthesized audio. Safe to run again."""

from __future__ import annotations

import math
import os
import sys
import wave
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from corebreak.core.sprites import SpriteBank
from corebreak.maps.layouts import write_maps
from corebreak.utilities.paths import asset_dir, config_dir

TILE_NAMES = {
    ".": "floor",
    "#": "wall",
    "B": "blue_base",
    "R": "red_base",
    "C": "core_pad",
    "Z": "zone",
    "I": "ice",
    "D": "door",
    "~": "hazard",
}
SOUNDS = {
    "ui": (660, 40, 0.2, "sine"),
    "shoot": (880, 50, 0.18, "square"),
    "hit": (180, 70, 0.22, "square"),
    "core_pickup": (520, 120, 0.24, "sine"),
    "core_deliver": (740, 180, 0.28, "sine"),
    "down": (110, 180, 0.25, "square"),
    "go": (990, 90, 0.22, "sine"),
    "ability": (440, 90, 0.2, "square"),
}
MUSIC = {
    "menu": (220, 247, 294, 247, 196, 247, 330, 294, 220, 196, 247, 330),
    "match": (196, 233, 196, 175, 233, 196, 147, 175, 196, 147, 175, 233),
}


def _tone(freq: float, ms: int, volume: float, kind: str) -> array:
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
    return frames


def _write_wav(path, frames: array, rate: int = 22050) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames.tobytes())


def _music(notes: tuple[int, ...]) -> array:
    rate = 22050
    frames = array("h")
    for note in notes:
        count = int(rate * 0.28)
        for index in range(count):
            env = min(1.0, index / 200, (count - index) / 400)
            value = math.sin(2 * math.pi * note * index / rate) * env * 0.18
            frames.append(int(value * 32767))
    return frames


def main() -> None:
    write_maps(config_dir() / "maps")
    pygame.init()
    pygame.display.set_mode((64, 64))
    bank = SpriteBank()
    bank.tiles.clear()
    bank.robots.clear()
    bank.portraits.clear()
    bank._build_tiles()
    bank._build_core()
    bank._build_logo()
    root = asset_dir()
    for folder in ("tiles", "sprites", "portraits", "branding", "sound_effects", "music"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for char, name in TILE_NAMES.items():
        pygame.image.save(bank.tiles[char], str(root / "tiles" / f"{name}.png"))
    pygame.image.save(bank.core, str(root / "sprites" / "core.png"))
    pygame.image.save(bank.logo, str(root / "branding" / "logo.png"))
    for character_id in ("volt", "titan", "phantom", "pulse", "forge", "nova"):
        for side in (0, 1):
            for skin in ("standard", "protocol"):
                surface = bank.robot(character_id, side if side == 1 else 0, skin)
                pygame.image.save(surface, str(root / "sprites" / f"{character_id}_{side}_{skin}.png"))
    for character_id in ("volt", "titan", "phantom", "pulse", "forge", "nova"):
        pygame.image.save(bank.portrait(character_id), str(root / "portraits" / f"{character_id}.png"))
    for name, spec in SOUNDS.items():
        _write_wav(root / "sound_effects" / f"{name}.wav", _tone(*spec))
    for name, notes in MUSIC.items():
        _write_wav(root / "music" / f"{name}.wav", _music(notes))
    print(f"Wrote art and audio under {root}")


if __name__ == "__main__":
    main()
