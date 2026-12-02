"""
xm20/nap.py - the nap recorder's logic, with no window and no band: which key press answers which tick, when
the answers stopped (the behavioural sleep onset), the awake / asleep label of every 30 s, the raw samples on an
even time grid, and a nap's files.

`python xm20.py nap` plays a quiet tick every 20 to 30 s and the person presses a key on hearing it. A person
who has fallen asleep stops answering, so the ticks give a label that needs no EEG: what the raw EEG saved
beside them, or any sleep scorer run on it, can be checked against
(documentation/reports/Entrainment and vehicle sleep.md, item 6).

A nap is two files in data/nap/<user>/:

  <date_time>.raw.npz     the raw EEG exactly as the band sent it (raw_t, raw_v) and the band's once-a-second
                          readings (es_t, es_signal, es_attention, es_meditation): a collect session's layout
  <date_time>.nap.json    when the nap started and ended, the time of every tick and every key press, the
                          contact every 10 s, and the settings

Only times are saved. The answers, the onset and the labels are worked out from them here, so a rule can
change without recording again.

Rules
  answer    a press within RESPONSE_S of a tick answers it (the newest tick, and only once)
  onset     the first tick of the first ONSET_MISSES missed ticks in a row: about a minute without an answer.
            The true moment lies between that tick and the answered one before it.
  30 s      "awake" when every tick in those 30 s was answered, "asleep" when none was, "mixed" otherwise

What the ticks cannot say: people keep answering through part of the lightest sleep stage (N1) and stop for
good around the next one (N2), so "asleep" here is closer to N2 than to the first drowsiness. A missed tick can
also be a tick that was too quiet, which is why the volume is set by ear before the nap.
"""
import glob
import json
import os
import statistics
import time

import numpy as np

from .paths import NAP_DIR
from .profile import slug
from .stream import FS

TICK_GAP_S = (20.0, 30.0)   # a tick comes this long after the one before, at random, so it cannot be anticipated
RESPONSE_S = 10.0           # a press this long after a tick still answers it: drowsy answers are slow
ONSET_MISSES = 3            # this many missed ticks in a row: the answers have stopped
EPOCH_S = 30.0              # sleep is scored in 30 s steps
DEFAULT_MINUTES = 25        # lying down to alarm: a few minutes to settle and a short nap (report, item 3)
DEFAULT_VOLUME = 0.10
SETTINGS = os.path.join(NAP_DIR, "settings.json")
COUNTS_TO_VOLTS = 1.8 / 4096 / 2000     # NeuroSky's figure for TGAM boards; unverified for this band (DEVICE.md)


# ------------------------------------------------------------------------------------------------ ticks
def match_presses(ticks, presses, response_s=RESPONSE_S):
    """(answer time of each tick in seconds, None when it was not answered; the presses that answered nothing).
    A press belongs to the newest tick before it, if that tick is at most response_s old and still unanswered."""
    rts, extra, i = [None] * len(ticks), [], 0
    for p in sorted(presses):
        while i + 1 < len(ticks) and ticks[i + 1] <= p:
            i += 1
        if ticks and ticks[i] <= p <= ticks[i] + response_s and rts[i] is None:
            rts[i] = p - ticks[i]
        else:
            extra.append(p)
    return rts, extra


def decided(ticks, rts, end, response_s=RESPONSE_S):
    """How many of the ticks count: the last one is left out when the nap ended before it could be answered."""
    n = len(ticks)
    if n and rts[-1] is None and ticks[-1] + response_s > end:
        n -= 1
    return n


def sleep_onset(ticks, rts, misses=ONSET_MISSES):
    """Time of the first tick of the first `misses` missed ticks in a row, or None when that never happened."""
    run = 0
    for i, rt in enumerate(rts):
        run = run + 1 if rt is None else 0
        if run == misses:
            return ticks[i - misses + 1]
    return None


def tick_spans(ticks, start, end):
    """The stretch of the nap each tick stands for: from halfway to the tick before it to halfway to the next."""
    mids = [(a + b) / 2 for a, b in zip(ticks, ticks[1:])]
    return list(zip([start, *mids], [*mids, end])) if ticks else []


def asleep_seconds(ticks, rts, start, end):
    return sum(b - a for (a, b), rt in zip(tick_spans(ticks, start, end), rts) if rt is None)


def epoch_labels(ticks, rts, t0, n, epoch_s=EPOCH_S):
    """One label for each of the n stretches of epoch_s seconds from t0: "awake", "asleep", "mixed", or "none"
    when no tick fell in it or within half a stretch of it."""
    out = []
    for k in range(n):
        a, b = t0 + k * epoch_s, t0 + (k + 1) * epoch_s
        got = [rt is not None for t, rt in zip(ticks, rts) if a <= t < b]
        if not got and ticks:
            mid = (a + b) / 2
            j = min(range(len(ticks)), key=lambda i: abs(ticks[i] - mid))
            if abs(ticks[j] - mid) <= epoch_s:
                got = [rts[j] is not None]
        out.append("none" if not got else "awake" if all(got) else "mixed" if any(got) else "asleep")
    return out


