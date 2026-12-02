# Pinoselay

Lightweight Windows Edition. A 2D tactical arena game built with Python and pygame-ce.

**Control the Core. Break the Enemy. Own the Arena.**

## Play from source

```powershell
.\.venv\Scripts\python.exe main.py
```

Headless checks:

```powershell
.\.venv\Scripts\python.exe main.py --simulate
.\.venv\Scripts\python.exe main.py --smoke
.\.venv\Scripts\python.exe -m pytest -q
```

`--smoke` opens the window for a few frames and closes it. `--simulate` runs an AI-only duel without a window.

Python 3.12 was the requested version. This workspace has Python 3.14.3, which is the interpreter in `.venv`. pygame-ce 2.5.8 is pinned. Do not also install the `pygame` package.

## Packaged game

```powershell
.\scripts\build_windows.ps1
```

The file to share is `dist\Pinoselay.exe`. That one file is the whole game. Saves go to `%LOCALAPPDATA%\Pinoselay\`, not next to the exe.

## Multiplayer

Both computers must be on the same local network. The host creates a room and reads the IPv4 address and port in the lobby. The other player joins from the room list or with Manual IP. Windows Firewall should allow Pinoselay on private networks. Do not turn the firewall off and do not expose ports 7777 or 7778 to the internet.

Ordinary LAN play is host-authoritative. It is not an encrypted online service, and a malicious host can affect the match.

## Controls

| Input | Action |
|---|---|
| W A S D | Move |
| Mouse | Aim |
| Left mouse | Primary attack |
| Right mouse | Secondary ability |
| Q / E | Abilities |
| R | Ultimate |
| Space | Dash |
| F | Pick up the core |
| G | Transfer or drop the core |
| Tab | Scoreboard |
| Esc | Pause |
| Enter | Lobby chat |
| F11 | Fullscreen |

Bindings can be changed in Settings.

## Documentation

Design, network protocol, AI, database, testing, and the honest progress log are in `documentation/`.
