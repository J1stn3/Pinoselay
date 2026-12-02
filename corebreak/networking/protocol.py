"""Versioned TCP frames and compact UDP gameplay packets."""

from __future__ import annotations

import json
import math
import struct

from corebreak.constants import MAX_POWERUPS, PROTOCOL_MAGIC
from corebreak.gameplay.types import Command
from corebreak.utilities.math_utils import clamp
from corebreak.version import PROTOCOL_VERSION

MAX_TCP = 48_000
CHARACTERS = ("volt", "titan", "phantom", "pulse", "forge", "nova")
CHAR_INDEX = {name: index for index, name in enumerate(CHARACTERS)}
STATE_INDEX = {"waiting": 0, "countdown": 1, "playing": 2, "overtime": 3, "completed": 4}
INDEX_STATE = {value: key for key, value in STATE_INDEX.items()}
CORE_INDEX = {"idle": 0, "carried": 1, "dropped": 2, "respawn": 3, "locked": 4}
INDEX_CORE = {value: key for key, value in CORE_INDEX.items()}

BUTTONS = ("fire", "secondary", "ability_q", "ability_e", "ultimate", "dash", "interact", "transfer")
SOUND_IDS = ("shoot", "hit", "core_pickup", "core_deliver", "down", "ability", "go")
SOUND_INDEX = {name: index + 1 for index, name in enumerate(SOUND_IDS)}


class ProtocolError(ValueError):
    pass


def encode_tcp(message_type: str, payload: dict, seq: int = 0) -> bytes:
    if not isinstance(payload, dict):
        raise ProtocolError("payload must be an object")
    body = {"v": PROTOCOL_VERSION, "t": message_type, "seq": seq, "payload": payload}
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if len(raw) > MAX_TCP:
        raise ProtocolError("message too large")
    return struct.pack("!I", len(raw)) + raw


class FrameBuffer:
    def __init__(self) -> None:
        self.buffer = bytearray()

    def feed(self, data: bytes) -> list[dict]:
        self.buffer.extend(data)
        messages: list[dict] = []
        while len(self.buffer) >= 4:
            size = struct.unpack("!I", self.buffer[:4])[0]
            if size <= 0 or size > MAX_TCP:
                raise ProtocolError("invalid frame length")
            if len(self.buffer) < 4 + size:
                break
            raw = bytes(self.buffer[4 : 4 + size])
            del self.buffer[: 4 + size]
            try:
                message = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ProtocolError("invalid JSON") from exc
            if not isinstance(message, dict) or message.get("v") != PROTOCOL_VERSION or "t" not in message:
                raise ProtocolError("unsupported message")
            if not isinstance(message.get("payload", {}), dict):
                raise ProtocolError("invalid payload")
            messages.append(message)
        return messages


def button_mask(command: Command) -> int:
    mask = 0
    for index, name in enumerate(BUTTONS):
        if getattr(command, name):
            mask |= 1 << index
    return mask


def command_from_mask(mask: int, move_x: float, move_y: float, aim_x: float, aim_y: float, seq: int) -> Command:
    values = {name: bool(mask & (1 << index)) for index, name in enumerate(BUTTONS)}
    return Command(move_x=move_x, move_y=move_y, aim_x=aim_x, aim_y=aim_y, seq=seq, **values)


def pack_input(token: bytes, seq: int, command: Command, latched: int) -> bytes:
    if len(token) != 8:
        raise ProtocolError("bad token")
    move_x = int(clamp(command.move_x, -1, 1) * 1000)
    move_y = int(clamp(command.move_y, -1, 1) * 1000)
    aim_x = int(clamp(command.aim_x, -1, 1) * 1000)
    aim_y = int(clamp(command.aim_y, -1, 1) * 1000)
    packet = PROTOCOL_MAGIC + bytes((PROTOCOL_VERSION, 1)) + token
    packet += struct.pack("!IhhhhBB", seq & 0xFFFFFFFF, move_x, move_y, aim_x, aim_y, button_mask(command), latched & 0xFF)
    return packet


def unpack_input(packet: bytes) -> tuple[bytes, Command, int]:
    if len(packet) != 26 or packet[:2] != PROTOCOL_MAGIC or packet[2] != PROTOCOL_VERSION or packet[3] != 1:
        raise ProtocolError("bad input packet")
    token = packet[4:12]
    seq, move_x, move_y, aim_x, aim_y, held, latched = struct.unpack("!IhhhhBB", packet[12:])
    command = command_from_mask(held | latched, move_x / 1000, move_y / 1000, aim_x / 1000, aim_y / 1000, seq)
    return token, command, latched


def _aim_byte(aim_x: float, aim_y: float) -> int:
    angle = math.atan2(aim_y, aim_x) % math.tau
    return int(angle / math.tau * 255) & 255