def analyse(info):
    """Everything the key presses say about one nap. info: the .nap.json as a dict."""
    start = info["t_start"]
    end = info.get("alarm_t") or info["t_end"]            # the ticks stop when the alarm starts
    response_s = info.get("response_s", RESPONSE_S)
    ticks = [t for t in info.get("ticks", []) if start <= t <= end]
    # a press after the alarm began is the one that stopped it, not an answer to the last tick
    rts, extra = match_presses(ticks, [p for p in info.get("presses", []) if p <= end], response_s)
    n = decided(ticks, rts, end, response_s)
    ticks, rts = ticks[:n], rts[:n]
    onset = sleep_onset(ticks, rts)
    answered = [rt for rt in rts if rt is not None]
    contact = [c[1] for c in info.get("contact", []) if start <= c[0] <= info["t_end"]]
    return {
        "start": start, "end": end, "duration_s": info["t_end"] - start,
        "ticks": ticks, "rts": rts, "extra_presses": len(extra),
        "answered": len(answered), "missed": n - len(answered),
        "onset_s": None if onset is None else onset - start,
        "asleep_s": asleep_seconds(ticks, rts, start, end),
        "median_rt": statistics.median(answered) if answered else None,
        "wake_s": info["wake_t"] - info["alarm_t"] if info.get("alarm_t") and info.get("wake_t") else None,
        "contact": {c: contact.count(c) / len(contact) for c in ("good", "weak", "off")} if contact else {},
    }


def clock(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def summary_lines(info):
    """What the key presses say, in a few lines for the end screen and the terminal."""
    a = analyse(info)
    ended = {"alarm": "ended by the alarm", "esc": "ended with Esc", "closed": "window closed",
             "limit": "stopped at the time limit"}.get(info.get("ended_by"), "")
    out = [f"Nap of {clock(a['duration_s'])}" + (f", {ended}" if ended else "")
           + f".  {len(a['ticks'])} ticks: {a['answered']} answered, {a['missed']} missed."]
    if not a["ticks"]:
        out.append("Too short for a tick: nothing to say about sleep.")
    elif a["onset_s"] is not None:
        out.append(f"Answers stopped at {clock(a['onset_s'])} ({ONSET_MISSES} ticks in a row missed): "
                   "the sleep onset by the key presses.")
        out.append(f"{clock(a['asleep_s'])} without answers in all.")
    elif a["missed"]:
        out.append(f"{a['missed']} tick{'s' if a['missed'] > 1 else ''} missed, never {ONSET_MISSES} in a row: "
                   "no sleep by the key presses.")
    else:
        out.append("Every tick was answered: no sleep by the key presses.")
    if a["median_rt"] is not None:
        out.append(f"Typical answer {a['median_rt']:.1f} s after the tick.")
    if a["wake_s"] is not None:
        out.append(f"Key pressed {a['wake_s']:.0f} s after the alarm began.")
    if a["contact"]:
        out.append("Contact: " + ", ".join(f"{name} {share * 100:.0f}%" for name, share in a["contact"].items()))
    return out


# ------------------------------------------------------------------------------------------------ signal
def uniform_signal(raw_t, raw_v, fs=FS, gap_s=2.0):
    """(x, have, t0): the samples on an even grid of fs a second that starts at t0 = raw_t[0]; have is False
    where the band sent nothing (x is 0 there).

    The saved times are arrival times: about 20 samples share one, because they came in one Bluetooth packet.
    So within each unbroken stretch the samples are spread evenly from its first arrival to its last, which
    also takes out a band clock that runs slightly fast or slow, and a pause of more than gap_s starts a new
    stretch. Timing is right to within one packet (0.1 s)."""
    t, v = np.asarray(raw_t, float), np.asarray(raw_v, float)
    if t.size == 0:
        return np.zeros(0), np.zeros(0, bool), 0.0
    t0 = float(t[0])
    n = int(round((t[-1] - t0) * fs)) + 1
    x, have = np.zeros(n), np.zeros(n, bool)
    edges = [0, *(np.flatnonzero(np.diff(t) > gap_s) + 1), t.size]
    for a, b in zip(edges, edges[1:]):
        m, span = b - a, t[b - 1] - t[a]
        if m < 2:
            continue
        rate = (m - 1) / span if span > 0 else fs
        if span < 60 or abs(rate / fs - 1) > 0.02:        # too short to measure the band's clock: take it as fs
            rate = fs
        ts = t[a] + np.arange(m) / rate
        idx = np.arange(max(0, int(np.ceil((ts[0] - t0) * fs))), min(n - 1, int(np.floor((ts[-1] - t0) * fs))) + 1)
        x[idx] = np.interp(t0 + idx / fs, ts, v[a:b])
        have[idx] = True
    return x, have, t0


def nap_samples(info, raw_t, raw_v, fs=FS):
    """(x, have): the samples from the nap's start to its end, on the even grid of uniform_signal()."""
    x, have, t0 = uniform_signal(raw_t, raw_v, fs)
    a = max(0, int(round((info["t_start"] - t0) * fs)))
    b = max(a, int(round((info["t_end"] - t0) * fs)))
    return x[a:b], have[a:b]


def spectrogram(x, have, fs=FS, win_s=4.0, step_s=2.0, fmax=30.0):
    """(t, f, db) for the nap viewer: how strong each frequency up to fmax is, in decibels, in a window of
    win_s seconds every step_s seconds. db has one row per frequency and one column per window, with NaN in
    the windows where the band sent nothing. t is each window's middle, in seconds from the first sample."""
    n, hop = int(win_s * fs), int(step_s * fs)
    f = np.fft.rfftfreq(n, 1.0 / fs)
    keep = f <= fmax
    starts = np.arange(0, len(x) - n + 1, hop)
    if not len(starts):
        return np.zeros(0), f[keep], np.zeros((int(keep.sum()), 0))
    idx = starts[:, None] + np.arange(n)
    seg = x[idx] - x[idx].mean(axis=1, keepdims=True)
    db = 10 * np.log10(np.abs(np.fft.rfft(seg * np.hanning(n), axis=1)[:, keep]) ** 2 + 1e-12)
    db[~have[idx].all(axis=1)] = np.nan
    return (starts + n / 2) / fs, f[keep], db.T


def clean_signal(x, fs=FS, low=0.5, high=40.0):
    """The signal as the viewer draws it: slow drift below `low` Hz and everything above `high` Hz (mains hum
    among it) taken out, with no shift in time. Done in one step on the whole piece, in the frequency domain."""
    x = np.asarray(x, float)
    if len(x) < 2:
        return x
    x = x - np.linspace(x[0], x[-1], len(x))      # the transform treats the two ends as neighbours: make them meet
    f = np.fft.rfftfreq(len(x), 1.0 / fs)
    gain = np.clip(f / low, 0, 1) ** 2 * np.clip((high + 5.0 - f) / 5.0, 0, 1)  # soft edges, so nothing rings
    return np.fft.irfft(np.fft.rfft(x) * gain, len(x))


# ------------------------------------------------------------------------------------------------ files
def nap_dir(user):
    return os.path.join(NAP_DIR, slug(user))


def _replace(tmp, path):
    """Move a finished file into place. A sync program may hold the old one for a moment, so try a few times."""
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.2)
    os.replace(tmp, path)


