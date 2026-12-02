"""Host-authoritative LAN sessions. The game loop polls; sockets never block it."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import select
import socket
import struct
import sys
import time
from dataclasses import dataclass, field

from corebreak.constants import DISCOVERY_PORT, MAX_PLAYERS, TCP_PORT
from corebreak.gameplay.types import Command
from corebreak.networking.protocol import FrameBuffer, ProtocolError, encode_tcp, pack_input, pack_snapshot, unpack_input, unpack_snapshot
from corebreak.utilities.logger import get_logger
from corebreak.utilities.validators import clean_username
from corebreak.version import GAME_VERSION, PROTOCOL_VERSION

log = get_logger("corebreak.net")


def _udp_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if sys.platform == "win32":
        try:
            import ctypes

            disabled = ctypes.c_uint32(0)
            returned = ctypes.c_uint32(0)
            ctypes.windll.ws2_32.WSAIoctl(
                sock.fileno(),
                0x9800000C,
                ctypes.byref(disabled),
                ctypes.sizeof(disabled),
                None,
                0,
                ctypes.byref(returned),
                None,
                None,
            )
        except (OSError, AttributeError):
            pass
    return sock

CLIENT_MESSAGES = {
    "HELLO",
    "JOIN_REQUEST",
    "SELECT_CHARACTER",
    "SELECT_TEAM",
    "SELECT_GUN",
    "READY_STATE",
    "CHAT_MESSAGE",
    "MATCH_LOADED",
    "HEARTBEAT",
    "DISCONNECT",
}


@dataclass
class NetPlayer:
    player_id: str
    name: str
    token: str
    slot: int
    character_id: str = "volt"
    team: int = 0
    ready: bool = False
    is_host: bool = False
    is_ai: bool = False
    difficulty: str = "normal"
    endpoint: tuple[str, int] | None = None
    last_seq: int = 0
    last_seen: float = 0.0
    loaded: bool = False
    command: Command = field(default_factory=Command)
    connection: object | None = None
    departed: bool = False
    gun: str = "rifle"


def _password_hash(salt: str, password: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


class HostSession:
    def __init__(self, host_name: str, room_name: str, player_id: str, max_players: int = 2, public: bool = True, password: str = "") -> None:
        self.host_name = host_name
        self.room_name = room_name
        self.public = public
        self.max_players = max(1, min(MAX_PLAYERS, max_players))
        self.salt = secrets.token_hex(8) if password else ""
        self.password_hash = _password_hash(self.salt, password) if password else ""
        self.code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(4))
        self.mode = "duel_lan"
        self.map_id = "reactor_zero"
        self.difficulty = "normal"
        self.settings = {"duration": 300, "win_score": 500, "friendly_fire": False, "bots": 0}
        self.players: dict[str, NetPlayer] = {}
        self.by_token: dict[str, NetPlayer] = {}
        self.connections: dict[socket.socket, tuple[NetPlayer | None, FrameBuffer]] = {}
        host = NetPlayer(player_id, host_name, secrets.token_hex(4), 0, is_host=True, ready=True)
        self.players[player_id] = host
        self.selector = select  # placeholder replaced by sockets below
        self.tcp: socket.socket | None = None
        self.udp: socket.socket | None = None
        self.discovery: socket.socket | None = None
        self.port = 0
        self.discovery_port = 0
        self.started = False
        self.match_live = False
        self.match_payload: dict = {}
        self.grace: dict[str, float] = {}
        self._read_sockets: list[socket.socket] = []
        self._seq = 1
        self._last_heartbeat = 0.0
        self.input_times: dict[str, list[float]] = {}

    def start(self, port: int = TCP_PORT) -> None:
        candidates = [0, 0, 0, 0] if port == 0 else [port, port + 2, port + 3, port + 4, 0]
        for candidate in candidates:
            tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            tcp.setblocking(False)
            udp = _udp_socket()
            udp.setblocking(False)
            try:
                tcp.bind(("0.0.0.0", candidate))
                chosen = tcp.getsockname()[1]
                udp.bind(("0.0.0.0", chosen))
            except OSError:
                tcp.close()
                udp.close()
                continue
            self.tcp = tcp
            self.udp = udp
            self.port = chosen
            self.tcp.listen(6)
            self.tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._read_sockets = [self.tcp, self.udp]
            self._open_discovery()
            self.started = True
            log.info("Hosting %s on port %s code %s", self.room_name, self.port, self.code)
            return
        self.close()
        raise OSError("No open LAN port is available.")

    def _open_discovery(self) -> None:
        for candidate in (DISCOVERY_PORT, DISCOVERY_PORT + 1, 0):
            sock = _udp_socket()
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setblocking(False)
            try:
                sock.bind(("0.0.0.0", candidate))
            except OSError:
                sock.close()
                continue
            self.discovery = sock
            self.discovery_port = sock.getsockname()[1]
            self._read_sockets.append(sock)
            return

    def poll(self) -> list[dict]:
        events: list[dict] = []
        if not self.started or self.tcp is None:
            return events
        readable, _, _ = select.select(self._read_sockets, [], [], 0)
        now = time.monotonic()
        for sock in readable:
            if sock is self.tcp:
                self._accept(events)
            elif sock is self.udp:
                self._read_udp(events, now)
            elif sock is self.discovery:
                self._read_discovery(sock)
            else:
                self._read_tcp(sock, events, now)
        self._heartbeats(now, events)
        return events

    def lobby_payload(self) -> dict:
        return {
            "room": self.room_name,
            "code": self.code,
            "port": self.port,
            "public": self.public,
            "locked": bool(self.password_hash),
            "mode": self.mode,
            "map": self.map_id,
            "difficulty": self.difficulty,
            "max": self.max_players,
            "settings": dict(self.settings),
            "players": [
                {
                    "id": player.player_id,
                    "name": player.name,
                    "slot": player.slot,
                    "character": player.character_id,
                    "team": player.team,
                    "gun": player.gun,
                    "ready": player.ready,
                    "host": player.is_host,
                    "ai": player.is_ai,
                    "difficulty": player.difficulty,
                }
                for player in self.players.values()
            ],
        }

    def broadcast_lobby(self) -> None:
        self._broadcast("LOBBY_STATE", self.lobby_payload())

    def update_settings(self, **changes) -> None:
        for key, value in changes.items():
            if key in ("mode", "map", "difficulty"):
                setattr(self, "map_id" if key == "map" else key, value)
            elif key in self.settings or key in ("duration", "win_score", "friendly_fire", "bots"):
                self.settings[key] = value
        if "mode" in changes:
            self.assign_mode_teams()
        for player in self.players.values():
            if not player.is_host:
                player.ready = False
        self.broadcast_lobby()

    def team_for_slot(self, slot: int) -> int:
        if self.mode == "ffa":
            return 10 + slot
        if self.mode in ("coop", "survival"):
            return 0
        return self.next_bot_team()

    def next_bot_team(self) -> int:
        if self.mode == "ffa":
            return 10 + self._next_slot()
        if self.mode in ("coop", "survival"):
            return 0
        counts = {0: 0, 1: 0}
        for player in self.players.values():
            if player.team in counts:
                counts[player.team] += 1
        return 0 if counts[0] <= counts[1] else 1

    def assign_mode_teams(self) -> None:
        ordered = sorted(self.players.values(), key=lambda player: player.slot)
        if self.mode == "ffa":
            for player in ordered:
                player.team = 10 + player.slot
            return
        if self.mode in ("coop", "survival"):
            for player in ordered:
                player.team = 0
            return
        for index, player in enumerate(ordered):
            player.team = index % 2

    def add_bot(self, character_id: str, team: int, difficulty: str) -> bool:
        if len(self.players) >= self.max_players:
            return False
        slot = self._next_slot()
        player_id = f"bot-{slot}"
        from corebreak.gameplay.guns import GUN_IDS

        gun = GUN_IDS[secrets.randbelow(len(GUN_IDS))]
        self.players[player_id] = NetPlayer(player_id, f"BOT {slot}", "", slot, character_id, team, True, False, True, difficulty, gun=gun)
        self.broadcast_lobby()
        return True

    def remove_player(self, player_id: str) -> None:
        player = self.players.pop(player_id, None)
        if player is None or player.is_host:
            if player is not None:
                self.players[player_id] = player
            return
        self.by_token.pop(player.token, None)
        if isinstance(player.connection, socket.socket):
            self._drop_socket(player.connection)
        self._broadcast("PLAYER_LEFT", {"id": player_id, "name": player.name})
        self.broadcast_lobby()

    def start_match(self, payload: dict) -> None:
        self.match_live = True
        self.match_payload = dict(payload)
        self._broadcast("MATCH_START", payload)

    def end_match(self, payload: dict) -> None:
        self.match_live = False
        self._broadcast("MATCH_END", payload)

    def send_chat(self, name: str, text: str) -> None:
        self._broadcast("CHAT_MESSAGE", {"name": name, "text": text[:200]})

    def take_commands(self) -> dict[int, Command]:
        return {player.slot: player.command.clone() for player in self.players.values() if not player.is_host and not player.is_ai and player.connection is not None}

    def broadcast_snapshot(self, state: dict) -> None:
        if self.udp is None:
            return
        acks = {player.slot: player.last_seq for player in self.players.values() if not player.is_ai}
        packets: list[tuple[object, bytes]] = []
        try:
            for player in self.players.values():
                if player.endpoint is None or player.is_ai or player.is_host:
                    continue
                packets.append((player.endpoint, pack_snapshot(bytes.fromhex(player.token), state, acks)))
        except ProtocolError as exc:
            log.error("Snapshot dropped: %s", exc)
            return
        for endpoint, personalized in packets:
            try:
                self.udp.sendto(personalized, endpoint)
            except OSError:
                continue

    def close(self) -> None:
        for sock in list(self.connections):
            self._drop_socket(sock)
        for sock in (self.tcp, self.udp, self.discovery):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self.tcp = self.udp = self.discovery = None
        self._read_sockets.clear()
        self.started = False

    def _accept(self, events: list[dict]) -> None:
        if self.tcp is None:
            return
        try:
            conn, addr = self.tcp.accept()
        except BlockingIOError:
            return
        conn.setblocking(False)
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connections[conn] = (None, FrameBuffer())
        self._read_sockets.append(conn)
        log.info("TCP connection from %s", addr[0])

    def _read_tcp(self, sock: socket.socket, events: list[dict], now: float) -> None:
        try:
            data = sock.recv(8192)
        except (BlockingIOError, ConnectionResetError, OSError):
            data = b""
        if not data:
            self._disconnect(sock, events, "Connection closed")
            return
        player, buffer = self.connections.get(sock, (None, None))
        if buffer is None:
            return
        try:
            messages = buffer.feed(data)
        except ProtocolError:
            self._send(sock, "ERROR", {"reason": "Invalid message."})
            self._disconnect(sock, events, "Invalid message")
            return
        for message in messages:
            self._handle(sock, message, events, now)

    def _handle(self, sock: socket.socket, message: dict, events: list[dict], now: float) -> None:
        kind = message.get("t")
        payload = message.get("payload") or {}
        player, _buffer = self.connections.get(sock, (None, None))
        if kind not in CLIENT_MESSAGES:
            self._send(sock, "ERROR", {"reason": "Unsupported message."})
            return
        if player is None and kind not in ("HELLO", "JOIN_REQUEST"):
            self._send(sock, "JOIN_REJECTED", {"reason": "Join first."})
            return
        if kind == "HELLO":
            if payload.get("game") != GAME_VERSION or payload.get("protocol") != PROTOCOL_VERSION:
                self._send(sock, "JOIN_REJECTED", {"reason": "Incompatible game version."})
                return
            self._send(sock, "HELLO", {"game": GAME_VERSION, "protocol": PROTOCOL_VERSION})
            return
        if kind == "JOIN_REQUEST":
            self._join(sock, payload, events, now)
            return
        if player is None:
            return
        player.last_seen = now
        if kind == "HEARTBEAT":
            self._send(sock, "HEARTBEAT", {})
        elif kind == "SELECT_CHARACTER":
            if self.match_live:
                return
            character = str(payload.get("character", ""))
            if character in ("volt", "titan", "phantom", "pulse", "forge", "nova"):
                player.character_id = character
                player.ready = False
                self.broadcast_lobby()
        elif kind == "SELECT_GUN":
            if self.match_live:
                return
            from corebreak.gameplay.guns import normalize_gun

            player.gun = normalize_gun(str(payload.get("gun", "rifle")))
            self.broadcast_lobby()
        elif kind == "SELECT_TEAM":
            if self.match_live or self.mode in ("ffa", "coop", "survival"):
                return
            try:
                team = int(payload.get("team", 0))
            except (TypeError, ValueError):
                return
            if team not in (0, 1):
                return
            player.team = team
            player.ready = False
            self.broadcast_lobby()
        elif kind == "READY_STATE":
            player.ready = bool(payload.get("ready", False))
            self.broadcast_lobby()
        elif kind == "CHAT_MESSAGE":
            text = str(payload.get("text", ""))[:200]
            if text.strip():
                self._broadcast("CHAT_MESSAGE", {"name": player.name, "text": text.strip()})
                events.append({"type": "chat", "name": player.name, "text": text.strip()})
        elif kind == "MATCH_LOADED":
            player.loaded = True
            events.append({"type": "loaded", "id": player.player_id})
        elif kind == "DISCONNECT":
            self._disconnect(sock, events, "Left the room")

    def _join(self, sock: socket.socket, payload: dict, events: list[dict], now: float) -> None:
        if payload.get("game") not in (None, GAME_VERSION) or payload.get("protocol") not in (None, PROTOCOL_VERSION):
            self._send(sock, "JOIN_REJECTED", {"reason": "Incompatible game version."})
            return
        try:
            name = clean_username(str(payload.get("name", "")))
        except ValueError:
            self._send(sock, "JOIN_REJECTED", {"reason": "Enter a valid player name."})
            return
        password = str(payload.get("password", ""))
        if self.password_hash:
            digest = _password_hash(self.salt, password)
            if not hmac.compare_digest(digest, self.password_hash):
                self._send(sock, "JOIN_REJECTED", {"reason": "Incorrect password."})
                return
        elif password:
            self._send(sock, "JOIN_REJECTED", {"reason": "This room has no password."})
            return
        player_id = str(payload.get("player_id", ""))[:40]
        if not player_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-" for ch in player_id):
            self._send(sock, "JOIN_REJECTED", {"reason": "Invalid player identity."})
            return
        existing = self.players.get(player_id)
        if existing is not None and existing.departed and existing.connection is None:
            self._reclaim(sock, existing, events, now)
            return
        if self.match_live:
            self._send(sock, "JOIN_REJECTED", {"reason": "The match has already started."})
            return
        if existing is not None and not existing.is_ai:
            self._send(sock, "JOIN_REJECTED", {"reason": "That player is already in the room."})
            return
        humans = sum(1 for player in self.players.values() if not player.is_ai)
        if humans >= self.max_players:
            self._send(sock, "JOIN_REJECTED", {"reason": "Room is full."})
            return
        token = secrets.token_hex(8)
        slot = self._next_slot()
        player = NetPlayer(player_id, name, token, slot, team=self.team_for_slot(slot), last_seen=now, connection=sock)
        self.players[player_id] = player
        self.by_token[token] = player
        self.connections[sock] = (player, self.connections.get(sock, (None, FrameBuffer()))[1])
        self._send(sock, "JOIN_ACCEPTED", {"id": player_id, "slot": slot, "token": token, "lobby": self.lobby_payload()})
        self._broadcast("PLAYER_JOINED", {"id": player_id, "name": name})
        self.broadcast_lobby()
        events.append({"type": "joined", "id": player_id, "name": name})

    def _read_udp(self, events: list[dict], now: float) -> None:
        if self.udp is None:
            return
        while True:
            try:
                packet, addr = self.udp.recvfrom(2048)
            except BlockingIOError:
                break
            except OSError:
                break
            if len(packet) < 12 or packet[3] not in (1, 3, 5):
                continue
            token = packet[4:12].hex()
            player = self.by_token.get(token)
            if player is None:
                continue
            if player.endpoint is None:
                player.endpoint = addr
            elif player.endpoint[0] != addr[0]:
                continue
            else:
                player.endpoint = addr
            player.last_seen = now
            if packet[3] == 3:
                self.udp.sendto(packet[:2] + bytes((packet[2], 4)) + packet[4:12] + packet[12:], addr)
                continue
            if packet[3] != 1:
                continue
            times = self.input_times.setdefault(token, [])
            times[:] = [stamp for stamp in times if now - stamp < 1]
            if len(times) >= 40:
                continue
            times.append(now)
            try:
                _token, command, _latched = unpack_input(packet)
            except ProtocolError:
                continue
            if command.seq < player.last_seq and player.last_seq - command.seq < 1_000_000:
                continue
            player.last_seq = command.seq
            player.command = command
            events.append({"type": "input", "slot": player.slot})

    def _read_discovery(self, sock: socket.socket) -> None:
        while True:
            try:
                data, addr = sock.recvfrom(2048)
            except BlockingIOError:
                break
            except ConnectionResetError:
                continue
            except OSError:
                break
            if not self.public:
                continue
            try:
                import json

                message = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(message, dict) or message.get("t") != "DISCOVER":
                continue
            if message.get("protocol") not in (None, PROTOCOL_VERSION):
                continue
            humans = sum(1 for player in self.players.values() if not player.is_ai)
            response = {
                "v": PROTOCOL_VERSION,
                "t": "DISCOVER_RESPONSE",
                "game": GAME_VERSION,
                "name": self.room_name,
                "host": self.host_name,
                "players": humans,
                "slots": len(self.players),
                "max": self.max_players,
                "mode": self.mode,
                "map": self.map_id,
                "locked": bool(self.password_hash),
                "port": self.port,
                "code": self.code,
            }
            try:
                sock.sendto(json.dumps(response).encode("utf-8"), addr)
            except OSError:
                continue

    def _heartbeats(self, now: float, events: list[dict]) -> None:
        if now - self._last_heartbeat > 1:
            self._last_heartbeat = now
            self._broadcast("HEARTBEAT", {})
        stale = [player.player_id for player in self.players.values() if player.connection is not None and now - player.last_seen > 5 and player.last_seen > 0]
        for player_id in stale:
            player = self.players.get(player_id)
            if player and isinstance(player.connection, socket.socket):
                self._disconnect(player.connection, events, "Timed out")
        for player_id, until in list(self.grace.items()):
            if now <= until:
                continue
            self.grace.pop(player_id, None)
            player = self.players.get(player_id)
            if player is not None and player.connection is None:
                player.is_ai = True

    def _broadcast(self, message_type: str, payload: dict) -> None:
        packet = encode_tcp(message_type, payload, self._seq)
        self._seq += 1
        for sock, (player, _buffer) in list(self.connections.items()):
            if player is None:
                continue
            self._raw(sock, packet)

    def _send(self, sock: socket.socket, message_type: str, payload: dict) -> None:
        self._raw(sock, encode_tcp(message_type, payload, self._seq))
        self._seq += 1

    def _raw(self, sock: socket.socket, packet: bytes) -> None:
        try:
            sock.sendall(packet)
        except OSError:
            pass

    def _reclaim(self, sock: socket.socket, player: NetPlayer, events: list[dict], now: float) -> None:
        token = secrets.token_hex(8)
        self.by_token.pop(player.token, None)
        player.token = token
        player.connection = sock
        player.endpoint = None
        player.last_seen = now
        player.is_ai = False
        player.departed = False
        self.by_token[token] = player
        self.grace.pop(player.player_id, None)
        _previous, buffer = self.connections.get(sock, (None, FrameBuffer()))
        self.connections[sock] = (player, buffer)
        accepted = {"id": player.player_id, "slot": player.slot, "token": token, "lobby": self.lobby_payload()}
        if self.match_payload:
            accepted["match"] = self.match_payload
        self._send(sock, "JOIN_ACCEPTED", accepted)
        events.append({"type": "rejoined", "id": player.player_id, "slot": player.slot})
        self.broadcast_lobby()

    def _disconnect(self, sock: socket.socket, events: list[dict], reason: str) -> None:
        player, _buffer = self.connections.get(sock, (None, None))
        self._drop_socket(sock)
        if player is None:
            return
        if reason != "Left the room" and self.match_live:
            player.connection = None
            player.endpoint = None
            player.departed = True
            self.by_token.pop(player.token, None)
            self.grace[player.player_id] = time.monotonic() + 8
            self._broadcast("PLAYER_LEFT", {"id": player.player_id, "name": player.name, "slot": player.slot, "grace": True})
            events.append({"type": "left", "id": player.player_id, "slot": player.slot, "reason": reason, "grace": True})
            log.info("Player can rejoin for 8 seconds")
            return
        self.players.pop(player.player_id, None)
        self.by_token.pop(player.token, None)
        self.grace.pop(player.player_id, None)
        self._broadcast("PLAYER_LEFT", {"id": player.player_id, "name": player.name, "slot": player.slot})
        events.append({"type": "left", "id": player.player_id, "slot": player.slot, "reason": reason})
        log.info("Player left: %s", reason)

    def _drop_socket(self, sock: socket.socket) -> None:
        self.connections.pop(sock, None)
        if sock in self._read_sockets:
            self._read_sockets.remove(sock)
        try:
            sock.close()
        except OSError:
            pass

    def _next_slot(self) -> int:
        used = {player.slot for player in self.players.values()}
        slot = 1
        while slot in used:
            slot += 1
        return slot


class ClientSession:
    def __init__(self) -> None:
        self.tcp: socket.socket | None = None
        self.udp: socket.socket | None = None
        self.buffer = FrameBuffer()
        self.phase = "idle"
        self.error = ""
        self.token = b""
        self.token_hex = ""
        self.slot = -1
        self.player_id = ""
        self.lobby: dict = {}
        self.snapshots: list[tuple[float, dict]] = []
        self.started_at = 0.0
        self.last_seen = 0.0
        self.seq = 1
        self.latch = 0
        self.latch_until = 0
        self._held_edges = 0
        self._last_beat = 0.0
        self.match_payload: dict | None = None
        self.events: list[dict] = []
        self.host = ""
        self.port = 0
        self.name = ""
        self.password = ""

    def connect(self, host: str, port: int, name: str, player_id: str, password: str = "") -> None:
        self.player_id = player_id
        self.name = name
        self.password = password
        self.started_at = time.monotonic()
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.setblocking(False)
        self.tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            self.tcp.connect((host, port))
        except BlockingIOError:
            pass
        except OSError as exc:
            self.error = "Could not reach the host."
            log.info("Connect failed: %s", exc.__class__.__name__)
            self.close()
            return
        self.udp = _udp_socket()
        self.udp.setblocking(False)
        self.udp.bind(("0.0.0.0", 0))
        self.host = host
        self.port = port
        self.phase = "connecting"

    def poll(self) -> list[dict]:
        events: list[dict] = []
        if self.phase == "idle" or self.tcp is None:
            return events
        now = time.monotonic()
        if self.phase == "connecting":
            if now - self.started_at > 5:
                self.error = "Connection timed out."
                self.close()
                events.append({"type": "error", "reason": self.error})
                return events
            _readable, writable, errors = select.select([self.tcp], [self.tcp], [self.tcp], 0)
            if errors or (writable and self.tcp.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)):
                self.error = "Connection refused."
                self.close()
                events.append({"type": "error", "reason": self.error})
                return events
            if writable:
                self.phase = "open"
                self.last_seen = now
                self._last_beat = now
                self._send("JOIN_REQUEST", {"name": self.name, "password": self.password, "player_id": self.player_id, "game": GAME_VERSION, "protocol": PROTOCOL_VERSION})
        readable, _, _ = select.select([sock for sock in (self.tcp, self.udp) if sock is not None], [], [], 0)
        if self.tcp in readable:
            try:
                data = self.tcp.recv(8192)
            except OSError:
                data = b""
            if not data:
                self.error = "The host disconnected. The match has ended."
                self.close()
                events.append({"type": "error", "reason": self.error})
                return events
            self.last_seen = now
            try:
                messages = self.buffer.feed(data)
            except ProtocolError:
                self.error = "The host sent an invalid message."
                self.close()
                events.append({"type": "error", "reason": self.error})
                return events
            for message in messages:
                events.extend(self._handle(message, now))
        if self.udp in readable:
            self._read_udp(now)
        if self.phase == "open" and now - self.last_seen > 5:
            self.error = "The host disconnected. The match has ended."
            self.close()
            events.append({"type": "error", "reason": self.error})
        elif self.phase == "open" and now - self._last_beat > 1:
            self._last_beat = now
            self._send("HEARTBEAT", {})
        return events

    def send_input(self, command: Command) -> None:
        if self.phase != "open" or self.udp is None or not self.token:
            return
        mask = 0
        for index, name in enumerate(("fire", "secondary", "ability_q", "ability_e", "ultimate", "dash", "interact", "transfer")):
            if getattr(command, name):
                mask |= 1 << index
        edges = mask & ~self._held_edges
        self._held_edges = mask
        if edges:
            self.latch |= edges
            self.latch_until = self.seq + 3
        if self.seq > self.latch_until:
            self.latch = 0
        packet = pack_input(self.token, self.seq, command, self.latch)
        self.seq += 1
        try:
            self.udp.sendto(packet, (self.host, self.port))
        except OSError:
            pass

    def send(self, message_type: str, payload: dict) -> None:
        self._send(message_type, payload)

    def sample_snapshot(self, delay: float = 0.08) -> dict | None:
        if not self.snapshots:
            return None
        if len(self.snapshots) == 1:
            return self.snapshots[-1][1]
        target = time.monotonic() - delay
        previous = self.snapshots[0]
        current = self.snapshots[-1]
        for stamp, state in self.snapshots:
            if stamp <= target:
                previous = (stamp, state)
            else:
                current = (stamp, state)
                break
        span = max(0.001, current[0] - previous[0])
        blend = clamp_unit((target - previous[0]) / span)
        return _blend(previous[1], current[1], blend)

    def close(self) -> None:
        for sock in (self.tcp, self.udp):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self.tcp = None
        self.udp = None
        self.phase = "idle"

    def _handle(self, message: dict, now: float) -> list[dict]:
        kind = message.get("t")
        payload = message.get("payload") or {}
        self.last_seen = now
        if kind == "JOIN_ACCEPTED":
            self.token_hex = str(payload.get("token", ""))
            self.token = bytes.fromhex(self.token_hex)
            self.slot = int(payload.get("slot", -1))
            self.lobby = payload.get("lobby", {})
            self.phase = "open"
            events = [{"type": "accepted", "lobby": self.lobby}]
            if isinstance(payload.get("match"), dict):
                self.match_payload = payload["match"]
                events.append({"type": "match_start", "payload": self.match_payload})
            return events
        if kind == "JOIN_REJECTED":
            self.error = str(payload.get("reason", "Join rejected."))
            self.close()
            return [{"type": "rejected", "reason": self.error}]
        if kind == "LOBBY_STATE":
            self.lobby = payload
            return [{"type": "lobby", "lobby": payload}]
        if kind == "MATCH_START":
            self.match_payload = payload
            return [{"type": "match_start", "payload": payload}]
        if kind == "MATCH_END":
            return [{"type": "match_end", "payload": payload}]
        if kind == "CHAT_MESSAGE":
            return [{"type": "chat", "name": payload.get("name", ""), "text": payload.get("text", "")}]
        if kind == "PLAYER_LEFT":
            return [{"type": "left", "id": payload.get("id", ""), "slot": int(payload.get("slot", -1)), "grace": bool(payload.get("grace")), "reason": "Left"}]
        if kind == "ERROR":
            self.error = str(payload.get("reason", "Network error."))
            return [{"type": "error", "reason": self.error}]
        return []

    def _read_udp(self, now: float) -> None:
        if self.udp is None:
            return
        while True:
            try:
                packet, _addr = self.udp.recvfrom(2048)
            except BlockingIOError:
                break
            except OSError:
                break
            if len(packet) < 12 or packet[3] != 2:
                continue
            try:
                token, state = unpack_snapshot(packet)
            except ProtocolError:
                continue
            if token != self.token:
                continue
            self.snapshots.append((now, state))
            self.snapshots = self.snapshots[-12:]
            self.last_seen = now

    def _send(self, message_type: str, payload: dict) -> None:
        if self.tcp is None or self.phase == "idle":
            return
        try:
            self.tcp.sendall(encode_tcp(message_type, payload, self.seq))
        except OSError:
            self.error = "The connection was interrupted."


def clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, value))


def _blend(previous: dict, current: dict, blend: float) -> dict:
    state = dict(current)
    previous_players = {player["slot"]: player for player in previous.get("players", [])}
    blended = []
    for player in current.get("players", []):
        copy = dict(player)
        old = previous_players.get(player["slot"])
        if old is not None:
            copy["x"] = old["x"] + (player["x"] - old["x"]) * blend
            copy["y"] = old["y"] + (player["y"] - old["y"]) * blend
        blended.append(copy)
    state["players"] = blended
    return state


class DiscoveryClient:
    def __init__(self) -> None:
        self.sock = _udp_socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.setblocking(False)
        self.sock.bind(("0.0.0.0", 0))
        self.rooms: dict[tuple, dict] = {}

    def request(self) -> None:
        packet = json_discover()
        for port in (DISCOVERY_PORT, DISCOVERY_PORT + 1):
            for address in discovery_targets():
                try:
                    self.sock.sendto(packet, (address, port))
                except OSError:
                    continue

    def poll(self) -> list[dict]:
        now = time.monotonic()
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
            except BlockingIOError:
                break
            except ConnectionResetError:
                continue
            except OSError:
                break
            try:
                import json

                message = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(message, dict) or message.get("t") != "DISCOVER_RESPONSE":
                continue
            if message.get("game") != GAME_VERSION:
                continue
            info = dict(message)
            info["ip"] = addr[0]
            info["seen"] = now
            key = (int(message.get("port", 0)), str(message.get("code", "")))
            previous = self.rooms.get(key)
            if previous is not None and previous.get("ip") != "127.0.0.1" and addr[0] == "127.0.0.1":
                previous["seen"] = now
                continue
            self.rooms[key] = info
        stale = [key for key, info in self.rooms.items() if now - info["seen"] > 3]
        for key in stale:
            del self.rooms[key]
        return list(self.rooms.values())

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def directed_broadcast(address: str, netmask: str) -> str:
    addr = struct.unpack("<I", socket.inet_aton(address))[0]
    mask = struct.unpack("<I", socket.inet_aton(netmask))[0]
    return socket.inet_ntoa(struct.pack("<I", (addr & mask) | (~mask & 0xFFFFFFFF)))


def ipv4_interfaces() -> list[tuple[str, str]]:
    """Each real IPv4 address and the directed broadcast for its subnet."""
    found: dict[str, str] = {}
    for address, netmask in _adapter_addresses():
        if address.startswith("127.") or address == "0.0.0.0" or netmask in {"0.0.0.0", "255.255.255.255"}:
            continue
        found[address] = directed_broadcast(address, netmask)
    if not found:
        for address, netmask in _probe_addresses():
            found[address] = directed_broadcast(address, netmask)
    return sorted(found.items())


def lan_addresses() -> list[str]:
    """Private addresses another computer on this Wi-Fi can use, Wi-Fi ranges first."""

    def rank(address: str) -> tuple:
        if address.startswith("192.168."):
            return (0, address)
        if address.startswith("10."):
            return (1, address)
        return (2, address)

    return sorted((address for address, _broadcast in ipv4_interfaces() if _private_ipv4(address)), key=rank)


def discovery_targets() -> list[str]:
    targets = {"127.0.0.1", "255.255.255.255"}
    for address, broadcast in ipv4_interfaces():
        targets.add(address)
        targets.add(broadcast)
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        infos = []
    for info in infos:
        address = info[4][0]
        if address.startswith("127."):
            continue
        targets.add(address)
        parts = address.split(".")
        if len(parts) == 4 and _private_ipv4(address):
            targets.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")
    return sorted(targets)


def _private_ipv4(address: str) -> bool:
    parts = address.split(".")
    if len(parts) != 4:
        return False
    try:
        octets = [int(part) for part in parts]
    except ValueError:
        return False
    if octets[0] == 10:
        return True
    if octets[0] == 192 and octets[1] == 168:
        return True
    return octets[0] == 172 and 16 <= octets[1] <= 31


def _adapter_addresses() -> list[tuple[str, str]]:
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes
    except OSError:
        return []
    table = ctypes.windll.iphlpapi
    table.GetIpAddrTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    table.GetIpAddrTable.restype = wintypes.DWORD
    size = wintypes.DWORD(0)
    table.GetIpAddrTable(None, ctypes.byref(size), 0)
    if size.value <= 0 or size.value > 65536:
        return []
    buffer = ctypes.create_string_buffer(size.value)
    if table.GetIpAddrTable(buffer, ctypes.byref(size), 0) != 0:
        return []
    raw = buffer.raw
    count = struct.unpack_from("<I", raw, 0)[0]
    addresses: list[tuple[str, str]] = []
    offset = 4
    for _ in range(min(count, 64)):
        if offset + 24 > len(raw):
            break
        addr, _index, mask, _bcast, _reasm, _unused, kind = struct.unpack_from("<IIIIIHH", raw, offset)
        offset += 24
        if kind & 0x0048:
            continue
        addresses.append((socket.inet_ntoa(struct.pack("<I", addr)), socket.inet_ntoa(struct.pack("<I", mask))))
    return addresses


def _probe_addresses() -> list[tuple[str, str]]:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    except OSError:
        return []
    finally:
        probe.close()
    if not _private_ipv4(address):
        return []
    return [(address, "255.255.255.0")]


def json_discover() -> bytes:
    import json

    return json.dumps({"v": PROTOCOL_VERSION, "t": "DISCOVER", "protocol": PROTOCOL_VERSION, "game": GAME_VERSION}).encode("utf-8")
