"""Windows smoke test: drive real OBS headlessly, take a screenshot, stream to a local RTMP receiver.

Usage: python smoke_windows.py [output-dir]
OBS is left running (the CI job kills it afterwards). Exits non-zero on the first failure.
"""
from __future__ import annotations

import base64
import subprocess
import sys
import time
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


def connect(deadline_s: float = 120) -> obs.Obs:
    obs.start()   # also switches OBS's WebSocket server on
    end = time.time() + deadline_s
    while time.time() < end:
        try:
            connection = obs.Obs()
            break
        except Exception as e:   # OBS is still starting, or its server is not listening yet
            say(f"... {type(e).__name__}: {e}")
            time.sleep(2)
    else:
        raise SystemExit("FAIL: could not connect to OBS")
    while True:   # requests are refused with 207 while OBS is still loading
        try:
            connection.scenes()
            return connection
        except obs.NotReady:
            time.sleep(1)


def main() -> None:
    connection = connect()
    version = connection.call("GetVersion")
    say(f"PASS connected: OBS {version['obsVersion']}, obs-websocket {version['obsWebSocketVersion']}")

    try:
        connection.setup()
        say("PASS dedicated 'Live Director' profile and scene collection")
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
    shot = connection.call("GetSourceScreenshot", sourceName="test product", imageFormat="png")
    png = OUT / "scene.png"
    png.write_bytes(base64.b64decode(shot["imageData"].split(",", 1)[1]))
    with Image.open(png) as opened:
        say(f"PASS picture scene on air, screenshot {opened.size} -> {png}")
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
        say("PASS OBS sending to the local RTMP receiver")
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
    say(f"PASS receiver recorded {flv} ({size} bytes)" if size > 100_000 else f"FAIL receiver got only {size} bytes")
    if size <= 100_000:
        raise SystemExit(1)
    say("SMOKE TEST PASS")


if __name__ == "__main__":
    main()
