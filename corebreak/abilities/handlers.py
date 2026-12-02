"""Character ability handlers. They mutate the simulation only through its public methods."""

from __future__ import annotations

import math

from corebreak.constants import ENERGY_REGEN_DELAY
from corebreak.gameplay.guns import gun_stats


def use_ability(sim, fighter, slot: str) -> bool:
    if slot == "primary":
        return _fire_gun(sim, fighter)
    spec = sim.definition(fighter.character_id).ability(slot)
    if spec is None or not fighter.alive or fighter.stun_left > 0:
        return False
    if fighter.cooldowns.get(slot, 0.0) > 0.0 or fighter.energy + 1e-6 < spec.energy:
        return False
    handler = HANDLERS.get(spec.handler)
    if handler is None or not handler(sim, fighter, spec.params):
        return False
    fighter.energy = max(0.0, fighter.energy - spec.energy)
    fighter.cooldowns[slot] = spec.cooldown
    fighter.energy_regen_delay = ENERGY_REGEN_DELAY
    sim.note_ability(fighter, slot)
    return True


def _fire_gun(sim, fighter) -> bool:
    if not fighter.alive or fighter.stun_left > 0 or fighter.cooldowns.get("primary", 0.0) > 0.0:
        return False
    gun = gun_stats(getattr(fighter, "gun", "rifle"))
    base = math.atan2(fighter.aim_y, fighter.aim_x)
    pellets = int(gun["pellets"])
    spread = float(gun["spread"])
    fired = False
    for index in range(pellets):
        if pellets == 1:
            angle = base
        else:
            angle = base + spread * (index / (pellets - 1) - 0.5)
        fired = sim.spawn_projectile(
            fighter,
            damage=float(gun["damage"]),
            speed=float(gun["speed"]),
            radius=float(gun["radius"]),
            lifetime=float(gun["lifetime"]),
            kind=int(gun["kind"]),
            dx=math.cos(angle),
            dy=math.sin(angle),
        ) or fired
    if not fired:
        return False
    fighter.cooldowns["primary"] = float(gun["cooldown"])
    sim.note_ability(fighter, "primary")
    return True


def _projectile(sim, fighter, params: dict) -> bool:
    return sim.spawn_projectile(
        fighter,
        damage=float(params.get("damage", 10)),
        speed=float(params.get("speed", 260)),
        radius=float(params.get("radius", 2.5)),
        lifetime=float(params.get("lifetime", 0.8)),
        kind=int(params.get("kind", 1)),
        slow=float(params.get("slow", 0)),
        slow_dur=float(params.get("slow_dur", 0)),
    )


def _aoe(sim, fighter, params: dict) -> bool:
    sim.aoe(fighter, float(params["radius"]), float(params["damage"]), 0.0)
    return True


def _buff(sim, fighter, params: dict) -> bool:
    fighter.damage_mult = float(params.get("mult", 1.35))
    fighter.damage_mult_left = max(fighter.damage_mult_left, float(params.get("duration", 4)))
    sim.emit(type="buff", slot=fighter.slot, name="overcharge")
    return True


def _dash(sim, fighter, params: dict) -> bool:
    return sim.start_dash(
        fighter,
        distance_px=float(params.get("distance", 80)),
        duration=float(params.get("duration", 0.13)),
        phase=bool(params.get("phase", False)),
        damage=0.0,
    )


def _shield(sim, fighter, params: dict) -> bool:
    fighter.shield = max(fighter.shield, float(params.get("amount", 40)))
    fighter.shield_left = max(fighter.shield_left, float(params.get("duration", 3)))
    sim.emit(type="shield", slot=fighter.slot)
    return True


def _slam(sim, fighter, params: dict) -> bool:
    sim.aoe(fighter, float(params["radius"]), float(params["damage"]), float(params.get("knockback", 30)))
    return True


def _barrier(sim, fighter, params: dict) -> bool:
    return sim.place_barrier(fighter, int(params.get("length", 3)), float(params.get("duration", 5)))


