"""
xm20.py focus - live focus level for one person, drawn as a rising graph.

  python xm20.py focus                  # asks who is using the band (last user pre-filled)
  python xm20.py focus --user alice     # skip the name screen
  python xm20.py focus --sim            # fake data: alternates focus / relax every 20 s
  python xm20.py focus --report         # print today's log summary for the last user (no window)
  python xm20.py focus --report 2026-11-09 --user alice

The name picks that person's data: their trained focus model if it is usable, otherwise the shared
'user' model, otherwise the band's own attention score. The name screen shows which.

Levels, from the smoothed focus probability (focus_model.LEVELS, set leniently):
  DEEP FOCUS  >= 77.5%    FOCUSED  52.5-77.5%  DISTRACTED  27.5-52.5%  MUCH DISTRACTED  < 27.5%
A higher level is shown after 2 s, a lower one only after 6 s, and crossing a threshold needs a small
extra margin, so the display does not flicker and a short dip is not called distraction. Seconds with
a clench, big movement or poor contact are shown as artifact and hold the previous estimate (a blink is
cut out of the features and does not count, unless blinking leaves almost no clean signal);
with fewer than 20 clean seconds in the last minute the level reads "too noisy" instead of a guess.

The window plots focus over time: the line climbs as focus goes up, coloured by zone.

A second estimate runs beside it for comparison: "no calibration" (xm20/rawfocus.py). It uses no collect session
and no model, only a fixed formula on the live features, read against this session's own running average. It
is the thin blue line and the line of text under the main reading, which also says how often the two agree
(land on the same side, focused or not). It needs its first 30 clean seconds before it says anything.

Two more run beside it when their environment is installed (python tools.py pretrained-setup, see
xm20/pretrained.py): SingLEM, a model trained on other people's EEG with a classifier fitted on your own collect
sessions (purple line), and BrainFlow's ready-made mindfulness score, as shipped (pink line). Each has its own
line of text with its reading, its level and how often it agrees with the main one. On Ben's sessions both read
focus worse than the focus model (70%): SingLEM 65%, BrainFlow's score no better than a coin.

Keys: 1-4 time range (2 min / 5 min / 15 min / 1 hour), R toggles the raw (unsmoothed) line, N the
no-calibration line, S the SingLEM line, B the BrainFlow line, Esc quits.
Log: data/focus_log/<user>/<date>.csv, one row per second, every estimate.
"""
import collections
import csv
import math
import os
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime, date

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from xm20.stream import XM20Stream
from xm20.profile import current_user, set_current, SHARED, is_shared
from xm20.focus_model import FocusClassifier, extract_row, slug, LEVELS, known_users, user_summary, SOURCE_LABELS
from xm20.rawfocus import RawFocus, WARMUP_S
from xm20 import pretrained
from xm20.paths import FOCUS_LOG_DIR as LOG_DIR
from xm20.ui import (BG, FG, DIM, PANEL, ORANGE, RED, GREEN, BLUE, PURPLE, ACCENT, RAISED, GRID, FONT, LEVEL_COLORS, connection_status, mmss,
                     fit_window, sharp_windows)

LEVEL_NAMES = [name for name, _ in LEVELS]
ZONES = [(0.00, 0.30, "much distracted"), (0.30, 0.55, "distracted"), (0.55, 0.80, "focused"), (0.80, 1.00, "deep focus")]
RANGES = [(120, "2 min"), (300, "5 min"), (900, "15 min"), (3600, "1 hour")]
HISTORY_S = 3600
LOG_FIELDS = ["t", "time", "p", "score", "level", "artifact", "attention", "meditation", "model", "p_nocal",
              "level_nocal", "p_singlem", "level_singlem", "p_brainflow", "level_brainflow", "sim"]
# sim: 1 for a second read from a made-up signal (--sim, or a hub sharing a simulated band); --report leaves it out
MAIN_NAMES = {"model": "SVM model", "user_model": "shared SVM model", "attention": "band attention score"}
NOCAL = BLUE                 # the no-calibration line and its legend
# the estimates that run beside the main one: key, name in the legend, line colour, key that hides / shows it
EXTRAS = [("nocal", "NO CALIBRATION", NOCAL, "n"), ("singlem", "SINGLEM", PURPLE, "s"),
          ("brainflow", "BRAINFLOW", "#ef5777", "b")]

CARD = PANEL                 # card / chart background
SS = 2                       # the graph is drawn this many times its size and reduced: soft-edged lines


def arg(flag, default=None):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1 and not sys.argv[sys.argv.index(flag) + 1].startswith("--"):
        return sys.argv[sys.argv.index(flag) + 1]
    return default


SIM = "--sim" in sys.argv
ARG_USER = arg("--user")                      # given: skip the name screen
SECONDS = float(arg("--seconds") or 0) or None


def blend(hex_colour, factor, base=CARD):
    """Mix hex_colour into base; factor 0 = base, 1 = colour."""
    a = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(bc + (ac - bc) * factor) for ac, bc in zip(a, b))


