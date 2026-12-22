"""Monitor CLI: status, queue, failures, retry, logs.

Usage:
  python -m src.monitor.cli status
  python -m src.monitor.cli queue
  python -m src.monitor.cli failures
  python -m src.monitor.cli retry <job_id>
  python -m src.monitor.cli logs [N]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from ..config import load_config
from ..db import connect, init_schema


def _fmt(ts: str | None) -> str:
    if not ts:
        return "-"
    return ts[:19].replace("T", " ")


def cmd_status(cfg) -> int:
    conn = connect(cfg.db_path)
    rows = conn.execute(
        "SELECT t.id, t.platform, t.status, t.platform_post_id, t.updated_at, "
        "       a.source_path "
        "FROM targets t JOIN assets a ON a.id = t.asset_id "
        "ORDER BY t.id"
    ).fetchall()
    conn.close()
    if not rows:
        print("no targets")
        return 0
    print(f"{'id':>4} {'platform':<10} {'status':<18} {'post_id':<16} {'updated':<19}  src")
    for r in rows:
        print(f"{r['id']:>4} {r['platform']:<10} {r['status']:<18} "
              f"{(r['platform_post_id'] or '-'):<16} {_fmt(r['updated_at']):<19}  "
              f"{Path(r['source_path']).name}")
    return 0


def cmd_queue(cfg) -> int:
    conn = connect(cfg.db_path)
    rows = conn.execute(
        "SELECT j.id, j.target_id, j.status, j.run_at, j.attempts, j.last_error "
        "FROM jobs j WHERE j.status IN ('queued','running') ORDER BY j.run_at"
    ).fetchall()
    conn.close()
    if not rows:
        print("queue empty")
        return 0
    print(f"{'job':>4} {'tgt':>4} {'status':<10} {'run_at':<20} {'att':>3}  last_error")
    for r in rows:
        print(f"{r['id']:>4} {r['target_id']:>4} {r['status']:<10} "
              f"{_fmt(r['run_at']):<20} {r['attempts']:>3}  {r['last_error'] or '-'}")
    return 0


def cmd_failures(cfg) -> int:
    conn = connect(cfg.db_path)
    rows = conn.execute(
        "SELECT t.id, t.platform, t.status, t.updated_at, j.id AS jid, j.last_error, j.attempts "
        "FROM targets t LEFT JOIN jobs j ON j.target_id = t.id "
        "WHERE t.status = 'dead' ORDER BY t.id"
    ).fetchall()
    conn.close()
    if not rows:
        print("no dead targets")
        return 0
    print(f"{'job':>4} {'tgt':>4} {'platform':<10} {'att':>3}  error")
    for r in rows:
        print(f"{r['jid'] or '-':>4} {r['id']:>4} {r['platform']:<10} {r['attempts'] or 0:>3}  "
              f"{(r['last_error'] or '-')[:100]}")
    return 0


def cmd_retry(cfg, job_id: int) -> int:
    conn = connect(cfg.db_path)
    row = conn.execute(
        "SELECT j.id, j.target_id, j.status, t.status AS t_status "
        "FROM jobs j JOIN targets t ON t.id = j.target_id WHERE j.id = ?",
        (job_id,),
    ).fetchone()
    if row is None:
        print(f"job {job_id} not found", file=sys.stderr)
        conn.close()
        return 1
    if row["status"] != "dead":
        print(f"job {job_id} is status={row['status']}; only dead can be retried")
        conn.close()
        return 1
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with conn:
        conn.execute(
            "UPDATE jobs SET status='queued', attempts=0, run_at=?, "
            "last_error=NULL, last_error_class=NULL, updated_at=CURRENT_TIMESTAMP "
            "WHERE id=?",
            (now, job_id),
        )
        conn.execute(
            "UPDATE targets SET status='queued', updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (row["target_id"],),
        )
    conn.close()
    print(f"job {job_id} re-queued")
    return 0


def cmd_logs(cfg, n: int) -> int:
    logs_dir = Path(cfg.db_path).parent / "logs"
    files = sorted(logs_dir.glob("*.log")) if logs_dir.exists() else []
    if not files:
        print("no log files")
        return 0
    lines = files[-1].read_text(encoding="utf-8").splitlines()[-n:]
    print("\n".join(lines))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Media broadcast monitor")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("queue")
    sub.add_parser("failures")
    p_retry = sub.add_parser("retry")
    p_retry.add_argument("job_id", type=int)
    p_logs = sub.add_parser("logs")
    p_logs.add_argument("n", type=int, nargs="?", default=50)

    args = parser.parse_args(argv)
    try:
        cfg = load_config()
    except Exception as e:
        print(f"config error: {e}", file=sys.stderr)
        return 1

    conn = connect(cfg.db_path)
    init_schema(conn)   # so every command works before the first run
    conn.close()

    handlers = {
        "status": lambda: cmd_status(cfg),
        "queue": lambda: cmd_queue(cfg),
        "failures": lambda: cmd_failures(cfg),
        "retry": lambda: cmd_retry(cfg, args.job_id),
        "logs": lambda: cmd_logs(cfg, args.n),
    }
    return handlers[args.cmd]()


if __name__ == "__main__":
    sys.exit(main())
