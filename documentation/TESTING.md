# Testing

Automated tests live in `tests/`. `tests/conftest.py` selects the SDL dummy video and audio drivers before pygame starts. Gameplay tests use temporary objects. Database tests use a temporary file and disable backups.

Covered by pytest:

- Map and roster loading.
- Diagonal movement, projectiles, walls, the projectile cap, friendly fire, respawn, core delivery, transfer, and overload.
- A* paths, unreachable goals, the attack tree, core pursuit, retreat, and a free-for-all delivery to separate pads.
- Partial TCP frames, UDP packet size, doors, powerups, cooldowns, stun, and movement scale in a snapshot, a bad password, a joined client, public versus private discovery, a room refresh on this computer, rejoining a dropped seat during a match, the dropped-seat notice, and a join through this machine's LAN address.
- Profile creation, a win recorded once, and practice leaving competitive stats unchanged.
- A dummy-video splash and a rendered offline match for every offline mode.

Not covered by pytest:

- A real monitor, audio device, or GPU.
- Two computers on a physical network.
- The packaged executable, until the build script is run and the exe starts.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall corebreak main.py
.\.venv\Scripts\python.exe main.py --simulate
```
