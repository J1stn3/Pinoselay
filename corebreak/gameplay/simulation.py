"""Authoritative match simulation. Hosts and offline matches both use this object."""

from __future__ import annotations

import json
import math
import random

from corebreak.abilities.handlers import use_ability
from corebreak.characters.registry import CharacterRegistry
from corebreak.constants import (
    CARRIER_SPEED_SCALE,
    CORE_DELIVER_RADIUS,
    CORE_PICKUP_RADIUS,
    CORE_TRANSFER_RADIUS,
    CORE_TRAVEL_MINIMUM,
    ENERGY_REGEN_DELAY,
    ENERGY_REGEN_PER_SECOND,
    MAX_PROJECTILES,
    OVERLOAD_DECAY_PER_SECOND,
    OVERLOAD_MAX,
    OVERLOAD_PER_SECOND,
    UNATTENDED_CORE_SECONDS,
)
from corebreak.gameplay.combat import apply_damage, assist_slots, give_energy, heal_fighter
from corebreak.gameplay.match_config import MatchConfig
from corebreak.gameplay.modes import make_rules
from corebreak.gameplay.types import (
    Barrier,
    Command,
    ControlPoint,
    Core,
    EffectZone,
    Fighter,
    Pickup,
    Projectile,
    Turret,
)
from corebreak.maps.loader import ArenaMap
from corebreak.utilities.math_utils import aim_vector, circle_hits_rect, clamp, clamp_direction, distance, finite
from corebreak.utilities.paths import config_dir

ABILITY_EDGES = (
    ("secondary", "secondary"),
    ("ability_q", "ability_q"),
    ("ability_e", "ability_e"),
    ("ultimate", "ultimate"),
    ("dash", "dash"),
)


