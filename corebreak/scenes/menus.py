"""Native menu flow, lobby, and progression screens."""

from __future__ import annotations

import socket

import pygame

from corebreak.constants import SUPPORTED_RESOLUTIONS
from corebreak.core.settings_manager import DEFAULT_BINDINGS
from corebreak.gameplay.guns import GUN_IDS, GUNS, gun_name, normalize_gun
from corebreak.gameplay.match_config import MatchSetup, build_offline_config
from corebreak.networking.session import ClientSession, DiscoveryClient, HostSession, lan_addresses
from corebreak.ui.theme import (
    ACCENT,
    BG,
    BORDER,
    CORE,
    ENERGY,
    HEALTH,
    MUTED,
    PANEL,
    TEXT,
    WARN,
    animations_on,
    chamfer,
    walking_portrait,
    paint_screen,
)
from corebreak.ui.widgets import Button, Dropdown, Slider, TextInput, Toggle, draw_widgets, handle_widgets
from corebreak.utilities.validators import clean_room_name, clean_username, valid_ipv4, valid_port
from corebreak.version import GAME_EDITION, GAME_TAGLINE, GAME_TITLE, GAME_VERSION

MODES = (
    ("tutorial", "Tutorial"),
    ("practice", "Practice"),
    ("duel_ai", "1v1 vs AI"),
    ("team_2v2", "2v2"),
    ("team_3v3", "3v3"),
    ("team_4v4", "4v4"),
    ("team_5v5", "5v5"),
    ("ffa", "Free-for-All"),
    ("coop", "Cooperative"),
    ("survival", "Survival"),
    ("custom", "Custom Match"),
)
LAN_MODES = ("duel_lan", "team_2v2", "team_3v3", "team_4v4", "team_5v5", "ffa", "coop", "survival")
LAN_LIMITS = {"duel_lan": 2, "team_2v2": 4, "team_3v3": 6, "team_4v4": 8, "team_5v5": 10, "ffa": 6, "coop": 6, "survival": 6}


