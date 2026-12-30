"""
launcher.py - everything the home window (python xm20app.py, python xm20.py home) does, without any window.

The home window is one place to start the apps from. It holds the band's one Bluetooth connection itself (the
hub of xm20/apps/hub.py, run inside this program), so every app it starts reads the band through it and several
can run at once. Each app stays its own program in its own window, exactly as `python xm20.py <command>` starts
it: an app that crashes takes nothing else down.

Three parts:

  APPS        what can be started: one AppInfo per tile
  BandLink    the band, held and shared (or not held, in simulation)
  Launcher    starting, showing, closing the apps, and what they printed

Simulation. The home window NEVER shares a simulated band: through a simulated hub an app started without --sim
takes the fake signal for a real one and would save it as a real session. In simulation mode the band is let go,
and every app is started with --sim and makes its own fake signal. What an app saves from a made-up signal it
marks as simulated, and training leaves such sessions out (focus_model.list_sessions), so collect and collect1 can
be tried in simulation mode too. An AppInfo with sim="blocked" would not be started in simulation; none is now.

Nothing here imports tkinter. The window (xm20/apps/home.py) calls state() and poll() from its own timer.
"""
from __future__ import annotations

import asyncio
import collections
import dataclasses
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time

from . import stream as st
from .paths import ROOT
from .ui import connection_status

GROUPS = ("Beside your work", "Sessions", "Views and games")
OUTPUT_LINES = 200          # the newest lines an app printed, kept while it runs and handed over when it ends
CLOSE_WAIT_S = 6.0          # an app asked to close that is still there after this long counts as not responding
RETRY_S = 3.0               # how often the port is tried again while another hub has it
PROBE_S = 1.0               # how long another hub may take to answer
STOP_WAIT_S = 8.0           # how long BandLink.stop() waits for the band to be let go
RESET_WAIT_S = 15.0         # how long putting the screen's colours back may take


class LauncherError(Exception):
    """Something the user asked for cannot be done. str(error) is one plain sentence for the window to show."""


@dataclasses.dataclass(frozen=True)
class Variant:
    """Another way to start the same app, e.g. the nap recorder's saved naps."""
    label: str                          # on the button: "Saved naps"
    args: tuple = ()                    # added to the command: ("--show",)
    uses_band: bool | None = None       # None: as the app itself


@dataclasses.dataclass(frozen=True)
class AppInfo:
    key: str                            # the command: python xm20.py <key>
    title: str                          # on the tile
    blurb: str                          # one plain line under it
    group: str                          # one of GROUPS
    uses_band: bool = True              # False: started the same with or without a band (breathe)
    sim: str = "ok"                     # "ok": gets --sim in simulation mode; "blocked": not started in simulation
    sim_note: str = ""                  # shown on the tile in simulation mode (why blocked, or what it still saves)
    records: bool = False               # a session that is saved: the window asks before closing it
    variants: tuple = ()                # of Variant


_NO_MODEL = ("The session is saved under the name you type, marked as simulated, and never used for a model. "
             "The name becomes the current person.")

