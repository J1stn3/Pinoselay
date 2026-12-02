from __future__ import annotations

import math

from corebreak.core.game_loop import FixedTimestep
from corebreak.gameplay.match_config import MatchSetup, PlayerSlot, build_offline_config
from corebreak.gameplay.types import Command, Pickup
from tests.gameplay.support import begin, custom_sim, simulation


def test_maps_and_characters_load():
    from corebreak.characters.registry import CharacterRegistry
    from corebreak.maps.loader import MapLibrary

    maps = MapLibrary()
    roster = CharacterRegistry()
    assert set(maps.maps) == {
        "training_facility",
        "reactor_zero",
        "neon_district",
        "industrial_sector",
        "frozen_laboratory",
        "underground_complex",
    }
    assert set(roster.ids()) == {"volt", "titan", "phantom", "pulse", "forge", "nova"}


def test_diagonal_movement_is_not_faster():
    sim = simulation("practice", "training_facility")
    player = sim.local_fighter()
    start_x, start_y = player.x, player.y
    command = Command(move_x=1, move_y=1)
    for _ in range(30):
        sim.step(1 / 30, {player.slot: command})
    traveled = math.hypot(player.x - start_x, player.y - start_y)
    assert traveled <= player.speed * 1.05
    assert traveled > 40


def test_fixed_timestep_is_frame_rate_independent():
    slow = FixedTimestep()
    fast = FixedTimestep()
    slow_steps = sum(slow.advance(1 / 30) for _ in range(30))
    fast_steps = sum(fast.advance(1 / 60) for _ in range(60))
    assert slow_steps == fast_steps == 30
    huge = FixedTimestep()
    assert huge.advance(5) <= 5


def test_projectile_hits_enemy_and_stops_on_walls():
    sim = simulation()
    player = sim.local_fighter()
    enemy = sim.by_slot(1)
    assert enemy is not None
    player.x, player.y = sim.arena.center((8, 12))
    enemy.x, enemy.y = sim.arena.center((12, 12))
    player.aim_x, player.aim_y = 1, 0
    assert sim.spawn_projectile(player, 30, 280, 3, 1.2, 1)
    for _ in range(20):
        sim.step(1 / 30, {})
    assert enemy.health < enemy.max_health
    enemy_health = enemy.health
    player.x, player.y = sim.arena.center((3, 6))
    player.aim_x, player.aim_y = -1, 0
    sim.spawn_projectile(player, 30, 280, 3, 1.0, 1)
    for _ in range(20):
        sim.step(1 / 30, {})
    assert enemy.health == enemy_health


def test_core_pickup_delivery_and_score():
    sim = simulation()
    sim.config.win_score = 100
    player = sim.local_fighter()
    player.x, player.y = sim.core.x, sim.core.y
    sim.step(1 / 30, {player.slot: Command(interact=True)})
    assert player.carrying
    assert player.core_captures == 1
    player.x, player.y = player.pad_x, player.pad_y
    sim.step(1 / 30, {})
    assert player.core_deliveries == 1
    assert player.score >= 100
    assert sim.finished
    assert sim.outcome["kind"] == "team_win"


def test_transfer_keeps_overload_and_max_overload_drops():
    slots = [
        PlayerSlot(0, "PLAYER", "volt", 0, False, True, "player-1"),
        PlayerSlot(1, "ALLY", "pulse", 0, False, False, "ally"),
    ]
    sim = custom_sim(slots, mode="custom", custom_base="team")
    begin(sim)
    player = sim.local_fighter()
    ally = sim.by_slot(1)
    player.x = ally.x = sim.core.x
    player.y = ally.y = sim.core.y
    sim.step(1 / 30, {0: Command(interact=True)})
    assert player.carrying
    sim.core.overload = 42
    sim.step(1 / 30, {0: Command(transfer=True)})
    assert ally.carrying
    assert sim.core.overload > 40
    sim.core.overload = 99
    for _ in range(12):
        sim.step(1 / 30, {})
    assert not ally.carrying
    assert sim.core.state == "dropped"


