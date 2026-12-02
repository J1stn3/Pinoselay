"""Pixel art. Bundled PNGs are used when present, with a drawn fallback."""

from __future__ import annotations

import pygame

from corebreak.maps.loader import ArenaMap
from corebreak.utilities.paths import asset_dir

TEAM_BLUE = (59, 130, 246)
TEAM_RED = (239, 68, 68)
FLOOR = (12, 20, 34)
WALL = (42, 60, 84)
WALL_LIT = (86, 112, 140)


def _px(surface: pygame.Surface, x: int, y: int, color: tuple, size: int = 1) -> None:
    surface.fill(color, (x, y, size, size))


class SpriteBank:
    def __init__(self) -> None:
        self.tiles: dict[str, pygame.Surface] = {}
        self.robots: dict[tuple, pygame.Surface] = {}
        self.portraits: dict[str, pygame.Surface] = {}
        self.core = pygame.Surface((16, 16), pygame.SRCALPHA)
        self.projectile = pygame.Surface((5, 5), pygame.SRCALPHA)
        self.logo = pygame.Surface((220, 64), pygame.SRCALPHA)
        self._build_tiles()
        self._build_core()
        self._build_logo()
        self._load_files()

    def robot(self, character_id: str, team: int, skin: str = "standard") -> pygame.Surface:
        side = 1 if team == 1 or (team >= 10 and team % 2 == 1) else 0
        key = (character_id, side, skin)
        cached = self.robots.get(key)
        if cached is None:
            cached = self._robot(character_id, side, skin)
            self.robots[key] = cached
        return cached

    def portrait(self, character_id: str) -> pygame.Surface:
        cached = self.portraits.get(character_id)
        if cached is None:
            cached = pygame.transform.scale(self.robot(character_id, 0), (64, 64))
            self.portraits[character_id] = cached
        return cached

    def _robot(self, character_id: str, side: int, skin: str) -> pygame.Surface:
        accent = {
            "volt": (56, 189, 248),
            "titan": (249, 115, 22),
            "phantom": (168, 85, 247),
            "pulse": (34, 197, 94),
            "forge": (234, 179, 8),
            "nova": (239, 68, 68),
        }.get(character_id, (56, 189, 248))
        team = TEAM_BLUE if side == 0 else TEAM_RED
        rows = _ROBOTS.get(character_id, _ROBOTS["volt"])
        surf = pygame.Surface((16, 16), pygame.SRCALPHA)
        _paint(surf, rows, {"T": team, "A": accent, "W": (248, 250, 252), "D": (15, 23, 42), "G": (250, 204, 21)})
        if skin == "protocol":
            pygame.draw.line(surf, (250, 204, 21), (3, 13), (12, 13))
        _outline(surf)
        return surf

    def _load_files(self) -> None:
        root = asset_dir()
        tile_names = {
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
        for char, name in tile_names.items():
            loaded = _load_surface(root / "tiles" / f"{name}.png", alpha=False)
            if loaded is not None:
                self.tiles[char] = loaded
        core = _load_surface(root / "sprites" / "core.png", alpha=True)
        if core is not None:
            self.core = core
        logo = _load_surface(root / "branding" / "logo.png", alpha=True)
        if logo is not None:
            self.logo = logo
        for character_id in ("volt", "titan", "phantom", "pulse", "forge", "nova"):
            for side, skin in ((0, "standard"), (1, "standard"), (0, "protocol"), (1, "protocol")):
                loaded = _load_surface(root / "sprites" / f"{character_id}_{side}_{skin}.png", alpha=True)
                if loaded is not None:
                    self.robots[(character_id, side, skin)] = loaded
            portrait = _load_surface(root / "portraits" / f"{character_id}.png", alpha=True)
            if portrait is not None:
                self.portraits[character_id] = portrait

    def _build_tiles(self) -> None:
        specs = {
            ".": FLOOR,
            "#": WALL,
            "B": (28, 58, 120),
            "R": (120, 36, 44),
            "C": (70, 58, 18),
            "H": (18, 78, 52),
            "E": (12, 72, 92),
            "P": (48, 40, 78),
            "Z": (28, 40, 62),
            "I": (46, 68, 88),
            "D": (92, 74, 32),
            "~": (92, 42, 24),
        }
        for char, color in specs.items():
            surf = pygame.Surface((16, 16))
            surf.fill(color)
            if char == ".":
                pygame.draw.rect(surf, (18, 28, 44), (0, 0, 16, 1))
                pygame.draw.rect(surf, (18, 28, 44), (0, 0, 1, 16))
            elif char == "#":
                pygame.draw.rect(surf, WALL_LIT, (0, 0, 16, 3))
                pygame.draw.rect(surf, (16, 24, 36), (0, 13, 16, 3))
            elif char in ("B", "R"):
                pygame.draw.rect(surf, (248, 250, 252), (2, 2, 12, 12), 1)
            elif char == "C":
                pygame.draw.circle(surf, (250, 204, 21), (8, 8), 5, 1)
            elif char == "H":
                pygame.draw.line(surf, (236, 253, 245), (8, 3), (8, 13), 2)
                pygame.draw.line(surf, (236, 253, 245), (3, 8), (13, 8), 2)
            elif char == "E":
                pygame.draw.circle(surf, (165, 243, 252), (8, 8), 4, 1)
            elif char == "I":
                pygame.draw.line(surf, (186, 230, 253), (2, 13), (13, 2))
            elif char == "~":
                pygame.draw.line(surf, (254, 215, 170), (1, 4), (14, 8))
                pygame.draw.line(surf, (254, 215, 170), (1, 10), (14, 14))
            elif char == "D":
                pygame.draw.rect(surf, (24, 18, 10), (7, 0, 2, 16))
            elif char == "Z":
                pygame.draw.circle(surf, (125, 211, 252), (4, 4), 1)
                pygame.draw.circle(surf, (125, 211, 252), (12, 12), 1)
            self.tiles[char] = surf.convert()

    def _build_core(self) -> None:
        pygame.draw.polygon(self.core, (250, 204, 21), ((8, 1), (14, 5), (14, 11), (8, 15), (2, 11), (2, 5)))
        pygame.draw.polygon(self.core, (254, 249, 195), ((8, 4), (11, 8), (8, 12), (5, 8)))
        pygame.draw.circle(self.projectile, (125, 211, 252), (2, 2), 2)

    def _build_logo(self) -> None:
        pygame.draw.polygon(self.logo, (56, 189, 248), ((32, 4), (58, 18), (58, 46), (32, 60), (6, 46), (6, 18)), 2)
        pygame.draw.polygon(self.logo, (250, 204, 21), ((32, 16), (46, 24), (46, 40), (32, 48), (18, 40), (18, 24)))


def _outline(surface: pygame.Surface) -> None:
    width, height = surface.get_size()
    marks: list[tuple[int, int]] = []
    for y in range(height):
        for x in range(width):
            if surface.get_at((x, y)).a:
                continue
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < width and 0 <= ny < height and surface.get_at((nx, ny)).a:
                    marks.append((x, y))
                    break
    for x, y in marks:
        surface.set_at((x, y), (6, 10, 18, 255))


def _paint(surface: pygame.Surface, rows: tuple[str, ...], palette: dict[str, tuple]) -> None:
    for y, row in enumerate(rows):
        for x, char in enumerate(row):
            color = palette.get(char)
            if color is not None:
                surface.set_at((x, y), color)


def _load_surface(path, alpha: bool) -> pygame.Surface | None:
    if not path.exists():
        return None
    image = pygame.image.load(str(path))
    return image.convert_alpha() if alpha else image.convert()


_ROBOTS = {
    "volt": (
        "......DDDD......",
        ".....DAWAAD.....",
        "....TTAAAATT....",
        "...TTAWAAWATT...",
        "..TTTAAWWAAATT..",
        "..TTTAADDAATTT..",
        "..TTTAAAAAAATT..",
        "...TTAAAAAATT...",
        "....TAAWWAAT....",
        "....AAAAAAA.....",
        "....AAA..AAA....",
        "....TT....TT....",
        ".....T....T.....",
        ".....DD..DD.....",
        "................",
        "................",
    ),
    "titan": (
        "..DDDDDDDDDDDD..",
        ".DTTTTTTTTTTTTD.",
        ".TTAAAAAAAAAATT.",
        "TTAAWWAAWWAATT..",
        "TTAAWWAAWWAATT..",
        "TTAADDDDDDAATT..",
        "TTTAAAAAAAAATT..",
        ".TTAAAAAAAAATT..",
        ".TTTAAAAAAAATT..",
        "..TTAAAAAAAATT..",
        "..TTTAA..AAATT..",
        "...TTT....TTT...",
        "...TT......TT...",
        "...DD......DD...",
        "................",
        "................",
    ),
    "phantom": (
        ".......DD.......",
        "......DAAD......",
        ".....DAAAAD.....",
        "....DAAWWAAD....",
        "...DDAAAAAAADD..",
        "...DDAAWWAADD...",
        "....DAAAAAAD....",
        ".....DAAAAD.....",
        "......AAA A.....",
        ".....AA...AA....",
        "....TA.....AT...",
        ".....T.....T....",
        ".....DD...DD....",
        "................",
        "................",
        "................",
    ),
    "pulse": (
        "......WWWW......",
        ".....WAAAAW.....",
        "....TTAAAATT....",
        "...TTAWWAWATT...",
        "..TTTAAAAAAATT..",
        "..WWAAAAAAAWW...",
        "...TTAAAAAATT...",
        "....TAAWWAAT....",
        "....AAAAAAA.....",
        "....AAA..AAA....",
        "....TT....TT....",
        ".....T....T.....",
        ".....DD..DD.....",
        "................",
        "................",
        "................",
    ),
    "forge": (
        "...DDDDDDDDDD...",
        "..DAAAAAAAAAAD..",
        ".TTAWWAATTAATT..",
        ".TTAAAAAATTAAT..",
        "..TTAAAAAAAATT..",
        "..TTTAAGGAAATT..",
        "...TTAAGGAATT...",
        "....AAAAAAA.....",
        "....AAA..AAA....",
        "...TTA....ATT...",
        "...TT......TT...",
        "....D......D....",
        "....DD....DD....",
        "................",
        "................",
        "................",
    ),
    "nova": (
        ".......AA.......",
        "......ADDA......",
        ".....ADWWDA.....",
        "....ADDAADDA....",
        "...ADAAAAAAAD...",
        "...ADAWWWWAD....",
        "....ADAAAAAD....",
        ".....ADAAAD.....",
        "......AAAA......",
        ".....AA..AA.....",
        "....TA....AT....",
        ".....T....T.....",
        ".....DD..DD.....",
        "................",
        "................",
        "................",
    ),
}


def build_static_map(arena: ArenaMap, sprites: SpriteBank) -> pygame.Surface:
    surface = pygame.Surface((arena.pixel_width, arena.pixel_height))
    surface.fill(FLOOR)
    tile = arena.tile_size
    for y, row in enumerate(arena.tiles):
        for x, char in enumerate(row):
            graphic = sprites.tiles.get(char, sprites.tiles["."])
            if char in ("D", "H", "E", "P"):
                graphic = sprites.tiles["."]
            surface.blit(graphic, (x * tile, y * tile))
    return surface.convert()