# every app of xm20/cli.py APPS except hub and home
APPS: tuple = (
    AppInfo("focus", "Focus level", "Shows how focused you are right now, as a line that rises and falls.",
            GROUPS[0], sim_note="The made-up readings are added to today's focus log of the name you pick, marked "
                                "as simulated."),
    AppInfo("adapt", "Adaptive room", "Warms the screen and changes the sound when your focus stays low.",
            GROUPS[0], sim_note="Your real screen and sound still change. The session is logged, marked as simulated.",
            variants=(Variant("Demo", ("--demo",), uses_band=False),)),
    AppInfo("switch", "Clench switch", "Hold your jaw clenched for about a second to go to the next tab.",
            GROUPS[0], sim_note="No keys are pressed. The clenches are logged, marked as simulated.",
            variants=(Variant("Dry run", ("--dry-run",)),)),
    AppInfo("collect", "Calibration", "Teaches the toolkit your focus: short focus and relax blocks, about 5 minutes.",
            GROUPS[1], sim_note=_NO_MODEL, records=True),
    AppInfo("collect1", "Letter task calibration", "A longer calibration: one steady letter task, about 22 minutes.",
            GROUPS[1], sim_note=_NO_MODEL, records=True),
    AppInfo("nap", "Nap recorder", "Records a nap, finds when you fell asleep and wakes you with an alarm.",
            GROUPS[1], sim_note="The nap is still saved, marked as simulated.", records=True,
            variants=(Variant("Saved naps", ("--show",), uses_band=False),)),
    AppInfo("breathe", "Breathing break", "A few minutes of slow, paced breathing. No band needed.",
            GROUPS[1], uses_band=False),
    AppInfo("viewer", "Signal viewer", "The band's live signal and brainwaves. Also the place to check the contact.",
            GROUPS[2]),
    AppInfo("nap_viewer", "Live sleep view", "The live signal with a sleep stage guess. Nothing is saved.",
            GROUPS[2]),
    AppInfo("drone", "Focus drone", "A drone that flies higher the more you focus.",
            GROUPS[2]),
    AppInfo("flappy", "Flappy Bird", "Clench your jaw to flap.",
            GROUPS[2]),
)
_BY_KEY = {a.key: a for a in APPS}


def app(key) -> AppInfo:
    """The AppInfo of one command. KeyError for a command that has no tile."""
    return _BY_KEY[key]


@dataclasses.dataclass
class BandState:
    """The band as the home window shows it. Made new on every BandLink.state() call."""
    mode: str                           # "own": this program holds and shares the band
    #                                     "other": another hub (python xm20.py hub) already shares it
    #                                     "sim": simulation mode, no band held
    #                                     "off": not started, or stopped
    text: str                           # one line, in the words of xm20.ui.connection_status
    level: str                          # "good" | "weak" | "bad" | "idle": the window picks the colour
    connected: bool = False             # samples are arriving
    contact: str | None = None          # "good" | "weak" | "off", from the signal itself; None when not known
    band: str | None = None             # the band's address
    seeking: str | None = None          # the saved band being looked for
    in_range: tuple = ()                # of (address, rssi, named): bands seen while searching
    readers: int | None = None          # apps reading through this program's hub; None when it is not ours
    simulated: bool = False             # mode "other" only: that hub shares a simulated band
    detail: str = ""                    # a longer sentence when there is something to explain, else ""


