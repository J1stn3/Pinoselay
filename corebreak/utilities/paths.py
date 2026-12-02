"""Filesystem locations for bundled resources and writable user data."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from corebreak.constants import APP_ID


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Read-only resources. A packaged exe unpacks these for the session."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def user_data_root() -> Path:
    """Writable save location. Never the PyInstaller extraction directory."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    root = Path(base) / APP_ID
    for legacy_name in ("TANKI DI GERA", "COREBREAK"):
        legacy = Path(base) / legacy_name
        if legacy.exists() and not root.exists():
            try:
                legacy.rename(root)
            except OSError:
                pass
            break
    for name in ("data", "settings", "profiles", "backups", "logs", "exports"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for old_name in ("tanki.db", "corebreak.db"):
        _rename_legacy(root / "data" / old_name, root / "data" / "pinoselay.db")
    for old_name in ("tanki.log", "corebreak.log"):
        _rename_legacy(root / "logs" / old_name, root / "logs" / "pinoselay.log")
    return root


def _rename_legacy(old: Path, new: Path) -> None:
    if old.exists() and not new.exists():
        try:
            old.rename(new)
        except OSError:
            pass


def config_dir() -> Path:
    return bundle_root() / "config"


def asset_dir() -> Path:
    return bundle_root() / "assets"
