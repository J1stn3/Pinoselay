import os

import pygame

from corebreak.core.game import Application
from corebreak.core.input_manager import InputManager
from corebreak.core.settings_manager import SettingsManager
from corebreak.scenes.menus import SettingsScene


def test_application_renders_splash(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    app = Application()
    app.run(max_frames=3)
    assert app.screen.get_width() > 0


def test_offline_match_renders(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = Application()
    app.profile = app.profiles.create("RILEY")
    app.setup.mode = "duel_ai"
    app.setup.map_id = "reactor_zero"
    app.setup.duration = 30
    app.start_offline()
    scene = _enter_match(app)
    for _ in range(120):
        scene.update(1 / 30)
        scene.render(app.screen)
    assert scene.sim is not None
    assert scene.sim.tick == 120
    app.shutdown(quit_pygame=False)


def test_every_offline_mode_renders(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = Application()
    app.profile = app.profiles.create("CASE")
    for mode in ("tutorial", "practice", "ffa", "team_2v2", "team_3v3", "coop", "survival", "custom"):
        app.setup.mode = mode
        app.setup.map_id = "training_facility" if mode in ("tutorial", "practice") else "reactor_zero"
        app.start_offline()
        scene = _enter_match(app)
        for _ in range(100):
            scene.update(1 / 30)
            scene.render(app.screen)
        assert scene.sim is not None and scene.sim.tick == 100
    app.shutdown(quit_pygame=False)


def test_small_window_keeps_settings_and_records_on_screen(tmp_path, monkeypatch):
    from corebreak.scenes.menus import CharacterScene, LeaderboardScene, MainMenu, ModeScene

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = Application()
    app.screen = pygame.display.set_mode((800, 600))
    settings = SettingsScene(app)
    settings.enter()
    for widget in settings.widgets:
        assert widget.rect.left >= 0
        assert widget.rect.right <= 800
        assert widget.rect.bottom <= 560
    menu = MainMenu(app)
    menu.enter()
    mode = ModeScene(app)
    mode.enter()
    roster = CharacterScene(app)
    roster.enter()
    for scene in (menu, mode, roster):
        for widget in scene.widgets:
            assert widget.rect.left >= 0
            assert widget.rect.right <= 800
            assert widget.rect.bottom <= 600
    assert any(widget.text == "Exit" for widget in menu.widgets)
    assert any(widget.text == "NOVA" for widget in roster.widgets)
    menu.render(app.screen)
    board = LeaderboardScene(app)
    board.enter()
    board.render(pygame.Surface((800, 600)))
    assert board.widgets[0].rect.bottom <= 600
    app.shutdown(quit_pygame=False)


def test_particles_turn_on_after_the_low_preset(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = Application()
    app.settings.apply_preset("low")
    SettingsScene(app).set_particles(True)
    assert app.settings.graphics()["particles"] is True
    assert app.settings.graphics()["particle_budget"] == 24
    app.shutdown(quit_pygame=False)


def test_host_disconnect_ends_the_match_instead_of_rejoining():
    from corebreak.scenes.gameplay import transient_disconnect

    assert transient_disconnect("The connection was interrupted.")
    assert not transient_disconnect("The host disconnected. The match has ended.")
    assert not transient_disconnect("The host sent an invalid message.")


def test_right_mouse_fires_secondary_and_middle_mouse_does_not(tmp_path):
    pygame.init()
    inputs = InputManager(SettingsManager(tmp_path))
    inputs.context = "game"
    inputs.begin_frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=2, pos=(0, 0))])
    assert inputs.action("secondary") is False
    inputs.begin_frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=(0, 0))])
    assert inputs.action("secondary") is True


def _enter_match(app):
    for _ in range(8):
        app.scenes.apply()
        current = app.scenes.current
        if current is not None and getattr(current, "sim", None) is not None:
            return current
        if current is not None:
            current.update(1 / 30)
            current.render(app.screen)
        app.scenes.apply()
    return app.scenes.current
