"""
xm20.py nap - the nap recorder: saves the raw EEG of a nap, marks when you fell asleep by key presses, and
shows the recorded signal afterwards.

  python xm20.py nap                       # record a nap; alarm 25 minutes after you start
  python xm20.py nap --minutes 40          # 5 to 120; 0 = no alarm, Esc ends it (3 hours at most)
  python xm20.py nap --user ben            # whose nap (default: the current user)
  python xm20.py nap --live                # during the nap, show the signal and ezscore-f's reading as they come in
  python xm20.py nap --show                # no recording: look at the saved naps (the band is not needed)
  python xm20.py nap --show --session 20261202_140000
  python xm20.py nap --window              # stay in a window instead of going full screen
  python xm20.py nap --sim --auto --minutes 0.5 --tick 2 3      # headless test

Recording. Lie down with a hand on a key or the mouse. A quiet tick plays every 20 to 30 s (never at a fixed
pace, so it cannot be anticipated) and you press any key, or click, each time you hear it. Nothing happens when
you miss one. A sleeping person stops answering, so the last answers mark the sleep onset without any EEG: the
label the raw recording, and any sleep scorer run on it, can be checked against. The alarm is a plain timer; it
is not timed by sleep.

Before the nap: T plays the tick, Up / Down set its volume (kept for next time), Left / Right the alarm.
Set the tick so that you hear it clearly but would sleep through it. During the nap the screen is black, the
computer is kept awake, and Esc ends the nap early. The alarm starts soft and grows; any key stops it.

The viewer, after the nap and with --show. It is laid out like the figures ezscore makes of a night:
  chances  the chance ezscore-f gives each stage at each moment, stacked: N1 at the bottom, then N2, N3, REM,
           awake and artifact, each in its own colour
  stages   the stage it picked, on one row per stage, with a thin line joining the rows
  picture  the whole nap as a picture of its frequencies: time runs left to right, 0 to 30 Hz bottom to top,
           blue for little of a frequency, through yellow, to dark red for much of it
  ticks    one dot per tick, filled when you answered it, with a line where the answers stopped
  bottom   30 seconds of the signal itself, with drift and mains hum taken out, at the place marked on the
           picture. Click the graphs, or press Left / Right, to move it; the ticks and key presses in those
           30 seconds are marked.
The two ezscore-f graphs show what python tools.py napscore saved for the nap or, when it was never scored,
the readings made while the nap ran (live view, below). A nap with neither shows the other graphs alone.
Up / Down go through the saved naps.

The live view, during the nap. V on the start screen (or --live) swaps the black screen for the same graphs,
drawn as the signal comes in: ezscore-f's two graphs and the frequency picture growing to the right, the
ticks, the newest 30 seconds of signal, and above them in words what the ezscore-f sleep scorer says about the last 30 seconds (awake, N1, N2, N3, REM
or artifact, with how sure it is), read again every 10 seconds. The choice is kept for next time. It needs
ezscore-f (python tools.py ezscore-setup), which takes about a minute to load after V is pressed; without it
the live view shows the signal alone. The readings are that scorer's guess from this band's one channel and
are unchecked on this band (xm20/sleepscore.py says why); they are saved with the nap. A lit screen is not a
good thing to nap in front of: the live view is for watching, or for someone else to watch.

Saved to data/nap/<user>/: <date_time>.raw.npz (raw EEG, as collect saves it) and <date_time>.nap.json (every
tick, every key press, the contact every 10 s), rewritten every minute during the nap, so a crash loses little. The json also holds the live ezscore-f
readings, when there were any.
"""
import array
import os
import random
import sys
import threading
import time
import tkinter as tk
from datetime import datetime

import matplotlib
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from xm20 import nap, sleepscore
from xm20.profile import current_user, slug
from xm20.stream import FS, XM20Stream
from xm20.ui import (BG, FG, DIM, PANEL, GREEN, GREY, FONT, beep, connection_status, fine_timer, fit_window,
                     newest_time, sharp_windows, ui_scale)


def arg(flag, default, cast=float, n=1):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + n:
        try:
            vals = [cast(v) for v in sys.argv[sys.argv.index(flag) + 1: sys.argv.index(flag) + 1 + n]]
            return vals[0] if n == 1 else tuple(vals)
        except ValueError:
            return default
    return default


SIM = "--sim" in sys.argv
AUTO = "--auto" in sys.argv
SHOW = "--show" in sys.argv
LIVE = "--live" in sys.argv
WINDOW = "--window" in sys.argv or AUTO
USER = arg("--user", None, str)
SESSION = arg("--session", None, str)
MIN_MINUTES, MAX_MINUTES, MAX_HOURS = 5, 120, 3


def clamp_minutes(m):
    """0 means no alarm; anything else is held between MIN_MINUTES and MAX_MINUTES (a test may go shorter)."""
    return 0 if m <= 0 else m if AUTO else min(MAX_MINUTES, max(MIN_MINUTES, m))


MINUTES = clamp_minutes(arg("--minutes", nap.DEFAULT_MINUTES))
TICK_GAP = arg("--tick", nap.TICK_GAP_S, float, n=2)      # for tests; real naps keep 20 to 30 s
RAW_LEAD_S = 30            # raw EEG kept from this long before the nap starts
SAVE_EVERY_S = 60
CONTACT_EVERY_S = 10
PRESS_GAP_S = 0.3          # a held key repeats: presses closer together than this are one press
ALARM_EVERY_S, ALARM_START, ALARM_GROW = 2.5, 0.08, 1.3
SR = 44100
NIGHT_BG, NIGHT_FG = "#000000", "#2b2b2b"    # during the nap: a black screen with text just visible

VIEW_S = 30.0              # the viewer's lower graph shows this much signal
SIGNAL_C = "#b9c3cf"       # the signal itself: no colour of its own, the colours belong to the stages
# strength in the frequency picture, in the colours of ezscore's own figures: blue for little of a frequency,
# through yellow, to dark red for much of it
STRENGTH = matplotlib.colormaps["Spectral_r"].copy()
STRENGTH.set_bad(PANEL)    # where the band sent nothing
# where the graphs sit in the figure, as (bottom, height): with ezscore-f's two graphs above the frequency
# picture (True), and without them, for a nap that has no reading (False)
GRAPH_X, GRAPH_W = 0.09, 0.89
BOXES = {True: {"prob": (0.82, 0.125), "hyp": (0.625, 0.165), "spec": (0.385, 0.21), "ticks": (0.325, 0.045),
                "trace": (0.065, 0.125)},
         False: {"spec": (0.585, 0.39), "ticks": (0.51, 0.06), "trace": (0.07, 0.2)}}