def _aim_from_byte(value: int) -> tuple[float, float]:
    angle = value / 255 * math.tau
    return math.cos(angle), math.sin(angle)


def _ranked_players(players: list) -> list:
    usable = [player for player in players if not player.get("dummy")]
    alive = [player for player in usable if player.get("alive", True)]
    dead = [player for player in usable if not player.get("alive", True) and not player.get("wave")]
    return (alive + dead)[:16]


def pack_snapshot(token: bytes, state: dict, acks: dict[int, int]) -> bytes:
    players = _ranked_players(state["players"])
    parts = [PROTOCOL_MAGIC + bytes((PROTOCOL_VERSION, 2)) + token]
    parts.append(
        struct.pack(
            "!IBHHB",
            int(state["tick"]) & 0xFFFFFFFF,
            STATE_INDEX.get(state["state"], 0),
            int(clamp(state["time_left"], 0, 6000) * 10),
            int(clamp(state.get("countdown", 0), 0, 30) * 10),
            len(players),
        )
    )
    for player in players:
        flags = (1 if player["alive"] else 0) | (2 if player["carrying"] else 0) | (4 if player["ai"] else 0) | (8 if player.get("stun") else 0)
        cooldowns = list(player.get("cd") or [0, 0, 0, 0, 0, 0])
        while len(cooldowns) < 6:
            cooldowns.append(0)
        parts.append(
            struct.pack(
                "!HhhHHBBBBHHBBBBBBBBHB",
                int(player["slot"]) & 0xFFFF,
                int(clamp(player["x"], -3000, 3000) * 10),
                int(clamp(player["y"], -3000, 3000) * 10),
                int(clamp(player["hp"], 0, 65535)),
                int(clamp(player["en"], 0, 65535)),
                _aim_byte(player["aim_x"], player["aim_y"]),
                flags,
                int(player["team"]) & 255,
                CHAR_INDEX.get(player["character"], 0),
                int(clamp(player["score"], 0, 65535)),
                int(clamp(player["shield"], 0, 65535)),
                int(clamp(player["respawn"], 0, 25.5) * 10),
                int(clamp(float(player.get("move_scale", 1)), 0, 2.55) * 100),
                *[int(clamp(float(value), 0, 25.5) * 10) for value in cooldowns[:6]],
                int(clamp(player.get("max_hp", player["hp"]), 1, 65535)),
                int(clamp(player.get("supply", 0), 0, 4)),
            )
        )
    core = state["core"]
    owner = 65535 if core["owner"] < 0 else int(core["owner"]) & 0xFFFF
    parts.append(
        struct.pack(
            "!BhhHB",
            CORE_INDEX.get(core["state"], 0),
            int(core["x"] * 10),
            int(core["y"] * 10),
            owner,
            int(clamp(core["overload"], 0, 255)),
        )
    )
    scores = state.get("team_scores", {})
    parts.append(struct.pack("!HHHB", int(scores.get(0, 0)) & 65535, int(scores.get(1, 0)) & 65535, int(state.get("reactor", 0)) & 65535, int(state.get("wave", 0)) & 255))
    projectiles = state.get("projectiles", [])[:24]
    parts.append(struct.pack("!B", len(projectiles)))
    for projectile in projectiles:
        parts.append(struct.pack("!hhHB", int(projectile["x"] * 10), int(projectile["y"] * 10), int(projectile["owner"]) & 0xFFFF, int(projectile["kind"]) & 255))
    ack_items = list(acks.items())[:8]
    parts.append(struct.pack("!B", len(ack_items)))
    for slot, seq in ack_items:
        parts.append(struct.pack("!HI", int(slot) & 0xFFFF, int(seq) & 0xFFFFFFFF))
    pickups = list(state.get("pickups", []))[:MAX_POWERUPS]
    zones = list(state.get("zones", []))[:4]
    turrets = list(state.get("turrets", []))[:4]
    barrier_tiles: list[tuple[int, int]] = []
    for barrier in state.get("barriers", []):
        for tile in barrier.get("tiles", []):
            barrier_tiles.append((int(tile[0]), int(tile[1])))
    barrier_tiles = barrier_tiles[:18]
    parts.append(struct.pack("!BBBBB", 1 if state.get("doors_closed") else 0, len(pickups), len(zones), len(turrets), len(barrier_tiles)))
    pickup_kind = {"health": 1, "energy": 2, "haste": 3, "damage": 4, "special": 5}
    zone_kind = {"slow": 1, "gravity": 2, "heal": 3}
    for pickup in pickups:
        parts.append(struct.pack("!hhB", int(pickup["x"] * 10), int(pickup["y"] * 10), pickup_kind.get(pickup.get("kind"), 1)))
    for zone in zones:
        parts.append(struct.pack("!hhBB", int(zone["x"] * 10), int(zone["y"] * 10), int(clamp(zone.get("radius", 16), 0, 255)), zone_kind.get(zone.get("kind"), 1)))
    for turret in turrets:
        parts.append(struct.pack("!hh", int(turret["x"] * 10), int(turret["y"] * 10)))
    for tx, ty in barrier_tiles:
        parts.append(struct.pack("!bb", tx, ty))
    sounds = []
    for item in list(state.get("sounds", []))[:6]:
        if isinstance(item, str):
            name, slot = item, 255
        elif isinstance(item, dict):
            name = str(item.get("name", ""))
            try:
                slot = int(item.get("slot", -1))
            except (TypeError, ValueError):
                slot = -1
            slot = 255 if slot < 0 else slot & 255
        else:
            continue
        if name in SOUND_INDEX:
            sounds.append((SOUND_INDEX[name], slot))
    parts.append(struct.pack("!B", len(sounds)))
    for sound, slot in sounds:
        parts.append(struct.pack("!BB", sound, slot))
    parts.append(struct.pack("!B", int(clamp(float(state.get("intermission", 0)), 0, 25.5) * 10)))
    points = list(state.get("points", []))[:4]
    parts.append(struct.pack("!B", len(points)))
    for point in points:
        owner = int(point.get("owner", -1))
        cap_team = int(point.get("team", -1))
        parts.append(
            struct.pack(
                "!hhBBB",
                int(point["x"] * 10),
                int(point["y"] * 10),
                int(clamp(float(point.get("progress", 0)), 0, 25.5) * 10),
                255 if cap_team < 0 else cap_team & 255,
                255 if owner < 0 else owner & 255,
            )
        )
    pads = [player for player in players if int(player.get("team", 0)) >= 10][:6]
    parts.append(struct.pack("!B", len(pads)))
    for player in pads:
        parts.append(
            struct.pack(
                "!Hhh",
                int(player["slot"]) & 0xFFFF,
                int(float(player.get("pad_x", player["x"])) * 10),
                int(float(player.get("pad_y", player["y"])) * 10),
            )
        )
    packet = b"".join(parts)
    if len(packet) > 1200:
        raise ProtocolError("snapshot exceeds 1200 bytes")
    return packet