def test_respawn_and_invulnerability():
    sim = simulation()
    player = sim.local_fighter()
    enemy = sim.by_slot(1)
    sim.hurt(player, 500, enemy, "projectile")
    assert not player.alive
    for _ in range(100):
        sim.step(1 / 30, {})
    assert player.alive
    health = player.health
    sim.hurt(player, 40, enemy, "projectile")
    assert player.health == health


def test_broadcast_result_keeps_the_host_seat():
    from corebreak.progression.service import public_result

    seat = {"slot": 0, "is_local": True, "player_id": "host", "team": 0, "name": "HOST", "score": 120}
    result = {
        "outcome": "victory",
        "result_kind": "team_win",
        "winner_team": 0,
        "participants": [seat],
        "local": seat,
    }
    public = public_result(result)
    assert seat["is_local"] is True
    assert seat["player_id"] == "host"
    assert public["participants"][0]["is_local"] is False
    assert public["participants"][0]["player_id"] is None
    assert public["local"]["player_id"] is None
    assert public["result_kind"] == "team_win"
    assert public["participants"][0] is not seat


def test_guest_sees_defeat_when_the_host_wins():
    from corebreak.progression.service import outcome_for

    assert outcome_for("team_win", 0, None, 1, 1) == "defeat"
    assert outcome_for("team_win", 0, None, 0, 0) == "victory"
    assert outcome_for("player_win", None, 0, 11, 1) == "defeat"
    assert outcome_for("player_win", None, 1, 11, 1) == "victory"
    assert outcome_for("draw", None, None, 1, 1) == "draw"
    assert outcome_for("coop_win", 0, None, 0, 1) == "victory"


def test_narrow_match_hud_clears_the_banner_and_health_panel():
    from corebreak.scenes.gameplay import chat_top, followup_hud_y, scoreboard_origin, side_hud_y

    assert side_hud_y(800) == 56
    assert side_hud_y(1280) == 16
    assert followup_hud_y(800) >= 56
    assert followup_hud_y(1280) >= 56
    assert followup_hud_y(1920) >= 50
    x, panel_w = scoreboard_origin(800, True)
    assert x >= 16
    assert x + panel_w <= 800 - 176
    last = chat_top(600, 4) + 16 * 3
    assert last + 16 <= 600 - 78


def test_overtime_clock_shows_the_time_left():
    from corebreak.scenes.gameplay import clock_text

    assert clock_text({"state": "overtime", "time_left": 59.2}) == "OT 0:59"
    assert clock_text({"state": "playing", "time_left": 125}) == "2:05"


def test_overtime_holds_a_tie_until_the_minute_ends():
    sim = simulation("duel_ai", duration=30, win_score=500)
    sim.team_scores[0] = 80
    sim.team_scores[1] = 80
    sim.time_left = 0
    sim.step(1 / 30, {})
    assert sim.state == "overtime"
    assert sim.finished is False
    for _ in range(30):
        sim.step(1 / 30, {})
    assert sim.state == "overtime"
    assert sim.time_left > 50
    sim.time_left = 0
    sim.step(1 / 30, {})
    assert sim.outcome["kind"] == "draw"


def test_overtime_ends_when_the_tie_breaks():
    sim = simulation("duel_ai", duration=30, win_score=500)
    sim.team_scores[0] = 80
    sim.team_scores[1] = 80
    sim.time_left = 0
    sim.step(1 / 30, {})
    assert sim.state == "overtime"
    sim.team_scores[0] = 100
    sim.step(1 / 30, {})
    assert sim.outcome["kind"] == "team_win"
    assert sim.outcome["team"] == 0


