"""Phase 2 gate. Requires ffmpeg+ffprobe on PATH."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from src.config import load_config
from src.db import connect, init_schema
from src.ingest.watcher import ingest
from src.process.ffmpeg import probe_video, run_ffprobe_json
from src.process.pipeline import process_pending
from src.process.profiles import resolve_profile

PLATFORMS = ("facebook", "tiktok")

# Valid 1x1 PNG
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63f8cfc0f01f00050001ff56c72f0d0000000049454e44ae426082")


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


pytestmark = pytest.mark.skipif(not _ffmpeg_available(), reason="ffmpeg/ffprobe not on PATH")


def _make_mp4(path: Path, color="red", dur=3):
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        f"color=c={color}:s=640x360:d={dur}", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", str(path),
    ], check=True, capture_output=True)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "profiles.yaml").write_text(yaml.dump({
        "defaults": {"video_codec": "libx264", "audio_codec": "aac",
                     "pixel_format": "yuv420p", "fps": 30},
        "platforms": {
            "facebook": {"reels": {"aspect": "9:16", "resolution": "540x960",
                                   "max_duration_sec": 90, "min_duration_sec": 3,
                                   "max_size_mb": 200}},
            "tiktok": {"video": {"aspect": "9:16", "resolution": "540x960",
                                 "max_duration_sec": 600, "min_duration_sec": 3,
                                 "max_size_mb": 200}},
        },
        "overlays": {"font_path": "fonts/Inter.ttf",
                     "logo": {"path": "logo.png", "scale_width": 80}},
    }))
    (cfg_dir / "captions.yaml").write_text(yaml.dump({
        "ticker": {"default": "TEST TICKER — {date}"},
    }))
    (cfg_dir / "fonts").mkdir()
    (cfg_dir / "fonts" / "Inter.ttf").write_bytes(b"fake")
    (cfg_dir / "logo.png").write_bytes(PNG_1X1)
    raw = tmp_path / "raw"; raw.mkdir()
    # setenv, not a .env file: load_dotenv would leak these paths into the next test
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("ASSETS_RAW_DIR", str(raw))
    monkeypatch.setenv("ASSETS_PROCESSED_DIR", str(tmp_path / "proc"))
    return load_config(env_path=tmp_path / ".env", config_dir=cfg_dir)


def test_process_video(cfg):
    _make_mp4(cfg.assets_raw_dir / "v.mp4")
    ingest(cfg.assets_raw_dir, cfg.db_path, PLATFORMS)
    ok, fail = process_pending(cfg)
    assert ok >= 2 and fail == 0
    conn = connect(cfg.db_path)
    rows = conn.execute("SELECT platform, processed_path, status FROM targets").fetchall()
    conn.close()
    for r in rows:
        assert r["status"] == "processed"
        assert Path(r["processed_path"]).exists()
        # exactly one picture, i.e. the overlays are on the stream people see
        streams = run_ffprobe_json(r["processed_path"])["streams"]
        assert [s["codec_type"] for s in streams] == ["video"]
        # D12: logo above and ticker below the clip on Facebook, plain black on TikTok
        frame = subprocess.run([
            "ffmpeg", "-v", "error", "-ss", "1", "-i", r["processed_path"],
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ], check=True, capture_output=True).stdout
        above, below = frame[:540 * 300], frame[-540 * 300:]
        assert [max(above) > 50, max(below) > 50] == [r["platform"] == "facebook"] * 2


def test_process_image_becomes_video(cfg):
    # 1x1 png → must become ~8s video (D11)
    (cfg.assets_raw_dir / "i.png").write_bytes(PNG_1X1)
    ingest(cfg.assets_raw_dir, cfg.db_path, PLATFORMS)
    ok, fail = process_pending(cfg)
    assert ok >= 2 and fail == 0
    conn = connect(cfg.db_path)
    p = conn.execute("SELECT processed_path FROM targets LIMIT 1").fetchone()[0]
    conn.close()
    info = probe_video(p)
    assert 7.0 <= info["duration"] <= 9.0


def test_profile_resolution(cfg):
    pf = resolve_profile(cfg, "facebook")
    assert pf.resolution == "540x960"
    assert pf.aspect == "9:16"
    pt = resolve_profile(cfg, "tiktok")
    assert pt.resolution == "540x960"
