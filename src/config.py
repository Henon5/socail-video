"""Config loader. Uses paths.py for all defaults; env_path/config_dir overrides preserved for tests."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from . import paths
from .paths import ensure_app_data


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    db_path: Path
    assets_raw_dir: Path
    assets_processed_dir: Path
    config_dir: Path
    profiles: dict[str, Any]
    captions: dict[str, Any]
    overlays: dict[str, Any]


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"Failed to parse {path}: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must be a mapping, got {type(data).__name__}")
    return data


def _resolve_against(base: Path, value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else (base / p).resolve()


def _resolve_env_path(env_key: str, default: Path) -> Path:
    value = os.getenv(env_key)
    if value is None:
        return default.resolve()
    p = Path(value)
    return p if p.is_absolute() else p.resolve()


def _resolve_overlays(overlays: dict[str, Any] | None, config_dir: Path) -> dict[str, Any]:
    if not isinstance(overlays, dict):
        return {}
    resolved = dict(overlays)
    if isinstance(resolved.get("font_path"), str):
        resolved["font_path"] = str(_resolve_against(config_dir, resolved["font_path"]))
    if isinstance(resolved.get("logo"), dict):
        logo = dict(resolved["logo"])
        if isinstance(logo.get("path"), str):
            logo["path"] = str(_resolve_against(config_dir, logo["path"]))
        resolved["logo"] = logo
    return resolved


def load_config(
    env_path: str | Path | None = None,
    config_dir: str | Path | None = None,
) -> Config:
    ensure_app_data()

    env_path_f = Path(env_path) if env_path is not None else paths.ENV_PATH
    config_dir_f = (
        Path(config_dir).resolve() if config_dir is not None else paths.CONFIG_DIR
    )

    load_dotenv(env_path_f)

    profiles = _load_yaml(config_dir_f / "profiles.yaml")
    captions = _load_yaml(config_dir_f / "captions.yaml")
    overlays = _resolve_overlays(profiles.get("overlays"), config_dir_f)

    return Config(
        db_path=_resolve_env_path("DB_PATH", paths.DB_PATH),
        assets_raw_dir=_resolve_env_path("ASSETS_RAW_DIR", paths.ASSETS_RAW_DIR),
        assets_processed_dir=_resolve_env_path("ASSETS_PROCESSED_DIR", paths.ASSETS_PROCESSED_DIR),
        config_dir=config_dir_f,
        profiles=profiles,
        captions=captions,
        overlays=overlays,
    )
