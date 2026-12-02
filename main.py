"""Pinoselay entry point."""

from __future__ import annotations

import sys


def simulate() -> int:
    from corebreak.ai.controller import AIDirector
    from corebreak.gameplay.match_config import MatchSetup, build_offline_config
    from corebreak.gameplay.simulation import Simulation
    from corebreak.characters.registry import CharacterRegistry
    from corebreak.maps.loader import MapLibrary

    registry = CharacterRegistry()
    maps = MapLibrary()
    setup = MatchSetup(mode="duel_ai", difficulty="normal", character_id="volt", map_id="reactor_zero", duration=90, win_score=500)
    config = build_offline_config(setup, "PILOT", "sim", registry.ids())
    sim = Simulation(config, maps.get(config.map_id), registry)
    director = AIDirector(sim)
    for _ in range(30 * 25):
        if sim.finished:
            break
        commands = director.commands(1 / 30)
        sim.step(1 / 30, commands)
    print(f"simulate ticks={sim.tick} state={sim.state} scores={dict(sim.team_scores)}")
    return 0 if sum(sim.team_scores.values()) > 0 else 1


def bench() -> int:
    import time
    import tracemalloc

    from corebreak.ai.controller import AIDirector
    from corebreak.gameplay.match_config import MatchSetup, build_offline_config
    from corebreak.gameplay.simulation import Simulation
    from corebreak.characters.registry import CharacterRegistry
    from corebreak.maps.loader import MapLibrary

    registry = CharacterRegistry()
    maps = MapLibrary()
    setup = MatchSetup(mode="ffa", difficulty="normal", character_id="volt", map_id="reactor_zero", duration=60, win_score=500, ffa_players=6)
    config = build_offline_config(setup, "PILOT", "bench", registry.ids())
    sim = Simulation(config, maps.get(config.map_id), registry)
    director = AIDirector(sim)
    tracemalloc.start()
    started = time.perf_counter()
    for _ in range(30 * 10):
        sim.step(1 / 30, director.commands(1 / 30))
    elapsed = time.perf_counter() - started
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"bench 10s sim in {elapsed:.2f}s wall peak={peak / (1024 * 1024):.1f}MB ticks={sim.tick} scores={dict(sim.team_scores)}")
    return 0


def main() -> int:
    if "--simulate" in sys.argv:
        return simulate()
    if "--bench" in sys.argv:
        return bench()
    from corebreak.core.game import Application

    frames = 8 if "--smoke" in sys.argv else None
    Application().run(max_frames=frames)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
