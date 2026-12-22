# Packaging as a Windows app

## Prerequisites
- Windows 10/11
- Python 3.10+ (with `python` on PATH)
- 500 MB free disk (build output is ~300 MB total)

## Build

```bat
python scripts\fetch_ffmpeg.py     :: ~80 MB download, one-time
build_windows.bat                  :: builds both EXEs
```

Output:
- `dist\MediaBee-GUI\MediaBee.exe` — double-click to launch the desktop app
- `dist\MediaBee-CLI\MediaBee-CLI.exe` — CLI for scripting / Task Scheduler

Ship either whole `dist\MediaBee-*\` folder (do not move the `.exe` alone — it needs the sibling `_internal\`).

## First-run behaviour

On first launch of the GUI:
1. Creates `%LOCALAPPDATA%\mediabee\`
2. Copies default `profiles.yaml`, `captions.yaml`, `fonts\Inter.ttf`, `logo.png` from the bundle
3. Creates a starter `.env` with `PUBLISH_DRY_RUN=true`
4. Creates `assets\raw\` and `assets\processed\`
5. Opens the GUI

**Nothing is published until you edit `%LOCALAPPDATA%\mediabee\.env` and set `PUBLISH_DRY_RUN=false` (plus fill FB/TikTok tokens).**

## Where to edit config

- Config: `%LOCALAPPDATA%\mediabee\config\` (GUI "Open Config" button)
- Secrets: `%LOCALAPPDATA%\mediabee\.env` (GUI doesn't edit this — use Notepad)
- Drop media: `%LOCALAPPDATA%\mediabee\assets\raw\` (GUI "Open Assets" button)
- Logs: `%LOCALAPPDATA%\mediabee\logs\` (GUI "Open Logs" button)

## Verify the packaged app

```bat
:: CLI smoke test with FFmpeg bundled (no system FFmpeg needed):
dist\MediaBee-CLI\MediaBee-CLI.exe --once
dist\MediaBee-CLI\MediaBee-CLI.exe --process
```

The GUI's Status tab should update ~2 s after each action.

## Cross-platform note
PyInstaller cannot cross-compile. You must build on Windows to get a Windows EXE. Build on Linux for a Linux binary, macOS for a Mac app.

## Single-file EXE (not recommended for this project)

`--onefile` produces a single `MediaBee.exe` (~200 MB) that unpacks to `%TEMP%` on every launch. Slower startup, but a single file to ship. To try it, replace `EXE(... exclude_binaries=True ...)` + `COLLECT(...)` with one `EXE(... a.binaries, a.zipfiles, a.datas ...)` line — see PyInstaller docs. **Not recommended** — you have FFmpeg bundled and that unpack cost is real.
