"""
xm20.py viewer - all-in-one live viewer for the XM20 (XMind20) EEG headband.

  python xm20.py viewer                # live from the band
  python xm20.py viewer --sim          # synthetic data, no band needed
  python xm20.py viewer --seconds 300  # stop by itself after 5 minutes
  python xm20.py viewer --no-log       # don't append to the raw CSV files

Panels
  raw EEG (blink/clench markers)   spectrum 1-45 Hz        state / mood / prediction
  relative band power              attention & meditation  device info, counters
  derived indices                  device band powers

Files
  data/raw/eeg.csv       raw EEG, 256 rows/s                (appended live)
  data/raw/esense.csv    attention, meditation, bands, 1/s   (appended live)
  data/sessions/session_<date>.csv   one analysed row per second (written on close)

Caveat: one dry forehead electrode. Band ratios and labels are standard
heuristics scored against your own baseline, not clinical measurements.
"""
import collections
import csv
import os
import queue
import sys
import time
from datetime import datetime

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

from xm20.stream import XM20Stream, FS, BANDS
from xm20.profile import load_profile
from xm20.focus_model import FocusClassifier, extract_row
from xm20.paths import SESSION_DIR, RAW_DIR

SIM = "--sim" in sys.argv
LOG = "--no-log" not in sys.argv
SECONDS = None
if "--seconds" in sys.argv:
    try:
        SECONDS = float(sys.argv[sys.argv.index("--seconds") + 1])
    except (IndexError, ValueError):
        pass

BAND_DEFS = [("Delta", 1, 4), ("Theta", 4, 8), ("Alpha", 8, 13), ("Beta", 13, 30), ("Gamma", 30, 45)]
BAND_COLORS = ["#6c5ce7", "#0984e3", "#00b894", "#fdcb6e", "#d63031"]
HISTORY_S = 180
WARMUP_S = 30
STALE_S = 3.0            # no samples for this long = connection lost

GREEN, ORANGE, RED, GREY, BLUE = "#00b894", "#e17055", "#d63031", "#636e72", "#0984e3"
STATE_COLORS = {
    "focused": BLUE, "relaxed": GREEN, "eyes closed (alpha surge)": "#6c5ce7",
    "drowsy": "#8e44ad", "tense": ORANGE, "neutral": GREY,
    "movement / muscle artifact": ORANGE, "poor contact": RED, "no skin contact": RED,
    "learning your baseline": GREY, "warming up": GREY,
}

try:
    plt.style.use("seaborn-v0_8-whitegrid")
except OSError:
    pass
plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold"})


def connection_state(stream, sim):
    """Return (label, colour, connected?) for the banner."""
    if stream.status.startswith("error"):
        return f"BLUETOOTH ERROR  {stream.status[6:]}", RED, False
    if stream.status != "streaming" and not sim:
        st = stream.status
        label = {"connecting": "NOT CONNECTED  connecting to the band...",
                 "scanning": "NOT CONNECTED  searching for the band...",
                 "reconnecting": "CONNECTION LOST  reconnecting...",
                 "band not found, retrying": "NOT CONNECTED  band not found. Is it on? Is the phone app closed?"}.get(st, st)
        return label, GREY, False
    if stream.raw and time.time() - stream.raw[-1][0] > STALE_S:
        return "CONNECTION LOST  no data for a few seconds, reconnecting...", RED, False
    if not stream.raw:
        return "CONNECTED  waiting for first data...", GREY, True
    sig = stream.latest.get("poorSignal", 200)
    if sig >= 200:
        return "OFF SKIN  no electrode contact. Move the band onto bare forehead skin.", RED, True
    if sig >= 50:
        return f"POOR CONTACT  signal {sig}/200. Press the band firmly, dampen skin a little.", ORANGE, True
    if sig > 0:
        return f"CONNECTED  signal ok ({sig}/200)", GREEN, True
    return "CONNECTED  signal good", GREEN, True


# ---------------------------------------------------------------- signal maths
def spectrum(sig):
    x = sig - sig.mean()
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / FS)
    return f, X


def rel_bands(f, X):
    tot = X[(f >= 1) & (f < 45)].sum() + 1e-9
    return {name: float(X[(f >= lo) & (f < hi)].sum() / tot) for name, lo, hi in BAND_DEFS}


def zscore(value, history):
    if len(history) < 20:
        return 0.0
    a = np.asarray(history, dtype=float)
    sd = a.std()
    return float((value - a.mean()) / sd) if sd > 1e-9 else 0.0


def slope_per_s(times, values):
    if len(values) < 10:
        return 0.0
    t = np.asarray(times) - times[0]
    return float(np.polyfit(t, np.asarray(values, dtype=float), 1)[0])


