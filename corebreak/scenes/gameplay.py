"""Authoritative match view. Offline and host simulate; clients render snapshots."""

from __future__ import annotations

import random

import pygame

from corebreak.ai.controller import AIDirector
from corebreak.core.sprites import build_static_map
from corebreak.constants import CARRIER_SPEED_SCALE, MAX_CATCHUP_STEPS, MAX_FRAME_SECONDS, SIM_HZ
from corebreak.gameplay.guns import gun_name, normalize_gun
from corebreak.gameplay.match_config import MatchConfig, PlayerSlot
from corebreak.gameplay.simulation import Simulation
from corebreak.gameplay.types import Command
from corebreak.progression.service import build_result
from corebreak.ui.theme import ACCENT, BG, BLUE, BORDER, CORE, ENERGY, HEALTH, MUTED, PANEL, RED, TEXT, WARN, animations_on, blit_background, chamfer, walking_portrait
from corebreak.utilities.math_utils import clamp_direction, distance
from corebreak.ui.widgets import Button, draw_widgets, handle_widgets

TICK = 1.0 / SIM_HZ
ABILITY_SLOTS = ("primary", "secondary", "ability_q", "ability_e", "ultimate", "dash")
SLOT_KEYS = {
    "primary": "LMB",
    "secondary": "RMB",
    "ability_q": "Q",
    "ability_e": "E",
    "ultimate": "R",
    "dash": "SPC",
}
SOLO_COLORS = (
    (56, 189, 248),
    (249, 115, 22),
    (168, 85, 247),
    (34, 197, 94),
    (234, 179, 8),
    RED,
)


SUPPLY_LABELS = {
    1: "WARPLATE  +DAMAGE +SHIELD",
    2: "BULWARK  +SHIELD",
    3: "STRIKER  +DAMAGE",
    4: "RUSH  +SPEED +ENERGY",
}


def health_percent(current: float, maximum: float) -> int:
    """Whole percent from the fighter's current health and that fighter's max."""
    return int(round(float(current) / max(1.0, float(maximum)) * 100.0))


def health_line_width(current: float, maximum: float, width: int = 18) -> int:
    ratio = max(0.0, min(1.0, float(current) / max(1.0, float(maximum))))
    return int(round(width * ratio))


def health_line_color(current: float, maximum: float) -> tuple:
    ratio = float(current) / max(1.0, float(maximum))
    if ratio >= 0.6:
        return HEALTH
    if ratio >= 0.3:
        return WARN
    return RED


def _pilot_color(player: dict) -> tuple:
    team = int(player.get("team", 0))
    if team >= 10:
        return SOLO_COLORS[int(player.get("slot", 0)) % len(SOLO_COLORS)]
    return BLUE if team % 2 == 0 else RED


def _zone_color(owner: int) -> tuple:
    if owner >= 10:
        return SOLO_COLORS[(owner - 10) % len(SOLO_COLORS)]
    return BLUE if owner % 2 == 0 else RED


def transient_disconnect(reason: str) -> bool:
    text = reason.lower()
    return "host disconnected" not in text and "invalid message" not in text


def side_hud_y(width: int) -> int:
    """The short objective stays beside the score banner only when that gap is wide enough."""
    return 56 if width // 2 - 200 < 420 else 16


def followup_hud_y(width: int) -> int:
    """Tutorial lines and notices start below the score banner."""
    return max(side_hud_y(width) + 22, 56)