def _heal_aoe(sim, fighter, params: dict) -> bool:
    sim.heal_aoe(fighter, float(params.get("radius", 70)), float(params.get("heal", 20)))
    return True


def _energy_gift(sim, fighter, params: dict) -> bool:
    return sim.gift_energy(fighter, float(params.get("radius", 80)), float(params.get("amount", 20)))


def _heal_zone(sim, fighter, params: dict) -> bool:
    sim.add_zone(fighter, "heal", float(params.get("radius", 64)), float(params.get("duration", 5)), float(params.get("per_sec", 10)))
    return True


def _turret(sim, fighter, params: dict) -> bool:
    return sim.place_turret(fighter, params)


def _repair(sim, fighter, params: dict) -> bool:
    sim.heal_aoe(fighter, float(params.get("radius", 60)), float(params.get("heal", 20)))
    sim.repair_turret(fighter, float(params.get("turret", 30)))
    return True


def _slow_zone(sim, fighter, params: dict) -> bool:
    sim.add_zone(fighter, "slow", float(params.get("radius", 70)), float(params.get("duration", 4)), float(params.get("factor", 0.6)))
    return True


def _drain(sim, fighter, params: dict) -> bool:
    return sim.drain(fighter, float(params.get("radius", 80)), float(params.get("drain", 20)), float(params.get("damage", 8)))


def _gravity(sim, fighter, params: dict) -> bool:
    sim.pull(fighter, float(params.get("radius", 90)), float(params.get("damage", 12)), float(params.get("pull", 30)))
    return True


def _dash_strike(sim, fighter, params: dict) -> bool:
    return sim.start_dash(
        fighter,
        distance_px=float(params.get("distance", 80)),
        duration=float(params.get("duration", 0.12)),
        phase=False,
        damage=float(params.get("damage", 18)),
    )


def _evasion(sim, fighter, params: dict) -> bool:
    fighter.evasion_left = float(params.get("duration", 1))
    fighter.evasion_speed = float(params.get("speed_mult", 1.25))
    fighter.evasion_resist = float(params.get("resist", 0.6))
    sim.emit(type="evasion", slot=fighter.slot)
    return True


def _ultimate_titan(sim, fighter, params: dict) -> bool:
    _shield(sim, fighter, params)
    sim.place_barrier(fighter, int(params.get("length", 3)), float(params.get("duration", 4)))
    return True


def _ultimate_pulse(sim, fighter, params: dict) -> bool:
    sim.add_zone(fighter, "heal", float(params.get("radius", 74)), float(params.get("duration", 5)), float(params.get("per_sec", 12)))
    sim.gift_energy(fighter, float(params.get("radius", 90)), float(params.get("amount", 18)), everyone=True)
    return True


def _ultimate_forge(sim, fighter, params: dict) -> bool:
    placed = sim.place_turret(fighter, params)
    wall = sim.place_barrier(fighter, int(params.get("length", 3)), float(params.get("duration", 6)))
    return placed or wall


def _ultimate_nova(sim, fighter, params: dict) -> bool:
    sim.pull(fighter, float(params.get("radius", 96)), float(params.get("damage", 12)), float(params.get("pull", 36)))
    sim.add_zone(fighter, "slow", float(params.get("radius", 86)), float(params.get("duration", 3.5)), float(params.get("factor", 0.55)))
    return True


HANDLERS = {
    "projectile": _projectile,
    "aoe": _aoe,
    "buff_damage": _buff,
    "dash": _dash,
    "shield": _shield,
    "slam": _slam,
    "barrier": _barrier,
    "heal_aoe": _heal_aoe,
    "energy_gift": _energy_gift,
    "heal_zone": _heal_zone,
    "turret": _turret,
    "repair_device": _repair,
    "slow_zone": _slow_zone,
    "drain": _drain,
    "gravity": _gravity,
    "dash_strike": _dash_strike,
    "evasion": _evasion,
    "ultimate_titan": _ultimate_titan,
    "ultimate_pulse": _ultimate_pulse,
    "ultimate_forge": _ultimate_forge,
    "ultimate_nova": _ultimate_nova,
}
