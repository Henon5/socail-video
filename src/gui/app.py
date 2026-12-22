"""MediaBee desktop GUI (Tkinter). No external deps — works with PyInstaller out of the box."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .. import paths
from ..config import ConfigError, load_config
from ..db import connect, init_schema
from ..ingest.watcher import ingest
from ..process.pipeline import process_pending
from ..publish.factory import build_publishers
from ..run_pipeline import _setup_logging
from ..scheduler.queue import run_due_jobs, schedule_pending

PLATFORMS = ("facebook", "tiktok")


def _open_folder(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except OSError as e:
        messagebox.showerror("Cannot open folder", f"{p}\n\n{e}")


def _tail(path: Path, max_bytes: int = 16384) -> str:
    if not path.exists():
        return ""
    size = path.stat().st_size
    with path.open("rb") as f:
        if size > max_bytes:
            f.seek(-max_bytes, 2)
        return f.read().decode("utf-8", errors="replace")


class MediaBeeApp(tk.Tk):
    REFRESH_MS = 2000

    def __init__(self) -> None:
        super().__init__()
        self.title("MediaBee — Media Broadcast")
        self.geometry("1100x700")

        try:
            self.cfg = load_config()
        except ConfigError as e:
            messagebox.showerror("Config error", str(e))
            raise SystemExit(1)

        self.db_path = self.cfg.db_path
        conn = connect(self.db_path)
        init_schema(conn)   # the tabs read these tables before the first run
        conn.close()
        self.log_path = paths.LOGS_DIR / "pipeline.log"

        self.daemon_thread: threading.Thread | None = None
        self.daemon_stop = threading.Event()
        self.pass_lock = threading.Lock()   # two passes at once would write the same video files
        self.refresh_timer: str | None = None

        self._build_toolbar()
        self._build_tabs()
        self._build_statusbar()
        self._refresh()

    # ---------- layout ----------

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self)
        bar.pack(side=tk.TOP, fill=tk.X, padx=8, pady=8)

        ttk.Button(bar, text="Run Once", command=self._run_once).pack(side=tk.LEFT, padx=2)
        self.daemon_btn = ttk.Button(bar, text="Start Daemon", command=self._toggle_daemon)
        self.daemon_btn.pack(side=tk.LEFT, padx=2)

        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(bar, text="Open Assets", command=lambda: _open_folder(paths.ASSETS_RAW_DIR)).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar, text="Open Config", command=lambda: _open_folder(paths.CONFIG_DIR)).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar, text="Open Logs", command=lambda: _open_folder(paths.LOGS_DIR)).pack(side=tk.LEFT, padx=2)

        ttk.Button(bar, text="Refresh", command=self._refresh).pack(side=tk.RIGHT, padx=2)

    def _build_tabs(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        self.status_tree = self._make_tree("Status",
            ("id", "platform", "status", "post_id", "updated", "source"))
        self.queue_tree = self._make_tree("Queue",
            ("job", "target", "status", "run_at", "attempts", "error"))

        # Failures tab with a retry button
        fail_frame = ttk.Frame(self.notebook)
        self.notebook.add(fail_frame, text="Failures")
        self.failures_tree = ttk.Treeview(fail_frame,
            columns=("target", "platform", "attempts", "error"), show="headings")
        for c in ("target", "platform", "attempts", "error"):
            self.failures_tree.heading(c, text=c.title())
            self.failures_tree.column(c, width=100)
        self.failures_tree.column("error", width=500)
        self.failures_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(fail_frame, orient=tk.VERTICAL, command=self.failures_tree.yview)
        self.failures_tree.configure(yscroll=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        btn_row = ttk.Frame(fail_frame)
        btn_row.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Button(btn_row, text="Retry Selected", command=self._retry_selected).pack(side=tk.LEFT, padx=4, pady=4)

        # Logs tab
        log_frame = ttk.Frame(self.notebook)
        self.notebook.add(log_frame, text="Logs")
        self.log_text = tk.Text(log_frame, wrap="word", state="disabled")
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb2 = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscroll=sb2.set)
        sb2.pack(side=tk.RIGHT, fill=tk.Y)

    def _make_tree(self, title: str, columns: tuple[str, ...]) -> ttk.Treeview:
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text=title)
        tree = ttk.Treeview(frame, columns=columns, show="headings")
        for c in columns:
            tree.heading(c, text=c.title())
            width = 260 if c in ("source", "error") else 120
            tree.column(c, width=width)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscroll=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        return tree

    def _build_statusbar(self) -> None:
        self.status = ttk.Label(self, text="Ready", anchor="w", padding=4)
        self.status.pack(side=tk.BOTTOM, fill=tk.X)

    # ---------- actions ----------

    def _run_once(self) -> None:
        self.status.config(text="Running pass…")
        threading.Thread(target=self._run_once_bg, daemon=True).start()

    def _run_once_bg(self) -> None:
        try:
            self._one_pass()
            self.after(0, lambda: self.status.config(text="Pass complete"))
        except Exception as e:
            logging.exception("pass failed")
            self.after(0, lambda e=e: self.status.config(text=f"Error: {e}"))

    def _one_pass(self) -> None:
        publishers = build_publishers(self.cfg)
        with self.pass_lock:
            s = ingest(self.cfg.assets_raw_dir, self.cfg.db_path, PLATFORMS)
            ok, fail = process_pending(self.cfg)
            scheduled = schedule_pending(self.cfg)
            pub_ok, pub_fail = run_due_jobs(self.cfg, publishers)
        logging.getLogger("gui").info(
            "%s | processed %s ok %s fail | scheduled %s | published %s fail %s",
            s, ok, fail, scheduled, pub_ok, pub_fail,
        )

    def _toggle_daemon(self) -> None:
        if self.daemon_thread and self.daemon_thread.is_alive():
            self.daemon_stop.set()
            self.daemon_btn.config(text="Start Daemon")
            self.status.config(text="Daemon stopping…")
        else:
            self.daemon_stop.clear()
            self.daemon_thread = threading.Thread(target=self._daemon_loop, daemon=True)
            self.daemon_thread.start()
            self.daemon_btn.config(text="Stop Daemon")
            self.status.config(text="Daemon running")

    def _daemon_loop(self) -> None:
        poll = int(os.getenv("POLL_SECONDS", "60"))
        while not self.daemon_stop.is_set():
            try:
                self._one_pass()
            except Exception:
                logging.exception("daemon pass failed")
            self.daemon_stop.wait(poll)

    def _retry_selected(self) -> None:
        sel = self.failures_tree.selection()
        if not sel:
            messagebox.showinfo("Retry", "Select a row first.")
            return
        target_id = int(self.failures_tree.item(sel[0], "values")[0])
        conn = connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT id FROM jobs WHERE target_id=? AND status='dead'", (target_id,)
            ).fetchone()
            if row is None:
                messagebox.showerror("Retry", "No dead job found for that target.")
                return
            with conn:
                conn.execute(
                    "UPDATE jobs SET status='queued', attempts=0, run_at=CURRENT_TIMESTAMP, "
                    "last_error=NULL, last_error_class=NULL WHERE id=?",
                    (row["id"],),
                )
                conn.execute(
                    "UPDATE targets SET status='queued', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (target_id,),
                )
        finally:
            conn.close()
        self.status.config(text=f"Target {target_id} re-queued")
        self._refresh()

    # ---------- refresh ----------

    def _refresh(self) -> None:
        if self.refresh_timer:   # called by a button: don't start a second timer
            self.after_cancel(self.refresh_timer)
        try:
            self._refresh_status()
            self._refresh_queue()
            self._refresh_failures()
            self._refresh_logs()
        except Exception:
            logging.exception("refresh failed")
        self.refresh_timer = self.after(self.REFRESH_MS, self._refresh)

    def _refresh_status(self) -> None:
        conn = connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT t.id, t.platform, t.status, COALESCE(t.platform_post_id,'-'), "
                "       COALESCE(t.updated_at,''), a.source_path "
                "FROM targets t JOIN assets a ON a.id = t.asset_id "
                "ORDER BY t.id DESC LIMIT 200"
            ).fetchall()
        finally:
            conn.close()
        self.status_tree.delete(*self.status_tree.get_children())
        for r in rows:
            self.status_tree.insert("", "end",
                values=(r[0], r[1], r[2], r[3], str(r[4])[:19], Path(r[5]).name))

    def _refresh_queue(self) -> None:
        conn = connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT j.id, j.target_id, j.status, COALESCE(j.run_at,''), j.attempts, "
                "       COALESCE(j.last_error,'-') "
                "FROM jobs j WHERE j.status IN ('queued','running') ORDER BY j.run_at"
            ).fetchall()
        finally:
            conn.close()
        self.queue_tree.delete(*self.queue_tree.get_children())
        for r in rows:
            self.queue_tree.insert("", "end",
                values=(r[0], r[1], r[2], str(r[3])[:19], r[4], str(r[5])[:100]))

    def _refresh_failures(self) -> None:
        conn = connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT t.id, t.platform, COALESCE(j.attempts,0), COALESCE(j.last_error,'-') "
                "FROM targets t LEFT JOIN jobs j ON j.target_id = t.id "
                "WHERE t.status = 'dead' ORDER BY t.id DESC"
            ).fetchall()
        finally:
            conn.close()
        tree = self.failures_tree
        selected = {str(tree.item(i, "values")[0]) for i in tree.selection()}
        tree.delete(*tree.get_children())
        for r in rows:
            item = tree.insert("", "end",
                values=(r[0], r[1], r[2], str(r[3])[:200]))
            if str(r[0]) in selected:   # keep it selected for "Retry Selected"
                tree.selection_add(item)

    def _refresh_logs(self) -> None:
        content = _tail(self.log_path)
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.insert("1.0", content)
        self.log_text.see("end")
        self.log_text.config(state="disabled")


def main() -> int:
    _setup_logging(paths.LOGS_DIR)   # the Logs tab reads this file
    app = MediaBeeApp()
    app.mainloop()
    return 0