def local_ip() -> str:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def backdrop(screen: pygame.Surface, app, title: str, subtitle: str = "") -> None:
    paint_screen(screen)
    screen.blit(app.sprites.logo, (28, 18))
    screen.blit(app.text(title, 28, TEXT, "display"), (270, 24))
    if subtitle:
        screen.blit(app.text(subtitle, 16, MUTED, "body"), (270, 60))
    if app.notice:
        label = app.text(app.notice, 16, WARN, "body")
        plate = pygame.Rect(24, screen.get_height() - 42, min(screen.get_width() - 48, label.get_width() + 28), 30)
        chamfer(screen, plate, (32, 22, 12), WARN, 6)
        screen.blit(label, (plate.x + 12, plate.centery - label.get_height() // 2))


def column(items: list[tuple[str, object]], x: int, y: int, width: int = 340) -> list[Button]:
    widgets: list[Button] = []
    for label, callback in items:
        widgets.append(Button(pygame.Rect(x, y, width, 42), label, callback))
        y += 50
    return widgets


def flow_buttons(items: list[tuple[str, object]], x: int, y: int, width: int, limit_right: int, limit_bottom: int) -> list[Button]:
    """Place menu buttons in one column, or two when one column would leave the window."""
    pitch = 46
    button_h = 40
    count = len(items)
    if count == 0:
        return []
    rows = max(1, (limit_bottom - y) // pitch)
    columns = 2 if count > rows else 1
    if columns == 2:
        width = min(width, max(150, (limit_right - x - 12) // 2))
    per_column = count if columns == 1 else (count + 1) // 2
    widgets: list[Button] = []
    for index, (label, callback) in enumerate(items):
        column_index = 0 if columns == 1 else index // per_column
        row = index if columns == 1 else index % per_column
        widgets.append(Button(pygame.Rect(x + column_index * (width + 12), y + row * pitch, width, button_h), label, callback))
    return widgets


class SplashScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.time = 0.0

    def enter(self) -> None:
        self.app.audio.loop("menu")

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            self.time = 1.0

    def update(self, dt: float) -> None:
        self.time += dt
        if self.time > 0.7:
            self.app.scenes.set(ProfileScene(self.app) if self.app.profile is None else self.app.main_menu())

    def render(self, screen: pygame.Surface) -> None:
        paint_screen(screen)
        graphics = self.app.settings.graphics()
        motion = graphics.get("menu_animations", True) and not graphics.get("reduced_motion", False)
        drop = 0 if not motion else int((1 - min(1.0, self.time / 0.4)) * 18)
        logo = self.app.sprites.logo
        screen.blit(logo, ((screen.get_width() - logo.get_width()) // 2, 180 + drop))
        title = self.app.text(GAME_TITLE, 48, TEXT, "display")
        screen.blit(title, ((screen.get_width() - title.get_width()) // 2, 270))
        line = self.app.text(GAME_TAGLINE, 18, MUTED, "body")
        screen.blit(line, ((screen.get_width() - line.get_width()) // 2, 330))
        span = 80 if not motion else int(80 * min(1.0, self.time / 0.45))
        pygame.draw.line(screen, ACCENT, (screen.get_width() // 2 - span, 360), (screen.get_width() // 2 + span, 360), 2)
        version = self.app.text(f"{GAME_EDITION}  {GAME_VERSION}", 14, MUTED, "body")
        screen.blit(version, ((screen.get_width() - version.get_width()) // 2, 370))


class ProfileScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []
        self.name = TextInput(pygame.Rect(80, 180, 320, 44), "PILOT", 16)

    def enter(self) -> None:
        self.widgets = [self.name, Button(pygame.Rect(80, 240, 320, 44), "Create Profile", self.create)]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "PILOT IDENTITY", "Stored only on this computer.")
        draw_widgets(screen, self.widgets, self.app)

    def create(self) -> None:
        try:
            username = clean_username(self.name.value)
        except ValueError:
            self.app.toast("Use 3 to 16 letters, numbers, spaces, or hyphens.")
            return
        self.app.profile = self.app.profiles.create(username)
        self.app.scenes.set(self.app.main_menu())


class MainMenu:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        self.app.audio.loop("menu")
        screen = self.app.screen
        self.widgets = flow_buttons(
            [
                ("Play", lambda: self.app.scenes.set(ModeScene(self.app))),
                ("Multiplayer", lambda: self.app.scenes.set(MultiplayerScene(self.app))),
                ("Records", lambda: self.app.scenes.set(RecordsScene(self.app))),
                ("Settings", lambda: self.app.scenes.set(SettingsScene(self.app))),
                ("Exit", lambda: self.app.scenes.set(ExitScene(self.app))),
            ],
            40,
            140,
            280,
            screen.get_width() - 16,
            screen.get_height() - 44,
        )

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, GAME_TITLE, GAME_TAGLINE)
        draw_widgets(screen, self.widgets, self.app)
        profile = self.app.profile or {}
        player = profile.get("player", {})
        used = max((widget.rect.right for widget in self.widgets), default=0)
        if screen.get_width() - used < 336:
            screen.blit(
                self.app.text(f"{player.get('username', 'PILOT')}  LEVEL {profile.get('level', 1)}", 16, TEXT, "body"),
                (screen.get_width() - 280, screen.get_height() - 36),
            )
            screen.blit(self.app.text("OFFLINE  ·  LAN READY", 14, ENERGY, "body"), (48, screen.get_height() - 36))
            return
        panel = pygame.Rect(screen.get_width() - 336, 120, 300, 220)
        chamfer(screen, panel, PANEL, BORDER, 8)
        screen.blit(self.app.text(player.get("username", "PILOT"), 24, TEXT, "heading"), (panel.x + 16, panel.y + 16))
        pygame.draw.line(screen, ACCENT, (panel.x + 16, panel.y + 46), (panel.right - 16, panel.y + 46))
        screen.blit(self.app.text(f"LEVEL {profile.get('level', 1)}", 16, ACCENT, "heading"), (panel.x + 16, panel.y + 52))
        need = max(1, int(profile.get("level_need", 1)))
        self._bar(screen, pygame.Rect(panel.x + 16, panel.y + 84, 260, 10), int(profile.get("level_progress", 0)) / need)
        stats = profile.get("stats", {})
        screen.blit(self.app.text(f"WINS {stats.get('wins', 0)}   MATCHES {stats.get('matches_played', 0)}", 16, MUTED, "body"), (panel.x + 16, panel.y + 110))
        character = self.app.characters.get(self.app.setup.character_id)
        face = pygame.transform.scale(self.app.sprites.portrait(character.id), (40, 40))
        walking_portrait(screen, face, (panel.x + 16, panel.y + 138), 64, ACCENT, animations_on(self.app))
        screen.blit(self.app.text(character.name, 18, TEXT, "heading"), (panel.x + 92, panel.y + 150))
        screen.blit(self.app.text(character.role, 14, MUTED, "body"), (panel.x + 92, panel.y + 176))
        screen.blit(self.app.text("OFFLINE  ·  LAN READY", 14, ENERGY, "body"), (48, screen.get_height() - 36))

    def _bar(self, screen, rect, amount: float) -> None:
        pygame.draw.rect(screen, (8, 13, 22), rect, border_radius=3)
        fill = rect.copy()
        fill.width = int(rect.width * max(0.0, min(1.0, amount)))
        if fill.width > 0:
            pygame.draw.rect(screen, ACCENT, fill, border_radius=3)

class ModeScene:
    pauses_under = True

    def __init__(self, app, group: str | None = None) -> None:
        self.app = app
        self.group = group
        self.widgets: list = []

    def enter(self) -> None:
        if self.group == "solo":
            choices = (("tutorial", "Tutorial"), ("practice", "Practice"), ("duel_ai", "1v1 vs AI"))
            items = [(label, lambda mode=mode: self.pick(mode)) for mode, label in choices]
            items.append(("Back", lambda: self.app.scenes.set(ModeScene(self.app))))
        elif self.group == "team":
            choices = (
                ("duel_ai", "1v1"),
                ("team_2v2", "2v2"),
                ("team_3v3", "3v3"),
                ("team_4v4", "4v4"),
                ("team_5v5", "5v5"),
                ("ffa", "Free-for-All"),
                ("coop", "Cooperative"),
            )
            items = [(label, lambda mode=mode: self.pick(mode)) for mode, label in choices]
            items.append(("Back", lambda: self.app.scenes.set(ModeScene(self.app))))
        else:
            items = [
                ("Solo", lambda: self.app.scenes.set(ModeScene(self.app, "solo"))),
                ("Team", lambda: self.app.scenes.set(ModeScene(self.app, "team"))),
                ("Survival", lambda: self.pick("survival")),
                ("Custom Match", lambda: self.pick("custom")),
                ("Back", lambda: self.app.scenes.set(self.app.main_menu())),
            ]
        screen = self.app.screen
        self.widgets = flow_buttons(items, 40, 140, 280, screen.get_width() - 16, screen.get_height() - 24)

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        titles = {"solo": "SOLO", "team": "TEAM"}
        backdrop(screen, self.app, titles.get(self.group or "", "PLAY"), "Offline matches need no network.")
        draw_widgets(screen, self.widgets, self.app)

    def pick(self, mode: str) -> None:
        self.app.setup.mode = mode
        if mode == "tutorial":
            self.app.setup.map_id = "training_facility"
            self.app.start_offline()
        elif mode == "duel_ai":
            self.app.scenes.set(DifficultyScene(self.app))
        elif mode == "custom":
            self.app.scenes.set(CustomScene(self.app))
        else:
            self.app.scenes.set(CharacterScene(self.app))


class DifficultyScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        options = (("easy", "Easy"), ("normal", "Normal"), ("hard", "Hard"), ("expert", "Expert"))
        self.widgets = [
            Dropdown(pygame.Rect(48, 160, 300, 44), "Difficulty", options, lambda: self.app.setup.difficulty, self.pick),
            Button(pygame.Rect(48, 220, 140, 44), "Back", lambda: self.app.scenes.set(ModeScene(self.app, "solo"))),
        ]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "AI DIFFICULTY", "Difficulty changes reaction and aim, not health or damage.")
        draw_widgets(screen, self.widgets, self.app)

    def pick(self, name: str) -> None:
        self.app.setup.difficulty = name
        self.app.scenes.set(CharacterScene(self.app))


class CharacterScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []
        self.selected = app.setup.character_id
        self.detail_y = 280

    def enter(self) -> None:
        self.widgets = []
        ids = list(self.app.characters.ids())
        width = self.app.screen.get_width()
        button_w = 112 if width < 1000 else 150
        step = button_w + 8
        per_row = max(1, (width - 64) // step)
        for index, character_id in enumerate(ids):
            definition = self.app.characters.get(character_id)
            col, row = index % per_row, index // per_row
            button = Button(pygame.Rect(32 + col * step, 108 + row * 52, button_w, 46), definition.name, lambda cid=character_id: self.choose(cid))
            button.icon = pygame.transform.scale(self.app.sprites.portrait(character_id), (24, 24))
            self.widgets.append(button)
        rows = (len(ids) + per_row - 1) // per_row
        action_y = 108 + rows * 52 + 8
        self.widgets.append(Button(pygame.Rect(32, action_y, 160, 40), "Confirm", self.confirm))
        self.widgets.append(Button(pygame.Rect(204, action_y, 120, 40), "Back", self.back))
        self.detail_y = action_y + 52

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "SELECT BREAKER", "Choose a breaker, then confirm.")
        definition = self.app.characters.get(self.selected)
        for widget in self.widgets:
            widget.marked = getattr(widget, "text", "") == definition.name
        draw_widgets(screen, self.widgets, self.app)
        top = self.detail_y
        plate = pygame.Rect(24, top - 8, min(860, screen.get_width() - 48), 156 + len(definition.abilities) * 20)
        shade = pygame.Surface((plate.width, plate.height), pygame.SRCALPHA)
        chamfer(shade, shade.get_rect(), (6, 12, 20, 196), (56, 189, 248, 110), 8)
        screen.blit(shade, plate.topleft)
        preview = pygame.transform.scale(self.app.sprites.robot(definition.id, 0, self.app.skin), (48, 48))
        walking_portrait(screen, preview, (32, top), 76, ACCENT, animations_on(self.app))
        screen.blit(self.app.text(definition.name, 22, TEXT, "heading"), (120, top + 4))
        screen.blit(self.app.text(definition.role, 15, ACCENT, "body"), (120, top + 30))
        screen.blit(self.app.text(definition.description, 15, TEXT, "body"), (120, top + 52))
        screen.blit(self.app.text(f"HEALTH {definition.max_health:.0f}    ENERGY {definition.max_energy:.0f}    SPEED {definition.speed:.0f}", 15, TEXT, "body"), (32, top + 86))
        y = top + 112
        for ability in definition.abilities.values():
            screen.blit(self.app.text(f"{ability.slot.upper()}   {ability.name}  —  {ability.description}", 15, MUTED, "body"), (32, y))
            y += 20
        screen.blit(self.app.text("Strengths  " + ", ".join(definition.strengths), 15, HEALTH, "body"), (32, y + 6))
        screen.blit(self.app.text("Weaknesses  " + ", ".join(definition.weaknesses), 15, WARN, "body"), (32, y + 28))

    def choose(self, character_id: str) -> None:
        self.selected = character_id

    def confirm(self) -> None:
        self.app.setup.character_id = self.selected
        self.app.settings.preferences()["last_character"] = self.selected
        self.app.scenes.set(GunScene(self.app, self._after_gun, lambda: self.app.scenes.set(CharacterScene(self.app))))

    def _after_gun(self) -> None:
        if self.app.setup.mode == "practice":
            self.app.scenes.set(PracticeScene(self.app))
        else:
            self.app.scenes.set(MapScene(self.app))

    def back(self) -> None:
        if self.app.setup.mode == "custom":
            self.app.scenes.set(CustomScene(self.app))
            return
        group = "solo" if self.app.setup.mode in ("practice", "tutorial", "duel_ai") else "team" if self.app.setup.mode in ("team_2v2", "team_3v3", "team_4v4", "team_5v5", "ffa", "coop") else None
        self.app.scenes.set(ModeScene(self.app, group))


class GunScene:
    pauses_under = True

    def __init__(self, app, on_confirm, on_back) -> None:
        self.app = app
        self.on_confirm = on_confirm
        self.on_back = on_back
        self.widgets: list = []
        self.selected = normalize_gun(getattr(app.setup, "gun", "rifle"))

    def enter(self) -> None:
        options = [(gun_id, GUNS[gun_id]["name"]) for gun_id in GUN_IDS]
        self.widgets = [
            Dropdown(pygame.Rect(48, 160, 320, 44), "Gun", options, lambda: self.selected, self.choose),
            Button(pygame.Rect(48, 230, 160, 42), "Confirm", self.confirm),
            Button(pygame.Rect(220, 230, 120, 42), "Back", self.back),
        ]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "SELECT GUN", "Left click fires this weapon. Your breaker stays the same.")
        draw_widgets(screen, self.widgets, self.app)
        screen.blit(self.app.text(str(GUNS[self.selected]["blurb"]), 16, MUTED, "body"), (48, 300))

    def choose(self, gun_id: str) -> None:
        self.selected = normalize_gun(gun_id)

    def confirm(self) -> None:
        self.app.setup.gun = self.selected
        self._publish()
        self.on_confirm()

    def back(self) -> None:
        self.on_back()

    def _publish(self) -> None:
        if self.app.host is not None:
            me = next((player for player in self.app.host.players.values() if player.player_id == self.app.player_id), None)
            if me is not None:
                me.gun = self.selected
                self.app.host.broadcast_lobby()
        elif self.app.client is not None:
            self.app.client.send("SELECT_GUN", {"gun": self.selected})


class MapScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        self.arenas = list(self.app.maps.maps.values())
        current = self.app.setup.map_id
        self.index = next((index for index, arena in enumerate(self.arenas) if arena.id == current), 0)
        options = lambda: [(arena.id, arena.name) for arena in self.arenas]
        self.widgets = [
            Dropdown(pygame.Rect(48, 160, 360, 44), "Arena", options, self._arena_id, self._choose_arena),
            Button(pygame.Rect(48, 220, 220, 44), "Start Match", self.start),
            Button(pygame.Rect(280, 220, 140, 44), "Back", lambda: self.app.scenes.set(CharacterScene(self.app))),
        ]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        arena = self.arenas[self.index] if self.arenas else None
        backdrop(screen, self.app, "SELECT ARENA", arena.summary if arena is not None else "")
        draw_widgets(screen, self.widgets, self.app)

    def _arena_id(self) -> str:
        if not self.arenas:
            return ""
        return self.arenas[self.index].id

    def _choose_arena(self, map_id: str) -> None:
        for index, arena in enumerate(self.arenas):
            if arena.id == map_id:
                self.index = index
                return

    def start(self) -> None:
        if self.arenas:
            self.pick(self.arenas[self.index].id)

    def pick(self, map_id: str) -> None:
        self.app.setup.map_id = map_id
        self.app.settings.preferences()["last_map"] = map_id
        self.app.start_offline()


class PracticeScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        setup = self.app.setup
        self.widgets = [
            Toggle(pygame.Rect(48, 140, 360, 42), "Unlimited energy", lambda: setup.unlimited_energy, lambda value: setattr(setup, "unlimited_energy", value)),
            Toggle(pygame.Rect(48, 192, 360, 42), "Moving targets", lambda: setup.moving_targets, lambda value: setattr(setup, "moving_targets", value)),
            Button(pygame.Rect(48, 260, 220, 42), "Start Practice", lambda: self.app.scenes.set(MapScene(self.app))),
            Button(pygame.Rect(280, 260, 140, 42), "Back", lambda: self.app.scenes.set(CharacterScene(self.app))),
        ]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "PRACTICE", "Training statistics stay out of competitive records.")
        draw_widgets(screen, self.widgets, self.app)


class CustomScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        setup = self.app.setup
        rules = (("team", "Team"), ("ffa", "Free-for-All"), ("coop", "Cooperative"), ("survival", "Survival"))
        levels = (("easy", "Easy"), ("normal", "Normal"), ("hard", "Hard"), ("expert", "Expert"))
        bots = [(count, str(count)) for count in range(6)]
        scores = [(value, str(value)) for value in range(50, 2001, 50)]
        times = [(value, f"{value}s") for value in range(60, 901, 30)]
        self.widgets = [
            Dropdown(pygame.Rect(48, 130, 300, 42), "Rules", rules, lambda: setup.custom_base, lambda value: setattr(setup, "custom_base", value)),
            Dropdown(pygame.Rect(360, 130, 300, 42), "Difficulty", levels, lambda: setup.difficulty, lambda value: setattr(setup, "difficulty", value)),
            Dropdown(pygame.Rect(48, 184, 300, 42), "Bots", bots, lambda: setup.bot_count, lambda value: setattr(setup, "bot_count", value)),
            Dropdown(pygame.Rect(360, 184, 300, 42), "Score", scores, lambda: setup.win_score, lambda value: setattr(setup, "win_score", value)),
            Dropdown(pygame.Rect(48, 238, 300, 42), "Time", times, lambda: int(setup.duration), lambda value: setattr(setup, "duration", float(value))),
            Toggle(pygame.Rect(48, 300, 300, 42), "Friendly fire", lambda: setup.friendly_fire, lambda value: setattr(setup, "friendly_fire", value)),
            Toggle(pygame.Rect(360, 300, 300, 42), "Overtime", lambda: setup.overtime, lambda value: setattr(setup, "overtime", value)),
            Toggle(pygame.Rect(48, 354, 300, 42), "Hazards", lambda: setup.hazards, lambda value: setattr(setup, "hazards", value)),
            Button(pygame.Rect(48, 420, 220, 42), "Choose Breaker", lambda: self.app.scenes.set(CharacterScene(self.app))),
            Button(pygame.Rect(280, 420, 140, 42), "Back", lambda: self.app.scenes.set(ModeScene(self.app))),
        ]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "CUSTOM MATCH", "Open a box to choose the value.")
        draw_widgets(screen, self.widgets, self.app)


class MultiplayerScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        self.widgets = column(
            [
                ("Create Room", lambda: self.app.scenes.set(CreateRoomScene(self.app))),
                ("Join Room", lambda: self.app.scenes.set(JoinScene(self.app))),
                ("Manual IP", lambda: self.app.scenes.set(ManualScene(self.app))),
                ("Back", lambda: self.app.scenes.set(self.app.main_menu())),
            ],
            48,
            140,
        )

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "MULTIPLAYER", "Same Wi-Fi, Ethernet, or hotspot. No internet server.")
        screen.blit(self.app.text("Allow Pinoselay on private networks if Windows asks.", 16, MUTED, "body"), (48, 400))
        screen.blit(self.app.text("If no room appears, join with the host address and port.", 16, MUTED, "body"), (48, 424))
        draw_widgets(screen, self.widgets, self.app)


class CreateRoomScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.room = TextInput(pygame.Rect(48, 130, 300, 42), "ARENA", 24)
        self.password = TextInput(pygame.Rect(48, 190, 300, 42), "", 24, secret=True)
        self.public = True
        self.widgets: list = []

    def enter(self) -> None:
        self.widgets = [
            self.room,
            self.password,
            Toggle(pygame.Rect(48, 250, 300, 42), "Public room", lambda: self.public, self.set_public),
            Button(pygame.Rect(48, 320, 220, 42), "Host", self.host),
            Button(pygame.Rect(280, 320, 140, 42), "Back", lambda: self.app.scenes.set(MultiplayerScene(self.app))),
        ]

    def exit(self) -> None:
        return None

    def set_public(self, value: bool) -> None:
        self.public = value

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "CREATE ROOM", "Leave the password blank for an open room.")
        screen.blit(self.app.text("ROOM", 14, MUTED, "body"), (48, 110))
        screen.blit(self.app.text("PASSWORD", 14, MUTED, "body"), (360, 170))
        draw_widgets(screen, self.widgets, self.app)

    def host(self) -> None:
        try:
            name = clean_room_name(self.room.value)
        except ValueError as exc:
            self.app.toast(str(exc))
            return
        try:
            session = HostSession(self.app.profile_name, name, self.app.player_id, max_players=2, public=self.public and not self.password.value, password=self.password.value)
            session.mode = "duel_lan"
            session.start()
        except OSError as exc:
            self.app.toast(str(exc))
            return
        self.app.host = session
        self.app.scenes.set(LobbyScene(self.app))


class JoinScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.discovery = DiscoveryClient()
        self.rooms: list[dict] = []
        self.widgets: list = []
        self.password = TextInput(pygame.Rect(48, 520, 220, 40), "", 24, secret=True)
        self.timer = 0.0

    def enter(self) -> None:
        self.discovery.request()
        self.widgets = [self.password, Button(pygame.Rect(280, 520, 140, 40), "Refresh", self.discovery.request), Button(pygame.Rect(430, 520, 140, 40), "Back", self.leave)]

    def exit(self) -> None:
        self.discovery.close()

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        self.timer += dt
        if self.timer > 1.0:
            self.timer = 0.0
            self.discovery.request()
        self.rooms = self.discovery.poll()
        self.widgets = self.widgets[:3]
        y = 130
        for room in self.rooms[:6]:
            label = f"{room.get('name', 'ROOM')}  {room.get('host', '')}  {room.get('players', 0)}/{room.get('max', 0)}"
            self.widgets.append(Button(pygame.Rect(48, y, 520, 42), label, lambda room=room: self.join(room)))
            y += 50

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "LOCAL ROOMS", "Only rooms answering on this network are listed.")
        if not self.rooms:
            screen.blit(self.app.text("No public rooms yet. Use Manual IP if broadcast is blocked.", 16, MUTED, "body"), (48, 200))
        screen.blit(self.app.text("PASSWORD IF NEEDED", 14, MUTED, "body"), (48, 498))
        draw_widgets(screen, self.widgets, self.app)

    def join(self, room: dict) -> None:
        self._connect(str(room.get("ip", "")), int(room.get("port", 0)))

    def _connect(self, ip: str, port: int) -> None:
        client = ClientSession()
        client.connect(ip, port, self.app.profile_name, self.app.player_id, self.password.value)
        self.app.client = client
        self.app.scenes.set(LobbyScene(self.app))

    def leave(self) -> None:
        self.app.scenes.set(MultiplayerScene(self.app))


class ManualScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.ip = TextInput(pygame.Rect(48, 150, 260, 42), "127.0.0.1", 15)
        self.port = TextInput(pygame.Rect(320, 150, 120, 42), "7777", 5)
        self.password = TextInput(pygame.Rect(48, 220, 260, 42), "", 24, secret=True)
        self.widgets: list = []

    def enter(self) -> None:
        self.widgets = [self.ip, self.port, self.password, Button(pygame.Rect(48, 290, 180, 42), "Connect", self.connect), Button(pygame.Rect(240, 290, 140, 42), "Back", lambda: self.app.scenes.set(MultiplayerScene(self.app)))]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "MANUAL CONNECTION", "Ask the host for the IPv4 address shown in their lobby.")
        draw_widgets(screen, self.widgets, self.app)

    def connect(self) -> None:
        try:
            ip = valid_ipv4(self.ip.value.strip())
            port = valid_port(self.port.value.strip())
        except ValueError as exc:
            self.app.toast(str(exc))
            return
        client = ClientSession()
        client.connect(ip, port, self.app.profile_name, self.app.player_id, self.password.value)
        self.app.client = client
        self.app.scenes.set(LobbyScene(self.app))


class LoadingScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.phase = 0
        self.elapsed = 0.0
        self.status = "Reading the arena"

    def enter(self) -> None:
        return None

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        return None

    def update(self, dt: float) -> None:
        self.elapsed += dt
        if self.phase == 0:
            self.app.maps.get(self._map_id())
            self.status = "Preparing fighters"
            self.phase = 1
        elif self.phase == 1 and self.elapsed >= 0.08:
            self.status = "Opening the match"
            self.phase = 2
        elif self.phase == 2 and self.elapsed >= 0.16:
            from corebreak.scenes.gameplay import GameplayScene

            self.app.scenes.set(GameplayScene(self.app))

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "LOADING", self.status)
        track = pygame.Rect(screen.get_width() // 2 - 140, 240, 280, 8)
        pygame.draw.rect(screen, (8, 13, 22), track, border_radius=3)
        fill = track.copy()
        fill.width = int(track.width * min(1.0, self.elapsed / 0.16))
        if fill.width > 0:
            pygame.draw.rect(screen, ACCENT, fill, border_radius=3)

    def _map_id(self) -> str:
        client = self.app.client
        if client is not None and client.match_payload:
            return str(client.match_payload.get("map", "reactor_zero"))
        if self.app.pending_config is not None:
            return self.app.pending_config.map_id
        return self.app.setup.map_id


class LobbyScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []
        self.chat: list[str] = []
        self.chat_input = TextInput(pygame.Rect(48, 528, 280, 34), "", 80)

    def enter(self) -> None:
        self.app.audio.loop("menu")
        if self.app.client is not None and self.app.client.error:
            self.app.toast(self.app.client.error)
            self.app.client.close()
            self.app.client = None
            self.app.scenes.set(MultiplayerScene(self.app))
            return
        self._buttons()

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN and self.chat_input.focused:
            self.send_chat()
            return
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        session = self.app.host or self.app.client
        if session is None:
            return
        for event in session.poll():
            if event.get("type") in ("rejected", "error"):
                self.app.toast(str(event.get("reason", "Could not join.")))
                self._shutdown()
                self.app.scenes.set(MultiplayerScene(self.app))
                return
            if event.get("type") == "match_start":
                self.app.scenes.set(LoadingScene(self.app))
                return
            if event.get("type") == "chat":
                self.chat.append(f"{event.get('name', '')}: {event.get('text', '')}")
                self.chat = self.chat[-6:]

    def render(self, screen: pygame.Surface) -> None:
        payload = self._payload()
        backdrop(screen, self.app, payload.get("room", "LOBBY"), f"CODE {payload.get('code', '----')}   {local_ip()}:{payload.get('port', '')}")
        draw_widgets(screen, self.widgets, self.app)
        y = 130
        for player in payload.get("players", []):
            mark = "HOST" if player.get("host") else "BOT" if player.get("ai") else "READY" if player.get("ready") else "WAIT"
            team = int(player.get("team", 0))
            if payload.get("mode") in ("ffa", "coop", "survival") or team >= 10:
                color = ACCENT
            else:
                color = (59, 130, 246) if team % 2 == 0 else (239, 68, 68)
            screen.blit(
                self.app.text(f"{player.get('name', '')}  {player.get('character', '').upper()}  {gun_name(player.get('gun', 'rifle')).upper()}  {mark}", 16, color, "body"),
                (450, y),
            )
            y += 24
        screen.blit(self.app.text(f"{payload.get('mode', '')}  ·  {payload.get('map', '')}", 16, MUTED, "body"), (450, 400))
        screen.blit(self.app.text("CHAT    PRESS ENTER", 14, MUTED, "heading"), (48, 456))
        y = 474
        for line in self.chat[-3:]:
            screen.blit(self.app.text(line[:48], 15, TEXT, "body"), (48, y))
            y += 16

    def _payload(self) -> dict:
        if self.app.host is not None:
            return self.app.host.lobby_payload()
        if self.app.client is not None:
            return self.app.client.lobby or {}
        return {}

    def _buttons(self) -> None:
        characters = lambda: [(character_id, self.app.characters.get(character_id).name) for character_id in self.app.characters.ids()]
        guns = [(gun_id, GUNS[gun_id]["name"]) for gun_id in GUN_IDS]
        teams = ((0, "Blue"), (1, "Red"))
        buttons: list = [
            Dropdown(pygame.Rect(48, 130, 220, 40), "Character", characters, self._character_value, self._set_character),
            Dropdown(pygame.Rect(280, 130, 160, 40), "Team", teams, self._team_value, self._set_team),
            Dropdown(pygame.Rect(48, 180, 220, 40), "Gun", guns, self._gun_value, self._set_gun),
        ]
        if self.app.host is None:
            buttons.append(Button(pygame.Rect(280, 180, 160, 40), "Ready", self.ready))
        if self.app.host is not None:
            maps = lambda: [(arena.id, arena.name) for arena in self.app.maps.maps.values()]
            mode_names = {
                "duel_lan": "1v1",
                "team_2v2": "2v2",
                "team_3v3": "3v3",
                "team_4v4": "4v4",
                "team_5v5": "5v5",
                "ffa": "Free-for-All",
                "coop": "Cooperative",
                "survival": "Survival",
            }
            modes = [(mode, mode_names.get(mode, mode)) for mode in LAN_MODES]
            buttons.extend(
                [
                    Dropdown(pygame.Rect(48, 240, 220, 40), "Map", maps, lambda: self.app.host.map_id, self._set_map),
                    Dropdown(pygame.Rect(280, 240, 180, 40), "Mode", modes, lambda: self.app.host.mode, self._set_mode),
                    Dropdown(pygame.Rect(48, 290, 220, 40), "Bots", (("add", "Add bot"), ("remove", "Remove bot")), lambda: "", self._bot_action),
                    Button(pygame.Rect(48, 360, 220, 44), "Start Match", self.start),
                ]
            )
        buttons.append(Button(pygame.Rect(48, 412, 160, 36), "Leave", self.leave))
        self.widgets = [*buttons, self.chat_input]

    def _character_value(self) -> str:
        me = self._me()
        if not me:
            return "volt"
        return me.get("character", "volt") if isinstance(me, dict) else me.character_id

    def _set_character(self, character_id: str) -> None:
        me = self._me()
        if not me:
            return
        if self.app.host is not None and not isinstance(me, dict):
            me.character_id = character_id
            self.app.host.broadcast_lobby()
        elif self.app.client is not None:
            self.app.client.send("SELECT_CHARACTER", {"character": character_id})

    def _team_value(self) -> int:
        me = self._me()
        if not me:
            return 0
        return int(me.get("team", 0)) if isinstance(me, dict) else int(me.team)

    def _set_team(self, team: int) -> None:
        me = self._me()
        if not me:
            return
        mode = self.app.host.mode if self.app.host is not None else str((self.app.client.lobby or {}).get("mode", "")) if self.app.client is not None else ""
        if mode in ("ffa", "coop", "survival"):
            self.app.toast("Teams stay together in this mode.")
            return
        if self.app.host is not None and not isinstance(me, dict):
            me.team = int(team)
            self.app.host.broadcast_lobby()
        elif self.app.client is not None:
            self.app.client.send("SELECT_TEAM", {"team": int(team)})

    def _gun_value(self) -> str:
        me = self._me()
        if not me:
            return "rifle"
        return normalize_gun(me.get("gun", "rifle") if isinstance(me, dict) else getattr(me, "gun", "rifle"))

    def _set_gun(self, gun_id: str) -> None:
        chosen = normalize_gun(gun_id)
        me = self._me()
        if self.app.host is not None and me is not None and not isinstance(me, dict):
            me.gun = chosen
            self.app.host.broadcast_lobby()
        elif self.app.client is not None:
            self.app.client.send("SELECT_GUN", {"gun": chosen})

    def _set_map(self, map_id: str) -> None:
        if self.app.host is not None:
            self.app.host.update_settings(map=map_id)

    def _set_mode(self, mode: str) -> None:
        if self.app.host is None:
            return
        self.app.host.max_players = LAN_LIMITS[mode]
        self.app.host.update_settings(mode=mode)

    def _bot_action(self, action: str) -> None:
        if action == "add":
            self.add_bot()
        else:
            self.remove_bot()

    def ready(self) -> None:
        if self.app.host is not None:
            return
        if self.app.client is not None:
            me = self._me()
            current = bool(me.get("ready")) if isinstance(me, dict) else False
            self.app.client.send("READY_STATE", {"ready": not current})

    def add_bot(self) -> None:
        if self.app.host is None:
            return
        if not self.app.host.add_bot("titan", self.app.host.next_bot_team(), self.app.host.difficulty):
            self.app.toast("The room is full.")

    def remove_bot(self) -> None:
        if self.app.host is None:
            return
        bots = [player.player_id for player in self.app.host.players.values() if player.is_ai]
        if bots:
            self.app.host.remove_player(bots[-1])

    def start(self) -> None:
        host = self.app.host
        if host is None:
            return
        humans = [player for player in host.players.values() if not player.is_ai]
        if any(not player.ready and not player.is_host for player in humans):
            self.app.toast("Wait until every player is ready.")
            return
        self.app.scenes.set(LoadingScene(self.app))

    def send_chat(self) -> None:
        text = self.chat_input.value.strip()[:80]
        self.chat_input.value = ""
        if not text:
            return
        name = self.app.profile_name
        if self.app.host is not None:
            self.app.host.send_chat(name, text)
            self.chat.append(f"{name}: {text}")
            self.chat = self.chat[-6:]
        elif self.app.client is not None:
            self.app.client.send("CHAT_MESSAGE", {"text": text})

    def leave(self) -> None:
        self._shutdown()
        self.app.scenes.set(MultiplayerScene(self.app))

    def _shutdown(self) -> None:
        if self.app.host is not None:
            self.app.host.close()
            self.app.host = None
        if self.app.client is not None:
            self.app.client.send("DISCONNECT", {})
            self.app.client.close()
            self.app.client = None

    def _me(self):
        if self.app.host is not None:
            return self.app.host.players.get(self.app.player_id)
        for player in self._payload().get("players", []):
            if player.get("id") == self.app.player_id:
                return player
        return None


class ResultsScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        self.app.audio.loop("menu")
        buttons = [("Main Menu", self.menu)]
        if self.app.host is None and self.app.client is None:
            buttons.insert(0, ("Play Again", self.again))
        elif self.app.client is not None or self.app.host is not None:
            buttons.insert(0, ("Return to Lobby", lambda: self.app.scenes.set(LobbyScene(self.app))))
        self.widgets = column(buttons, 48, 460, 240)
        outcome = str((self.app.last_result or {}).get("outcome", ""))
        if outcome == "victory":
            self.app.audio.play("core_deliver")
        elif outcome == "defeat":
            self.app.audio.play("down")
        elif outcome == "draw":
            self.app.audio.play("go")
        elif outcome == "survival":
            self.app.audio.play("down")

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        result = self.app.last_result or {}
        titles = {"victory": "VICTORY", "defeat": "DEFEAT", "draw": "DRAW", "aborted": "MATCH ENDED", "survival": "ELIMINATED"}
        title = titles.get(str(result.get("outcome", "")), str(result.get("outcome", "MATCH")).upper())
        detail = f"{result.get('mode', '')}  ·  {result.get('map_id', '')}"
        if result.get("outcome") == "survival":
            detail = f"SURVIVED {int(result.get('waves', 0))} WAVES  ·  {detail}"
        backdrop(screen, self.app, title, detail)
        y = 120
        if result.get("team_scoring") and result.get("mode") not in ("ffa", "survival", "coop", "tutorial", "practice"):
            screen.blit(
                self.app.text(f"BLUE {int(result.get('blue', 0))}    RED {int(result.get('red', 0))}", 18, CORE, "heading"),
                (48, y),
            )
            y += 28
        for item in result.get("participants", []):
            mark = "YOU  " if item.get("is_local") else "     "
            screen.blit(
                self.app.text(
                    f"{mark}{item.get('name', '')}   {item.get('score', 0)}   K {item.get('eliminations', 0)}  D {item.get('deaths', 0)}  A {item.get('assists', 0)}  CORE {item.get('core_deliveries', 0)}",
                    16,
                    TEXT,
                    "body",
                ),
                (48, y),
            )
            y += 24
        screen.blit(self.app.text(f"EXPERIENCE {result.get('xp', 0)}", 18, CORE, "heading"), (48, y + 12))
        if self.app.last_unlocks:
            screen.blit(self.app.text("Unlocked: " + ", ".join(self.app.last_unlocks), 16, ENERGY, "body"), (48, y + 40))
        draw_widgets(screen, self.widgets, self.app)

    def again(self) -> None:
        self.app.start_offline()

    def menu(self) -> None:
        if self.app.host is not None:
            self.app.host.close()
            self.app.host = None
        if self.app.client is not None:
            self.app.client.close()
            self.app.client = None
        self.app.profile = self.app.profiles.snapshot()
        self.app.scenes.set(self.app.main_menu())


class SettingsScene:
    def __init__(self, app, overlay: bool = False) -> None:
        self.app = app
        self.overlay = overlay
        self.pauses_under = not (overlay and (app.host or app.client))
        self.widgets: list = []
        self.message = ""
        self._swallow_mouse = False

    def enter(self) -> None:
        graphics = self.app.settings.graphics()
        audio = self.app.settings.audio()
        presets = (("low", "Low"), ("medium", "Medium"), ("high", "High"))
        resolutions = [(size, f"{size[0]}x{size[1]}") for size in SUPPORTED_RESOLUTIONS]
        self.widgets = [
            Dropdown(pygame.Rect(24, 88, 220, 36), "Preset", presets, lambda: str(graphics.get("preset", "medium")), self.preset),
            Button(pygame.Rect(256, 88, 170, 36), "Reset Controls", self.reset_controls),
            Button(pygame.Rect(438, 88, 140, 36), "Credits", lambda: self.app.scenes.set(CreditsScene(self.app))),
            Button(pygame.Rect(590, 88, 120, 36), "Back", self.back),
            Dropdown(
                pygame.Rect(24, 132, 190, 36),
                "Resolution",
                resolutions,
                lambda: tuple(graphics["resolution"]),
                self.set_resolution,
            ),
            Toggle(pygame.Rect(222, 132, 170, 36), "Fullscreen", lambda: graphics["fullscreen"], self.set_full),
            Toggle(pygame.Rect(400, 132, 170, 36), "FPS counter", lambda: graphics["show_fps"], lambda value: graphics.__setitem__("show_fps", value)),
            Slider(pygame.Rect(24, 176, 360, 44), "Master", lambda: audio["master"], lambda value: self.set_audio("master", value)),
            Slider(pygame.Rect(400, 176, 360, 44), "Music", lambda: audio["music"], lambda value: self.set_audio("music", value)),
            Slider(pygame.Rect(24, 226, 360, 44), "Effects", lambda: audio["sfx"], lambda value: self.set_audio("sfx", value)),
            Slider(pygame.Rect(400, 226, 360, 44), "Interface", lambda: audio["ui"], lambda value: self.set_audio("ui", value)),
            Toggle(pygame.Rect(24, 280, 150, 36), "Mute", lambda: audio["muted"], self.set_mute),
            Toggle(pygame.Rect(182, 280, 170, 36), "Screen shake", lambda: graphics["screen_shake"], lambda value: graphics.__setitem__("screen_shake", value)),
            Toggle(pygame.Rect(360, 280, 160, 36), "Particles", lambda: graphics["particles"], self.set_particles),
            Toggle(pygame.Rect(528, 280, 210, 36), "Reduced motion", lambda: graphics["reduced_motion"], lambda value: graphics.__setitem__("reduced_motion", value)),
            Toggle(pygame.Rect(24, 324, 220, 36), "Team letters", lambda: graphics["colorblind"], lambda value: graphics.__setitem__("colorblind", value)),
        ]
        self.rebind_buttons = []
        x, y = 24, 372
        for action in DEFAULT_BINDINGS:
            self.rebind_buttons.append(Button(pygame.Rect(x, y, 176, 30), action, lambda action=action: self.arm(action), "body"))
            x += 186
            if x > 760:
                x = 24
                y += 34
        self.widgets.extend(self.rebind_buttons)

    def exit(self) -> None:
        self.app.settings.save()

    def handle_event(self, event: pygame.event.Event) -> None:
        if self.app.inputs.rebind and event.type == pygame.KEYDOWN:
            self.message = self.app.inputs.capture_rebind(pygame.key.name(event.key)) or "Binding saved."
            return
        if self.app.inputs.rebind and event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
            self.message = self.app.inputs.capture_rebind("mouse1" if event.button == 1 else "mouse2") or "Binding saved."
            self._swallow_mouse = True
            return
        if self._swallow_mouse and event.type == pygame.MOUSEBUTTONUP:
            self._swallow_mouse = False
            return
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, "SETTINGS", self.message or "Open Preset or Resolution to choose a value.")
        draw_widgets(screen, self.widgets, self.app)
        for button in self.rebind_buttons:
            binding = self.app.settings.bindings().get(button.text, "")
            screen.blit(self.app.text(binding, 12, ACCENT, "body"), (button.rect.right - 54, button.rect.y + 8))

    def preset(self, name: str) -> None:
        self.app.settings.apply_preset(name)
        self.app.apply_display()

    def set_resolution(self, size: tuple[int, int]) -> None:
        self.app.settings.graphics()["resolution"] = list(size)
        self.app.apply_display()

    def set_full(self, value: bool) -> None:
        self.app.settings.graphics()["fullscreen"] = value
        self.app.apply_display()

    def set_audio(self, key: str, value: float) -> None:
        self.app.settings.audio()[key] = value
        self.app.audio.apply()

    def set_particles(self, value: bool) -> None:
        graphics = self.app.settings.graphics()
        graphics["particles"] = value
        if value and int(graphics.get("particle_budget") or 0) <= 0:
            graphics["particle_budget"] = 24

    def set_mute(self, value: bool) -> None:
        self.app.settings.audio()["muted"] = value
        self.app.audio.apply()

    def reset_controls(self) -> None:
        self.app.settings.reset_bindings()
        self.message = "Controls restored."

    def arm(self, action: str) -> None:
        self.app.inputs.rebind = action
        self.message = f"Press a key for {action.replace('_', ' ')}."

    def back(self) -> None:
        self.app.settings.save()
        if self.overlay:
            self.app.scenes.pop_overlay()
        else:
            self.app.scenes.set(self.app.main_menu())


class InfoScene:
    pauses_under = True
    title = "INFO"
    lines: tuple[str, ...] = ()

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        self.widgets = [Button(pygame.Rect(48, 520, 140, 40), "Back", lambda: self.app.scenes.set(self.app.main_menu()))]

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, self.title)
        height = screen.get_height()
        back_top = max(160, height - 56)
        if self.widgets:
            self.widgets[0].rect.y = back_top
        lines = self.body()
        line_h = 22
        capacity = max(1, (back_top - 108) // line_h)
        columns = [lines] if len(lines) <= capacity else [lines[: (len(lines) + 1) // 2], lines[(len(lines) + 1) // 2 :]]
        column_x = min(420, max(280, screen.get_width() // 2 - 24))
        for index, column_lines in enumerate(columns):
            y = 108
            for line in column_lines:
                if y + line_h > back_top - 4:
                    break
                screen.blit(self.app.text(line, 16, TEXT, "body"), (48 + index * column_x, y))
                y += line_h
        draw_widgets(screen, self.widgets, self.app)

    def body(self) -> list[str]:
        return list(self.lines)


class ProfileView(InfoScene):
    title = "PROFILE"

    def body(self) -> list[str]:
        profile = self.app.profile or {}
        player = profile.get("player", {})
        stats = profile.get("stats", {})
        return [
            f"Name {player.get('username', '')}",
            f"Level {profile.get('level', 1)}    Experience {player.get('experience', 0)}",
            f"Skin {profile.get('skin', 'standard')}",
            f"Playtime {int(stats.get('total_playtime', 0))}s",
            "Equipment is cosmetic. The protocol skin unlocks with First Victory.",
        ]


class StatsScene(InfoScene):
    title = "STATISTICS"

    def body(self) -> list[str]:
        stats = (self.app.profile or {}).get("stats", {})
        keys = ("matches_played", "wins", "losses", "draws", "eliminations", "deaths", "assists", "core_captures", "core_deliveries", "ai_wins", "lan_matches", "best_survival_wave")
        return [f"{key.replace('_', ' ')}: {stats.get(key, 0)}" for key in keys] or ["No matches recorded."]


class HistoryScene(InfoScene):
    title = "MATCH HISTORY"

    def body(self) -> list[str]:
        rows = self.app.database.history(12)
        if not rows:
            return ["Completed matches will appear here."]
        return [f"{row['game_mode']}  {row['map_id']}  {row['result']}  {int(row['blue_score'])}-{int(row['red_score'])}" for row in rows]


class AchievementsScene(InfoScene):
    title = "ACHIEVEMENTS"

    def body(self) -> list[str]:
        rows = (self.app.profile or {}).get("achievements", [])
        if not rows:
            return ["Play a competitive match to start progress."]
        return [f"{'UNLOCKED' if row.get('unlocked_at') else 'LOCKED':<10} {row['title']}  {row.get('progress', 0)}/{row['target_value']}" for row in rows]


class LeaderboardScene(InfoScene):
    title = "LOCAL LEADERBOARD"

    def body(self) -> list[str]:
        lines = ["These are records on this computer, not a global ranking."]
        for category in ("wins", "eliminations", "core_deliveries", "survival"):
            lines.append(category.upper())
            rows = self.app.database.leaderboard(category, 5)
            lines.extend([f"  {row['display_name']}  {int(row['value'])}" for row in rows] or ["  No records"])
        return lines


class RecordsScene(InfoScene):
    title = "RECORDS"

    def body(self) -> list[str]:
        profile = ProfileView(self.app).body()
        stats = StatsScene(self.app).body()
        history = HistoryScene(self.app).body()[:6]
        achievements = AchievementsScene(self.app).body()[:8]
        board = [line for line in LeaderboardScene(self.app).body() if line.strip()][:10]
        return ["PROFILE", *profile, "STATISTICS", *stats, "MATCH HISTORY", *history, "ACHIEVEMENTS", *achievements, "LEADERBOARD", *board]


class CreditsScene(InfoScene):
    title = "CREDITS"
    lines = (
        GAME_TITLE,
        "Python and pygame-ce. Original code and procedural art.",
        "Rajdhani, Orbitron, and Inter are used under the SIL Open Font License.",
        "See assets/fonts for the license texts.",
        "LAN play is host-authoritative and is not an encrypted online service.",
    )

    def enter(self) -> None:
        self.widgets = [Button(pygame.Rect(48, 520, 140, 40), "Back", lambda: self.app.scenes.set(SettingsScene(self.app)))]


class NetworkHelp(InfoScene):
    title = "NETWORK HELP"
    lines = (
        "Connect both computers to the same local network.",
        "Allow Pinoselay on Private networks if Windows Firewall asks.",
        "Do not disable the firewall and do not forward these ports to the internet.",
        "Reliable session: TCP 7777. Real-time state: UDP 7777. Discovery: UDP 7778.",
        "If discovery finds nothing, join with the host IPv4 address and port.",
        "A password is checked on the host and is not broadcast.",
    )


class ExitScene:
    pauses_under = True

    def __init__(self, app) -> None:
        self.app = app
        self.widgets: list = []

    def enter(self) -> None:
        self.widgets = column([("Quit", self.app.stop), ("Cancel", lambda: self.app.scenes.set(self.app.main_menu()))], 48, 180)

    def exit(self) -> None:
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        handle_widgets(self.widgets, event, self.app)

    def update(self, dt: float) -> None:
        return None

    def render(self, screen: pygame.Surface) -> None:
        backdrop(screen, self.app, GAME_TITLE, "Quit the arena?")
        draw_widgets(screen, self.widgets, self.app)
