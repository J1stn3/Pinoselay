# Development progress

Updated after the playable shell, persistence, and automated tests in this workspace.

## Current phase

The playable Windows build is the single file `dist\Pinoselay.exe`. Automated tests, a headless AI duel, and a packaged `--smoke` launch have been run. Physical LAN play and low-end hardware timing have not.

## Completed and tested

- Python 3.14.3 virtual environment, pygame-ce 2.5.8, pytest 9.2.0, PyInstaller 6.22.3.
- Fixed 30 Hz simulation, six characters, six JSON maps, combat, projectiles, health, energy, and the energy-core lifecycle.
- Tutorial, practice, 1v1 through 5v5, free-for-all, cooperative, survival, and custom rules.
- A* pathfinding, finite-state behavior, utility choices, a small attack behavior tree, and four difficulty profiles.
- TCP length-prefixed JSON, UDP input and snapshots, password checks, and UDP room discovery. Refresh finds a public room on this computer without typing its address. A client also joined through this machine's LAN address. That is still one computer.
- Clients receive closed doors, powerups, zones, turrets, barriers, ability cooldowns, shield, and stun in the snapshot. A wiped survival match is shown as eliminated, with the wave count.
- Standing alone on a marked control zone for a few seconds scores it. The capture ring and the team that scored it are drawn for the host and for joined players. In a free-for-all the zone color matches that seat, and each pilot delivers the core to a separate colored ring at their own spawn.
- A tied score enters a full minute of overtime. The clock counts that minute down. The first side to lead during that minute wins. The match is a draw only if the minute ends with the score still tied.
- A joined player gets their own result. When the host wins a team or free-for-all match, the guest's screen says defeat. Sending that result does not clear the host's own seat. The results list shows the score and marks the local row.
- Room search sends to every connected adapter's subnet broadcast, and the lobby shows the private address for another computer on the same Wi-Fi.
- Settings, including every key binding, fit an 800×600 window. Records and the local leaderboard stay above the Back button. The lobby roster fits that width.
- The main menu, mode list, and all six breakers stay inside 800×600, including Exit. Ability icons sit clear of the health panel, and the minimap sits below the door and wave labels. The objective sits below the score banner on a narrow window, and tutorial lines and notices always stay below that banner. Chat sits above the health panel, and the scoreboard stays left of the minimap.
- Free-for-all pilots spawn on separate pads and score by delivering the core to their own pad. The HUD shows the local score and the best score.
- Lobby chat can be typed and sent. Match start passes through a loading screen that reads the map, then opens the match.
- A client dropped during a live match can rejoin the same seat. A bot covers that seat until they return. A different player cannot join after the match has started. Leaving the room on purpose removes the seat.
- The results screen names victory, defeat, draw, eliminated, or match ended, and plays a matching sound.
- Menu buttons and toggles play the interface sound on the UI volume. The splash logo eases in unless menu motion is off.
- Temporary barriers travel in the snapshot, are drawn for clients, and block predicted movement.
- SQLite profiles, match history, achievements, and a local leaderboard. Temporary-database tests pass.
- Pygame window, menus, lobby, HUD, pause, results, settings, and procedural sprites and tones.
- Offline matches for every mode render for 100 simulation ticks without an exception.

## Validation actually run

```text
.\.venv\Scripts\python.exe -m pytest -q
57 passed
```

```text
.\.venv\Scripts\python.exe main.py --simulate
simulate ticks=750 state=playing scores={0: 0, 1: 100}
```

The bot delivered the core within 25 seconds. An earlier 8-second run scored 0–0 because the delivery had not finished yet.

```text
.\.venv\Scripts\python.exe main.py --bench
bench 10s sim in 0.26s wall peak=0.1MB ticks=300
```

A live 3v3 window on this machine held 60 FPS at about 53 MB. The low preset on the same machine held 29.8 FPS at the 30 FPS cap and about 53 MB. That machine is not the low-end target.

```text
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean corebreak.spec
dist\Pinoselay.exe --smoke
exit 0
```

The packaged executable started and the smoke run returned 0. `dist\Pinoselay.exe` is 30114241 bytes and is the whole game. A second Windows computer has not launched this build.

## Not verified

- Two physical computers on Wi-Fi, Ethernet, or a hotspot.
- Frame rate, memory, or CPU on the stated low-end hardware.
- The packaged exe on a second Windows computer. This machine’s `--smoke` run exited 0.
- Gamepad controls. Keyboard and mouse only.

## Known limits

- Clients predict their own walk, ice slide, overloaded carry, haste, slow, stun, and dash, then correct from host snapshots. Ability cooldowns, shield, and match sounds travel in the snapshot. Other players stay interpolated. Free-for-all pilots use separate minimap colors, and team letters show a seat number in a free-for-all.
- An unexpected host disconnect ends the match immediately and tells the client. A dropped guest can still rejoin for 8 seconds. There is no host migration.
- A dropped player can reclaim the same seat. Until they do, a bot plays it. The eight-second mark only changes the lobby record to a bot; the same identity can still return.
- Graphics presets do not change health, damage, speed, or AI.
- Practice and tutorial matches do not write competitive statistics.
- Discovery lists only public rooms that answer a UDP broadcast. Private rooms use Manual IP.
