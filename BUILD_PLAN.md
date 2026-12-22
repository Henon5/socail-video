# BUILD_PLAN.md — Cross-Platform Media Broadcasting System

> Self-hosted, zero-cost pipeline: ingest → overlay/process (FFmpeg) → schedule → publish to Facebook Page + TikTok → monitor.
> **How to use:** work top-to-bottom. A phase is DONE only when its **Gate** is green. Tick boxes as you go; never start the next phase with an open Gate.
> **Ownership:** DeepSeek = architecture (this doc + `ARCHITECTURE.md`). Qwen Coder = implementation, **one phase per handoff**.

---

## 0. Open Decisions (resolve BEFORE sending the DeepSeek prompt)

| # | Question | Options | Impact | Decision |
|---|----------|---------|--------|----------|
| D1 | Facebook target | **Page** (required — Graph API cannot post to a personal profile) | Auth flow, token type | ☐ |
| D2 | TikTok posting mode | **Direct Post** (public, needs app audit) vs **Upload/Draft** (safer, no audit, human publishes) | Phase 3 feasibility + timeline | ☐ |
| D3 | TikTok app status | Registered? Audited? Test users set? | **Longest lead time — start in Phase 0** | ☐ |
| D4 | Scheduler | APScheduler + SQLite (single PC) vs Celery + Redis (multi-worker) | Phase 4 complexity | ☐ |
| D5 | Still images on TikTok | Convert to 5–10s video (safe fallback) vs Photo Mode API (verify support) | Phase 2 pipeline | ☐ |
| D6 | Text after API research | Static ticks only, or scrolling? Use drawtext or ASS subtitle file | Phase 2 robustness | ☐ |

> ⚠️ **D2/D3 are the critical path.** TikTok Content Posting API requires app registration + review before public Direct Posts. Until audited, clients are typically restricted to private (`SELF_ONLY`) posts and/or target users. Plan Phase 3 to ship Draft/private first, then flip to Direct Post post-audit.

---

## Phase 0 — Pre-Flight & Environment

**Build**
- [ ] Confirm D1–D6 above; record in `docs/DECISION_LOG.md`
- [ ] Start TikTok developer app registration + audit request (**do this first, it blocks Phase 3**)
- [ ] Confirm admin access to target Facebook Page; create test Page if needed
- [ ] Install: Python ≥ 3.10, FFmpeg (static build w/ libx264), Git, VS Code + Cline
- [ ] Create repo tree:
  ```
  /assets/{raw,processed}
  /config
  /src/{ingest,process,publish,scheduler,monitor}
  /docs
  /logs
  /tests
  ```
- [ ] Create `.env.example` (committed) + `.env` (gitignored)
- [ ] Add `.gitignore`: `.env`, `/assets/*`, `/logs/*`, `*.db`, `__pycache__`
- [ ] Pick and commit a font file into `/config/fonts/` (do **not** rely on system fonts)

**Test / Verify**
- [ ] `ffmpeg -version` → confirms `libx264`, `drawtext`, `overlay`
- [ ] `ffmpeg -filters | grep -E "drawtext|overlay|subtitles"` → all present
- [ ] Smoke test: render one frame with `drawtext` using the bundled font → font path works on this OS
- [ ] `python --version` ≥ 3.10
- [ ] `git status` shows `.env` NOT tracked

**Gate ▸** FFmpeg renders text with the bundled font; repo tree exists; no secrets tracked.

---

## Phase 0b — API Constraint Research (deepseek deliverable)

**Build**
- [ ] Write `docs/API_CONSTRAINTS.md` with verified, sourced, dated figures:

| Constraint | Facebook Page | TikTok | Source + date checked |
|---|---|---|---|
| Auth flow / token type | | | |
| Token lifetime + refresh | | | |
| Publish rate limit | | | |
| Max video size | | | |
| Max duration | | | |
| Min duration | | | |
| Aspect ratio / resolution | | | |
| Image post supported? | | | |
| Caption/description length | | | |
| Required audit/review | | | |

- [ ] Note the **publishing call shape** per platform (FB: `/{page-id}/photos`, `/{page-id}/videos`, `/{page-id}/video_reels` init→upload→publish; TikTok: init→upload→status-poll)
- [ ] Note async behaviour (TikTok upload is polled; FB Reels publish is a 3-step upload)

**Gate ▸** Every cell filled with a source link + date. No "I think" values.

---

## Phase 1 — Asset Ingestion

**Build**
- [ ] `src/ingest/watcher.py`: scan `/assets/raw` (recursive), accept `.jpg .png .mp4 .mov .webm`
- [ ] SQLite schema (`src/db.py`), WAL mode enabled:
  `assets(id, content_hash UNIQUE, path, type, status, created_at, updated_at)`
  `targets(asset_id, platform, status)` — FK to assets
  `jobs(id, asset_id, platform, run_at, attempts, status, last_error, idempotency_key UNIQUE)`