# the live view
LIVE_DRAW_S = 10.0         # the upper graphs are drawn again this often, and at once when ezscore-f has a new reading
FRAME_MS = 33              # the lowest graph, the signal itself, scrolls: a frame this often (30 a second)
SHOW_DELAY_S = 0.25        # ... shown this late, so a burst of samples slides in from the right edge
SCROLL_LEAD_S = 6.0        # ... worked out from this much more signal than is shown (see scroll_signal)
LIVE_SCORE_S = 10.0        # ezscore-f is asked for a reading this often
LIVE_MIN_WIDTH_S = 300.0   # the time axis starts 5 minutes wide and grows from there
LIVE_STALE_S = 45.0        # a reading older than this is no longer shown as "now"
# ezscore-f's stages, drawn as in its own figures: the chance of each stage stacked from N1 at the bottom to
# artifact at the top, and under it the stage it picked, on one row per stage. The four sleep stages have the
# figure's hues (purple, orange, blue, green), stepped for this dark background so that neighbours in the stack
# stay apart for colour-blind readers; awake and artifact are a pale and a mid grey. Orange and green are close
# for some readers, which is why the row, not the colour alone, says which stage it is.
EZ_COLOUR = {1: "#a05fd0", 2: "#d9741a", 3: "#3987e5", 4: "#1f9e6e", 5: "#e4e8ee", 6: "#7c8896"}
EZ_STACK = [(1, "N1"), (2, "N2"), (3, "N3"), (4, "REM"), (5, "awake"), (6, "artifact")]      # bottom to top
EZ_LEVEL = {3: 0, 2: 1, 1: 2, 4: 3, 5: 4, 6: 5}                                               # the stage's row
EZ_ROWS = ["N3", "N2", "N1", "REM", "awake", "artifact"]                                      # rows, bottom to top
EZ_NAME = {5: "awake", 1: "N1, the lightest sleep", 2: "N2, light sleep", 3: "N3, deep sleep", 4: "REM",
           6: "artifact (it cannot tell)"}
EZ_ORDER = [(5, "awake"), (1, "N1"), (2, "N2"), (3, "N3"), (4, "REM"), (6, "artifact")]      # for the line of chances


# ------------------------------------------------------------------------------------------------ sound
def tick_wave(sr=SR):
    """The tick: a 1 kHz click that dies away in a few hundredths of a second. Mono, peak about 1."""
    t = np.arange(int(0.09 * sr)) / sr
    return (np.sin(2 * np.pi * 1000 * t) * np.minimum(t / 0.002, 1) * np.exp(-t / 0.015)).astype(np.float32)


def alarm_wave(sr=SR):
    """The alarm: two soft rising notes."""
    t = np.arange(int(0.35 * sr)) / sr
    env = np.minimum(t / 0.02, 1) * np.minimum((t[-1] - t) / 0.05, 1)
    return np.concatenate([np.sin(2 * np.pi * f * t) * env for f in (660, 880)]).astype(np.float32)


