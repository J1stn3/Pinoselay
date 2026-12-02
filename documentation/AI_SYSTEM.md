# AI

Bots run only on the authority simulation. They emit the same commands as a player.

Pathfinding is four-direction A* with Manhattan distance and `heapq`. Diagonal corner cutting is disabled. A blocked goal returns no path. Paths are not rebuilt every frame.

Each bot has a finite-state brain: idle, patrol, chase, attack, retreat, recover, capture, deliver, protect, and assist. Utility scores pick the action. A choice holds for at least 0.45 seconds and needs a 0.12 margin to switch. Easy and normal bots do not protect, assist, or detour for energy. A lightweight behavior tree fires only when the target is in range, visible, and the reaction delay has elapsed.

Perception uses line of sight against walls. Hidden opponents are not known. Hard and expert bots lead a moving target. A projectile inside 46 pixels can trigger a dodge. If a bot is ordered to move and barely moves for 0.6 seconds, it sidesteps.

The team blackboard assigns one capturer so allies do not all chase the same core. Survival and cooperative enemies ignore the core. Cooperative enemies path toward the reactor.

| Difficulty | Reaction | Decision interval | Aim error |
|---|---:|---:|---:|
| Easy | 850 ms | 500 ms | 25° |
| Normal | 500 ms | 300 ms | 15° |
| Hard | 300 ms | 200 ms | 8° |
| Expert | 180 ms | 125 ms | 4° |

These are configuration values in `config/difficulty/difficulties.json`, not measured player-performance results.
