"""Single entry point. Modes:
  --once         ingest → process → schedule → run due once → exit
  --process      ingest + process only
  --publish      process any pending, then run due jobs (skips ingest if nothing new)
  --daemon       loop forever (ingest+process+publish every POLL_SECONDS)
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.config import ConfigError, load_config
from src.ingest.watcher import ingest
from src.process.pipeline import process_pending
from src.publish.factory import build_publishers
from src.scheduler.queue import run_due_jobs, schedule_pending

PLATFORMS = ("facebook", "tiktok")


def _setup_logging(logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    handlers = [
        logging.StreamHandler(sys.stderr),
        logging.handlers.RotatingFileHandler(
            logs_dir / "pipeline.log", maxBytes=10_000_000, backupCount=5, encoding="utf-8",
        ),
    ]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def one_pass(cfg, publishers) -> None:
    s = ingest(cfg.assets_raw_dir, cfg.db_path, PLATFORMS)
    print(s)
    ok, fail = process_pending(cfg)
    print(f"Processed {ok} ok, {fail} failed")
    scheduled = schedule_pending(cfg)
    print(f"Scheduled {scheduled} new job(s)")
    published, pub_failed = run_due_jobs(cfg, publishers)
    print(f"Published {published}, failed {pub_failed}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Media broadcast pipeline")
    parser.add_argument("--once", action="store_true", help="Full pass, exit")
    parser.add_argument("--process", action="store_true", help="Ingest + process only")
    parser.add_argument("--publish", action="store_true", help="Process + publish due")
    parser.add_argument("--daemon", action="store_true", help="Run in a loop")
    args = parser.parse_args(argv)

    if not any([args.once, args.process, args.publish, args.daemon]):
        print("Specify one of --once / --process / --publish / --daemon", file=sys.stderr)
        return 2

    try:
        cfg = load_config()
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    _setup_logging(Path(cfg.db_path).parent / "logs")

    if args.process and not (args.once or args.publish or args.daemon):
        s = ingest(cfg.assets_raw_dir, cfg.db_path, PLATFORMS)
        print(s)
        ok, fail = process_pending(cfg)
        print(f"Processed {ok} ok, {fail} failed")
        return 0

    publishers = build_publishers(cfg)

    if args.daemon:
        poll = int(os.getenv("POLL_SECONDS", "60"))
        log = logging.getLogger("run_pipeline")
        log.info("daemon start, poll=%ss", poll)
        while True:
            try:
                one_pass(cfg, publishers)
            except Exception:
                log.exception("pass failed; continuing after backoff")
            time.sleep(poll)

    one_pass(cfg, publishers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