def test_free_for_all_delivery_pads_are_separate():
    from corebreak.networking.protocol import pack_snapshot, unpack_snapshot

    sim = simulation("ffa", ffa_players=4)
    pads = [(fighter.slot, round(fighter.pad_x), round(fighter.pad_y)) for fighter in sim.fighters if fighter.team >= 10]
    assert len(pads) >= 2
    assert len({(x, y) for _slot, x, y in pads}) == len(pads)
    _token, view = unpack_snapshot(pack_snapshot(bytes(8), sim.export_state(), {}))
    synced = {player["slot"]: (round(player["pad_x"]), round(player["pad_y"])) for player in view["players"] if "pad_x" in player}
    assert synced == {slot: (x, y) for slot, x, y in pads}


def test_free_for_all_zone_color_matches_the_seat():
    from corebreak.scenes.gameplay import SOLO_COLORS, _zone_color

    assert _zone_color(10) == SOLO_COLORS[0]
    assert _zone_color(11) == SOLO_COLORS[1]
    assert _zone_color(0) != _zone_color(1)


def test_control_zone_capture_scores_and_syncs():
    from corebreak.networking.protocol import pack_snapshot, unpack_snapshot

    sim = simulation()
    point = sim.control_points[0]
    player = sim.local_fighter()
    player.x, player.y = sim.arena.center(point.tiles[0])
    enemy = sim.by_slot(1)
    enemy.x, enemy.y = sim.find_free(48, 48, enemy.radius)
    for _ in range(100):
        sim.step(1 / 30, {})
    assert player.score >= 30
    assert point.owner == player.team
    _token, view = unpack_snapshot(pack_snapshot(bytes(8), sim.export_state(), {}))
    assert view["points"]
    assert view["points"][0]["owner"] == player.team


def test_hazard_tiles_hurt_outside_practice():
    sim = simulation("duel_ai", "industrial_sector")
    player = sim.local_fighter()
    tile = next(iter(sim.arena.hazards))
    player.x, player.y = sim.arena.center(tile)
    health = player.health
    sim.step(1 / 30, {})
    assert player.health < health
    practice = simulation("practice", "industrial_sector")
    assert practice.config.hazards is False


def test_industrial_doors_block_only_while_closed():
    sim = simulation("duel_ai", "industrial_sector")
    assert sim.arena.doors
    door = next(iter(sim.arena.doors))
    assert not sim.is_blocked(*door)
    sim.doors_closed = True
    assert sim.is_blocked(*door)


def test_bots_dash_to_close_or_dodge():
    import json

    from corebreak.ai.controller import Brain
    from corebreak.gameplay.types import Command
    from corebreak.utilities.paths import config_dir

    table = json.loads((config_dir() / "difficulty" / "difficulties.json").read_text(encoding="utf-8"))
    sim = simulation()
    bot = sim.by_slot(1)
    bot.energy = 100
    expert = Brain("expert", table, 3)
    expert.state = "attack"
    closing = Command(aim_x=1, aim_y=0)
    expert._consider_dash(sim, bot, closing, 160)
    assert closing.dash
    easy = Brain("easy", table, 3)
    easy.state = "attack"
    held = Command()
    easy._consider_dash(sim, bot, held, 160)
    assert not held.dash
    normal = Brain("normal", table, 1)
    normal.state = "dodge"
    away = Command(move_x=-1, move_y=0, aim_x=1, aim_y=0)
    normal._consider_dash(sim, bot, away, 40)
    assert away.dash
    assert away.aim_x < 0


def test_dash_and_shadow_strike_start():
    from corebreak.abilities.handlers import use_ability

    sim = simulation()
    player = sim.local_fighter()
    player.energy = 100
    player.aim_x, player.aim_y = 1, 0
    assert use_ability(sim, player, "dash")
    assert player.dash_left > 0
    player.character_id = "phantom"
    player.cooldowns.clear()
    player.energy = 100
    assert use_ability(sim, player, "ability_q")
    assert player.strike_left > 0


