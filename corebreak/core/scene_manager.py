"""Scene stack. Transitions are applied between frames so scenes never nest loops."""

from __future__ import annotations

from typing import Protocol


class Scene(Protocol):
    pauses_under: bool

    def enter(self) -> None: ...
    def exit(self) -> None: ...
    def handle_event(self, event: object) -> None: ...
    def update(self, dt: float) -> None: ...
    def render(self, screen: object) -> None: ...


class SceneManager:
    def __init__(self) -> None:
        self.current: Scene | None = None
        self.overlay: Scene | None = None
        self._pending: Scene | None = None
        self._pending_overlay: Scene | None = None
        self._pop_overlay = False
        self.arrived = False

    def set(self, scene: Scene) -> None:
        self._pending = scene
        self._pop_overlay = True
        self._pending_overlay = None

    def push_overlay(self, scene: Scene) -> None:
        self._pending_overlay = scene

    def pop_overlay(self) -> None:
        self._pop_overlay = True

    def apply(self) -> None:
        if self._pop_overlay and self.overlay is not None and self._pending_overlay is None:
            self.overlay.exit()
            self.overlay = None
        self._pop_overlay = False
        if self._pending is not None:
            if self.overlay is not None:
                self.overlay.exit()
                self.overlay = None
            if self.current is not None:
                self.current.exit()
            self.current = self._pending
            self._pending = None
            self.arrived = True
            self.current.enter()
        if self._pending_overlay is not None:
            if self.overlay is not None:
                self.overlay.exit()
            self.overlay = self._pending_overlay
            self._pending_overlay = None
            self.overlay.enter()

    def take_arrival(self) -> bool:
        arrived = self.arrived
        self.arrived = False
        return arrived

    def handle_event(self, event: object) -> None:
        target = self.overlay or self.current
        if target is not None:
            target.handle_event(event)

    def update(self, dt: float) -> None:
        if self.overlay is not None and self.current is not None and not self.overlay.pauses_under:
            self.current.update(dt)
            self.overlay.update(dt)
            return
        target = self.overlay or self.current
        if target is not None:
            target.update(dt)

    def render(self, screen: object) -> None:
        if self.current is not None:
            self.current.render(screen)
        if self.overlay is not None:
            self.overlay.render(screen)
