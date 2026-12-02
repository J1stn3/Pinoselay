"""Local SQLite storage. Tests pass a temporary file and never touch the real profile."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from corebreak.utilities.logger import get_logger
from corebreak.utilities.paths import user_data_root

log = get_logger("corebreak.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    avatar_id TEXT NOT NULL DEFAULT 'default',
    level INTEGER NOT NULL DEFAULT 1,
    experience INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS player_statistics (
    player_id TEXT PRIMARY KEY,
    matches_played INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    draws INTEGER NOT NULL DEFAULT 0,
    eliminations INTEGER NOT NULL DEFAULT 0,
    deaths INTEGER NOT NULL DEFAULT 0,
    assists INTEGER NOT NULL DEFAULT 0,
    core_captures INTEGER NOT NULL DEFAULT 0,
    core_deliveries INTEGER NOT NULL DEFAULT 0,
    total_playtime REAL NOT NULL DEFAULT 0,
    total_damage_dealt REAL NOT NULL DEFAULT 0,
    total_damage_received REAL NOT NULL DEFAULT 0,
    ai_wins INTEGER NOT NULL DEFAULT 0,
    lan_matches INTEGER NOT NULL DEFAULT 0,
    best_survival_wave INTEGER NOT NULL DEFAULT 0,
    objectives_secured INTEGER NOT NULL DEFAULT 0,
    shots_fired INTEGER NOT NULL DEFAULT 0,
    shots_hit INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (player_id) REFERENCES players(player_id)
);
CREATE TABLE IF NOT EXISTS matches (
    match_id TEXT PRIMARY KEY,
    game_mode TEXT NOT NULL,
    map_id TEXT NOT NULL,
    ai_difficulty TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    duration_seconds REAL NOT NULL,
    result TEXT NOT NULL,
    blue_score INTEGER NOT NULL,
    red_score INTEGER NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS match_participants (
    participant_id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    player_id TEXT,
    display_name TEXT NOT NULL,
    character_id TEXT NOT NULL,
    team INTEGER NOT NULL,
    is_ai INTEGER NOT NULL,
    score INTEGER NOT NULL,
    eliminations INTEGER NOT NULL,
    deaths INTEGER NOT NULL,
    assists INTEGER NOT NULL,
    core_captures INTEGER NOT NULL,
    core_deliveries INTEGER NOT NULL,
    damage_dealt REAL NOT NULL,
    damage_received REAL NOT NULL,
    experience_earned INTEGER NOT NULL,
    FOREIGN KEY (match_id) REFERENCES matches(match_id)
);
CREATE TABLE IF NOT EXISTS achievements (
    achievement_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    target_value INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS player_achievements (
    player_id TEXT NOT NULL,
    achievement_id TEXT NOT NULL,
    progress INTEGER NOT NULL,
    unlocked_at TEXT,
    PRIMARY KEY (player_id, achievement_id),
    FOREIGN KEY (player_id) REFERENCES players(player_id),
    FOREIGN KEY (achievement_id) REFERENCES achievements(achievement_id)
);
CREATE TABLE IF NOT EXISTS cosmetic_unlocks (
    player_id TEXT NOT NULL,
    cosmetic_id TEXT NOT NULL,
    unlocked_at TEXT NOT NULL,
    PRIMARY KEY (player_id, cosmetic_id),
    FOREIGN KEY (player_id) REFERENCES players(player_id)
);
CREATE TABLE IF NOT EXISTS leaderboard_records (
    record_id TEXT PRIMARY KEY,
    player_id TEXT,
    display_name TEXT NOT NULL,
    category TEXT NOT NULL,
    value REAL NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_matches_completed ON matches(completed_at);
CREATE INDEX IF NOT EXISTS idx_participants_match ON match_participants(match_id);
CREATE INDEX IF NOT EXISTS idx_leaderboard_category ON leaderboard_records(category, value);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Database:
    def __init__(self, path: Path | None = None, backup: bool = True) -> None:
        self.path = path or (user_data_root() / "data" / "pinoselay.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        if not self._healthy():
            self._quarantine()
            self.connection = sqlite3.connect(self.path)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA foreign_keys = ON")
        self._migrate()
        if backup and self.path.exists():
            self._backup()

    def _healthy(self) -> bool:
        try:
            row = self.connection.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError:
            return False
        return row is not None and row[0] == "ok"

    def _quarantine(self) -> None:
        self.connection.close()
        if self.path.exists() and self.path.stat().st_size:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            target = self.path.with_name(f"corebreak.corrupt-{stamp}.db")
            self.path.replace(target)
            log.error("Moved unreadable database to %s", target.name)

    def _migrate(self) -> None:
        self.connection.executescript(SCHEMA)
        row = self.connection.execute("SELECT version FROM schema_migrations WHERE version = 1").fetchone()
        if row is None:
            self.connection.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (1, ?)", (utc_now(),))
        self._seed_achievements()
        self.connection.commit()

    def _seed_achievements(self) -> None:
        import json

        from corebreak.utilities.paths import config_dir

        payload = json.loads((config_dir() / "defaults" / "achievements.json").read_text(encoding="utf-8"))
        for item in payload:
            self.connection.execute(
                """
                INSERT INTO achievements (achievement_id, title, description, target_value)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(achievement_id) DO UPDATE SET title = excluded.title, description = excluded.description, target_value = excluded.target_value
                """,
                (item["id"], item["title"], item["description"], int(item["target"])),
            )

    def _backup(self) -> None:
        folder = user_data_root() / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d")
        target = folder / f"corebreak-{stamp}.db"
        if target.exists():
            return
        copy = sqlite3.connect(target)
        try:
            self.connection.backup(copy)
        finally:
            copy.close()
        files = sorted(folder.glob("corebreak-*.db"))
        for extra in files[:-5]:
            extra.unlink(missing_ok=True)

    def close(self) -> None:
        self.connection.close()

    def create_player(self, username: str) -> dict:
        player_id = str(uuid.uuid4())
        now = utc_now()
        with self.connection:
            self.connection.execute(
                "INSERT INTO players (player_id, username, avatar_id, level, experience, created_at, updated_at) VALUES (?, ?, 'default', 1, 0, ?, ?)",
                (player_id, username, now, now),
            )
            self.connection.execute("INSERT INTO player_statistics (player_id) VALUES (?)", (player_id,))
        return self.player(player_id)

    def player(self, player_id: str) -> dict:
        row = self.connection.execute("SELECT * FROM players WHERE player_id = ?", (player_id,)).fetchone()
        if row is None:
            raise KeyError(player_id)
        return dict(row)

    def players(self) -> list[dict]:
        return [dict(row) for row in self.connection.execute("SELECT * FROM players ORDER BY created_at")]

    def rename(self, player_id: str, username: str) -> None:
        with self.connection:
            self.connection.execute("UPDATE players SET username = ?, updated_at = ? WHERE player_id = ?", (username, utc_now(), player_id))

    def statistics(self, player_id: str) -> dict:
        row = self.connection.execute("SELECT * FROM player_statistics WHERE player_id = ?", (player_id,)).fetchone()
        return dict(row) if row else {}

    def set_experience(self, player_id: str, experience: int, level: int) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE players SET experience = ?, level = ?, updated_at = ? WHERE player_id = ?",
                (experience, level, utc_now(), player_id),
            )

    def apply_result(self, player_id: str, result: dict) -> dict:
        match_id = result["match_id"]
        existing = self.connection.execute("SELECT match_id FROM matches WHERE match_id = ?", (match_id,)).fetchone()
        if existing is not None:
            return {"xp": 0, "unlocked": [], "duplicate": True}
        if result["mode"] in ("practice", "tutorial"):
            return {"xp": 0, "unlocked": [], "duplicate": False}
        local = next(item for item in result["participants"] if item.get("player_id") == player_id)
        xp = int(result.get("xp", 0))
        now = utc_now()
        unlocked: list[str] = []
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO matches (match_id, game_mode, map_id, ai_difficulty, started_at, completed_at, duration_seconds, result, blue_score, red_score, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    match_id,
                    result["mode"],
                    result["map_id"],
                    result.get("difficulty", "normal"),
                    result.get("started_at", now),
                    now,
                    float(result.get("duration", 0)),
                    result["outcome"],
                    int(result.get("blue", 0)),
                    int(result.get("red", 0)),
                    result.get("status", "completed"),
                ),
            )
            for item in result["participants"]:
                self.connection.execute(
                    """
                    INSERT INTO match_participants (
                        participant_id, match_id, player_id, display_name, character_id, team, is_ai, score,
                        eliminations, deaths, assists, core_captures, core_deliveries, damage_dealt, damage_received, experience_earned
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        match_id,
                        item.get("player_id"),
                        item["name"],
                        item["character_id"],
                        int(item["team"]),
                        1 if item.get("is_ai") else 0,
                        int(item["score"]),
                        int(item["eliminations"]),
                        int(item["deaths"]),
                        int(item["assists"]),
                        int(item["core_captures"]),
                        int(item["core_deliveries"]),
                        float(item["damage_dealt"]),
                        float(item["damage_received"]),
                        xp if item.get("player_id") == player_id else 0,
                    ),
                )
            if result.get("status", "completed") == "completed" and result["outcome"] != "aborted":
                self._add_stats(player_id, local, result, xp)
                unlocked = self._achievements(player_id)
                self._leaderboard(player_id, local["name"])
        return {"xp": xp, "unlocked": unlocked, "duplicate": False}

    def _add_stats(self, player_id: str, local: dict, result: dict, xp: int) -> None:
        outcome = result["outcome"]
        wins = 1 if outcome == "victory" else 0
        losses = 1 if outcome == "defeat" else 0
        draws = 1 if outcome == "draw" else 0
        ai_wins = 1 if wins and not result.get("lan") and result["mode"] != "survival" else 0
        lan = 1 if result.get("lan") else 0
        wave = int(result.get("waves", 0))
        self.connection.execute(
            """
            UPDATE player_statistics SET
                matches_played = matches_played + 1,
                wins = wins + ?,
                losses = losses + ?,
                draws = draws + ?,
                eliminations = eliminations + ?,
                deaths = deaths + ?,
                assists = assists + ?,
                core_captures = core_captures + ?,
                core_deliveries = core_deliveries + ?,
                total_playtime = total_playtime + ?,
                total_damage_dealt = total_damage_dealt + ?,
                total_damage_received = total_damage_received + ?,
                ai_wins = ai_wins + ?,
                lan_matches = lan_matches + ?,
                best_survival_wave = MAX(best_survival_wave, ?),
                objectives_secured = objectives_secured + ?,
                shots_fired = shots_fired + ?,
                shots_hit = shots_hit + ?
            WHERE player_id = ?
            """,
            (
                wins,
                losses,
                draws,
                int(local["eliminations"]),
                int(local["deaths"]),
                int(local["assists"]),
                int(local["core_captures"]),
                int(local["core_deliveries"]),
                float(result.get("duration", 0)),
                float(local["damage_dealt"]),
                float(local["damage_received"]),
                ai_wins,
                lan,
                wave,
                int(local.get("objectives", 0)),
                int(local.get("shots", 0)),
                int(local.get("hits", 0)),
                player_id,
            ),
        )
        player = self.player(player_id)
        self.connection.execute(
            "UPDATE players SET experience = experience + ?, updated_at = ? WHERE player_id = ?",
            (xp, utc_now(), player_id),
        )
        del player

    def _achievements(self, player_id: str) -> list[str]:
        stats = self.statistics(player_id)
        unlocked_now: list[str] = []
        rows = self.connection.execute("SELECT * FROM achievements").fetchall()
        for row in rows:
            progress = self._progress(stats, row["achievement_id"], row["target_value"])
            existing = self.connection.execute(
                "SELECT unlocked_at FROM player_achievements WHERE player_id = ? AND achievement_id = ?",
                (player_id, row["achievement_id"]),
            ).fetchone()
            already = existing is not None and existing["unlocked_at"]
            unlocked_at = utc_now() if progress >= row["target_value"] else None
            if existing is None:
                self.connection.execute(
                    "INSERT INTO player_achievements (player_id, achievement_id, progress, unlocked_at) VALUES (?, ?, ?, ?)",
                    (player_id, row["achievement_id"], progress, unlocked_at),
                )
            else:
                self.connection.execute(
                    "UPDATE player_achievements SET progress = ?, unlocked_at = COALESCE(unlocked_at, ?) WHERE player_id = ? AND achievement_id = ?",
                    (progress, unlocked_at, player_id, row["achievement_id"]),
                )
            if unlocked_at and not already:
                unlocked_now.append(row["title"])
                if row["achievement_id"] == "first_victory":
                    self.connection.execute(
                        "INSERT OR IGNORE INTO cosmetic_unlocks (player_id, cosmetic_id, unlocked_at) VALUES (?, 'skin_protocol', ?)",
                        (player_id, utc_now()),
                    )
        return unlocked_now

    def _progress(self, stats: dict, achievement_id: str, target: int) -> int:
        if achievement_id in ("ultimate", "ultimate_breaker"):
            return target if stats.get("wins", 0) >= 10 and stats.get("core_deliveries", 0) >= 25 else 0
        mapping = {
            "first_victory": "wins",
            "first_core": "core_captures",
            "first_blood": "eliminations",
            "core_collector": "core_deliveries",
            "arena_champion": "wins",
            "tactical_defender": "objectives_secured",
            "team_player": "assists",
            "survival_specialist": "best_survival_wave",
            "ai_challenger": "ai_wins",
            "lan_warrior": "lan_matches",
        }
        return int(stats.get(mapping.get(achievement_id, ""), 0))

    def _leaderboard(self, player_id: str, name: str) -> None:
        stats = self.statistics(player_id)
        categories = {
            "wins": stats["wins"],
            "eliminations": stats["eliminations"],
            "core_deliveries": stats["core_deliveries"],
            "survival": stats["best_survival_wave"],
        }
        now = utc_now()
        for category, value in categories.items():
            self.connection.execute("DELETE FROM leaderboard_records WHERE player_id = ? AND category = ?", (player_id, category))
            self.connection.execute(
                "INSERT INTO leaderboard_records (record_id, player_id, display_name, category, value, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), player_id, name, category, value, now),
            )

    def history(self, limit: int = 20) -> list[dict]:
        rows = self.connection.execute("SELECT * FROM matches ORDER BY completed_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def participants(self, match_id: str) -> list[dict]:
        rows = self.connection.execute("SELECT * FROM match_participants WHERE match_id = ?", (match_id,)).fetchall()
        return [dict(row) for row in rows]

    def achievement_rows(self, player_id: str) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT a.achievement_id, a.title, a.description, a.target_value,
                   COALESCE(p.progress, 0) AS progress, p.unlocked_at
            FROM achievements a
            LEFT JOIN player_achievements p ON p.achievement_id = a.achievement_id AND p.player_id = ?
            ORDER BY a.title
            """,
            (player_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def leaderboard(self, category: str, limit: int = 10) -> list[dict]:
        rows = self.connection.execute(
            "SELECT display_name, value FROM leaderboard_records WHERE category = ? ORDER BY value DESC LIMIT ?",
            (category, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def has_cosmetic(self, player_id: str, cosmetic_id: str) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM cosmetic_unlocks WHERE player_id = ? AND cosmetic_id = ?",
            (player_id, cosmetic_id),
        ).fetchone()
        return row is not None
