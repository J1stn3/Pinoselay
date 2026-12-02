"""Primary weapons. A gun replaces the character's primary fire only."""

from __future__ import annotations

GUN_IDS = ("rifle", "shotgun", "sniper", "pistol", "missile")

GUNS = {
    "rifle": {
        "name": "Rifle",
        "blurb": "Steady shots. Medium damage, speed, and range.",
        "damage": 14,
        "speed": 270,
        "radius": 2.5,
        "lifetime": 0.8,
        "cooldown": 0.34,
        "pellets": 1,
        "spread": 0.0,
        "kind": 1,
        "blast": 0.0,
        "blast_damage": 0.0,
    },
    "shotgun": {
        "name": "Shotgun",
        "blurb": "A short spread of pellets. High damage up close, short range.",
        "damage": 9,
        "speed": 240,
        "radius": 2.2,
        "lifetime": 0.32,
        "cooldown": 0.75,
        "pellets": 5,
        "spread": 0.5,
        "kind": 3,
        "blast": 0.0,
        "blast_damage": 0.0,
    },
    "sniper": {
        "name": "Sniper",
        "blurb": "One thin fast shot. High damage, long range, slow fire.",
        "damage": 40,
        "speed": 480,
        "radius": 1.5,
        "lifetime": 1.15,
        "cooldown": 1.15,
        "pellets": 1,
        "spread": 0.0,
        "kind": 4,
        "blast": 0.0,
        "blast_damage": 0.0,
    },
    "pistol": {
        "name": "Pistol",
        "blurb": "Light shots. Low damage, fast fire, short-medium range.",
        "damage": 6,
        "speed": 320,
        "radius": 2.0,
        "lifetime": 0.42,
        "cooldown": 0.14,
        "pellets": 1,
        "spread": 0.0,
        "kind": 5,
        "blast": 0.0,
        "blast_damage": 0.0,
    },
    "missile": {
        "name": "Missile",
        "blurb": "One slow explosive shot. High damage, small blast, long cooldown.",
        "damage": 28,
        "speed": 150,
        "radius": 3.4,
        "lifetime": 1.15,
        "cooldown": 1.8,
        "pellets": 1,
        "spread": 0.0,
        "kind": 8,
        "blast": 32.0,
        "blast_damage": 16.0,
    },
}


def normalize_gun(gun_id: str | None) -> str:
    if gun_id in GUNS:
        return str(gun_id)
    return "rifle"


def gun_stats(gun_id: str | None) -> dict:
    return GUNS[normalize_gun(gun_id)]


def gun_name(gun_id: str | None) -> str:
    return str(gun_stats(gun_id)["name"])


def gun_range(gun_id: str | None) -> float:
    stats = gun_stats(gun_id)
    return float(stats["speed"]) * float(stats["lifetime"])
