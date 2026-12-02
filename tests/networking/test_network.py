import socket
import time

from corebreak.gameplay.types import Command
from corebreak.networking.protocol import FrameBuffer, ProtocolError, encode_tcp, pack_input, pack_snapshot, unpack_input, unpack_snapshot
from corebreak.networking.session import ClientSession, DiscoveryClient, HostSession, NetPlayer
from tests.gameplay.support import simulation


def test_partial_tcp_frames_reassemble():
    buffer = FrameBuffer()
    packet = encode_tcp("HELLO", {"name": "ANA"})
    assert buffer.feed(packet[:3]) == []
    assert buffer.feed(packet[3:6]) == []
    messages = buffer.feed(packet[6:])
    assert messages[0]["t"] == "HELLO"
    assert messages[0]["payload"]["name"] == "ANA"


def test_bad_frame_is_rejected():
    buffer = FrameBuffer()
    try:
        buffer.feed(b"\xff\xff\xff\xff")
        raised = False
    except ProtocolError:
        raised = True
    assert raised


def test_input_and_snapshot_roundtrip_and_size():
    token = bytes.fromhex("0011223344556677")
    command = Command(move_x=0.5, move_y=-1, aim_x=0, aim_y=1, fire=True, dash=True, seq=4)
    _token, decoded, _latch = unpack_input(pack_input(token, 4, command, 0))
    assert abs(decoded.move_x - 0.5) < 0.01
    assert decoded.fire and decoded.dash
    sim = simulation()
    state = sim.export_state()
    state["projectiles"] = [{"x": 10 + index, "y": 20, "owner": 1, "kind": 1} for index in range(20)]
    state["doors_closed"] = True
    state["pickups"] = [{"x": 48, "y": 64, "kind": "haste"}]
    state["zones"] = [{"x": 80, "y": 90, "radius": 36, "kind": "slow"}]
    state["turrets"] = [{"x": 120, "y": 140}]
    state["barriers"] = [{"tiles": [(8, 10), (9, 10)]}]
    state["players"][0]["cd"] = [1.2, 0, 0, 0, 6.5, 3.0]
    state["players"][0]["move_scale"] = 1.28
    state["players"][0]["stun"] = True
    state["sounds"] = [{"name": "core_deliver", "slot": 1}, "shoot", "nope"]
    state["intermission"] = 5
    packet = pack_snapshot(token, state, {0: 4, 1: 9})
    assert len(packet) < 1200
    got_token, view = unpack_snapshot(packet)
    assert got_token == token
    assert view["players"]
    assert len(view["projectiles"]) == 20
    assert view["acks"][0] == 4
    assert view["doors_closed"] is True
    assert view["pickups"][0]["kind"] == "haste"
    assert view["zones"][0]["kind"] == "slow"
    assert view["turrets"][0]["x"] == 120
    assert (8, 10) in view["barriers"][0]["tiles"]
    local = next(player for player in view["players"] if player["slot"] == state["players"][0]["slot"])
    assert local["stun"] is True
    assert abs(local["move_scale"] - 1.28) < 0.02
    assert abs(local["cd"][0] - 1.2) < 0.15
    assert abs(local["cd"][4] - 6.5) < 0.15
    assert local["max_hp"] == int(state["players"][0]["max_hp"])
    assert view["sounds"] == [{"name": "core_deliver", "slot": 1}, {"name": "shoot", "slot": -1}]
    assert abs(view["intermission"] - 5) < 0.15


def test_snapshot_keeps_living_enemies_ahead_of_dead_waves():
    token = bytes.fromhex("0011223344556677")
    sim = simulation()
    state = sim.export_state()
    dead = []
    for index in range(12):
        copy = dict(state["players"][0])
        copy["slot"] = 100 + index
        copy["alive"] = False
        copy["wave"] = True
        dead.append(copy)
    living = dict(state["players"][0])
    living["slot"] = 40
    living["alive"] = True
    living["wave"] = True
    state["players"] = [*dead, *state["players"], living]
    _token, view = unpack_snapshot(pack_snapshot(token, state, {}))
    slots = [player["slot"] for player in view["players"]]
    assert 40 in slots
    assert 100 not in slots


