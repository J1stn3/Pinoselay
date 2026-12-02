"""Load immutable character definitions from JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass

from corebreak.utilities.paths import config_dir


@dataclass(frozen=True)
class AbilityDef:
    slot: str
    name: str
    description: str
    handler: str
    energy: float
    cooldown: float
    params: dict


@dataclass(frozen=True)
class CharacterDef:
    id: str
    name: str
    role: str
    description: str
    max_health: float
    max_energy: float
    speed: float
    radius: float
    color: tuple[int, int, int]
    strengths: tuple[str, ...]
    weaknesses: tuple[str, ...]
    abilities: dict[str, AbilityDef]

    def ability(self, slot: str) -> AbilityDef | None:
        return self.abilities.get(slot)

    @property
    def attack_range(self) -> float:
        primary = self.abilities.get("primary")
        if primary is None:
            return 180.0
        return float(primary.params.get("speed", 240)) * float(primary.params.get("lifetime", 0.8))


class CharacterRegistry:
    def __init__(self) -> None:
        path = config_dir() / "characters" / "roster.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.characters: dict[str, CharacterDef] = {}
        if not isinstance(payload, list) or not payload:
            raise ValueError("Character roster is empty.")
        for entry in payload:
            definition = _parse(entry)
            self.characters[definition.id] = definition
        required = {"volt", "titan", "phantom", "pulse", "forge", "nova"}
        missing = required - set(self.characters)
        if missing:
            raise ValueError(f"Roster is missing {sorted(missing)}")

    def get(self, character_id: str) -> CharacterDef:
        if character_id not in self.characters:
            raise KeyError(character_id)
        return self.characters[character_id]

    def ids(self) -> list[str]:
        return list(self.characters)


def _parse(entry: dict) -> CharacterDef:
    for key in ("id", "name", "role", "max_health", "max_energy", "speed"):
        if key not in entry:
            raise ValueError(f"Character missing {key}")
    abilities: dict[str, AbilityDef] = {}
    for slot, raw in entry.get("abilities", {}).items():
        abilities[slot] = AbilityDef(
            slot=slot,
            name=str(raw["name"]),
            description=str(raw.get("description", "")),
            handler=str(raw["handler"]),
            energy=float(raw.get("energy", 0)),
            cooldown=float(raw.get("cooldown", 0.2)),
            params=dict(raw.get("params", {})),
        )
    if "primary" not in abilities or "dash" not in abilities:
        raise ValueError(f"{entry['id']} needs a primary attack and a dash")
    color = tuple(int(channel) for channel in entry.get("color", [56, 189, 248]))
    return CharacterDef(
        id=str(entry["id"]),
        name=str(entry["name"]),
        role=str(entry["role"]),
        description=str(entry.get("description", "")),
        max_health=float(entry["max_health"]),
        max_energy=float(entry["max_energy"]),
        speed=float(entry["speed"]),
        radius=float(entry.get("radius", 6.2)),
        color=(color[0], color[1], color[2]),
        strengths=tuple(entry.get("strengths", [])),
        weaknesses=tuple(entry.get("weaknesses", [])),
        abilities=abilities,
    )