class BandLink:
    """The band's one connection, held by this program and shared on the hub's port.

      band = BandLink()
      band.start()                # returns at once; the hub runs in its own thread
      band.state()                # a BandState, cheap: call it twice a second from the window's timer
      band.switch_band()          # forget the saved band and take the next nearest (the viewer's N)
      band.stop()                 # lets go of the band; start() takes it again

    When the port is already taken, another hub is running (`python xm20.py hub` in a terminal): the state is
    mode "other", read from that hub's own status, and start() is tried again every few seconds by state() so
    this program takes over once the other hub closes.

    hub_factory: for tests only, a function (port) -> Hub. Tests must pass one that builds Hub(sim=True, ...) on a
    free port: the default builds the real thing, which searches for the real band over Bluetooth.

    settled: False for the moment after start() in which it is not yet known whether another hub is running.
    sim: set by Launcher in simulation mode; state() then says "sim" instead of "off" while stopped."""

    def __init__(self, port=None, hub_factory=None):
        self.port = port or st.HUB_PORT
        self.sim = False
        self._factory = hub_factory or _real_hub
        self._session = None                # the running _Session, None when stopped
        self._last = None                   # the newest session's thread, which may still be letting go of the band

    @property
    def settled(self) -> bool:
        session = self._session
        return session is None or session.settled.is_set()

    def start(self):
        self.sim = False
        if self._session is None:
            self._session = _Session(self.port, self._factory, self._last)
            self._last = self._session.thread

    def stop(self, wait=True):
        """wait: come back only once the band has been let go (up to STOP_WAIT_S), else at once."""
        session, self._session = self._session, None
        if session is not None:
            session.stopping.set()
        if wait and self._last is not None:
            self._last.join(STOP_WAIT_S)

    def state(self) -> BandState:
        session = self._session
        if session is None:
            if self.sim:
                return BandState("sim", "SIMULATION   the band is not used", "idle")
            return BandState("off", "NOT CONNECTED   the band is not in use", "idle")
        hub = session.hub
        if hub is not None:
            return self._own(hub)
        if session.settled.is_set():
            return self._other(session)
        return BandState("own", "NOT CONNECTED   starting", "idle")

    @staticmethod
    def _own(hub):
        s = hub.stream
        for _ in range(3):
            try:
                text, _, connected, contact = connection_status(s)
                break
            except (IndexError, RuntimeError):          # the band's thread emptied or changed the signal meanwhile
                continue
        else:
            text, connected, contact = f"NOT CONNECTED   {s.status}", False, None
        level = contact if connected and contact in ("good", "weak") else "bad"
        return BandState("own", text, level, connected, contact if connected else None, s.band, s.seeking,
                         _bands(s.in_range), len(hub.clients))

    @staticmethod
    def _other(session):
        info = session.other
        if info is None:
            return BandState("other", "NOT CONNECTED   the connection to the band is blocked", "bad",
                             detail=f"The band cannot be shared with the apps: {session.why}")
        status, band = info.get("status", ""), info.get("band")
        connected = status in ("streaming", "sim")
        if band == "simulation":
            return BandState("other", "SIMULATED BAND   shared by another hub", "idle", connected, simulated=True,
                             detail="A hub in another terminal is sharing a made-up signal. Close it to use the "
                                    "real band.")
        return BandState("other", "CONNECTED   through another hub" if connected else f"NOT CONNECTED   {status}",
                         "good" if connected else "bad", connected, None, band, info.get("seeking"),
                         _bands({a: (rssi, named) for a, rssi, named in info.get("in_range", [])}),
                         detail="Another hub already holds the band and shares it. The apps read the band through "
                                "it, and this window takes over when it closes.")

    def switch_band(self):
        """Through another hub, that hub is asked to switch, as the viewer's N does."""
        session = self._session
        if session is None:
            return
        if session.hub is not None:
            session.hub.stream.switch_band()
        elif session.other is not None:
            threading.Thread(target=_ask_hub, args=(self.port, b"switch"), daemon=True).start()


def _real_hub(port):
    from .apps.hub import Hub
    return Hub(sim=False, port=port, quiet=True)


def _bands(in_range):
    """{address: (rssi, named)} as BandState.in_range, the nearest first."""
    return tuple(sorted(((a, rssi, named) for a, (rssi, named) in in_range.items()), key=lambda b: -b[1]))


def _ask_hub(port, command=None):
    """The status of the hub on this port, over a connection closed again at once; None when nothing there answers
    like a hub. command: also sent to it."""
    try:
        with socket.create_connection((st.HUB_HOST, port), timeout=PROBE_S) as sk, sk.makefile("rb") as f:
            end = time.monotonic() + PROBE_S
            while time.monotonic() < end:
                head = f.read(3)
                if len(head) < 3 or head[:1] not in (b"I", b"B"):
                    return None
                payload = f.read(int.from_bytes(head[1:3], "big"))
                if head[:1] == b"I":
                    info = json.loads(payload.decode("utf-8"))
                    if command:
                        sk.sendall(st.hub_frame(b"C", command))
                        sk.shutdown(socket.SHUT_WR)         # then read until the hub hangs up: closing with unread
                        while time.monotonic() < end and f.read1(4096):       # bytes could lose the command
                            pass
                    return info if isinstance(info, dict) else None
    except (OSError, ValueError):
        pass
    return None


