"""
xm20.py switch - hands-free switching: hold a jaw clench for about a second and the next tab comes up.

  python xm20.py switch                    # a long clench presses Ctrl+Tab in the window in front
  python xm20.py switch --keys alt+tab     # any combination: ctrl+pagedown, alt+tab, win+tab, ctrl+shift+tab ...
  python xm20.py switch --at-hold          # switch as soon as the clench is long enough, not when it is let go
  python xm20.py switch --dry-run          # show and log the clenches, press nothing (to try it out first)
  python xm20.py switch --min 0.8 --max 2.5    # how long a clench must be held, in seconds
  python xm20.py switch --sim              # simulated band with some long clenches; keys are never pressed

A small window stays on top in the corner without ever taking the keyboard, so the keys go to the window you
are working in. Its top bar is the clench strength (the white line is where a clench starts), its lower bar how
long the clench has been held, with the green stretch being long enough. Clench, hold, let go: the window
flashes green and the keys are pressed. Short clenches (chewing, talking) and very long ones (yawns) do nothing.
Pause stops it; - and + set the sensitivity (higher needs a harder clench), which is remembered.

To run it beside another app (focus, adapt, the viewer), start `python xm20.py hub` first: the band takes one
connection, and the hub shares it. Without a hub the switch takes the band itself.

Every clench of 0.3 s or more goes to data/switch_log.csv, switched or not and why, to tune the thresholds
on the real band. Windows only presses the keys in programs not running as administrator (unless this one is).
"""
import json
import os
import queue
import sys
import time
import tkinter as tk

from xm20 import clench_switch as cs
from xm20.paths import DATA_DIR
from xm20.stream import XM20Stream
from xm20.ui import BG, FG, DIM, PANEL, GREEN, ORANGE, RED, BLUE, GREY, FONT, connection_status, fine_timer, ui_scale

SETTINGS = os.path.join(DATA_DIR, "switch_settings.json")
TICK_MS = 30
FLASH_S = 0.6
SENS_MIN, SENS_MAX = 0.3, 3.0


def arg(flag, default, cast=float):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1:
        try:
            return cast(sys.argv[sys.argv.index(flag) + 1])
        except ValueError:
            return default
    return default


