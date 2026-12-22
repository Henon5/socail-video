"""Everything that talks to OBS Studio: starting it, its WebSocket server, scenes and the stream."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import itertools
import json
import math
import os
import secrets
import struct
import subprocess
import sys
import time
import winreg
from pathlib import Path

import websocket

CAMERA = "Camera"            # the scene that product pictures are laid over
DROIDCAM = "droidcam_obs"    # the kind of source that the DroidCam plugin adds to OBS
SETUP = "Live Director"      # our own OBS profile and scene collection, so the user's stay untouched

# Where a picture goes: centre x, centre y, width, height, as parts of the screen.
FULL = (0.5, 0.5, 1.0, 1.0)
# TikTok covers about the top 12% with the host's name and the bottom 36% with comments, so stay in between.
INSET = (0.27, 0.5, 0.44, 0.25)


class Problem(Exception):
    """Something the user has to know. The window shows the text as it is."""


class NotReady(Problem):
    """OBS answers, but is still loading."""


# ---------- OBS on this PC ----------

def _server_file() -> Path:
    return Path(os.environ["APPDATA"]) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"


def server_settings() -> dict:
    try:
        return json.loads(_server_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def enable_server() -> None:
    """Switch on OBS's WebSocket server, which is off by default. Only works while OBS is closed."""
    settings = server_settings()
    settings.update(server_enabled=True, first_load=False)
    if not settings.get("server_password"):
        settings["server_password"] = secrets.token_urlsafe(16)
    _server_file().parent.mkdir(parents=True, exist_ok=True)
    _server_file().write_text(json.dumps(settings, indent=4), encoding="utf-8")


def is_running() -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    mutex = kernel32.OpenMutexW(0x100000, False, "OBSStudioCore")   # OBS holds this while it is open
    if mutex:
        kernel32.CloseHandle(mutex)
        return True
    return ctypes.get_last_error() == 5   # "access denied": it is there, but runs as administrator


def find() -> Path | None:
    folders = [Path(os.environ["ProgramFiles"]) / "obs-studio"]
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):   # when OBS was installed somewhere else
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\OBS Studio", 0, winreg.KEY_READ | view) as key:
                folders.append(Path(winreg.QueryValueEx(key, "")[0]))
        except OSError:
            pass
    return next((exe for f in folders if (exe := f / "bin" / "64bit" / "obs64.exe").is_file()), None)


def start() -> subprocess.Popen:
    exe = find()
    if exe is None:
        raise Problem("OBS Studio isn't installed on this PC. Get it from obsproject.com, then press Start OBS.")
    enable_server()
    packaged = getattr(sys, "frozen", False)
    if packaged:   # otherwise OBS would load DLLs from inside our own EXE
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        return subprocess.Popen([str(exe)], cwd=exe.parent)   # OBS only finds its files from its own folder
    finally:
        if packaged:
            ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)


# ---------- phone clips ----------

def _boxes(f, end: int, path: tuple[bytes, ...]):
    """Where the content of each MP4 box on this path starts, for example moov > trak > tkhd."""
    while f.tell() + 8 <= end:
        begin = f.tell()
        size, kind = struct.unpack(">I4s", f.read(8))
        if size == 1:
            size, = struct.unpack(">Q", f.read(8))
        stop = begin + size if size else end
        if stop <= begin:
            return
        if kind == path[0]:
            if len(path) > 1:
                yield from _boxes(f, stop, path[1:])
            else:
                yield f.tell()
        f.seek(stop)


def video_turn(file: str) -> int:
    """Degrees to turn a clip clockwise so that it stands upright.

    Phones film sideways and note the turn in the file. OBS ignores that note.
    """
    try:
        with open(file, "rb") as f:
            for tkhd in _boxes(f, os.path.getsize(file), (b"moov", b"trak", b"tkhd")):
                f.seek(tkhd)
                version = f.read(1)[0]
                f.seek(tkhd + (52 if version else 40))
                a, b = struct.unpack(">ii", f.read(8))
                turn = round(math.degrees(math.atan2(b, a)) / 90) * 90 % 360
                if turn:
                    return turn
    except (OSError, struct.error, IndexError):
        pass   # not an MP4 or MOV file
    return 0


# ---------- the connection ----------