def test_match_view_keeps_sounds_until_the_snapshot():
    sim = simulation()
    sim.emit(type="go")
    assert sim.export_state()["sounds"]
    assert sim.export_state()["sounds"]
    assert sim.export_state(True)["sounds"]
    assert sim.export_state()["sounds"] == []


def test_host_rejects_bad_password_and_accepts_a_client():
    host = HostSession("HOST", "Arena", "host-1", max_players=2, password="core")
    guest = ClientSession()
    wrong = ClientSession()
    try:
        host.start(0)
        wrong.connect("127.0.0.1", host.port, "RILEY", "player-wrong", "nope")
        _pump(host, wrong)
        assert wrong.error == "Incorrect password."
        guest.connect("127.0.0.1", host.port, "RILEY", "player-2", "core")
        _pump(host, guest)
        assert guest.lobby
        assert guest.slot > 0
        guest.send("READY_STATE", {"ready": True})
        _pump(host, guest)
        assert any(player["ready"] and player["name"] == "RILEY" for player in host.lobby_payload()["players"])
        sim = simulation()
        player = sim.local_fighter()
        guest.send_input(Command(move_x=1, aim_x=1, aim_y=0, fire=True))
        for _ in range(10):
            host.poll()
            guest.poll()
        commands = host.take_commands()
        assert guest.slot in commands
        assert commands[guest.slot].move_x > 0
        host.broadcast_snapshot(sim.export_state())
        for _ in range(10):
            guest.poll()
        assert guest.snapshots
    finally:
        guest.close()
        wrong.close()
        host.close()


def test_discovery_response_on_localhost():
    host = HostSession("HOST", "Visible", "host-1", public=True)
    finder = DiscoveryClient()
    try:
        host.start(0)
        packet = __import__("json").dumps({"t": "DISCOVER", "protocol": 1, "game": "1.0.0"}).encode()
        finder.sock.sendto(packet, ("127.0.0.1", host.discovery_port))
        time.sleep(0.05)
        host.poll()
        rooms = finder.poll()
        assert any(room["name"] == "Visible" and room["ip"] == "127.0.0.1" for room in rooms)
        private = HostSession("HOST", "Hidden", "host-2", public=False)
        private.start(0)
        finder.sock.sendto(packet, ("127.0.0.1", private.discovery_port))
        time.sleep(0.05)
        private.poll()
        rooms = finder.poll()
        assert all(room["name"] != "Hidden" for room in rooms)
        private.close()
    finally:
        finder.close()
        host.close()


def test_dropped_client_rejoins_the_same_slot_during_a_match():
    host = HostSession("HOST", "Arena", "host-1", max_players=2)
    guest = ClientSession()
    again = ClientSession()
    stranger = ClientSession()
    try:
        host.start(0)
        guest.connect("127.0.0.1", host.port, "RILEY", "player-2")
        _pump(host, guest)
        slot = guest.slot
        host.start_match({"map": "reactor_zero", "mode": "duel_lan", "roster": []})
        host._disconnect(host.players["player-2"].connection, [], "Connection closed")
        assert host.players["player-2"].departed
        again.connect("127.0.0.1", host.port, "RILEY", "player-2")
        _pump(host, again)
        assert again.error == ""
        assert again.slot == slot
        assert again.match_payload["map"] == "reactor_zero"
        assert host.players["player-2"].connection is not None
        stranger.connect("127.0.0.1", host.port, "NOVA", "player-9")
        _pump(host, stranger)
        assert stranger.error == "The match has already started."
    finally:
        stranger.close()
        again.close()
        guest.close()
        host.close()


