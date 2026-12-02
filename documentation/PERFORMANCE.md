# Performance

Design targets, not measurements from low-end hardware:

- 30 simulation ticks per second.
- 30 FPS rendering on the low preset, 60 where the machine can keep up.
- Internal world 640 by 384, scaled once per frame.
- About 15 snapshots per second.
- At most 40 projectiles and about 7 active survival enemies.
- Menu frame cap of 30.

Static tiles are drawn into one converted surface. Fonts and repeated text are cached. AI decisions are staggered by each bot's interval. The network poll does not block.

Measured on this Windows 11 machine, which is not a low-end PC:

- A 10-second match with six participants simulated in 0.26 seconds of wall time. Traced simulation allocations stayed under 1 MB.
- A live 1280×720 window running a 3v3 match held the 60 FPS cap for 4 seconds. The process was about 53 MB.
- The same scene under the SDL dummy driver also held a 60 FPS cap at about 48 MB.
- With the low preset on this same machine, a 3v3 window held 29.8 FPS at the 30 FPS cap and about 53 MB. That is the cap working on this PC, not a measurement from a 2 GB machine.

The 30 FPS low-end target and the 2 GB experimental target have not been measured on that hardware. The low preset still caps rendering at 30 FPS.
