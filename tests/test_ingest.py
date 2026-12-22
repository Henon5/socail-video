"""Phase 1 test matrix — the gate. All assertions must pass before Phase 2."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from src.config import ConfigError, load_config
from src.db import connect, init_schema
from src.ingest.hasher import sha256_file
from src.ingest.watcher import ingest

PLATFORMS = ("facebook", "tiktok")


@pytest.fixture
def env(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    db = tmp_path / "test.db"
    return raw, db


def _count(db: Path, table: str) -> int:
    conn = connect(db)
    try:
        init_schema(conn)
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


# ---- T1 ----
def test_T1_empty_raw(env):
    raw, db = env
    s = ingest(raw, db, PLATFORMS)
    assert (s.new, s.duplicates, s.skipped) == (0, 0, 0)
    assert _count(db, "assets") == 0
    assert _count(db, "targets") == 0


# ---- T2 ----
def test_T2_populated(env):
    raw, db = env
    (raw / "a.jpg").write_bytes(b"img-a")
    (raw / "b.png").write_bytes(b"img-b")
    (raw / "c.webp").write_bytes(b"img-c")
    (raw / "d.mp4").write_bytes(b"vid-d")
    (raw / "e.mov").write_bytes(b"vid-e")

    s = ingest(raw, db, PLATFORMS)
    assert s.new == 5
    assert s.duplicates == 0
    assert s.skipped == 0
    assert _count(db, "assets") == 5
    assert _count(db, "targets") == 10

    conn = connect(db)
    rows = {r["source_path"]: r["type"] for r in conn.execute(
        "SELECT source_path, type FROM assets"
    )}
    conn.close()
    assert rows[str((raw / "a.jpg").resolve())] == "image"
    assert rows[str((raw / "c.webp").resolve())] == "image"
    assert rows[str((raw / "d.mp4").resolve())] == "video"
    assert rows[str((raw / "e.mov").resolve())] == "video"


# ---- T3 ----
def test_T3_idempotent_rerun(env):
    raw, db = env
    (raw / "a.jpg").write_bytes(b"one")
    (raw / "b.png").write_bytes(b"two")
    (raw / "d.mp4").write_bytes(b"three")

    ingest(raw, db, PLATFORMS)
    s = ingest(raw, db, PLATFORMS)
    assert s.new == 0
    assert s.duplicates == 3
    assert _count(db, "assets") == 3
    assert _count(db, "targets") == 6


# ---- T4 ----
def test_T4_hash_dedup_not_filename(env):
    raw, db = env
    (raw / "a.jpg").write_bytes(b"same-bytes")
    ingest(raw, db, PLATFORMS)

    shutil.copy(raw / "a.jpg", raw / "a_copy.jpg")
    s = ingest(raw, db, PLATFORMS)
    assert _count(db, "assets") == 1
    assert s.new == 0
    # Both files hash to the same value on the second scan → 2 duplicates
    assert s.duplicates == 2


# ---- T5 ----
def test_T5_unsupported_skipped(env):
    raw, db = env
    (raw / "a.jpg").write_bytes(b"one")
    (raw / "notes.txt").write_text("ignore me")
    s = ingest(raw, db, PLATFORMS)
    assert s.new == 1
    assert s.skipped == 1
    assert _count(db, "assets") == 1


# ---- T6 ----
def test_T6_corrupt_mp4_ingested(env):
    raw, db = env
    # Truncated / invalid bytes — sha256 succeeds, DB accepts as video.
    (raw / "corrupt.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00")
    s = ingest(raw, db, PLATFORMS)
    assert s.new == 1
    assert s.skipped == 0
    assert _count(db, "assets") == 1


# ---- T7 ----
def test_T7_delete_keeps_row(env):
    raw, db = env
    f = raw / "a.jpg"
    f.write_bytes(b"one")
    ingest(raw, db, PLATFORMS)
    assert _count(db, "assets") == 1
    f.unlink()
    s = ingest(raw, db, PLATFORMS)
    assert s.new == 0
    assert _count(db, "assets") == 1   # row persists


# ---- T8 ----
def test_T8_wal_mode(env):
    _, db = env   # file-backed (not :memory:) — WAL requires a real file
    conn = connect(db)
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    finally:
        conn.close()
    assert mode.lower() == "wal"


# ---- T9 ----
def test_T9_yaml_parse_and_loud_failure(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t9.db"))
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "profiles.yaml").write_text(yaml.dump({"overlays": {}}))
    (cfg_dir / "captions.yaml").write_text(yaml.dump({}))

    # Valid → loads
    cfg = load_config(env_path=tmp_path / ".env", config_dir=cfg_dir)
    assert isinstance(cfg.profiles, dict)

    # Malformed → loud failure
    (cfg_dir / "profiles.yaml").write_text("::: not: [valid: yaml")
    with pytest.raises(ConfigError):
        load_config(env_path=tmp_path / ".env", config_dir=cfg_dir)


# ---- T10 ----
def test_T10_relative_paths_cwd_independent(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t10.db"))
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "profiles.yaml").write_text(yaml.dump({
        "overlays": {
            "font_path": "fonts/Inter.ttf",
            "logo": {"path": "logo.png"},
        }
    }))
    (cfg_dir / "captions.yaml").write_text(yaml.dump({}))
    (cfg_dir / "fonts").mkdir()
    (cfg_dir / "fonts" / "Inter.ttf").write_bytes(b"fake")
    (cfg_dir / "logo.png").write_bytes(b"fake")

    # Change CWD somewhere unrelated — paths must still resolve deterministically.
    unrelated = tmp_path / "elsewhere"
    unrelated.mkdir()
    monkeypatch.chdir(unrelated)

    cfg = load_config(env_path=tmp_path / ".env", config_dir=cfg_dir)
    assert cfg.overlays["font_path"] == str((cfg_dir / "fonts" / "Inter.ttf").resolve())
    assert cfg.overlays["logo"]["path"] == str((cfg_dir / "logo.png").resolve())


# ---- idempotency_key format (belongs to T2/T3 but assert explicitly) ----
def test_idempotency_key_format(env):
    raw, db = env
    (raw / "a.jpg").write_bytes(b"one")
    ingest(raw, db, PLATFORMS)

    conn = connect(db)
    rows = list(conn.execute("SELECT platform, idempotency_key FROM targets"))
    conn.close()
    assert len(rows) == 2
    for r in rows:
        key = r["idempotency_key"]
        assert isinstance(key, str)
        assert len(key) == 64
        int(key, 16)  # must parse as hex