def thin(line, min_dx):
    """A line whose points lie closer together than min_dx pixels, with each bunch replaced by its middle: an
    hour of seconds on a graph 1100 pixels wide is three points a pixel, which costs time and shows nothing.
    The two end points stay where they are, so pieces of a line still join up."""
    if len(line) < 3 or (line[-1][0] - line[0][0]) / (len(line) - 1) >= min_dx:
        return line
    out, sx, sy, n, x0 = [], 0.0, 0.0, 0, line[0][0]
    for x, y in line:
        if n and x - x0 >= min_dx:
            out.append((sx / n, sy / n))
            sx = sy = 0.0
            n, x0 = 0, x
        sx, sy, n = sx + x, sy + y, n + 1
    out.append((sx / n, sy / n))
    if len(out) < 2:
        return [line[0], line[-1]]
    out[0], out[-1] = line[0], line[-1]
    return out


def zone_of(p):
    for a, b, name in reversed(ZONES):
        if p >= a:
            return name
    return ZONES[0][2]


class FocusApp(tk.Tk):
    def __init__(self):
        sharp_windows()
        super().__init__()
        self.title("XM20 focus" + (" (simulation)" if SIM else ""))
        self.k = fit_window(self, 1120, 840, 880, 700)       # the screen's scaling: 1.25 at 125%
        self.configure(bg=BG)
        self.stream = XM20Stream(sim=SIM).start()      # connects while the name is typed
        self.user = None
        self.clf = None
        self.link = None
        self.closed = False
        self.log_f = None
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        if ARG_USER:
            self.start_session(ARG_USER)
        else:
            self.show_name_screen()

    # ------------------------------------------------------------ name screen
    def show_name_screen(self):
        f = self.name_frame = tk.Frame(self, bg=BG)
        f.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(f, text="Focus", bg=BG, fg=FG, font=(FONT, 28, "bold")).pack(anchor="w")
        tk.Label(f, text="Who is using the band? Your name picks your own focus model.\n"
                         "Leave it empty (or pick 'user') to use the shared data from everyone.",
                 bg=BG, fg=DIM, font=(FONT, 12), justify="left").pack(anchor="w", pady=(2, 16))
        row = tk.Frame(f, bg=BG)
        row.pack(anchor="w")
        self.name_var = tk.StringVar(value=current_user() or "")
        entry = tk.Entry(row, textvariable=self.name_var, font=(FONT, 18), width=22, relief="flat",
                         bg=PANEL, fg=FG, insertbackground=FG)
        entry.pack(side="left", ipady=6, ipadx=8)
        entry.bind("<Return>", lambda e: self.submit_name())
        entry.focus_set()
        entry.icursor("end")
        tk.Button(row, text="Start", command=self.submit_name, bg=ACCENT, fg="white", font=(FONT, 13, "bold"),
                  relief="flat", padx=22, pady=6, cursor="hand2").pack(side="left", padx=12)
        users = known_users()
        if users:
            chips = tk.Frame(f, bg=BG)
            chips.pack(anchor="w", pady=(10, 0))
            tk.Label(chips, text="known:", bg=BG, fg=DIM, font=(FONT, 10)).pack(side="left")
            for u in users[:10]:
                c = tk.Label(chips, text=u, bg=PANEL, fg=FG, font=(FONT, 10), padx=10, pady=3, cursor="hand2")
                c.pack(side="left", padx=(6, 0))
                c.bind("<Button-1>", lambda e, u=u: (self.name_var.set(u), entry.icursor("end")))
        self.data_lbls = [tk.Label(f, text="", bg=BG, fg=DIM, font=(FONT, 11), anchor="w") for _ in range(3)]
        self.data_lbls[0].pack(anchor="w", pady=(18, 0))
        for lbl in self.data_lbls[1:]:
            lbl.pack(anchor="w")
        self.name_var.trace_add("write", lambda *a: self.show_user_data())
        self.show_user_data()

    def show_user_data(self):
        name = self.name_var.get().strip()
        info = user_summary(name)                    # an empty name is the shared "user"
        for lbl in self.data_lbls:
            lbl.config(text="")
        for lbl, (text, ok) in zip(self.data_lbls, info["lines"]):
            lbl.config(text=("✓  " if ok else "–  ") + text, fg=GREEN if ok else DIM)
        use = SOURCE_LABELS[info["source"]]
        lead = "no name: " if not name else "new user: " if info["new"] else ""
        self.data_lbls[2].config(text=f"{lead}will use {use}", fg=FG if info["source"] != "attention" else ORANGE)

    def submit_name(self):
        name = self.name_var.get().strip() or SHARED
        if name:
            self.name_frame.destroy()
            self.start_session(name)

    # ------------------------------------------------------------ session
    def start_session(self, name):
        self.user = slug(name)
        if not is_shared(self.user):
            set_current(self.user)                  # the other apps pre-fill this name next time
        self.title(f"XM20 focus  -  {self.user}" + (" (simulation)" if SIM else ""))
        self.clf = FocusClassifier(self.user)
        self.nocal = RawFocus()                              # the no-calibration estimate, for comparison
        self.link = pretrained.LiveModels(self.user)         # SingLEM and BrainFlow, in their own Python
        self.extra = {"nocal": self.nocal, **{k: pretrained.ModelFocus(self.link, k) for k in pretrained.KEYS}}
        self.t0 = time.time()
        self.last_row_t = 0
        self.hist = collections.deque(maxlen=HISTORY_S)      # (t, p, p_raw, artifact)
        self.extra_hist = {k: collections.deque(maxlen=HISTORY_S) for k in self.extra}   # (t, p, artifact)
        self.cmp = {k: [0, 0] for k in self.extra}           # seconds both gave a level / on the same side
        self.sec_extra = {k: collections.Counter() for k in self.extra}
        self.show = {k: True for k in self.extra}
        self.link_state = None
        self.sec_total = self.sec_art = 0
        self.sec_level = collections.Counter()
        self.deep_streak = self.best_deep = 0
        self.log_f = self.log_w = None
        self.log_day = None
        self.range_i = 1
        self.show_raw = False
        self.connected = None

        self.build_header()
        self.build_hero()
        self.build_footer()
        self.build_tiles()
        self.build_graph()

        for i in range(len(RANGES)):
            self.bind(str(i + 1), lambda e, i=i: self.set_range(i))
        self.bind("<r>", lambda e: self.toggle_raw())
        self.bind("<R>", lambda e: self.toggle_raw())
        for key, _, _, letter in EXTRAS:
            self.bind(f"<{letter}>", lambda e, key=key: self.toggle_extra(key))
            self.bind(f"<{letter.upper()}>", lambda e, key=key: self.toggle_extra(key))
        self.after(250, self.tick)

    # ------------------------------------------------------------ layout
    def build_header(self):
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=24, pady=(18, 0))
        left = tk.Frame(bar, bg=BG)
        left.pack(side="left", fill="x", expand=True)
        title = tk.Frame(left, bg=BG)
        title.pack(anchor="w")
        tk.Label(title, text="Focus", bg=BG, fg=FG, font=(FONT, 20, "bold")).pack(side="left")
        tk.Label(title, text=f"  {self.user}" + ("  ·  simulation" if SIM else ""), bg=BG, fg=DIM,
                 font=(FONT, 13)).pack(side="left", pady=(6, 0))

        info, own = self.clf.describe()
        col = DIM if self.clf.source == "model" else ORANGE if not own else FG
        tk.Label(left, text=info, bg=BG, fg=col, font=(FONT, 10), anchor="w", justify="left",
                 wraplength=int(700 * self.k)).pack(anchor="w", pady=(2, 0))
        self.extra_info = tk.Label(left, text="", bg=BG, fg=DIM, font=(FONT, 9), anchor="w", justify="left",
                                   wraplength=int(700 * self.k))   # what SingLEM and BrainFlow are worth, once loaded
        self.extra_info.pack(anchor="w")

        self.status = tk.Label(bar, text="connecting...", bg=CARD, fg=DIM, font=(FONT, 10, "bold"), padx=14, pady=6)
        self.status.pack(side="right", anchor="n", pady=(4, 0))

    def build_hero(self):
        hero = tk.Frame(self, bg=BG)
        hero.pack(fill="x", padx=24, pady=(18, 10))
        left = tk.Frame(hero, bg=BG)
        left.pack(side="left", anchor="sw")
        tk.Label(left, text=MAIN_NAMES[self.clf.source].upper(), bg=BG, fg=DIM, font=(FONT, 9, "bold")).pack(anchor="w")
        row = tk.Frame(left, bg=BG)
        row.pack(anchor="w")
        self.pct_lbl = tk.Label(row, text="--", bg=BG, fg=DIM, font=(FONT, 46, "bold"))
        self.pct_lbl.pack(side="left")
        tk.Label(row, text="%", bg=BG, fg=DIM, font=(FONT, 22, "bold")).pack(side="left", anchor="n", pady=(14, 0))
        col = tk.Frame(row, bg=BG)
        col.pack(side="left", padx=(20, 0), anchor="center")
        self.level_lbl = tk.Label(col, text="Waiting for data", bg=BG, fg=DIM, font=(FONT, 22, "bold"), anchor="w")
        self.level_lbl.pack(anchor="w")
        self.sub_lbl = tk.Label(col, text="put the band on and hold still for a few seconds", bg=BG, fg=DIM,
                                font=(FONT, 11), anchor="w")
        self.sub_lbl.pack(anchor="w")

        # the other estimates, one line each under the main reading: no calibration, SingLEM, BrainFlow
        self.rows = {}
        for key, title, colour, letter in EXTRAS:
            cmp_row = tk.Frame(left, bg=BG)
            cmp_row.pack(anchor="w", pady=(6 if key == "nocal" else 2, 0))
            swatch = tk.Frame(cmp_row, bg=colour, width=int(18 * self.k), height=max(3, int(3 * self.k)), cursor="hand2")
            swatch.pack(side="left", padx=(2, 8))
            name = tk.Label(cmp_row, text=title, bg=BG, fg=DIM, font=(FONT, 9, "bold"), cursor="hand2", width=15,
                            anchor="w")
            name.pack(side="left")
            for w in (swatch, name):                     # click the legend (or press its letter) to hide / show its line
                w.bind("<Button-1>", lambda e, key=key: self.toggle_extra(key))
            pct = tk.Label(cmp_row, text="--%", bg=BG, fg=DIM, font=(FONT, 14, "bold"), width=5, anchor="e")
            pct.pack(side="left", padx=(10, 0))
            lvl = tk.Label(cmp_row, text="warming up" if key == "nocal" else "", bg=BG, fg=DIM, font=(FONT, 11, "bold"))
            lvl.pack(side="left", padx=(8, 0))
            agree = tk.Label(cmp_row, text="", bg=BG, fg=DIM, font=(FONT, 10))
            agree.pack(side="left", padx=(14, 0))
            self.rows[key] = (swatch, pct, lvl, agree, colour)

        seg = tk.Frame(hero, bg=CARD, padx=3, pady=3)
        seg.pack(side="right", anchor="se", pady=(0, 6))
        self.range_btns = []
        for i, (_, name) in enumerate(RANGES):
            b = tk.Label(seg, text=name, bg=CARD, fg=DIM, font=(FONT, 10, "bold"), padx=14, pady=5, cursor="hand2")
            b.pack(side="left", padx=1)
            b.bind("<Button-1>", lambda e, i=i: self.set_range(i))
            b.bind("<Enter>", lambda e, b=b: b.config(fg=FG))
            b.bind("<Leave>", lambda e: self.paint_range_btns())
            self.range_btns.append(b)
        self.raw_btn = tk.Label(hero, text="raw line: off", bg=BG, fg=DIM, font=(FONT, 9), cursor="hand2")
        self.raw_btn.pack(side="right", anchor="se", padx=(0, 14), pady=(0, 12))
        self.raw_btn.bind("<Button-1>", lambda e: self.toggle_raw())
        self.paint_range_btns()

    def build_graph(self):
        self.graph = tk.Canvas(self, bg=CARD, highlightthickness=0, height=int(330 * self.k))
        self.graph.pack(fill="both", expand=True, padx=24)
        self.label_font = tkfont.Font(family=FONT, size=10, weight="bold")
        self.graph_photo = self.graph_job = None             # the graph's picture; a redraw waiting after a resize
        self.graph.bind("<Configure>", self.graph_resized)

    def build_tiles(self):
        wrap = tk.Frame(self, bg=BG)
        self.tiles = {}
        for i, name in enumerate(reversed(LEVEL_NAMES)):          # deep focus first
            wrap.columnconfigure(i, weight=1, uniform="tile")
            t = tk.Frame(wrap, bg=CARD)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 3 else 6))
            tk.Frame(t, bg=LEVEL_COLORS[name], width=4).pack(side="left", fill="y")
            body = tk.Frame(t, bg=CARD, padx=14, pady=10)
            body.pack(side="left", fill="both", expand=True)
            tk.Label(body, text=name.capitalize(), bg=CARD, fg=DIM, font=(FONT, 10), anchor="w").pack(anchor="w")
            line = tk.Frame(body, bg=CARD)
            line.pack(anchor="w", fill="x")
            tm = tk.Label(line, text="00:00", bg=CARD, fg=FG, font=(FONT, 18, "bold"))
            tm.pack(side="left")
            pc = tk.Label(line, text="0%", bg=CARD, fg=LEVEL_COLORS[name], font=(FONT, 12, "bold"))
            pc.pack(side="right", anchor="s", pady=(0, 3))
            bar = tk.Canvas(body, bg=GRID, height=max(4, int(4 * self.k)), highlightthickness=0)
            bar.pack(fill="x", pady=(6, 0))
            self.tiles[name] = (tm, pc, bar)

        summ = tk.Frame(self, bg=BG)
        summ.pack(side="bottom", fill="x", padx=24, pady=(14, 0))
        self.summary = {}
        for i, key in enumerate(("Session", "Longest deep focus", "Current deep streak", "Movement / artifacts")):
            summ.columnconfigure(i, weight=1, uniform="sum")
            f = tk.Frame(summ, bg=BG)
            f.grid(row=0, column=i, sticky="w")
            tk.Label(f, text=key, bg=BG, fg=DIM, font=(FONT, 9)).pack(anchor="w")
            v = tk.Label(f, text="--", bg=BG, fg=FG, font=(FONT, 14, "bold"))
            v.pack(anchor="w")
            self.summary[key] = v
        wrap.pack(side="bottom", fill="x", padx=24, pady=(14, 0))     # packed after: sits above the summary row

    def build_footer(self):
        foot = tk.Frame(self, bg=BG)
        foot.pack(side="bottom", fill="x", padx=24, pady=(10, 12))
        self.foot = tk.Label(foot, text="", bg=BG, fg=DIM, font=(FONT, 9))
        self.foot.pack(side="left")
        tk.Label(foot, text="1-4 time range    R raw line    N / S / B  hide or show a comparison line    Esc quit",
                 bg=BG, fg=DIM, font=(FONT, 9)).pack(side="right")

    # ------------------------------------------------------------ controls
    def set_range(self, i):
        self.range_i = i
        self.paint_range_btns()
        self.draw_graph()

    def paint_range_btns(self):
        for i, b in enumerate(self.range_btns):
            on = i == self.range_i
            b.config(bg=RAISED if on else CARD, fg=FG if on else DIM)

    def toggle_raw(self):
        self.show_raw = not self.show_raw
        self.raw_btn.config(text=f"raw line: {'on' if self.show_raw else 'off'}", fg=FG if self.show_raw else DIM)
        self.draw_graph()

    def toggle_extra(self, key):
        self.show[key] = not self.show[key]
        swatch, *_, colour = self.rows[key]
        swatch.config(bg=colour if self.show[key] else GRID)
        self.draw_graph()

    def reading(self, key):
        """This estimate's smoothed value, or None while it has nothing to show."""
        est = self.extra[key]
        if key in pretrained.KEYS and est.waiting:
            return None
        return est.p

    # ------------------------------------------------------------ loop
    def tick(self):
        text, col, connected, _ = connection_status(self.stream)
        self.status.config(text="●  " + text, fg=col)
        now = time.time()
        if SIM:
            self.stream.sim_state = "focus" if int((now - self.t0) // 20) % 2 else "relax"
        if connected and now - self.last_row_t >= 1.0:
            self.last_row_t = now
            row = extract_row(self.stream, now)
            if row:
                self.on_row(row)
        elif not connected and self.connected is not False:  # only on change
            self.pct_lbl.config(text="--", fg=DIM)
            self.level_lbl.config(text="Not connected", fg=RED)
            self.sub_lbl.config(text="switch the band on and close the XNeuro app; reconnecting automatically", fg=DIM)
        self.connected = connected
        if self.link.state != self.link_state:              # loading -> training -> ready: say what each is worth
            self.link_state = self.link.state
            self.extra_info.config(text="   ·   ".join(self.link.describe(k) for k in pretrained.KEYS)
                                   if self.link.state == "ready" else "")
            self.draw_extras()
        if SECONDS and now - self.t0 > SECONDS:
            self.close()
            return
        self.after(250, self.tick)

    def on_row(self, row):
        self.clf.update(row)
        self.nocal.update(row)
        level, art = self.clf.level, bool(row["artifact"])
        self.link.submit(self.stream, row["t"], art)
        for key in pretrained.KEYS:
            self.extra[key].poll()
        for key, est in self.extra.items():
            p = self.reading(key)
            self.extra_hist[key].append((row["t"], p, art))
            if not art and p is not None and est.level in LEVEL_NAMES:
                self.sec_extra[key][est.level] += 1
                if level in LEVEL_NAMES:                 # both have something to say: same side of "focused"?
                    self.cmp[key][0] += 1
                    self.cmp[key][1] += self.clf.state == est.state
        self.sec_total += 1
        if art:
            self.sec_art += 1
        else:
            self.sec_level[level] += 1
        if level == "deep focus" and not art:
            self.deep_streak += 1
            self.best_deep = max(self.best_deep, self.deep_streak)
        else:
            self.deep_streak = 0
        self.hist.append((row["t"], self.clf.p, self.clf.p_raw, art))
        self.log(row, level, art)
        self.redraw(level, art, row["t"])

    # ------------------------------------------------------------ drawing
    def trend(self):
        pts = [p for t, p, _, a in list(self.hist)[-20:] if p is not None and not a]
        if len(pts) < 10:
            return "", DIM
        recent, before = sum(pts[-5:]) / 5, sum(pts[:5]) / 5
        d = recent - before
        if d > 0.05:
            return "↑ rising", GREEN
        if d < -0.05:
            return "↓ falling", ORANGE
        return "→ steady", DIM

    def redraw(self, level, art, t):
        p = self.clf.p
        if p is not None:
            self.pct_lbl.config(text=f"{int(round(100 * p))}", fg=LEVEL_COLORS[zone_of(p)])
        if art:
            self.level_lbl.config(text="Movement", fg=LEVEL_COLORS["artifact"])
            self.sub_lbl.config(text="clench, movement or poor contact - holding the last estimate", fg=DIM)
        elif level == "unknown" and self.clf.noisy:
            self.level_lbl.config(text="Too noisy", fg=DIM)
            self.sub_lbl.config(text=f"only {self.clf.clean_per_min()} clean seconds in the last minute: "
                                     "check the band's contact, keep face and jaw still", fg=DIM)
        elif level == "unknown":
            self.level_lbl.config(text="Settling...", fg=DIM)
            self.sub_lbl.config(text="collecting the first few seconds", fg=DIM)
        else:
            self.level_lbl.config(text=level.capitalize(), fg=LEVEL_COLORS[level])
            since = f"for {mmss(t - self.clf.level_since)}" if self.clf.level_since else ""
            tr, tcol = self.trend()
            self.sub_lbl.config(text="    ".join(s for s in (since, tr) if s), fg=tcol if tr else DIM)
        self.draw_extras()
        self.draw_graph()
        self.draw_tiles()
        self.foot.config(text=f"log  data\\focus_log\\{self.user}\\{date.today().isoformat()}.csv")

    def draw_extras(self):
        for key, est in self.extra.items():
            _, pct, lvl, agree, _ = self.rows[key]
            p = self.reading(key)
            if key == "nocal" and est.warming:
                pct.config(text="--%", fg=DIM)
                lvl.config(text=f"warming up, {max(WARMUP_S - est.stats.seen, 0)} s of clean signal to go", fg=DIM)
            elif p is None:
                pct.config(text="--%", fg=DIM)
                lvl.config(text=(est.waiting if key in pretrained.KEYS else "settling"), fg=DIM)
            else:
                pct.config(text=f"{int(round(100 * p))}%", fg=LEVEL_COLORS[zone_of(p)])
                if est.level in LEVEL_NAMES:
                    lvl.config(text=est.level.capitalize(), fg=LEVEL_COLORS[est.level])
                else:
                    lvl.config(text="too noisy" if est.noisy else "settling", fg=DIM)
            n, same = self.cmp[key]
            if n >= 10:
                agree.config(text=f"agrees {same / n * 100:.0f}% of {mmss(n)}")

    def draw_tiles(self):
        counted = max(self.sec_total - self.sec_art, 1)
        for name, (tm, pc, bar) in self.tiles.items():
            s = self.sec_level.get(name, 0)
            frac = s / counted
            tm.config(text=mmss(s))
            pc.config(text=f"{frac * 100:.0f}%")
            bar.delete("all")
            w = bar.winfo_width()
            if frac > 0:
                bar.create_rectangle(0, 0, max(2, int(w * frac)), bar.winfo_height(), fill=LEVEL_COLORS[name], outline="")
        self.summary["Session"].config(text=mmss(self.sec_total))
        self.summary["Longest deep focus"].config(text=mmss(self.best_deep))
        self.summary["Current deep streak"].config(text=mmss(self.deep_streak),
                                                   fg=LEVEL_COLORS["deep focus"] if self.deep_streak else FG)
        art = self.sec_art / max(self.sec_total, 1) * 100
        self.summary["Movement / artifacts"].config(text=f"{art:.0f}%", fg=ORANGE if art > 25 else FG)

    def graph_resized(self, _event=None):
        """The window is being dragged to a new size: draw the graph again, once for each burst of size changes."""
        if self.graph_job is None:
            self.graph_job = self.after(15, self.draw_graph)

    def draw_graph(self):
        """The graph is a picture, drawn at SS times its size and reduced: that is what gives its lines soft
        edges (a line drawn by Tk itself has stepped ones). The words are put over it by Tk, so they stay sharp.
        All positions below are in the window's own pixels; the layout's are multiplied by the screen's scaling."""
        if self.graph_job is not None:
            self.after_cancel(self.graph_job)
            self.graph_job = None
        c = self.graph
        W, H = c.winfo_width(), c.winfo_height()
        if W < 50 or H < 50:
            return
        k, s = self.k, SS
        img = Image.new("RGB", (W * s, H * s), CARD)
        d = ImageDraw.Draw(img)
        words = []                                              # (x, y, text, colour, font, anchor): put on last

        def box(x0, y0, x1, y1, fill):
            d.rectangle((x0 * s, y0 * s, x1 * s, y1 * s), fill=fill)

        def hline(x0, x1, y, fill, dash=None):                  # one pixel thick and on a whole pixel: crisp
            y = round(y)
            if dash is None:
                return box(x0, y, x1, y + 1 - 1 / s, fill)
            on, off = dash[0] * k, dash[1] * k
            x = x0
            while x < x1:
                box(x, y, min(x + on, x1), y + 1 - 1 / s, fill)
                x += on + off

        def vline(x, y0, y1, fill):
            x = round(x)
            box(x, y0, x + 1 - 1 / s, y1, fill)

        def curve(pts, fill, width):
            """A line through pts with round joints and round ends."""
            pts = thin(pts, 1.5 * k)
            w = max(1, round(width * k * s))
            d.line([(x * s, y * s) for x, y in pts], fill=fill, width=w, joint="curve")
            if w > 2:
                for x, y in (pts[0], pts[-1]):
                    d.ellipse((x * s - w / 2, y * s - w / 2, x * s + w / 2, y * s + w / 2), fill=fill)

        def ring(x, y, r, colour, width):
            r = r * k * s
            d.ellipse((x * s - r, y * s - r, x * s + r, y * s + r), fill=CARD, outline=colour,
                      width=max(1, round(width * k * s)))

        def tint(line, colour, strength=64):
            """Shade the graph from a line down to the time axis."""
            x0, x1 = math.ceil(line[0][0] * s), math.floor(line[-1][0] * s)
            if x1 < x0:
                return
            top = np.interp(np.arange(x0, x1 + 1), [x * s for x, _ in line], [y * s for _, y in line])
            first = max(int(T * s), int(top.min()))               # nothing to shade above the line's highest point
            rows = np.arange(first, int(B * s) + 1)
            under = (rows[:, None] >= top[None, :]).astype(np.uint8) * strength
            img.paste(colour, (x0, first), Image.fromarray(under))

        label_w = max(self.label_font.measure(name.capitalize()) for _, _, name in ZONES)
        L, R, T, B = 52 * k, W - label_w - 32 * k, 18 * k, H - 42 * k          # plot area
        span = RANGES[self.range_i][0]

        def ys(p):
            return B - p * (B - T)

        # zone bands, threshold lines, labels
        cur_zone = zone_of(self.clf.p) if self.clf.p is not None else None
        for a, b, name in ZONES:
            col = LEVEL_COLORS[name]
            box(L, ys(b), R, ys(a), blend(col, 0.07))
            on = name == cur_zone
            words.append((R + 14 * k, (ys(a) + ys(b)) / 2, name.capitalize(), col if on else blend(col, 0.55),
                          (FONT, 10, "bold" if on else "normal"), "w"))
        for v in [0.0] + [b for _, b, _ in ZONES]:
            y = ys(v)
            if 0 < v < 1:
                hline(L, R, y, GRID, dash=(3, 4))
            words.append((L - 10 * k, y, f"{int(round(v * 100))}%", DIM, (FONT, 9), "e"))

        # time axis
        step = {120: 30, 300: 60, 900: 180, 3600: 600}[span]
        for sec in range(0, span + 1, step):
            x = R - sec / span * (R - L)
            if 0 < sec < span:
                vline(x, T, B, GRID)
            label = "now" if sec == 0 else (f"-{sec}s" if sec < 60 else f"-{sec // 60} min")
            words.append((x, B + 26 * k, label, DIM, (FONT, 9), "center"))
        hline(L, R, B, GRID)

        pts = [h for h in self.hist if h[0] >= (self.hist[-1][0] - span if self.hist else 0)]
        if pts:
            self.draw_lines(pts, span, (L, R, T, B), box, hline, curve, ring, tint, d, words)
        else:
            words.append(((L + R) / 2, (T + B) / 2, "waiting for data...", DIM, (FONT, 14), "center"))

        img = img.reduce(s)
        if self.graph_photo is None or self.graph_photo.width() != W or self.graph_photo.height() != H:
            self.graph_photo = ImageTk.PhotoImage(img)
        else:
            self.graph_photo.paste(img)
        c.delete("all")
        c.create_image(0, 0, image=self.graph_photo, anchor="nw")
        for x, y, text, colour, font, anchor in words:
            c.create_text(x, y, text=text, fill=colour, font=font, anchor=anchor)

    def draw_lines(self, pts, span, area, box, hline, curve, ring, tint, d, words):
        """The moving part of the graph: every estimate's line, the artifact strip and the mark at "now"."""
        k, s = self.k, SS
        L, R, T, B = area
        t_now = pts[-1][0]

        def xs(t):
            return R - (t_now - t) / span * (R - L)

        def ys(p):
            return B - p * (B - T)

        sec_w = max(1.5, (R - L) / span)

        # artifact strip under the plot
        for t, p, _, art in pts:
            if art:
                x = xs(t)
                box(x - sec_w / 2, B + 4 * k, x + sec_w / 2, B + 10 * k, LEVEL_COLORS["artifact"])

        # smoothed focus line, split into runs by zone; artifacts and gaps break the line
        runs, run, prev = [], [], None
        for t, p, _, art in pts:
            if p is None or art or (prev and t - prev[0] > 2.5):
                if run:
                    runs.append(run)
                run, prev = [], None
                continue
            z = zone_of(p)
            if run and z != run[-1][2]:
                runs.append(run)
                run = [prev]                       # start the new run at the last point so the line joins up
            run.append((t, p, z))
            prev = (t, p, z)
        if run:
            runs.append(run)

        lines = []
        for run in runs:                           # the tint under each run first; every line goes over it
            col = LEVEL_COLORS[run[-1][2]]
            line = thin([(xs(t), ys(p)) for t, p, _ in run], 1.5 * k)
            if len(run) == 1:
                line.append((line[0][0] + 0.5, line[0][1]))
            lines.append((line, col))
            tint(line, col)
        # optional raw (unsmoothed) line
        if self.show_raw:
            seg = []
            for t, _, pr, art in pts:
                if pr is None or art:
                    if len(seg) >= 2:
                        curve(seg, blend(FG, 0.35), 1)
                    seg = []
                    continue
                seg.append((xs(t), ys(pr)))
            if len(seg) >= 2:
                curve(seg, blend(FG, 0.35), 1)

        # the other estimates: a thin line each in its own colour, no fill, broken by artifacts and gaps
        for key, _, colour, _ in EXTRAS:
            if not self.show[key]:
                continue
            seg, prev_t, last2 = [], None, None
            for t, p2, art in self.extra_hist[key]:
                if t < t_now - span:
                    continue
                if p2 is None or art or (prev_t is not None and t - prev_t > 2.5):
                    if len(seg) >= 2:
                        curve(seg, colour, 2)
                    seg, prev_t = [], None
                    continue
                seg.append((xs(t), ys(p2)))
                prev_t, last2 = t, (t, p2)
            if len(seg) >= 2:
                curve(seg, colour, 2)
            if last2:
                ring(xs(last2[0]), ys(last2[1]), 4, colour, 2)

        for line, col in lines:
            curve(line, col, 3)

        # current value marker
        last = next((h for h in reversed(pts) if h[1] is not None and not h[3]), None)
        if last:
            x, y = xs(last[0]), ys(last[1])
            col = LEVEL_COLORS[zone_of(last[1])]
            hline(L, R, y, blend(col, 0.4), dash=(2, 3))
            ring(x, y, 7, col, 3)
            ty = min(max(y, T + 12 * k), B - 12 * k)
            d.rounded_rectangle(((x - 58 * k) * s, (ty - 12 * k) * s, (x - 14 * k) * s, (ty + 12 * k) * s),
                                radius=4 * k * s, fill=col)
            words.append((x - 36 * k, ty, f"{int(round(100 * last[1]))}%", BG, (FONT, 10, "bold"), "center"))

    # ------------------------------------------------------------ log
    def log(self, row, level, art):
        day = date.today().isoformat()
        if self.log_w is None or day != self.log_day:
            if self.log_f:
                self.log_f.close()
            d = os.path.join(LOG_DIR, self.user)
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, f"{day}.csv")
            new = not os.path.exists(path)
            if not new:
                widen_log(path)
            self.log_f = open(path, "a", newline="")
            self.log_w = csv.writer(self.log_f)
            self.log_day = day
            if new:
                self.log_w.writerow(LOG_FIELDS)
        self.log_w.writerow([f"{row['t']:.1f}", datetime.fromtimestamp(row["t"]).isoformat(timespec="seconds"),
                             f"{self.clf.p:.3f}" if self.clf.p is not None else "", self.clf.score, level, int(art),
                             int(row["attention"]), int(row["meditation"]), self.clf.source,
                             *[v for key in self.extra for v in self.log_pair(key)], int(self.stream.simulated)])
        if self.sec_total % 10 == 0:
            self.log_f.flush()

    def log_pair(self, key):
        """(estimate, level) of one of the other estimates for the log: empty while it has nothing to show."""
        p = self.reading(key)
        return [f"{p:.3f}" if p is not None else "", self.extra[key].level if p is not None else ""]

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.withdraw()                          # gone from the screen at once; letting go of the band can
            self.update_idletasks()                  # take a few seconds
        except tk.TclError:
            pass
        self.stream.stop()
        if self.link is not None:
            self.link.close()
        if self.log_f:
            self.log_f.close()
        if self.clf is not None:                     # a session was started (not closed on the name screen)
            counted = max(self.sec_total - self.sec_art, 1)
            parts = ", ".join(f"{n} {self.sec_level.get(n, 0) / counted * 100:.0f}%" for n in LEVEL_NAMES)
            print(f"{self.user} ({self.clf.source}): {mmss(self.sec_total)} logged: {parts}; "
                  f"longest deep focus {mmss(self.best_deep)}")
            for key, title, _, _ in EXTRAS:
                n2 = sum(self.sec_extra[key].values())
                if not n2:
                    continue
                parts = ", ".join(f"{n} {self.sec_extra[key].get(n, 0) / n2 * 100:.0f}%" for n in LEVEL_NAMES)
                n, agree = self.cmp[key]
                same = (f"; same side as the {MAIN_NAMES[self.clf.source]} {agree / n * 100:.0f}% of "
                        f"{mmss(n)}") if n else ""
                print(f"{title.lower()}: {parts}{same}")
        try:
            self.destroy()
        except tk.TclError:
            pass