class _Session:
    """One BandLink.start() until its stop(): a thread that serves the hub, or watches the one that has the port."""

    def __init__(self, port, factory, before):
        self.port, self.factory, self.before = port, factory, before
        self.stopping = threading.Event()
        self.settled = threading.Event()    # own or other: known
        self.hub = None                     # ours, while it serves
        self.other = None                   # the status of the hub that has the port
        self.why = ""                       # why ours does not serve
        self.thread = threading.Thread(target=self._run, daemon=True, name="band link")
        self.thread.start()

    def _run(self):
        if self.before is not None:         # the session before this one may still be letting go of the band
            self.before.join()
        while not self.stopping.is_set():
            hub = None
            try:
                hub = self.factory(self.port)
                asyncio.run(self._serve(hub))
                self.why = hub.failed or "the hub stopped"
            except Exception as e:  # noqa: BLE001 - whatever it is, say it and try again
                self.why = f"{type(e).__name__}: {e}"
            finally:
                self.hub = None
                thread = getattr(getattr(hub, "stream", None), "_thread", None)
                if thread is not None:      # a connection attempt under way cannot be cut short
                    thread.join(20)
            if self.stopping.is_set():
                return
            self.other = _ask_hub(self.port)
            self.settled.set()
            self.stopping.wait(RETRY_S)

    async def _serve(self, hub):
        task = asyncio.ensure_future(hub.serve())
        while not task.done():
            if self.hub is None and hub.ready.is_set() and not hub.failed:
                self.hub, self.other = hub, None
                self.settled.set()
            if self.stopping.is_set():
                hub.stop(asyncio.get_running_loop())
            await asyncio.wait([task], timeout=0.05)
        await task


@dataclasses.dataclass
class Running:
    """One app that is running now."""
    key: str
    label: str | None                   # the Variant's label, None for the plain app
    sim: bool                           # started with --sim
    pid: int
    started: float                      # time.time()
    closing_since: float | None = None  # when stop() asked it to close
    output: collections.deque = dataclasses.field(default_factory=lambda: collections.deque(maxlen=OUTPUT_LINES))

    @property
    def not_responding(self) -> bool:
        """Asked to close CLOSE_WAIT_S ago and still running: the window then offers kill()."""
        return self.closing_since is not None and time.time() - self.closing_since > CLOSE_WAIT_S


@dataclasses.dataclass
class Ended:
    """One app that has ended, from Launcher.poll()."""
    key: str
    label: str | None
    returncode: int
    seconds: float                      # how long it ran
    asked: bool                         # stop() or kill() ended it, not the app itself or its own window
    killed: bool                        # kill() ended it
    tail: tuple = ()                    # the last lines it printed, newest last

    @property
    def failed(self) -> bool:
        """It ended by itself with an error: the window shows the tail."""
        return self.returncode != 0 and not self.asked


