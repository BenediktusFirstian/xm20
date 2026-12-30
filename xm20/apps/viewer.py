"""
xm20.py viewer - live view of the XM20 (XMind20) band: the raw EEG, the brainwave bands and a predicted state.

  python xm20.py viewer                # live from the band
  python xm20.py viewer --sim          # synthetic data, no band needed
  python xm20.py viewer --seconds 300  # stop by itself after 5 minutes
  python xm20.py viewer --log          # also append the raw data to data/raw/eeg.csv and esense.csv

Two graphs and an info panel
  top     raw EEG, last 5 s (blue line = blink, red line = jaw clench)
  bottom  delta / theta / alpha / beta / gamma: each band's share of the signal, last 60 s. Delta is
          labelled "eyes" and gamma "muscle", because at the forehead that is mostly what they are
  right   predicted state and why, signal quality, the main band ratios, each band's share now, the band's
          own attention and meditation scores, blinks, clenches, device

How it is drawn
  The EEG line moves about 30 times a second; the state, the band graph and the words are worked out 4 times a
  second, as before. Only the moving lines are drawn each frame, over a kept picture of the axes; the axes
  themselves are drawn again only when the window is resized, and the height scales hold still (class Scale)
  and are drawn onto that kept picture when they do change. The words are the window's own labels. The window can be resized: the graphs take the
  room, the panel keeps its width.

Which band
  The viewer is also where a band is connected and chosen; the other apps then use the same one. The band that
  streamed last is saved (data/band.txt) and connects by itself when it is in range. With no saved band, or
  when the saved one has not shown up after a few seconds, the nearest band in range connects and is saved in
  its place. While it searches, the panel lists the saved band and the bands it hears. N switches to another
  band in range at once (and saves that one); with no other band in range it comes back to the same one.

No user or model. The predicted state comes from the raw EEG alone: contact and artifact checks,
then ratios of theta, alpha and beta (4-25 Hz, blinks and clenches cut out) and the signal's roughness
(muscle), compared with this session's own quiet seconds (so it needs a 30 s warm-up).
Nothing is saved unless --log is given.

Caveat: one dry forehead electrode. The bands and states are standard heuristics, not clinical measurements.
"""
import collections
import csv
import os
import queue
import sys
import textwrap
import time

import numpy as np

from xm20.stream import XM20Stream, FS, KNOWN_WAIT_S, remembered_band
from xm20.features import BANDS, SLOW_S, slow_spectrum, clean_mask, muscle
from xm20.paths import RAW_DIR
from xm20.ui import newest_time

SIM = "--sim" in sys.argv
LOG = "--log" in sys.argv
SECONDS = None
if "--seconds" in sys.argv:
    try:
        SECONDS = float(sys.argv[sys.argv.index("--seconds") + 1])
    except (IndexError, ValueError):
        pass

# The graph shows everything the electrode picks up. Beta stops at 25 Hz, as in the focus features: above that
# the forehead signal is mostly muscle, and below 4 Hz mostly the eyes, so those two bands are labelled as such
# and take no part in the predicted state.
BAND_DEFS = [("Delta", 1, 4), ("Theta", 4, 8), ("Alpha", 8, 13), ("Beta", 13, 25), ("Gamma", 25, 45)]
BAND_LABELS = {"Delta": "Delta (eyes)", "Gamma": "Gamma (muscle)"}
BAND_COLORS = ["#a78bfa", "#3ea6ff", "#00b894", "#e1a100", "#ff5d5d"]
SLOW_N = int(SLOW_S * FS)
CLEAN_MIN = 2             # fewer blink-free 2 s spectra than this in the last 8 s: the ratios are not trusted
EYES_CLOSED_ALPHA = 0.4   # alpha's share of theta + alpha + beta; about a quarter with no alpha rhythm at all
RAW_S = 5                 # span of the EEG graph
BANDS_S = 60              # span of the band graph
STEP_S = 0.25             # analysis step: the state, the band graph and the words
FRAME_MS = 33             # the EEG line is redrawn this often (about 30 times a second)
SHOW_DELAY_S = 0.25       # the EEG line is shown this late, so a burst of samples slides in from the right edge
SCALE_HOLD_S = 8.0        # a graph's height scale narrows only after the data stayed smaller for this long
PANEL_W = 360             # width of the info panel, in layout pixels
PAPER, PLOT = "#17122e", "#251d4a"      # the window's background and a graph's: xm20/ui.py BG and PANEL
INK, FADED, RULE = "#e6e3f5", "#5d5496", "#342b5f"  # the signal and the text; the signal when stale; grid lines
BANNER_IDLE = "#4d4480"   # the banner while nothing is known yet (GREY is for text: too light under white)
HISTORY_S = 180           # how far back "this session's normal" reaches
WARMUP_S = 30
SMOOTH_STEPS = 12         # the state reads the mean of the last ~3 s, not one noisy 2 s window
HOLD_S = 2.0              # a new state must hold this long before it shows (contact and artifact show at once)
STALE_S = 3.0             # no samples for this long = connection lost

