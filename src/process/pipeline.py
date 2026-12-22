"""Phase 2 orchestrator: pending target → FFmpeg → validated processed file."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..config import Config
from ..db import connect
from ..scheduler.state import transition
from .ffmpeg import FFmpegError, probe_video, run_ffmpeg
from .overlay import build_ass_ticker, escape_path_for_filter
from .profiles import resolve_profile

log = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

# Config names the encoder; ffprobe reports the codec it produces.
ENCODER_CODEC = {"libx264": "h264", "libx265": "hevc"}


@dataclass
class ProcessResult:
    target_id: int
    ok: bool
    processed_path: str | None = None
    error: str | None = None


def _parse_res(s: str) -> tuple[int, int]:
    w, h = s.lower().split("x")
    return int(w), int(h)


def _format_ticker(template: str, target_id: int) -> str:
    if not template:
        return ""
    try:
        return template.format(
            title="",
            date=date.today().isoformat(),
            asset_id=target_id,
            caption="",
            tags="",
        )
    except (KeyError, IndexError, ValueError):
        # Unknown placeholder → pass through unchanged, don't crash the pipeline
        return template


def process_target(cfg: Config, target_id: int, source_path: str, platform: str) -> ProcessResult:
    prof = resolve_profile(cfg, platform)
    src = Path(source_path)
    if not src.exists():
        return ProcessResult(target_id, False, error=f"source not found: {src}")

    out_dir = cfg.assets_processed_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{target_id}_{platform}.mp4"

    w, h = _parse_res(prof.resolution)
    logo = cfg.overlays.get("logo", {})
    logo_path = logo.get("path")

    ticker_text = _format_ticker(cfg.captions.get("ticker", {}).get("default", ""), target_id)

    if platform == "tiktok":   # D12: TikTok forbids logos and promotional text added by apps
        logo_path, ticker_text = None, ""

    is_image = src.suffix.lower() in IMAGE_EXTS
    if is_image:
        dur = 8.0
        # Without the first two flags FFmpeg re-reads a broken picture until the timeout.
        inputs = ["-xerror", "-fflags", "+noparse+nofillin",
                  "-loop", "1", "-t", f"{dur}", "-i", str(src)]
    else:
        inputs = ["-i", str(src)]
        try:
            info = probe_video(src)
            dur = info["duration"]
        except FFmpegError as e:
            return ProcessResult(target_id, False, error=f"probe source failed: {e}")

    filters: list[str] = []
    chain: list[str] = []

    base = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1[v0]"
    chain.append(base)
    last = "[v0]"

    if logo_path and Path(logo_path).exists():
        inputs += ["-i", str(logo_path)]
        lw = int(logo.get("scale_width", 120))
        filters.append(f"[1:v]scale={lw}:-1[logo]")
        chain.append(f"{last}[logo]overlay=W-w-20:20[v1]")
        last = "[v1]"

    if ticker_text:
        ass_path = out_dir / f"{target_id}_{platform}.ass"
        build_ass_ticker(
            ticker_text, ass_path, dur,
            video_width=w, video_height=h,
        )
        font_path = cfg.overlays.get("font_path")
        fontsdir = f":fontsdir='{escape_path_for_filter(Path(font_path).parent)}'" if font_path else ""
        chain.append(f"{last}subtitles='{escape_path_for_filter(ass_path)}'{fontsdir}[v2]")
        last = "[v2]"

    chain.append(f"{last}format={prof.pixel_format}[vout]")
    graph = ";".join(filters + chain)

    args = [
        *inputs,
        "-filter_complex", graph,
        "-map", "[vout]",
        "-map", "0:a?",
        "-c:v", prof.video_codec,
        "-pix_fmt", prof.pixel_format,
        "-c:a", "aac",
        "-b:a", "128k",
        "-r", str(prof.fps),
        str(out),
    ]

    try:
        run_ffmpeg(args)
    except FFmpegError as e:
        return ProcessResult(target_id, False, error=str(e))

    try:
        info = probe_video(out)
    except FFmpegError as e:
        return ProcessResult(target_id, False, error=f"probe output failed: {e}")

    violations = []
    if (info["width"], info["height"]) != (w, h):
        violations.append(f"resolution {info['width']}x{info['height']} != {w}x{h}")
    if info["duration"] < prof.min_duration_sec:
        violations.append(f"duration {info['duration']:.2f}s < min {prof.min_duration_sec}")
    if info["duration"] > prof.max_duration_sec:
        violations.append(f"duration {info['duration']:.2f}s > max {prof.max_duration_sec}")
    if info["size_bytes"] > prof.max_size_mb * 1024 * 1024:
        violations.append(f"size {info['size_bytes']} > {prof.max_size_mb}MB")
    codec = ENCODER_CODEC.get(prof.video_codec, prof.video_codec)
    if info["codec"] != codec:
        violations.append(f"codec {info['codec']} != {codec}")

    if violations:
        return ProcessResult(target_id, False, error="; ".join(violations))

    return ProcessResult(target_id, True, processed_path=str(out))


def process_pending(cfg: Config) -> tuple[int, int]:
    conn = connect(cfg.db_path)
    ok = fail = 0
    try:
        rows = conn.execute(
            "SELECT t.id AS tid, t.platform, a.source_path "
            "FROM targets t JOIN assets a ON a.id = t.asset_id "
            "WHERE t.status = 'pending' AND a.status = 'ingested'"
        ).fetchall()

        for r in rows:
            res = process_target(cfg, r["tid"], r["source_path"], r["platform"])
            if res.ok:
                transition(conn, r["tid"], "processed", processed_path=res.processed_path)
                ok += 1
            else:
                transition(conn, r["tid"], "dead", error=res.error)
                log.error("target %s failed: %s", r["tid"], res.error)
                fail += 1
    finally:
        conn.close()
    return ok, fail