class Launcher:
    """Starts the apps as their own programs and keeps track of them.

      launcher = Launcher(BandLink())
      launcher.band.start()
      launcher.start("focus")                 # -> Running; LauncherError says why not, in plain words
      launcher.start("nap", "Saved naps")     # a Variant, by its label
      launcher.poll()                         # -> [Ended, ...] since the last call; from the window's timer
      launcher.running()                      # {key: Running}
      launcher.show("focus")                  # bring its window to the front
      launcher.stop("focus")                  # ask it to close, as a click on its X does; returns at once
      launcher.kill("focus")                  # only for one that does not respond
      launcher.close()                        # close every app, then let go of the band (blocks a few seconds)

    One of each app at a time: start() of a running app raises LauncherError (the window offers show() instead).

    Simulation mode: see the module notes. set_sim() only works while no app is running (sim_lock() says why
    not); while another hub shares a simulated band the mode is on and cannot be turned off.

    command: for tests only, a function (info, variant_or_None, sim) -> the argv list to run instead of the real
    app. Tests must never start a real app: the apps write into data/ and models/."""

    def __init__(self, band, command=None, python=None):
        self.band = band
        self.command = command
        self.python = python or sys.executable
        self._sim = False
        self._apps = {}                     # key -> _Child
        self._ended = []                    # for the next poll()
        self._resets = []                   # threads putting the screen's colours back

    @property
    def sim(self) -> bool:
        return self._sim or self._forced_sim()

    def _forced_sim(self):
        state = self.band.state()
        return state.mode == "other" and state.simulated

    def sim_lock(self) -> str | None:
        """Why the simulation switch cannot be changed right now (one sentence), or None when it can."""
        self._reap()
        if self._apps:
            return "Close the running apps first."
        if self._forced_sim():
            return "Another hub is sharing a simulated band: close that hub first."
        return None

    def set_sim(self, on):
        """Turn simulation mode on (lets go of the band) or off (takes it again). LauncherError when locked."""
        on = bool(on)
        if on == self.sim:
            return
        why = self.sim_lock()
        if why:
            raise LauncherError(why)
        self._sim = on
        if on:
            self.band.stop(wait=False)      # nothing needs the band now, so the window need not wait for it
            self.band.sim = True
        else:
            self.band.start()

    @staticmethod
    def _find(key, variant):
        """(AppInfo, Variant or None, uses the band). KeyError for a key or label that does not exist."""
        info = app(key)
        if variant is None:
            return info, None, info.uses_band
        for v in info.variants:
            if v.label == variant:
                return info, v, info.uses_band if v.uses_band is None else v.uses_band
        raise KeyError(f"{key}: {variant}")

    def can_start(self, key, variant=None) -> tuple:
        """(True, "") or (False, why not in one sentence): running already, or blocked in simulation mode."""
        info, _, uses_band = self._find(key, variant)
        self._reap()
        if key in self._apps:
            return False, f"{info.title} is already running."
        if uses_band and self.sim and info.sim == "blocked":
            return False, info.sim_note
        if uses_band and not getattr(self.band, "settled", True):
            # until then a simulated hub elsewhere could be taken for the real band
            return False, "Still getting the band ready. Try again in a moment."
        return True, ""

    def argv(self, key, variant=None) -> list:
        """The command start() would run now, e.g. [python, "-u", "-m", "xm20", "focus", "--sim"]."""
        info, v, uses_band = self._find(key, variant)
        return self._argv(info, v, uses_band and self.sim and info.sim == "ok")

    def _argv(self, info, variant, sim):
        if self.command is not None:
            return list(self.command(info, variant, sim))
        return [self.python, "-u", "-m", "xm20", info.key, *(variant.args if variant else ()),
                *(["--sim"] if sim else [])]

    def _popen(self, argv, **kw):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}      # the apps print characters cp1252 does not have
        port = getattr(self.band, "port", None)
        if port:
            env["XM20_HUB_PORT"] = str(port)
        return subprocess.Popen(argv, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **kw)

    def start(self, key, variant=None) -> Running:
        ok, why = self.can_start(key, variant)
        if not ok:
            raise LauncherError(why)
        info, v, uses_band = self._find(key, variant)
        sim = uses_band and self.sim and info.sim == "ok"
        started = time.time()
        try:
            proc = self._popen(self._argv(info, v, sim), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as e:
            raise LauncherError(f"{info.title} could not be started: {e.strerror or e}") from e
        child = _Child(proc, Running(key, v.label if v else None, sim, proc.pid, started))
        self._apps[key] = child
        return child.running

    def running(self) -> dict:
        self._reap()
        return {key: child.running for key, child in self._apps.items()}

    def show(self, key) -> bool:
        child = self._apps.get(key)
        if child is None or child.proc.poll() is not None:
            return False
        return _to_front(child.running)

    def stop(self, key):
        """Nothing happens when the app is not running (any more)."""
        child = self._apps.get(key)
        if child is None or child.proc.poll() is not None:
            return
        child.asked = True
        if child.running.closing_since is None:
            child.running.closing_since = time.time()
        child.told.clear()                  # asked again: tell its windows again
        child.ask_to_close()

    def kill(self, key):
        child = self._apps.get(key)
        if child is None or child.proc.poll() is not None:
            return
        child.asked = child.killed = True
        child.proc.kill()
        if key == "adapt":                  # it had no chance to put the screen's colours back itself
            thread = threading.Thread(target=self._reset_screen, args=(child.proc,), daemon=True)
            self._resets.append(thread)
            thread.start()

    def _reset_screen(self, killed):
        try:
            killed.wait(5)
            if not _screen_left_changed():
                return                      # it never touched the screen: a reset now would only flatten the colours
            argv = self._argv(app("adapt"), Variant("Reset screen", ("--reset-screen",), uses_band=False), False)
            proc = self._popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                proc.wait(RESET_WAIT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
        except (OSError, subprocess.TimeoutExpired):
            pass                            # adapt itself puts them back the next time it starts

    def _reap(self):
        for key, child in list(self._apps.items()):
            code = child.proc.poll()
            if code is None:
                if child.asked and not child.killed:
                    child.ask_to_close()    # a window that was not there yet when stop() was called
                continue
            del self._apps[key]
            child.reader.join(0.3)          # the last lines; not longer, a helper it left behind may hold the pipe
            r = child.running
            self._ended.append(Ended(key, r.label, code, time.time() - r.started, child.asked, child.killed,
                                     tuple(r.output)))

    def poll(self) -> list:
        self._reap()
        ended, self._ended = self._ended, []
        return ended

    def close(self, wait_s=CLOSE_WAIT_S):
        for key in list(self._apps):
            self.stop(key)
        self._wait_for_all(wait_s)
        for key in list(self._apps):
            self.kill(key)
        self._wait_for_all(5.0)
        for thread in self._resets:
            thread.join(RESET_WAIT_S + 5)
        self.band.stop()

    def _wait_for_all(self, seconds):
        end = time.monotonic() + seconds
        while self.running() and time.monotonic() < end:
            time.sleep(0.05)


def _screen_left_changed():
    """Whether adapt was stopped with the screen's colours changed. It saves the screen's own colours to a file just
    before its first change and removes the file when it has put them back. Without the file, `adapt --reset-screen`
    writes plain colours instead, which would undo a monitor's own colour calibration for nothing."""
    from .screen import BACKUP_PATH
    return os.path.exists(BACKUP_PATH)


class _Child:
    """The process behind one Running."""

    def __init__(self, proc, running):
        self.proc, self.running = proc, running
        self.asked = self.killed = False
        self.told = set()                   # windows already asked to close
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            with self.proc.stdout as out:
                for line in out:
                    self.running.output.append(line.rstrip("\r\n"))
        except (OSError, ValueError):
            pass

    def ask_to_close(self):
        if sys.platform != "win32":
            if not self.told:
                self.told.add("signal")
                self.proc.send_signal(signal.SIGTERM)
            return
        for hwnd in _windows(self.running):
            if hwnd not in self.told:       # once each: a second one could close what the app opens on closing
                self.told.add(hwnd)
                _win().user32.PostMessageW(hwnd, 0x0010, 0, 0)         # WM_CLOSE, what a click on the X sends


# ---------------------------------------------------------------- the apps' windows (Windows only)
_api = None


def _win():
    """user32 and kernel32 with their argument types, as this module's own copies."""
    global _api
    if _api is None:
        import ctypes
        import types
        from ctypes import wintypes as w

        class Entry(ctypes.Structure):      # PROCESSENTRY32W
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD),
                        ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD),
                        ("priority", w.LONG), ("flags", w.DWORD), ("exe", w.WCHAR * 260)]

        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        enum_proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        for lib, name, result, args in (
                (user32, "EnumWindows", w.BOOL, (enum_proc, w.LPARAM)),
                (user32, "GetWindowThreadProcessId", w.DWORD, (w.HWND, ctypes.POINTER(w.DWORD))),
                (user32, "IsWindowVisible", w.BOOL, (w.HWND,)),
                (user32, "IsIconic", w.BOOL, (w.HWND,)),
                (user32, "GetWindow", w.HWND, (w.HWND, w.UINT)),
                (user32, "GetWindowRect", w.BOOL, (w.HWND, ctypes.POINTER(w.RECT))),
                (user32, "PostMessageW", w.BOOL, (w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
                (user32, "ShowWindowAsync", w.BOOL, (w.HWND, ctypes.c_int)),
                (user32, "SetForegroundWindow", w.BOOL, (w.HWND,)),
                (kernel32, "CreateToolhelp32Snapshot", w.HANDLE, (w.DWORD, w.DWORD)),
                (kernel32, "Process32FirstW", w.BOOL, (w.HANDLE, ctypes.POINTER(Entry))),
                (kernel32, "Process32NextW", w.BOOL, (w.HANDLE, ctypes.POINTER(Entry))),
                (kernel32, "OpenProcess", w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)),
                (kernel32, "GetProcessTimes", w.BOOL, (w.HANDLE,) + (ctypes.POINTER(w.FILETIME),) * 4),
                (kernel32, "CloseHandle", w.BOOL, (w.HANDLE,))):
            f = getattr(lib, name)
            f.restype, f.argtypes = result, args
        _api = types.SimpleNamespace(ctypes=ctypes, w=w, Entry=Entry, enum_proc=enum_proc, user32=user32,
                                     kernel32=kernel32)
    return _api


def _windows(running):
    """The visible top-level windows of one app. Hidden ones (Tk keeps some) are not the user's to close. When the
    process itself has none, those of its child processes: in a virtual environment python.exe only starts the
    real Python."""
    api = _win()
    by_pid = collections.defaultdict(list)

    def each(hwnd, _):
        if api.user32.IsWindowVisible(hwnd):
            pid = api.w.DWORD()
            api.user32.GetWindowThreadProcessId(hwnd, api.ctypes.byref(pid))
            by_pid[pid.value].append(hwnd)
        return True

    api.user32.EnumWindows(api.enum_proc(each), 0)
    if running.pid in by_pid:
        return by_pid[running.pid]
    return [hwnd for pid in _descendants(running) for hwnd in by_pid.get(pid, ())]


def _descendants(running):
    """Process ids started by the app, directly or not."""
    api = _win()
    children = collections.defaultdict(list)
    snap = api.kernel32.CreateToolhelp32Snapshot(0x2, 0)               # TH32CS_SNAPPROCESS
    entry = api.Entry(dwSize=api.ctypes.sizeof(api.Entry))
    more = api.kernel32.Process32FirstW(snap, api.ctypes.byref(entry))
    while more:
        children[entry.parent].append(entry.pid)
        more = api.kernel32.Process32NextW(snap, api.ctypes.byref(entry))
    api.kernel32.CloseHandle(snap)
    out, todo = [], [running.pid]
    while todo:
        for pid in children.pop(todo.pop(), ()):
            # Windows reuses process ids: an older program may name this id as its long-gone parent
            if _created(pid) >= running.started - 1:
                out.append(pid)
                todo.append(pid)
    return out


def _created(pid):
    """When a process started (time.time()), 0 when it cannot be asked."""
    api = _win()
    handle = api.kernel32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return 0.0
    times = [api.w.FILETIME() for _ in range(4)]
    ok = api.kernel32.GetProcessTimes(handle, *map(api.ctypes.byref, times))
    api.kernel32.CloseHandle(handle)
    ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime   # 100 ns since 1601
    return ticks / 1e7 - 11644473600 if ok else 0.0


def _to_front(running):
    """Bring the app's main window (its largest that belongs to no other) to the front. False without a window."""
    if sys.platform != "win32":
        return False
    api = _win()

    def area(hwnd):
        r = api.w.RECT()
        api.user32.GetWindowRect(hwnd, api.ctypes.byref(r))
        return (r.right - r.left) * (r.bottom - r.top)

    windows = _windows(running)
    windows = [h for h in windows if not api.user32.GetWindow(h, 4)] or windows        # GW_OWNER
    if not windows:
        return False
    hwnd = max(windows, key=area)
    if api.user32.IsIconic(hwnd):
        api.user32.ShowWindowAsync(hwnd, 9)                             # SW_RESTORE; Async: never waits on a hung app
    api.user32.SetForegroundWindow(hwnd)
    return True
