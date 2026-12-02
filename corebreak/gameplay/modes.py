"""Mode-specific rules layered on the shared simulation."""

from __future__ import annotations

import math

from corebreak.constants import MAX_ACTIVE_ENEMIES

DIFFICULTY_BY_WAVE = ("easy", "normal", "hard", "expert")


class StandardRules:
    def allows_match_end(self) -> bool:
        return True

    def enemies_ignore_core(self) -> bool:
        return False

    def on_begin(self, sim) -> None:
        return None

    def on_step(self, sim, dt: float) -> None:
        return None


class PracticeRules(StandardRules):
    def allows_match_end(self) -> bool:
        return False

    def on_begin(self, sim) -> None:
        core_x, core_y = sim.core.spawn_x, sim.core.spawn_y
        sim.spawn_dummy(core_x + 80, core_y - 36, moving=False)
        sim.spawn_dummy(core_x + 80, core_y + 36, moving=False)
        sim.spawn_dummy(core_x - 90, core_y, moving=False)
        mover = sim.spawn_dummy(core_x, core_y + 80, moving=True)
        self.mover = mover.slot
        self.origin = (mover.x, mover.y)
        self.clock = 0.0

    def on_step(self, sim, dt: float) -> None:
        if getattr(sim.config, "moving_targets", True) is False:
            return
        dummy = sim.by_slot(getattr(self, "mover", -1))
        if dummy is None or not dummy.alive:
            return
        self.clock += dt
        ox, oy = self.origin
        dummy.x = ox + math.sin(self.clock * 0.8) * 70
        dummy.y = oy
        if sim._blocked_circle(dummy.x, dummy.y, dummy.radius):
            dummy.x, dummy.y = ox, oy


class TutorialRules(StandardRules):
    def __init__(self) -> None:
        self.index = 0
        self.cover_time = 0.0
        self.drone = False
        self.elim_base = 0
        self.steps = (
            ("move", "Move with W, A, S, and D.", lambda sim: sim.tutorial["distance"] > 48),
            ("aim", "Aim with the mouse.", lambda sim: sim.tutorial["aim"] > 0.7),
            ("shoot", "Hit a training target with primary fire.", lambda sim: sim.tutorial["hits"] >= 1),
            ("ability", "Use your secondary ability with the right mouse button.", lambda sim: sim.tutorial["ability"]),
            ("dash", "Dash with Space.", lambda sim: sim.tutorial["dash"]),
            ("station", "Take a health or energy pickup.", lambda sim: sim.tutorial["station"]),
            ("pickup", "Pick up the energy core with F.", lambda sim: sim.tutorial["capture"]),
            ("deliver", "Carry the core to your blue base.", lambda sim: sim.tutorial["deliver"]),
            ("transfer", "Pick the core up again and press G next to ALLY.", lambda sim: sim.tutorial["transfer"]),
            ("cover", "Hold beside a wall for a moment.", lambda sim: sim.tutorial["cover"] > 0.7),
            ("eliminate", "Eliminate the training drone.", lambda sim: sim.local_fighter().eliminations > self.elim_base),
        )

    def allows_match_end(self) -> bool:
        return False

    def on_begin(self, sim) -> None:
        ally = next((fighter for fighter in sim.fighters if fighter.statue), None)
        if ally is not None:
            x, y = sim.find_free(sim.arena.center(sim.arena.blue_base)[0], sim.arena.center(sim.arena.blue_base)[1] + 34, ally.radius)
            ally.x = ally.y = 0
            ally.x, ally.y = x, y
            ally.spawn_x, ally.spawn_y = x, y
            ally.prev_x, ally.prev_y = x, y
        core_x, core_y = sim.core.spawn_x, sim.core.spawn_y
        sim.spawn_dummy(core_x + 78, core_y - 30, moving=False)
        sim.spawn_dummy(core_x + 78, core_y + 34, moving=False)
        sim.tutorial["text"] = self.steps[0][1]
        sim.tutorial["index"] = 0
        sim.tutorial["total"] = len(self.steps)

    def on_step(self, sim, dt: float) -> None:
        if sim.finished or self.index >= len(self.steps):
            return
        step_id, _text, predicate = self.steps[self.index]
        if step_id == "cover":
            local = sim.local_fighter()
            if local is not None and sim.near_wall(local):
                self.cover_time += dt
            else:
                self.cover_time = max(0.0, self.cover_time - dt * 0.5)
            sim.tutorial["cover"] = self.cover_time
        if step_id == "eliminate" and not self.drone:
            self.drone = True
            sim.spawn_wave_enemy(1, name="DRONE", health_scale=0.45, damage_scale=0.3, difficulty="easy")
        if predicate(sim):
            self.index += 1
            sim.tutorial["index"] = self.index
            if self.index >= len(self.steps):
                sim.tutorial["text"] = "Tutorial complete."
                sim.finish("tutorial")
                return
            self._arm(sim, self.steps[self.index][0])
            sim.tutorial["text"] = self.steps[self.index][1]
            sim.emit(type="tutorial", text=sim.tutorial["text"])

    def _arm(self, sim, step_id: str) -> None:
        if step_id == "shoot":
            sim.tutorial["hits"] = 0
        elif step_id == "ability":
            sim.tutorial["ability"] = False
        elif step_id == "dash":
            sim.tutorial["dash"] = False
        elif step_id == "station":
            sim.tutorial["station"] = False
            if not any(pickup.kind in ("health", "energy") for pickup in sim.pickups):
                sim._place_pickup("health")
        elif step_id == "pickup":
            sim.tutorial["capture"] = False
        elif step_id == "deliver":
            sim.tutorial["deliver"] = False
        elif step_id == "transfer":
            sim.tutorial["transfer"] = False
        elif step_id == "cover":
            self.cover_time = 0.0
            sim.tutorial["cover"] = 0.0
        elif step_id == "eliminate":
            self.elim_base = sim.local_fighter().eliminations


