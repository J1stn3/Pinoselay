"""Application shell: display, scenes, profile, and the fixed-rate clock."""

from __future__ import annotations

import pygame

from corebreak.audio.audio_manager import AudioManager
from corebreak.characters.registry import CharacterRegistry
from corebreak.constants import MENU_FPS
from corebreak.core.input_manager import InputManager
from corebreak.core.scene_manager import SceneManager
from corebreak.core.settings_manager import SettingsManager
from corebreak.core.sprites import SpriteBank
from corebreak.database.manager import Database
from corebreak.gameplay.match_config import MatchSetup, build_offline_config
from corebreak.maps.loader import MapLibrary
from corebreak.progression.service import ProfileService
from corebreak.scenes.menus import MainMenu, SplashScene
from corebreak.utilities.logger import get_logger
from corebreak.utilities.paths import asset_dir
from corebreak.version import GAME_TITLE, GAME_VERSION

log = get_logger("corebreak.app")

FONT_FILES = {
    "display": "Orbitron[wght].ttf",
    "heading": "Rajdhani-SemiBold.ttf",
    "body": "Inter[opsz,wght].ttf",
}


class Application:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption(f"{GAME_TITLE} {GAME_VERSION}")
        self.settings = SettingsManager()
        self.screen = pygame.display.set_mode((1280, 720))
        self.apply_display()
        self.characters = CharacterRegistry()
        self.maps = MapLibrary()
        self.sprites = SpriteBank()
        pygame.display.set_icon(self.sprites.logo)
        self.audio = AudioManager(self.settings)
        self.database = Database()
        self.profiles = ProfileService(self.database)
        self.profile = self.profiles.load_active()
        self.inputs = InputManager(self.settings)
        self.scenes = SceneManager()
        self.clock = pygame.time.Clock()
        self.host = None
        self.client = None
        self.setup = MatchSetup()
        if self.profile is not None:
            self.setup.character_id = self.settings.preferences().get("last_character", "volt")
            self.setup.map_id = self.settings.preferences().get("last_map", "reactor_zero")
        self.pending_config = None
        self.last_result = None
        self.last_unlocks: list[str] = []
        self.network_result = None
        self.notice = ""
        self.notice_left = 0.0
        self.fade = 0.0
        self._fade_veil: pygame.Surface | None = None
        self.running = True
        self._fonts: dict = {}
        self._text: dict = {}
        self.scenes.set(SplashScene(self))
        log.info("%s %s ready", GAME_TITLE, GAME_VERSION)

    def run(self, max_frames: int | None = None) -> None:
        frames = 0
        try:
            while self.running:
                self.scenes.apply()
                current = self.scenes.current
                limit = MENU_FPS
                if current is not None and getattr(current, "uses_game_fps", False):
                    limit = int(self.settings.graphics().get("fps_limit", 60))
                dt = self.clock.tick(max(15, limit)) / 1000
                self.notice_left = max(0.0, self.notice_left - dt)
                if self.notice_left <= 0:
                    self.notice = ""
                events = pygame.event.get()
                self.inputs.begin_frame(events)
                if self.inputs.action("fullscreen", "pressed"):
                    self.settings.graphics()["fullscreen"] = not self.settings.graphics()["fullscreen"]
                    self.apply_display()
                for event in events:
                    if event.type == pygame.QUIT:
                        self.running = False
                    else:
                        self.scenes.handle_event(event)
                self.scenes.apply()
                self.scenes.update(dt)
                if self.scenes.take_arrival():
                    graphics = self.settings.graphics()
                    if graphics.get("menu_animations", True) and not graphics.get("reduced_motion", False):
                        self.fade = 1.0
                self.screen = pygame.display.get_surface() or self.screen
                self.scenes.render(self.screen)
                if self.fade > 0:
                    self.fade = max(0.0, self.fade - dt * 4.2)
                    size = self.screen.get_size()
                    if self._fade_veil is None or self._fade_veil.get_size() != size:
                        self._fade_veil = pygame.Surface(size)
                        self._fade_veil.fill((4, 8, 14))
                    self._fade_veil.set_alpha(int(self.fade * 170))
                    self.screen.blit(self._fade_veil, (0, 0))
                pygame.display.flip()
                frames += 1
                if max_frames is not None and frames >= max_frames:
                    break
        finally:
            self.shutdown(quit_pygame=max_frames is None)

    def shutdown(self, quit_pygame: bool = True) -> None:
        self.settings.save()
        if self.host is not None:
            self.host.close()
            self.host = None
        if self.client is not None:
            self.client.close()
            self.client = None
        self.database.close()
        if quit_pygame:
            pygame.quit()

    def stop(self) -> None:
        self.running = False

    def apply_display(self) -> None:
        graphics = self.settings.graphics()
        size = (int(graphics["resolution"][0]), int(graphics["resolution"][1]))
        flags = pygame.RESIZABLE
        if graphics.get("fullscreen"):
            flags |= pygame.FULLSCREEN
        self.screen = pygame.display.set_mode(size, flags)

    def toast(self, text: str) -> None:
        self.notice = text
        self.notice_left = 3.5

    def main_menu(self) -> MainMenu:
        return MainMenu(self)

    def start_offline(self) -> None:
        from corebreak.scenes.menus import LoadingScene

        try:
            self.setup.skin = self.skin
            self.pending_config = build_offline_config(self.setup, self.profile_name, self.player_id, self.characters.ids())
        except ValueError as exc:
            self.toast(str(exc))
            return
        self.scenes.set(LoadingScene(self))

    @property
    def player_id(self) -> str:
        if not self.profile:
            return "local"
        return str(self.profile["player"]["player_id"])

    @property
    def profile_name(self) -> str:
        if not self.profile:
            return "PILOT"
        return str(self.profile["player"]["username"])

    @property
    def skin(self) -> str:
        if not self.profile:
            return "standard"
        return "protocol" if self.profile.get("skin") == "protocol" else "standard"

    def font(self, role: str, size: int) -> pygame.font.Font:
        size = max(10, int(size * float(self.settings.graphics().get("ui_scale", 1.0))))
        key = (role, size)
        cached = self._fonts.get(key)
        if cached is not None:
            return cached
        path = asset_dir() / "fonts" / FONT_FILES.get(role, FONT_FILES["body"])
        try:
            face = pygame.font.Font(str(path), size)
        except (pygame.error, FileNotFoundError, OSError):
            face = pygame.font.Font(str(asset_dir() / "fonts" / "Rajdhani-Regular.ttf"), size)
        self._fonts[key] = face
        return face

    def text(self, value: str, size: int, color: tuple, role: str = "body") -> pygame.Surface:
        key = (value, size, color, role, round(float(self.settings.graphics().get("ui_scale", 1.0)), 2))
        cached = self._text.get(key)
        if cached is None:
            cached = self.font(role, size).render(value, True, color)
            if len(self._text) > 500:
                self._text.pop(next(iter(self._text)))
            self._text[key] = cached
        return cached
