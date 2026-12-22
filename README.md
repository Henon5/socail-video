# Media Broadcast — Self-Hosted

Ingest → FFmpeg overlays → publish to Facebook Page + TikTok.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # then fill in tokens (see below)

# Verify ffmpeg + ffprobe are on PATH:
ffmpeg -version
ffprobe -version
```

## `.env` variables

| Var | Purpose | Default |
|---|---|---|
| `DB_PATH` | SQLite file | `<repo>/mediabee.db` |
| `ASSETS_RAW_DIR` | Incoming media | `<repo>/assets/raw` |
| `ASSETS_PROCESSED_DIR` | Rendered media | `<repo>/assets/processed` |
| `PUBLISH_DRY_RUN` | `true` = log only, no network calls | `true` |
| `TIKTOK_MODE` | `draft` \| `direct` | `draft` |
| `FB_PAGE_ID` | Facebook Page ID | — |
| `FB_PAGE_TOKEN` | Long-lived Page access token | — |
| `TIKTOK_ACCESS_TOKEN` | OAuth access token | — |
| `POLL_SECONDS` | Daemon loop interval | `60` |

## Run

```bash
python src/run_pipeline.py --once      # full pass, exit
python src/run_pipeline.py --process   # ingest + FFmpeg only, no publish
python src/run_pipeline.py --daemon    # loop forever
```

## Monitor

```bash
python -m src.monitor.cli status
python -m src.monitor.cli queue
python -m src.monitor.cli failures
python -m src.monitor.cli retry <job_id>
```

## Verify your install

```bash
pytest tests/test_ingest.py -v
pytest tests/test_process.py -v
```

## API constraints

See `docs/API_CONSTRAINTS.md`. **Fill it in from live platform docs before
flipping `PUBLISH_DRY_RUN=false`.** Every rate limit / token lifetime /
endpoint in this code is a best guess until that doc exists.