- [ ] Duplicate detection via `content_hash` (SHA-256 of file bytes) — **not** filename
- [ ] Optional: `watchdog` for live folder watching instead of polling

**Test / Verify**
- [ ] Drop 3 images + 2 videos → 5 rows, correct `type`
- [ ] Re-run ingestion → still 5 rows (idempotent)
- [ ] Copy a file with a new name → detected as duplicate
- [ ] Corrupt/truncated file → logged, skipped, does not crash the scan
- [ ] Unsupported extension → ignored + logged

**Gate ▸** Idempotent ingestion; duplicates caught by content hash; bad files don't crash.

---

## Phase 2 — Media Processing (FFmpeg)

**Build**
- [ ] `src/process/profiles.py` — one profile per platform: resolution, aspect, codec, bitrate, fps, max duration
- [ ] Overlay engine (`src/process/overlay.py`):
  - [ ] Logo/ad banner → `overlay` filter, position configurable, scale + alpha
  - [ ] Captions/static text → `drawtext` **with `fontfile=` absolute path**
  - [ ] Bottom ticker → prefer **ASS subtitle file** (`subtitles=` filter) for scrolling; fall back to `drawtext` with `x=w-mod(t*200\,w+tw)`-style expression
  - [ ] Text escaping: escape `:` `'` `%` in filter args; on Windows escape drive colons (`C\:`)
- [ ] Image → video conversion path (for TikTok + any video-only target): 5–10s, optional slow zoom (Ken Burns) via `zoompan`
- [ ] Output: `/assets/processed/{asset_id}_{platform}.{mp4|jpg}`
- [ ] Reject/flag outputs violating the target profile (hard fail, not silent)

**Test / Verify**
- [ ] Process all 5 test assets → 10 outputs (5 × 2 platforms)
- [ ] **Visual inspection** of each output: logo placed correctly, ticker legible, no text clipping at edges, no font fallback boxes
- [ ] Run `tests/check_specs.py` (ffprobe) asserting resolution, aspect, duration, codec, size vs `docs/API_CONSTRAINTS.md`
- [ ] Text with emoji/CJK renders (or is rejected) — confirm glyph coverage
- [ ] Long ticker text wraps/scrolls instead of overflowing
- [ ] Processing a 1080p 60s video completes in reasonable time; log timing

**Gate ▸** Every output passes the automated spec check **and** passes human visual inspection. No silent failures.

---

## Phase 3 — Publishing / API Layer

**Build**
- [ ] Abstract `Publisher` interface: `publish(asset, target) -> PublishResult`
- [ ] `FacebookPagePublisher` — Graph API, Page access token, long-lived token refresh
- [ ] `TikTokPublisher` — OAuth flow → init upload → chunked upload → poll status
- [ ] `PUBLISH_DRY_RUN=true` flag: full payload built + logged, **no network call**
- [ ] Every call wrapped: timeout, structured log, error classified (`auth` / `rate_limit` / `media_rejected` / `transient` / `unknown`)
- [ ] Token storage: outside the repo (keyring or `~/.config/…`), never in the DB, never logged

**Test / Verify**
- [ ] Dry-run both platforms → payloads logged, zero network calls (verify by packet/tool or by mocking)
- [ ] Real post to **test** Facebook Page → appears on Page
- [ ] Real post to TikTok sandbox / `SELF_ONLY` → appears in account
- [ ] Invalid token → clean `auth` error, no crash, no stack-trace-in-log-only
- [ ] Oversized/wrong-aspect file → clean `media_rejected` error naming the violated rule
- [ ] Confirm a second identical call does **not** double-post (idempotency key enforced)

**Gate ▸** Both platforms accept one real post; failures classify cleanly; idempotency holds.

---

## Phase 4 — Scheduler & State Machine

**Build**
- [ ] State machine: `ingested → processed → queued → publishing → published | failed`
- [ ] Transitions only via a guarded function (no direct status writes)
- [ ] Scheduler (per D4): APScheduler + SQLAlchemy/SQLite jobstore for persistence, or Celery + Redis
- [ ] Retry: exponential backoff w/ jitter, max attempts (e.g. 5), **no retry on `auth`/`media_rejected`** (dead-letter instead)
- [ ] Job table is the source of truth; scheduler rehydrates from DB on startup
- [ ] Throttle: per-platform concurrency = 1 by default (respects rate limits)

**Test / Verify**
- [ ] Schedule 3 posts staggered 1 min apart → fire in order, on time
- [ ] Simulate bad token → retries with growing delay → terminal `failed`, visible in DB
- [ ] Simulate transient 503 → succeeds on retry
- [ ] **Kill process mid-queue, restart** → pending jobs resume, no double-post
- [ ] Requeue a `failed` job manually → succeeds
- [ ] Clock/timezone check: schedule uses one canonical timezone (store UTC, display local)

