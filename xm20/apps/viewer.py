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
  right   predicted state and why, signal quality, the main band ratios, the band's own attention and
          meditation scores, blinks, clenches, device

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
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from matplotlib.ticker import PercentFormatter

from xm20.stream import XM20Stream, FS, KNOWN_WAIT_S, remembered_band
from xm20.features import BANDS, SLOW_S, slow_spectrum, clean_mask, muscle
from xm20.paths import RAW_DIR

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
BAND_COLORS = ["#6c5ce7", "#0984e3", "#00b894", "#e1a100", "#d63031"]
SLOW_N = int(SLOW_S * FS)
CLEAN_MIN = 2             # fewer blink-free 2 s spectra than this in the last 8 s: the ratios are not trusted
EYES_CLOSED_ALPHA = 0.4   # alpha's share of theta + alpha + beta; about a quarter with no alpha rhythm at all
RAW_S = 5                 # span of the EEG graph
BANDS_S = 60              # span of the band graph
STEP_S = 0.25             # refresh and analysis step
HISTORY_S = 180           # how far back "this session's normal" reaches
WARMUP_S = 30
SMOOTH_STEPS = 12         # the state reads the mean of the last ~3 s, not one noisy 2 s window
HOLD_S = 2.0              # a new state must hold this long before it shows (contact and artifact show at once)
STALE_S = 3.0             # no samples for this long = connection lost

GREEN, ORANGE, RED, GREY, BLUE, PURPLE = "#00b894", "#e17055", "#d63031", "#636e72", "#0984e3", "#6c5ce7"
STATE_COLORS = {
    "focused": BLUE, "relaxed": GREEN, "eyes closed": PURPLE, "drowsy": "#8e44ad", "tense": ORANGE,
    "neutral": GREY, "movement / muscle": ORANGE, "poor contact": RED, "no skin contact": RED,
    "settling in": GREY, "warming up": GREY,
}
SHOW_AT_ONCE = ("no skin contact", "poor contact", "movement / muscle", "settling in", "warming up")

try:
    plt.style.use("seaborn-v0_8-whitegrid")
except OSError:
    pass
plt.rcParams.update({"font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold"})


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