class Simulation:
    def __init__(self, config: MatchConfig, arena: ArenaMap, registry: CharacterRegistry) -> None:
        self.config = config
        self.arena = arena
        self.registry = registry
        self.rng = random.Random(config.seed)
        self.score_values = json.loads((config_dir() / "scoring" / "default.json").read_text(encoding="utf-8"))
        self.tick = 0
        self.elapsed = 0.0
        self.time_left = config.duration
        self.countdown = 1.0 if config.mode in ("tutorial", "practice") else 3.0
        self.state = "countdown"
        self.finished = False
        self.outcome: dict | None = None
        self.events: list[dict] = []
        self.pending_sounds: list[dict] = []
        self.fighters: list[Fighter] = []
        self.projectiles: list[Projectile] = []
        self.turrets: list[Turret] = []
        self.barriers: list[Barrier] = []
        self.zones: list[EffectZone] = []
        self.pickups: list[Pickup] = []
        self.dynamic_blocks: set[tuple[int, int]] = set()
        self.doors_closed = False
        self.door_timer = 0.0
        self.block_epoch = 0
        self.pickup_returns: list[tuple[str, float, tuple[int, int] | None]] = []
        self.next_projectile = 1
        self.next_slot = max((slot.slot for slot in config.slots), default=0) + 1
        self.team_scores: dict[int, int] = {}
        self.prev_commands: dict[int, Command] = {}
        self.tutorial = {
            "distance": 0.0,
            "aim": 0.0,
            "hits": 0,
            "ability": False,
            "dash": False,
            "station": False,
            "capture": False,
            "deliver": False,
            "transfer": False,
            "cover": 0.0,
            "text": "",
            "index": 0,
            "total": 0,
        }
        self.wave = 0
        self.intermission = 0.0
        spawn = arena.center(arena.core_spawn)
        self.core = Core(x=spawn[0], y=spawn[1], spawn_x=spawn[0], spawn_y=spawn[1], anchor_x=spawn[0], anchor_y=spawn[1])
        self.reactor_x, self.reactor_y = spawn
        self.reactor_hp = 0.0
        self.reactor_max = 300.0
        self._build_fighters()
        self.control_points = self._build_points()
        if not config.core_enabled:
            self.core.state = "locked"
        self.rules = make_rules(self)
        self.rules.on_begin(self)
        self._seed_pickups()

    def definition(self, character_id: str):
        return self.registry.get(character_id)

    def by_slot(self, slot: int) -> Fighter | None:
        for fighter in self.fighters:
            if fighter.slot == slot:
                return fighter
        return None

    def local_fighter(self) -> Fighter | None:
        for fighter in self.fighters:
            if fighter.is_local:
                return fighter
        return self.fighters[0] if self.fighters else None

    def emit(self, **payload) -> None:
        self.events.append(payload)
        if len(self.events) > 48:
            del self.events[:-48]
        sound = _sound_name(payload)
        if not sound:
            return
        try:
            slot = int(payload.get("slot", -1))
        except (TypeError, ValueError):
            slot = -1
        item = {"name": sound, "slot": slot}
        shots = sum(1 for queued in self.pending_sounds if queued["name"] == "shoot")
        if sound == "shoot" and shots >= 2:
            return
        if len(self.pending_sounds) < 6:
            self.pending_sounds.append(item)
            return
        if sound in ("go", "core_deliver", "down", "core_pickup"):
            for index, queued in enumerate(self.pending_sounds):
                if queued["name"] == "shoot":
                    self.pending_sounds[index] = item
                    return

    def note_ability(self, fighter: Fighter, slot: str) -> None:
        self.emit(type="ability", slot=fighter.slot, ability=slot)
        if not fighter.is_local:
            return
        if slot == "dash":
            self.tutorial["dash"] = True
        elif slot != "primary":
            self.tutorial["ability"] = True

    def step(self, dt: float, commands: dict[int, Command] | None = None) -> None:
        commands = commands or {}
        self.tick += 1
        for fighter in self.fighters:
            fighter.prev_x, fighter.prev_y = fighter.x, fighter.y
        self.core.prev_x, self.core.prev_y = self.core.x, self.core.y
        for projectile in self.projectiles:
            projectile.prev_x, projectile.prev_y = projectile.x, projectile.y
        cleaned = {slot: self._clean(command) for slot, command in commands.items()}
        self._apply_aim_and_tutorial(cleaned, dt)
        if self.state == "countdown":
            self.countdown = max(0.0, self.countdown - dt)
            if self.countdown <= 0 and not self.finished:
                self.state = "playing"
                for fighter in self.fighters:
                    if fighter.alive:
                        fighter.invuln_left = self.config.invuln
                self.emit(type="go")
            return
        if self.finished or self.state not in ("playing", "overtime"):
            return
        self.elapsed += dt
        if self.rules.allows_match_end():
            self.time_left = max(0.0, self.time_left - dt)
        self._tick_doors(dt)
        self._tick_barriers(dt)
        self._tick_fighters(dt, cleaned)
        self._tick_projectiles(dt)
        self._tick_turrets(dt)
        self._tick_zones(dt)
        self._tick_core(dt, cleaned)
        self._tick_pickups(dt)
        self._tick_hazards(dt)
        self._tick_control(dt)
        self._tick_respawns(dt)
        self._separate()
        if self.core.state == "carried" and self.core.owner is not None:
            owner = self.by_slot(self.core.owner)
            if owner is not None:
                self.core.x, self.core.y = owner.x, owner.y - 8
        for slot, command in cleaned.items():
            self.prev_commands[slot] = command
        self.rules.on_step(self, dt)
        if not self.finished:
            self._check_end()

    def finish(self, kind: str, team: int | None = None, slot: int | None = None) -> None:
        if self.finished:
            return
        self.finished = True
        self.state = "completed"
        self.outcome = {
            "kind": kind,
            "team": team,
            "slot": slot,
            "waves": self.wave,
            "duration": self.elapsed,
            "blue": self.team_scores.get(0, 0),
            "red": self.team_scores.get(1, 0),
        }
        self.emit(type="match_end", kind=kind)

    def award(self, fighter: Fighter | None, action: str) -> None:
        if fighter is None or fighter.is_dummy or fighter.statue or self.finished:
            return
        points = int(self.score_values.get(action, 0))
        if points <= 0:
            return
        fighter.score += points
        if action in ("defense_objective", "station_capture"):
            fighter.objectives += 1
        if self.config.team_scoring:
            self.team_scores[fighter.team] = self.team_scores.get(fighter.team, 0) + points
        self.emit(type="score", slot=fighter.slot, action=action, points=points)
        if self.state == "overtime":
            self._check_end()

    def alive_enemies(self) -> int:
        return sum(1 for fighter in self.fighters if fighter.team == 1 and fighter.alive and fighter.is_ai)

    def line_of_sight(self, x1: float, y1: float, x2: float, y2: float) -> bool:
        travel = distance(x1, y1, x2, y2)
        steps = max(1, int(travel // 6))
        tile = self.arena.tile_size
        for index in range(1, steps):
            blend = index / steps
            x = x1 + (x2 - x1) * blend
            y = y1 + (y2 - y1) * blend
            if self.is_blocked(int(x // tile), int(y // tile)):
                return False
        return True

    def is_blocked(self, tx: int, ty: int) -> bool:
        if self.arena.is_static_blocked(tx, ty):
            return True
        if (tx, ty) in self.dynamic_blocks:
            return True
        return self.doors_closed and (tx, ty) in self.arena.doors

    def blocked_circle(self, x: float, y: float, radius: float) -> bool:
        return self._blocked_circle(x, y, radius)

    def find_free(self, x: float, y: float, radius: float) -> tuple[float, float]:
        if not self._blocked_circle(x, y, radius):
            return x, y
        tile = self.arena.tile_size
        for ring in range(1, 8):
            for angle in range(0, 360, 30):
                rad = math.radians(angle)
                nx = x + math.cos(rad) * ring * tile
                ny = y + math.sin(rad) * ring * tile
                if not self._blocked_circle(nx, ny, radius):
                    return nx, ny
        return self.core.spawn_x, self.core.spawn_y

    def near_wall(self, fighter: Fighter) -> bool:
        tile = self.arena.tile_size
        tx = int(fighter.x // tile)
        ty = int(fighter.y // tile)
        return any(self.is_blocked(tx + ox, ty + oy) for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)))

    def spawn_projectile(
        self,
        fighter: Fighter,
        damage: float,
        speed: float,
        radius: float,
        lifetime: float,
        kind: int,
        slow: float = 0.0,
        slow_dur: float = 0.0,
        dx: float | None = None,
        dy: float | None = None,
    ) -> bool:
        if len(self.projectiles) >= MAX_PROJECTILES:
            return False
        if dx is None or dy is None:
            dx, dy = aim_vector(fighter.aim_x, fighter.aim_y)
        projectile = Projectile(
            pid=self.next_projectile,
            owner=fighter.slot,
            team=fighter.team,
            x=fighter.x + dx * (fighter.radius + 4),
            y=fighter.y + dy * (fighter.radius + 4),
            prev_x=fighter.x,
            prev_y=fighter.y,
            dx=dx,
            dy=dy,
            speed=speed,
            damage=self.scaled_damage(fighter, damage),
            radius=radius,
            lifetime=lifetime,
            kind=kind,
            slow=slow,
            slow_dur=slow_dur,
        )
        self.next_projectile += 1
        self.projectiles.append(projectile)
        fighter.shots += 1
        fighter.noise_time = self.elapsed
        self.emit(type="sfx", name="shoot", slot=fighter.slot, x=fighter.x, y=fighter.y)
        return True

    def scaled_damage(self, fighter: Fighter, amount: float) -> float:
        multiplier = fighter.damage_mult if fighter.damage_mult_left > 0 else 1.0
        return amount * multiplier * fighter.damage_scale

    def aoe(self, fighter: Fighter, radius: float, damage: float, knockback: float) -> None:
        amount = self.scaled_damage(fighter, damage)
        for other in self.fighters:
            if not self._hostile(fighter, other):
                continue
            if distance(fighter.x, fighter.y, other.x, other.y) <= radius + other.radius:
                self.hurt(other, amount, fighter, "aoe")
                if knockback > 0 and other.alive:
                    dx = other.x - fighter.x
                    dy = other.y - fighter.y
                    scale = math.hypot(dx, dy) or 1.0
                    self._translate(other, dx / scale * knockback, dy / scale * knockback, False)
        self.emit(type="aoe", x=fighter.x, y=fighter.y, radius=radius)

    def start_dash(self, fighter: Fighter, distance_px: float, duration: float, phase: bool, damage: float) -> bool:
        dx, dy = aim_vector(fighter.aim_x, fighter.aim_y)
        duration = max(0.05, duration)
        fighter.dash_vx = dx * distance_px / duration
        fighter.dash_vy = dy * distance_px / duration
        fighter.dash_left = duration
        fighter.phase_left = duration if phase else 0.0
        if damage > 0:
            fighter.strike_left = duration
            fighter.strike_damage = self.scaled_damage(fighter, damage)
            fighter.strike_hits = set()
        self.emit(type="dash", slot=fighter.slot)
        return True

    def place_barrier(self, fighter: Fighter, length: int, duration: float) -> bool:
        tile = self.arena.tile_size
        ax, ay = aim_vector(fighter.aim_x, fighter.aim_y)
        px, py = -ay, ax
        origin_x = fighter.x + ax * (fighter.radius + tile)
        origin_y = fighter.y + ay * (fighter.radius + tile)
        tiles: list[tuple[int, int]] = []
        for offset in range(-(length // 2), length // 2 + 1):
            tx = int((origin_x + px * offset * tile) // tile)
            ty = int((origin_y + py * offset * tile) // tile)
            if self.is_blocked(tx, ty):
                continue
            center = self.arena.center((tx, ty))
            if any(other.alive and distance(center[0], center[1], other.x, other.y) < other.radius + 2 for other in self.fighters):
                continue
            tiles.append((tx, ty))
        if not tiles:
            return False
        self.barriers.append(Barrier(tiles=tiles, time=duration))
        self.dynamic_blocks.update(tiles)
        self.block_epoch += 1
        self.emit(type="barrier", slot=fighter.slot)
        return True

    def place_turret(self, fighter: Fighter, params: dict) -> bool:
        dx, dy = aim_vector(fighter.aim_x, fighter.aim_y)
        x = fighter.x + dx * 22
        y = fighter.y + dy * 22
        if self._blocked_circle(x, y, 6):
            x, y = self.find_free(x, y, 6)
            if self._blocked_circle(x, y, 6):
                return False
        self.turrets = [turret for turret in self.turrets if turret.owner != fighter.slot]
        self.turrets.append(
            Turret(
                owner=fighter.slot,
                team=fighter.team,
                x=x,
                y=y,
                lifetime=float(params.get("lifetime", 10)),
                damage=float(params.get("damage", 8)),
                range=float(params.get("range", 150)),
                fire_rate=float(params.get("fire_rate", 0.7)),
            )
        )
        self.emit(type="turret", slot=fighter.slot)
        return True

    def repair_turret(self, fighter: Fighter, amount: float) -> None:
        for turret in self.turrets:
            if turret.owner == fighter.slot:
                turret.health = min(45.0, turret.health + amount)

    def heal_aoe(self, fighter: Fighter, radius: float, amount: float) -> None:
        for other in self.fighters:
            if not other.alive or other.is_dummy:
                continue
            if other.team != fighter.team and other is not fighter:
                continue
            if distance(fighter.x, fighter.y, other.x, other.y) <= radius:
                healed = heal_fighter(other, amount)
                if healed:
                    self.emit(type="heal", slot=other.slot, amount=healed)
        self.emit(type="aoe", x=fighter.x, y=fighter.y, radius=radius)

    def gift_energy(self, fighter: Fighter, radius: float, amount: float, everyone: bool = False) -> bool:
        allies = [
            other
            for other in self.fighters
            if other.alive and other.team == fighter.team and other.slot != fighter.slot and not other.is_dummy
            and distance(fighter.x, fighter.y, other.x, other.y) <= radius
        ]
        if not allies:
            return False
        if not everyone:
            allies = [min(allies, key=lambda other: distance(fighter.x, fighter.y, other.x, other.y))]
        for ally in allies:
            give_energy(ally, amount)
            self.emit(type="energy", slot=ally.slot)
        return True

    def add_zone(self, fighter: Fighter, kind: str, radius: float, duration: float, magnitude: float) -> None:
        self.zones.append(EffectZone(kind, fighter.slot, fighter.team, fighter.x, fighter.y, radius, duration, magnitude))

    def drain(self, fighter: Fighter, radius: float, amount: float, damage: float) -> bool:
        hit = False
        for other in self.fighters:
            if not self._hostile(fighter, other):
                continue
            if distance(fighter.x, fighter.y, other.x, other.y) > radius:
                continue
            taken = min(other.energy, amount)
            other.energy -= taken
            give_energy(fighter, taken * 0.5)
            self.hurt(other, self.scaled_damage(fighter, damage), fighter, "drain")
            hit = True
        return hit

    def pull(self, fighter: Fighter, radius: float, damage: float, pull: float) -> None:
        amount = self.scaled_damage(fighter, damage)
        for other in self.fighters:
            if not self._hostile(fighter, other):
                continue
            if distance(fighter.x, fighter.y, other.x, other.y) > radius:
                continue
            self.hurt(other, amount, fighter, "pull")
            if other.alive:
                dx = fighter.x - other.x
                dy = fighter.y - other.y
                scale = math.hypot(dx, dy) or 1.0
                self._translate(other, dx / scale * pull, dy / scale * pull, False)

    def hurt(self, target: Fighter, amount: float, attacker: Fighter | None, cause: str) -> None:
        applied, died = apply_damage(target, amount, attacker, self.elapsed)
        if applied <= 0 and not died:
            return
        self.emit(type="damage", slot=target.slot, amount=applied, x=target.x, y=target.y, cause=cause)
        if attacker is not None and cause == "projectile" and applied > 0:
            attacker.hits += 1
            if attacker.is_local and target.is_dummy:
                self.tutorial["hits"] += 1
        if died:
            self._eliminate(target, attacker)

    def spawn_dummy(self, x: float, y: float, moving: bool) -> Fighter:
        x, y = self.find_free(x, y, 6)
        fighter = self._new_fighter(
            slot=self._take_slot(),
            name="TARGET",
            character_id="volt",
            team=99,
            is_ai=False,
            is_human=False,
            is_local=False,
            player_key=f"dummy-{self.next_slot}",
            difficulty="easy",
            x=x,
            y=y,
            health_scale=0.5,
            damage_scale=0.0,
            respawn=True,
            dummy=True,
        )
        fighter.max_health = 50
        fighter.health = 50
        self.fighters.append(fighter)
        return fighter

    def spawn_wave_enemy(self, wave: int, name: str | None = None, health_scale: float = 1.0, damage_scale: float = 1.0, difficulty: str | None = None) -> Fighter:
        pool = self.arena.spawns["red"] or self.arena.spawns["ffa"]
        tile_pos = pool[self.rng.randrange(len(pool))]
        x, y = self.find_free(*self.arena.center(tile_pos), 6.2)
        roster = self.registry.ids()
        character_id = roster[(wave + len(self.fighters)) % len(roster)]
        fighter = self._new_fighter(
            slot=self._take_slot(),
            name=name or f"WAVE {wave}",
            character_id=character_id,
            team=1,
            is_ai=True,
            is_human=False,
            is_local=False,
            player_key=f"wave-{self.next_slot}",
            difficulty=difficulty or ("easy", "normal", "hard", "expert")[min(3, max(0, wave - 1))],
            x=x,
            y=y,
            health_scale=health_scale,
            damage_scale=damage_scale,
            respawn=False,
            dummy=False,
            gun=self.rng.choice(("rifle", "shotgun", "sniper", "pistol", "missile")),
        )
        self.fighters.append(fighter)
        self.team_scores.setdefault(1, 0)
        self.emit(type="spawn", slot=fighter.slot)
        return fighter

    def export_state(self, consume_sounds: bool = False) -> dict:
        sounds = list(self.pending_sounds)
        if consume_sounds:
            self.pending_sounds.clear()
        return {
            "tick": self.tick,
            "state": self.state,
            "time_left": self.time_left,
            "elapsed": self.elapsed,
            "countdown": self.countdown,
            "team_scores": dict(self.team_scores),
            "wave": self.wave,
            "intermission": self.intermission,
            "reactor": self.reactor_hp,
            "finished": self.finished,
            "outcome": self.outcome,
            "core": {
                "x": self.core.x,
                "y": self.core.y,
                "prev_x": self.core.prev_x,
                "prev_y": self.core.prev_y,
                "state": self.core.state,
                "owner": -1 if self.core.owner is None else self.core.owner,
                "overload": self.core.overload,
            },
            "players": [
                {
                    "slot": fighter.slot,
                    "x": fighter.x,
                    "y": fighter.y,
                    "prev_x": fighter.prev_x,
                    "prev_y": fighter.prev_y,
                    "aim_x": fighter.aim_x,
                    "aim_y": fighter.aim_y,
                    "hp": fighter.health,
                    "max_hp": fighter.max_health,
                    "en": fighter.energy,
                    "alive": fighter.alive,
                    "team": fighter.team,
                    "character": fighter.character_id,
                    "score": fighter.score,
                    "shield": fighter.shield,
                    "supply": fighter.supply,
                    "carrying": fighter.carrying,
                    "respawn": fighter.respawn_left,
                    "name": fighter.name,
                    "ai": fighter.is_ai,
                    "dummy": fighter.is_dummy,
                    "wave": str(fighter.player_key).startswith("wave-"),
                    "stun": fighter.stun_left > 0,
                    "move_scale": self._status_speed(fighter),
                    "pad_x": fighter.pad_x,
                    "pad_y": fighter.pad_y,
                    "cd": [fighter.cooldowns.get(slot, 0.0) for slot in ("primary", "secondary", "ability_q", "ability_e", "ultimate", "dash")],
                }
                for fighter in self.fighters
            ],
            "doors_closed": self.doors_closed,
            "pickups": [{"kind": pickup.kind, "x": pickup.x, "y": pickup.y} for pickup in self.pickups],
            "projectiles": [
                {"x": projectile.x, "y": projectile.y, "owner": projectile.owner, "kind": projectile.kind}
                for projectile in self.projectiles
            ],
            "barriers": [{"tiles": [tuple(tile) for tile in barrier.tiles]} for barrier in self.barriers],
            "turrets": [{"x": turret.x, "y": turret.y, "owner": turret.owner, "hp": turret.health} for turret in self.turrets],
            "zones": [{"kind": zone.kind, "x": zone.x, "y": zone.y, "radius": zone.radius, "team": zone.team} for zone in self.zones],
            "points": [_point_state(point) for point in self.control_points],
            "sounds": sounds,
        }

    def _build_fighters(self) -> None:
        per_team: dict[int, int] = {}
        solo_index = 0
        for spec in self.config.slots:
            individual = spec.team >= 10 or not self.config.team_scoring
            if individual:
                point = self._spawn_tile(spec.team, solo_index)
                solo_index += 1
            else:
                per_team[spec.team] = per_team.get(spec.team, 0)
                point = self._spawn_tile(spec.team, per_team[spec.team])
                per_team[spec.team] += 1
            x, y = self.arena.center(point)
            fighter = self._new_fighter(
                slot=spec.slot,
                name=spec.name,
                character_id=spec.character_id,
                team=spec.team,
                is_ai=spec.is_ai,
                is_human=not spec.is_ai and not spec.is_dummy and not spec.statue,
                is_local=spec.is_local,
                player_key=spec.player_key,
                difficulty=spec.difficulty,
                x=x,
                y=y,
                health_scale=spec.health_scale,
                damage_scale=spec.damage_scale,
                respawn=spec.respawn,
                dummy=spec.is_dummy,
                statue=spec.statue,
                skin=spec.skin,
                gun=spec.gun,
            )
            if spec.team == 1:
                pad = self.arena.red_base
            elif spec.team >= 10 or not self.config.team_scoring:
                pad = point
            else:
                pad = self.arena.blue_base
            fighter.pad_x, fighter.pad_y = self.arena.center(pad)
            self.fighters.append(fighter)
            self.team_scores.setdefault(spec.team, 0)

    def _spawn_tile(self, team: int, index: int) -> tuple[int, int]:
        if team == 1:
            pool = self.arena.spawns["red"] or self.arena.spawns["blue"]
        elif team >= 10 or not self.config.team_scoring:
            pool = self.arena.spawns["ffa"] or self.arena.spawns["blue"]
        else:
            pool = self.arena.spawns["blue"] or self.arena.spawns["ffa"]
        return pool[index % len(pool)]

    def _new_fighter(self, **kwargs) -> Fighter:
        definition = self.definition(kwargs["character_id"])
        health = definition.max_health * kwargs["health_scale"]
        fighter = Fighter(
            slot=kwargs["slot"],
            name=kwargs["name"],
            character_id=definition.id,
            team=kwargs["team"],
            is_ai=kwargs["is_ai"],
            is_human=kwargs["is_human"],
            is_local=kwargs["is_local"],
            player_key=kwargs["player_key"],
            difficulty=kwargs["difficulty"],
            x=kwargs["x"],
            y=kwargs["y"],
            radius=definition.radius,
            health=health,
            energy=definition.max_energy,
            max_health=health,
            max_energy=definition.max_energy,
            speed=definition.speed,
            color=definition.color,
            damage_scale=kwargs["damage_scale"],
            skin=kwargs.get("skin", "standard"),
            gun=kwargs.get("gun", "rifle"),
            is_dummy=kwargs["dummy"],
            statue=kwargs.get("statue", False),
            respawn_enabled=kwargs["respawn"],
        )
        fighter.prev_x = fighter.x
        fighter.prev_y = fighter.y
        fighter.spawn_x = fighter.x
        fighter.spawn_y = fighter.y
        fighter.last_free_x = fighter.x
        fighter.last_free_y = fighter.y
        fighter.pad_x = fighter.x
        fighter.pad_y = fighter.y
        return fighter

    def _take_slot(self) -> int:
        slot = self.next_slot
        self.next_slot += 1
        return slot

    def _build_points(self) -> list[ControlPoint]:
        points: list[ControlPoint] = []
        tile = self.arena.tile_size
        for group in self.arena.zones:
            sx = sum(self.arena.center(tile_pos)[0] for tile_pos in group) / len(group)
            sy = sum(self.arena.center(tile_pos)[1] for tile_pos in group) / len(group)
            points.append(ControlPoint(tiles=list(group), x=sx, y=sy))
        return points

    def _clean(self, command: Command) -> Command:
        if not all(finite(getattr(command, name)) for name in ("move_x", "move_y", "aim_x", "aim_y")):
            return Command()
        cleaned = command.clone()
        cleaned.move_x, cleaned.move_y = clamp_direction(command.move_x, command.move_y)
        cleaned.aim_x, cleaned.aim_y = aim_vector(command.aim_x, command.aim_y)
        return cleaned

    def _apply_aim_and_tutorial(self, commands: dict[int, Command], dt: float) -> None:
        del dt
        for fighter in self.fighters:
            command = commands.get(fighter.slot)
            if command is None or not fighter.alive:
                continue
            previous = math.atan2(fighter.aim_y, fighter.aim_x)
            fighter.aim_x, fighter.aim_y = command.aim_x, command.aim_y
            if fighter.is_local and self.state == "playing":
                current = math.atan2(fighter.aim_y, fighter.aim_x)
                delta = abs(math.atan2(math.sin(current - previous), math.cos(current - previous)))
                self.tutorial["aim"] += delta

    def _tick_doors(self, dt: float) -> None:
        if not self.arena.doors:
            return
        self.door_timer += dt
        if self.door_timer < 8.0:
            return
        self.door_timer = 0.0
        self.doors_closed = not self.doors_closed
        self.block_epoch += 1
        for fighter in self.fighters:
            if fighter.alive and self._blocked_circle(fighter.x, fighter.y, fighter.radius):
                fighter.x, fighter.y = self.find_free(fighter.x, fighter.y, fighter.radius)

    def _tick_barriers(self, dt: float) -> None:
        before = set(self.dynamic_blocks)
        for barrier in self.barriers:
            barrier.time -= dt
        self.barriers = [barrier for barrier in self.barriers if barrier.time > 0]
        blocks: set[tuple[int, int]] = set()
        for barrier in self.barriers:
            blocks.update(barrier.tiles)
        self.dynamic_blocks = blocks
        if blocks != before:
            self.block_epoch += 1

    def _tick_fighters(self, dt: float, commands: dict[int, Command]) -> None:
        for fighter in self.fighters:
            self._tick_status(fighter, dt)
            if not fighter.alive or fighter.statue:
                continue
            command = commands.get(fighter.slot, Command())
            if fighter.stun_left > 0:
                continue
            if fighter.dash_left > 0:
                fighter.dash_left -= dt
                self._translate(fighter, fighter.dash_vx * dt, fighter.dash_vy * dt, fighter.phase_left > 0)
                if fighter.phase_left > 0:
                    fighter.phase_left = max(0.0, fighter.phase_left - dt)
                    if fighter.dash_left <= 0 and self._blocked_circle(fighter.x, fighter.y, fighter.radius):
                        fighter.x, fighter.y = fighter.last_free_x, fighter.last_free_y
            else:
                self._steer(fighter, command, dt)
            if fighter.strike_left > 0:
                fighter.strike_left = max(0.0, fighter.strike_left - dt)
                for other in self.fighters:
                    if other.slot in fighter.strike_hits or not self._hostile(fighter, other):
                        continue
                    if distance(fighter.x, fighter.y, other.x, other.y) <= fighter.radius + other.radius + 4:
                        fighter.strike_hits.add(other.slot)
                        self.hurt(other, fighter.strike_damage, fighter, "strike")
            if fighter.is_local:
                self.tutorial["distance"] += distance(fighter.prev_x, fighter.prev_y, fighter.x, fighter.y)
            if fighter.is_dummy or fighter.statue:
                continue
            if command.fire:
                use_ability(self, fighter, "primary")
            for attr, slot in ABILITY_EDGES:
                if self._pressed(fighter.slot, command, attr):
                    use_ability(self, fighter, slot)
            if self.config.unlimited_energy:
                fighter.energy = fighter.max_energy

    def _tick_status(self, fighter: Fighter, dt: float) -> None:
        fighter.invuln_left = max(0.0, fighter.invuln_left - dt)
        fighter.stun_left = max(0.0, fighter.stun_left - dt)
        fighter.shield_left = max(0.0, fighter.shield_left - dt)
        if fighter.shield_left <= 0:
            fighter.shield = 0.0
        fighter.supply_left = max(0.0, fighter.supply_left - dt)
        if fighter.supply_left <= 0:
            fighter.supply = 0
        fighter.damage_mult_left = max(0.0, fighter.damage_mult_left - dt)
        if fighter.damage_mult_left <= 0:
            fighter.damage_mult = 1.0
        fighter.haste_left = max(0.0, fighter.haste_left - dt)
        fighter.slow_left = max(0.0, fighter.slow_left - dt)
        fighter.evasion_left = max(0.0, fighter.evasion_left - dt)
        fighter.transfer_cd = max(0.0, fighter.transfer_cd - dt)
        fighter.hit_flash = max(0.0, fighter.hit_flash - dt)
        for slot in list(fighter.cooldowns):
            fighter.cooldowns[slot] = max(0.0, fighter.cooldowns[slot] - dt)
        if fighter.alive and fighter.energy_regen_delay > 0:
            fighter.energy_regen_delay = max(0.0, fighter.energy_regen_delay - dt)
        elif fighter.alive:
            rate = ENERGY_REGEN_PER_SECOND
            if fighter.carrying and self.core.overload >= 50:
                rate *= 0.5
            fighter.energy = min(fighter.max_energy, fighter.energy + rate * dt)

    def _status_speed(self, fighter: Fighter) -> float:
        scale = 1.0
        if fighter.haste_left > 0:
            scale *= fighter.haste_mult
        if fighter.slow_left > 0:
            scale *= fighter.slow_factor
        if fighter.evasion_left > 0:
            scale *= fighter.evasion_speed
        return scale

    def _steer(self, fighter: Fighter, command: Command, dt: float) -> None:
        speed = fighter.speed
        if fighter.carrying:
            speed *= CARRIER_SPEED_SCALE
            if self.core.overload >= 50:
                speed *= 0.9
            if self.core.overload >= 80:
                speed *= 0.85
        if fighter.haste_left > 0:
            speed *= fighter.haste_mult
        if fighter.slow_left > 0:
            speed *= fighter.slow_factor
        if fighter.evasion_left > 0:
            speed *= fighter.evasion_speed
        target_x = command.move_x * speed
        target_y = command.move_y * speed
        tile = self.arena.tile_size
        tx = int(fighter.x // tile)
        ty = int(fighter.y // tile)
        if (tx, ty) in self.arena.ice:
            blend = min(1.0, dt * 2.4)
            fighter.vx += (target_x - fighter.vx) * blend
            fighter.vy += (target_y - fighter.vy) * blend
        else:
            fighter.vx, fighter.vy = target_x, target_y
        self._translate(fighter, fighter.vx * dt, fighter.vy * dt, False)

    def _translate(self, fighter: Fighter, dx: float, dy: float, phase: bool) -> None:
        if phase:
            fighter.x += dx
            fighter.y += dy
            self._clamp_inside(fighter)
            if not self._blocked_circle(fighter.x, fighter.y, fighter.radius):
                fighter.last_free_x, fighter.last_free_y = fighter.x, fighter.y
            return
        fighter.x += dx
        if self._blocked_circle(fighter.x, fighter.y, fighter.radius):
            fighter.x -= dx
        fighter.y += dy
        if self._blocked_circle(fighter.x, fighter.y, fighter.radius):
            fighter.y -= dy
        self._clamp_inside(fighter)
        if not self._blocked_circle(fighter.x, fighter.y, fighter.radius):
            fighter.last_free_x, fighter.last_free_y = fighter.x, fighter.y

    def _clamp_inside(self, fighter: Fighter) -> None:
        limit_x = self.arena.pixel_width - fighter.radius
        limit_y = self.arena.pixel_height - fighter.radius
        fighter.x = clamp(fighter.x, fighter.radius, limit_x)
        fighter.y = clamp(fighter.y, fighter.radius, limit_y)

    def _pressed(self, slot: int, command: Command, attr: str) -> bool:
        previous = self.prev_commands.get(slot)
        return bool(getattr(command, attr)) and not bool(getattr(previous, attr) if previous else False)

    def _tick_projectiles(self, dt: float) -> None:
        alive: list[Projectile] = []
        for projectile in self.projectiles:
            projectile.lifetime -= dt
            if projectile.lifetime <= 0:
                if projectile.kind == 8:
                    self._missile_blast(projectile, None)
                continue
            travel = projectile.speed * dt
            steps = max(1, int(travel // 4))
            step = travel / steps
            hit = False
            struck: Fighter | None = None
            for _ in range(steps):
                projectile.x += projectile.dx * step
                projectile.y += projectile.dy * step
                tile = self.arena.tile_size
                if self.is_blocked(int(projectile.x // tile), int(projectile.y // tile)):
                    hit = True
                    break
                owner = self.by_slot(projectile.owner)
                for fighter in self.fighters:
                    if owner is None or not self._hostile(owner, fighter):
                        continue
                    if distance(projectile.x, projectile.y, fighter.x, fighter.y) <= projectile.radius + fighter.radius:
                        if projectile.slow > 0:
                            self._slow(fighter, projectile.slow, projectile.slow_dur)
                        self.hurt(fighter, projectile.damage, owner, "projectile")
                        struck = fighter
                        hit = True
                        break
                if hit:
                    break
                for turret in self.turrets:
                    if turret.team == projectile.team and not self.config.friendly_fire:
                        continue
                    if distance(projectile.x, projectile.y, turret.x, turret.y) <= projectile.radius + 7:
                        turret.health -= projectile.damage
                        hit = True
                        break
            if hit and projectile.kind == 8:
                self._missile_blast(projectile, struck)
            if not hit:
                alive.append(projectile)
        self.projectiles = alive
        self.turrets = [turret for turret in self.turrets if turret.health > 0 and turret.lifetime > 0]

    def _missile_blast(self, projectile: Projectile, struck: Fighter | None) -> None:
        owner = self.by_slot(projectile.owner)
        if owner is None:
            return
        radius = 32.0
        amount = self.scaled_damage(owner, 16.0)
        for other in self.fighters:
            if struck is not None and other.slot == struck.slot:
                continue
            if not self._hostile(owner, other):
                continue
            if distance(projectile.x, projectile.y, other.x, other.y) <= radius + other.radius:
                self.hurt(other, amount, owner, "aoe")
        self.emit(type="aoe", x=projectile.x, y=projectile.y, radius=radius)

    def _slow(self, fighter: Fighter, factor: float, duration: float) -> None:
        if fighter.slow_left <= 0 or factor < fighter.slow_factor:
            fighter.slow_factor = factor
        fighter.slow_left = max(fighter.slow_left, duration)

    def _tick_turrets(self, dt: float) -> None:
        for turret in self.turrets:
            turret.lifetime -= dt
            turret.cooldown -= dt
            if turret.cooldown > 0:
                continue
            owner = self.by_slot(turret.owner)
            if owner is None or not owner.alive:
                continue
            target = None
            best = turret.range
            for fighter in self.fighters:
                if not self._hostile(owner, fighter):
                    continue
                gap = distance(turret.x, turret.y, fighter.x, fighter.y)
                if gap < best and self.line_of_sight(turret.x, turret.y, fighter.x, fighter.y):
                    best = gap
                    target = fighter
            if target is None:
                continue
            turret.cooldown = turret.fire_rate
            dx, dy = aim_vector(target.x - turret.x, target.y - turret.y)
            if len(self.projectiles) >= MAX_PROJECTILES:
                continue
            projectile = Projectile(
                pid=self.next_projectile,
                owner=owner.slot,
                team=turret.team,
                x=turret.x + dx * 8,
                y=turret.y + dy * 8,
                prev_x=turret.x,
                prev_y=turret.y,
                dx=dx,
                dy=dy,
                speed=240,
                damage=turret.damage,
                radius=2.4,
                lifetime=0.7,
                kind=7,
            )
            self.next_projectile += 1
            self.projectiles.append(projectile)

    def _tick_zones(self, dt: float) -> None:
        for zone in self.zones:
            zone.duration -= dt
            owner = self.by_slot(zone.owner)
            for fighter in self.fighters:
                if not fighter.alive or distance(zone.x, zone.y, fighter.x, fighter.y) > zone.radius:
                    continue
                if zone.kind == "heal" and fighter.team == zone.team:
                    heal_fighter(fighter, zone.magnitude * dt)
                elif zone.kind == "slow" and owner is not None and self._hostile(owner, fighter):
                    self._slow(fighter, zone.magnitude, 0.2)
        self.zones = [zone for zone in self.zones if zone.duration > 0]

    def _tick_core(self, dt: float, commands: dict[int, Command]) -> None:
        if not self.config.core_enabled:
            return
        core = self.core
        if core.state == "respawn":
            core.respawn_left -= dt
            if core.respawn_left <= 0:
                core.state = "idle"
                core.x, core.y = core.spawn_x, core.spawn_y
                core.overload = 0.0
                core.owner = None
                core.anchor_x, core.anchor_y = core.spawn_x, core.spawn_y
            return
        if core.state == "carried":
            owner = self.by_slot(core.owner) if core.owner is not None else None
            if owner is None or not owner.alive:
                if owner is not None:
                    self._drop_core(owner)
                else:
                    core.state = "dropped"
                return
            if self.config.overload:
                core.overload = min(OVERLOAD_MAX, core.overload + OVERLOAD_PER_SECOND * dt)
                if core.overload >= OVERLOAD_MAX:
                    self._drop_core(owner)
                    self.emit(type="overload", slot=owner.slot)
                    return
            if distance(owner.x, owner.y, owner.pad_x, owner.pad_y) <= CORE_DELIVER_RADIUS:
                if distance(owner.x, owner.y, core.anchor_x, core.anchor_y) >= CORE_TRAVEL_MINIMUM:
                    self._deliver(owner)
                    return
            command = commands.get(owner.slot, Command())
            if self._pressed(owner.slot, command, "transfer") and owner.transfer_cd <= 0:
                self._transfer_or_drop(owner)
            return
        if core.state == "dropped":
            core.overload = max(0.0, core.overload - OVERLOAD_DECAY_PER_SECOND * dt)
            core.unattended += dt
            if core.unattended >= UNATTENDED_CORE_SECONDS:
                self._respawn_core()
                return
        for fighter in self.fighters:
            if not fighter.alive or fighter.is_dummy or fighter.statue or fighter.carrying:
                continue
            command = commands.get(fighter.slot)
            if command is None or not command.interact:
                continue
            if core.state in ("idle", "dropped") and distance(fighter.x, fighter.y, core.x, core.y) <= CORE_PICKUP_RADIUS:
                self._pickup(fighter)
                break

    def _pickup(self, fighter: Fighter) -> None:
        for other in self.fighters:
            other.carrying = False
        fighter.carrying = True
        self.core.state = "carried"
        self.core.owner = fighter.slot
        self.core.unattended = 0.0
        self.core.anchor_x, self.core.anchor_y = fighter.x, fighter.y
        fighter.core_captures += 1
        if fighter.is_local:
            self.tutorial["capture"] = True
        self.emit(type="sfx", name="core_pickup", slot=fighter.slot)

    def _deliver(self, fighter: Fighter) -> None:
        if self.core.state != "carried" or self.core.owner != fighter.slot:
            return
        fighter.carrying = False
        fighter.core_deliveries += 1
        self.core.owner = None
        self.award(fighter, "core_delivery")
        for ally in self.fighters:
            if ally.alive and ally.team == fighter.team and ally.slot != fighter.slot and not ally.is_dummy:
                if distance(fighter.x, fighter.y, ally.x, ally.y) <= 120:
                    self.award(ally, "defense_objective")
        if fighter.is_local:
            self.tutorial["deliver"] = True
        self.emit(type="sfx", name="core_deliver", slot=fighter.slot)
        self._respawn_core()

    def _transfer_or_drop(self, fighter: Fighter) -> None:
        ally = None
        best = CORE_TRANSFER_RADIUS
        for other in self.fighters:
            if other.slot == fighter.slot or not other.alive or other.team != fighter.team or other.is_dummy:
                continue
            gap = distance(fighter.x, fighter.y, other.x, other.y)
            if gap <= best:
                best = gap
                ally = other
        fighter.transfer_cd = 0.8
        if ally is None:
            self._drop_core(fighter)
            return
        fighter.carrying = False
        ally.carrying = True
        self.core.owner = ally.slot
        if fighter.is_local or ally.is_local:
            self.tutorial["transfer"] = True
        self.emit(type="transfer", slot=fighter.slot, target=ally.slot)

    def _drop_core(self, fighter: Fighter) -> None:
        if self.core.owner != fighter.slot and not fighter.carrying:
            return
        fighter.carrying = False
        x, y = self.find_free(fighter.x, fighter.y, 6)
        self.core.x, self.core.y = x, y
        self.core.state = "dropped"
        self.core.owner = None
        self.core.unattended = 0.0
        self.emit(type="core_drop", x=x, y=y)

    def _respawn_core(self) -> None:
        for fighter in self.fighters:
            fighter.carrying = False
        self.core.state = "respawn"
        self.core.owner = None
        self.core.respawn_left = self.config.core_respawn
        self.core.overload = 0.0

    def _seed_pickups(self) -> None:
        if not self.config.powerups:
            return
        for kind in ("health", "energy", "haste", "damage"):
            self._place_pickup(kind, clear_of_fighters=True)

    def _tick_pickups(self, dt: float) -> None:
        pending: list[tuple[str, float, tuple[int, int] | None]] = []
        if not self.config.powerups:
            self._collect_pickups()
            return
        for kind, left, avoid in self.pickup_returns:
            left -= dt
            if left > 0:
                pending.append((kind, left, avoid))
                continue
            if not self._place_pickup(kind, avoid):
                pending.append((kind, 0.0, avoid))
        self.pickup_returns = pending
        self._collect_pickups()

    def _collect_pickups(self) -> None:
        kept: list[Pickup] = []
        tile = self.arena.tile_size
        for pickup in self.pickups:
            taken = False
            for fighter in self.fighters:
                if fighter.alive and not fighter.is_dummy and distance(fighter.x, fighter.y, pickup.x, pickup.y) <= fighter.radius + 8:
                    self._apply_pickup(fighter, pickup.kind)
                    if self.config.powerups:
                        self.pickup_returns.append((pickup.kind, 10.0, (int(pickup.x // tile), int(pickup.y // tile))))
                    taken = True
                    break
            if not taken:
                kept.append(pickup)
        self.pickups = kept

    def _place_pickup(self, kind: str, avoid: tuple[int, int] | None = None, clear_of_fighters: bool = False) -> bool:
        point = self._pickup_tile(avoid, clear_of_fighters)
        if point is None:
            return False
        x, y = self.arena.center(point)
        self.pickups.append(Pickup(kind, x, y))
        return True

    def _pickup_tile(self, avoid: tuple[int, int] | None = None, clear_of_fighters: bool = False) -> tuple[int, int] | None:
        tile = self.arena.tile_size
        occupied = {(int(pickup.x // tile), int(pickup.y // tile)) for pickup in self.pickups}
        if clear_of_fighters:
            for fighter in self.fighters:
                if fighter.alive:
                    occupied.add((int(fighter.x // tile), int(fighter.y // tile)))
        candidates: list[tuple[int, int]] = []
        for ty in range(self.arena.height):
            for tx in range(self.arena.width):
                if (tx, ty) in occupied or (tx, ty) in self.arena.hazards:
                    continue
                if not self.walkable(tx, ty):
                    continue
                candidates.append((tx, ty))
        if not candidates:
            return None
        choices = [point for point in candidates if point != avoid]
        pool = choices or candidates
        return pool[self.rng.randrange(len(pool))]

    def _apply_pickup(self, fighter: Fighter, kind: str) -> None:
        if kind == "health":
            heal_fighter(fighter, 30)
        elif kind == "energy":
            give_energy(fighter, 40)
        elif kind == "haste":
            fighter.haste_mult = 1.2
            fighter.haste_left = max(fighter.haste_left, 5.0)
        elif kind == "damage":
            fighter.damage_mult = max(fighter.damage_mult, 1.2)
            fighter.damage_mult_left = max(fighter.damage_mult_left, 5.0)
        if fighter.is_local and kind in ("health", "energy"):
            self.tutorial["station"] = True
        self.emit(type="pickup", slot=fighter.slot, kind=kind)

    def _tick_hazards(self, dt: float) -> None:
        if not self.config.hazards or not self.arena.hazards:
            return
        tile = self.arena.tile_size
        for fighter in self.fighters:
            if not fighter.alive:
                continue
            tx = int(fighter.x // tile)
            ty = int(fighter.y // tile)
            if (tx, ty) in self.arena.hazards:
                self.hurt(fighter, 12 * dt, None, "hazard")

    def _tick_control(self, dt: float) -> None:
        tile = self.arena.tile_size
        for point in self.control_points:
            point.lockout = max(0.0, point.lockout - dt)
            present: dict[int, list[Fighter]] = {}
            for fighter in self.fighters:
                if not fighter.alive or fighter.is_dummy or fighter.statue:
                    continue
                tx = int(fighter.x // tile)
                ty = int(fighter.y // tile)
                if (tx, ty) in point.tiles:
                    present.setdefault(fighter.team, []).append(fighter)
            if point.lockout > 0 or len(present) != 1:
                for team in list(point.progress):
                    point.progress[team] = max(0.0, point.progress[team] - dt)
                continue
            team = next(iter(present))
            point.progress[team] = point.progress.get(team, 0.0) + dt
            if point.progress[team] >= 3.0:
                self.award(present[team][0], "station_capture")
                point.progress.clear()
                point.lockout = 20.0
                point.owner = team

    def _tick_respawns(self, dt: float) -> None:
        for fighter in self.fighters:
            if fighter.alive or not fighter.respawn_enabled:
                continue
            if fighter.respawn_left <= 0 and not fighter.is_dummy:
                continue
            fighter.respawn_left -= dt
            if fighter.respawn_left > 0:
                continue
            fighter.alive = True
            fighter.health = fighter.max_health
            fighter.energy = fighter.max_energy
            fighter.x, fighter.y = self.find_free(fighter.spawn_x, fighter.spawn_y, fighter.radius)
            fighter.prev_x, fighter.prev_y = fighter.x, fighter.y
            fighter.invuln_left = self.config.invuln
            fighter.shield = 0
            fighter.carrying = False
            self.emit(type="respawn", slot=fighter.slot)

    def _separate(self) -> None:
        for index, left in enumerate(self.fighters):
            if not left.alive:
                continue
            for right in self.fighters[index + 1 :]:
                if not right.alive:
                    continue
                gap = distance(left.x, left.y, right.x, right.y) or 0.001
                minimum = left.radius + right.radius
                if gap >= minimum:
                    continue
                push = (minimum - gap) * 0.5
                nx = (right.x - left.x) / gap
                ny = (right.y - left.y) / gap
                self._translate(left, -nx * push, -ny * push, False)
                self._translate(right, nx * push, ny * push, False)

    def _eliminate(self, victim: Fighter, killer: Fighter | None) -> None:
        if not victim.alive and victim.health > 0:
            return
        victim.alive = False
        victim.health = 0
        victim.supply = 0
        victim.supply_left = 0.0
        if not victim.is_dummy:
            victim.deaths += 1
        if victim.carrying or self.core.owner == victim.slot:
            self._drop_core(victim)
        if victim.is_dummy:
            victim.respawn_enabled = True
            victim.respawn_left = 1.0
        elif victim.respawn_enabled:
            victim.respawn_left = self.config.respawn_delay
        else:
            victim.respawn_left = 0.0
        if killer is not None and killer.slot != victim.slot and not victim.is_dummy:
            killer.eliminations += 1
            self.award(killer, "elimination")
            for slot in assist_slots(victim, killer.slot, self.elapsed):
                ally = self.by_slot(slot)
                if ally is not None and ally.alive and ally.team == killer.team:
                    ally.assists += 1
                    self.award(ally, "assist")
        self.emit(type="elimination", victim=victim.slot, killer=-1 if killer is None else killer.slot)

    def _hostile(self, attacker: Fighter, target: Fighter) -> bool:
        if target is attacker or not target.alive or target.statue or target.invuln_left > 0:
            return False
        if target.is_dummy:
            return True
        if attacker.team == target.team and not self.config.friendly_fire:
            return False
        return True

    def _blocked_circle(self, x: float, y: float, radius: float) -> bool:
        if x - radius < 0 or y - radius < 0 or x + radius > self.arena.pixel_width or y + radius > self.arena.pixel_height:
            return True
        tile = self.arena.tile_size
        min_tx = int((x - radius) // tile)
        max_tx = int((x + radius) // tile)
        min_ty = int((y - radius) // tile)
        max_ty = int((y + radius) // tile)
        for ty in range(min_ty, max_ty + 1):
            for tx in range(min_tx, max_tx + 1):
                if self.is_blocked(tx, ty) and circle_hits_rect(x, y, radius, tx * tile, ty * tile, tile, tile):
                    return True
        return False

    def _check_end(self) -> None:
        if self.finished or not self.rules.allows_match_end():
            return
        if self.config.team_scoring:
            ranked = [(team, score) for team, score in self.team_scores.items() if team < 90]
        else:
            ranked = [(fighter.slot, fighter.score) for fighter in self.fighters if not fighter.is_dummy and not fighter.statue]
        if not ranked:
            return
        best = max(score for _, score in ranked)
        leaders = [identity for identity, score in ranked if score == best]
        tied = len(leaders) != 1
        if not tied and best >= self.config.win_score and self.state in ("playing", "overtime"):
            self._win_leader(leaders[0])
            return
        if self.time_left > 0 and self.state != "overtime":
            return
        if self.state == "playing" and tied and self.config.overtime:
            self.state = "overtime"
            self.time_left = 60.0
            self.emit(type="overtime")
            return
        if self.state == "overtime" and self.time_left > 0:
            if not tied:
                self._win_leader(leaders[0])
            return
        if tied:
            self.finish("draw")
        else:
            self._win_leader(leaders[0])

    def _win_leader(self, identity: int) -> None:
        if self.config.team_scoring:
            self.finish("team_win", team=identity)
        else:
            self.finish("player_win", slot=identity)

    def walkable(self, tx: int, ty: int) -> bool:
        return not self.is_blocked(tx, ty)


def _point_state(point) -> dict:
    team = -1
    amount = 0.0
    for key, value in point.progress.items():
        if value >= amount:
            team = int(key)
            amount = float(value)
    return {
        "x": point.x,
        "y": point.y,
        "progress": amount,
        "team": team,
        "owner": -1 if point.owner is None else int(point.owner),
    }


def _sound_name(payload: dict) -> str:
    kind = payload.get("type")
    if kind == "sfx":
        return str(payload.get("name", ""))
    if kind == "go":
        return "go"
    if kind == "ability":
        return "ability"
    if kind == "damage":
        return "hit"
    if kind == "elimination":
        return "down"
    return ""
