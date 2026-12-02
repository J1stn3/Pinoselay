"""Colors and chamfered tactical panels."""

from __future__ import annotations

import pygame

from corebreak.utilities.paths import asset_dir

BG = (8, 13, 22)
BG2 = (11, 17, 32)
SURFACE = (17, 24, 39)
PANEL = (24, 35, 56)
ELEVATED = (30, 45, 67)
BORDER = (43, 60, 82)
ACCENT = (56, 189, 248)
BLUE = (59, 130, 246)
RED = (239, 68, 68)
CORE = (250, 204, 21)
HEALTH = (34, 197, 94)
ENERGY = (6, 182, 212)
TEXT = (248, 250, 252)
MUTED = (148, 163, 184)
WARN = (245, 158, 11)
ERROR = (239, 68, 68)


_source: pygame.Surface | None = None
_source_ready = False
_covers: dict[tuple[int, int], pygame.Surface] = {}
_shades: dict[tuple[int, int, int], pygame.Surface] = {}
_headers: dict[int, pygame.Surface] = {}
_frames: dict[tuple[int, int], pygame.Surface] = {}
_shadows: dict[tuple[int, int], pygame.Surface] = {}


def _background_source() -> pygame.Surface | None:
    global _source, _source_ready
    if _source_ready:
        return _source
    _source_ready = True
    path = asset_dir() / "branding" / "menu_background.jpg"
    if path.exists():
        _source = pygame.image.load(str(path)).convert()
    return _source


def _cover(width: int, height: int) -> pygame.Surface | None:
    source = _background_source()
    if source is None:
        return None
    key = (width, height)
    cached = _covers.get(key)
    if cached is not None:
        return cached
    sw, sh = source.get_size()
    scale = max(width / max(1, sw), height / max(1, sh))
    frame = pygame.transform.smoothscale(source, (max(1, int(sw * scale)), max(1, int(sh * scale))))
    covered = pygame.Surface((width, height))
    covered.blit(frame, ((width - frame.get_width()) // 2, (height - frame.get_height()) // 2))
    _covers[key] = covered
    return covered


def blit_background(surface: pygame.Surface, dim: int = 78) -> None:
    """Fill the window with the arena picture. dim is the dark veil, 0 to 255."""
    width, height = surface.get_size()
    picture = _cover(width, height)
    if picture is None:
        surface.fill(BG)
        return
    surface.blit(picture, (0, 0))
    if dim <= 0:
        return
    key = (width, height, dim)
    shade = _shades.get(key)
    if shade is None:
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        shade.fill((4, 8, 14, dim))
        _shades[key] = shade
    surface.blit(shade, (0, 0))


def mix(start: tuple, end: tuple, amount: float) -> tuple[int, int, int]:
    amount = max(0.0, min(1.0, amount))
    return tuple(int(start[index] + (end[index] - start[index]) * amount) for index in range(3))


def animations_on(app) -> bool:
    graphics = app.settings.graphics()
    return bool(graphics.get("menu_animations", True)) and not graphics.get("reduced_motion", False)


def _edge_frame(width: int, height: int) -> pygame.Surface:
    key = (width, height)
    cached = _frames.get(key)
    if cached is not None:
        return cached
    frame = pygame.Surface((width, height), pygame.SRCALPHA)
    for step in range(16):
        shade = int(110 * (1 - step / 16))
        color = (4, 8, 14, shade)
        pygame.draw.rect(frame, color, (step * 3, 0, 3, height))
        pygame.draw.rect(frame, color, (width - (step + 1) * 3, 0, 3, height))
        pygame.draw.rect(frame, color, (0, height - (step + 1) * 3, width, 3))
    _frames[key] = frame
    return frame


def paint_screen(surface: pygame.Surface) -> None:
    """Arena picture and a header band so every menu shares one frame."""
    width, height = surface.get_size()
    blit_background(surface, 72)
    surface.blit(_edge_frame(width, height), (0, 0))
    header = 84
    bar = _headers.get(width)
    if bar is None:
        bar = pygame.Surface((width, header), pygame.SRCALPHA)
        bar.fill((6, 10, 16, 150))
        _headers[width] = bar
    surface.blit(bar, (0, 0))
    pygame.draw.line(surface, ACCENT, (0, header), (width, header), 2)
    pygame.draw.line(surface, (14, 42, 58), (0, header + 2), (width, header + 2))


def drop_shadow(surface: pygame.Surface, rect: pygame.Rect) -> None:
    key = (rect.width, rect.height)
    shade = _shadows.get(key)
    if shade is None:
        shade = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        pygame.draw.rect(shade, (0, 0, 0, 80), shade.get_rect(), border_radius=6)
        _shadows[key] = shade
    surface.blit(shade, (rect.x + 2, rect.y + 3))


def framed_sprite(surface: pygame.Surface, sprite: pygame.Surface, origin: tuple[int, int], size: int, border: tuple) -> None:
    walking_portrait(surface, sprite, origin, size, border, moving=False)


def walking_portrait(surface: pygame.Surface, sprite: pygame.Surface, origin: tuple[int, int], size: int, border: tuple, moving: bool = True) -> None:
    """Draw a portrait frame. When moving, the fighter paces inside it."""
    rect = pygame.Rect(int(origin[0]), int(origin[1]), size, size)
    chamfer(surface, rect, (8, 14, 24), border, max(4, size // 8))
    pygame.draw.line(surface, mix(border, TEXT, 0.35), (rect.x + 8, rect.y + 2), (rect.right - 8, rect.y + 2))
    face = sprite
    margin = 4
    pad_y = max(2, (size - sprite.get_height()) // 2)
    x = rect.x + max(margin, (size - sprite.get_width()) // 2)
    y = rect.y + pad_y
    if moving and sprite.get_width() + margin * 2 < size:
        ticks = pygame.time.get_ticks()
        trip = (ticks % 1600) / 1600.0
        going_right = trip < 0.5
        along = trip * 2 if going_right else 1 - (trip - 0.5) * 2
        span = size - sprite.get_width() - margin * 2
        x = rect.x + margin + int(span * along)
        y = rect.y + pad_y - (2 if (ticks // 150) % 2 == 0 else 0)
        if not going_right:
            face = pygame.transform.flip(sprite, True, False)
    clip = surface.get_clip()
    surface.set_clip(rect.inflate(-4, -4))
    surface.blit(face, (x, y))
    surface.set_clip(clip)


def chamfer(surface: pygame.Surface, rect: pygame.Rect, fill: tuple, border: tuple, cut: int = 8, width: int = 1) -> None:
    rect = pygame.Rect(rect)
    cut = min(cut, rect.width // 3, rect.height // 3)
    points = [
        (rect.left + cut, rect.top),
        (rect.right - cut, rect.top),
        (rect.right, rect.top + cut),
        (rect.right, rect.bottom - cut),
        (rect.right - cut, rect.bottom),
        (rect.left + cut, rect.bottom),
        (rect.left, rect.bottom - cut),
        (rect.left, rect.top + cut),
    ]
    pygame.draw.polygon(surface, fill, points)
    pygame.draw.polygon(surface, border, points, width)


def blit_text(surface: pygame.Surface, text: pygame.Surface, rect: pygame.Rect, align: str = "center") -> None:
    if align == "left":
        position = (rect.x + 12, rect.centery - text.get_height() // 2)
    else:
        position = (rect.centerx - text.get_width() // 2, rect.centery - text.get_height() // 2)
    surface.blit(text, position)
