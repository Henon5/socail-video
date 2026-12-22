"""Frozen-aware path resolution. Single source of truth for all path lookups."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)


def _compute() -> tuple[Path, Path]:
    if FROZEN:
        bundle = Path(sys._MEIPASS)  # where PyInstaller put bundled data
        if sys.platform == "win32":
            app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "mediabee"
        elif sys.platform == "darwin":
            app_data = Path.home() / "Library/Application Support/mediabee"
        else:
            app_data = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "mediabee"
    else:
        bundle = Path(__file__).resolve().parent.parent
        app_data = bundle
    return bundle, app_data


BUNDLE_DIR, APP_DATA_DIR = _compute()

CONFIG_DIR = APP_DATA_DIR / "config"
ENV_PATH = APP_DATA_DIR / ".env"
ASSETS_RAW_DIR = APP_DATA_DIR / "assets" / "raw"
ASSETS_PROCESSED_DIR = APP_DATA_DIR / "assets" / "processed"
LOGS_DIR = APP_DATA_DIR / "logs"
DB_PATH = APP_DATA_DIR / "mediabee.db"

FFMPEG_DIR = BUNDLE_DIR / "vendor" / "ffmpeg"
_FFMPEG_NAME = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
_FFPROBE_NAME = "ffprobe.exe" if sys.platform == "win32" else "ffprobe"
FFMPEG_BIN = FFMPEG_DIR / _FFMPEG_NAME
FFPROBE_BIN = FFMPEG_DIR / _FFPROBE_NAME


def ensure_app_data() -> None:
    """Create writable dirs and seed config from the bundle on first run. No-op in dev."""
    if not FROZEN:
        return

    for d in (CONFIG_DIR, CONFIG_DIR / "fonts", ASSETS_RAW_DIR, ASSETS_PROCESSED_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)

    bundle_config = BUNDLE_DIR / "config"
    if bundle_config.exists():
        for src in bundle_config.rglob("*"):
            if src.is_file():
                dst = APP_DATA_DIR / "config" / src.relative_to(bundle_config)
                if not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)

    if not ENV_PATH.exists():
        ENV_PATH.write_text(
            "# MediaBee configuration\n"
            "# Set PUBLISH_DRY_RUN=false only after docs/API_CONSTRAINTS.md is filled in.\n"
            "PUBLISH_DRY_RUN=true\n"
            "TIKTOK_MODE=draft\n"
            "POLL_SECONDS=60\n"
            "# FB_PAGE_ID=\n"
            "# FB_PAGE_TOKEN=\n"
            "# TIKTOK_ACCESS_TOKEN=\n",
            encoding="utf-8",
        )


def ffmpeg_exe() -> str:
    """Path to bundled ffmpeg. Falls back to PATH."""
    if FFMPEG_BIN.exists():
        return str(FFMPEG_BIN)
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_exe() -> str:
    if FFPROBE_BIN.exists():
        return str(FFPROBE_BIN)
    return shutil.which("ffprobe") or "ffprobe"
