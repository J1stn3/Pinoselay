"""Damage, healing, and projectile helpers used by the match simulation."""

from __future__ import annotations

from corebreak.constants import ASSIST_WINDOW
from corebreak.gameplay.types import Fighter


def apply_damage(target: Fighter, amount: float, attacker: Fighter | None, now: float) -> tuple[float, bool]:
    if amount <= 0 or not target.alive or target.invuln_left > 0 or target.statue:
        return 0.0, False
    resist = target.evasion_resist if target.evasion_left > 0 else 1.0
    amount *= resist
    if target.shield > 0:
        absorbed = min(target.shield, amount)
        target.shield -= absorbed
        amount -= absorbed
    if amount <= 0:
        target.hit_flash = 0.12
        return 0.0, False
    target.health -= amount
    target.damage_received += amount
    target.hit_flash = 0.14
    if attacker is not None and attacker.slot != target.slot:
        attacker.damage_dealt += amount
        target.recent_attackers.append((now, attacker.slot, amount))
        target.recent_attackers = [item for item in target.recent_attackers if now - item[0] <= ASSIST_WINDOW]
    died = target.health <= 0
    if died:
        target.health = 0
    return amount, died


def assist_slots(target: Fighter, killer_slot: int | None, now: float) -> list[int]:
    found: list[int] = []
    for timestamp, slot, _amount in target.recent_attackers:
        if now - timestamp > ASSIST_WINDOW or slot == killer_slot or slot in found:
            continue
        found.append(slot)
    return found


def heal_fighter(target: Fighter, amount: float) -> float:
    if not target.alive or amount <= 0 or target.is_dummy:
        return 0.0
    before = target.health
    target.health = min(target.max_health, target.health + amount)
    return target.health - before


def give_energy(target: Fighter, amount: float) -> None:
    if target.alive:
        target.energy = min(target.max_energy, target.energy + amount)