# ---------------------------------------------------------------- analysis
class Analyzer:
    def __init__(self, stream: XM20Stream):
        self.s = stream
        self.t0 = time.time()
        self.hist = collections.deque(maxlen=HISTORY_S * 4)
        self.base = {k: collections.deque(maxlen=HISTORY_S * 4) for k in ("relax", "engage", "drowsy", "alpha", "tension")}
        self.rows = []
        self.last_row_t = 0
        self.state = "warming up"
        self.state_since = time.time()
        self.state_time = collections.Counter()
        self.mood = "-"
        self.prediction = ""
        self.eyes_closed_since = None
        self.markers = collections.deque(maxlen=60)
        # per-user baseline from xm20.py baseline, if one exists
        self.profile = load_profile()
        self.pm, self.psd, self.alpha_ec = {}, {}, None
        if self.profile:
            self.pm = self.profile.get("eyes_open", {}).get("mean", {})
            self.psd = self.profile.get("eyes_open", {}).get("sd", {})
            self.alpha_ec = self.profile.get("eyes_closed", {}).get("mean", {}).get("Alpha")
        # trained focus SVM (xm20.py collect), shown only when a model exists for this user
        clf = FocusClassifier(self.profile["name"] if self.profile else None)
        self.focus = clf if clf.model is not None else None
        self.focus_note = clf.reason or "no focus model: run the focus collector"
        self._focus_t = 0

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
        raw = np.array([v for _, v in list(s.raw)[-FS * 2:]], dtype=float)
        f, X = spectrum(raw)
        rb = rel_bands(f, X)
        a, b, th, d, g = rb["Alpha"], rb["Beta"], rb["Theta"], rb["Delta"], rb["Gamma"]
        m = {
            "t": now,
            "attention": s.latest.get("attention", 0),
            "meditation": s.latest.get("meditation", 0),
            "signal": s.latest.get("poorSignal", 200),
            "relax": a / (b + 1e-6),
            "engage": b / (a + th + 1e-6),
            "drowsy": (th + d) / (a + b + 1e-6),
            "tension": (b + g) / (a + th + 1e-6),
            "alpha": a,
            "p2p": float(raw[-FS // 2:].max() - raw[-FS // 2:].min()),
            **rb,
        }
        self.hist.append(m)
        if self.focus and now - self._focus_t >= 1.0:
            self._focus_t = now
            self.focus.update(extract_row(s, now))
        quiet = s.seconds_since_clench() > 2 and m["p2p"] < 600 and m["signal"] < 50
        if quiet:
            for k in self.base:
                self.base[k].append(m[k])
        self._classify(m, now)
        self._predict(now)
        if now - self.last_row_t >= 1.0:
            self.last_row_t = now
            self.rows.append({**{k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items() if k != "alpha"},
                              "state": self.state, "mood": self.mood,
                              "blink_rate": round(s.blink_rate(), 1), "clenches": s.clench_count,
                              "focus_p": round(self.focus.p, 3) if self.focus and self.focus.p is not None else "",
                              "focus_level": self.focus.level if self.focus else ""})
        return m, f, X

    def _classify(self, m, now):
        s = self.s
        warm = bool(self.pm) or now - self.t0 > WARMUP_S
        z = {}
        for k in self.base:
            pk = "Alpha" if k == "alpha" else k
            if pk in self.pm:
                sd = max(self.psd.get(pk, 0.0), 0.25 * abs(self.pm[pk]), 1e-6)   # floor: 20 s gives a narrow sd
                z[k] = float((m[k] - self.pm[pk]) / sd)
            else:
                z[k] = zscore(m[k], self.base[k])
        if m["signal"] >= 100:
            new = "no skin contact"
        elif m["signal"] >= 50:
            new = "poor contact"
        elif s.seconds_since_clench() < 1.5 or m["p2p"] > 600:
            new = "movement / muscle artifact"
        elif not warm:
            new = "learning your baseline"
        else:
            if self.alpha_ec and self.pm.get("Alpha"):
                mid = 0.5 * (self.pm["Alpha"] + self.alpha_ec)
                eyes_closed_now = m["alpha"] > mid and m["alpha"] > 1.15 * self.pm["Alpha"]
            else:
                eyes_closed_now = z["alpha"] > 1.5 and m["alpha"] > 0.3
            if eyes_closed_now:
                self.eyes_closed_since = self.eyes_closed_since or now
            else:
                self.eyes_closed_since = None
            if self.eyes_closed_since and now - self.eyes_closed_since > 2:
                new = "eyes closed (alpha surge)"
            elif z["drowsy"] > 0.8 and m["attention"] < 45:
                new = "drowsy"
            elif z["engage"] > 0.7 and m["attention"] >= 50:
                new = "focused"
            elif z["tension"] > 0.9 and s.blink_rate() > 20:
                new = "tense"
            elif z["relax"] > 0.7 or m["meditation"] >= 60:
                new = "relaxed"
            else:
                new = "neutral"
            arousal = 0.5 * z["engage"] + 0.5 * (m["attention"] - 50) / 25
            calm = 0.5 * z["relax"] + 0.5 * (m["meditation"] - 50) / 25
            self.mood = ("calm" if calm > 0.2 else "tense" if calm < -0.2 else "even") + " & " + \
                        ("alert" if arousal > 0.2 else "tired" if arousal < -0.2 else "steady")
        if new != self.state:
            self.state_time[self.state] += now - self.state_since
            self.state, self.state_since = new, now

    def _predict(self, now):
        recent = [h for h in self.hist if now - h["t"] <= 30]
        if len(recent) < 20:
            self.prediction = "collecting trend data"
            return
        ts = [h["t"] for h in recent]
        parts = []
        for key, label in (("attention", "Attention"), ("meditation", "Meditation")):
            vals = [h[key] for h in recent]
            k = slope_per_s(ts, vals)
            proj = int(min(100, max(0, vals[-1] + k * 15)))
            arrow = "rising" if k > 0.25 else "falling" if k < -0.25 else "steady"
            parts.append(f"{label} {arrow}: {vals[-1]} -> ~{proj} in 15 s")
        rz = slope_per_s(ts, [h["relax"] for h in recent])
        if rz > 0.01:
            parts.append("alpha/beta climbing: winding down")
        elif rz < -0.01:
            parts.append("alpha/beta dropping: gearing up")
        self.prediction = "\n".join(parts)

    def save(self):
        self.state_time[self.state] += time.time() - self.state_since
        if not self.rows:
            return None
        os.makedirs(SESSION_DIR, exist_ok=True)
        name = os.path.join(SESSION_DIR, f"session_{datetime.now():%Y%m%d_%H%M%S}.csv")
        with open(name, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(self.rows[0].keys()))
            w.writeheader()
            w.writerows(self.rows)
        return name


# ---------------------------------------------------------------- live CSV logging
class Logger:
    """Appends every raw sample and every per-second summary to CSV as they arrive."""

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


# ---------------------------------------------------------------- dashboard
def main():
    stream = XM20Stream(sim=SIM).start()
    an = Analyzer(stream)
    if an.profile and an.profile.get("clench", {}).get("sensitivity"):
        stream.sensitivity = an.profile["clench"]["sensitivity"]
    logger = Logger(stream) if LOG else None
    t_end = time.time() + SECONDS if SECONDS else None

    plt.ion()
    fig = plt.figure(figsize=(15, 9.5), facecolor="#f7f8fa")
    fig.canvas.manager.set_window_title("XM20 viewer" + (" (simulation)" if SIM else ""))
    banner = fig.text(0.5, 0.965, "starting...", ha="center", va="center", fontsize=14, weight="bold", color="white",
                      bbox=dict(boxstyle="round,pad=0.5", facecolor=GREY, edgecolor="none"))
    gs = GridSpec(3, 3, figure=fig, width_ratios=[2, 1.3, 1.3], hspace=0.5, wspace=0.3,
                  top=0.90, bottom=0.07, left=0.05, right=0.98)
    ax_raw = fig.add_subplot(gs[0, 0:2])
    ax_spec = fig.add_subplot(gs[0, 2])
    ax_bands = fig.add_subplot(gs[1, 0])
    ax_am = fig.add_subplot(gs[1, 1])
    ax_txt = fig.add_subplot(gs[1:, 2])
    ax_idx = fig.add_subplot(gs[2, 0])
    ax_dev = fig.add_subplot(gs[2, 1])
    ax_txt.axis("off")

    (l_raw,) = ax_raw.plot([], [], lw=0.7, color="#2d3436")
    ax_raw.set_title("Raw EEG, last 5 s   (blue = blink, red = clench)")
    ax_raw.set_xticks([])
    sig_text = ax_raw.text(0.99, 0.95, "", transform=ax_raw.transAxes, ha="right", va="top", fontsize=9)

    (l_spec,) = ax_spec.plot([], [], color="#0984e3")
    ax_spec.set_title("Spectrum 1-45 Hz")
    ax_spec.set_xlim(1, 45)
    ax_spec.set_xlabel("Hz")
    ax_spec.set_yticks([])
    for i, (name, lo, hi) in enumerate(BAND_DEFS):
        ax_spec.axvspan(lo, hi, alpha=0.07, color=BAND_COLORS[i])

    bars = ax_bands.bar([b[0] for b in BAND_DEFS], [0] * 5, color=BAND_COLORS)
    ax_bands.set_ylim(0, 1)
    ax_bands.set_title("Relative band power (computed from raw)")
    bar_labels = [ax_bands.text(i, 0.02, "", ha="center", fontsize=9) for i in range(5)]

    (l_att,) = ax_am.plot([], [], color="#d63031", label="attention")
    (l_med,) = ax_am.plot([], [], color="#00b894", label="meditation")
    ax_am.set_ylim(0, 100)
    ax_am.set_xlim(-HISTORY_S, 0)
    ax_am.set_title("Attention & meditation, last 3 min")
    ax_am.legend(loc="upper left", fontsize=8)
    ax_am.grid(alpha=0.2)

    (l_relax,) = ax_idx.plot([], [], color="#6c5ce7", label="alpha/beta (relax)")
    (l_eng,) = ax_idx.plot([], [], color="#e17055", label="engagement")
    (l_dro,) = ax_idx.plot([], [], color="#636e72", label="drowsiness")
    ax_idx.set_xlim(-HISTORY_S, 0)
    ax_idx.set_title("Derived indices, last 3 min")
    ax_idx.set_xlabel("seconds ago")
    ax_idx.legend(loc="upper left", fontsize=8)
    ax_idx.grid(alpha=0.2)

    dev_bars = ax_dev.bar(range(8), [1] * 8, color="#74b9ff")
    ax_dev.set_xticks(range(8))
    ax_dev.set_xticklabels(["δ", "θ", "αl", "αh", "βl", "βh", "γl", "γm"])
    ax_dev.set_yscale("log")
    ax_dev.set_ylim(1e3, 1e7)
    ax_dev.set_title("Band powers reported by the band (log)")

    state_txt = ax_txt.text(0, 1, "", va="top", ha="left", fontsize=15, weight="bold", transform=ax_txt.transAxes)
    mood_txt = ax_txt.text(0, 0.93, "", va="top", ha="left", fontsize=11, color=GREY, transform=ax_txt.transAxes)
    nums_txt = ax_txt.text(0, 0.86, "", va="top", ha="left", fontsize=20, weight="bold", transform=ax_txt.transAxes)
    txt = ax_txt.text(0, 0.76, "", va="top", ha="left", fontsize=10, family="monospace", transform=ax_txt.transAxes)
    nodata = ax_raw.text(0.5, 0.5, "", ha="center", va="center", fontsize=13, color=GREY, transform=ax_raw.transAxes)
    marker_lines = []

    try:
        while plt.fignum_exists(fig.number) and (t_end is None or time.time() < t_end):
            label, colour, connected = connection_state(stream, SIM)
            banner.set_text(label)
            banner.get_bbox_patch().set_facecolor(colour)
            fig.canvas.manager.set_window_title(f"XM20 viewer  [{label.split('  ')[0]}]")
            res = an.step() if connected else None
            if not res:
                nodata.set_text("no data yet" if not stream.raw else "")
                if not connected:
                    state_txt.set_text("NOT CONNECTED" if "LOST" not in label else "CONNECTION LOST")
                    state_txt.set_color(RED if "LOST" in label else GREY)
                    mood_txt.set_text(stream.status)
                    di = stream.device_info
                    txt.set_text("\n".join([
                        "",
                        "Checklist:",
                        "  1. Band switched on (light blinking)",
                        "  2. XNeuro app closed / disconnected",
                        "  3. No other XM20 program running",
                        "  4. Band within a few metres",
                        "",
                        f"Last device: {di.get('manufacturer','-')} {di.get('model','')}",
                        f"Samples so far: {stream.samples}",
                        "",
                        "Reconnects automatically.",
                    ]))
                    l_raw.set_color("#b2bec3")
            else:
                l_raw.set_color("#2d3436")
                nodata.set_text("")
                m, f, X = res
                now = time.time()
                raw = list(stream.raw)[-FS * 5:]
                ys = [v for _, v in raw]
                l_raw.set_data(range(len(ys)), ys)
                ax_raw.set_xlim(0, FS * 5)
                lo, hi = min(ys), max(ys)
                ax_raw.set_ylim(lo - 20, hi + 20)
                for ml in marker_lines:
                    ml.remove()
                marker_lines.clear()
                t_first = raw[0][0]
                for mt, kind in an.markers:
                    if mt >= t_first:
                        marker_lines.append(ax_raw.axvline((mt - t_first) * FS,
                                            color="#0984e3" if kind == "blink" else "#d63031", alpha=0.6, lw=1.5))
                sig = m["signal"]
                sigtxt = "signal: good" if sig == 0 else f"signal: ok ({sig})" if sig < 50 else f"signal: POOR ({sig})" if sig < 200 else "OFF SKIN"
                sig_text.set_text(sigtxt)
                sig_text.set_color("#00b894" if sig == 0 else "#e17055" if sig < 50 else "#d63031")

                sel = (f >= 1) & (f <= 45)
                l_spec.set_data(f[sel], X[sel])
                ax_spec.set_ylim(0, max(X[sel].max() * 1.1, 1))
                for i, (name, _, _) in enumerate(BAND_DEFS):
                    bars[i].set_height(m[name])
                    bar_labels[i].set_text(f"{m[name]*100:.0f}%")
                    bar_labels[i].set_y(m[name] + 0.02)

                hist = list(an.hist)
                ago = [h["t"] - now for h in hist]
                l_att.set_data(ago, [h["attention"] for h in hist])
                l_med.set_data(ago, [h["meditation"] for h in hist])
                l_relax.set_data(ago, [h["relax"] for h in hist])
                l_eng.set_data(ago, [h["engage"] for h in hist])
                l_dro.set_data(ago, [h["drowsy"] for h in hist])
                mx = max([max(h["relax"], h["engage"], h["drowsy"]) for h in hist] + [1])
                ax_idx.set_ylim(0, mx * 1.1)

                dev = stream.latest
                for i, k in enumerate(BANDS):
                    dev_bars[i].set_height(max(dev.get(k, 1), 1))

                di = stream.device_info
                elapsed = int(now - an.t0)
                st = an.state
                st_label = st.upper()
                if st == "learning your baseline":
                    st_label += f"  {max(0, int(WARMUP_S - elapsed))} s"
                state_txt.set_text(st_label)
                state_txt.set_color(STATE_COLORS.get(st, GREY))
                mood_txt.set_text(f"mood: {an.mood}" if an.mood != "-" else "mood: (after baseline)")
                nums_txt.set_text(f"{m['attention']:>3}  {m['meditation']:>3}")
                ax_am.set_title(f"Attention {m['attention']}   Meditation {m['meditation']}   (last 3 min)")
                lines_txt = [
                    "attention   meditation",
                    "",
                    f"alpha/beta {m['relax']:.2f}   engagement {m['engage']:.2f}",
                    f"drowsiness {m['drowsy']:.2f}   tension    {m['tension']:.2f}",
                    "",
                    f"blinks   {stream.blink_count:>4}  ({stream.blink_rate():.0f}/min)",
                    f"clenches {stream.clench_count:>4}  meter {stream.clench_level:.2f}",
                    "",
                    "Next 15 s:",
                    an.prediction,
                    "",
                    f"{di.get('manufacturer','?')} {di.get('model','')}  fw {di.get('firmware','?')}",
                    f"run {elapsed//60:02d}:{elapsed%60:02d}   {stream.samples} samples",
                    f"logging {'on' if LOG else 'off'}",
                    (f"profile {an.profile['name']}  {an.profile.get('created', '')[:10]}  "
                     f"({an.profile.get('quality', '?')})" if an.profile else "no profile: run the baseline app"),
                    (f"focus SVM {an.focus.score:>3}%  {an.focus.level.upper()}   (cv {an.focus.meta.get('cv_accuracy', 0)*100:.0f}%)"
                     if an.focus else an.focus_note),
                    "",
                    "One forehead channel, scored against",
                    "your own baseline. Try closing your",
                    "eyes for 10 s.",
                ]
                txt.set_text("\n".join(lines_txt))
            fig.canvas.draw_idle()
            fig.canvas.flush_events()
            plt.pause(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop()
        if logger:
            logger.close()
        name = an.save()
        total = sum(an.state_time.values()) or 1
        print("\nSession summary")
        for st, secs in an.state_time.most_common():
            print(f"  {st:36} {secs/total*100:5.1f}%  ({int(secs)} s)")
        if an.rows:
            att = np.mean([r["attention"] for r in an.rows])
            med = np.mean([r["meditation"] for r in an.rows])
            print(f"  mean attention {att:.0f}, mean meditation {med:.0f}, "
                  f"blinks {stream.blink_count}, clenches {stream.clench_count}, samples {stream.samples}")
        if name:
            print(f"Saved {name}")
        if LOG:
            print("Raw data appended to data/raw/eeg.csv and esense.csv")


if __name__ == "__main__":
    main()
