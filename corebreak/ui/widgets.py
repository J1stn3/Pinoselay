"""Reusable interface controls."""

from __future__ import annotations

import pygame

from corebreak.ui.theme import (
    ACCENT,
    BORDER,
    CORE,
    ELEVATED,
    HEALTH,
    MUTED,
    PANEL,
    TEXT,
    animations_on,
    blit_text,
    chamfer,
    drop_shadow,
    mix,
)


class Button:
    def __init__(self, rect: pygame.Rect, text: str, callback, role: str = "heading") -> None:
        self.rect = pygame.Rect(rect)
        self.text = text
        self.callback = callback
        self.role = role
        self.enabled = True
        self.hover = False
        self.pressed = False
        self.icon = None
        self._heat = 0.0
        self._tick = 0

    def event(self, event: pygame.event.Event) -> bool:
        if not self.enabled:
            self.hover = False
            return False
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.rect.collidepoint(event.pos):
            self.pressed = True
            return True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            activate = self.pressed and self.rect.collidepoint(event.pos)
            self.pressed = False
            if activate:
                self.callback()
                return True
        return False

    def _approach(self, target: float, app) -> float:
        if not self.enabled or not animations_on(app):
            self._heat = target
            return target
        now = pygame.time.get_ticks()
        elapsed = min(0.05, max(0.0, (now - self._tick) / 1000))
        self._tick = now
        self._heat += (target - self._heat) * min(1.0, elapsed * 12)
        if abs(target - self._heat) < 0.02:
            self._heat = target
        return self._heat

    def draw(self, surface: pygame.Surface, app) -> None:
        marked = bool(getattr(self, "marked", False))
        heat = 0.0 if not self.enabled else self._approach(1.0 if self.hover or self.pressed or marked else 0.0, app)
        if not self.enabled:
            fill, border = (22, 30, 42), BORDER
        else:
            hot = (16, 32, 48) if self.pressed else (42, 78, 108) if marked else (32, 68, 96)
            fill = mix(ELEVATED, hot, heat)
            border = mix(BORDER, CORE if marked else ACCENT, max(heat, 1.0 if marked else 0.0))
        if self.enabled:
            drop_shadow(surface, self.rect)
        chamfer(surface, self.rect, fill, border, 7, 2 if heat > 0.4 or marked else 1)
        pygame.draw.line(surface, mix((48, 70, 92), (186, 230, 253), heat * 0.7), (self.rect.x + 14, self.rect.y + 2), (self.rect.right - 14, self.rect.y + 2))
        rail = 8 + int((self.rect.height - 18) * heat)
        pygame.draw.line(surface, border, (self.rect.x + 8, self.rect.centery - rail // 2), (self.rect.x + 8, self.rect.centery + rail // 2), 2)
        color = TEXT if self.enabled else MUTED
        text_rect = self.rect
        if self.icon is not None and self.enabled:
            surface.blit(self.icon, (self.rect.x + 16, self.rect.centery - self.icon.get_height() // 2))
            text_rect = pygame.Rect(self.rect.x + self.icon.get_width() + 8, self.rect.y, self.rect.width - self.icon.get_width() - 12, self.rect.height)
        label = app.text(self.text, 18 if self.icon is not None else 20, color, self.role)
        clip = surface.get_clip()
        surface.set_clip(text_rect.inflate(-8, 0))
        blit_text(surface, label, text_rect)
        surface.set_clip(clip)


class Toggle:
    def __init__(self, rect: pygame.Rect, label: str, getter, setter) -> None:
        self.rect = pygame.Rect(rect)
        self.label = label
        self.getter = getter
        self.setter = setter

    def event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.rect.collidepoint(event.pos):
            self.setter(not self.getter())
            return True
        return False

    def draw(self, surface: pygame.Surface, app) -> None:
        enabled = bool(self.getter())
        chamfer(surface, self.rect, PANEL, ACCENT if enabled else BORDER, 6)
        blit_text(surface, app.text(self.label, 18, TEXT, "body"), self.rect, "left")
        pill = pygame.Rect(self.rect.right - 46, self.rect.centery - 8, 34, 16)
        pygame.draw.rect(surface, (12, 28, 24) if enabled else (28, 20, 24), pill, border_radius=8)
        pygame.draw.rect(surface, HEALTH if enabled else MUTED, pill, 1, border_radius=8)
        knob = pygame.Rect(pill.right - 14, pill.y + 2, 12, 12) if enabled else pygame.Rect(pill.x + 2, pill.y + 2, 12, 12)
        pygame.draw.rect(surface, HEALTH if enabled else MUTED, knob, border_radius=6)


class Slider:
    def __init__(self, rect: pygame.Rect, label: str, getter, setter) -> None:
        self.rect = pygame.Rect(rect)
        self.label = label
        self.getter = getter
        self.setter = setter
        self.dragging = False

    def event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.rect.collidepoint(event.pos):
            self.dragging = True
            self._set_from(event.pos[0])
            return True
        if event.type == pygame.MOUSEMOTION and self.dragging:
            self._set_from(event.pos[0])
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging = False
        return False

    def _set_from(self, x: int) -> None:
        span = max(1, self.rect.width - 24)
        self.setter(max(0.0, min(1.0, (x - self.rect.x - 12) / span)))

    def draw(self, surface: pygame.Surface, app) -> None:
        chamfer(surface, self.rect, PANEL, BORDER, 6)
        track = pygame.Rect(self.rect.x + 12, self.rect.centery + 4, self.rect.width - 24, 6)
        pygame.draw.rect(surface, (12, 20, 32), track, border_radius=3)
        amount = max(0.0, min(1.0, float(self.getter())))
        fill = track.copy()
        fill.width = max(6, int(track.width * amount))
        pygame.draw.rect(surface, ACCENT, fill, border_radius=3)
        knob_x = track.x + int(track.width * amount)
        pygame.draw.circle(surface, TEXT, (knob_x, track.centery + 1), 6)
        pygame.draw.circle(surface, ACCENT, (knob_x, track.centery + 1), 3)
        surface.blit(app.text(f"{self.label} {int(amount * 100)}%", 16, TEXT, "body"), (self.rect.x + 12, self.rect.y + 6))


class Dropdown:
    """One closed control. The choices open under it instead of sitting beside it as more buttons."""

    def __init__(self, rect: pygame.Rect, label: str, options, getter, setter) -> None:
        self.rect = pygame.Rect(rect)
        self.label = label
        self.options = options
        self.getter = getter
        self.setter = setter
        self.open = False
        self.hover = False
        self.scroll = 0
        self.row_h = 28
        self.visible = 6

    def rows(self) -> list[tuple]:
        data = self.options() if callable(self.options) else self.options
        return list(data)

    def current_label(self) -> str:
        value = self.getter()
        for key, label in self.rows():
            if key == value:
                return str(label)
        return self.label

    def menu_rect(self, count: int) -> pygame.Rect:
        height = min(count, self.visible) * self.row_h
        if self.rect.bottom + height + 8 > 600 and self.rect.y - height > 90:
            return pygame.Rect(self.rect.x, self.rect.y - height - 2, self.rect.width, height)
        return pygame.Rect(self.rect.x, self.rect.bottom + 2, self.rect.width, height)

    def event(self, event: pygame.event.Event) -> bool:
        rows = self.rows()
        menu = self.menu_rect(len(rows))
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(event.pos) or (self.open and menu.collidepoint(event.pos))
            return False
        if event.type == pygame.MOUSEWHEEL and self.open:
            if menu.collidepoint(pygame.mouse.get_pos()) or self.rect.collidepoint(pygame.mouse.get_pos()):
                self.scroll = max(0, min(max(0, len(rows) - self.visible), self.scroll - event.y))
                return True
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return False
        if self.rect.collidepoint(event.pos):
            self.open = not self.open
            if self.open:
                self.scroll = 0
            return True
        if self.open and menu.collidepoint(event.pos):
            index = self.scroll + (event.pos[1] - menu.y) // self.row_h
            if 0 <= index < len(rows):
                self.setter(rows[index][0])
            self.open = False
            return True
        if self.open:
            self.open = False
        return False

    def draw(self, surface: pygame.Surface, app) -> None:
        hot = self.open or self.hover
        if hot:
            drop_shadow(surface, self.rect)
        chamfer(surface, self.rect, (24, 52, 74) if hot else ELEVATED, ACCENT if hot else BORDER, 7, 2 if self.open else 1)
        pygame.draw.line(surface, ACCENT if hot else BORDER, (self.rect.x + 10, self.rect.y + 8), (self.rect.x + 10, self.rect.bottom - 8), 2)
        value = self.current_label()
        shown = f"{self.label}  {value}" if value != self.label else value
        if len(shown) * 8 > self.rect.width - 36:
            shown = value
        label = app.text(shown, 16, TEXT, "heading")
        clip = surface.get_clip()
        surface.set_clip(pygame.Rect(self.rect.x + 16, self.rect.y, self.rect.width - 34, self.rect.height))
        surface.blit(label, (self.rect.x + 18, self.rect.centery - label.get_height() // 2))
        surface.set_clip(clip)
        tip = self.rect.right - 16
        if self.open:
            pygame.draw.polygon(surface, ACCENT, ((tip - 6, self.rect.centery + 3), (tip + 2, self.rect.centery + 3), (tip - 2, self.rect.centery - 3)))
        else:
            pygame.draw.polygon(surface, ACCENT, ((tip - 6, self.rect.centery - 2), (tip + 2, self.rect.centery - 2), (tip - 2, self.rect.centery + 4)))

    def draw_menu(self, surface: pygame.Surface, app) -> None:
        rows = self.rows()
        if not rows:
            return
        menu = self.menu_rect(len(rows))
        chamfer(surface, menu, (8, 13, 22), ACCENT, 6)
        chosen = self.getter()
        mouse = pygame.mouse.get_pos()
        start = self.scroll
        for offset, (key, label) in enumerate(rows[start : start + self.visible]):
            row = pygame.Rect(menu.x + 4, menu.y + offset * self.row_h + 2, menu.width - 8, self.row_h - 2)
            if key == chosen or row.collidepoint(mouse):
                pygame.draw.rect(surface, (24, 52, 74), row, border_radius=4)
                pygame.draw.rect(surface, ACCENT if key == chosen else BORDER, (row.x, row.y + 4, 2, row.height - 8))
            surface.blit(app.text(str(label), 16, TEXT, "body"), (row.x + 10, row.centery - 8))


class TextInput:
    def __init__(self, rect: pygame.Rect, value: str = "", limit: int = 16, secret: bool = False) -> None:
        self.rect = pygame.Rect(rect)
        self.value = value
        self.limit = limit
        self.secret = secret
        self.focused = False

    def event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.focused = self.rect.collidepoint(event.pos)
            return self.focused
        if not self.focused or event.type != pygame.KEYDOWN:
            return False
        if event.key == pygame.K_BACKSPACE:
            self.value = self.value[:-1]
        elif event.key in (pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_TAB):
            return False
        elif event.unicode and len(self.value) < self.limit:
            self.value += event.unicode
        return True

    def draw(self, surface: pygame.Surface, app) -> None:
        chamfer(surface, self.rect, (8, 13, 22), ACCENT if self.focused else BORDER, 6)
        shown = "*" * len(self.value) if self.secret else self.value
        caret = "|" if self.focused and (pygame.time.get_ticks() // 450) % 2 == 0 else ""
        surface.blit(app.text(shown + caret or " ", 20, TEXT, "body"), (self.rect.x + 12, self.rect.centery - 10))


def draw_widgets(surface: pygame.Surface, widgets, app) -> None:
    open_menus = []
    pointing = False
    for widget in widgets:
        widget.draw(surface, app)
        if getattr(widget, "hover", False) or getattr(widget, "open", False) or getattr(widget, "focused", False):
            pointing = True
        if getattr(widget, "open", False):
            open_menus.append(widget)
    for widget in open_menus:
        widget.draw_menu(surface, app)
    try:
        pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if pointing else pygame.SYSTEM_CURSOR_ARROW)
    except pygame.error:
        return None


def handle_widgets(widgets, event: pygame.event.Event, app=None) -> bool:
    opened = [widget for widget in widgets if getattr(widget, "open", False)]
    ordered = opened + [widget for widget in widgets if widget not in opened]
    for widget in ordered:
        if widget.event(event):
            clicked = isinstance(widget, Button) and event.type == pygame.MOUSEBUTTONUP
            toggled = isinstance(widget, Toggle) and event.type == pygame.MOUSEBUTTONDOWN
            picked = isinstance(widget, Dropdown) and event.type == pygame.MOUSEBUTTONDOWN
            if app is not None and (clicked or toggled or picked):
                app.audio.play("ui", "ui")
            return True
    return False