GREEN, ORANGE, RED, GREY, BLUE, PURPLE = "#00b894", "#f08a5d", "#ff5d5d", "#9a93c0", "#2f9bf0", "#a78bfa"
STATE_COLORS = {
    "focused": BLUE, "relaxed": GREEN, "eyes closed": PURPLE, "drowsy": "#d28bff", "tense": ORANGE,
    "neutral": GREY, "movement / muscle": ORANGE, "poor contact": RED, "no skin contact": RED,
    "settling in": GREY, "warming up": GREY,
}
SHOW_AT_ONCE = ("no skin contact", "poor contact", "movement / muscle", "settling in", "warming up")


def connection_state(stream, sim):
    """Return (label, colour, connected?) for the banner. The words before the two spaces are the short form."""
    if stream.status.startswith("error"):
        return f"BLUETOOTH ERROR  {stream.status[6:]}", RED, False
    if stream.status != "streaming" and not sim:
        st = stream.status
        label = {"connecting": f"CONNECTING  to the band {stream.band or ''}...",
                 "scanning": (f"SEARCHING  for the saved band {stream.seeking}..." if stream.seeking
                              else "SEARCHING  no saved band yet: looking for any XMind20..."),
                 "reconnecting": "CONNECTION LOST  reconnecting...",
                 "no other band found": "NOT CONNECTED  no other band in range: going back to the last one...",
                 "band not found, retrying": "NOT CONNECTED  no band found. Is it on? Is the phone app closed?"}.get(st, st)
        return label, BLUE if st in ("connecting", "scanning") else GREY, False
    if stream.raw and time.time() - stream.raw[-1][0] > STALE_S:
        return "CONNECTION LOST  no data for a few seconds, reconnecting...", RED, False
    if not stream.raw:
        return "CONNECTED  waiting for first data...", GREY, True
    contact, hum = stream.contact()     # from the signal itself: the band's poorSignal reads 200 on any weak contact
    if contact == "off":
        return "OFF SKIN  no usable signal. Move the band onto bare forehead skin.", RED, True
    if contact == "weak":
        return f"WEAK CONTACT  usable: mains hum ({hum:.0f}) is filtered out, the readings are noisier.", ORANGE, True
    return "CONNECTED  signal good", GREEN, True


def band_search_lines(stream):
    """The info panel while no band is connected: the saved band, the bands heard so far, and what happens next."""
    saved = remembered_band()
    lines = [f"Saved band   {saved or 'none yet'}", "", "Bands in range"]
    heard = sorted(stream.in_range.items(), key=lambda kv: -kv[1][0])
    for address, (rssi, named) in heard:
        note = "saved" if saved and address.upper() == saved.upper() else "" if named else "no name"
        lines.append(f"  {address}  {rssi:4d} dBm  {note}".rstrip())
    if not heard:
        lines.append("  none heard yet")
    lines.append("")
    if saved:
        lines += ["The saved band connects by itself when",
                  f"it is in range. After {KNOWN_WAIT_S:.0f} s without it the",
                  "nearest band connects and is saved",
                  "in its place.",
                  "",
                  "N = connect to another band now"]
    else:
        lines += ["The nearest band connects by itself",
                  "and is saved for next time."]
    lines += ["",
              "Checklist",
              "  1. Band switched on (light blinking)",
              "  2. XNeuro app closed / disconnected",
              "  3. No other XM20 program running",
              "  4. Band within a few metres",
              "  5. This computer's Bluetooth on"]
    return lines


