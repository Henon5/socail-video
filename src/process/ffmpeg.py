"""Thin FFmpeg subprocess wrapper. Args always a list — never shell strings."""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

from ..paths import ffmpeg_exe, ffprobe_exe

log = logging.getLogger(__name__)


class FFmpegError(RuntimeError):
    pass


def run_ffmpeg(args: list[str], timeout: int = 600) -> None:
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args]
    log.info("ffmpeg %s", " ".join(args))
    try:
        proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except FileNotFoundError as e:
        raise FFmpegError("ffmpeg not found (bundle missing, not on PATH)") from e
    except subprocess.TimeoutExpired as e:
        raise FFmpegError(f"ffmpeg timed out after {timeout}s") from e
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg failed (rc={proc.returncode}): {proc.stderr[-2000:]}")


def run_ffprobe_json(path: str | Path, timeout: int = 60) -> dict:
    cmd = [ffprobe_exe(), "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except FileNotFoundError as e:
        raise FFmpegError("ffprobe not found") from e
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe failed: {proc.stderr[-1000:]}")
    return json.loads(proc.stdout)


def probe_video(path: str | Path) -> dict:
    data = run_ffprobe_json(path)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if v is None:
        raise FFmpegError(f"no video stream in {path}")
    dur = float(data.get("format", {}).get("duration", 0) or 0)
    size = int(data.get("format", {}).get("size", 0) or 0)
    return {
        "width": int(v.get("width", 0)),
        "height": int(v.get("height", 0)),
        "duration": dur,
        "codec": str(v.get("codec_name", "")),
        "size_bytes": size,
    }