def scoreboard_origin(width: int, minimap: bool) -> tuple[int, int]:
    right_limit = width - (176 if minimap else 16)
    panel_w = min(520, max(240, right_limit - 16))
    x = max(16, (width - panel_w) // 2)
    if x + panel_w > right_limit:
        x = max(16, right_limit - panel_w)
    return x, panel_w


def chat_top(height: int, rows: int) -> int:
    count = max(1, rows)
    return height - 102 - 16 * (count - 1)


def clock_text(state: dict) -> str:
    remaining = int(state.get("time_left", 0))
    if state.get("state") == "countdown":
        return f"GET READY {state.get('countdown', 0):.0f}"
    if state.get("state") == "overtime":
        return f"OT {remaining // 60}:{remaining % 60:02d}"
    return f"{remaining // 60}:{remaining % 60:02d}"


def rules_mode(sim, payload: dict | None) -> str:
    if sim is not None:
        if sim.config.mode == "custom":
            return sim.config.custom_base
        return sim.config.mode
    if payload:
        return str(payload.get("mode", ""))
    return ""


def config_from_lobby(host, player_id: str, skin: str) -> MatchConfig:
    ordered = sorted(host.players.values(), key=lambda player: player.slot)
    if host.mode == "ffa":
        for player in ordered:
            player.team = 10 + player.slot
    slots = [
        PlayerSlot(
            slot=player.slot,
            name=player.name,
            character_id=player.character_id,
            team=player.team,
            is_ai=player.is_ai,
            is_local=player.player_id == player_id,
            player_key=player.player_id,
            difficulty=player.difficulty or host.difficulty,
            skin=skin if player.player_id == player_id else "standard",
            respawn=host.mode != "survival",
            gun=normalize_gun(getattr(player, "gun", "rifle")),
        )
        for player in ordered
    ]
    mode = host.mode if host.mode != "duel_lan" else "duel_lan"
    return MatchConfig(
        mode=mode,
        map_id=host.map_id,
        slots=slots,
        duration=float(host.settings.get("duration", 300)),
        win_score=int(host.settings.get("win_score", 500)),
        friendly_fire=bool(host.settings.get("friendly_fire", False)),
        seed=random.randrange(1, 1_000_000),
        core_enabled=mode not in ("coop",),
        custom_base="ffa" if mode == "ffa" else "survival" if mode == "survival" else "coop" if mode == "coop" else "team",
        lane=True,
        local_slot=next(slot.slot for slot in slots if slot.is_local),
    )


class GameplayScene:
    pauses_under = True
    uses_game_fps = True

    def __init__(self, app) -> None:
        self.app = app
        self.sim: Simulation | None = None
        self.ai: AIDirector | None = None
        self.client_mode = False
        self.networked = False
        self.paused = False
        self.widgets: list = []
        self.chat: list[tuple[str, str]] = []
        self.chat_line = ""
        self.accumulator = 0.0
        self.alpha = 0.0
        self.snapshot_gate = 0
        self.view = pygame.Rect(0, 0, 640, 384)
        self.scale = 1.0
        self.world: pygame.Surface | None = None
        self.static: pygame.Surface | None = None
        self.roster: dict[int, dict] = {}
        self.particles: list[dict] = []
        self.shake = 0.0
        self.saved = False
        self.end_delay = 0.0
        self.notice = ""
        self.seen_supply = 0
        self.map = None
        self.local_slot = 0
        self.pred_x = 0.0
        self.pred_y = 0.0
        self.pred_prev = (0.0, 0.0)
        self.pred_ready = False
        self.reconnecting = False
        self.reconnect_left = 0.0
        self.reconnect_wait = 0.0
        self.notice_left = 0.0
        self.doors_closed = False
        self.barrier_tiles: set[tuple[int, int]] = set()
        self.core_overload = 0.0
        self.pred_vx = 0.0
        self.pred_vy = 0.0
        self.pred_dash = 0.0
        self.pred_phase = 0.0
        self.pred_dash_vx = 0.0
        self.pred_dash_vy = 0.0
        self.pred_held = {"dash": False, "q": False, "ult": False}
        self.heard_tick = None
        self.local_fire = False

    def enter(self) -> None:
        self.app.inputs.context = "game"
        self.client_mode = self.app.client is not None and self.app.host is None
        self.networked = self.app.host is not None or self.app.client is not None
        self.local_slot = self.app.client.slot if self.client_mode else 0
        if self.client_mode:
            payload = self.app.client.match_payload or {}
            self.map = self.app.maps.get(payload.get("map", "reactor_zero"))
            self.roster = {int(item["slot"]): item for item in payload.get("roster", [])}
            self.local_slot = self.app.client.slot
        else:
            if self.app.host is not None:
                self.app.pending_config = config_from_lobby(self.app.host, self.app.player_id, self.app.skin)
            self.sim = Simulation(self.app.pending_config, self.app.maps.get(self.app.pending_config.map_id), self.app.characters)
            self.ai = AIDirector(self.sim)
            self.map = self.sim.arena
            self.local_slot = self.sim.config.local_slot
            self.roster = {
                fighter.slot: {
                    "name": fighter.name,
                    "character": fighter.character_id,
                    "team": fighter.team,
                    "ai": fighter.is_ai,
                    "gun": fighter.gun,
                }
                for fighter in self.sim.fighters
            }
            if self.app.host is not None:
                self.app.host.start_match(
                    {
                        "map": self.sim.config.map_id,
                        "mode": self.sim.config.mode,
                        "seed": self.sim.config.seed,
                        "roster": [
                            {
                                "slot": fighter.slot,
                                "name": fighter.name,
                                "character": fighter.character_id,
                                "team": fighter.team,
                                "ai": fighter.is_ai,
                                "gun": fighter.gun,
                            }
                            for fighter in self.sim.fighters
                        ],
                    }
                )
        self.static = build_static_map(self.map, self.app.sprites)
        self.world = pygame.Surface((self.map.pixel_width, self.map.pixel_height))
        self.app.audio.loop("match")
        self._layout_pause()

    def exit(self) -> None:
        self.app.inputs.context = "menu"
        self.app.audio.stop_music()

    def handle_event(self, event: pygame.event.Event) -> None:
        if self.paused:
            handle_widgets(self.widgets, event, self.app)
            return
        if self.app.inputs.context == "chat" and event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                self._send_chat()
            elif event.key == pygame.K_ESCAPE:
                self.app.inputs.context = "game"
                self.chat_line = ""
            elif event.key == pygame.K_BACKSPACE:
                self.chat_line = self.chat_line[:-1]
            elif event.unicode and len(self.chat_line) < 80:
                self.chat_line += event.unicode
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.paused = True
            self.app.inputs.context = "menu"
            self._layout_pause()
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN and self.networked:
            self.app.inputs.context = "chat"

    def update(self, dt: float) -> None:
        dt = min(MAX_FRAME_SECONDS, max(0.0, dt))
        if self.notice_left > 0:
            self.notice_left = max(0.0, self.notice_left - dt)
            if self.notice_left <= 0:
                self.notice = ""
        if self.reconnecting:
            self._reconnect_tick(dt)
            return
        self._poll_network()
        if self.paused and not self.networked:
            return
        if self.client_mode:
            self._client_tick(dt)
        else:
            self.accumulator += dt
            steps = 0
            while self.accumulator >= TICK and steps < MAX_CATCHUP_STEPS:
                self.accumulator -= TICK
                self._simulate(TICK)
                steps += 1
            if self.accumulator > MAX_FRAME_SECONDS:
                self.accumulator = 0.0
            self.alpha = 0.0 if TICK <= 0 else self.accumulator / TICK
        if self.shake > 0:
            self.shake = max(0.0, self.shake - dt * 18)
        alive = []
        for particle in self.particles:
            particle["life"] -= dt
            particle["x"] += particle["vx"] * dt
            particle["y"] += particle["vy"] * dt
            if particle["life"] > 0:
                alive.append(particle)
        self.particles = alive
        self._watch_supply()
        if self.sim is not None and self.sim.finished:
            self.end_delay += dt
            if self.end_delay > 1.1:
                self._finish(False)

    def render(self, screen: pygame.Surface) -> None:
        blit_background(screen, 110)
        self._layout_view(screen.get_size())
        self._draw_world()
        if self.world is None:
            return
        offset = (0, 0)
        if self.shake > 0 and self.app.settings.graphics().get("screen_shake", True):
            offset = (int((self.shake % 2) * 2 - 1), 0)
        scaled = pygame.transform.scale(self.world, (self.view.width, self.view.height))
        screen.blit(scaled, (self.view.x + offset[0], self.view.y + offset[1]))
        state = self._view_state()
        if state is not None:
            self._draw_health_lines(screen, state, offset)
        self._hud(screen)
        if self.app.inputs.action("scoreboard"):
            self._scoreboard(screen)
        if self.paused:
            self._pause_overlay(screen)
        if self.app.notice:
            screen.blit(self.app.text(self.app.notice, 18, WARN, "body"), (24, screen.get_height() - 28))

    def _simulate(self, dt: float) -> None:
        assert self.sim is not None and self.ai is not None
        fighter = self.sim.by_slot(self.local_slot)
        commands = self.ai.commands(dt)
        if self.app.host is not None:
            commands.update(self.app.host.take_commands())
        if fighter is not None and not fighter.is_ai:
            commands[fighter.slot] = self._command(fighter.x, fighter.y)
        self.sim.step(dt, commands)
        self._consume_events()
        if self.app.host is not None:
            self.snapshot_gate += 1
            if self.snapshot_gate % 2 == 0:
                self.app.host.broadcast_snapshot(self.sim.export_state(True))

    def _client_tick(self, dt: float) -> None:
        steps = max(1, int(dt / TICK)) if dt >= TICK else 1
        state = self.app.client.sample_snapshot()
        origin = (self.pred_x, self.pred_y) if self.pred_ready else (320.0, 192.0)
        local = None
        if state is not None:
            self.doors_closed = bool(state.get("doors_closed"))
            self.core_overload = float(state.get("core", {}).get("overload", 0))
            self.barrier_tiles = {tuple(tile) for barrier in state.get("barriers", []) for tile in barrier.get("tiles", [])}
            for player in state["players"]:
                if player["slot"] == self.local_slot:
                    local = player
                    if not self.pred_ready:
                        self.pred_x, self.pred_y = player["x"], player["y"]
                        self.pred_prev = (player["x"], player["y"])
                        self.pred_ready = True
                    origin = (self.pred_x, self.pred_y)
        command = self._command(origin[0], origin[1])
        if state is not None and state.get("state") in ("playing", "overtime"):
            self._play_local_shot(command)
        else:
            self.local_fire = bool(command.fire)
        if local is not None and self.pred_ready:
            self._predict(local, command, dt)
            origin = (self.pred_x, self.pred_y)
            command = self._command(origin[0], origin[1])
        for _ in range(min(steps, MAX_CATCHUP_STEPS)):
            self.app.client.send_input(command)
        self.alpha = 1.0 if self.pred_ready else 0.0
        self._play_remote_sounds()

    def _play_local_shot(self, command: Command) -> None:
        if command.fire and not self.local_fire:
            self.app.audio.play("shoot")
        self.local_fire = bool(command.fire)

    def _play_remote_sounds(self) -> None:
        snapshots = self.app.client.snapshots
        if not snapshots:
            return
        if self.heard_tick is None:
            queued = [snapshots[-1][1]]
        else:
            queued = []
            for _stamp, state in snapshots:
                tick = state.get("tick")
                if tick is None or tick <= self.heard_tick:
                    continue
                queued.append(state)
        for state in queued:
            tick = state.get("tick")
            if tick is not None:
                self.heard_tick = tick
            for item in state.get("sounds", []):
                name = item.get("name", "") if isinstance(item, dict) else str(item)
                slot = item.get("slot", -1) if isinstance(item, dict) else -1
                if name == "shoot" and slot == self.local_slot:
                    continue
                if name:
                    self.app.audio.play(str(name))

    def _command(self, x: float, y: float) -> Command:
        inputs = self.app.inputs
        if inputs.context != "game":
            return Command()
        move_x = float(inputs.action("move_right")) - float(inputs.action("move_left"))
        move_y = float(inputs.action("move_down")) - float(inputs.action("move_up"))
        wx, wy = self._mouse_world()
        aim_x, aim_y = wx - x, wy - y
        return Command(
            move_x=move_x,
            move_y=move_y,
            aim_x=aim_x,
            aim_y=aim_y,
            fire=inputs.action("primary"),
            secondary=inputs.action("secondary"),
            ability_q=inputs.action("ability_q"),
            ability_e=inputs.action("ability_e"),
            ultimate=inputs.action("ultimate"),
            dash=inputs.action("dash"),
            interact=inputs.action("interact"),
            transfer=inputs.action("transfer"),
        )

    def _poll_network(self) -> None:
        session = self.app.host or self.app.client
        if session is None:
            return
        for event in session.poll():
            if event.get("type") == "chat":
                self.chat.append((str(event.get("name", "")), str(event.get("text", ""))))
                self.chat = self.chat[-8:]
            elif event.get("type") == "left" and event.get("grace"):
                if self.sim is not None:
                    fighter = self.sim.by_slot(int(event.get("slot", -1)))
                    if fighter is not None and not fighter.statue:
                        fighter.is_ai = True
                self.notice = "A pilot dropped. A bot is covering the seat."
                self.notice_left = 4
            elif event.get("type") == "rejoined" and self.sim is not None:
                fighter = self.sim.by_slot(int(event.get("slot", -1)))
                if fighter is not None:
                    fighter.is_ai = False
                    self.notice = "Pilot rejoined."
                    self.notice_left = 4
            elif event.get("type") == "error":
                reason = str(event.get("reason", "Connection lost."))
                if self.client_mode and not self.saved and transient_disconnect(reason):
                    self.reconnecting = True
                    self.reconnect_left = 8.0
                    self.app.toast("Connection lost. Rejoining for 8 seconds.")
                    self._begin_reconnect()
                else:
                    self.app.toast(reason)
                    self._finish(True)
            elif event.get("type") == "match_end" and self.client_mode:
                self.app.network_result = event.get("payload")
                self._finish(False)

    def _consume_events(self) -> None:
        assert self.sim is not None
        graphics = self.app.settings.graphics()
        budget = int(graphics.get("particle_budget", 0))
        if graphics.get("particles", True) and budget <= 0:
            budget = 24
        for event in self.sim.events:
            kind = event.get("type")
            if kind == "sfx":
                self.app.audio.play(str(event.get("name", "")))
            elif kind == "go":
                self.app.audio.play("go")
            elif kind == "ability":
                self.app.audio.play("ability")
            elif kind == "damage":
                self.app.audio.play("hit")
                if event.get("slot") == self.local_slot:
                    self.shake = 4
                self._burst(event.get("x", 0), event.get("y", 0), RED, budget)
            elif kind == "elimination" and event.get("victim") == self.local_slot:
                self.app.audio.play("down")
            elif kind == "aoe":
                self._burst(event.get("x", 0), event.get("y", 0), ACCENT, budget)
        self.sim.events.clear()

    def _burst(self, x: float, y: float, color: tuple, budget: int) -> None:
        if budget <= 0 or not self.app.settings.graphics().get("particles", True):
            return
        room = budget - len(self.particles)
        for _ in range(min(6, room)):
            self.particles.append(
                {
                    "x": x,
                    "y": y,
                    "vx": random.uniform(-40, 40),
                    "vy": random.uniform(-40, 40),
                    "life": 0.25,
                    "color": color,
                }
            )

    def _draw_world(self) -> None:
        assert self.world is not None and self.static is not None
        self.world.blit(self.static, (0, 0))
        state = self._view_state()
        if state is None:
            self.world.blit(self.app.text("Waiting for the host", 18, TEXT, "body"), (180, 170))
            return
        tile = self.map.tile_size
        if self.map.doors:
            if state.get("doors_closed"):
                door = self.app.sprites.tiles["D"]
                for x, y in self.map.doors:
                    self.world.blit(door, (x * tile, y * tile))
            else:
                for x, y in self.map.doors:
                    pygame.draw.rect(self.world, (92, 74, 32), (x * tile, y * tile + tile - 3, tile, 3))
        for barrier in state.get("barriers", []):
            for x, y in barrier.get("tiles", []):
                pygame.draw.rect(self.world, (180, 140, 40), (x * tile, y * tile, tile, tile), 2)
        for player in state.get("players", []):
            if int(player.get("team", 0)) < 10 or "pad_x" not in player:
                continue
            pygame.draw.circle(self.world, _pilot_color(player), (int(player["pad_x"]), int(player["pad_y"])), 11, 2)
        for point in state.get("points", []):
            px, py = int(point["x"]), int(point["y"])
            owner = int(point.get("owner", -1))
            progress = float(point.get("progress", 0))
            if owner < 0 and progress <= 0.05:
                continue
            pygame.draw.circle(self.world, (125, 211, 252), (px, py), 11, 1)
            if owner >= 0:
                pygame.draw.circle(self.world, _zone_color(owner), (px, py), 3)
            if progress > 0.05:
                pygame.draw.circle(self.world, (250, 204, 21), (px, py), 4 + int(7 * min(1.0, progress / 3)), 1)
        for zone in state.get("zones", []):
            kind = zone.get("kind")
            color = (56, 189, 248) if kind == "slow" else (168, 85, 247) if kind == "gravity" else (34, 197, 94)
            pygame.draw.circle(self.world, color, (int(zone["x"]), int(zone["y"])), int(zone.get("radius", 16)), 1)
        for turret in state.get("turrets", []):
            pygame.draw.rect(self.world, (234, 179, 8), (int(turret["x"]) - 5, int(turret["y"]) - 5, 10, 10))
        for pickup in state.get("pickups", []):
            kind = pickup.get("kind")
            center = (int(pickup["x"]), int(pickup["y"]))
            color = HEALTH if kind == "health" else ENERGY if kind == "energy" else (250, 204, 21) if kind == "haste" else (249, 115, 22)
            pygame.draw.circle(self.world, color, center, 7, 1)
            pygame.draw.circle(self.world, color, center, 3)
        for projectile in state["projectiles"]:
            pygame.draw.circle(self.world, (186, 230, 253), (int(projectile["x"]), int(projectile["y"])), 2)
        core = state["core"]
        if core["state"] != "carried":
            pygame.draw.circle(self.world, (120, 90, 24), (int(core["x"]), int(core["y"])), 11, 1)
            self.world.blit(self.app.sprites.core, (int(core["x"]) - 8, int(core["y"]) - 8))
        if core["state"] == "locked":
            pygame.draw.circle(self.world, (248, 113, 113), (int(core["x"]), int(core["y"])), 18, 2)
        for player in state["players"]:
            self._draw_fighter(player)
        for particle in self.particles:
            pygame.draw.rect(self.world, particle["color"], (int(particle["x"]), int(particle["y"]), 2, 2))

    def _draw_fighter(self, player: dict) -> None:
        if not player.get("alive", True):
            return
        info = self.roster.get(player["slot"], {})
        skin = "protocol" if player["slot"] == self.local_slot and self.app.skin == "protocol" else "standard"
        sprite = self.app.sprites.robot(player.get("character", info.get("character", "volt")), player.get("team", 0), skin)
        x = player["prev_x"] + (player["x"] - player["prev_x"]) * self.alpha
        y = player["prev_y"] + (player["y"] - player["prev_y"]) * self.alpha
        moving = abs(player["x"] - player["prev_x"]) + abs(player["y"] - player["prev_y"]) > 0.2
        bob = 1 if moving and (int(x) // 8) % 2 else 0
        team = int(player.get("team", 0))
        shadow = (250, 204, 21) if team >= 10 else (59, 130, 246) if team % 2 == 0 else (239, 68, 68)
        pygame.draw.ellipse(self.world, (6, 10, 16), (int(x) - 6, int(y) + 4, 12, 4))
        pygame.draw.line(self.world, shadow, (int(x) - 5, int(y) + 6), (int(x) + 5, int(y) + 6), 2)
        self.world.blit(sprite, (int(x) - 8, int(y) - 8 - bob))
        aim_x, aim_y = player.get("aim_x", 1), player.get("aim_y", 0)
        pygame.draw.line(self.world, (248, 250, 252), (int(x), int(y)), (int(x + aim_x * 12), int(y + aim_y * 12)), 1)
        if player.get("carrying"):
            self.world.blit(self.app.sprites.core, (int(x) - 8, int(y) - 20))
        if self.app.settings.graphics().get("colorblind"):
            team = int(player.get("team", 0))
            label = str(player.get("slot", 0)) if team >= 10 else "B" if team % 2 == 0 else "R"
            self.world.blit(self.app.text(label, 10, TEXT, "heading"), (int(x) - 3, int(y) - 16))

    def _watch_supply(self) -> None:
        state = self._view_state()
        local = None
        if state is not None:
            local = next((player for player in state.get("players", []) if int(player.get("slot", -1)) == self.local_slot), None)
        code = int(local.get("supply", 0)) if local is not None else 0
        if code and code != self.seen_supply:
            self.notice = SUPPLY_LABELS.get(code, "SUPPLY")
            self.notice_left = 2.5
        self.seen_supply = code

    def _draw_health_lines(self, screen: pygame.Surface, state: dict, offset: tuple[int, int]) -> None:
        for player in state.get("players", []):
            if not player.get("alive", True):
                continue
            maximum = player.get("max_hp")
            if maximum is None:
                maximum = self.app.characters.get(player.get("character", "volt")).max_health
            current = float(player.get("hp", 0))
            previous_x = player.get("prev_x", player["x"])
            previous_y = player.get("prev_y", player["y"])
            x = previous_x + (player["x"] - previous_x) * self.alpha
            y = previous_y + (player["y"] - previous_y) * self.alpha
            moving = abs(player["x"] - previous_x) + abs(player["y"] - previous_y) > 0.2
            bob = 1 if moving and (int(x) // 8) % 2 else 0
            lift = 28 if player.get("carrying") else 16 + bob
            sx = self.view.x + offset[0] + x * self.scale
            sy = self.view.y + offset[1] + (y - lift) * self.scale
            width = 18
            filled = health_line_width(current, maximum, width)
            bar = pygame.Rect(int(sx - width / 2), int(sy - 3), width, 3)
            pygame.draw.rect(screen, (15, 23, 42), bar)
            if filled > 0:
                pygame.draw.rect(screen, health_line_color(current, maximum), pygame.Rect(bar.x, bar.y, filled, bar.height))

    def _view_state(self) -> dict | None:
        if self.client_mode:
            state = self.app.client.sample_snapshot()
            if state is None or not self.pred_ready:
                return state
            players = []
            for player in state["players"]:
                copy = dict(player)
                if copy["slot"] == self.local_slot:
                    copy["prev_x"], copy["prev_y"] = self.pred_prev
                    copy["x"], copy["y"] = self.pred_x, self.pred_y
                players.append(copy)
            drawn = dict(state)
            drawn["players"] = players
            return drawn
        if self.sim is None:
            return None
        return self.sim.export_state()

    def _predict(self, player: dict, command: Command, dt: float) -> None:
        definition = self.app.characters.get(player.get("character", "volt"))
        self._begin_predicted_dash(player, command, definition)
        move_x, move_y = clamp_direction(command.move_x, command.move_y)
        speed = definition.speed * float(player.get("move_scale", 1) or 1)
        if player.get("stun"):
            self.pred_dash = max(0.0, self.pred_dash - dt)
            self.pred_phase = max(0.0, self.pred_phase - dt)
            self.pred_prev = (self.pred_x, self.pred_y)
            proposed_x, proposed_y = self.pred_x, self.pred_y
            gap = distance(proposed_x, proposed_y, player["x"], player["y"])
            if gap > 72:
                proposed_x, proposed_y = player["x"], player["y"]
            else:
                proposed_x += (player["x"] - proposed_x) * 0.18
                proposed_y += (player["y"] - proposed_y) * 0.18
            self.pred_x, self.pred_y = proposed_x, proposed_y
            return
        if player.get("carrying"):
            speed *= CARRIER_SPEED_SCALE
            if self.core_overload >= 50:
                speed *= 0.9
            if self.core_overload >= 80:
                speed *= 0.85
        self.pred_prev = (self.pred_x, self.pred_y)
        if self.pred_dash > 0:
            self.pred_dash = max(0.0, self.pred_dash - dt)
            phase = self.pred_phase > 0
            self.pred_phase = max(0.0, self.pred_phase - dt)
            proposed_x = self.pred_x + self.pred_dash_vx * dt
            proposed_y = self.pred_y + self.pred_dash_vy * dt
            if phase and self.pred_dash <= 0 and self._circle_blocked(proposed_x, proposed_y, definition.radius):
                proposed_x, proposed_y = player["x"], player["y"]
            elif not phase and self._circle_blocked(proposed_x, proposed_y, definition.radius):
                if not self._circle_blocked(proposed_x, self.pred_y, definition.radius):
                    proposed_y = self.pred_y
                elif not self._circle_blocked(self.pred_x, proposed_y, definition.radius):
                    proposed_x = self.pred_x
                else:
                    proposed_x, proposed_y = self.pred_x, self.pred_y
        else:
            tile = self.map.tile_size if self.map is not None else 16
            tx, ty = int(self.pred_x // tile), int(self.pred_y // tile)
            target_x, target_y = move_x * speed, move_y * speed
            if self.map is not None and (tx, ty) in self.map.ice:
                blend = min(1.0, dt * 2.4)
                self.pred_vx += (target_x - self.pred_vx) * blend
                self.pred_vy += (target_y - self.pred_vy) * blend
            else:
                self.pred_vx, self.pred_vy = target_x, target_y
            proposed_x = self.pred_x + self.pred_vx * dt
            proposed_y = self.pred_y + self.pred_vy * dt
            radius = definition.radius
            if self._circle_blocked(proposed_x, proposed_y, radius):
                if not self._circle_blocked(proposed_x, self.pred_y, radius):
                    proposed_y = self.pred_y
                elif not self._circle_blocked(self.pred_x, proposed_y, radius):
                    proposed_x = self.pred_x
                else:
                    proposed_x, proposed_y = self.pred_x, self.pred_y
        gap = distance(proposed_x, proposed_y, player["x"], player["y"])
        if gap > 72:
            proposed_x, proposed_y = player["x"], player["y"]
        else:
            proposed_x += (player["x"] - proposed_x) * 0.18
            proposed_y += (player["y"] - proposed_y) * 0.18
        self.pred_x, self.pred_y = proposed_x, proposed_y

    def _begin_predicted_dash(self, player: dict, command: Command, definition) -> None:
        pressed = {"dash": command.dash, "q": command.ability_q, "ult": command.ultimate}
        slots = {"dash": "dash", "q": "ability_q", "ult": "ultimate"}
        for key, held in pressed.items():
            rising = bool(held) and not self.pred_held.get(key, False)
            self.pred_held[key] = bool(held)
            if not rising or self.pred_dash > 0:
                continue
            slot = slots[key]
            spec = definition.ability(slot)
            if spec is None or spec.handler not in ("dash", "dash_strike"):
                continue
            index = ABILITY_SLOTS.index(slot)
            cooldowns = player.get("cd") or []
            if index < len(cooldowns) and float(cooldowns[index]) > 0.15:
                continue
            if player.get("en", 0) + 1e-6 < spec.energy:
                continue
            duration = max(0.05, float(spec.params.get("duration", 0.13)))
            length = float(spec.params.get("distance", 80))
            aim_x, aim_y = clamp_direction(command.aim_x, command.aim_y)
            self.pred_dash = duration
            self.pred_phase = duration if spec.params.get("phase") else 0.0
            self.pred_dash_vx = aim_x * length / duration
            self.pred_dash_vy = aim_y * length / duration

    def _circle_blocked(self, x: float, y: float, radius: float) -> bool:
        if self.map is None:
            return False
        if x - radius < 0 or y - radius < 0 or x + radius > self.map.pixel_width or y + radius > self.map.pixel_height:
            return True
        tile = self.map.tile_size
        min_x = int((x - radius) // tile)
        max_x = int((x + radius) // tile)
        min_y = int((y - radius) // tile)
        max_y = int((y + radius) // tile)
        for ty in range(min_y, max_y + 1):
            for tx in range(min_x, max_x + 1):
                blocked = self.map.tile(tx, ty) == "#" or (self.doors_closed and (tx, ty) in self.map.doors) or (tx, ty) in self.barrier_tiles
                if blocked:
                    left, top = tx * tile, ty * tile
                    nearest_x = min(max(x, left), left + tile)
                    nearest_y = min(max(y, top), top + tile)
                    if distance(x, y, nearest_x, nearest_y) <= radius:
                        return True
        return False

    def _hud(self, screen: pygame.Surface) -> None:
        state = self._view_state()
        width, height = screen.get_size()
        if state is None:
            return
        player = next((item for item in state["players"] if item["slot"] == self.local_slot), None)
        scores = state.get("team_scores", {})
        clock = clock_text(state)
        top = pygame.Rect(width // 2 - 200, 8, 400, 42)
        chamfer(screen, top, PANEL, BORDER, 8)
        solo = (self.sim is not None and not self.sim.config.team_scoring) or any(int(item.get("team", 0)) >= 10 for item in state["players"])
        if solo:
            mine = next((item["score"] for item in state["players"] if item["slot"] == self.local_slot), 0)
            best = max((int(item.get("score", 0)) for item in state["players"]), default=0)
            label = f"YOU {mine}   BEST {best}   {clock}"
        else:
            label = f"BLUE {scores.get(0, 0)}    {clock}    RED {scores.get(1, 0)}"
        screen.blit(self.app.text(label, 18, TEXT, "heading"), (top.x + 16, top.y + 8))
        pygame.draw.line(screen, ACCENT, (top.x + 18, top.bottom - 6), (top.right - 18, top.bottom - 6))
        if player is not None:
            self._bars(screen, player)
            self._abilities(screen, player)
            if not player.get("alive", True):
                if self._rules_mode() == "survival":
                    downed = "ELIMINATED"
                else:
                    downed = f"RESPAWN {player.get('respawn', 0):.1f}"
                screen.blit(self.app.text(downed, 28, WARN, "heading"), (width // 2 - 90, height // 2 - 20))
        y = side_hud_y(width)
        screen.blit(self.app.text(self._objective(state), 16, CORE, "body"), (24, y))
        y = followup_hud_y(width)
        if self.sim is not None and self.sim.config.mode == "tutorial":
            screen.blit(self.app.text(str(self.sim.tutorial.get("text", "")), 18, TEXT, "body"), (24, y))
            y += 24
        if self.notice:
            screen.blit(self.app.text(self.notice, 16, WARN, "body"), (24, y))
        if self.map is not None and self.map.doors:
            closed = bool(state.get("doors_closed"))
            screen.blit(self.app.text("DOORS CLOSED" if closed else "DOORS OPEN", 16, WARN if closed else MUTED, "heading"), (width - 180, 84))
        if self._rules_mode() in ("survival", "coop"):
            pause = float(state.get("intermission", 0))
            wave = int(state.get("wave", 0))
            label = f"NEXT WAVE {wave}  {pause:.0f}" if pause > 0.05 else f"WAVE {wave}"
            screen.blit(self.app.text(label, 16, TEXT, "heading"), (width - 210, 58))
            if pause > 0.05:
                screen.blit(self.app.text(f"NEXT WAVE {pause:.0f}", 28, TEXT, "heading"), (width // 2 - 100, height // 2 - 70))
        if self.app.settings.graphics().get("minimap", True):
            self._minimap(screen, state)
        if self.app.settings.graphics().get("show_fps"):
            screen.blit(self.app.text(f"{self.app.clock.get_fps():.0f} FPS", 14, MUTED, "body"), (width - 80, height - 24))
        if self.networked:
            mark = "HOST" if self.app.host is not None else "LAN"
            screen.blit(self.app.text(mark, 14, ENERGY, "heading"), (width - 70, 16))
        if self.chat or self.app.inputs.context == "chat":
            rows = self.chat[-3:]
            typing = self.app.inputs.context == "chat"
            y = chat_top(height, len(rows) + (1 if typing else 0))
            for name, text in rows:
                screen.blit(self.app.text(f"{name}: {text}", 14, MUTED, "body"), (16, y))
                y += 16
            if typing:
                screen.blit(self.app.text("> " + self.chat_line, 16, TEXT, "body"), (16, y))

    def _bars(self, screen: pygame.Surface, player: dict) -> None:
        definition = self.app.characters.get(player.get("character", "volt"))
        panel = pygame.Rect(16, screen.get_height() - 78, 280, 62)
        chamfer(screen, panel, PANEL, BORDER, 8)
        health_rect = pygame.Rect(28, panel.y + 12, 200, 12)
        self._meter(screen, health_rect, player.get("hp", 0) / max(1, definition.max_health), HEALTH)
        shield = float(player.get("shield", 0))
        if shield > 0:
            overlay = health_rect.copy()
            overlay.width = int(health_rect.width * max(0.0, min(1.0, shield / max(1, definition.max_health))))
            pygame.draw.rect(screen, (248, 250, 252), overlay, 1)
        self._meter(screen, pygame.Rect(28, panel.y + 34, 200, 10), player.get("en", 0) / max(1, definition.max_energy), ENERGY)
        portrait = pygame.transform.scale(self.app.sprites.robot(definition.id, player.get("team", 0), self.app.skin), (28, 28))
        walking_portrait(screen, portrait, (panel.right - 60, panel.y + 8), 48, ACCENT, animations_on(self.app) and bool(player.get("alive", True)))
        screen.blit(self.app.text(self._gun_label(), 16, TEXT, "heading"), (panel.x + 28, panel.y - 18))

    def _gun_label(self) -> str:
        if self.sim is not None:
            fighter = self.sim.by_slot(self.local_slot)
            if fighter is not None:
                return gun_name(fighter.gun)
        info = self.roster.get(self.local_slot, {})
        return gun_name(str(info.get("gun", "rifle")))

    def _abilities(self, screen: pygame.Surface, player: dict) -> None:
        definition = self.app.characters.get(player.get("character", "volt"))
        fighter = self.sim.by_slot(self.local_slot) if self.sim is not None else None
        cooldowns = player.get("cd") or []
        shown = [slot for slot in ABILITY_SLOTS if definition.ability(slot) is not None]
        span = len(shown) * 52
        x = max(304, (screen.get_width() - span) // 2)
        y = screen.get_height() - 62
        for index, slot in enumerate(ABILITY_SLOTS):
            ability = definition.ability(slot)
            if ability is None:
                continue
            rect = pygame.Rect(x, y, 46, 46)
            if fighter is not None:
                cooldown = fighter.cooldowns.get(slot, 0.0)
            elif index < len(cooldowns):
                cooldown = float(cooldowns[index])
            else:
                cooldown = 0.0
            ready = cooldown <= 0.15
            chamfer(screen, rect, PANEL, WARN if not ready else ACCENT, 6)
            if ready:
                pygame.draw.line(screen, ACCENT, (rect.x + 8, rect.bottom - 6), (rect.right - 8, rect.bottom - 6), 2)
            elif ability.cooldown > 0:
                cover = int((rect.height - 4) * max(0.0, min(1.0, cooldown / ability.cooldown)))
                if cover > 0:
                    shade = pygame.Surface((rect.width - 6, cover), pygame.SRCALPHA)
                    shade.fill((6, 10, 16, 150))
                    screen.blit(shade, (rect.x + 3, rect.y + 2))
            screen.blit(self.app.text(SLOT_KEYS[slot], 12, MUTED, "heading"), (rect.x + 8, rect.y + 4))
            screen.blit(self.app.text(ability.name[:6], 11, TEXT, "body"), (rect.x + 4, rect.y + 22))
            if cooldown > 0.15:
                screen.blit(self.app.text(f"{cooldown:.0f}", 12, WARN, "heading"), (rect.x + 16, rect.y + 22))
            x += 52

    def _meter(self, screen: pygame.Surface, rect: pygame.Rect, amount: float, color: tuple) -> None:
        pygame.draw.rect(screen, (8, 13, 22), rect, border_radius=2)
        fill = rect.copy()
        fill.width = int(rect.width * max(0.0, min(1.0, amount)))
        if fill.width > 0:
            pygame.draw.rect(screen, color, fill, border_radius=2)
            pygame.draw.line(screen, (236, 254, 255), (fill.x + 1, fill.y + 1), (fill.right - 2, fill.y + 1))

    def _rules_mode(self) -> str:
        payload = self.app.client.match_payload if self.client_mode and self.app.client is not None else None
        return rules_mode(self.sim, payload)

    def _objective(self, state: dict) -> str:
        core = state["core"]
        if self._rules_mode() == "coop" or core.get("state") == "locked":
            return f"REACTOR {int(state.get('reactor', 0))}"
        if core["state"] == "carried":
            owner = self.roster.get(core["owner"], {}).get("name", "carrier")
            return f"CORE {owner}  OVERLOAD {int(core['overload'])}"
        if core["state"] == "dropped":
            return "CORE DROPPED"
        if core["state"] == "respawn":
            return "CORE RETURNING"
        return "CAPTURE THE CORE"

    def _minimap(self, screen: pygame.Surface, state: dict) -> None:
        rect = pygame.Rect(screen.get_width() - 168, 112, 150, 90)
        chamfer(screen, rect, (8, 13, 22), BORDER, 6)
        sx = (rect.width - 8) / self.map.pixel_width
        sy = (rect.height - 8) / self.map.pixel_height
        for player in state["players"]:
            if not player.get("alive", True):
                continue
            pygame.draw.rect(screen, _pilot_color(player), (rect.x + 4 + int(player["x"] * sx), rect.y + 4 + int(player["y"] * sy), 3, 3))
        core = state["core"]
        pygame.draw.rect(screen, CORE, (rect.x + 4 + int(core["x"] * sx), rect.y + 4 + int(core["y"] * sy), 3, 3))

    def _scoreboard(self, screen: pygame.Surface) -> None:
        state = self._view_state()
        if state is None:
            return
        rows = sorted((player for player in state["players"] if player["slot"] in self.roster), key=lambda item: item.get("score", 0), reverse=True)
        origin_x, panel_w = scoreboard_origin(screen.get_width(), bool(self.app.settings.graphics().get("minimap", True)))
        panel = pygame.Rect(origin_x, 80, panel_w, 40 + len(rows) * 28)
        chamfer(screen, panel, (8, 13, 22), ACCENT, 8)
        screen.blit(self.app.text("SCOREBOARD", 18, TEXT, "heading"), (panel.x + 16, panel.y + 8))
        y = panel.y + 36
        for player in rows:
            name = self.roster.get(player["slot"], {}).get("name", f"P{player['slot']}")
            line = f"{name:<16} {player.get('score', 0):>4}"
            screen.blit(self.app.text(line, 16, TEXT, "body"), (panel.x + 16, y))
            y += 26

    def _pause_overlay(self, screen: pygame.Surface) -> None:
        shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        shade.fill((4, 8, 16, 180))
        screen.blit(shade, (0, 0))
        screen.blit(self.app.text("PAUSED" if not self.networked else "MENU", 32, TEXT, "display"), (screen.get_width() // 2 - 70, 80))
        draw_widgets(screen, self.widgets, self.app)

    def _layout_pause(self) -> None:
        width, height = self.app.screen.get_size()
        x = width // 2 - 140
        y = 150
        items = [("Resume", self._resume)]
        if not self.networked:
            items.append(("Restart", self._restart))
        items.append(("Settings", self._settings))
        items.append(("Leave Match", lambda: self._finish(True)))
        self.widgets = []
        for label, callback in items:
            self.widgets.append(Button(pygame.Rect(x, y, 280, 44), label, callback))
            y += 54

    def _layout_view(self, size: tuple[int, int]) -> None:
        width, height = size
        avail_w = width - 24
        avail_h = height - 150
        scale = min(avail_w / self.map.pixel_width, avail_h / self.map.pixel_height)
        world_w = max(1, int(self.map.pixel_width * scale))
        world_h = max(1, int(self.map.pixel_height * scale))
        self.view = pygame.Rect((width - world_w) // 2, 56 + max(0, (avail_h - world_h) // 2), world_w, world_h)
        self.scale = scale

    def _mouse_world(self) -> tuple[float, float]:
        mx, my = self.app.inputs.mouse
        if self.scale <= 0:
            return (0.0, 0.0)
        return (mx - self.view.x) / self.scale, (my - self.view.y) / self.scale

    def _resume(self) -> None:
        self.paused = False
        self.app.inputs.context = "game"

    def _restart(self) -> None:
        self.paused = False
        self.saved = False
        self.end_delay = 0.0
        self.enter()

    def _settings(self) -> None:
        from corebreak.scenes.menus import SettingsScene

        self.app.scenes.push_overlay(SettingsScene(self.app, overlay=True))

    def _begin_reconnect(self) -> None:
        old = self.app.client
        if old is None or not getattr(old, "host", ""):
            self.reconnecting = False
            self._finish(True)
            return
        host, port, name, player_id, password = old.host, old.port, old.name, old.player_id, old.password
        payload = old.match_payload
        old.close()
        from corebreak.networking.session import ClientSession

        client = ClientSession()
        client.match_payload = payload
        client.connect(host, port, name, player_id, password)
        self.app.client = client

    def _reconnect_tick(self, dt: float) -> None:
        self.reconnect_left -= dt
        client = self.app.client
        if client is None:
            self.reconnecting = False
            self._finish(True)
            return
        for event in client.poll():
            if event.get("type") in ("accepted", "match_start"):
                self.reconnecting = False
                self.pred_ready = False
                self.app.toast("Rejoined the match.")
                return
            if event.get("type") in ("rejected", "error") and self.reconnect_left > 0.5:
                self.reconnect_wait = 0.6
                return
        if client.phase == "idle" and self.reconnect_left > 0.5:
            self.reconnect_wait -= dt
            if self.reconnect_wait <= 0:
                self.reconnect_wait = 0.6
                self._begin_reconnect()
                return
        if self.reconnect_left <= 0 and self.reconnecting:
            self.reconnecting = False
            self.app.toast("Could not rejoin. The match has ended.")
            self._finish(True)

    def _send_chat(self) -> None:
        text = self.chat_line.strip()
        self.chat_line = ""
        self.app.inputs.context = "game"
        if not text:
            return
        name = self.app.profile_name
        if self.app.host is not None:
            self.app.host.send_chat(name, text)
            self.chat.append((name, text))
        elif self.app.client is not None:
            self.app.client.send("CHAT_MESSAGE", {"text": text})

    def _finish(self, aborted: bool) -> None:
        if self.saved:
            return
        self.saved = True
        result = None
        if self.client_mode and self.app.network_result and not aborted:
            result = dict(self.app.network_result)
            for item in result.get("participants", []):
                item["is_local"] = item.get("slot") == self.local_slot
            if any(item.get("is_local") for item in result.get("participants", [])):
                result["local"] = next(item for item in result["participants"] if item["is_local"])
                from corebreak.progression.service import experience_for, outcome_for

                local = result["local"]
                if result.get("result_kind"):
                    result["outcome"] = outcome_for(
                        str(result.get("result_kind", "")),
                        result.get("winner_team"),
                        result.get("winner_slot"),
                        local.get("team"),
                        local.get("slot"),
                    )
                result["xp"] = experience_for(result)
                self.app.last_unlocks = self.app.profiles.record(result).get("unlocked", [])
        elif self.sim is not None:
            result = build_result(self.sim, self.local_slot, self.networked)
            if aborted and not self.sim.finished:
                result["outcome"] = "aborted"
                result["status"] = "aborted"
                result["xp"] = 0
            self.app.last_unlocks = self.app.profiles.record(result).get("unlocked", [])
            if self.app.host is not None and self.sim.finished:
                from corebreak.progression.service import public_result

                self.app.host.end_match(public_result(result))
        self.app.last_result = result
        self._close_net(aborted)
        if result is None:
            self.app.scenes.set(self.app.main_menu())
        else:
            from corebreak.scenes.menus import ResultsScene

            self.app.scenes.set(ResultsScene(self.app))

    def _close_net(self, aborted: bool) -> None:
        if aborted and self.app.host is not None:
            self.app.host.end_match({"aborted": True, "participants": [], "outcome": "aborted", "mode": "custom", "map_id": "", "local": {}})
            self.app.host.close()
            self.app.host = None
        if aborted and self.app.client is not None:
            self.app.client.send("DISCONNECT", {})
            self.app.client.close()
            self.app.client = None
