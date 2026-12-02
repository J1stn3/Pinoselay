# Networking

The host is the server, a player, the AI authority, and the score authority. One executable hosts or joins. There is no separate server process and no internet service.

| Purpose | Protocol | Port |
|---|---|---|
| Session and lobby | TCP | 7777, or the next free port the host reports |
| Input and snapshots | UDP | the same port number |

If UDP cannot use the port TCP just took, that pair is closed and the host tries another port.
| Room discovery | UDP | 7778, then 7779 if 7778 is taken |

Sockets are non-blocking. The game loop polls them with `select` and a zero timeout. No network thread touches the simulation.

TCP messages are length-prefixed JSON, at most 48 KB. UDP input is 26 bytes. Snapshots must stay under 1,200 bytes or they are dropped. Passwords are salted SHA-256 and compared with `hmac.compare_digest`. They are not written to logs. Session tokens are 8 random bytes. Pickle, eval, and exec are not used.

Public rooms answer discovery. The refresh sends to this computer, the limited broadcast, and the directed broadcast of every connected IPv4 adapter, on ports 7778 and 7779. The lobby shows the private address another computer on the same Wi-Fi should use. Private rooms do not answer. Direct IP join still works. The host rejects a bad password, a full room, a duplicate living player, a version mismatch, and a new player after the match has started. A player who drops can rejoin the same seat. A bot covers that seat until they return.

Clients send held buttons plus a short latch so a click is not lost if one datagram disappears. The host ignores stale sequence numbers and more than 40 input packets per second from one player. Snapshots are about 15 per second. The client blends other players from the two snapshots around 80 ms ago, and predicts its own movement, including haste, slow, stun, and dash, until the next snapshot corrects it. Cooldowns and shield are in that snapshot, so a joined player sees the same ability timers as the host. Holding the interact key picks up the core. A tap is not required.

If the host closes, the match ends immediately and the client is told. A brief guest disconnect can still rejoin for 8 seconds. This build does not migrate the host. Snapshots also carry closed doors, powerups, zones, turrets, temporary barriers, ability cooldowns, shield, stun, and the latest match sounds so a client draws, hears, and predicts against the same arena the host simulates. Living fighters are packed before defeated ones, and defeated wave enemies do not take a living enemy's place. The snapshot also carries the break before the next wave, control-zone progress, and the free-for-all delivery pads. Drawing the match does not clear sounds that have not been sent yet. A joined player hears their own shot immediately. The result screen uses that player's own seat, so the guest sees defeat when the host wins. The host keeps its own copy, including which row is local. A truncated snapshot is ignored. A dropped pilot's notice includes the seat, and the other players see that a bot is covering it.

Windows Firewall may ask for access on private networks. Allow that. Do not disable the firewall or publish these ports on the internet.

Localhost tests cover a partial TCP frame, a bad password, a ready client, input, a snapshot, and public versus private discovery. Two physical computers have not been tested in this workspace.
