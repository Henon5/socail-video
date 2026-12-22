"""Live Director: a window with one big button for every scene in OBS, and a button to start the LIVE."""
from __future__ import annotations

import ctypes
import queue
import subprocess
import threading
import time
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox

import websocket

import obs

PICTURES = [("Pictures", "*.jpg *.jpeg *.png *.webp *.gif *.bmp")]
VIDEOS = [("Videos", "*.mp4 *.mov *.m4v *.mkv *.webm *.avi")]

BACK, PANEL, TEXT, DIM = "#16181d", "#2a2f3a", "#f2f3f5", "#9aa1ad"
RED, GREEN, AMBER = "#d92d3a", "#23804a", "#f0b429"
FONT = "Segoe UI"


@dataclass
class State:
    """What OBS is doing, as last seen."""
    status: str = ""
    connected: bool = False
    can_start: bool = False     # OBS is closed, so "Start OBS" makes sense
    scenes: list[str] = field(default_factory=list)
    on_air: str = ""
    upright: bool = True
    stream: str = "off"
    seconds: int = 0
    server: str = ""


class Worker(threading.Thread):
    """Does all the talking to OBS, so that the window never freezes."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.jobs: queue.Queue = queue.Queue()   # functions that are called with the connection
        self.news: queue.Queue = queue.Queue()   # for the window: a State, or a message as text
        self.start_obs = threading.Event()
        self.start_obs.set()                     # one double-click opens both
        self.process: subprocess.Popen | None = None
        self.connection: obs.Obs | None = None
        self.last_contact = 0.0
        self.server = self.on_air = self.back_to = ""
        self.setup_done = False                  # our OBS profile/collection are in place for this connection
        self.video = ""                          # the source on air, if it is a video that plays once
        self.video_since = 0.0

    def run(self) -> None:
        while True:
            try:
                job = self.jobs.get(timeout=0.25)
            except queue.Empty:
                job = None
            done = job is None
            try:
                if self.start_obs.is_set():
                    self.start_obs.clear()
                    self.last_contact = time.monotonic()
                    if not obs.is_running():
                        self.process = obs.start()
                if self.connection is None:
                    self._connect()
                if self.connection:
                    if job:
                        self.news.put("")
                        done = True            # a press that OBS refused is told to the user, not retried
                        job(self.connection)
                    self._look(self.connection)
                elif job:
                    self.jobs.put(job)         # OBS is not there yet: keep the press for when it answers
                    done = True
            except obs.NotReady as wait:
                self.news.put(State(str(wait)))
            except obs.Problem as problem:
                self.news.put(str(problem))
            except (OSError, websocket.WebSocketException, KeyError, ValueError):
                self.connection = None   # OBS was closed, or is still starting
            if job and not done:
                self.jobs.put(job)
                time.sleep(0.25)   # do not spin while OBS is starting

    def _connect(self) -> None:
        starting = self.process is not None and self.process.poll() is None
        if not starting and not obs.is_running():
            self.news.put(State("OBS is closed", can_start=True))
        elif not obs.server_settings().get("server_enabled"):
            self.news.put(State("OBS is open, but its WebSocket server is off. Close OBS, then press Start OBS.",
                                can_start=True))
        else:
            slow = time.monotonic() - self.last_contact > 20
            self.news.put(State(
                "OBS doesn't answer. If it is asking something, answer it there, and choose Normal Mode, "
                "not Safe Mode. Otherwise close OBS, then press Start OBS." if slow else "Waiting for OBS…",
                can_start=slow))
            self.connection = obs.Obs()
            self.server = self.connection.server()
            self.on_air = self.video = ""
            self.setup_done = False
            self.news.put("")

    def _look(self, connection: obs.Obs) -> None:
        """Tell the window what OBS is doing, and leave a video's scene once it has played through."""
        self.last_contact = time.monotonic()
        if not self.setup_done:
            try:
                connection.setup()
            except obs.NotReady:
                raise                            # OBS is still loading: try again on the next look
            except obs.Problem as problem:
                self.news.put(str(problem))      # carry on in the layout OBS already has
            self.setup_done = True
        scenes, on_air = connection.scenes()
        if on_air != self.on_air:
            before, self.on_air = self.on_air, on_air
            video = connection.play_once(on_air)
            if video and not self.video:
                self.back_to = before
            self.video, self.video_since = video, time.monotonic()
        # Right after a switch OBS still reports how the video ended the last time, so wait a second.
        elif self.video and time.monotonic() - self.video_since > 1 and connection.has_ended(self.video):
            self.video = ""
            if self.back_to in scenes:
                connection.show(self.back_to)
        stream, seconds = connection.stream()
        self.news.put(State("OBS is connected", True, False, scenes, on_air, connection.is_upright(),
                            stream, seconds, self.server))


