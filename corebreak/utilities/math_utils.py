"""Small vector helpers. Direction normalization uses pygame.math.Vector2."""

from __future__ import annotations

import math

from pygame.math import Vector2


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def clamp_direction(x: float, y: float) -> tuple[float, float]:
    """Keep movement input inside the unit circle so diagonals are not faster."""
    vector = Vector2(float(x), float(y))
    if vector.length_squared() > 1.0:
        vector.scale_to_length(1.0)
    return float(vector.x), float(vector.y)


def aim_vector(x: float, y: float, fallback: tuple[float, float] = (1.0, 0.0)) -> tuple[float, float]:
    vector = Vector2(float(x), float(y))
    if vector.length_squared() <= 1e-8:
        return fallback
    vector.scale_to_length(1.0)
    return float(vector.x), float(vector.y)


def rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    vector = Vector2(float(x), float(y))
    vector.rotate_ip(degrees)
    return float(vector.x), float(vector.y)


def distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def circle_hits_rect(cx: float, cy: float, radius: float, rx: float, ry: float, rw: float, rh: float) -> bool:
    nearest_x = clamp(cx, rx, rx + rw)
    nearest_y = clamp(cy, ry, ry + rh)
    return math.hypot(cx - nearest_x, cy - nearest_y) <= radius


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t