def test_lobby_teams_follow_the_mode():
    host = HostSession("HOST", "Arena", "host-1", max_players=6)
    host.update_settings(mode="coop")
    assert host.team_for_slot(1) == 0
    assert host.add_bot("volt", host.next_bot_team(), "normal")
    assert {player.team for player in host.players.values()} == {0}
    host.update_settings(mode="ffa")
    assert all(player.team == 10 + player.slot for player in host.players.values())
    host.update_settings(mode="team_2v2")
    teams = sorted(player.team for player in host.players.values())
    assert teams == [0, 1]
    host.close()


def test_locked_modes_ignore_team_changes():
    host = HostSession("HOST", "Arena", "host-1")
    guest = NetPlayer("guest-1", "GUEST", "tok", 1, team=0)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    host.connections[sock] = (guest, FrameBuffer())
    host.players[guest.player_id] = guest
    try:
        host.update_settings(mode="coop")
        guest.team = 0
        host._handle(sock, {"t": "SELECT_TEAM", "payload": {"team": 1}}, [], 0.0)
        assert guest.team == 0
        host.update_settings(mode="duel_lan")
        host._handle(sock, {"t": "SELECT_TEAM", "payload": {"team": 9}}, [], 0.0)
        assert guest.team in (0, 1)
        host.match_live = True
        locked = guest.team
        host._handle(sock, {"t": "SELECT_TEAM", "payload": {"team": 0 if locked else 1}}, [], 0.0)
        assert guest.team == locked
    finally:
        host.close()


def test_truncated_snapshot_is_rejected():
    try:
        unpack_snapshot(b"CB\x01\x02" + b"\x00" * 16)
        raised = False
    except ProtocolError:
        raised = True
    assert raised


def test_dropped_seat_notice_keeps_the_slot():
    client = ClientSession()
    events = client._handle({"t": "PLAYER_LEFT", "payload": {"id": "player-2", "slot": 2, "grace": True}}, 0)
    assert events[0]["grace"] is True
    assert events[0]["slot"] == 2


def test_room_refresh_finds_a_public_room():
    host = HostSession("HOST", "Visible", "host-1", public=True)
    finder = DiscoveryClient()
    try:
        host.start(0)
        finder.request()
        time.sleep(0.05)
        host.poll()
        rooms = finder.poll()
        visible = [room for room in rooms if room["name"] == "Visible"]
        assert len(visible) == 1
    finally:
        finder.close()
        host.close()


def test_wifi_discovery_includes_the_subnet_broadcast():
    from corebreak.networking.session import directed_broadcast, discovery_targets, ipv4_interfaces, lan_addresses

    assert directed_broadcast("192.168.1.20", "255.255.255.0") == "192.168.1.255"
    assert directed_broadcast("10.0.5.9", "255.255.0.0") == "10.0.255.255"
    targets = set(discovery_targets())
    assert "127.0.0.1" in targets
    assert "255.255.255.255" in targets
    interfaces = dict(ipv4_interfaces())
    for address in lan_addresses():
        assert address in targets
        assert interfaces[address] in targets


def test_join_and_discovery_use_the_lan_address():
    from corebreak.scenes.menus import local_ip

    ip = local_ip()
    host = HostSession("HOST", "Visible", "host-1", public=True)
    guest = ClientSession()
    finder = DiscoveryClient()
    try:
        host.start(0)
        guest.connect(ip, host.port, "RILEY", "player-2")
        _pump(host, guest, rounds=40)
        assert guest.slot > 0 and guest.error == ""
        packet = __import__("json").dumps({"t": "DISCOVER", "protocol": 1, "game": "1.0.0"}).encode()
        finder.sock.sendto(packet, (ip, host.discovery_port))
        finder.sock.sendto(packet, ("255.255.255.255", host.discovery_port))
        time.sleep(0.05)
        host.poll()
        rooms = finder.poll()
        assert any(room["name"] == "Visible" for room in rooms)
    finally:
        finder.close()
        guest.close()
        host.close()


def _pump(*nodes, rounds: int = 30) -> None:
    for _ in range(rounds):
        for node in nodes:
            node.poll()
        time.sleep(0.01)
