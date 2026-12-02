"""Authored arena layouts. Runtime loads the JSON these functions write."""

from __future__ import annotations

import json
from pathlib import Path


class Grid:
    def __init__(self, width: int = 40, height: int = 24) -> None:
        self.width = width
        self.height = height
        self.cells = [["." for _ in range(width)] for _ in range(height)]
        for x in range(width):
            self.cells[0][x] = "#"
            self.cells[height - 1][x] = "#"
        for y in range(height):
            self.cells[y][0] = "#"
            self.cells[y][width - 1] = "#"

    def set(self, x: int, y: int, char: str) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.cells[y][x] = char

    def rect(self, x: int, y: int, width: int, height: int, char: str = "#") -> None:
        for yy in range(y, y + height):
            for xx in range(x, x + width):
                self.set(xx, yy, char)

    def rows(self) -> list[str]:
        return ["".join(row) for row in self.cells]


def _mirror_rect(grid: Grid, x: int, y: int, width: int, height: int, char: str = "#") -> None:
    grid.rect(x, y, width, height, char)
    grid.rect(grid.width - (x + width), y, width, height, char)


def _pack(
    map_id: str,
    name: str,
    grid: Grid,
    *,
    blue: list[list[int]],
    red: list[list[int]],
    ffa: list[list[int]],
    blue_base: list[int],
    red_base: list[int],
    core: list[int],
    modes: list[str],
    summary: str,
) -> dict:
    return {
        "id": map_id,
        "name": name,
        "summary": summary,
        "tile_size": 16,
        "width": grid.width,
        "height": grid.height,
        "tiles": grid.rows(),
        "spawns": {"blue": blue, "red": red, "ffa": ffa},
        "bases": {"blue": blue_base, "red": red_base},
        "core_spawn": core,
        "supported_modes": modes,
    }


ALL_MODES = [
    "duel_ai",
    "duel_lan",
    "team_2v2",
    "team_3v3",
    "team_4v4",
    "team_5v5",
    "ffa",
    "custom",
    "coop",
    "survival",
    "practice",
]
TRAINING_MODES = ["tutorial", "practice", "duel_ai", "custom", "coop", "survival"]


def training_facility() -> dict:
    grid = Grid()
    grid.rect(10, 6, 3, 2)
    grid.rect(27, 6, 3, 2)
    grid.rect(10, 16, 3, 2)
    grid.rect(27, 16, 3, 2)
    grid.rect(18, 10, 4, 1)
    for point, char in (
        ((8, 5), "H"),
        ((31, 5), "H"),
        ((8, 18), "E"),
        ((31, 18), "E"),
        ((19, 4), "P"),
        ((20, 19), "P"),
        ((6, 6), "Z"),
        ((7, 6), "Z"),
        ((6, 7), "Z"),
        ((32, 16), "Z"),
        ((33, 16), "Z"),
        ((33, 17), "Z"),
        ((3, 12), "B"),
        ((36, 12), "R"),
        ((19, 12), "C"),
    ):
        grid.set(point[0], point[1], char)
    return _pack(
        "training_facility",
        "Training Facility",
        grid,
        blue=[[3, 8], [3, 12], [3, 16]],
        red=[[36, 8], [36, 12], [36, 16]],
        ffa=[[3, 8], [36, 8], [3, 16], [36, 16], [8, 12], [31, 12]],
        blue_base=[3, 12],
        red_base=[36, 12],
        core=[19, 12],
        modes=TRAINING_MODES,
        summary="Open practice floor with targets and a simple core lane.",
    )


