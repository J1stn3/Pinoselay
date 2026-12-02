# Interface

The game draws its own panels. There is no browser and no web view.

Colors: background `#080D16`, panels `#182338`, accent `#38BDF8`, blue team `#3B82F6`, red team `#EF4444`, core `#FACC15`, health `#22C55E`, energy `#06B6D4`, text `#F8FAFC`, muted `#94A3B8`. Team letters can be turned on in Settings so teams are not identified by color alone.

Rajdhani, Orbitron, and Inter are bundled under `assets/fonts` with their SIL Open Font License texts. Text surfaces are cached. The low-end preset uses a 30 FPS cap, turns off screen shake, particles, menu motion, and the minimap, and leaves the rules unchanged.

Screens that are wired: splash, profile creation, main menu, mode select, difficulty, character select, map select, practice options, custom match, local multiplayer, create room, join list, manual IP, lobby, gameplay HUD, pause, scoreboard, results, settings, profile, statistics, history, achievements, local leaderboard, credits, network help, and exit confirmation. Character and map cards are buttons with a shared preview rather than separate widget classes for every card.
