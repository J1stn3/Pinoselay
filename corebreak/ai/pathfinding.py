"""Grid A* with Manhattan heuristic. Four-directional movement does not cut corners."""

from __future__ import annotations

import heapq
from collections.abc import Callable


def astar(
    walkable: Callable[[int, int], bool],
    start: tuple[int, int],
    goal: tuple[int, int],
    width: int,
    height: int,
) -> list[tuple[int, int]] | None:
    if not (0 <= start[0] < width and 0 <= start[1] < height):
        return None
    if not (0 <= goal[0] < width and 0 <= goal[1] < height):
        return None
    if not walkable(start[0], start[1]) or not walkable(goal[0], goal[1]):
        return None
    if start == goal:
        return [start]
    counter = 0
    open_heap: list[tuple[int, int, tuple[int, int]]] = []
    heapq.heappush(open_heap, (0, counter, start))
    came: dict[tuple[int, int], tuple[int, int]] = {}
    cost = {start: 0}
    closed: set[tuple[int, int]] = set()
    while open_heap:
        _priority, _order, current = heapq.heappop(open_heap)
        if current in closed:
            continue
        if current == goal:
            path = [current]
            while current in came:
                current = came[current]
                path.append(current)
            path.reverse()
            return path
        closed.add(current)
        cx, cy = current
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if not (0 <= nx < width and 0 <= ny < height) or not walkable(nx, ny):
                continue
            neighbor = (nx, ny)
            tentative = cost[current] + 1
            if tentative >= cost.get(neighbor, 10**9):
                continue
            came[neighbor] = current
            cost[neighbor] = tentative
            counter += 1
            priority = tentative + abs(nx - goal[0]) + abs(ny - goal[1])
            heapq.heappush(open_heap, (priority, counter, neighbor))
    return None
