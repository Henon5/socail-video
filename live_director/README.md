# Live Director

A small Windows control window for selling live on TikTok. It switches OBS Studio
scenes — phone camera, product pictures, pre-recorded videos — with big buttons
(or keys 1-9), and starts/stops the stream. MediaBee is a separate program and
is not affected.

Live Director is only the switchboard. OBS Studio does the streaming, the
DroidCam plugin brings the phone picture in, and TikTok supplies the server URL
and stream key.

## Before the first LIVE

1. **TikTok LIVE access.** OBS can only send to TikTok if your account has a
   stream key. Check at `livecenter.tiktok.com/producer` — if you get a server
   URL and key there, you have access. Note that TikTok's own free LIVE Studio
   app (which needs no stream key) may cover many of the same needs.
2. **OBS Studio** from <https://obsproject.com>, installed in the default
   location. Live Director finds it and starts it.
3. **DroidCam OBS plugin** from <https://droidcam.app/obs>, matching your OBS
   version, plus the DroidCam app on the phone (same Wi-Fi, or USB cable).
   The standard-definition picture is free; HD has a watermark until the paid
   upgrade.
4. **Python 3.10+** only if you want to build the EXE yourself (below).

## Build the EXE

Double-click `build.bat`. It makes a virtual environment, installs
`websocket-client` and PyInstaller, and produces `dist\LiveDirector.exe`.
Copy that one file anywhere and double-click it.

To run without building: `pip install -r requirements.txt`, then `python app.py`.

## Using it

1. Double-click **LiveDirector.exe**. It starts OBS (or connects to it if OBS
   is already open), switches OBS to its own **"Live Director" profile and
   scene collection**, and shows one button per scene. Your other OBS profiles
   and scenes are left alone.
2. If a yellow banner says OBS sends a wide picture, press **Make it upright**.
   TikTok viewers hold phones upright; this sets the Live Director profile to
   1080x1920.
3. Add scenes with the `+` buttons:
   - **+ Phone camera** opens OBS's own window: choose your phone, press
     **Activate**, then OK. Stand the phone upright; the picture is turned for
     you. If it ends up upside down, select the Camera scene and press
     **Turn this picture 90°** until it looks right.
   - **+ Picture, full screen** — a product photo fills the screen.
   - **+ Picture over the camera** — the product photo sits over the camera
     scene, inside the area TikTok doesn't cover with comments and buttons
     (top ~12% and bottom ~36% of the screen).
   - **+ Video, play once** — plays, then Live Director switches back to the
     previous scene automatically, holding the last frame instead of going black.
   - **+ Video, loop** — loops until you switch away.
   Phone clips filmed sideways are turned upright automatically.
4. On TikTok's LIVE page, copy today's **server URL** and **stream key** into
   the two boxes (Paste buttons included) and press **Start LIVE**. The key
   changes every LIVE. For 1080p TikTok recommends roughly 4,500-6,000 kbps;
   if your internet upload is slower, lower the output bitrate/resolution in
   OBS Settings → Output (in the Live Director profile).
5. If TikTok's page does not show you as LIVE yet, press **Go LIVE** there —
   OBS can only send the stream, TikTok still needs that click in some setups.
6. Switch scenes with the big buttons or keys 1-9. **End LIVE** stops the stream.

Closing the Live Director window does **not** stop OBS or the stream.

## Notes and limits

- OBS's WebSocket server is off by default. When Live Director starts OBS it
  switches the server on in OBS's config and generates a password; that's why
  it asks you to close OBS first if OBS was already open with the server off.
- Live Director doesn't save your stream key to its own files. OBS keeps the
  last server URL and key in its profile service settings, as OBS normally
  does, so the server URL box is pre-filled next time — the key must be pasted
  fresh because it changes each LIVE.
- Scenes you make by hand in OBS work too, but the helpers (auto-return after
  a video, "this file is gone" warning, turning) recognise only scenes that
  are a single picture or video.
- Never force-kill OBS while Live Director is connected: OBS then offers
  "Safe Mode" on the next start, which has no WebSocket server. If that
  prompt appears, choose **Run in Normal Mode**.
- Use your own product videos while you are present and talking. TikTok can
  restrict accounts that loop pre-recorded video presented as a live stream,
  and TikTok Shop treats pre-recorded playback as reproduced content.

## Tests

The GitHub workflow *Live Director (Windows smoke test)* downloads real OBS,
builds the EXE, adds a picture scene, takes a screenshot through OBS, and
streams to a local RTMP receiver on the runner. The phone, DroidCam and
TikTok itself can only be tried on your own PC and account.
