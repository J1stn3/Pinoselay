"""Finite-state, utility-scored bots. They emit the same commands as human players."""

from __future__ import annotations

import json
import math
import random

from corebreak.ai.behavior_tree import attack_tree
from corebreak.ai.pathfinding import astar
from corebreak.gameplay.types import Command, Fighter
from corebreak.utilities.math_utils import aim_vector, clamp, distance, rotate
from corebreak.utilities.paths import config_dir

ACTIONS = (
    "attack",
    "retreat",
    "capture",
    "deliver",
    "protect",
    "assist",
    "recover_health",
    "recover_energy",
    "patrol",
)


class TeamBlackboard:
    def __init__(self) -> None:
        self.capturer: dict[int, int] = {}
        self.carrier: dict[int, int] = {}
        self.updated = 0.0

    def update(self, sim) -> None:
        self.capturer.clear()
        self.carrier.clear()
        core_free = sim.core.state in ("idle", "dropped")
        teams = {fighter.team for fighter in sim.fighters if fighter.is_ai}
        for team in teams:
            members = [fighter for fighter in sim.fighters if fighter.alive and fighter.team == team and fighter.is_ai and not fighter.is_dummy]
            carrier = next((fighter for fighter in members if fighter.carrying), None)
            if carrier is not None:
                self.carrier[team] = carrier.slot
            if core_free and members and not sim.rules.enemies_ignore_core():
                chosen = min(members, key=lambda fighter: distance(fighter.x, fighter.y, sim.core.x, sim.core.y))
                self.capturer[team] = chosen.slot
        self.updated = sim.elapsed