class Obs:
    """A connection to OBS's WebSocket server. Use it from one thread only."""

    def __init__(self) -> None:
        settings = server_settings()
        self.ws = websocket.create_connection(f"ws://127.0.0.1:{settings.get('server_port', 4455)}", timeout=10)
        self.requests = 0
        self.starting = 0.0      # when Start LIVE was pressed, until OBS sends or gives up
        self.sending = False
        self.gave_up = False
        self.asked_to_stop = False

        hello = self._receive()["d"]
        identify = {"rpcVersion": 1, "eventSubscriptions": 1 << 6}   # only news about the stream
        if "authentication" in hello:
            identify["authentication"] = self._answer(settings.get("server_password", ""), **hello["authentication"])
        self.ws.send(json.dumps({"op": 1, "d": identify}))
        self._receive()

    @staticmethod
    def _answer(password: str, salt: str, challenge: str) -> str:
        def digest(text: str) -> str:
            return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
        return digest(digest(password + salt) + challenge)

    def _receive(self) -> dict:
        opcode, data = self.ws.recv_data()
        if opcode == websocket.ABNF.OPCODE_CLOSE:
            if data[:2] == (4009).to_bytes(2, "big"):
                raise Problem("OBS did not accept its WebSocket password. Close OBS, then press Start OBS.")
            raise ConnectionError("OBS closed the connection")
        return json.loads(data)

    def call(self, request: str, **data) -> dict:
        self.requests += 1
        this = str(self.requests)
        self.ws.send(json.dumps({"op": 6, "d": {"requestType": request, "requestId": this, "requestData": data}}))
        while True:
            message = self._receive()
            if message["op"] == 5:
                state = message["d"].get("eventData", {}).get("outputState", "")
                self.asked_to_stop |= state == "OBS_WEBSOCKET_OUTPUT_STOPPING"
                self.gave_up |= state == "OBS_WEBSOCKET_OUTPUT_STOPPED"
            elif message["op"] == 7 and message["d"]["requestId"] == this:
                break
        status = message["d"]["requestStatus"]
        if status["code"] == 207:
            raise NotReady("OBS is still starting…")
        if not status["result"]:
            raise Problem(f"OBS says: {status.get('comment') or request + ' failed'}")
        return message["d"].get("responseData") or {}

    # ---------- our corner of OBS ----------

    def setup(self) -> bool:
        """Use our own profile and scene collection, making them on first use. Nothing is changed while sending."""
        if self.call("GetStreamStatus")["outputActive"]:
            return False
        profiles = self.call("GetProfileList")
        if SETUP not in profiles["profiles"]:
            self.call("CreateProfile", profileName=SETUP)        # also switches to it
        elif profiles["currentProfileName"] != SETUP:
            self.call("SetCurrentProfile", profileName=SETUP)
        collections = self.call("GetSceneCollectionList")
        if SETUP not in collections["sceneCollections"]:
            self.call("CreateSceneCollection", sceneCollectionName=SETUP)
        elif collections["currentSceneCollectionName"] != SETUP:
            self.call("SetCurrentSceneCollection", sceneCollectionName=SETUP)
        return True

    # ---------- scenes ----------

    def scenes(self) -> tuple[list[str], str]:
        """All scenes in the order that OBS shows them, and the one that viewers see."""
        reply = self.call("GetSceneList")
        return [s["sceneName"] for s in reversed(reply["scenes"])], reply["currentProgramSceneName"]

    def _only_file(self, scene: str) -> tuple[str, str, bool]:
        """(source, file, plays once) when a scene is nothing but one picture or video."""
        items = self.call("GetSceneItemList", sceneName=scene)["sceneItems"]
        if len(items) == 1 and items[0]["inputKind"] in ("image_source", "ffmpeg_source"):
            source = items[0]["sourceName"]
            settings = self.call("GetInputSettings", inputName=source)["inputSettings"]
            if "file" in settings:
                return source, settings["file"], False
            if settings.get("is_local_file", True):
                return source, settings.get("local_file", ""), not settings.get("looping", False)
        return "", "", False

    def show(self, scene: str) -> None:
        file = self._only_file(scene)[1]
        if file and not Path(file).exists():
            raise Problem(f"“{scene}” was not shown, because {Path(file).name} is no longer in its folder.")
        self.call("SetCurrentProgramScene", sceneName=scene)

    def play_once(self, scene: str) -> str:
        """The video source of a scene that only plays a video once, otherwise an empty string."""
        source, _, once = self._only_file(scene)
        return source if once else ""

    def has_ended(self, video: str) -> bool:
        return self.call("GetMediaInputStatus", inputName=video)["mediaState"] == "OBS_MEDIA_STATE_ENDED"

    # ---------- adding scenes ----------

    def _free_name(self, wanted: str) -> str:
        taken = {s["sceneName"] for s in self.call("GetSceneList")["scenes"]}
        taken |= {i["inputName"] for i in self.call("GetInputList")["inputs"]}
        names = itertools.chain([wanted], (f"{wanted} {n}" for n in itertools.count(2)))
        return next(n for n in names if n not in taken)

    def _add(self, name: str, kind: str, settings: dict, behind: str = "", **place) -> str:
        """Make a scene with one source, and optionally another scene behind it. Returns the source's name."""
        scene = self._free_name(name)
        self.call("CreateScene", sceneName=scene)
        try:
            if behind:
                self.call("CreateSceneItem", sceneName=scene, sourceName=behind)
            source = self._free_name(f"{scene} (source)")
            item = self.call("CreateInput", sceneName=scene, inputName=source, inputKind=kind,
                             inputSettings=settings)["sceneItemId"]
            self._place(scene, item, **place)
            if kind == "image_source":
                # OBS reports a width of 0 until the picture has been decoded and rendered once.
                deadline = time.monotonic() + 5
                while True:
                    size = self.call("GetSceneItemTransform", sceneName=scene, sceneItemId=item)["sceneItemTransform"]
                    if size["sourceWidth"]:
                        break
                    if time.monotonic() >= deadline:
                        raise Problem(f"OBS can't open {Path(settings['file']).name}. "
                                      "Save it as JPG or PNG and try again.")
                    time.sleep(0.25)
        except Problem:
            self.call("RemoveScene", sceneName=scene)
            raise
        return source

    def _place(self, scene: str, item: int, box: tuple = FULL, turn: int = 0, fill: bool = False) -> None:
        video = self.call("GetVideoSettings")
        width, height = video["baseWidth"], video["baseHeight"]
        x, y, w, h = box[0] * width, box[1] * height, box[2] * width, box[3] * height
        if turn % 180:
            w, h = h, w   # the box turns together with its picture
        self.call("SetSceneItemTransform", sceneName=scene, sceneItemId=item, sceneItemTransform={
            "alignment": 0, "positionX": x, "positionY": y, "rotation": turn,
            "boundsType": "OBS_BOUNDS_SCALE_OUTER" if fill else "OBS_BOUNDS_SCALE_INNER",
            "boundsAlignment": 0, "boundsWidth": w, "boundsHeight": h,
        })

    def add_picture(self, file: str, over_camera: bool = False) -> None:
        if over_camera and CAMERA not in self.scenes()[0]:
            raise Problem(f"There is no scene called “{CAMERA}” to put the picture over. Add the phone camera first.")
        # OBS resolves relative paths from its own folder, not ours: always hand it an absolute path.
        self._add(Path(file).stem, "image_source", {"file": str(Path(file).resolve())},
                  behind=CAMERA if over_camera else "", box=INSET if over_camera else FULL)

    def add_video(self, file: str, loop: bool = False) -> None:
        # Holding the last frame avoids a black flash before the next scene.
        self._add(Path(file).stem, "ffmpeg_source",
                  {"local_file": str(Path(file).resolve()), "looping": loop, "clear_on_media_end": False},
                  turn=video_turn(file))

    def add_camera(self) -> None:
        if DROIDCAM not in self.call("GetInputKindList")["inputKinds"]:
            raise Problem("OBS doesn't have the DroidCam plugin yet. Install it from droidcam.app/obs, "
                          "restart OBS and try again.")
        source = self._add(CAMERA, DROIDCAM, {}, turn=90, fill=True)   # DroidCam always sends a wide picture
        self.call("OpenInputPropertiesDialog", inputName=source)       # the phone is chosen in OBS's own window

    def turn(self, scene: str) -> None:
        """Turn the picture of a scene by a quarter."""
        items = self.call("GetSceneItemList", sceneName=scene)["sceneItems"]
        if len(items) != 1:
            raise Problem("Only a scene with a single picture can be turned. Switch to the camera first.")
        transform = items[0]["sceneItemTransform"]
        self._place(scene, items[0]["sceneItemId"], turn=int(transform["rotation"] + 90) % 360,
                    fill=transform["boundsType"] == "OBS_BOUNDS_SCALE_OUTER")

    # ---------- picture shape and stream ----------

    def server(self) -> str:
        """The server URL that OBS still has from the last LIVE."""
        service = self.call("GetStreamServiceSettings")
        custom = service["streamServiceType"] == "rtmp_custom"
        return service["streamServiceSettings"].get("server", "") if custom else ""

    def is_upright(self) -> bool:
        video = self.call("GetVideoSettings")
        return video["baseHeight"] > video["baseWidth"]

    def make_upright(self) -> None:
        self.call("SetVideoSettings", baseWidth=1080, baseHeight=1920, outputWidth=1080, outputHeight=1920,
                  fpsNumerator=30, fpsDenominator=1)

    def start_stream(self, server: str, key: str) -> None:
        server, key = server.strip(), key.strip()
        if not server.startswith(("rtmp://", "rtmps://")):
            raise Problem("The server URL has to start with rtmp:// or rtmps://. Copy it from TikTok's LIVE page.")
        if not key or "://" in key:
            raise Problem("The stream key is missing. Copy today's key from TikTok's LIVE page.")
        self.call("SetStreamServiceSettings", streamServiceType="rtmp_custom",
                  streamServiceSettings={"server": server, "key": key, "use_auth": False})
        self.gave_up = self.asked_to_stop = False
        self.call("StartStream")
        self.starting = time.monotonic()

    def stop_stream(self) -> None:
        self.call("StopStream")

    def stream(self) -> tuple[str, int]:
        """off, connecting, sending or reconnecting, and for how many seconds OBS has been sending."""
        status = self.call("GetStreamStatus")
        if status["outputActive"]:
            self.starting, self.sending = 0.0, True
            return "reconnecting" if status["outputReconnecting"] else "sending", status["outputDuration"] // 1000
        if self.starting:
            if not self.gave_up and time.monotonic() - self.starting < 30:
                return "connecting", 0
            self.starting = 0.0
            raise Problem("OBS could not connect to TikTok. Copy today's server URL and key again. "
                          "OBS's own window shows the reason.")
        if self.sending:
            self.sending = False
            if not self.asked_to_stop:
                raise Problem("The LIVE has broken off. OBS's own window shows the reason.")
        return "off", 0
