# Protocol

Protocol version 1. Game version 1.0.0.

## TCP

A frame is a 4-byte big-endian length plus a JSON object:

```text
{"v": 1, "t": "JOIN_REQUEST", "seq": 1, "payload": {}}
```

Clients may send HELLO, JOIN_REQUEST, SELECT_CHARACTER, SELECT_TEAM, READY_STATE, CHAT_MESSAGE, MATCH_LOADED, HEARTBEAT, and DISCONNECT. The host sends JOIN_ACCEPTED, JOIN_REJECTED, LOBBY_STATE, MATCH_START, MATCH_END, CHAT_MESSAGE, PLAYER_JOINED, PLAYER_LEFT, HEARTBEAT, and ERROR.

JOIN_ACCEPTED carries the slot, an 8-byte token as hex, and the lobby. MATCH_START carries the map, mode, seed, and roster. MATCH_END carries the participant results without player ids.

## UDP

Byte 0-1 is `CB`. Byte 2 is the protocol version. Byte 3 is the message type. Bytes 4-11 are the session token.

Type 1 is input. The header is 12 bytes and the body is `!IhhhhBB` (14 bytes), 26 bytes in total. The button mask is fire, secondary, ability Q, ability E, ultimate, dash, interact, transfer. A second mask repeats recent edges.

Type 2 is a snapshot. After the token, `!IBHHB` stores tick, state, time, countdown, and player count. Each player is `!HhhHHBBBBHHBBBBBBBBHB`: position, health, energy, aim, flags, team, character, score, shield, respawn, a movement-scale byte, six cooldown bytes, max health, and the supply reward code. Flag bit 8 means stunned. The core is `!BhhHB`. Scores are `!HHHB`. Projectiles are `!hhHB`. Owner 65535 means the core has no carrier. A trailing sound count and up to six sound ids carry shots, hits, pickups, deliveries, eliminations, abilities, and the start cue for clients. One byte after the sounds is the break before the next wave, in tenths of a second. A count and up to four control zones follow, each with position, capture progress, the team filling it, and the team that scored it. A count and up to six free-for-all delivery pads follow that. A snapshot longer than 1,200 bytes is rejected.

Type 3 and 4 are ping and pong.

## Discovery

A JSON datagram `{"v": 1, "t": "DISCOVER", "protocol": 1, "game": "1.0.0"}` is broadcast to ports 7778 and 7779. A public host answers `DISCOVER_RESPONSE` with the room name, host, counts, mode, map, port, code, and locked flag. The password is not included.