class Brain:
    def __init__(self, difficulty: str, table: dict, seed: int) -> None:
        profile = table[difficulty if difficulty in table else "normal"]
        self.reaction = float(profile["reaction"])
        self.decision = float(profile["decision"])
        self.aim_error = float(profile["aim_error"])
        self.perception = float(profile["perception"])
        self.dodge = bool(profile["dodge"])
        self.advanced = bool(profile["advanced"])
        self.rng = random.Random(seed)
        self.state = "patrol"
        self.state_time = 0.0
        self.decision_left = 0.0
        self.react_left = 0.0
        self.dodge_left = 0.0
        self.sidestep_left = 0.0
        self.sidestep = (0.0, 0.0)
        self.path: list[tuple[int, int]] | None = None
        self.path_goal: tuple[int, int] | None = None
        self.path_epoch = -1
        self.path_index = 0
        self.stuck_time = 0.0
        self.last_x = 0.0
        self.last_y = 0.0
        self.seen_slot: int | None = None
        self.seen_x = 0.0
        self.seen_y = 0.0
        self.seen_age = 10.0
        self.waypoints: list[tuple[int, int]] = []
        self.waypoint_index = 0
        self.tree = attack_tree()
        self.ability_lock = 0.0

    def think(self, sim, fighter: Fighter, dt: float, board: TeamBlackboard) -> Command:
        self.state_time += dt
        self.seen_age += dt
        self.decision_left -= dt
        self.dodge_left -= dt
        self.sidestep_left -= dt
        self.ability_lock -= dt
        self._perceive(sim, fighter, dt)
        if self.dodge and self.dodge_left <= 0 and self._incoming(sim, fighter):
            self.dodge_left = 0.28
            self.state = "dodge"
        if self.decision_left <= 0 and self.dodge_left <= 0:
            chosen = self._choose(sim, fighter, board)
            if chosen != self.state and self.state_time < 0.45:
                margin = 0.12
                if self._score(sim, fighter, board, chosen) < self._score(sim, fighter, board, self.state) + margin:
                    chosen = self.state
            if chosen != self.state:
                self.state = chosen
                self.state_time = 0.0
                self.path = None
            self.decision_left = self.decision
        command = self._act(sim, fighter, board)
        moved = distance(self.last_x, self.last_y, fighter.x, fighter.y)
        if math.hypot(command.move_x, command.move_y) > 0.2 and moved < 0.4:
            self.stuck_time += dt
        else:
            self.stuck_time = 0.0
        self.last_x, self.last_y = fighter.x, fighter.y
        if self.stuck_time > 0.6:
            self.stuck_time = 0.0
            self.path = None
            angle = self.rng.uniform(0, 360)
            self.sidestep = (math.cos(math.radians(angle)), math.sin(math.radians(angle)))
            self.sidestep_left = 0.35
        if self.sidestep_left > 0:
            command.move_x, command.move_y = self.sidestep
        return command

    def _perceive(self, sim, fighter: Fighter, dt: float) -> None:
        visible = None
        best = self.perception
        for other in sim.fighters:
            if not sim._hostile(fighter, other) or other.is_dummy:
                continue
            gap = distance(fighter.x, fighter.y, other.x, other.y)
            if gap > best or not sim.line_of_sight(fighter.x, fighter.y, other.x, other.y):
                continue
            best = gap
            visible = other
        if visible is None:
            self.react_left = max(0.0, self.react_left - dt)
            return
        if self.seen_slot != visible.slot:
            self.react_left = self.reaction
        self.seen_slot = visible.slot
        if self.advanced:
            lead = min(0.35, best / 280)
            self.seen_x = visible.x + visible.vx * lead
            self.seen_y = visible.y + visible.vy * lead
        else:
            self.seen_x, self.seen_y = visible.x, visible.y
        self.seen_age = 0.0
        self.react_left = max(0.0, self.react_left - dt)

    def _incoming(self, sim, fighter: Fighter) -> bool:
        for projectile in sim.projectiles:
            if projectile.team == fighter.team and not sim.config.friendly_fire:
                continue
            gap = distance(projectile.x, projectile.y, fighter.x, fighter.y)
            if gap > 46:
                continue
            toward = projectile.dx * (fighter.x - projectile.x) + projectile.dy * (fighter.y - projectile.y)
            if toward > 0:
                return True
        return False

    def _choose(self, sim, fighter: Fighter, board: TeamBlackboard) -> str:
        scores = {action: self._score(sim, fighter, board, action) for action in ACTIONS}
        if not self.advanced:
            for action in ("protect", "assist", "recover_energy"):
                scores[action] *= 0.25
        if sim.rules.enemies_ignore_core() and fighter.team == 1:
            scores["capture"] = 0
            scores["deliver"] = 0
            scores["protect"] = 0
        return max(scores, key=scores.get)

    def _score(self, sim, fighter: Fighter, board: TeamBlackboard, action: str) -> float:
        health = fighter.health / max(1.0, fighter.max_health)
        energy = fighter.energy / max(1.0, fighter.max_energy)
        core_gap = distance(fighter.x, fighter.y, sim.core.x, sim.core.y)
        if action == "retreat":
            return clamp((0.55 - health) * 1.8, 0, 1) + (0.35 if health < 0.28 else 0)
        if action == "deliver":
            return 0.95 if fighter.carrying else 0.0
        if action == "capture":
            if sim.core.state not in ("idle", "dropped") or not sim.config.core_enabled:
                return 0.0
            if board.capturer.get(fighter.team) not in (None, fighter.slot):
                return 0.15
            return 0.55 + (0.25 if core_gap < 180 else 0) + (0.1 if health > 0.4 else -0.2)
        if action == "attack":
            if self.seen_age > 1.2:
                return 0.2
            return 0.5 + (0.2 if health > 0.45 else -0.15) + (0.15 if self.seen_age < 0.2 else 0)
        if action == "protect":
            return 0.72 if board.carrier.get(fighter.team) not in (None, fighter.slot) else 0.0
        if action == "assist":
            ally = self._injured_ally(sim, fighter)
            return 0.66 if ally is not None and self.advanced else 0.0
        if action == "recover_health":
            return 0.7 if health < 0.48 and self._nearest_pickup(sim, fighter, "health") is not None else 0.0
        if action == "recover_energy":
            return 0.58 if energy < 0.22 and self._nearest_pickup(sim, fighter, "energy") is not None else 0.0
        if action == "patrol":
            return 0.18
        return 0.0

    def _act(self, sim, fighter: Fighter, board: TeamBlackboard) -> Command:
        command = Command()
        target = self._visible_or_remembered(sim)
        if sim.config.mode == "coop" and fighter.team == 1 and (target is None or self.seen_age > 0.4):
            self._move_toward_point(sim, fighter, command, sim.reactor_x, sim.reactor_y)
            self._aim_and_fire(sim, fighter, command, target)
            return command
        if self.state == "deliver" or fighter.carrying and self.state != "retreat":
            self._move_toward_point(sim, fighter, command, fighter.pad_x, fighter.pad_y)
        elif self.state == "capture":
            self._move_toward_point(sim, fighter, command, sim.core.x, sim.core.y)
            if distance(fighter.x, fighter.y, sim.core.x, sim.core.y) <= 30:
                command.interact = True
                command.move_x = 0.0
                command.move_y = 0.0
        elif self.state in ("retreat", "recover_health"):
            pickup = self._nearest_pickup(sim, fighter, "health")
            if pickup is None:
                self._flee(sim, fighter, command, target)
            else:
                self._move_toward_point(sim, fighter, command, pickup.x, pickup.y)
        elif self.state == "recover_energy":
            pickup = self._nearest_pickup(sim, fighter, "energy")
            if pickup is not None:
                self._move_toward_point(sim, fighter, command, pickup.x, pickup.y)
        elif self.state == "protect":
            carrier = sim.by_slot(board.carrier.get(fighter.team, -1))
            if carrier is not None:
                self._move_toward_point(sim, fighter, command, carrier.x, carrier.y)
        elif self.state == "assist":
            ally = self._injured_ally(sim, fighter)
            if ally is not None:
                self._move_toward_point(sim, fighter, command, ally.x, ally.y)
        elif self.state == "dodge":
            self._flee(sim, fighter, command, target)
        else:
            if target is not None and self.seen_age < 2.5:
                self._move_toward_point(sim, fighter, command, target[0], target[1])
            else:
                self._patrol(sim, fighter, command)
        self._aim_and_fire(sim, fighter, command, target)
        self._use_abilities(sim, fighter, command, target)
        gap = distance(fighter.x, fighter.y, target[0], target[1]) if target is not None else 999.0
        self._consider_dash(sim, fighter, command, gap)
        if fighter.carrying and fighter.health < fighter.max_health * 0.35:
            command.transfer = True
        return command

    def _aim_and_fire(self, sim, fighter: Fighter, command: Command, target) -> None:
        attack = fighter.character_id
        definition = sim.definition(attack)
        attack_range = definition.attack_range
        if target is None:
            command.aim_x, command.aim_y = fighter.aim_x, fighter.aim_y
            return
        tx, ty = target
        dx, dy = aim_vector(tx - fighter.x, ty - fighter.y)
        dx, dy = rotate(dx, dy, self.rng.uniform(-self.aim_error, self.aim_error))
        command.aim_x, command.aim_y = dx, dy
        gap = distance(fighter.x, fighter.y, tx, ty)
        los = sim.line_of_sight(fighter.x, fighter.y, tx, ty)
        context = {
            "los": los,
            "in_range": gap <= attack_range * 0.92,
            "reaction_ready": self.react_left <= 0 and self.seen_age < 0.4,
            "fire": False,
            "goal": "hold",
        }
        self.tree.tick(context)
        command.fire = bool(context["fire"])
        if self.state in ("deliver", "capture", "retreat", "recover_health", "recover_energy", "protect", "assist"):
            return
        if context["goal"] == "strafe" and command.fire:
            command.move_x, command.move_y = -dy, dx
        elif context["goal"] == "close":
            self._move_toward_point(sim, fighter, command, tx, ty)

    def _use_abilities(self, sim, fighter, command: Command, target) -> None:
        if self.ability_lock > 0 or target is None:
            return
        health = fighter.health / max(1.0, fighter.max_health)
        gap = distance(fighter.x, fighter.y, target[0], target[1])
        if health < 0.55 and fighter.character_id == "titan":
            command.secondary = True
            self.ability_lock = 1.5
        elif gap < 52 and fighter.character_id in ("volt", "titan"):
            command.secondary = True
            self.ability_lock = 1.2
        elif health < 0.7 and fighter.character_id == "phantom":
            command.secondary = True
            self.ability_lock = 1.4
        elif fighter.character_id == "pulse":
            if self._injured_ally(sim, fighter) is not None:
                command.secondary = True
                self.ability_lock = 1.2
        elif fighter.character_id == "nova" and gap < 100:
            command.ability_e = True
            self.ability_lock = 1.6
        elif fighter.character_id == "forge" and self.advanced:
            command.ability_q = True
            self.ability_lock = 2.0
        elif self.advanced and gap < attack_range_of(sim, fighter) and fighter.energy > 30:
            command.ultimate = True
            self.ability_lock = 2.5

    def _consider_dash(self, sim, fighter: Fighter, command: Command, gap: float) -> None:
        if fighter.stun_left > 0 or self.ability_lock > 0 or fighter.cooldowns.get("dash", 0.0) > 0:
            return
        spec = sim.definition(fighter.character_id).ability("dash")
        if spec is None or fighter.energy + 1e-6 < spec.energy:
            return
        flee = self.dodge and self.state == "dodge"
        close = self.advanced and self.state == "attack" and gap > 110
        if flee and (command.move_x or command.move_y):
            command.aim_x, command.aim_y = command.move_x, command.move_y
        elif not close:
            return
        command.dash = True
        self.ability_lock = 0.45

    def _move_toward_point(self, sim, fighter: Fighter, command: Command, x: float, y: float) -> None:
        if sim.line_of_sight(fighter.x, fighter.y, x, y) and distance(fighter.x, fighter.y, x, y) < 220:
            dx, dy = aim_vector(x - fighter.x, y - fighter.y)
            command.move_x, command.move_y = dx, dy
            return
        tile = sim.arena.tile_size
        start = (int(fighter.x // tile), int(fighter.y // tile))
        goal = (int(x // tile), int(y // tile))
        if not sim.walkable(*start):
            start = self._nearby_walkable(sim, start)
        if self.path is None or self.path_goal != goal or self.path_epoch != sim.block_epoch:
            self.path = astar(sim.walkable, start, goal, sim.arena.width, sim.arena.height)
            self.path_goal = goal
            self.path_epoch = sim.block_epoch
            self.path_index = 1 if self.path and len(self.path) > 1 else 0
        if not self.path:
            dx, dy = aim_vector(x - fighter.x, y - fighter.y)
            command.move_x, command.move_y = dx, dy
            return
        if self.path_index >= len(self.path):
            self.path_index = len(self.path) - 1
        waypoint = self.path[self.path_index]
        wx, wy = sim.arena.center(waypoint)
        if distance(fighter.x, fighter.y, wx, wy) < 10 and self.path_index < len(self.path) - 1:
            self.path_index += 1
            waypoint = self.path[self.path_index]
            wx, wy = sim.arena.center(waypoint)
        dx, dy = aim_vector(wx - fighter.x, wy - fighter.y)
        command.move_x, command.move_y = dx, dy

    def _nearby_walkable(self, sim, start: tuple[int, int]) -> tuple[int, int]:
        for radius in range(1, 4):
            for ox in range(-radius, radius + 1):
                for oy in range(-radius, radius + 1):
                    point = (start[0] + ox, start[1] + oy)
                    if sim.walkable(*point):
                        return point
        return start

    def _patrol(self, sim, fighter: Fighter, command: Command) -> None:
        if not self.waypoints:
            options = [
                (x, y)
                for y in range(1, sim.arena.height - 1)
                for x in range(1, sim.arena.width - 1)
                if sim.walkable(x, y)
            ]
            if options:
                self.waypoints = [options[self.rng.randrange(len(options))] for _ in range(3)]
        if not self.waypoints:
            return
        goal = self.waypoints[self.waypoint_index % len(self.waypoints)]
        gx, gy = sim.arena.center(goal)
        if distance(fighter.x, fighter.y, gx, gy) < 14:
            self.waypoint_index += 1
            goal = self.waypoints[self.waypoint_index % len(self.waypoints)]
            gx, gy = sim.arena.center(goal)
        self._move_toward_point(sim, fighter, command, gx, gy)

    def _flee(self, sim, fighter: Fighter, command: Command, target) -> None:
        if target is None:
            self._patrol(sim, fighter, command)
            return
        dx, dy = aim_vector(fighter.x - target[0], fighter.y - target[1])
        command.move_x, command.move_y = dx, dy

    def _visible_or_remembered(self, sim):
        if self.seen_slot is None or self.seen_age > 3.5:
            return None
        return (self.seen_x, self.seen_y)

    def _injured_ally(self, sim, fighter: Fighter) -> Fighter | None:
        best = None
        best_gap = 220.0
        for other in sim.fighters:
            if other.slot == fighter.slot or not other.alive or other.team != fighter.team or other.is_dummy:
                continue
            if other.health > other.max_health * 0.5:
                continue
            gap = distance(fighter.x, fighter.y, other.x, other.y)
            if gap < best_gap:
                best = other
                best_gap = gap
        return best

    def _nearest_pickup(self, sim, fighter: Fighter, kind: str):
        matches = [pickup for pickup in sim.pickups if pickup.kind == kind]
        if not matches:
            return None
        return min(matches, key=lambda pickup: distance(fighter.x, fighter.y, pickup.x, pickup.y))


def attack_range_of(sim, fighter: Fighter) -> float:
    from corebreak.gameplay.guns import gun_range

    return gun_range(getattr(fighter, "gun", "rifle"))


class AIDirector:
    def __init__(self, sim) -> None:
        raw = json.loads((config_dir() / "difficulty" / "difficulties.json").read_text(encoding="utf-8"))
        self.table = raw
        self.sim = sim
        self.brains: dict[int, Brain] = {}
        self.board = TeamBlackboard()

    def commands(self, dt: float) -> dict[int, Command]:
        self.board.update(self.sim)
        output: dict[int, Command] = {}
        for fighter in self.sim.fighters:
            if not fighter.is_ai or fighter.is_dummy or fighter.statue or not fighter.alive:
                continue
            brain = self.brains.get(fighter.slot)
            if brain is None:
                brain = Brain(fighter.difficulty, self.table, self.sim.config.seed + fighter.slot * 17)
                self.brains[fighter.slot] = brain
            output[fighter.slot] = brain.think(self.sim, fighter, dt, self.board)
        return output
