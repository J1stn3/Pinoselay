from corebreak.ai.behavior_tree import attack_tree
from corebreak.ai.controller import AIDirector
from corebreak.ai.pathfinding import astar
from corebreak.utilities.math_utils import distance
from tests.gameplay.support import simulation


def _open(x: int, y: int) -> bool:
    return 0 <= x < 5 and 0 <= y < 5 and (x, y) not in {(2, 1), (2, 2), (2, 3)}


def test_astar_reaches_goal_and_reports_unreachable():
    path = astar(_open, (0, 2), (4, 2), 5, 5)
    assert path is not None
    assert path[0] == (0, 2)
    assert path[-1] == (4, 2)
    assert all(abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 for a, b in zip(path, path[1:]))
    blocked = astar(lambda x, y: False, (0, 0), (1, 0), 3, 3)
    assert blocked is None


def test_astar_does_not_cut_corners():
    walls = {(1, 0), (0, 1)}

    def walkable(x: int, y: int) -> bool:
        return 0 <= x < 2 and 0 <= y < 2 and (x, y) not in walls

    assert astar(walkable, (0, 0), (1, 1), 2, 2) is None


def test_attack_tree_fires_only_with_los_and_range():
    tree = attack_tree()
    ready = {"los": True, "in_range": True, "reaction_ready": True, "fire": False, "goal": ""}
    tree.tick(ready)
    assert ready["fire"] is True
    blocked = {"los": False, "in_range": True, "reaction_ready": True, "fire": False, "goal": ""}
    tree.tick(blocked)
    assert blocked["fire"] is False


def test_bot_pursues_the_core():
    sim = simulation()
    human = sim.local_fighter()
    human.alive = False
    bot = sim.by_slot(1)
    start = distance(bot.x, bot.y, sim.core.x, sim.core.y)
    director = AIDirector(sim)
    for _ in range(180):
        sim.step(1 / 30, director.commands(1 / 30))
        if bot.carrying or bot.core_captures:
            break
    assert bot.core_captures or bot.carrying or distance(bot.x, bot.y, sim.core.x, sim.core.y) < start - 40


def test_bot_delivers_the_core_while_the_player_is_idle():
    sim = simulation(duration=90)
    director = AIDirector(sim)
    for _ in range(30 * 25):
        sim.step(1 / 30, director.commands(1 / 30))
        if sim.team_scores.get(1, 0) >= 100:
            break
    assert sim.team_scores.get(1, 0) >= 100


def test_ffa_bots_spawn_apart_and_score():
    sim = simulation("ffa", duration=90, ffa_players=4)
    pads = {(round(fighter.pad_x), round(fighter.pad_y)) for fighter in sim.fighters}
    assert len(pads) == len(sim.fighters)
    director = AIDirector(sim)
    for _ in range(30 * 40):
        sim.step(1 / 30, director.commands(1 / 30))
        if sum(fighter.core_deliveries for fighter in sim.fighters) > 0:
            break
    assert sum(fighter.core_deliveries for fighter in sim.fighters) > 0
    assert sum(fighter.score for fighter in sim.fighters) > 0


def test_low_health_utility_prefers_retreat():
    sim = simulation()
    bot = sim.by_slot(1)
    director = AIDirector(sim)
    brain = director.brains.get(1)
    sim.step(1 / 30, director.commands(1 / 30))
    brain = director.brains[1]
    bot.health = 10
    action = brain._choose(sim, bot, director.board)
    assert action in ("retreat", "recover_health")