def test_custom_survival_does_not_respawn():
    sim = simulation("custom", custom_base="survival")
    player = sim.local_fighter()
    assert player.respawn_enabled is False
    enemy = sim.spawn_wave_enemy(1)
    sim.hurt(player, 500, enemy, "projectile")
    for _ in range(100):
        sim.step(1 / 30, {})
    assert not player.alive


def test_wave_label_covers_custom_and_joined_matches():
    from corebreak.scenes.gameplay import rules_mode

    assert rules_mode(simulation("custom", custom_base="coop"), None) == "coop"
    assert rules_mode(simulation("survival"), None) == "survival"
    assert rules_mode(None, {"mode": "coop"}) == "coop"


def test_custom_team_bots_fill_both_sides():
    roster = ["volt", "titan", "phantom", "pulse", "forge", "nova"]
    one = build_offline_config(MatchSetup(mode="custom", custom_base="team", bot_count=1), "PLAYER", "player-1", roster)
    assert [slot.team for slot in one.slots] == [0, 1]
    five = build_offline_config(MatchSetup(mode="custom", custom_base="team", bot_count=5), "PLAYER", "player-1", roster)
    teams = [slot.team for slot in five.slots]
    assert teams.count(0) == 3
    assert teams.count(1) == 3


def test_friendly_fire_is_off_by_default():
    sim = simulation("team_2v2")
    player = sim.local_fighter()
    ally = sim.by_slot(1)
    assert ally.team == player.team
    player.x, player.y = sim.arena.center((6, 12))
    ally.x, ally.y = sim.arena.center((9, 12))
    player.aim_x, player.aim_y = 1, 0
    health = ally.health
    sim.spawn_projectile(player, 40, 300, 3, 1, 1)
    for _ in range(20):
        sim.step(1 / 30, {})
    assert ally.health == health


def test_health_percent_uses_current_and_max():
    from corebreak.scenes.gameplay import health_percent

    assert health_percent(72, 100) == 72
    assert health_percent(1, 3) == 33
    assert health_percent(150, 150) == 100