def unpack_snapshot(packet: bytes) -> tuple[bytes, dict]:
    try:
        return _unpack_snapshot(packet)
    except struct.error as exc:
        raise ProtocolError("snapshot length mismatch") from exc


def _unpack_snapshot(packet: bytes) -> tuple[bytes, dict]:
    if len(packet) < 20 or packet[:2] != PROTOCOL_MAGIC or packet[2] != PROTOCOL_VERSION or packet[3] != 2:
        raise ProtocolError("bad snapshot")
    token = packet[4:12]
    offset = 12
    tick, state_id, time_left, countdown, count = struct.unpack("!IBHHB", packet[offset : offset + 10])
    offset += 10
    players = []
    for _ in range(count):
        fields = struct.unpack("!HhhHHBBBBHHBBBBBBBBHB", packet[offset : offset + 29])
        offset += 29
        slot, x, y, hp, en, aim, flags, team, character, score, shield, respawn, move_scale = fields[:13]
        cooldowns = fields[13:19]
        max_hp = fields[19]
        supply = fields[20]
        aim_x, aim_y = _aim_from_byte(aim)
        players.append(
            {
                "slot": slot,
                "x": x / 10,
                "y": y / 10,
                "prev_x": x / 10,
                "prev_y": y / 10,
                "hp": hp,
                "max_hp": max_hp,
                "supply": supply,
                "en": en,
                "aim_x": aim_x,
                "aim_y": aim_y,
                "alive": bool(flags & 1),
                "carrying": bool(flags & 2),
                "ai": bool(flags & 4),
                "stun": bool(flags & 8),
                "team": team,
                "character": CHARACTERS[character] if character < len(CHARACTERS) else "volt",
                "score": score,
                "shield": shield,
                "respawn": respawn / 10,
                "move_scale": move_scale / 100,
                "cd": [value / 10 for value in cooldowns],
                "dummy": False,
                "name": "",
            }
        )
    core_state, cx, cy, owner, overload = struct.unpack("!BhhHB", packet[offset : offset + 8])
    offset += 8
    blue, red, reactor, wave = struct.unpack("!HHHB", packet[offset : offset + 7])
    offset += 7
    (projectile_count,) = struct.unpack("!B", packet[offset : offset + 1])
    offset += 1
    projectiles = []
    for _ in range(projectile_count):
        px, py, powner, kind = struct.unpack("!hhHB", packet[offset : offset + 7])
        offset += 7
        projectiles.append({"x": px / 10, "y": py / 10, "owner": powner, "kind": kind})
    (ack_count,) = struct.unpack("!B", packet[offset : offset + 1])
    offset += 1
    acks = {}
    for _ in range(ack_count):
        slot, seq = struct.unpack("!HI", packet[offset : offset + 6])
        offset += 6
        acks[slot] = seq
    if offset + 5 > len(packet):
        raise ProtocolError("snapshot length mismatch")
    doors, pickup_count, zone_count, turret_count, barrier_count = struct.unpack("!BBBBB", packet[offset : offset + 5])
    offset += 5
    pickup_names = {1: "health", 2: "energy", 3: "haste", 4: "damage", 5: "special"}
    zone_names = {1: "slow", 2: "gravity", 3: "heal"}
    pickups = []
    for _ in range(pickup_count):
        px, py, kind = struct.unpack("!hhB", packet[offset : offset + 5])
        offset += 5
        pickups.append({"x": px / 10, "y": py / 10, "kind": pickup_names.get(kind, "health")})
    zones = []
    for _ in range(zone_count):
        zx, zy, radius, kind = struct.unpack("!hhBB", packet[offset : offset + 6])
        offset += 6
        zones.append({"x": zx / 10, "y": zy / 10, "radius": radius, "kind": zone_names.get(kind, "slow")})
    turrets = []
    for _ in range(turret_count):
        tx, ty = struct.unpack("!hh", packet[offset : offset + 4])
        offset += 4
        turrets.append({"x": tx / 10, "y": ty / 10})
    barrier_tiles = []
    for _ in range(barrier_count):
        bx, by = struct.unpack("!bb", packet[offset : offset + 2])
        offset += 2
        barrier_tiles.append((bx, by))
    if offset >= len(packet):
        raise ProtocolError("snapshot length mismatch")
    (sound_count,) = struct.unpack("!B", packet[offset : offset + 1])
    offset += 1
    sounds = []
    for _ in range(sound_count):
        sound_id, slot = struct.unpack("!BB", packet[offset : offset + 2])
        offset += 2
        if 0 < sound_id <= len(SOUND_IDS):
            sounds.append({"name": SOUND_IDS[sound_id - 1], "slot": -1 if slot == 255 else slot})
    if offset >= len(packet):
        raise ProtocolError("snapshot length mismatch")
    (intermission_raw,) = struct.unpack("!B", packet[offset : offset + 1])
    offset += 1
    if offset >= len(packet):
        raise ProtocolError("snapshot length mismatch")
    (point_count,) = struct.unpack("!B", packet[offset : offset + 1])
    offset += 1
    points = []
    for _ in range(point_count):
        px, py, progress, cap_team, point_owner = struct.unpack("!hhBBB", packet[offset : offset + 7])
        offset += 7
        points.append(
            {
                "x": px / 10,
                "y": py / 10,
                "progress": progress / 10,
                "team": -1 if cap_team == 255 else cap_team,
                "owner": -1 if point_owner == 255 else point_owner,
            }
        )
    if offset >= len(packet):
        raise ProtocolError("snapshot length mismatch")
    (pad_count,) = struct.unpack("!B", packet[offset : offset + 1])
    offset += 1
    pads: dict[int, tuple[float, float]] = {}
    for _ in range(pad_count):
        pad_slot, pad_x, pad_y = struct.unpack("!Hhh", packet[offset : offset + 6])
        offset += 6
        pads[pad_slot] = (pad_x / 10, pad_y / 10)
    for player in players:
        if player["slot"] in pads:
            player["pad_x"], player["pad_y"] = pads[player["slot"]]
    if offset != len(packet):
        raise ProtocolError("snapshot length mismatch")
    state = {
        "tick": tick,
        "state": INDEX_STATE.get(state_id, "playing"),
        "time_left": time_left / 10,
        "countdown": countdown / 10,
        "players": players,
        "projectiles": projectiles,
        "core": {"x": cx / 10, "y": cy / 10, "prev_x": cx / 10, "prev_y": cy / 10, "state": INDEX_CORE.get(core_state, "idle"), "owner": -1 if owner == 65535 else owner, "overload": overload},
        "team_scores": {0: blue, 1: red},
        "reactor": reactor,
        "wave": wave,
        "intermission": intermission_raw / 10,
        "points": points,
        "doors_closed": bool(doors),
        "pickups": pickups,
        "turrets": turrets,
        "zones": zones,
        "barriers": [{"tiles": barrier_tiles}],
        "sounds": sounds,
        "acks": acks,
    }
    return token, state
