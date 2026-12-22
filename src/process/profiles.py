"""Platform profile lookup + validation. Reads config/profiles.yaml."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import Config, ConfigError


@dataclass(frozen=True)
class VideoProfile:
    platform: str
    surface: str
    resolution: str        # "1080x1920"
    aspect: str            # "9:16"
    video_codec: str
    audio_codec: str
    pixel_format: str
    fps: int
    max_duration_sec: int
    min_duration_sec: int
    max_size_mb: int
    video_formats: tuple[str, ...]


def _get(d: dict, *keys, default=None):
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def resolve_profile(cfg: Config, platform: str) -> VideoProfile:
    """Pick the video profile for a platform (D11: always video)."""
    p = cfg.profiles.get("platforms", {}).get(platform)
    if not p:
        raise ConfigError(f"No profile for platform={platform!r}")
    if platform == "tiktok":
        node = p.get("video") or p
        surf = "video"
    else:  # facebook → prefer reels (9:16) since we always emit video
        node = p.get("reels") or p.get("feed") or p
        surf = "reels" if "reels" in p else "feed"
    defaults = cfg.profiles.get("defaults", {})
    return VideoProfile(
        platform=platform,
        surface=surf,
        resolution=str(node.get("resolution", "1080x1920")),
        aspect=str(node.get("aspect", "9:16")),
        video_codec=str(node.get("video_codec", defaults.get("video_codec", "libx264"))),
        audio_codec=str(node.get("audio_codec", defaults.get("audio_codec", "aac"))),
        pixel_format=str(node.get("pixel_format", defaults.get("pixel_format", "yuv420p"))),
        fps=int(node.get("fps", defaults.get("fps", 30))),
        max_duration_sec=int(node.get("max_duration_sec", 600)),
        min_duration_sec=int(node.get("min_duration_sec", 3)),
        max_size_mb=int(node.get("max_size_mb", 500)),
        video_formats=tuple(node.get("video_formats", ["mp4"])),
    )
