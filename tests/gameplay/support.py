"""Shared constructors for gameplay tests."""

from __future__ import annotations

import random

from corebreak.characters.registry import CharacterRegistry
from corebreak.gameplay.match_config import MatchConfig, MatchSetup, PlayerSlot, build_offline_config
from corebreak.gameplay.simulation import Simulation
from corebreak.maps.loader import MapLibrary


def library() -> MapLibrary:
    return MapLibrary()


def registry() -> CharacterRegistry:
    return CharacterRegistry()


def simulation(mode: str = "duel_ai", map_id: str = "reactor_zero", **setup_kwargs) -> Simulation:
    characters = registry()
    maps = library()
    setup = MatchSetup(mode=mode, map_id=map_id, **setup_kwargs)
    config = build_offline_config(setup, "PLAYER", "player-1", characters.ids(), random.Random(2))
    sim = Simulation(config, maps.get(map_id), characters)
    begin(sim)
    return sim


def custom_sim(slots: list[PlayerSlot], map_id: str = "training_facility", **kwargs) -> Simulation:
    characters = registry()
    maps = library()
    config = MatchConfig(mode=kwargs.pop("mode", "custom"), map_id=map_id, slots=slots, seed=3, **kwargs)
    sim = Simulation(config, maps.get(map_id), characters)
    begin(sim)
    return sim


def begin(sim: Simulation) -> None:
    sim.state = "playing"
    sim.countdown = 0
    for fighter in sim.fighters:
        fighter.invuln_left = 0