# ---------------------------------------------------------------- window
def main():
    stream = XM20Stream(sim=SIM).start()
    an = Analyzer(stream)
    logger = Logger(stream) if LOG else None
    t_end = time.time() + SECONDS if SECONDS else None

    plt.ion()
    fig = plt.figure(figsize=(14, 8), facecolor="#f7f8fa")
    fig.canvas.manager.set_window_title("XM20 viewer" + (" (simulation)" if SIM else ""))
    banner = fig.text(0.5, 0.955, "starting...", ha="center", va="center", fontsize=14, weight="bold", color="white",
                      bbox=dict(boxstyle="round,pad=0.5", facecolor=GREY, edgecolor="none"))
    gs = GridSpec(2, 2, figure=fig, width_ratios=[2.4, 1], hspace=0.32, wspace=0.08,
                  top=0.89, bottom=0.07, left=0.06, right=0.98)
    ax_raw = fig.add_subplot(gs[0, 0])
    ax_bands = fig.add_subplot(gs[1, 0])
    ax_txt = fig.add_subplot(gs[:, 1])
    ax_txt.axis("off")

    (l_raw,) = ax_raw.plot([], [], lw=0.7, color="#2d3436")
    ax_raw.set_title(f"EEG, last {RAW_S} s   (blue = blink, red = jaw clench)", loc="left")
    ax_raw.set_xlim(-RAW_S, 0)
    ax_raw.set_ylabel("raw (device units)")
    nodata = ax_raw.text(0.5, 0.5, "", ha="center", va="center", fontsize=13, color=GREY, transform=ax_raw.transAxes)
    marker_lines = []

    band_lines = [ax_bands.plot([], [], color=c, lw=1.8, label=BAND_LABELS.get(name, name))[0]
                  for (name, _, _), c in zip(BAND_DEFS, BAND_COLORS)]
    ax_bands.set_title(f"Frequency bands, last {BANDS_S} s", loc="left")
    ax_bands.set_xlim(-BANDS_S, 0)
    ax_bands.set_xlabel("seconds ago")
    ax_bands.set_ylabel("share of the signal")
    ax_bands.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    legend = ax_bands.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=9.5, ncol=5, frameon=False,
                             handlelength=1.4, columnspacing=1.2)

    kw = dict(transform=ax_txt.transAxes, ha="left", va="top")
    ax_txt.text(0.02, 1.0, "Predicted state:", fontsize=12, color=GREY, **kw)
    state_txt = ax_txt.text(0.02, 0.955, "", fontsize=24, weight="bold", **kw)
    why_txt = ax_txt.text(0.02, 0.875, "", fontsize=10, color=GREY, **kw)
    info_txt = ax_txt.text(0.02, 0.72, "", fontsize=10.5, family="monospace", **kw)
    ax_txt.text(0.02, 0.0, "One forehead channel. Delta here is mostly eye movement\n"
                           "and blinks, not sleep; gamma is mostly muscle. The state\n"
                           "uses theta, alpha and beta only, compared with this\n"
                           "session. Try closing your eyes for 10 s: alpha rises.",
                fontsize=8.5, color=GREY, transform=ax_txt.transAxes, ha="left", va="bottom")

    def on_key(event):
        if (event.key or "").lower() == "n" and not SIM:   # another band: forget the saved one, take the next nearest
            stream.switch_band()
            an.restart()

    fig.canvas.mpl_connect("key_press_event", on_key)

    try:
        while plt.fignum_exists(fig.number) and (t_end is None or time.time() < t_end):
            label, colour, connected = connection_state(stream, SIM)
            banner.set_text(label)
            banner.get_bbox_patch().set_facecolor(colour)
            fig.canvas.manager.set_window_title(f"XM20 viewer  [{label.split('  ')[0]}]")
            m = an.step() if connected else None
            if not m:
                nodata.set_text("no data yet" if not stream.raw else "")
                if not connected:
                    short = label.split("  ")[0]
                    state_txt.set_text(short)
                    state_txt.set_color(RED if "LOST" in short or "ERROR" in short else colour)
                    why_txt.set_text(textwrap.fill(label.split("  ", 1)[-1], 48))
                    info_txt.set_text("\n".join(band_search_lines(stream)))
                    l_raw.set_color("#b2bec3")
            else:
                l_raw.set_color("#2d3436")
                nodata.set_text("")
                now = time.time()

                raw = list(stream.raw)[-FS * RAW_S:]
                ys = [v for _, v in raw]
                # Bluetooth delivers samples in bursts that share one arrival time, so plotting against
                # arrival time stacks each burst into a vertical bar. Space them 1/FS apart instead,
                # ending at the newest sample's arrival time so the blink/clench markers still line up.
                ts = (raw[-1][0] - now) - np.arange(len(ys))[::-1] / FS
                l_raw.set_data(ts, ys)
                ax_raw.set_ylim(min(ys) - 20, max(ys) + 20)
                for ml in marker_lines:
                    ml.remove()
                marker_lines.clear()
                for mt, kind in an.markers:
                    if mt >= now - RAW_S:
                        marker_lines.append(ax_raw.axvline(mt - now, color=BLUE if kind == "blink" else RED,
                                                           alpha=0.6, lw=1.5))

                hist = [h for h in an.hist if h["t"] >= now - BANDS_S]
                ago = np.array([h["t"] - now for h in hist])
                top = 0.2
                for i, (name, _, _) in enumerate(BAND_DEFS):
                    vals = rolling([h[name] for h in hist])
                    band_lines[i].set_data(ago[len(ago) - len(vals):], vals)
                    top = max(top, float(vals.max()) if len(vals) else 0)
                    legend.get_texts()[i].set_text(f"{BAND_LABELS.get(name, name)} {m[name] * 100:.0f}%")
                ax_bands.set_ylim(0, min(1.0, top * 1.25))

                st = an.state
                state_txt.set_text(st.upper())
                state_txt.set_color(STATE_COLORS.get(st, GREY))
                why_txt.set_text(textwrap.fill(an.why, 48))
                sig_word = {"good": f"good (hum {m['hum']:.0f})",
                            "weak": f"weak, usable (hum {m['hum']:.0f})"}.get(m["contact"], "OFF SKIN")
                elapsed = int(now - an.t0)
                di = stream.device_info
                info_txt.set_text("\n".join([
                    f"Signal       {sig_word}",
                    f"Strongest    {m['strongest']}   of theta/alpha/beta",
                    f"Alpha/beta   {m['relax']:5.2f}   calm when high",
                    f"Engagement   {m['engage']:5.2f}   beta/(alpha+theta)",
                    "",
                    "Band's own scores",
                    f"Signal flag  {m['signal']:>5}   0 = good, 200 = off skin",    # its scores stay 0 until this is 0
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
                    f"Band         {di.get('address', '?')}",
                    "             " + ("new: saved for next time" if stream.band_new else "the saved band"),
                    "N = switch to another band",
                ])))
            fig.canvas.draw_idle()
            fig.canvas.flush_events()
            plt.pause(STEP_S)
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop()
        if logger:
            logger.close()
        an.close()
        total = sum(an.state_time.values()) or 1
        print("\nTime per predicted state")
        for st, secs in an.state_time.most_common():
            print(f"  {st:20} {secs / total * 100:5.1f}%  ({int(secs)} s)")
        print(f"  blinks {stream.blink_count}, clenches {stream.clench_count}, samples {stream.samples}")
        if LOG:
            print("Raw data appended to data/raw/eeg.csv and esense.csv")


if __name__ == "__main__":
    main()
