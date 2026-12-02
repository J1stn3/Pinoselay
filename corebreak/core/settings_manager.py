"""JSON settings with validation, defaults, and safe replacement."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

from corebreak.constants import DEFAULT_RESOLUTION, SUPPORTED_RESOLUTIONS
from corebreak.utilities.logger import get_logger
from corebreak.utilities.paths import user_data_root

log = get_logger("corebreak.settings")

DEFAULT_BINDINGS = {
    "move_up": "w",
    "move_down": "s",
    "move_left": "a",
    "move_right": "d",
    "primary": "mouse1",
    "secondary": "mouse2",
    "ability_q": "q",
    "ability_e": "e",
    "ultimate": "r",
    "dash": "space",
    "interact": "f",
    "transfer": "g",
    "scoreboard": "tab",
    "pause": "escape",
    "chat": "return",
    "fullscreen": "f11",
}

PRESETS = {
    "low": {
        "fps_limit": 30,
        "screen_shake": False,
        "particles": False,
        "menu_animations": False,
        "minimap": False,
        "particle_budget": 0,
    },
    "medium": {
        "fps_limit": 60,
        "screen_shake": True,
        "particles": True,
        "menu_animations": True,
        "minimap": True,
        "particle_budget": 24,
    },
    "high": {
        "fps_limit": 60,
        "screen_shake": True,
        "particles": True,
        "menu_animations": True,
        "minimap": True,
        "particle_budget": 40,
    },
}


def _defaults() -> dict[str, dict]:
    return {
        "graphics": {
            "resolution": list(DEFAULT_RESOLUTION),
            "fullscreen": False,
            "preset": "medium",
            "fps_limit": 60,
            "show_fps": False,
            "ui_scale": 1.0,
            "screen_shake": True,
            "particles": True,
            "menu_animations": True,
            "minimap": True,
            "particle_budget": 24,
            "reduced_motion": False,
            "colorblind": False,
        },
        "audio": {"master": 0.8, "music": 0.45, "sfx": 0.8, "ui": 0.7, "muted": False},
        "controls": {"bindings": dict(DEFAULT_BINDINGS)},
        "preferences": {
            "last_character": "volt",
            "last_map": "reactor_zero",
            "skin": "standard",
            "tutorial_seen": False,
        },
    }


class SettingsManager:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (user_data_root() / "settings")
        self.root.mkdir(parents=True, exist_ok=True)
        self.data = _defaults()
        self.load()

    def load(self) -> None:
        defaults = _defaults()
        for name, default in defaults.items():
            path = self.root / f"{name}.json"
            loaded = self._read(path, default)
            if name == "controls":
                bindings = dict(DEFAULT_BINDINGS)
                raw = loaded.get("bindings", {})
                if isinstance(raw, dict):
                    for key in bindings:
                        value = raw.get(key)
                        if isinstance(value, str) and value:
                            bindings[key] = value
                loaded = {"bindings": bindings}
            else:
                merged = deepcopy(default)
                if isinstance(loaded, dict):
                    merged.update({k: v for k, v in loaded.items() if k in default})
                loaded = merged
            self.data[name] = loaded
        self._sanitize_graphics()

    def _read(self, path: Path, default: dict) -> dict:
        if not path.exists():
            return deepcopy(default)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("settings root must be an object")
            return payload
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            backup = path.with_suffix(".corrupt.json")
            try:
                path.replace(backup)
            except OSError:
                log.error("Could not quarantine corrupt settings %s", path)
            log.error("Reset %s after invalid JSON (%s)", path.name, exc)
            return deepcopy(default)

    def _sanitize_graphics(self) -> None:
        graphics = self.data["graphics"]
        resolution = graphics.get("resolution", list(DEFAULT_RESOLUTION))
        if (
            not isinstance(resolution, list)
            or len(resolution) != 2
            or tuple(resolution) not in SUPPORTED_RESOLUTIONS
        ):
            graphics["resolution"] = list(DEFAULT_RESOLUTION)
        fps = graphics.get("fps_limit", 60)
        if fps not in (30, 60, 120):
            graphics["fps_limit"] = 60
        try:
            scale = float(graphics.get("ui_scale", 1.0))
        except (TypeError, ValueError):
            scale = 1.0
        graphics["ui_scale"] = 0.85 if scale < 0.9 else 1.15 if scale > 1.1 else 1.0
        if graphics.get("preset") not in ("low", "medium", "high", "custom"):
            graphics["preset"] = "medium"
        for key in ("fullscreen", "show_fps", "screen_shake", "particles", "menu_animations", "minimap", "reduced_motion", "colorblind"):
            graphics[key] = bool(graphics.get(key))
        audio = self.data["audio"]
        for key in ("master", "music", "sfx", "ui"):
            try:
                audio[key] = max(0.0, min(1.0, float(audio.get(key, 0.8))))
            except (TypeError, ValueError):
                audio[key] = 0.8
        audio["muted"] = bool(audio.get("muted", False))

    def save(self) -> None:
        for name, payload in self.data.items():
            path = self.root / f"{name}.json"
            temporary = path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(temporary, path)

    def graphics(self) -> dict:
        return self.data["graphics"]

    def audio(self) -> dict:
        return self.data["audio"]

    def bindings(self) -> dict[str, str]:
        return self.data["controls"]["bindings"]

    def preferences(self) -> dict:
        return self.data["preferences"]

    def apply_preset(self, name: str) -> None:
        preset = PRESETS[name]
        self.data["graphics"].update(preset)
        self.data["graphics"]["preset"] = name

    def set_binding(self, action: str, key_name: str) -> str | None:
        bindings = self.bindings()
        if action not in bindings:
            return "Unknown action."
        if key_name in ("escape",) and action != "pause":
            return "Escape stays bound to pause."
        for other, bound in bindings.items():
            if other != action and bound == key_name:
                return f"Already used by {other.replace('_', ' ')}."
        bindings[action] = key_name
        return None

    def reset_bindings(self) -> None:
        self.data["controls"]["bindings"] = dict(DEFAULT_BINDINGS)
