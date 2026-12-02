# Database

SQLite through the standard library. The file is `%LOCALAPPDATA%\Pinoselay\data\pinoselay.db`. Foreign keys are on. Statements use parameters. Schema version 1 is stored in `schema_migrations`.

Tables: players, player_statistics, matches, match_participants, achievements, player_achievements, cosmetic_unlocks, leaderboard_records, schema_migrations.

An integrity failure renames the file to `corebreak.corrupt-<time>.db` and starts a new database. The old file is not deleted. A daily backup is written with SQLite's backup API and only the newest five daily copies are kept. Tests pass `backup=False` and a temporary path so they do not touch the player's database.

Practice and tutorial results are ignored. The same match id is ignored the second time. Aborted matches can be stored without wins, losses, or experience. Experience and level use `config/defaults/progression.json`. First Victory unlocks the cosmetic protocol stripe. It does not change combat numbers.

The leaderboard is local to this computer.