def reactor_zero() -> dict:
    grid = Grid()
    _mirror_rect(grid, 8, 7, 3, 2)
    _mirror_rect(grid, 8, 15, 3, 2)
    grid.rect(16, 8, 8, 1)
    grid.rect(16, 15, 8, 1)
    _mirror_rect(grid, 5, 10, 2, 4)
    for point, char in (
        ((10, 5), "H"),
        ((29, 5), "H"),
        ((10, 18), "E"),
        ((29, 18), "E"),
        ((14, 12), "E"),
        ((25, 12), "H"),
        ((12, 4), "P"),
        ((27, 19), "P"),
        ((6, 4), "Z"),
        ((7, 4), "Z"),
        ((6, 5), "Z"),
        ((32, 18), "Z"),
        ((33, 18), "Z"),
        ((33, 19), "Z"),
        ((18, 11), "#"),
        ((21, 11), "#"),
        ((18, 13), "#"),
        ((21, 13), "#"),
        ((3, 12), "B"),
        ((36, 12), "R"),
        ((19, 12), "C"),
    ):
        grid.set(point[0], point[1], char)
    return _pack(
        "reactor_zero",
        "Reactor Zero",
        grid,
        blue=[[3, 6], [3, 12], [3, 18]],
        red=[[36, 6], [36, 12], [36, 18]],
        ffa=[[3, 6], [36, 6], [3, 18], [36, 18], [10, 12], [29, 12]],
        blue_base=[3, 12],
        red_base=[36, 12],
        core=[19, 12],
        modes=ALL_MODES,
        summary="Symmetric competitive reactor with a central core and mirrored lanes.",
    )


def neon_district() -> dict:
    grid = Grid()
    for y in range(2, 22):
        if y not in (4, 11, 12, 19):
            grid.set(10, y, "#")
            grid.set(29, y, "#")
        if y not in (7, 8, 16, 17):
            grid.set(19, y, "#")
    grid.rect(14, 5, 3, 1)
    grid.rect(23, 18, 3, 1)
    for point, char in (
        ((5, 6), "H"),
        ((34, 17), "E"),
        ((15, 12), "E"),
        ((24, 11), "H"),
        ((6, 19), "P"),
        ((33, 4), "P"),
        ((4, 4), "Z"),
        ((5, 4), "Z"),
        ((34, 19), "Z"),
        ((35, 19), "Z"),
        ((3, 12), "B"),
        ((36, 12), "R"),
        ((15, 8), "C"),
    ):
        grid.set(point[0], point[1], char)
    return _pack(
        "neon_district",
        "Neon District",
        grid,
        blue=[[3, 5], [3, 12], [4, 18]],
        red=[[36, 5], [36, 12], [35, 18]],
        ffa=[[3, 5], [36, 5], [3, 18], [36, 18], [14, 12], [25, 12]],
        blue_base=[3, 12],
        red_base=[36, 12],
        core=[15, 8],
        modes=ALL_MODES,
        summary="Narrow lanes, side routes, and ambush gaps.",
    )


def industrial_sector() -> dict:
    grid = Grid()
    grid.rect(7, 4, 6, 3)
    grid.rect(27, 17, 6, 3)
    grid.rect(7, 17, 4, 3)
    grid.rect(29, 4, 4, 3)
    for y in range(6, 18):
        if y not in (11, 12):
            grid.set(20, y, "D")
    for point, char in (
        ((5, 8), "H"),
        ((34, 15), "E"),
        ((12, 12), "E"),
        ((27, 11), "H"),
        ((15, 20), "P"),
        ((24, 3), "P"),
        ((4, 20), "~"),
        ((5, 20), "~"),
        ((34, 3), "~"),
        ((35, 3), "~"),
        ((8, 10), "Z"),
        ((9, 10), "Z"),
        ((30, 13), "Z"),
        ((31, 13), "Z"),
        ((3, 12), "B"),
        ((36, 12), "R"),
        ((16, 12), "C"),
    ):
        grid.set(point[0], point[1], char)
    return _pack(
        "industrial_sector",
        "Industrial Sector",
        grid,
        blue=[[3, 6], [3, 12], [3, 18]],
        red=[[36, 6], [36, 12], [36, 18]],
        ffa=[[3, 6], [36, 6], [3, 18], [36, 18], [12, 8], [27, 15]],
        blue_base=[3, 12],
        red_base=[36, 12],
        core=[16, 12],
        modes=ALL_MODES,
        summary="Industrial blocks, a cycling gate, and side approaches.",
    )