# ---------------------------------------------------------------- signal maths
def rel_bands(sig):
    """Each band's share of the 1-45 Hz power in one window of raw EEG."""
    x = sig - sig.mean()
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / FS)
    tot = X[(f >= 1) & (f < 45)].sum() + 1e-9
    return {name: float(X[(f >= lo) & (f < hi)].sum() / tot) for name, lo, hi in BAND_DEFS}


def rolling(values, n=4):
    """Trailing mean over n steps (about 1 s), for a calmer band graph."""
    a = np.asarray(values, dtype=float)
    return a if len(a) < n else np.convolve(a, np.ones(n) / n, mode="valid")


# ---------------------------------------------------------------- analysis
class Analyzer:
    """Band shares for the graph and ratios for the predicted state, every step. No user data of any kind.

    The graph's shares come straight from the last 2 s, eyes and muscle included. The state does not: its
    ratios use theta, alpha and beta (4-25 Hz) only, from the median of the last 8 s of 2 s spectra that miss
    every blink and clench (the focus model's slow spectrum). Delta used to sit in the "drowsy" ratio, and at
    the forehead delta is mostly eye movement, so a few blinks read as drowsiness."""
    KEYS = ("relax", "engage", "drowsy", "tension", "alpha")

    def __init__(self, stream: XM20Stream):
        self.s = stream
        self.t0 = time.time()
        n = int(HISTORY_S / STEP_S)
        self.hist = collections.deque(maxlen=n)
        self.base = {k: collections.deque(maxlen=n) for k in self.KEYS}   # smoothed values from quiet seconds
        self.sm = None                  # the last smoothed ratios, held while no step is clean
        self.state, self.why = "warming up", ""
        self.state_since = self.t0
        self.cand, self.cand_since = None, self.t0
        self.state_time = collections.Counter()
        self.markers = collections.deque(maxlen=60)

    def step(self):
        s = self.s
        try:
            while True:
                kind, t, _ = s.events.get_nowait()
                self.markers.append((t, kind))
        except queue.Empty:
            pass
        if len(s.raw) < FS * 2:
            return None
        now = time.time()
        tail = list(s.raw)[-SLOW_N:]
        ts = np.array([t for t, _ in tail], dtype=float)
        v = np.array([x for _, x in tail], dtype=float)
        raw = v[-FS * 2:]
        rb = rel_bands(raw)                           # for the graph: eyes and muscle included
        bad = s.bad_intervals(now, SLOW_S + 1)
        f, P, n_clean = slow_spectrum(ts, v, bad)     # for the state: blinks and clenches cut out
        th, a, b = (float(P[(f >= lo) & (f < hi)].sum()) for lo, hi in
                    (BANDS["theta"], BANDS["alpha"], BANDS["beta"]))
        contact, hum = s.contact()
        m = {"t": now, "signal": s.latest.get("poorSignal", 200), "contact": contact, "hum": hum,
             "relax": a / (b + 1e-6),                 # alpha/beta: up when calm
             "engage": b / (a + th + 1e-6),           # beta/(alpha+theta), beta to 25 Hz: up when mentally busy
             "drowsy": th / (a + b + 1e-6),           # theta against the faster rhythms; no delta (the eyes)
             "tension": muscle(raw, clean_mask(ts[-len(raw):], bad)),   # roughness of the raw signal: muscle
             "alpha": a / (th + a + b + 1e-6),        # alpha's share of the EEG range
             "strongest": max((("Theta", th), ("Alpha", a), ("Beta", b)), key=lambda kv: kv[1])[0],
             "p2p": float(raw[-FS // 2:].max() - raw[-FS // 2:].min()), **rb}
        artifact = s.seconds_since_clench() < 1.5 or m["p2p"] > 600
        m["artifact"] = artifact
        m["skip"] = artifact or n_clean < CLEAN_MIN   # too much blinking to trust the ratios: not a state by itself
        self.hist.append(m)
        recent = [h for h in list(self.hist)[-SMOOTH_STEPS:] if not h["skip"]]   # a clench is not "focus"
        if recent:
            self.sm = {k: float(np.mean([h[k] for h in recent])) for k in self.KEYS}
        sm = self.sm or {k: m[k] for k in self.KEYS}
        if not m["skip"] and m["contact"] != "off" and s.seconds_since_clench() > 2:
            for k in self.KEYS:
                self.base[k].append(sm[k])
        self._classify(m, sm, now, artifact)
        return m

    def z(self, key, value):
        a = np.asarray(self.base[key], dtype=float)
        sd = a.std() if len(a) >= 20 else 0
        return float((value - a.mean()) / sd) if sd > 1e-9 else 0.0

    def _classify(self, m, sm, now, artifact):
        if m["contact"] == "off":
            new, why = "no skin contact", "only noise is coming in: move the band onto bare forehead skin"
        elif artifact:
            new, why = "movement / muscle", "a jaw clench or big movement is swamping the EEG"
        elif now - self.t0 < WARMUP_S or len(self.base["relax"]) < 20:
            left = int(WARMUP_S - (now - self.t0)) + 1
            new = "settling in"
            why = (f"learning this session's normal, {left} s left" if left > 0
                   else "learning this session's normal: needs a few more quiet seconds")
        else:
            zs = {k: self.z(k, sm[k]) for k in self.KEYS}
            if zs["alpha"] > 1.5 and sm["alpha"] > EYES_CLOSED_ALPHA:
                new, why = "eyes closed", (f"alpha is {sm['alpha'] * 100:.0f}% of the 4-25 Hz signal, far above "
                                           f"this session's normal ({zs['alpha']:+.1f} SD)")
            elif zs["drowsy"] > 1.0:
                new, why = "drowsy", (f"theta up against alpha and beta ({zs['drowsy']:+.1f} SD), "
                                      "blinks left out")
            elif zs["tension"] > 1.2:                 # before "focused": muscle also spills into beta
                new, why = "tense", (f"the signal is rougher than this session's normal ({zs['tension']:+.1f} SD): "
                                     "forehead or jaw muscle")
            elif zs["engage"] > 0.8:
                new, why = "focused", f"beta up against alpha and theta ({zs['engage']:+.1f} SD)"
            elif zs["relax"] > 0.8:
                new, why = "relaxed", f"alpha up against beta ({zs['relax']:+.1f} SD)"
            else:
                new, why = "neutral", "no band stands out from this session's normal"
        if new != self.cand:
            self.cand, self.cand_since = new, now
        if new != self.state and (new in SHOW_AT_ONCE or self.state in SHOW_AT_ONCE
                                  or now - self.cand_since >= HOLD_S):
            self.state_time[self.state] += now - self.state_since
            self.state, self.state_since = new, now
        if new == self.state:
            self.why = why

    def restart(self):
        """Another band is coming: learn this session's normal again. The time per state so far is kept."""
        now = time.time()
        self.state_time[self.state] += now - self.state_since
        self.t0 = self.state_since = self.cand_since = now
        self.hist.clear()
        for d in self.base.values():
            d.clear()
        self.sm, self.cand = None, None
        self.state, self.why = "warming up", ""
        self.markers.clear()

    def close(self):
        self.state_time[self.state] += time.time() - self.state_since


# ---------------------------------------------------------------- optional CSV logging (--log)
class Logger:
    """Appends every raw sample and every eSense packet to CSV as they arrive."""

    def __init__(self, stream: XM20Stream):
        os.makedirs(RAW_DIR, exist_ok=True)
        self.eeg_f = open(os.path.join(RAW_DIR, "eeg.csv"), "a", newline="")
        self.es_f = open(os.path.join(RAW_DIR, "esense.csv"), "a", newline="")
        self.eeg_w = csv.writer(self.eeg_f)
        self.es_w = csv.writer(self.es_f)
        if self.eeg_f.tell() == 0:
            self.eeg_w.writerow(["unix_time", "raw"])
        if self.es_f.tell() == 0:
            self.es_w.writerow(["unix_time", "key", "value"])
        self.n = 0
        stream.on_raw_cb = self.on_raw
        stream.on_esense_cb = self.on_esense

    def on_raw(self, t, v):
        self.eeg_w.writerow([f"{t:.4f}", v])
        self.n += 1
        if self.n % 2560 == 0:          # flush every 10 s
            self.eeg_f.flush()

    def on_esense(self, t, es):
        for k, v in es.items():
            self.es_w.writerow([f"{t:.3f}", k, v])
        self.es_f.flush()

    def close(self):
        self.eeg_f.close()
        self.es_f.close()


# ---------------------------------------------------------------- smooth drawing
def nice_limits(lo, hi):
    """(lo, hi) widened to round numbers: steps of 1, 2 or 5 times a power of ten, about four to the span."""
    span = max(hi - lo, 1e-9)
    step = 10.0 ** np.floor(np.log10(span / 4))
    step *= next(k for k in (1, 2, 5, 10) if k * step >= span / 4)
    return float(np.floor(lo / step) * step), float(np.ceil(hi / step) * step)


class Scale:
    """A graph's limits, held still. They widen at once when the data goes outside them, and narrow only after
    the data has fitted in a smaller range for hold_s seconds, to the widest range it needed in that time. So a
    blink passing through no longer makes the whole trace shrink and spring back."""

    def __init__(self, hold_s=SCALE_HOLD_S):
        self.hold_s = hold_s
        self.lim = None
        self.small, self.small_since = None, None

    def update(self, lo, hi, now):
        """Feed the limits the data wants now. True when the limits to draw have changed."""
        if self.lim is None or lo < self.lim[0] or hi > self.lim[1]:
            self.lim = (min(lo, self.lim[0]), max(hi, self.lim[1])) if self.lim else (lo, hi)
            self.small, self.small_since = None, None
            return True
        if (lo, hi) == self.lim:
            self.small, self.small_since = None, None
            return False
        self.small = (lo, hi) if self.small is None else (min(lo, self.small[0]), max(hi, self.small[1]))
        self.small_since = self.small_since or now
        if now - self.small_since >= self.hold_s and self.small != self.lim:
            self.lim, self.small, self.small_since = self.small, None, None
            return True
        return False


# ---------------------------------------------------------------- window
def main():
    import tkinter as tk

    import matplotlib
    import matplotlib.style
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    from matplotlib.gridspec import GridSpec
    from matplotlib.ticker import PercentFormatter
    from matplotlib.transforms import Bbox

    from xm20.ui import FONT, fine_timer, sharp_windows, ui_scale

    sharp_windows()
    fine_timer()
    matplotlib.rcParams.update({
        "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
        "figure.facecolor": PAPER, "axes.facecolor": PLOT, "axes.edgecolor": RULE, "axes.labelcolor": GREY,
        "text.color": INK, "xtick.color": GREY, "ytick.color": GREY, "axes.grid": True, "grid.color": RULE,
        "grid.linewidth": 0.8, "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0})

    stream = XM20Stream(sim=SIM).start()
    an = Analyzer(stream)
    logger = Logger(stream) if LOG else None
    t_end = time.time() + SECONDS if SECONDS else None

    root = tk.Tk()
    k = ui_scale(root)                                   # real pixels per layout pixel (1.25 at 125%)
    px = lambda n: int(round(n * k))
    title = "XM20 viewer" + (" (simulation)" if SIM else "")
    root.title(title)
    root.configure(bg=PAPER)
    # as large as the old 1400 x 800 figure where the screen has the room, and never larger than the screen
    w = min(px(1400), int(root.winfo_screenwidth() * 0.94))
    h = min(px(830), int(root.winfo_screenheight() * 0.84))
    root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{max(0, (root.winfo_screenheight() - h) // 3)}")
    root.minsize(px(760), px(470))

    # the words are the window's own labels: sharp at any size, and they cost nothing to change. (Drawn by the
    # graph library, the panel alone took a tenth of a second to redraw.)
    banner = tk.Label(root, text="starting...", bg=BANNER_IDLE, fg="white", font=(FONT, 13, "bold"), pady=px(7))
    banner.pack(fill="x", padx=px(14), pady=(px(10), px(4)))
    panel = tk.Frame(root, bg=PAPER, width=px(PANEL_W))
    panel.pack(side="right", fill="y", padx=(0, px(12)), pady=(0, px(8)))
    panel.pack_propagate(False)                          # a longer line of text must not push the graphs about
    tk.Label(panel, text="Predicted state:", bg=PAPER, fg=GREY, font=(FONT, 11), anchor="w").pack(fill="x", pady=(px(8), 0))
    state_lbl = tk.Label(panel, text="", bg=PAPER, fg=GREY, font=(FONT, 22, "bold"), anchor="w")
    state_lbl.pack(fill="x")
    why_lbl = tk.Label(panel, text="", bg=PAPER, fg=GREY, font=(FONT, 10), anchor="w", justify="left",
                       wraplength=px(PANEL_W - 10))
    why_lbl.pack(fill="x", pady=(0, px(8)))
    info_lbl = tk.Label(panel, text="", bg=PAPER, fg=INK, font=("Consolas", 10), anchor="nw", justify="left")
    info_lbl.pack(fill="x")
    tk.Label(panel, text="One forehead channel. Delta here is mostly eye movement and blinks, not sleep; gamma is "
                         "mostly muscle. The state uses theta, alpha and beta only, compared with this session. "
                         "Try closing your eyes for 10 s: alpha rises.",
             bg=PAPER, fg=GREY, font=(FONT, 8), anchor="w", justify="left", wraplength=px(PANEL_W - 10)
             ).pack(side="bottom", fill="x")

    fig = Figure(dpi=100 * k, facecolor=PAPER)
    gs = GridSpec(2, 1, figure=fig, hspace=0.36, top=0.94, bottom=0.09, left=0.085, right=0.985)
    ax_raw, ax_bands = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
    canvas = FigureCanvasTkAgg(fig, master=root)
    canvas.get_tk_widget().config(bg=PAPER, highlightthickness=0)
    canvas.get_tk_widget().pack(side="left", fill="both", expand=True, padx=(px(6), 0), pady=(0, px(6)))

    # everything that moves is "animated": the library leaves it out of its own (slow) drawing, and each frame
    # puts just these lines back over a kept picture of the rest
    (l_raw,) = ax_raw.plot([], [], lw=0.8, color=INK, animated=True)
    ax_raw.set_title(f"EEG, last {RAW_S} s   (blue = blink, red = jaw clench)", loc="left")
    ax_raw.set_xlim(-RAW_S, 0)
    ax_raw.set_ylabel("raw (device units)")
    nodata = ax_raw.text(0.5, 0.5, "", ha="center", va="center", fontsize=13, color=GREY, transform=ax_raw.transAxes,
                         animated=True)
    marker_lines = []                                    # a pool: one line per blink or clench in view

    band_lines = [ax_bands.plot([], [], color=c, lw=1.8, label=BAND_LABELS.get(name, name), animated=True)[0]
                  for (name, _, _), c in zip(BAND_DEFS, BAND_COLORS)]
    ax_bands.set_title(f"Frequency bands, last {BANDS_S} s", loc="left")
    ax_bands.set_xlim(-BANDS_S, 0)
    ax_bands.set_ylim(0, 0.4)
    ax_bands.set_xlabel("seconds ago")
    ax_bands.set_ylabel("share of the signal")
    ax_bands.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax_bands.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=9, ncol=5, frameon=False,
                    handlelength=1.4, columnspacing=1.2)

    # Three layers a graph: base (title, frame, time axis), then the height scale with its grid lines, then the
    # moving lines. The library draws the base (slow: a quarter of a second, mostly its text); the scale is drawn
    # onto a copy of it when it changes; a frame puts the lines over that copy.
    ax_raw.yaxis.set_animated(True)
    ax_bands.yaxis.set_animated(True)
    base = {"raw": None, "bands": None}
    kept = {"raw": None, "bands": None}
    stale = set()                                        # graphs whose height scale changed since it was drawn
    raw_scale, band_scale = Scale(), Scale()
    shown = {"banner": None, "state": None, "why": None, "info": None, "live": False, "m": None}
    timing = {"next_step": 0.0, "closing": False}

    def put(label, key, **config):
        """Change a label only when it really changes."""
        if shown[key] != config:
            shown[key] = config
            label.config(**config)

    def area(ax):
        """The graph and the strip left of it that holds its height scale, in the figure's pixels."""
        b, pad = ax.bbox, 14 * k
        return Bbox.from_extents(0, b.y0 - pad, b.x1 + 2, b.y1 + pad)

    def draw_scale(ax, key):
        canvas.restore_region(base[key])
        ax.draw_artist(ax.yaxis)
        kept[key] = canvas.copy_from_bbox(area(ax))
        stale.discard(key)

    def paint(ax, artists, key):
        if base[key] is None:
            return
        if key in stale:
            draw_scale(ax, key)
        canvas.restore_region(kept[key])
        for a in artists:
            if a.get_visible():
                ax.draw_artist(a)
        canvas.blit(area(ax))

    def paint_raw():
        paint(ax_raw, [l_raw, *marker_lines, nodata], "raw")

    def paint_bands():
        paint(ax_bands, band_lines, "bands")

    def on_draw(_event):                                 # the library drew the base (at the start, after a resize)
        for ax, key, artists in ((ax_raw, "raw", [l_raw, *marker_lines, nodata]), (ax_bands, "bands", band_lines)):
            base[key] = canvas.copy_from_bbox(area(ax))
            draw_scale(ax, key)
            for a in artists:
                if a.get_visible():
                    ax.draw_artist(a)

    def on_resize(_event):
        base["raw"] = base["bands"] = None               # the kept pictures have the old size: wait for the redraw

    canvas.mpl_connect("draw_event", on_draw)
    canvas.mpl_connect("resize_event", on_resize)

    def analyse(now):
        """Four times a second: the connection, the predicted state, the band graph and the words."""
        label, colour, connected = connection_state(stream, SIM)
        short, _, rest = label.partition("  ")
        put(banner, "banner", text=label, bg=BANNER_IDLE if colour == GREY else colour)
        root.title(f"{title}  [{short}]")
        m = an.step() if connected else None
        shown["live"], shown["m"] = bool(m), m
        nodata.set_text("no data yet" if not m and not stream.raw else "")
        if not m:
            if not connected:
                put(state_lbl, "state", text=short, fg=RED if "LOST" in short or "ERROR" in short else colour)
                put(why_lbl, "why", text=rest.strip())
                put(info_lbl, "info", text="\n".join(band_search_lines(stream)))
                l_raw.set_color(FADED)
            return
        l_raw.set_color(INK)
        hist = [h for h in an.hist if h["t"] >= now - BANDS_S]
        ago = np.array([h["t"] - now for h in hist])
        top = 0.2
        for i, (name, _, _) in enumerate(BAND_DEFS):
            vals = rolling([h[name] for h in hist])
            band_lines[i].set_data(ago[len(ago) - len(vals):], vals)
            top = max(top, float(vals.max()) if len(vals) else 0)
        if band_scale.update(0.0, min(1.0, float(np.ceil(top * 1.15 * 10) / 10)), now):
            ax_bands.set_ylim(*band_scale.lim)
            stale.add("bands")

        st = an.state
        put(state_lbl, "state", text=st.upper(), fg=STATE_COLORS.get(st, GREY))
        put(why_lbl, "why", text=an.why)
        sig_word = {"good": f"good (hum {m['hum']:.0f})",
                    "weak": f"weak, usable (hum {m['hum']:.0f})"}.get(m["contact"], "OFF SKIN")
        elapsed = int(now - an.t0)
        di = stream.device_info
        put(info_lbl, "info", text="\n".join([
            f"Signal       {sig_word}",
            f"Strongest    {m['strongest']}   of theta/alpha/beta",
            f"Alpha/beta   {m['relax']:5.2f}   calm when high",
            f"Engagement   {m['engage']:5.2f}   beta/(alpha+theta)",
            "",
            "Share of the signal now",
            *[f"  {BAND_LABELS.get(name, name):15}{m[name] * 100:4.0f}%" for name, _, _ in BAND_DEFS],
            "",
            "Band's own scores",
            f"Signal flag  {m['signal']:>5}   0 good, 200 off skin",    # its scores stay 0 until this is 0
            f"Attention    {stream.latest.get('attention', 0):>5}",
            f"Meditation   {stream.latest.get('meditation', 0):>5}",
            "",
            f"Blinks       {stream.blink_count:>5}   {stream.blink_rate():.0f}/min",
            f"Clenches     {stream.clench_count:>5}",
            "",
            f"Running      {elapsed // 60:02d}:{elapsed % 60:02d}",
            f"Device       {di.get('manufacturer', '?')} {di.get('model', '')}",
            f"Firmware     {di.get('firmware', '?')}",
            f"Logging      {'on: data/raw/' if LOG else 'off'}",
        ] + ([] if SIM else [
            "",
            f"Band         {di.get('address', '?')}" + ("   via the hub" if stream.via_hub else ""),
            "             " + ("new: saved for next time" if stream.band_new else "the saved band"),
            "N = switch to another band",
        ])))

    def trace(now):
        """Every frame: the EEG line, moved on by the clock, and the blink and clench marks."""
        if not shown["live"]:
            return
        raw = list(stream.raw)[-(FS * (RAW_S + 1)):]
        if len(raw) < 2:
            return
        ys = np.array([v for _, v in raw], dtype=float)
        # each sample at its own time on the band's even clock, shown SHOW_DELAY_S late: the newest burst is
        # still off the right edge when it arrives, and slides in instead of popping up
        edge = now - SHOW_DELAY_S
        xs = (newest_time([t for t, _ in raw]) - edge) - np.arange(len(ys))[::-1] / FS
        l_raw.set_data(xs, ys)
        seen = ys[(xs >= -RAW_S) & (xs <= 0)]
        if len(seen) and raw_scale.update(*nice_limits(float(seen.min()) - 20, float(seen.max()) + 20), now):
            ax_raw.set_ylim(*raw_scale.lim)
            stale.add("raw")
        marks = [(mt - edge, kind) for mt, kind in an.markers if -RAW_S <= mt - edge <= 0]
        while len(marker_lines) < len(marks):
            marker_lines.append(ax_raw.axvline(0, alpha=0.6, lw=1.5, animated=True))
        for line, mark in zip(marker_lines, marks + [None] * len(marker_lines)):
            line.set_visible(mark is not None)
            if mark:
                line.set_xdata([mark[0], mark[0]])
                line.set_color(BLUE if mark[1] == "blink" else RED)

    def close():
        if not timing["closing"]:
            timing["closing"] = True
            root.withdraw()                              # the window goes at once; the band is let go after it
            root.after(0, root.quit)

    def frame():
        if timing["closing"]:
            return
        started = time.perf_counter()
        now = time.time()
        if t_end is not None and now >= t_end:
            close()
            return
        stepped = now >= timing["next_step"]
        if stepped:
            timing["next_step"] = now + STEP_S
            analyse(now)
        trace(now)
        paint_raw()                                      # (nothing while a resize waits for its complete drawing)
        if stepped or "bands" in stale:
            paint_bands()
        root.after(max(1, FRAME_MS - int((time.perf_counter() - started) * 1000)), frame)

    def on_key(event):
        if (event.keysym or "").lower() == "n" and not SIM:   # another band: forget the saved one, take the next nearest
            stream.switch_band()
            an.restart()

    root.bind("<Key>", on_key)
    root.protocol("WM_DELETE_WINDOW", close)
    canvas.draw_idle()
    root.after(50, frame)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop()
        if logger:
            logger.close()
        an.close()
        try:
            root.destroy()
        except tk.TclError:
            pass
        total = sum(an.state_time.values()) or 1
        print("\nTime per predicted state")
        for st, secs in an.state_time.most_common():
            print(f"  {st:20} {secs / total * 100:5.1f}%  ({int(secs)} s)")
        print(f"  blinks {stream.blink_count}, clenches {stream.clench_count}, samples {stream.samples}")
        if LOG:
            print("Raw data appended to data/raw/eeg.csv and esense.csv")


if __name__ == "__main__":
    main()