class Window(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Live Director")
        self.configure(bg=BACK, padx="10p", pady="9p")
        self.minsize(self.winfo_pixels("540p"), 0)
        self.columnconfigure(0, weight=1)
        self.seen = State()
        self.scene_buttons: list[tk.Button] = []

        top = tk.Frame(self, bg=BACK)
        top.grid(row=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        self.live = self._label(top, size=15)
        self.live.grid(row=0, column=0, sticky="w")
        self.status = self._label(top, colour=DIM, wraplength="300p", justify="right")
        self.status.grid(row=0, column=1, padx="6p")
        self.open_button = self._button(top, "Start OBS", lambda: self.worker.start_obs.set())
        self.open_button.grid(row=0, column=2)

        self.wide = tk.Frame(self, bg=BACK)
        self.wide.grid(row=1, sticky="ew", pady=("6p", 0))
        self._label(self.wide, "OBS sends a wide picture. TikTok needs an upright one.", colour=AMBER).pack(side="left")
        self._button(self.wide, "Make it upright", lambda: self.do(obs.Obs.make_upright)).pack(side="left", padx="8p")

        self.scene_frame = tk.Frame(self, bg=BACK)   # row 2, filled by _draw_scenes

        tools = tk.Frame(self, bg=BACK)
        tools.grid(row=3, sticky="ew")
        self.tools = [
            self._button(tools, "+ Phone camera", self.add_camera),
            self._button(tools, "+ Picture, full screen", lambda: self.add_pictures(over_camera=False)),
            self._button(tools, "+ Picture over the camera", lambda: self.add_pictures(over_camera=True)),
            self._button(tools, "+ Video, play once", lambda: self.add_videos(loop=False)),
            self._button(tools, "+ Video, loop", lambda: self.add_videos(loop=True)),
            self._button(tools, "Turn this picture 90°", lambda: self.do(lambda o: o.turn(self.seen.on_air))),
        ]
        for i, button in enumerate(self.tools):
            tools.columnconfigure(i % 3, weight=1, uniform="tools")
            button.grid(row=i // 3, column=i % 3, sticky="ew", padx="2p", pady="2p")

        form = tk.Frame(self, bg=BACK)
        form.grid(row=4, sticky="ew", pady=("10p", 0))
        form.columnconfigure(1, weight=1)
        self.server = self._field(form, 0, "Server URL")
        self.key = self._field(form, 1, "Stream key", show="•")
        self.start_button = self._button(self, "Start LIVE", self.start_or_end, size=14)
        self.start_button.grid(row=5, sticky="ew", pady="6p")
        self.message = self._label(self, colour=AMBER, wraplength="510p", justify="left", anchor="nw", height=2)
        self.message.grid(row=6, sticky="ew")

        self.bind("<Key>", self._key)
        # After a click the keys 1 to 9 should switch scenes again, and not end up in the stream key.
        self.bind_class("Button", "<ButtonRelease-1>", lambda _: self.focus_set(), add=True)
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.worker = Worker()
        self.worker.start()
        self._show(State("Looking for OBS…"))
        self._listen()

    # ---------- parts ----------

    def _label(self, parent, text: str = "", size: int = 10, colour: str = TEXT, **more) -> tk.Label:
        return tk.Label(parent, text=text, bg=BACK, fg=colour, font=(FONT, size, "bold"), **more)

    def _button(self, parent, text: str, command, size: int = 10) -> tk.Button:
        return tk.Button(parent, text=text, command=command, font=(FONT, size, "bold"), bg=PANEL, fg=TEXT,
                         activebackground=PANEL, activeforeground=TEXT, disabledforeground="#5b616d",
                         relief="flat", bd=0, padx="8p", pady="5p")

    def _field(self, parent, row: int, text: str, show: str = "") -> tk.Entry:
        self._label(parent, text).grid(row=row, column=0, sticky="w", padx=(0, "8p"))
        entry = tk.Entry(parent, show=show, font=(FONT, 11), bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat")
        entry.grid(row=row, column=1, sticky="ew", ipady="4p", pady="2p")
        self._button(parent, "Paste", lambda: self._paste(entry)).grid(row=row, column=2, padx=("4p", 0))
        return entry

    def _paste(self, entry: tk.Entry) -> None:
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return   # nothing copied, or not text
        entry.delete(0, "end")
        entry.insert(0, text.strip())

    # ---------- what the buttons do ----------

    def do(self, job) -> None:
        self.worker.jobs.put(job)

    def _key(self, event: tk.Event) -> None:
        typing = isinstance(event.widget, tk.Entry)
        if not typing and event.char and event.char in "123456789" and int(event.char) <= len(self.seen.scenes):
            self.show_scene(self.seen.scenes[int(event.char) - 1])

    def show_scene(self, scene: str) -> None:
        self.do(lambda o: o.show(scene))

    def add_camera(self) -> None:
        def job(connection: obs.Obs) -> None:
            connection.add_camera()
            self.worker.news.put("Choose your phone in the window that OBS has just opened, press Activate, then OK.")
        self.do(job)

    def add_pictures(self, over_camera: bool) -> None:
        for file in filedialog.askopenfilenames(parent=self, title="Choose product pictures", filetypes=PICTURES):
            self.do(lambda o, file=file: o.add_picture(file, over_camera))

    def add_videos(self, loop: bool) -> None:
        for file in filedialog.askopenfilenames(parent=self, title="Choose videos", filetypes=VIDEOS):
            self.do(lambda o, file=file: o.add_video(file, loop))

    def start_or_end(self) -> None:
        if self.seen.stream != "off":
            if messagebox.askyesno("Live Director", "End the LIVE?", parent=self):
                self.do(obs.Obs.stop_stream)
        elif self.seen.upright or messagebox.askyesno(
                "Live Director", "OBS sends a wide picture, which TikTok shows small. Start anyway?", parent=self):
            server, key = self.server.get(), self.key.get()
            self.do(lambda o: o.start_stream(server, key))

    def close(self) -> None:
        if self.seen.stream == "off" or messagebox.askyesno(
                "Live Director", "The LIVE goes on in OBS after this window is closed. Close it anyway?", parent=self):
            self.destroy()

    # ---------- what the window shows ----------

    def _listen(self) -> None:
        while not self.worker.news.empty():
            news = self.worker.news.get()
            if isinstance(news, State):
                self._show(news)
            else:
                self.message["text"] = news
        self.after(100, self._listen)

    def _show(self, new: State) -> None:
        old, self.seen = self.seen, new
        self.status["text"] = new.status
        self.open_button["state"] = "normal" if new.can_start else "disabled"
        if new.connected and not new.upright:
            self.wide.grid()
        else:
            self.wide.grid_remove()
        if new.connected and not old.connected and not self.server.get():
            self.server.insert(0, new.server)

        clock = f"{new.seconds // 3600}:{new.seconds // 60 % 60:02}:{new.seconds % 60:02}"
        self.live["text"], self.live["fg"] = {
            "off": ("Not live", DIM),
            "connecting": ("Connecting to TikTok…", AMBER),
            "sending": (f"● Sending to TikTok  {clock}", "#ff5a66"),
            "reconnecting": ("Connection lost, trying again…", AMBER),
        }[new.stream]
        if new.stream == "sending" and old.stream == "connecting":
            self.message["text"] = "OBS is sending. If TikTok's page doesn't show you as LIVE yet, press Go LIVE there."

        for button in self.tools:
            button["state"] = "normal" if new.connected else "disabled"
        self.start_button.configure(
            text="Start LIVE" if new.stream in ("off", "connecting") else "End LIVE",
            bg=RED if new.connected and new.stream == "off" else PANEL,
            state="normal" if new.connected and new.stream != "connecting" else "disabled")

        if new.scenes != old.scenes:
            self._draw_scenes(new.scenes)
        for name, button in zip(new.scenes, self.scene_buttons):
            colour = PANEL if name != new.on_air else GREEN if new.stream == "off" else RED
            button.configure(bg=colour, activebackground=colour)

    def _draw_scenes(self, scenes: list[str]) -> None:
        self.scene_frame.destroy()
        self.scene_frame = tk.Frame(self, bg=BACK)
        self.scene_frame.grid(row=2, sticky="nsew", pady="9p")
        self.scene_buttons = []
        columns = next((c for c in (3, 4, 5) if len(scenes) <= c * c), 6)
        for i, name in enumerate(scenes):
            button = self._button(self.scene_frame, f"{i + 1}  {name}" if i < 9 else name,
                                  lambda name=name: self.show_scene(name), size=12)
            button.configure(wraplength=f"{480 // columns}p", height=2)
            button.grid(row=i // columns, column=i % columns, sticky="nsew", padx="2p", pady="2p")
            self.scene_frame.columnconfigure(i % columns, weight=1, uniform="scenes")
            self.scene_buttons.append(button)


if __name__ == "__main__":
    ctypes.windll.shcore.SetProcessDpiAwareness(1)   # otherwise Windows blurs the text on most laptops
    Window().mainloop()
