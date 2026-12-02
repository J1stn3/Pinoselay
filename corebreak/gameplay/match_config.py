"""Match setup and the authoritative configuration passed into a simulation."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from corebreak.gameplay.guns import GUN_IDS, normalize_gun
from corebreak.utilities.validators import bounded_number, one_of

MODES = {
    "tutorial",
    "practice",
    "duel_ai",
    "duel_lan",
    "team_2v2",
    "team_3v3",
    "team_4v4",
    "team_5v5",
    "ffa",
    "coop",
    "survival",
    "custom",
}
DIFFICULTIES = {"easy", "normal", "hard", "expert"}
TEAM_MODES = {"duel_ai", "duel_lan", "team_2v2", "team_3v3", "team_4v4", "team_5v5", "coop", "survival", "custom"}


@dataclass
class PlayerSlot:
    slot: int
    name: str
    character_id: str
    team: int
    is_ai: bool
    is_local: bool = False
    player_key: str = ""
    difficulty: str = "normal"
    is_dummy: bool = False
    statue: bool = False
    respawn: bool = True
    health_scale: float = 1.0
    damage_scale: float = 1.0
    skin: str = "standard"
    gun: str = "rifle"


@dataclass
class MatchConfig:
    mode: str
    map_id: str
    slots: list[PlayerSlot]
    duration: float = 300.0
    win_score: int = 500
    respawn_delay: float = 3.0
    core_respawn: float = 5.0
    friendly_fire: bool = False
    overload: bool = True
    overtime: bool = True
    powerups: bool = True
    hazards: bool = True
    seed: int = 1
    unlimited_energy: bool = False
    moving_targets: bool = True
    custom_base: str = "team"
    coop_waves: int = 3
    invuln: float = 1.5
    core_enabled: bool = True
    local_slot: int = 0
    lane: bool = False

    @property
    def team_scoring(self) -> bool:
        if self.mode == "custom":
            return self.custom_base != "ffa"
        if self.mode == "ffa":
            return False
        return True

    @property
    def competitive(self) -> bool:
        return self.mode not in ("tutorial", "practice")


@dataclass
class MatchSetup:
    mode: str = "duel_ai"
    difficulty: str = "normal"
    character_id: str = "volt"
    map_id: str = "reactor_zero"
    duration: float = 300.0
    win_score: int = 500
    respawn: float = 3.0
    core_respawn: float = 5.0
    friendly_fire: bool = False
    overload: bool = True
    overtime: bool = True
    powerups: bool = True
    hazards: bool = True
    bot_count: int = 1
    ffa_players: int = 4
    unlimited_energy: bool = False
    moving_targets: bool = True
    custom_base: str = "team"
    coop_waves: int = 3
    skin: str = "standard"
    gun: str = "rifle"


def validate_setup(setup: MatchSetup) -> None:
    one_of(setup.mode, MODES, "mode")
    one_of(setup.difficulty, DIFFICULTIES, "difficulty")
    one_of(setup.custom_base, {"team", "ffa", "coop", "survival"}, "custom rules")
    setup.duration = bounded_number(setup.duration, 30, 1200, "Duration")
    setup.win_score = int(bounded_number(setup.win_score, 20, 5000, "Winning score"))
    setup.respawn = bounded_number(setup.respawn, 0, 20, "Respawn")
    setup.core_respawn = bounded_number(setup.core_respawn, 0, 30, "Core respawn")
    setup.bot_count = int(bounded_number(setup.bot_count, 0, 5, "Bots"))
    setup.ffa_players = int(bounded_number(setup.ffa_players, 2, 6, "Participants"))
    setup.coop_waves = int(bounded_number(setup.coop_waves, 1, 8, "Waves"))


def build_offline_config(
    setup: MatchSetup,
    player_name: str,
    player_key: str,
    roster: list[str],
    rng: random.Random | None = None,
) -> MatchConfig:
    validate_setup(setup)
    rng = rng or random.Random(1)
    roster = [character_id for character_id in roster if character_id != setup.character_id] or list(roster)

    def bot(slot: int, team: int, index: int) -> PlayerSlot:
        return PlayerSlot(
            slot=slot,
            name=f"BOT {index}",
            character_id=roster[(index - 1) % len(roster)],
            team=team,
            is_ai=True,
            difficulty=setup.difficulty,
            player_key=f"ai-{slot}",
            gun=GUN_IDS[rng.randrange(len(GUN_IDS))],
        )

    human = PlayerSlot(
        slot=0,
        name=player_name,
        character_id=setup.character_id,
        team=0,
        is_ai=False,
        is_local=True,
        player_key=player_key,
        skin=setup.skin,
        gun=normalize_gun(setup.gun),
    )
    slots: list[PlayerSlot] = [human]
    mode = setup.mode
    core_enabled = True
    team_size = {"duel_ai": 1, "team_2v2": 2, "team_3v3": 3, "team_4v4": 4, "team_5v5": 5}.get(mode)
    if team_size is not None:
        slot = 1
        number = 1
        for _ in range(team_size - 1):
            slots.append(bot(slot, 0, number))
            slot += 1
            number += 1
        for _ in range(team_size):
            slots.append(bot(slot, 1, number))
            slot += 1
            number += 1
    elif mode == "ffa":
        human.team = 10
        for index in range(1, setup.ffa_players):
            slots.append(bot(index, 10 + index, index))
    elif mode == "coop":
        allies = min(2, setup.bot_count)
        next_slot = 1
        for index in range(allies):
            slots.append(bot(next_slot, 0, index + 1))
            next_slot += 1
        core_enabled = False
    elif mode == "survival":
        core_enabled = True
    elif mode == "custom":
        if setup.custom_base == "ffa":
            human.team = 10
            for index in range(1, setup.ffa_players):
                slots.append(bot(index, 10 + index, index))
        elif setup.custom_base == "coop":
            core_enabled = False
            for index in range(min(2, setup.bot_count)):
                slots.append(bot(index + 1, 0, index + 1))
        elif setup.custom_base == "survival":
            pass
        else:
            count = max(1, setup.bot_count)
            for index in range(count):
                team = 0 if index < count // 2 else 1
                slots.append(bot(index + 1, team, index + 1))
            if all(slot.team == 0 for slot in slots):
                slots[-1].team = 1
    elif mode == "practice":
        pass
    elif mode == "tutorial":
        slots.append(
            PlayerSlot(
                slot=1,
                name="ALLY",
                character_id="pulse",
                team=0,
                is_ai=False,
                statue=True,
                player_key="tutorial-ally",
            )
        )
    if mode == "survival" or (mode == "custom" and setup.custom_base == "survival"):
        for slot in slots:
            slot.respawn = False
    return MatchConfig(
        mode=mode,
        map_id=setup.map_id,
        slots=slots,
        duration=setup.duration if mode not in ("tutorial", "practice", "survival", "coop") else (900 if mode == "tutorial" else setup.duration),
        win_score=setup.win_score if mode != "tutorial" else 99999,
        respawn_delay=1.2 if mode == "tutorial" else setup.respawn,
        core_respawn=1.5 if mode == "tutorial" else setup.core_respawn,
        friendly_fire=setup.friendly_fire,
        overload=setup.overload,
        overtime=setup.overtime and mode not in ("tutorial", "practice", "survival", "coop"),
        powerups=setup.powerups and mode != "tutorial",
        hazards=False if mode in ("tutorial", "practice") else setup.hazards,
        seed=rng.randrange(1, 1_000_000),
        unlimited_energy=setup.unlimited_energy or mode == "tutorial",
        moving_targets=setup.moving_targets,
        custom_base=setup.custom_base if mode == "custom" else ("ffa" if mode == "ffa" else "coop" if mode == "coop" else "survival" if mode == "survival" else "team"),
        coop_waves=setup.coop_waves,
        core_enabled=core_enabled,
        local_slot=0,
    )