def widen_log(path):
    """A log started before the newest columns existed (no calibration, then SingLEM and BrainFlow): give its
    header the new columns, so the rows appended today line up (its old rows simply have them empty)."""
    with open(path, newline="") as fh:
        lines = fh.read().splitlines()
    head = lines[0].split(",") if lines else []
    if head and head != LOG_FIELDS and head == LOG_FIELDS[:len(head)]:
        lines[0] = ",".join(LOG_FIELDS)
        with open(path, "w", newline="") as fh:
            fh.write("\r\n".join(lines) + "\r\n")


# ---------------------------------------------------------------- report mode
def report(day):
    USER = ARG_USER or current_user() or "user"
    path = os.path.join(LOG_DIR, slug(USER), f"{day}.csv")
    if not os.path.exists(path):
        print(f"no focus log for {USER} on {day}\n  ({path})")
        return
    hours = collections.defaultdict(collections.Counter)
    streak = best = simulated = 0
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("sim") == "1":                  # a made-up signal says nothing about the person's day
                simulated += 1
                streak = 0
                continue
            h = hours[r["time"][11:13]]
            h["total"] += 1
            if r["artifact"] == "1":
                h["artifact"] += 1
            else:
                h[r.get("level", "unknown")] += 1
            if r.get("level") == "deep focus" and r["artifact"] == "0":
                streak += 1
                best = max(best, streak)
            else:
                streak = 0
    print(f"Focus log   {USER}   {day}")
    if simulated:
        print(f"left out: {simulated / 60:.1f} min read from a simulated signal")
    if not hours:
        print("nothing else was logged that day")
        return
    print(f"{'hour':>5} {'minutes':>8} {'deep':>6} {'focused':>8} {'distr.':>7} {'much':>6} {'artif.':>7}")
    tot = collections.Counter()
    for hh in sorted(hours):
        h = hours[hh]
        tot.update(h)
        n = max(h["total"] - h["artifact"], 1)
        print(f"{hh:>4}h {h['total'] / 60:8.1f} {h['deep focus'] / n * 100:5.0f}% {h['focused'] / n * 100:7.0f}% "
              f"{h['distracted'] / n * 100:6.0f}% {h['much distracted'] / n * 100:5.0f}% {h['artifact'] / max(h['total'], 1) * 100:6.0f}%")
    n = max(tot["total"] - tot["artifact"], 1)
    print(f"total {tot['total'] / 60:.1f} min: deep {tot['deep focus'] / n * 100:.0f}%, focused {tot['focused'] / n * 100:.0f}%, "
          f"distracted {tot['distracted'] / n * 100:.0f}%, much distracted {tot['much distracted'] / n * 100:.0f}%, "
          f"longest deep focus {mmss(best)}")


def main():
    if "--report" in sys.argv:
        report(arg("--report") or date.today().isoformat())
    else:
        app = FocusApp()
        try:
            app.mainloop()
        except KeyboardInterrupt:
            app.close()


if __name__ == "__main__":
    main()
