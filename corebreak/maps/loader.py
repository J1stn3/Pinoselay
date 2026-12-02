"""Load and validate JSON arenas. Tiled itself is not required to play."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from corebreak.maps.layouts import write_maps
from corebreak.utilities.paths import config_dir

BLOCKING = {"#"}
LEGEND = {
    "#": "wall",
    ".": "floor",
    "B": "blue base",
    "R": "red base",
    "C": "core spawn",
    "H": "floor",
    "E": "floor",
    "P": "floor",
    "Z": "control zone",
    "I": "ice",
    "D": "timed door",
    "~": "hazard",
}


@dataclass
class ArenaMap:
    id: str
    name: str
    summary: str
    tile_size: int
    width: int
    height: int
    tiles: list[str]
    spawns: dict[str, list[tuple[int, int]]]
    blue_base: tuple[int, int]
    red_base: tuple[int, int]
    core_spawn: tuple[int, int]
    supported_modes: tuple[str, ...]
    health_stations: list[tuple[int, int]] = field(default_factory=list)
    energy_stations: list[tuple[int, int]] = field(default_factory=list)
    powerup_spawns: list[tuple[int, int]] = field(default_factory=list)
    zones: list[list[tuple[int, int]]] = field(default_factory=list)
    ice: set[tuple[int, int]] = field(default_factory=set)
    hazards: set[tuple[int, int]] = field(default_factory=set)
    doors: set[tuple[int, int]] = field(default_factory=set)
    blocked: list[bool] = field(default_factory=list)

    @property
    def pixel_width(self) -> int:
        return self.width * self.tile_size

    @property
    def pixel_height(self) -> int:
        return self.height * self.tile_size

    def tile(self, x: int, y: int) -> str:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return "#"
        return self.tiles[y][x]

    def is_static_blocked(self, x: int, y: int) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return True
        return self.blocked[y * self.width + x]

    def center(self, tile_pos: tuple[int, int]) -> tuple[float, float]:
        return (
            tile_pos[0] * self.tile_size + self.tile_size / 2,
            tile_pos[1] * self.tile_size + self.tile_size / 2,
        )


def _walkable_char(char: str) -> bool:
    return char not in BLOCKING


def _bfs(arena: ArenaMap, start: tuple[int, int], goal: tuple[int, int]) -> bool:
    if start == goal:
        return _walkable_char(arena.tile(*start))
    from collections import deque

    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if not (0 <= nx < arena.width and 0 <= ny < arena.height):
                continue
            if (nx, ny) in seen or not _walkable_char(arena.tile(nx, ny)):
                continue
            if (nx, ny) == goal:
                return True
            seen.add((nx, ny))
            queue.append((nx, ny))
    return False


def validate_map(payload: dict) -> list[str]:
    errors: list[str] = []
    width = int(payload["width"])
    height = int(payload["height"])
    tiles = payload["tiles"]
    if len(tiles) != height or any(len(row) != width for row in tiles):
        errors.append(f"{payload.get('id')} has inconsistent dimensions")
        return errors
    for y, row in enumerate(tiles):
        for x, char in enumerate(row):
            if char not in LEGEND:
                errors.append(f"Unknown tile {char!r} at {x},{y}")
    arena = build_map(payload)
    points = [arena.core_spawn, arena.blue_base, arena.red_base]
    for group in arena.spawns.values():
        points.extend(group)
    for point in points:
        if arena.is_static_blocked(*point):
            errors.append(f"{arena.id} point {point} is blocked")
    for spawn in arena.spawns.get("blue", []):
        if not _bfs(arena, spawn, arena.core_spawn):
            errors.append(f"{arena.id} blue spawn {spawn} cannot reach the core")
        if not _bfs(arena, spawn, arena.blue_base):
            errors.append(f"{arena.id} blue spawn {spawn} cannot reach its base")
    for spawn in arena.spawns.get("red", []):
        if not _bfs(arena, spawn, arena.core_spawn):
            errors.append(f"{arena.id} red spawn {spawn} cannot reach the core")
        if not _bfs(arena, spawn, arena.red_base):
            errors.append(f"{arena.id} red spawn {spawn} cannot reach its base")
    return errors


def _zones(tiles: list[str]) -> list[list[tuple[int, int]]]:
    height = len(tiles)
    width = len(tiles[0])
    seen: set[tuple[int, int]] = set()
    groups: list[list[tuple[int, int]]] = []
    for y in range(height):
        for x in range(width):
            if tiles[y][x] != "Z" or (x, y) in seen:
                continue
            stack = [(x, y)]
            group: list[tuple[int, int]] = []
            seen.add((x, y))
            while stack:
                cx, cy = stack.pop()
                group.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < width and 0 <= ny < height and tiles[ny][nx] == "Z" and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            groups.append(group)
    return groups


def build_map(payload: dict) -> ArenaMap:
    tiles = [row for row in payload["tiles"]]
    width = int(payload["width"])
    blocked: list[bool] = []
    health: list[tuple[int, int]] = []
    energy: list[tuple[int, int]] = []
    powerups: list[tuple[int, int]] = []
    ice: set[tuple[int, int]] = set()
    hazards: set[tuple[int, int]] = set()
    doors: set[tuple[int, int]] = set()
    for y, row in enumerate(tiles):
        for x, char in enumerate(row):
            blocked.append(char in BLOCKING)
            point = (x, y)
            if char == "H":
                health.append(point)
            elif char == "E":
                energy.append(point)
            elif char == "P":
                powerups.append(point)
            elif char == "I":
                ice.add(point)
            elif char == "~":
                hazards.add(point)
            elif char == "D":
                doors.add(point)
    spawns = {
        key: [tuple(pair) for pair in payload["spawns"].get(key, [])]  # type: ignore[misc]
        for key in ("blue", "red", "ffa")
    }
    return ArenaMap(
        id=payload["id"],
        name=payload["name"],
        summary=payload.get("summary", ""),
        tile_size=int(payload.get("tile_size", 16)),
        width=width,
        height=int(payload["height"]),
        tiles=tiles,
        spawns=spawns,  # type: ignore[arg-type]
        blue_base=tuple(payload["bases"]["blue"]),
        red_base=tuple(payload["bases"]["red"]),
        core_spawn=tuple(payload["core_spawn"]),
        supported_modes=tuple(payload.get("supported_modes", [])),
        health_stations=health,
        energy_stations=energy,
        powerup_spawns=powerups,
        zones=_zones(tiles),
        ice=ice,
        hazards=hazards,
        doors=doors,
        blocked=blocked,
    )


class MapLibrary:
    def __init__(self) -> None:
        self.maps: dict[str, ArenaMap] = {}
        folder = config_dir() / "maps"
        if not any(folder.glob("*.json")):
            write_maps(folder)
        for path in sorted(folder.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            errors = validate_map(payload)
            if errors:
                raise ValueError("; ".join(errors))
            arena = build_map(payload)
            self.maps[arena.id] = arena

    def get(self, map_id: str) -> ArenaMap:
        if map_id not in self.maps:
            raise KeyError(map_id)
        return self.maps[map_id]

    def supporting(self, mode: str) -> list[ArenaMap]:
        return [arena for arena in self.maps.values() if mode in arena.supported_modes]

    def export_json(self) -> None:
        write_maps(config_dir() / "maps")