def frozen_laboratory() -> dict:
    grid = Grid()
    grid.rect(6, 3, 28, 1)
    grid.rect(6, 20, 28, 1)
    grid.rect(6, 8, 1, 8)
    grid.rect(33, 8, 1, 8)
    grid.rect(14, 8, 1, 8)
    grid.rect(25, 8, 1, 8)
    grid.set(6, 11, ".")
    grid.set(6, 12, ".")
    grid.set(14, 10, ".")
    grid.set(14, 15, ".")
    grid.set(25, 9, ".")
    grid.set(25, 14, ".")
    grid.set(33, 11, ".")
    grid.set(33, 12, ".")
    for x in range(8, 32):
        if x not in (14, 25):
            grid.set(x, 12, "I")
            grid.set(x, 11, "I")
    for point, char in (
        ((4, 5), "H"),
        ((35, 18), "E"),
        ((10, 16), "H"),
        ((29, 7), "E"),
        ((18, 18), "P"),
        ((4, 16), "Z"),
        ((5, 16), "Z"),
        ((34, 6), "Z"),
        ((35, 6), "Z"),
        ((3, 12), "B"),
        ((36, 12), "R"),
        ((19, 6), "C"),
    ):
        grid.set(point[0], point[1], char)
    return _pack(
        "frozen_laboratory",
        "Frozen Laboratory",
        grid,
        blue=[[3, 6], [3, 12], [3, 17]],
        red=[[36, 6], [36, 12], [36, 17]],
        ffa=[[3, 6], [36, 6], [3, 17], [36, 17], [10, 6], [29, 17]],
        blue_base=[3, 12],
        red_base=[36, 12],
        core=[19, 6],
        modes=ALL_MODES,
        summary="Laboratory choke points and a low-traction central hall.",
    )


def underground_complex() -> dict:
    grid = Grid()
    grid.rect(4, 5, 32, 1)
    grid.rect(4, 18, 32, 1)
    grid.rect(8, 8, 8, 1)
    grid.rect(24, 15, 8, 1)
    grid.rect(16, 9, 8, 1)
    grid.rect(12, 14, 6, 1)
    for y in (6, 7, 8, 15, 16, 17):
        grid.set(20, y, "#")
    grid.set(20, 11, ".")
    grid.set(20, 12, ".")
    for point, char in (
        ((6, 8), "H"),
        ((33, 15), "E"),
        ((6, 15), "E"),
        ((33, 8), "H"),
        ((22, 12), "P"),
        ((10, 12), "P"),
        ((5, 3), "Z"),
        ((6, 3), "Z"),
        ((33, 20), "Z"),
        ((34, 20), "Z"),
        ((3, 12), "B"),
        ((36, 12), "R"),
        ((28, 12), "C"),
    ):
        grid.set(point[0], point[1], char)
    return _pack(
        "underground_complex",
        "Underground Complex",
        grid,
        blue=[[3, 4], [3, 12], [3, 20]],
        red=[[36, 3], [36, 12], [36, 20]],
        ffa=[[3, 4], [36, 3], [3, 20], [36, 20], [12, 10], [27, 16]],
        blue_base=[3, 12],
        red_base=[36, 12],
        core=[28, 12],
        modes=ALL_MODES,
        summary="Multiple routes and split defensive ground.",
    )


def all_maps() -> list[dict]:
    return [
        training_facility(),
        reactor_zero(),
        neon_district(),
        industrial_sector(),
        frozen_laboratory(),
        underground_complex(),
    ]


def write_maps(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for payload in all_maps():
        path = directory / f"{payload['id']}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
