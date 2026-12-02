"""Runtime commands and entity records. Definitions stay immutable elsewhere."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Command:
    move_x: float = 0.0
    move_y: float = 0.0
    aim_x: float = 1.0
    aim_y: float = 0.0
    fire: bool = False
    secondary: bool = False
    ability_q: bool = False
    ability_e: bool = False
    ultimate: bool = False
    dash: bool = False
    interact: bool = False
    transfer: bool = False
    seq: int = 0

    def clone(self) -> Command:
        return Command(**self.__dict__)


@dataclass
class Fighter:
    slot: int
    name: str
    character_id: str
    team: int
    is_ai: bool
    is_human: bool
    is_local: bool
    player_key: str
    difficulty: str
    x: float
    y: float
    radius: float
    health: float
    energy: float
    max_health: float
    max_energy: float
    speed: float
    color: tuple[int, int, int]
    damage_scale: float = 1.0
    skin: str = "standard"
    gun: str = "rifle"
    prev_x: float = 0.0
    prev_y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    aim_x: float = 1.0
    aim_y: float = 0.0
    alive: bool = True
    respawn_left: float = 0.0
    respawn_enabled: bool = True
    invuln_left: float = 0.0
    shield: float = 0.0
    shield_left: float = 0.0
    supply: int = 0
    supply_left: float = 0.0
    damage_mult: float = 1.0
    damage_mult_left: float = 0.0
    haste_mult: float = 1.0
    haste_left: float = 0.0
    slow_factor: float = 1.0
    slow_left: float = 0.0
    stun_left: float = 0.0
    dash_left: float = 0.0
    dash_vx: float = 0.0
    dash_vy: float = 0.0
    phase_left: float = 0.0
    evasion_left: float = 0.0
    evasion_speed: float = 1.0
    evasion_resist: float = 1.0
    energy_regen_delay: float = 0.0
    cooldowns: dict[str, float] = field(default_factory=dict)
    carrying: bool = False
    transfer_cd: float = 0.0
    spawn_x: float = 0.0
    spawn_y: float = 0.0
    pad_x: float = 0.0
    pad_y: float = 0.0
    last_free_x: float = 0.0
    last_free_y: float = 0.0
    score: int = 0
    eliminations: int = 0
    deaths: int = 0
    assists: int = 0
    core_captures: int = 0
    core_deliveries: int = 0
    objectives: int = 0
    damage_dealt: float = 0.0
    damage_received: float = 0.0
    shots: int = 0
    hits: int = 0
    recent_attackers: list = field(default_factory=list)
    hit_flash: float = 0.0
    is_dummy: bool = False
    statue: bool = False
    strike_left: float = 0.0
    strike_damage: float = 0.0
    strike_hits: set = field(default_factory=set)
    noise_time: float = -10.0
    facing_bucket: int = 0


@dataclass
class Projectile:
    pid: int
    owner: int
    team: int
    x: float
    y: float
    prev_x: float
    prev_y: float
    dx: float
    dy: float
    speed: float
    damage: float
    radius: float
    lifetime: float
    kind: int
    slow: float = 0.0
    slow_dur: float = 0.0


@dataclass
class Core:
    x: float
    y: float
    spawn_x: float
    spawn_y: float
    state: str = "idle"
    owner: int | None = None
    overload: float = 0.0
    respawn_left: float = 0.0
    unattended: float = 0.0
    anchor_x: float = 0.0
    anchor_y: float = 0.0
    prev_x: float = 0.0
    prev_y: float = 0.0


@dataclass
class Turret:
    owner: int
    team: int
    x: float
    y: float
    health: float = 45.0
    cooldown: float = 0.4
    lifetime: float = 10.0
    damage: float = 8.0
    range: float = 150.0
    fire_rate: float = 0.7


@dataclass
class Barrier:
    tiles: list[tuple[int, int]]
    time: float


@dataclass
class EffectZone:
    kind: str
    owner: int
    team: int
    x: float
    y: float
    radius: float
    duration: float
    magnitude: float


@dataclass
class Pickup:
    kind: str
    x: float
    y: float
    life: float = 20.0


@dataclass
class ControlPoint:
    tiles: list[tuple[int, int]]
    x: float
    y: float
    progress: dict[int, float] = field(default_factory=dict)
    lockout: float = 0.0
    owner: int | None = None