class Sound:
    """The default output device, held open for the whole nap so a Bluetooth speaker does not doze off and
    swallow a tick. Without a sound device it falls back to the system beep, which cannot be made quiet."""

    def __init__(self):
        self.lock, self.playing, self.stream, self.error = threading.Lock(), [], None, None
        self.tick_buf, self.alarm_buf = tick_wave(), alarm_wave()
        # far too quiet to hear; it keeps speakers that switch off on pure silence awake
        self.floor = (np.random.default_rng(0).standard_normal(SR) * 1e-4).astype(np.float32)
        self.floor_pos = 0
        try:
            import sounddevice as sd
            self.stream = sd.OutputStream(samplerate=SR, channels=2, dtype="float32", callback=self._callback)
            self.stream.start()
            self.device = sd.query_devices(kind="output")["name"]
        except Exception as e:  # noqa: BLE001 - no PortAudio, no device, device busy
            self.stream, self.error, self.device = None, str(e), "system beep"

    def _callback(self, out, frames, _time, _status):
        mix = self.floor[(self.floor_pos + np.arange(frames)) % SR].copy()
        self.floor_pos = (self.floor_pos + frames) % SR
        with self.lock:
            for item in self.playing:
                buf, pos = item
                part = buf[pos:pos + frames]
                mix[:len(part)] += part
                item[1] = pos + frames
            self.playing = [p for p in self.playing if p[1] < len(p[0])]
        np.clip(mix, -1, 1, out=mix)
        out[:] = mix[:, None]

    def play(self, buf, volume, fallback_hz):
        if self.stream is None:
            beep(fallback_hz, 120)
            return
        with self.lock:
            self.playing.append([buf * np.float32(min(1.0, volume)), 0])

    def tick(self, volume):
        self.play(self.tick_buf, volume, 1000)

    def alarm(self, volume):
        self.play(self.alarm_buf, volume, 760)

    def close(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass


def keep_awake(on):
    """Windows: stop the computer and its screen from going to sleep while a nap is recorded."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 | 0x00000002 if on else 0))
    except (AttributeError, OSError):
        pass                    # not Windows: nothing to do


# ------------------------------------------------------------------------------------------------ the viewer
def scroll_signal(v, fs=FS):
    """The signal for a line that scrolls: drift taken out as the mean of the 2 seconds before each sample, mains
    hum as the mean of the last 5 samples. Each value depends only on what came before it, so a sample keeps its
    height from frame to frame as newer ones arrive. (nap.clean_signal looks both ways in time: right for a still
    picture, but the newest second of it changes with every new sample, and a scrolling line would wobble.) The
    first 2 seconds of the result are not settled: scroll() keeps them off the screen."""
    v = np.asarray(v, float)
    k = np.arange(1, len(v) + 1)
    total, n = np.cumsum(np.r_[0.0, v]), np.minimum(k, int(2 * fs))
    v = v - (total[k] - total[k - n]) / n
    total, n = np.cumsum(np.r_[0.0, v]), np.minimum(k, 5)
    return (total[k] - total[k - n]) / n


class SignalView(tk.Frame):
    """One nap, finished or still being recorded, laid out like ezscore's own figures: the chance ezscore-f
    gives each sleep stage, the stage it picked, the nap's frequencies, a dot per tick, and VIEW_S seconds of
    the signal itself. For a finished nap those seconds are at the place picked on the graphs above; for a
    running one they are the newest. A nap without any ezscore-f reading shows the last three alone."""
    HELP = "Picture: red = much of that frequency then, blue = little.      Dots: filled = tick answered, ring = tick missed."

    def __init__(self, master):
        super().__init__(master, bg=BG)
        self.reading = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 15, "bold"))     # live only: see set_live()
        self.chances = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 10))
        # 100 dots an inch on a screen at 100%, more on one scaled up, so letters and lines keep their size
        self.fig = Figure(figsize=(8.7, 5.2), dpi=100 * ui_scale(self), facecolor=BG)
        self.axes = {name: self.fig.add_axes([GRAPH_X, y, GRAPH_W, h]) for name, (y, h) in BOXES[True].items()}
        self.ax_prob, self.ax_hyp, self.ax_spec = self.axes["prob"], self.axes["hyp"], self.axes["spec"]
        self.ax_ticks, self.ax_trace = self.axes["ticks"], self.axes["trace"]
        self.upper = (self.ax_prob, self.ax_hyp, self.ax_spec, self.ax_ticks)      # these share the nap's time axis
        self.rows, self.source = [], ""                       # the ezscore-f readings drawn, and where they are from
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().config(bg=BG, highlightthickness=0)
        self.readout = tk.Label(self, text=self.HELP, bg=BG, fg=DIM, font=(FONT, 10))
        self.readout.pack(side="bottom", pady=(2, 0))
        self.canvas.get_tk_widget().pack(fill="both", expand=True)      # the graphs take the room the window has
        self.canvas.mpl_connect("draw_event", self.on_draw)
        self.canvas.mpl_connect("resize_event", self.on_resize)
        self.titled = None                                    # the stage graph's title, its key, the title's wordings
        self.kept = None                                      # live: the picture of the lowest graph without its line
        self.moving = None                                    # live: that line, the tick marks and the key marks
        self.canvas.mpl_connect("button_press_event", self.on_click)
        self.canvas.mpl_connect("motion_notify_event", self.on_move)
        self.canvas.mpl_connect("figure_leave_event", lambda e: self.readout.config(text=self.HELP))
        self.info = self.keys = None
        self.span = []                                        # the marks on the picture of where the signal below is from
        self.live = False
        self.ticks_row, self.since = True, "into the nap"      # nap_viewer has no ticks and no nap: it changes these
        self.samples = (np.zeros(0), np.zeros(0, bool))       # the nap's samples as recorded, and where there are any
        self.x, self.dur, self.width_s, self.at, self.amp = np.zeros(0), 1.0, 1.0, 0.0, 1.0

    @staticmethod
    def style(ax):
        ax.set_facecolor(BG)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GREY)
        ax.tick_params(colors=DIM, labelsize=8, length=3)

    def set_live(self, on):
        """Live: the two lines of the ezscore-f reading sit above the graphs, and the height scale starts anew."""
        self.live = on
        self.reading.pack_forget()
        self.chances.pack_forget()
        if on:
            self.amp = 1.0
            self.reading.pack(before=self.canvas.get_tk_widget())
            self.chances.pack(before=self.canvas.get_tk_widget(), pady=(0, 4))

    def set_reading(self, text, detail=""):
        self.reading.config(text=text)
        self.chances.config(text=detail)

    def layout(self, stages):
        """Put the graphs in place: with ezscore-f's two graphs above the frequency picture, or without them."""
        box = dict(BOXES[stages])
        if stages and not self.ticks_row:                      # no row of ticks: the picture takes its room
            box["spec"] = (box["ticks"][0], sum(box["spec"]) - box["ticks"][0])
        for name, ax in self.axes.items():
            ax.set_visible(name in box and (name != "ticks" or self.ticks_row))
            if name in box:
                ax.set_position([GRAPH_X, box[name][0], GRAPH_W, box[name][1]])

    # ------------------------------------------------------------ one nap
    def show(self, info, raw_t, raw_v, scored=None):
        """scored: what napscore saved for this nap (sleepscore.load_result), if anything. It was made with the
        whole nap in view, so a finished nap shows it rather than the readings made while the nap ran."""
        self.info, self.keys = info, nap.analyse(info)
        if scored and not self.live:
            self.rows = [[info["t_start"] + (k + 1) * nap.EPOCH_S, stage, *chances] for k, (stage, chances, ok)
                         in enumerate(zip(scored["stages"], scored["probs"], scored["usable"])) if ok]
            self.source = "scored afterwards with napscore"
        else:
            self.rows = info.get("live") or []
            self.source = "live" if self.live else "as read during the nap"
        x, have = self.samples = nap.nap_samples(info, raw_t, raw_v)
        self.dur = max(len(x) / FS, 1.0)
        if self.live:                                          # only the newest part is drawn: clean just that
            first = max(0, len(x) - int((VIEW_S + 30) * FS))
            self.x = np.full(len(x), np.nan)
            self.x[first:] = np.where(have[first:], nap.clean_signal(x[first:]), np.nan)
            self.width_s = max(self.dur, LIVE_MIN_WIDTH_S)
            self.at = self.dur
        else:
            self.x = np.where(have, nap.clean_signal(x), np.nan)
            self.width_s = self.dur
            onset = self.keys["onset_s"]
            self.at = min(max(onset if onset is not None else self.dur / 2, VIEW_S / 2), max(VIEW_S / 2, self.dur - VIEW_S / 2))
        seen = np.abs(self.x[np.isfinite(self.x)])
        amp = max(float(np.percentile(seen, 99.5)) * 1.1, 1.0) if seen.size else 1.0
        self.amp = max(self.amp, amp) if self.live else amp    # one height scale for the whole nap
        self.draw_nap(*nap.spectrogram(x, have))
        self.draw_signal()

    def draw_nap(self, t, f, db):
        """The upper graphs: ezscore-f's two, the frequency picture of the whole nap and the row of ticks, all
        against minutes into the nap."""
        spec, row, a = self.ax_spec, self.ax_ticks, self.keys
        minutes = self.width_s / 60
        stages = self.live or bool(self.rows)
        self.layout(stages)
        for ax in self.upper:
            ax.clear()
            self.style(ax)
            ax.set_xlim(0, minutes)
            ax.tick_params(labelbottom=False)
        if stages:
            self.draw_stages()
        if db.size and np.isfinite(db).any():
            low, high = np.nanpercentile(db, [5, 99])
            spec.imshow(np.ma.masked_invalid(db), origin="lower", aspect="auto", cmap=STRENGTH, vmin=low, vmax=high,
                        extent=[(t[0] - 1) / 60, (t[-1] + 1) / 60, f[0], f[-1]], interpolation="nearest")
        spec.set_ylim(0, 30)
        spec.set_yticks([0, 10, 20, 30])
        spec.set_ylabel("Hz", color=DIM, fontsize=9, rotation=0, labelpad=8, va="center", ha="right")

        row.spines["left"].set_visible(False)
        gap_px = 800 * (self.dur / self.width_s) / max(len(a["ticks"]), 1)      # room per tick: smaller dots when crowded
        size = min(24.0, max(3.0, (0.55 * gap_px) ** 2))
        at = np.array(a["ticks"], float) - a["start"]
        yes = np.array([rt is not None for rt in a["rts"]], bool)
        row.scatter(at[yes] / 60, np.zeros(int(yes.sum())), s=size, color=GREEN, linewidths=0)
        row.scatter(at[~yes] / 60, np.zeros(int((~yes).sum())), s=size, facecolors="none", edgecolors=DIM, linewidths=1)
        row.set_ylim(-1, 1)
        row.set_yticks([])
        row.set_ylabel("ticks", color=DIM, fontsize=9, rotation=0, labelpad=8, va="center", ha="right")

        last = row if self.ticks_row else spec                 # the lowest of them carries the time axis
        last.tick_params(labelbottom=True)
        last.set_xlabel(f"minutes {self.since}", color=DIM, fontsize=9, labelpad=2, loc="left")
        if not stages:
            last.annotate("no ezscore-f reading in this nap  (python tools.py napscore makes one)", xy=(1, 0),
                          xycoords="axes fraction", xytext=(0, -19), textcoords="offset points", color=DIM,
                          fontsize=8, ha="right", va="top")

        alarm = self.info["alarm_t"] - self.info["t_start"] if self.info.get("alarm_t") else None
        for s, text in ((a["onset_s"], "answers stopped"), (alarm, "alarm")):
            if s is not None:
                spec.axvline(s / 60, color=BG, linewidth=2.6)            # a dark edge: the picture is pale in places
                for ax in self.upper:
                    ax.axvline(s / 60, color=FG, linewidth=0.8, alpha=0.75)
                left = s / 60 > minutes * 0.8
                spec.text(s / 60, 28.5, f"{text}  " if left else f"  {text}", color=FG, fontsize=8, va="top",
                          ha="right" if left else "left", bbox={"facecolor": BG, "edgecolor": "none", "alpha": 0.8, "pad": 1.5})
        self.span = []

    def draw_stages(self):
        """ezscore-f's two graphs: the chance it gives each stage, stacked, and under it the stage it picked."""
        prob, hyp = self.ax_prob, self.ax_hyp
        s, stage, chances = sleepscore.reading_track(self.rows, self.keys["start"])
        m, base = s / 60, np.zeros(len(s))
        for k, _ in EZ_STACK:
            top = base + chances[:, k - 1]
            prob.fill_between(m, base, top, facecolor=EZ_COLOUR[k], edgecolor=BG, linewidth=0.4)
            base = top
        prob.set_ylim(0, 1)
        prob.set_yticks([0, 0.5, 1])
        prob.set_yticklabels(["0", "0.5", "1"])
        title = prob.set_title(f"Chance of each stage (ezscore-f, {self.source})", loc="left", color=DIM, fontsize=9,
                               pad=5)
        key = prob.legend(handles=[Patch(color=EZ_COLOUR[k], label=name) for k, name in EZ_STACK], loc="lower right",
                          ncol=6, frameon=False, bbox_to_anchor=(1.0, 1.0), fontsize=8, labelcolor=DIM, handlelength=1,
                          columnspacing=1.2, borderaxespad=0.25)
        self.titled = (title, key, [title.get_text(), f"Stage chances ({self.source})", "Stage chances", ""])
        self.fit_title()
        if not len(s):
            prob.text(0.5, 0.5, "no reading yet", transform=prob.transAxes, color=DIM, fontsize=8, ha="center", va="center")

        level = np.array([EZ_LEVEL.get(v, np.nan) for v in stage], float)
        hyp.set_yticks(range(len(EZ_ROWS)))
        hyp.set_yticklabels(EZ_ROWS)
        hyp.set_ylim(-0.6, len(EZ_ROWS) - 0.4)
        hyp.tick_params(axis="y", length=0)
        hyp.grid(axis="y", color=PANEL, linewidth=0.8)
        hyp.set_axisbelow(True)
        hyp.step(m, level, where="pre", color=DIM, linewidth=1)          # the thin line joins the rows
        held = np.isfinite(level[1:]) & np.isfinite(level[:-1])           # each reading holds since the one before
        for k, _ in EZ_STACK:                                             # one thick bar per unbroken stay in a stage
            edges = np.flatnonzero(np.diff(np.r_[0, held & (stage[1:] == k), 0]))
            first, end = edges[::2], edges[1::2]
            hyp.hlines(np.full(len(first), EZ_LEVEL[k]), m[first], m[end], colors=EZ_COLOUR[k], linewidth=5,
                       capstyle="butt")

    def draw_signal(self):
        """The lower graph: VIEW_S seconds of the signal around self.at, and the mark on the top picture."""
        ax, a = self.ax_trace, self.keys
        start = min(max(self.at - VIEW_S / 2, 0.0), max(0.0, self.dur - VIEW_S))
        end = start + VIEW_S
        ax.clear()
        self.style(ax)
        ax.set_ylim(-self.amp, self.amp)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        self.kept = self.moving = None
        if self.live:
            # The time axis counts back from now, so nothing on this graph moves but the line and the marks:
            # scroll() draws those each frame over a kept picture of the rest (on_draw keeps it).
            ax.set_xlim(-VIEW_S, 0)
            marks = np.arange(-VIEW_S, 0.01, 5)
            ax.set_xticks(marks)
            ax.set_xticklabels(["now" if m == 0 else f"{-m:.0f} s ago" for m in marks])
            ax.set_title("The last 30 seconds of the signal (drift and mains hum taken out; the same height scale "
                         "throughout)" + ("      grey line = tick,  triangle = key press" if self.ticks_row else ""),
                         loc="left", color=DIM, fontsize=9, pad=6)
            self.moving = (ax.plot([], [], color=GREY, linewidth=1, animated=True)[0],
                           ax.plot([], [], color=SIGNAL_C, linewidth=0.8, animated=True)[0],
                           ax.plot([], [], linestyle="none", marker="^", markersize=6, color=FG, animated=True)[0])
        else:
            seg = self.x[int(start * FS):int(end * FS)]
            ax.plot(start + np.arange(len(seg)) / FS, seg, color=SIGNAL_C, linewidth=0.8)
            ax.set_xlim(start, end)
            marks = np.arange(np.ceil(start / 5) * 5, end + 0.01, 5)
            ax.set_xticks(marks)
            ax.set_xticklabels([nap.clock(m) for m in marks])
            ax.set_title(f"The signal from {nap.clock(start)} to {nap.clock(end)} (drift and mains hum taken out; "
                         "the same height scale throughout)", loc="left", color=DIM, fontsize=9, pad=6)
            for t, rt in zip(a["ticks"], a["rts"]):
                if start <= t - a["start"] <= end:
                    ax.axvline(t - a["start"], color=GREY, linewidth=1)
                    ax.text(t - a["start"], self.amp * 0.95, " tick" + ("" if rt is not None else ", not answered"),
                            color=DIM, fontsize=8, va="top")
            presses = [p - a["start"] for p in self.info.get("presses", []) if start <= p - a["start"] <= end]
            ax.plot(presses, [-self.amp * 0.86] * len(presses), linestyle="none", marker="^", markersize=6, color=FG)
            for p in presses:
                ax.text(p, -self.amp * 0.86, "  key", color=DIM, fontsize=8, va="center")
        for mark in self.span:
            mark.remove()
        self.span = [self.ax_spec.axvspan(start / 60, end / 60, facecolor=FG, edgecolor="none", alpha=0.3),
                     self.ax_spec.axvspan(start / 60, end / 60, facecolor="none", edgecolor=BG, linewidth=1.4)]
        self.canvas.draw_idle()

    # ------------------------------------------------------------ live: the signal scrolls
    def on_resize(self, _event):
        self.kept = None
        self.fit_title()

    def fit_title(self):
        """A narrow window: the stage graph's title takes a shorter wording before it runs into the colour key."""
        if not self.titled:
            return
        title, key, wordings = self.titled
        try:
            paper = self.canvas.get_renderer()
            for text in wordings:
                title.set_text(text)
                if title.get_window_extent(paper).x1 < key.get_tightbbox(paper).x0 - 6:
                    break
        except Exception:  # noqa: BLE001 - a graph already replaced, or a canvas that cannot measure yet
            pass

    def on_draw(self, _event):
        """The whole figure was just drawn (a new reading, the window resized): keep the lowest graph as it is
        now, without its line, for scroll() to draw over."""
        if self.live and self.moving is not None:
            self.kept = self.canvas.copy_from_bbox(self.ax_trace.bbox)
            for artist in self.moving:
                self.ax_trace.draw_artist(artist)

    def scroll(self, now, raw_t, raw_v, ticks=(), presses=()):
        """Live, every frame: the newest VIEW_S seconds of the signal, each sample at its own time on the band's
        even clock (ui.newest_time), so the line slides evenly although the samples arrive in bursts.
        raw_t, raw_v: the recording so far, or its newest part; ticks, presses: when they were, as clock times."""
        if not self.live or self.kept is None or self.moving is None:
            return
        tick_marks, line, key_marks = self.moving
        edge = now - SHOW_DELAY_S                             # the moment at the graph's right edge
        n = min(len(raw_t), len(raw_v), int((VIEW_S + SCROLL_LEAD_S) * FS))
        x = y = ()
        if n >= 2:
            t, v = np.asarray(raw_t[-n:], float), np.asarray(raw_v[-n:], float)
            m = min(len(t), len(v))                           # the Bluetooth thread may have added one in between
            t, v = t[-m:], v[-m:]
            breaks = np.flatnonzero(np.diff(t) > 0.5)         # the band dropped out: only what came after it
            if len(breaks):
                t, v = t[breaks[-1] + 1:], v[breaks[-1] + 1:]
            if len(v) >= 2:
                y = scroll_signal(v)
                x = (newest_time(t) - edge) - np.arange(len(y))[::-1] / FS
                shown = x >= -VIEW_S - 0.5
                if len(y) > 2 * FS:                           # the first 2 s are not settled: keep them out of sight
                    shown[:int(2 * FS)] = False
                x, y = x[shown], y[shown]
        line.set_data(x, y)
        at = [t - edge for t in ticks[-12:] if -VIEW_S <= t - edge <= 0]
        tick_marks.set_data(np.repeat(at, 3), np.tile([-self.amp, self.amp, np.nan], len(at)))
        at = [p - edge for p in presses[-40:] if -VIEW_S <= p - edge <= 0]
        key_marks.set_data(at, [-self.amp * 0.86] * len(at))
        self.canvas.restore_region(self.kept)
        for artist in self.moving:
            self.ax_trace.draw_artist(artist)
        self.canvas.blit(self.ax_trace.bbox)

    # ------------------------------------------------------------ moving about
    def move(self, seconds):
        if self.info is not None and not self.live:
            self.at = min(max(self.at + seconds, VIEW_S / 2), max(VIEW_S / 2, self.dur - VIEW_S / 2))
            self.draw_signal()

    def on_click(self, e):
        if self.info is not None and e.inaxes in self.upper and e.xdata is not None:
            self.at = e.xdata * 60
            self.move(0)

    def on_move(self, e):
        """Read out the moment under the mouse."""
        if self.info is None or e.inaxes not in self.upper or e.xdata is None:
            self.readout.config(text=self.HELP)
            return
        s, a = e.xdata * 60, self.keys
        text = f"{nap.clock(s)} {self.since}"
        if e.inaxes is self.ax_spec and e.ydata is not None:
            text += f"     {e.ydata:.0f} Hz"
        if a["ticks"]:
            i = min(range(len(a["ticks"])), key=lambda k: abs(a["ticks"][k] - a["start"] - s))
            if abs(a["ticks"][i] - a["start"] - s) <= 15:
                text += "     nearest tick: " + ("answered" if a["rts"][i] is not None else "not answered")
        after = [r for r in self.rows if r[0] - a["start"] >= s]          # the first reading that takes this moment in
        if after and after[0][0] - a["start"] - s <= nap.EPOCH_S:
            _, stage, *chances = after[0]
            text += f"     ezscore-f: {EZ_NAME.get(stage, '?')} ({chances[stage - 1] * 100:.0f}%)"
        self.readout.config(text=text + ("" if self.live else "     click to see the signal here"))


def reading_text(scorer, readings, now, started):
    """The two lines above the live graphs: what ezscore-f says now, and the chance it gives each stage.
    scorer: a sleepscore.LiveScorer or None; readings: [time, stage, six chances] so far; started: when the
    recording began."""
    if scorer is None or scorer.state == "failed":
        return "ezscore-f: " + (scorer.error if scorer else "not started"), "the signal is shown without it"
    if scorer.state == "loading":
        return "ezscore-f is loading: about a minute", ""
    if now - started < nap.EPOCH_S:
        return "ezscore-f: waiting for the first 30 seconds", ""
    if not readings:
        return "ezscore-f: waiting for its first reading", ""
    if now - readings[-1][0] > LIVE_STALE_S:
        return "ezscore-f: no reading (too little signal from the band)", ""
    _, stage, *chances = readings[-1]
    return (f"ezscore-f now: {EZ_NAME.get(stage, '?')}  ({chances[stage - 1] * 100:.0f}% sure)",
            "   ".join(f"{name} {chances[k - 1] * 100:.0f}%" for k, name in EZ_ORDER) + "      unchecked on this band")


# ------------------------------------------------------------------------------------------------ the app
class NapApp(tk.Tk):
    def __init__(self):
        sharp_windows()
        fine_timer()
        super().__init__()
        self.title("XM20 nap recorder" + (" (simulation)" if SIM else ""))
        self.k = fit_window(self, 900, 770, 720, 560)
        self.configure(bg=BG)
        self.user = slug(USER or current_user() or "")
        self.minutes = MINUTES
        self.volume = nap.load_volume()
        self.rng = random.Random()
        self.rec = False                          # True while samples are being kept
        self.raw_t, self.raw_v, self.es = array.array("d"), array.array("h"), []
        self.ticks, self.presses, self.contact = [], [], []
        self.alarm_t = self.wake_t = self.t_end = self.ended_by = None
        self.name = self.path = self.info = None
        self.next_tick = self.next_save = self.next_contact = self.next_alarm = 0.0
        self.alarm_volume = ALARM_START
        self.saving, self.save_n = threading.Lock(), 0
        self.naps, self.nap_i = [], 0             # the viewer: this user's saved naps and the one shown
        self.live_view = LIVE or bool(nap.load_settings().get("live_view"))     # during the nap: graphs, not a black screen
        self.scorer = None                        # ezscore-f, loaded beside the app while the live view is on
        self.live = []                            # its readings in this nap: [time, stage, six chances]
        self.next_draw = self.next_score = 0.0
        self.drawn_live = 0                       # how many readings the graphs showed when last drawn
        self.auto_due = []                        # --auto: when the fake sleeper presses

        self.sound = None if SHOW else Sound()
        self.stream = None
        if not SHOW:
            self.stream = XM20Stream(sim=SIM)
            self.stream.on_raw_cb = self.on_raw
            self.stream.on_esense_cb = self.on_esense
            self.stream.start()

        self.status = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 11))
        self.status.pack(pady=(14, 0))
        self.head = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 26, "bold"))
        self.head.pack(pady=(26, 8))
        self.body = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 13), justify="center", wraplength=int(780 * self.k))
        self.body.pack()
        self.keys = tk.Label(self, text="", bg=BG, fg=DIM, font=("Consolas", 12), justify="left")
        self.keys.pack(pady=(22, 0))
        self.view = SignalView(self)
        self.foot = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 11))
        self.foot.pack(side="bottom", pady=(0, 12))

        self.bind("<Key>", self.on_key)
        self.bind("<Button>", self.on_click)
        self.protocol("WM_DELETE_WINDOW", self.close)
        if not AUTO:
            self.after(100, self.focus_force)     # started from a console, the keys would otherwise stay there
        self.phase, self.phase_t0 = "setup", time.time()
        if SHOW:
            self.show_viewer()
        else:
            self.show_setup()
            if self.live_view:
                self.start_scorer()
        self.loop()

    # ------------------------------------------------------------ recording (runs on the Bluetooth thread)
    def on_raw(self, t, v):
        if self.rec:
            self.raw_t.append(t)
            self.raw_v.append(max(-32768, min(32767, v)))

    def on_esense(self, t, _es):
        if self.rec:
            la = self.stream.latest
            self.es.append((t, la.get("poorSignal", 200), la.get("attention", 0), la.get("meditation", 0)))

    # ------------------------------------------------------------ screens
    def colours(self, bg, fg):
        self.configure(bg=bg)
        for w in (self.status, self.head, self.body, self.keys, self.foot):
            w.config(bg=bg, fg=fg)

    def show_setup(self):
        alarm = f"{self.minutes:g} min after you start" if self.minutes else "off: Esc ends the nap"
        self.head.config(text="Nap recorder")
        self.body.config(text="Lie down with a hand on a key or the mouse.\n"
                              f"A quiet tick plays every {TICK_GAP[0]:g} to {TICK_GAP[1]:g} seconds. "
                              "Press any key, or click, each time you hear it.\n"
                              "When you fall asleep you stop answering, and that moment is what this records.")
        self.keys.config(text=f"T             play the tick\n"
                              f"Up / Down     tick volume: {self.volume * 100:.0f}%   (clear to hear, easy to sleep through)\n"
                              f"Left / Right  alarm: {alarm}\n"
                              f"V             during the nap: {'live view of the signal and ezscore-f' if self.live_view else 'black screen'}\n"
                              f"Space         start the nap\n"
                              f"Esc           quit; during the nap: end it early")
        who = f"recording as {self.user}" + ("" if USER or current_user() else "  (no user yet: --user NAME)")
        sound = self.sound.device if not self.sound.error else f"no sound device, using the system beep ({self.sound.error})"
        self.foot.config(text=f"{who}      sound: {sound}")

    def start_scorer(self):
        if self.scorer is None:
            self.scorer = sleepscore.LiveScorer()

    def reading_text(self, now):
        return reading_text(self.scorer, self.live, now, self.t_start)

    def draw_live(self, now):
        """Redraw the live graphs from what has been recorded so far, and ask ezscore-f again when it is time."""
        info, raw_t, raw_v, _ = self.snapshot()
        self.view.show(info, raw_t, raw_v)
        if self.scorer is not None and now >= self.next_score and self.phase == "nap":
            if self.scorer.submit(*self.view.samples, now):
                self.next_score = now + LIVE_SCORE_S

    def start_nap(self):
        now = time.time()
        self.name = datetime.now().strftime("%Y%m%d_%H%M%S")
        lead = [s for s in list(self.stream.raw_in) if s[0] >= now - RAW_LEAD_S]      # unfiltered, as on_raw gets them
        self.raw_t = array.array("d", [t for t, _ in lead])
        self.raw_v = array.array("h", [max(-32768, min(32767, v)) for _, v in lead])
        self.es, self.rec = [], True
        self.t_start = now
        self.phase, self.phase_t0 = "nap", now
        self.next_tick = now + self.rng.uniform(*TICK_GAP)
        self.next_save, self.next_contact = now + SAVE_EVERY_S, now
        self.live, self.next_draw, self.next_score = [], now, now + nap.EPOCH_S
        nap.save_settings(tick_volume=round(self.volume, 4), live_view=self.live_view)
        keep_awake(True)
        self.head.config(text="")
        self.body.config(text="press any key at each tick")
        self.keys.config(text="")
        self.foot.config(text="Esc ends the nap")
        if self.live_view:                        # the graphs, in the window as it is
            self.head.config(font=(FONT, 18, "bold"))
            self.head.pack_configure(pady=(4, 2))
            self.body.config(font=(FONT, 11), fg=DIM)
            self.keys.pack_forget()
            self.view.set_live(True)
            self.view.pack(fill="both", expand=True, pady=(4, 0))
            return
        if not WINDOW:
            self.attributes("-fullscreen", True)
        self.config(cursor="none")
        self.colours(NIGHT_BG, NIGHT_FG)

    def start_alarm(self, now):
        self.alarm_t, self.next_alarm, self.alarm_volume = now, now, ALARM_START
        self.phase, self.phase_t0 = "alarm", now
        self.colours(BG, FG)
        self.head.config(text="Time to wake up")
        self.body.config(text="press any key")
        self.foot.config(text="")

    def end_nap(self, why):
        """Stop recording, save, and open the viewer on this nap."""
        now = time.time()
        self.rec = False
        self.t_end, self.ended_by = now, why
        if why == "alarm":
            self.wake_t = now
        keep_awake(False)
        self.attributes("-fullscreen", False)
        self.config(cursor="")
        self.colours(BG, FG)
        if self.scorer is not None:               # take what it still has, then let go of it
            self.live += [[round(t, 1), stage, *chances] for t, stage, chances in self.scorer.take()]
            self.scorer.close()
            self.scorer = None
        self.save()
        print("\n".join(nap.summary_lines(self.info)), f"saved: {self.path}", sep="\n")
        if why != "closed":
            self.show_viewer(self.path)

    def show_viewer(self, path=None):
        """The viewer, on the nap at `path`, or on --session, or on the newest one."""
        self.phase, self.phase_t0 = "done", time.time()
        self.naps = nap.list_naps(self.user)
        if path is None and SESSION:
            path = next((p for p in self.naps if os.path.basename(p).startswith(SESSION)), None)
        self.nap_i = self.naps.index(path) if path in self.naps else len(self.naps) - 1
        self.status.config(text="")
        self.head.config(font=(FONT, 18, "bold"))
        self.head.pack_configure(pady=(4, 2))
        self.body.config(font=(FONT, 11), fg=DIM)
        self.keys.pack_forget()
        self.view.set_live(False)
        self.view.pack(fill="both", expand=True, pady=(6, 0))
        self.show_nap()

    def show_nap(self):
        if not self.naps:
            self.head.config(text="No naps saved yet")
            self.body.config(text=f"for {self.user}.  Record one with:  python xm20.py nap")
            self.view.pack_forget()
            self.foot.config(text="Esc closes")
            return
        info, raw_t, raw_v = nap.load_nap(self.naps[self.nap_i])
        started = datetime.fromisoformat(info["started"])
        self.head.config(text=f"Nap of {started:%a} {started.day} {started:%b %Y}, {started:%H:%M}"
                              + ("  (simulated)" if info.get("sim") else ""))
        lines = nap.summary_lines(info)
        self.body.config(text="  ".join(lines[:2]) + ("" if info.get("finished", True) else "  Not finished: it was cut off."))
        self.view.show(info, raw_t, raw_v, sleepscore.load_result(self.naps[self.nap_i]))
        more = f"Up / Down  other naps ({self.nap_i + 1} of {len(self.naps)})      " if len(self.naps) > 1 else ""
        self.foot.config(text="Click the graphs, or Left / Right: move through the nap      " + more + "Esc  close")

    # ------------------------------------------------------------ saving
    def snapshot(self):
        n = min(len(self.raw_t), len(self.raw_v))
        info = {
            "version": 1, "user": self.user, "name": self.name,
            "sim": bool(SIM or (self.stream is not None and self.stream.simulated)),    # also through `hub --sim`
            "started": datetime.fromtimestamp(self.t_start).isoformat(timespec="seconds"),
            "t_start": round(self.t_start, 3), "t_end": round(self.t_end or time.time(), 3),
            "finished": self.t_end is not None, "ended_by": self.ended_by,
            "minutes_set": self.minutes, "alarm_t": self.alarm_t and round(self.alarm_t, 3),
            "wake_t": self.wake_t and round(self.wake_t, 3),
            "tick_gap_s": list(TICK_GAP), "response_s": nap.RESPONSE_S, "tick_volume": round(self.volume, 4),
            "sound": self.sound.device, "ticks": [round(t, 3) for t in self.ticks],
            "presses": [round(t, 3) for t in self.presses], "contact": list(self.contact),
            "band": dict(self.stream.device_info),
            "live": [list(r) for r in self.live], "live_model": "ez6" if self.live else None,
        }
        return info, self.raw_t[:n], self.raw_v[:n], list(self.es)

    def save(self, background=False):
        """Write the nap as it stands. During the nap this runs beside the window, so a tick is never late."""
        info, raw_t, raw_v, es = self.snapshot()
        self.save_n = n = self.save_n + 1

        def write():
            with self.saving:
                if n == self.save_n or background is False:      # never let an older copy land on a newer one
                    self.path = nap.save_nap(self.user, self.name, info, raw_t, raw_v, es)
        self.info = info
        if background:
            threading.Thread(target=write, daemon=True).start()
        else:
            write()

    # ------------------------------------------------------------ input
    def press(self, now):
        if not self.presses or now - self.presses[-1] >= PRESS_GAP_S:
            self.presses.append(now)

    def on_click(self, _e):
        if self.phase in ("nap", "alarm"):
            self.on_key(None)

    def on_key(self, e):
        now, key = time.time(), e.keysym if e is not None else ""
        if self.phase == "setup":
            if key == "Escape":
                self.close()
            elif key in ("t", "T"):
                self.sound.tick(self.volume)
            elif key in ("Up", "Down"):
                self.volume = min(1.0, max(0.005, self.volume * (1.3 if key == "Up" else 1 / 1.3)))
                self.sound.tick(self.volume)
                self.show_setup()
            elif key in ("Left", "Right"):
                m = self.minutes + (5 if key == "Right" else -5)
                self.minutes = 0 if m < MIN_MINUTES else min(MAX_MINUTES, m)
                self.show_setup()
            elif key in ("v", "V"):
                self.live_view = not self.live_view
                if self.live_view:
                    self.start_scorer()
                self.show_setup()
            elif key in ("space", "Return", "KP_Enter"):
                self.start_nap()
        elif self.phase == "nap":
            if key == "Escape":
                self.end_nap("esc")
            else:
                self.press(now)
        elif self.phase == "alarm":
            self.press(now)
            self.end_nap("alarm")
        elif self.phase == "done":
            if key == "Escape":
                self.close()
            elif key in ("Left", "Right"):
                self.view.move(VIEW_S / 2 if key == "Right" else -VIEW_S / 2)
            elif key in ("Up", "Down") and len(self.naps) > 1:
                self.nap_i = (self.nap_i + (1 if key == "Down" else -1)) % len(self.naps)
                self.show_nap()

    def close(self):
        try:
            self.withdraw()                       # gone from the screen at once: saving the nap and letting go of
            self.update_idletasks()               # the band can take a few seconds
        except tk.TclError:
            pass
        if self.phase in ("nap", "alarm"):
            self.end_nap("closed")
        keep_awake(False)
        if self.scorer is not None:
            self.scorer.close()
        if self.sound:
            self.sound.close()
        if self.stream:
            self.stream.stop()
        self.destroy()

    # ------------------------------------------------------------ the clock
    def loop(self):
        now = time.time()
        if self.phase == "setup":
            text, colour, connected, _ = connection_status(self.stream)
            if self.live_view and self.scorer is not None:
                text += "      ezscore-f: " + {"loading": "loading, about a minute", "ready": "ready"}.get(
                    self.scorer.state, self.scorer.error)
            self.status.config(text=text, fg=colour)
            if AUTO and connected and now - self.phase_t0 > 1.5:
                self.start_nap()
        elif self.phase in ("nap", "alarm"):
            text, colour, connected, contact = connection_status(self.stream)
            el = now - self.t_start
            if self.phase == "nap":
                if self.live_view:
                    self.status.config(text=text, fg=colour)
                else:
                    self.status.config(text="" if connected else "band not connected", fg=NIGHT_FG)
                self.head.config(text=nap.clock(el))
                if self.minutes and el >= self.minutes * 60:
                    self.start_alarm(now)
                elif el >= MAX_HOURS * 3600:
                    self.end_nap("limit")
                elif now >= self.next_tick:
                    self.ticks.append(now)
                    self.sound.tick(self.volume)
                    self.next_tick = now + self.rng.uniform(*TICK_GAP)
                    if AUTO and el < self.minutes * 30:          # the fake sleeper answers for the first half
                        self.auto_due.append(now + 0.4)
            elif now >= self.next_alarm:
                self.sound.alarm(self.alarm_volume)
                self.alarm_volume = min(1.0, self.alarm_volume * ALARM_GROW)
                self.next_alarm = now + ALARM_EVERY_S
            if self.phase != "done" and now >= self.next_contact:
                self.contact.append([round(now, 1), contact if connected else "off", round(self.stream.hum(), 1)])
                self.next_contact = now + CONTACT_EVERY_S
            if self.phase != "done" and now >= self.next_save:
                self.save(background=True)
                self.next_save = now + SAVE_EVERY_S
            if self.live_view and self.phase != "done":
                if self.scorer is not None:
                    self.live += [[round(t, 1), stage, *chances] for t, stage, chances in self.scorer.take()]
                self.view.set_reading(*self.reading_text(now))
                if now >= self.next_draw or len(self.live) != self.drawn_live:
                    self.draw_live(now)                              # everything: a quarter of a second
                    self.drawn_live = len(self.live)
                    self.next_draw = time.time() + LIVE_DRAW_S       # counted from the end of the drawing
                else:
                    self.view.scroll(now, self.raw_t, self.raw_v, self.ticks, self.presses)     # only the signal
            if AUTO and self.phase == "nap" and self.auto_due and now >= self.auto_due[0]:
                self.auto_due.pop(0)
                self.press(now)
            if AUTO and self.phase == "alarm" and now - self.phase_t0 > 1.0:
                self.on_key(None)
        elif self.phase == "done" and AUTO:
            self.close()
            return
        if self.live_view and self.phase in ("nap", "alarm"):        # the signal scrolls: a frame every FRAME_MS
            self.after(max(1, FRAME_MS - int((time.time() - now) * 1000)), self.loop)
        else:
            self.after(40, self.loop)


def main():
    app = NapApp()
    try:
        app.mainloop()
    finally:
        keep_awake(False)
        if app.scorer is not None:
            app.scorer.close()
        if app.sound:
            app.sound.close()
        if app.stream:
            app.stream.stop()


if __name__ == "__main__":
    main()
