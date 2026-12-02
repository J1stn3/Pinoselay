"""Keyboard and mouse actions with separate contexts for menus, play, and chat."""

from __future__ import annotations

import pygame

from corebreak.core.settings_manager import SettingsManager


class InputManager:
    def __init__(self, settings: SettingsManager) -> None:
        self.settings = settings
        self.context = "menu"
        self.down: set[str] = set()
        self.pressed: set[str] = set()
        self.released: set[str] = set()
        self.mouse_down: set[int] = set()
        self.mouse_pressed: set[int] = set()
        self.mouse = (0, 0)
        self.text = ""
        self.rebind: str | None = None

    def begin_frame(self, events: list[pygame.event.Event]) -> None:
        self.pressed.clear()
        self.released.clear()
        self.mouse_pressed.clear()
        self.text = ""
        self.mouse = pygame.mouse.get_pos()
        for event in events:
            if event.type == pygame.KEYDOWN:
                name = pygame.key.name(event.key)
                self.pressed.add(name)
                self.down.add(name)
                if event.unicode and event.key not in (pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_TAB):
                    self.text += event.unicode
            elif event.type == pygame.KEYUP:
                name = pygame.key.name(event.key)
                self.released.add(name)
                self.down.discard(name)
            elif event.type == pygame.MOUSEBUTTONDOWN:
                self.mouse_pressed.add(event.button)
                self.mouse_down.add(event.button)
            elif event.type == pygame.MOUSEBUTTONUP:
                self.mouse_down.discard(event.button)

    def binding(self, action: str) -> str:
        return self.settings.bindings().get(action, "")

    def _source(self, action: str, kind: str) -> bool:
        binding = self.binding(action)
        if binding == "mouse1":
            return 1 in (self.mouse_pressed if kind == "pressed" else self.mouse_down)
        if binding == "mouse2":
            return 3 in (self.mouse_pressed if kind == "pressed" else self.mouse_down)
        if kind == "pressed":
            return binding in self.pressed
        if kind == "released":
            return binding in self.released
        return binding in self.down

    def action(self, name: str, kind: str = "down") -> bool:
        gameplay = name not in ("pause", "fullscreen", "chat", "scoreboard")
        if gameplay and self.context != "game":
            return False
        if name == "chat" and self.context not in ("game", "chat"):
            return False
        return self._source(name, kind)

    def capture_rebind(self, key_name: str) -> str | None:
        if self.rebind is None:
            return None
        if key_name in ("mouse1", "mouse2"):
            message = self.settings.set_binding(self.rebind, key_name)
        else:
            message = self.settings.set_binding(self.rebind, key_name)
        if message is None:
            self.rebind = None
        return message