def save_nap(user, name, info, raw_t, raw_v, esense=()):
    """Write (or rewrite) a nap's two files and return the .nap.json path. Called every minute during a nap and
    once at its end, so a crash loses a minute at most; each file is written beside the old one and swapped in."""
    folder = nap_dir(user)
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, name)
    es = np.array(list(esense), dtype=float).reshape(-1, 4)
    n = min(len(raw_t), len(raw_v))
    np.savez_compressed(base + ".raw.tmp.npz", raw_t=np.asarray(raw_t[:n], dtype=float),
                        raw_v=np.asarray(raw_v[:n], dtype=np.int32),
                        es_t=es[:, 0], es_signal=es[:, 1], es_attention=es[:, 2], es_meditation=es[:, 3])
    _replace(base + ".raw.tmp.npz", base + ".raw.npz")
    with open(base + ".nap.tmp", "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1)
    _replace(base + ".nap.tmp", base + ".nap.json")
    return base + ".nap.json"


def load_info(path):
    """One nap's .nap.json as a dict: its times and settings, without the raw EEG."""
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_nap(path):
    """(info, raw_t, raw_v) of one nap, from its .nap.json path."""
    with np.load(path[:-len(".nap.json")] + ".raw.npz") as z:
        return load_info(path), z["raw_t"], z["raw_v"]


def list_naps(user=None):
    """The .nap.json of every saved nap, oldest first; of one user, or of everyone."""
    return sorted(glob.glob(os.path.join(nap_dir(user) if user else os.path.join(NAP_DIR, "*"), "*.nap.json")),
                  key=os.path.basename)


def load_settings():
    """What the nap app remembers between naps: {"tick_volume": 0.1, "live_view": False}, or {} so far."""
    try:
        with open(SETTINGS, encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**changes):
    try:
        os.makedirs(NAP_DIR, exist_ok=True)
        merged = {**load_settings(), **changes}
        with open(SETTINGS, "w", encoding="utf-8") as fh:
            json.dump(merged, fh)
    except OSError:
        pass                               # not being able to remember it only costs setting it again


def load_volume():
    try:
        return min(1.0, max(0.005, float(load_settings()["tick_volume"])))
    except (ValueError, KeyError, TypeError):
        return DEFAULT_VOLUME


def save_volume(volume):
    save_settings(tick_volume=round(volume, 4))
