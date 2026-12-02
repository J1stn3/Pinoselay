# Architecture

`main.py` starts `Application`. The application owns settings, the character registry, maps, sprites, audio, the SQLite database, the profile, input, and a scene stack. Scene changes are queued and applied between frames.

`Simulation.step` is the match authority for offline play and for the host. Humans and bots submit the same `Command` value. Clients send commands. They do not send positions, damage, or scores.

The loop ticks simulation at 30 Hz. Rendering uses the display frame cap from settings, 30 in the low preset and on menus. A catch-up cap of 5 steps and a 0.25 second frame clamp stop a spiral of death. Gameplay draws the previous-to-current position by the leftover fraction of the tick.

Maps are JSON generated from `corebreak/maps/layouts.py` into `config/maps/`. The world is 40 by 24 tiles of 16 pixels. The view scales that surface into the window and converts the mouse back into world coordinates.

Writable data stays in `%LOCALAPPDATA%\Pinoselay\`. Bundled assets and config are read from the project directory or from PyInstaller's extraction path.
