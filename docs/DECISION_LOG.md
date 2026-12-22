# DECISION_LOG.md

> One row per decision. Immutable once made — supersede with a new row, don't edit.
> Format: ID | Decision | Rationale | Status | Date

| ID  | Decision | Rationale | Status | Date |
|-----|----------|-----------|--------|------|
| D1  | Facebook target = **Page** | Graph API has no personal-profile publish endpoint. Anything that did would be unofficial automation and ToS-violating. | ✅ Final | 2026-12-22 |
| D2  | TikTok **Draft first**, flip to Direct Post after audit | Ship MVP now; `mode: draft\|direct` is one config line, not a code branch. | ✅ Final | 2026-12-22 |
| D3  | TikTok app registered in Phase 0 | Longest lead time; blocks Phase 3. Register + request Content Posting API scope immediately. | ✅ Final | 2026-12-22 |
| D4  | Scheduler v1 = **polling loop** over SQLite jobs table | Simpler, more debuggable than APScheduler for single-host. Upgrade path: APScheduler → Celery/RQ. | ✅ Final | 2026-12-22 |
| D5  | Images → **8s video** for TikTok | Image-post API support unreliable; video is the safe path. `loop`+`-t 8`, optional Ken Burns. | ✅ Final | 2026-12-22 |
| D6  | **ASS subtitles** for ticker, `drawtext` only for trivial static text | Escaping, wrapping, scroll timing all handled by the subtitle filter. | ✅ Final | 2026-12-22 |
| D7  | SQLite **WAL**, single writer | Fits single-host, tens-of-posts/day workload. | ✅ Final | 2026-12-22 |
| D8  | **Per-target** state machine | One platform's failure can't block the other. | ✅ Final | 2026-12-22 |
| D9  | `idempotency_key = sha256(content_hash + ":" + platform)`, UNIQUE | Deterministic across retries; makes duplicate job creation impossible at the DB level. | ✅ Final | 2026-12-22 |
| D10 | **Bundled font** in `/config/fonts`, absolute path in `drawtext` | System font lookup is the #1 silent `drawtext` failure. Escape `:` (Windows `C\:`). | ✅ Final | 2026-12-22 |
| D11 | **Always convert stills to video** — 8s, both platforms | One pipeline, one validation path, ticker always scrolls. 8s video auto-plays inline on both surfaces. Per-surface image posts can be added later without breaking this. | ✅ Final | 2026-12-22 |
| D12 | **No logo or ticker on TikTok**, Facebook only | TikTok's Content Sharing Guidelines forbid apps from adding a logo, watermark or promotional text; it can delete the posts and disable the account. Narrows D6 and D11: the ticker scrolls on Facebook only. Stills still become 8s video on both. | ✅ Final | 2026-12-22 |

## Notes on the TikTok nuance (D2/D3)

The TikTok gate is **not a single on/off switch**:

- Registering the app + obtaining Content Posting API scope is required **regardless of mode**.
- Public **Direct Post** adds a *further* audit.
- Unaudited apps typically get: `SELF_ONLY` private posts + a short list of registered test users, and *may* get Upload-to-inbox — depends on current policy.
- **Phase 0b** pins down which tier the app is in; **Phase 3 test posts** are the real verification.
- Design `TikTokPublisher` so `mode: draft | direct` is one config line, not a code branch.

## Explicitly rejected

| Option | Why rejected |
|--------|--------------|
| DeepSeek-authored `ARCHITECTURE.md` | ~80% already written in BUILD_PLAN; the delta (data model, state diagram, error taxonomy) was faster to produce directly. API constraints belong in Phase 0b against live docs, not model memory. |
| Kimi AI in the pipeline | Overcomplicates; no unique contribution identified. |
| Facebook personal profile publishing | ToS-violating, no official endpoint. |
| Celery/Redis for v1 | Premature; single-host polling loop is simpler and debuggable. |
| System fonts for `drawtext` | Silent failure across OSes. |
