from corebreak.database.manager import Database
from corebreak.gameplay.types import Command
from corebreak.progression.service import ProfileService, build_result
from tests.gameplay.support import simulation


def _finish_delivery():
    sim = simulation()
    sim.config.win_score = 100
    player = sim.local_fighter()
    player.x, player.y = sim.core.x, sim.core.y
    sim.step(1 / 30, {player.slot: Command(interact=True)})
    player.x, player.y = player.pad_x, player.pad_y
    sim.step(1 / 30, {})
    return sim


def test_profile_persists_and_match_is_idempotent(tmp_path):
    database = Database(tmp_path / "corebreak.db", backup=False)
    profiles = ProfileService(database)
    profiles.path = tmp_path / "profile_metadata.json"
    profile = profiles.create("RILEY")
    assert profile["player"]["username"] == "RILEY"
    sim = _finish_delivery()
    sim.config.mode = "duel_ai"
    result = build_result(sim, 0, lan=False)
    first = profiles.record(result)
    second = profiles.record(result)
    stats = database.statistics(profile["player"]["player_id"])
    assert first["xp"] > 0
    assert second["duplicate"] is True
    assert stats["wins"] == 1
    assert stats["core_deliveries"] == 1
    assert database.history(5)
    again = profiles.load_active()
    assert again["player"]["experience"] >= first["xp"]
    database.close()


def test_ultimate_breaker_unlocks_from_wins_and_deliveries(tmp_path):
    database = Database(tmp_path / "corebreak.db", backup=False)
    profiles = ProfileService(database)
    profiles.path = tmp_path / "profile_metadata.json"
    profile = profiles.create("ACE")
    player_id = profile["player"]["player_id"]
    with database.connection:
        database.connection.execute(
            "UPDATE player_statistics SET wins = 10, core_deliveries = 25 WHERE player_id = ?",
            (player_id,),
        )
    unlocked = database._achievements(player_id)
    assert "Ultimate Breaker" in unlocked
    database.close()


def test_practice_does_not_change_competitive_stats(tmp_path):
    database = Database(tmp_path / "corebreak.db", backup=False)
    profiles = ProfileService(database)
    profiles.path = tmp_path / "profile_metadata.json"
    profile = profiles.create("CASE")
    sim = _finish_delivery()
    sim.config.mode = "practice"
    result = build_result(sim, 0, lan=False)
    summary = profiles.record(result)
    stats = database.statistics(profile["player"]["player_id"])
    assert summary["xp"] == 0
    assert stats["matches_played"] == 0
    database.close()
