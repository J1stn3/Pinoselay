"""Experience, levels, and match-result assembly."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from corebreak.database.manager import Database
from corebreak.utilities.paths import config_dir, user_data_root


def _rules() -> dict:
    return json.loads((config_dir() / "defaults" / "progression.json").read_text(encoding="utf-8"))


def level_progress(experience: int) -> tuple[int, int, int]:
    rules = _rules()
    remaining = max(0, experience)
    level = 1
    need = int(rules["level_base"])
    step = int(rules["level_step"])
    while remaining >= need and level < 100:
        remaining -= need
        level += 1
        need = int(rules["level_base"]) + (level - 1) * step
    return level, remaining, need


def experience_for(result: dict) -> int:
    if result["mode"] in ("practice", "tutorial") or result.get("status") == "aborted" or result["outcome"] == "aborted":
        return 0
    rules = _rules()
    local = result["local"]
    xp = int(rules["complete_match"])
    if result["outcome"] == "victory":
        xp += int(rules["win"])
    xp += int(local["core_deliveries"]) * int(rules["core_delivery"])
    xp += int(local["assists"]) * int(rules["assist"])
    xp += int(local["eliminations"]) * int(rules["elimination"])
    if result["mode"] in ("survival", "custom") and result["outcome"] == "survival":
        xp += int(result.get("waves", 0)) * int(rules["survival_wave"])
    return xp


def build_result(sim, local_slot: int, lan: bool) -> dict:
    local = sim.by_slot(local_slot)
    outcome = _outcome(sim, local)
    participants = []
    for fighter in sim.fighters:
        if fighter.is_dummy or str(fighter.player_key).startswith("wave-"):
            continue
        participants.append(
            {
                "slot": fighter.slot,
                "player_id": fighter.player_key if fighter.is_local else None,
                "name": fighter.name,
                "character_id": fighter.character_id,
                "team": fighter.team,
                "is_ai": fighter.is_ai,
                "score": fighter.score,
                "eliminations": fighter.eliminations,
                "deaths": fighter.deaths,
                "assists": fighter.assists,
                "core_captures": fighter.core_captures,
                "core_deliveries": fighter.core_deliveries,
                "damage_dealt": fighter.damage_dealt,
                "damage_received": fighter.damage_received,
                "objectives": fighter.objectives,
                "shots": fighter.shots,
                "hits": fighter.hits,
                "is_local": fighter.is_local,
            }
        )
    local_row = next(item for item in participants if item["is_local"])
    result = {
        "match_id": str(uuid.uuid4()),
        "mode": sim.config.mode,
        "map_id": sim.config.map_id,
        "difficulty": local.difficulty if local.is_ai else sim.config.slots[0].difficulty if sim.config.slots else "normal",
        "duration": sim.elapsed,
        "outcome": outcome,
        "result_kind": "" if sim.outcome is None else sim.outcome.get("kind", ""),
        "winner_team": None if sim.outcome is None else sim.outcome.get("team"),
        "winner_slot": None if sim.outcome is None else sim.outcome.get("slot"),
        "status": "completed" if outcome != "aborted" else "aborted",
        "blue": sim.team_scores.get(0, 0),
        "red": sim.team_scores.get(1, 0),
        "waves": sim.wave,
        "lan": lan,
        "team_scoring": sim.config.team_scoring,
        "participants": participants,
        "local": local_row,
        "started_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    # Difficulty for AI matches is stored on the opposing slot when present.
    for slot in sim.config.slots:
        if slot.is_ai:
            result["difficulty"] = slot.difficulty
            break
    result["xp"] = experience_for(result)
    return result


def public_result(result: dict) -> dict:
    """Copy a match result for other players without changing the host's copy."""
    public = dict(result)
    public["participants"] = []
    for item in result.get("participants", []):
        copy = dict(item)
        copy["is_local"] = False
        copy["player_id"] = None
        public["participants"].append(copy)
    local = result.get("local")
    if isinstance(local, dict):
        copied = dict(local)
        copied["is_local"] = False
        copied["player_id"] = None
        public["local"] = copied
    return public


def outcome_for(kind: str, winner_team, winner_slot, local_team, local_slot) -> str:
    if kind == "tutorial":
        return "tutorial"
    if kind == "draw":
        return "draw"
    if kind == "survival":
        return "survival"
    if kind == "coop_win":
        return "victory"
    if kind == "coop_loss":
        return "defeat"
    if kind == "team_win":
        return "victory" if local_team == winner_team else "defeat"
    if kind == "player_win":
        return "victory" if local_slot == winner_slot else "defeat"
    return "aborted"


def _outcome(sim, local) -> str:
    if sim.outcome is None:
        return "aborted"
    return outcome_for(
        str(sim.outcome.get("kind", "")),
        sim.outcome.get("team"),
        sim.outcome.get("slot"),
        None if local is None else local.team,
        None if local is None else local.slot,
    )


class ProfileService:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.path = user_data_root() / "profiles" / "profile_metadata.json"
        self.active_id = ""

    def load_active(self) -> dict | None:
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                self.active_id = str(payload.get("active_id", ""))
            except (OSError, json.JSONDecodeError):
                backup = self.path.with_suffix(".corrupt.json")
                self.path.replace(backup)
        if self.active_id:
            try:
                return self.snapshot(self.active_id)
            except KeyError:
                self.active_id = ""
        players = self.database.players()
        if not players:
            return None
        self.active_id = players[0]["player_id"]
        self._save_pointer()
        return self.snapshot(self.active_id)

    def create(self, username: str) -> dict:
        player = self.database.create_player(username)
        self.active_id = player["player_id"]
        self._save_pointer()
        return self.snapshot(self.active_id)

    def snapshot(self, player_id: str | None = None) -> dict:
        player_id = player_id or self.active_id
        player = self.database.player(player_id)
        level, into, need = level_progress(int(player["experience"]))
        if int(player["level"]) != level:
            self.database.set_experience(player_id, int(player["experience"]), level)
            player = self.database.player(player_id)
        stats = self.database.statistics(player_id)
        return {
            "player": player,
            "stats": stats,
            "level": level,
            "level_progress": into,
            "level_need": need,
            "skin": "protocol" if self.database.has_cosmetic(player_id, "skin_protocol") else "standard",
            "achievements": self.database.achievement_rows(player_id),
        }

    def record(self, result: dict) -> dict:
        if not self.active_id:
            return {"xp": 0, "unlocked": []}
        for item in result["participants"]:
            if item.get("is_local"):
                item["player_id"] = self.active_id
        summary = self.database.apply_result(self.active_id, result)
        if summary["xp"]:
            player = self.database.player(self.active_id)
            level, _into, _need = level_progress(int(player["experience"]))
            self.database.set_experience(self.active_id, int(player["experience"]), level)
        return summary

    def _save_pointer(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"active_id": self.active_id}), encoding="utf-8")
        temporary.replace(self.path)