class WaveRules(StandardRules):
    def __init__(self) -> None:
        self.wave = 1
        self.pending = 0
        self.intermission = 0.8
        self.ignore_core = True

    def allows_match_end(self) -> bool:
        return False

    def enemies_ignore_core(self) -> bool:
        return True

    def on_begin(self, sim) -> None:
        sim.wave = 1

    def on_step(self, sim, dt: float) -> None:
        if sim.finished:
            return
        if self._wipe(sim):
            return
        self._reactor(sim, dt)
        if sim.finished:
            return
        if self.intermission > 0:
            self.intermission -= dt
            sim.intermission = max(0.0, self.intermission)
            if self.intermission <= 0:
                self._begin_wave(sim)
            return
        self._spawn_pending(sim)
        if self.pending <= 0 and sim.alive_enemies() == 0:
            self._cleared(sim)

    def _wipe(self, sim) -> bool:
        return False

    def _reactor(self, sim, dt: float) -> None:
        return None

    def _begin_wave(self, sim) -> None:
        sim.wave = self.wave
        self.pending = min(2 + self.wave, 8)
        self._spawn_pending(sim)
        sim.emit(type="wave", wave=self.wave)

    def _spawn_pending(self, sim) -> None:
        while self.pending > 0 and sim.alive_enemies() < MAX_ACTIVE_ENEMIES:
            sim.spawn_wave_enemy(self.wave)
            self.pending -= 1

    def _cleared(self, sim) -> None:
        for fighter in sim.fighters:
            if fighter.is_human and fighter.alive:
                sim.award(fighter, "wave_clear")
        self.wave += 1
        sim.wave = self.wave
        if self._won(sim):
            sim.finish("coop_win", team=0)
            return
        self.intermission = 5.0
        sim.intermission = self.intermission
        sim.emit(type="intermission", wave=self.wave)

    def _won(self, sim) -> bool:
        return False


class SurvivalRules(WaveRules):
    def _wipe(self, sim) -> bool:
        humans = [fighter for fighter in sim.fighters if fighter.is_human]
        if humans and all(not fighter.alive for fighter in humans):
            sim.finish("survival")
            return True
        return False


class CoopRules(WaveRules):
    def on_begin(self, sim) -> None:
        super().on_begin(sim)
        sim.reactor_hp = 300.0
        sim.reactor_max = 300.0

    def _reactor(self, sim, dt: float) -> None:
        if sim.reactor_hp <= 0:
            return
        for enemy in sim.fighters:
            if enemy.team != 1 or not enemy.alive:
                continue
            if math.hypot(enemy.x - sim.reactor_x, enemy.y - sim.reactor_y) <= 30:
                sim.reactor_hp -= 16.0 * dt
        if sim.reactor_hp <= 0:
            sim.reactor_hp = 0
            sim.finish("coop_loss", team=1)

    def _won(self, sim) -> bool:
        return self.wave > sim.config.coop_waves


def make_rules(sim):
    mode = sim.config.mode
    custom = sim.config.custom_base
    if mode == "tutorial":
        return TutorialRules()
    if mode == "practice":
        return PracticeRules()
    if mode == "survival" or (mode == "custom" and custom == "survival"):
        return SurvivalRules()
    if mode == "coop" or (mode == "custom" and custom == "coop"):
        return CoopRules()
    return StandardRules()