**Gate ▸** Jobs fire on schedule; failures retry and dead-letter correctly; restart-safe; no double-posting.

---

## Phase 5 — Monitoring & Management Interface

**Build**
- [ ] Minimal CLI (`src/monitor/cli.py`): `status`, `queue`, `failures`, `retry <job_id>`, `logs`
- [ ] Optional light web UI later — CLI first, don't gold-plate
- [ ] Logging: `logging` w/ rotating file handler in `/logs`, JSON lines, request IDs
- [ ] Optional Telegram alert reuse on terminal `failed` + on successful publish

**Test / Verify**
- [ ] Trigger a failure → appears in `failures` + log within seconds
- [ ] Publish succeeds → status flips in `status` output
- [ ] Log rotation actually rotates (force by size threshold)
- [ ] No tokens/keys appear anywhere in `/logs` — grep for it as a test
- [ ] (Optional) Telegram alert fires

**Gate ▸** Full pipeline state observable from one command; secrets absent from logs.

---

## Phase 6 — End-to-End Integration

**Build**
- [ ] `src/run_pipeline.py` — single entry point chaining ingest → process → schedule → publish → monitor
- [ ] `--once` (run what's due and exit) and `--daemon` modes
- [ ] Config loaded from `.env` + `config/profiles.yaml`

**Test / Verify**
- [ ] 2 assets scheduled 1 min apart → both publish to both platforms
- [ ] Dashboard/logs reflect all transitions
- [ ] Kill mid-run → restart → completes without duplicates
- [ ] Run `--once` twice → second run is a no-op (idempotent)
- [ ] Full clean run from empty DB

**Gate ▸** Unattended end-to-end run succeeds; recovery verified.

---

## Phase 7 — Documentation & Handoff

**Build**
- [ ] `README.md`: prerequisites, install, `.env` vars, run commands, troubleshooting
- [ ] `ARCHITECTURE.md` (DeepSeek output) + diagram
- [ ] `docs/API_CONSTRAINTS.md` (Phase 0b)
- [ ] `docs/DECISION_LOG.md`
- [ ] Tests committed under `/tests`

**Test / Verify**
- [ ] Fresh clone → fresh venv → follow README verbatim → pipeline runs
- [ ] Another person can answer "how do I add a platform?" from docs alone

**Gate ▸** Reproducible from docs by someone who didn't build it.

---

## Cross-Cutting Checklist (verify at every gate)

- [ ] **Secrets** — `.env` gitignored; tokens never in DB, logs, or exceptions
- [ ] **Rate limits** — throttle + backoff live; figures sourced from `docs/API_CONSTRAINTS.md`
- [ ] **Media specs** — enforced by code, not by eyeball
- [ ] **Error handling** — every external call has timeout + classification + log
- [ ] **Idempotency** — `idempotency_key` UNIQUE constraint; re-runs never double-post
- [ ] **Recovery** — DB is truth; restart-safe
- [ ] **Cost** — zero paid dependencies (audit `requirements.txt` before Gate 7)
- [ ] **TikTok audit** — status tracked; Draft/private fallback works if audit is pending

---

## Critical Path & Risk Register

| Risk | Severity | Mitigation | Owner |
|---|---|---|---|
| TikTok app audit pending/denied | 🔴 Blocks Phase 3 | Start Phase 0; ship Draft/`SELF_ONLY` mode first | You |
| No Facebook Page admin access | 🔴 Blocks Phase 3 | Create test Page in Phase 0 | You |
| `drawtext` font path failure (esp. Windows `C:` colon) | 🟠 Silent broken output | Bundle font in `/config/fonts`, use absolute path, escape colons, verify in Phase 0 | Coder |
| TikTok rejects still images | 🟠 Blocks image posts | Default: convert image → 5–10s video | Coder |
| Double-posting on retry/restart | 🟠 Public duplicate | `idempotency_key` UNIQUE + check-before-send | Coder |
| FFmpeg filter string escaping | 🟡 Corrupt output | Prefer ASS subtitle files over inline `drawtext` for anything scrolling | Coder |

---

## Handoff Protocol

1. **You → DeepSeek:** the architecture prompt **with D1–D6 answered**. Expect back: `ARCHITECTURE.md` + module boundaries + library choices.
2. **You → Qwen Coder:** **one phase at a time**, starting at Phase 1. Include: the phase section from this file, `ARCHITECTURE.md`, and the relevant `API_CONSTRAINTS.md` rows.
3. **Coder → You:** code + test output. **You run the Gate yourself.** Do not accept "it works" — require the test output.
4. **Gate red?** Fix in that phase. Never carry a red gate forward.

---

## Definition of Done (whole project)

- [ ] All 8 Gates green
- [ ] Fresh clone reproduces the pipeline from README alone
- [ ] Zero paid dependencies
- [ ] One real post accepted by each platform, from the automated pipeline, unattended