def load_settings(path=None):
    try:
        with open(path or SETTINGS, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_settings(d, path=None):
    try:
        os.makedirs(os.path.dirname(path or SETTINGS), exist_ok=True)
        with open(path or SETTINGS, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
    except OSError:
        pass


def no_activate(win):
    """Windows: the window never takes the keyboard, not even when clicked, so the keys the switch presses go
    to the window the person is working in."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = int(win.wm_frame(), 16)
        user32 = ctypes.windll.user32
        get = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        put = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        put(hwnd, -20, get(hwnd, -20) | 0x08000000)          # GWL_EXSTYLE |= WS_EX_NOACTIVATE
    except Exception:  # noqa: BLE001 - only a nicety: the person then clicks back into their window
        pass


class SwitchApp(tk.Tk):
    def __init__(self, sim=False, keys="ctrl+tab", mode="release", dry_run=False, min_s=cs.MIN_S,
                 max_s=cs.MAX_S, seconds=None, log_path=None, settings_path=None, stream=None, hidden=False):
        super().__init__()
        if hidden:
            self.withdraw()                                   # tests: never shown
        self.sim, self.keys_text, self.mode = sim, keys, mode
        self.vks = cs.parse_keys(keys)
        self.send = not (dry_run or sim)
        self.log_path, self.settings_path = log_path, settings_path
        self.settings = load_settings(settings_path)
        self.det = cs.LongClench(min_s=min_s, max_s=max_s, mode=mode)
        self.chunks = queue.Queue()
        self.stream = stream or XM20Stream(sim=sim, sensitivity=float(self.settings.get("sensitivity", 1.0)))
        if sim:
            self.stream.sim_long_share = 0.5
            self.stream.sim_clench_every = (5.0, 10.0)
        self.stream.on_chunk_cb = lambda t, r, _b: self.chunks.put((t, r))
        self.paused = False
        self.counts = {}
        self.flash_until = 0.0
        self.last_text = "hold a clench for about a second"
        self.t_end = time.time() + seconds if seconds else None
        self.closing = False
        self._build()
        if stream is None:
            self.stream.start()
        self.after(TICK_MS, self.tick)

    # ------------------------------------------------------------ window
    def _build(self):
        fine_timer()
        k = self.k = ui_scale(self)
        self.title("XM20 switch")
        self.configure(bg=BG)
        self.attributes("-topmost", True)
        try:
            self.attributes("-toolwindow", True)              # no task bar button, small title bar
        except tk.TclError:
            pass
        self.resizable(False, False)
        what = f"long clench  →  {cs.pretty_keys(self.keys_text)}"
        if not self.send:
            what += "   (simulation: no keys)" if self.sim else "   (dry run: no keys)"
        tk.Label(self, text=what, bg=BG, fg=FG, font=(FONT, 10, "bold"), anchor="w").pack(fill="x", padx=10,
                                                                                         pady=(8, 0))
        self.conn = tk.Label(self, text="connecting...", bg=BG, fg=DIM, font=(FONT, 9), anchor="w")
        self.conn.pack(fill="x", padx=10)
        self.cw, self.ch = int(320 * k), int(62 * k)
        self.canvas = tk.Canvas(self, width=self.cw, height=self.ch, bg=BG, highlightthickness=0)
        self.canvas.pack(padx=10, pady=(4, 0))
        self._draw_static()
        self.result = tk.Label(self, text=self.last_text, bg=BG, fg=DIM, font=(FONT, 10), anchor="w")
        self.result.pack(fill="x", padx=10, pady=(2, 0))
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", padx=10, pady=(4, 8))
        btn = dict(bg=PANEL, fg=FG, activebackground=GREY, activeforeground=FG, relief="flat", font=(FONT, 9),
                   padx=8, takefocus=0)
        self.pause_btn = tk.Button(row, text="Pause", command=self.toggle_pause, width=7, **btn)
        self.pause_btn.pack(side="left")
        tk.Button(row, text="−", command=lambda: self.nudge(-0.1), width=2, **btn).pack(side="left", padx=(10, 0))
        self.sens = tk.Label(row, text="", bg=BG, fg=DIM, font=(FONT, 9), width=9)
        self.sens.pack(side="left")
        tk.Button(row, text="+", command=lambda: self.nudge(0.1), width=2, **btn).pack(side="left")
        tk.Button(row, text="Quit", command=self.close, width=6, **btn).pack(side="right")
        self._show_sens()
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"+{sw - w - int(24 * k)}+{sh - h - int(90 * k)}")    # bottom right, above the task bar
        self.protocol("WM_DELETE_WINDOW", self.close)
        no_activate(self)

    def _x(self, frac):
        return int(self.cw * min(max(frac, 0.0), 1.0))

    def _draw_static(self):
        c, k = self.canvas, self.k
        self.meter_y = (int(4 * k), int(20 * k))
        self.hold_y = (int(34 * k), int(50 * k))
        y0, y1 = self.meter_y
        c.create_rectangle(0, y0, self.cw, y1, fill=PANEL, outline="")
        self.meter = c.create_rectangle(0, y0, 0, y1, fill=GREEN, outline="")
        x = self._x(cs.START / 1.5)
        c.create_line(x, y0 - 3, x, y1 + 3, fill=FG, width=max(2, int(2 * k)))
        y0, y1 = self.hold_y
        top_s = self.det.max_s + 0.5
        self.hold_scale = top_s
        c.create_rectangle(0, y0, self.cw, y1, fill=PANEL, outline="")
        c.create_rectangle(self._x(self.det.min_s / top_s), y0, self._x(self.det.max_s / top_s), y1,
                           fill="#1d4d36", outline="")
        self.holdbar = c.create_rectangle(0, y0, 0, y1, fill=BLUE, outline="")
        for s in (self.det.min_s, self.det.max_s):
            c.create_text(self._x(s / top_s), y1 + int(2 * k), text=f"{s:g} s", fill=DIM, anchor="n",
                          font=(FONT, 7))

    def _show_sens(self):
        self.sens.config(text=f"sens {self.stream.sensitivity:.1f}")

    def nudge(self, d):
        self.stream.sensitivity = round(min(SENS_MAX, max(SENS_MIN, self.stream.sensitivity + d)), 2)
        self.settings["sensitivity"] = self.stream.sensitivity
        save_settings(self.settings, self.settings_path)
        self._show_sens()

    def toggle_pause(self):
        self.paused = not self.paused
        self.pause_btn.config(text="Resume" if self.paused else "Pause")
        self.det.feed(time.time(), 0.0, ok=False)

    # ------------------------------------------------------------ every tick
    def source(self):
        return "sim" if self.sim else "hub" if self.stream.via_hub else "band"

    def handle(self, ev):
        """A clench has ended (or, in hold mode, become long enough)."""
        if ev["result"] == "switch" or ev["held_s"] >= cs.LOG_MIN_S:
            self.counts[ev["result"]] = self.counts.get(ev["result"], 0) + 1
        sent = False
        if ev["result"] == "switch":
            if self.send:
                sent = cs.send_keys(self.vks)
            self.flash_until = time.time() + FLASH_S
            self.last_text = f"held {ev['held_s']:.1f} s  →  " + (
                "switched" if sent else "would switch" if not self.send else "keys refused by Windows")
        elif ev["held_s"] >= cs.LOG_MIN_S:
            self.last_text = {"too short": f"held {ev['held_s']:.1f} s: too short",
                              "too long": f"held {ev['held_s']:.1f} s: too long, ignored",
                              "after a switch": "too soon after the last switch"}[ev["result"]]
        if ev["held_s"] >= cs.LOG_MIN_S:
            cs.log_clench(ev, sent, self.mode, self.keys_text, self.source(), self.log_path)
        return sent

    def tick(self):
        if self.closing:
            return
        now = time.time()
        if self.t_end and now >= self.t_end:
            self.close()
            return
        text, col, connected, contact = connection_status(self.stream)
        # A clench only starts on a signal from the skin. Once started, only the connection matters: a long hard
        # clench is itself big enough for the contact check to call it "off skin", and would cut itself short.
        ok = connected and not self.paused and (contact != "off" or self.det.t0 is not None)
        if self.stream.via_hub:
            text += "   via the hub"
        self.conn.config(text=text, fg=col)
        try:
            while True:
                t, ratio = self.chunks.get_nowait()
                ev = self.det.feed(t, ratio, ok)
                if ev:
                    self.handle(ev)
        except queue.Empty:
            pass
        try:
            while True:
                self.stream.events.get_nowait()             # nobody else reads them here
        except queue.Empty:
            pass
        self.draw(now, ok)
        self.after(TICK_MS, self.tick)

    def draw(self, now, ok):
        c = self.canvas
        lvl = self.stream.clench_level if ok else 0.0
        y0, y1 = self.meter_y
        c.coords(self.meter, 0, y0, self._x(lvl / 1.5), y1)
        c.itemconfigure(self.meter, fill=RED if lvl >= cs.START else ORANGE if lvl >= cs.HOLD else GREEN)
        held = self.det.held()
        y0, y1 = self.hold_y
        c.coords(self.holdbar, 0, y0, self._x(held / self.hold_scale), y1)
        flashing = now < self.flash_until
        colour = (GREEN if flashing else GREY if self.det.blocked else
                  ORANGE if held > self.det.max_s else GREEN if held >= self.det.min_s else BLUE)
        c.itemconfigure(self.holdbar, fill=colour)
        c.configure(bg="#174d34" if flashing else BG)
        if self.paused:
            self.result.config(text="paused", fg=DIM)
        else:
            self.result.config(text=self.last_text, fg=GREEN if flashing else DIM)

    def close(self):
        if not self.closing:
            self.closing = True
            self.withdraw()
            self.after(0, self.quit)


def main():
    keys = arg("--keys", "ctrl+tab", str)
    try:
        cs.parse_keys(keys)
    except ValueError as e:
        print(f"--keys: {e}")
        return 2
    min_s = arg("--min", cs.MIN_S)
    max_s = max(min_s + 0.3, arg("--max", cs.MAX_S))
    app = SwitchApp(sim="--sim" in sys.argv, keys=keys, mode="hold" if "--at-hold" in sys.argv else "release",
                    dry_run="--dry-run" in sys.argv, min_s=min_s, max_s=max_s, seconds=arg("--seconds", None))
    try:
        app.mainloop()
    except KeyboardInterrupt:
        pass
    app.stream.stop()
    n = app.counts
    print(f"switches {n.get('switch', 0)}, too short {n.get('too short', 0)}, too long {n.get('too long', 0)}, "
          f"too soon {n.get('after a switch', 0)}   (log: {cs.LOG if app.log_path is None else app.log_path})")
    try:
        app.destroy()
    except tk.TclError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