def test_battlefield_pickups_hide_and_return_on_their_own_timers():
    sim = simulation()
    assert {pickup.kind for pickup in sim.pickups} == {"health", "energy", "haste", "damage"}
    player = sim.local_fighter()
    origin = (int(player.x // sim.arena.tile_size), int(player.y // sim.arena.tile_size))
    far = next(
        (tx, ty)
        for ty in range(sim.arena.height)
        for tx in range(sim.arena.width)
        if sim.walkable(tx, ty) and (tx, ty) not in sim.arena.hazards and abs(tx - origin[0]) + abs(ty - origin[1]) > 6
    )
    sim.pickups.clear()
    sim.pickup_returns.clear()
    player.health = player.max_health - 40
    before = player.health
    sim.pickups.append(Pickup("health", player.x, player.y))
    energy_x, energy_y = sim.arena.center(far)
    sim.pickups.append(Pickup("energy", energy_x, energy_y))
    sim.step(1 / 30, {})
    assert player.health > before
    assert all(pickup.kind != "health" for pickup in sim.pickups)
    assert any(pickup.kind == "energy" for pickup in sim.pickups)
    assert [(kind, tile) for kind, _left, tile in sim.pickup_returns] == [("health", origin)]
    healed = player.health
    sim.step(1 / 30, {})
    assert player.health - healed < 5
    for _ in range(29):
        sim.step(1 / 30, {})
    assert any(pickup.kind == "energy" for pickup in sim.pickups)
    assert all(kind == "health" for kind, _left, _tile in sim.pickup_returns)
    assert sim.pickup_returns[0][1] < 9.1
    for fighter in sim.fighters:
        fighter.is_dummy = True
        fighter.x, fighter.y = player.x, player.y
    health = None
    waited = 0
    for waited in range(1, 280):
        sim.step(1 / 30, {})
        found = [pickup for pickup in sim.pickups if pickup.kind == "health"]
        if found:
            health = found[0]
            break
    assert health is not None
    assert 269 <= waited <= 272
    spot = (int(health.x // sim.arena.tile_size), int(health.y // sim.arena.tile_size))
    assert spot != origin
    assert sim.walkable(*spot)
    assert spot not in sim.arena.hazards
    assert not sim.pickup_returns
    from corebreak.networking.protocol import pack_snapshot, unpack_snapshot

    state = sim.export_state()
    packet = pack_snapshot(bytes(8), state, {})
    assert len(packet) < 1200
    _token, view = unpack_snapshot(packet)
    guest = next(pickup for pickup in view["pickups"] if pickup["kind"] == "health")
    assert abs(guest["x"] - health.x) < 0.2
    assert abs(guest["y"] - health.y) < 0.2
    hidden = simulation()
    hidden.pickups.clear()
    hidden.pickup_returns.clear()
    assert "health" not in {pickup["kind"] for pickup in hidden.export_state()["pickups"]}


def test_chosen_gun_replaces_primary_fire():
    from corebreak.gameplay.guns import GUN_IDS
    from corebreak.gameplay.match_config import MatchSetup, build_offline_config
    from corebreak.characters.registry import CharacterRegistry

    config = build_offline_config(MatchSetup(mode="duel_ai", gun="sniper"), "PLAYER", "player-1", CharacterRegistry().ids(), __import__("random").Random(2))
    assert config.slots[0].gun == "sniper"
    assert config.slots[1].is_ai
    assert config.slots[1].gun in GUN_IDS
    sim = simulation()
    player = sim.local_fighter()
    assert player.gun == "rifle"
    player.gun = "shotgun"
    player.x, player.y = sim.arena.center((8, 12))
    sim.step(1 / 30, {player.slot: Command(fire=True, aim_x=1, aim_y=0)})
    mine = [shot for shot in sim.projectiles if shot.owner == player.slot]
    assert len(mine) == 5
    player.gun = "missile"
    player.cooldowns["primary"] = 0
    sim.projectiles.clear()
    sim.step(1 / 30, {player.slot: Command(fire=True, aim_x=1, aim_y=0)})
    mine = [shot for shot in sim.projectiles if shot.owner == player.slot]
    assert len(mine) == 1
    assert mine[0].kind == 8
    assert mine[0].speed < 200


def test_health_line_tracks_current_health():
    from corebreak.scenes.gameplay import health_line_color, health_line_width

    assert health_line_width(50, 100) == 9
    assert health_line_width(100, 100) == 18
    assert health_line_width(0, 100) == 0
    assert health_line_color(80, 100) == (34, 197, 94)
    assert health_line_color(10, 100) == (239, 68, 68)


def test_pickup_tiles_skip_walls_closed_doors_and_hazards():
    sim = simulation("duel_ai", "industrial_sector")
    sim.doors_closed = True
    seen = set()
    for _ in range(40):
        tile = sim._pickup_tile()
        assert tile is not None
        assert sim.walkable(*tile)
        assert tile not in sim.arena.hazards
        assert tile not in sim.arena.doors
        seen.add(tile)
    assert len(seen) > 1


def test_tutorial_has_no_battlefield_pickups():
    sim = simulation("tutorial", "training_facility")
    assert sim.pickups == []
    assert sim.pickup_returns == []


def test_five_versus_five_has_ten_fighters():
    from corebreak.networking.protocol import pack_snapshot

    sim = simulation("team_5v5")
    assert len(sim.fighters) == 10
    assert sum(1 for fighter in sim.fighters if fighter.team == 0) == 5
    assert sum(1 for fighter in sim.fighters if fighter.team == 1) == 5
    assert len(pack_snapshot(bytes(8), sim.export_state(), {})) < 1200


def test_projectile_budget():
    sim = simulation()
    player = sim.local_fighter()
    spawned = 0
    for _ in range(50):
        if sim.spawn_projectile(player, 1, 10, 2, 5, 1):
            spawned += 1
    assert spawned == 40
    assert len(sim.projectiles) == 40
