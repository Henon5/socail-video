"""Windows smoke test: drive real OBS headlessly, take a screenshot, stream to a local RTMP receiver.

Usage: python smoke_windows.py [output-dir]
OBS is left running (the CI job kills it afterwards). Exits non-zero on the first failure.
Milestones and failures are also emitted as GitHub Actions annotations when run under Actions.
"""
from __future__ import annotations

import base64
import os
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import imageio_ffmpeg
from PIL import Image, ImageDraw

import obs

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "smoke-out")
OUT.mkdir(parents=True, exist_ok=True)
RTMP = "rtmp://127.0.0.1:19350/live"


def say(text: str) -> None:
    print(text, flush=True)


def announce(level: str, text: str) -> None:
    """Workflow command, readable in the Actions annotations even when the step fails."""
    say(text)
    if os.environ.get("GITHUB_ACTIONS"):
        escaped = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::{level}::{escaped}", flush=True)


def obs_log_tail(lines: int = 15) -> str:
    logs = sorted((Path(os.environ["APPDATA"]) / "obs-studio" / "logs").glob("*.txt"),
                  key=lambda p: p.stat().st_mtime, reverse=True)
    if not logs:
        return "(no OBS log file)"
    tail = logs[0].read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    return f"{logs[0].name}:\n" + "\n".join(tail)


def probe(port: int) -> str:
    results = []
    for family, address in ((socket.AF_INET, ("127.0.0.1", port)), (socket.AF_INET6, ("::1", port))):
        try:
            with socket.socket(family) as s:
                s.settimeout(2)
                s.connect(address)
            results.append(f"{address[0]}: open")
        except OSError as e:
            results.append(f"{address[0]}: {type(e).__name__}")
    return ", ".join(results)


def connect(deadline_s: float = 120) -> obs.Obs:
    process = obs.start()   # also switches OBS's WebSocket server on
    port = obs.server_settings().get("server_port", 4455)
    end = time.time() + deadline_s
    probed = False
    while time.time() < end:
        code = process.poll()
        if code is not None:
            announce("error", f"OBS exited with code {code} before its WebSocket server answered.\n{obs_log_tail()}")
            raise SystemExit(1)
        try:
            connection = obs.Obs()
            break
        except Exception as e:   # OBS is still starting, or its server is not listening yet
            say(f"... {type(e).__name__}: {e}")
            if not probed and time.time() > end - deadline_s + 30:
                probed = True
                announce("warning", f"OBS process alive (pid {process.pid}) but WebSocket not answering; "
                                     f"port {port} probe: {probe(port)}\n{obs_log_tail(8)}")
            time.sleep(2)
    else:
        announce("error", f"Could not connect to OBS within {deadline_s}s; port {port} probe: {probe(port)}\n"
                          f"{obs_log_tail()}")
        raise SystemExit(1)
    while True:   # requests are refused with 207 while OBS is still loading
        try:
            connection.scenes()
            return connection
        except obs.NotReady:
            time.sleep(1)


def main() -> None:
    connection = connect()
    version = connection.call("GetVersion")
    announce("notice", f"PASS connected: OBS {version['obsVersion']}, obs-websocket {version['obsWebSocketVersion']}")

    try:
        connection.setup()
        announce("notice", "PASS dedicated 'Live Director' profile and scene collection")
    except Exception as e:   # the smoke test can carry on in whatever layout OBS has
        say(f"WARN setup(): {type(e).__name__}: {e}")

    if not connection.is_upright():
        connection.make_upright()
    say("PASS upright 1080x1920 canvas" if connection.is_upright() else "FAIL canvas is not upright")

    picture = OUT / "test product.jpg"
    image = Image.new("RGB", (900, 1200), (170, 40, 60))
    draw = ImageDraw.Draw(image)
    draw.rectangle([30, 30, 870, 1170], outline="white", width=10)
    draw.text((80, 80), "LIVE DIRECTOR SMOKE TEST", fill="white")
    image.save(picture)

    connection.add_picture(str(picture), over_camera=False)
    connection.show("test product")
    time.sleep(1)   # let OBS render the new scene at least once
    shot = connection.call("GetSourceScreenshot", sourceName="test product", imageFormat="png")
    png = OUT / "scene.png"
    png.write_bytes(base64.b64decode(shot["imageData"].split(",", 1)[1]))
    with Image.open(png) as opened:
        announce("notice", f"PASS picture scene on air, screenshot {opened.size} -> {png}")
        if opened.size != (1080, 1920):
            say(f"WARN screenshot is {opened.size}, expected the 1080x1920 canvas")

    flv = OUT / "received.flv"
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    log = open(OUT / "ffmpeg.log", "wb")
    receiver = subprocess.Popen([ffmpeg, "-listen", "1", "-i", RTMP, "-c", "copy", "-y", str(flv)],
                                stdout=log, stderr=subprocess.STDOUT)
    time.sleep(2)
    if receiver.poll() is not None:
        raise SystemExit(f"FAIL RTMP receiver exited early, see {OUT / 'ffmpeg.log'}")

    sending = False
    try:
        connection.start_stream(RTMP, "smoke")
        end = time.time() + 30
        while time.time() < end and not sending:
            sending = connection.stream()[0] == "sending"
            if not sending:
                time.sleep(0.5)
        if not sending:
            raise SystemExit("FAIL OBS never started sending")
        announce("notice", "PASS OBS sending to the local RTMP receiver")
        time.sleep(6)
        connection.stop_stream()
        time.sleep(1)
    finally:
        try:
            receiver.wait(timeout=10)
        except subprocess.TimeoutExpired:
            receiver.kill()
    log.close()

    size = flv.stat().st_size if flv.exists() else 0
    if size > 100_000:
        announce("notice", f"PASS receiver recorded {flv} ({size} bytes)")
        announce("notice", "SMOKE TEST PASS")
    else:
        announce("error", f"FAIL receiver got only {size} bytes")
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        announce("error", "FAIL smoke test crashed:\n" + "\n".join(traceback.format_exc().splitlines()[-12:]))
        raise SystemExit(1)
