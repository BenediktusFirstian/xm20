"""
xm20/focus_model.py - focused / unfocused classifier shared by the XM20 programs.

Training data : data/focus/<user>/<session>.csv       one labelled feature row per second (xm20.py collect)
                data/focus/<user>/<session>.raw.npz   that session's raw EEG and band readings
Model         : models/<user>_focus.joblib + models/<user>_focus.json
Live use      : clf = FocusClassifier(user)
                clf.update(extract_row(stream))      once per second
                clf.p (0..1 smoothed), clf.score (0..100), clf.level (see LEVELS), clf.state ("focused" /
                "unfocused" / "unknown"), clf.noisy (too few clean seconds to say anything)
                clf.source: "model" (your usable model) > "user_model" (the shared one) > "attention" (the band's own)

    python tools.py train  [user]     # (re)train from all of the user's sessions, print report
    python tools.py train  [user] --only collect1     # ... from one kind of session (collect / collect1 / all)
    python tools.py report [user]     # print the saved model's report
    python tools.py models            # users with data and models

Design (reworked 2026-11-11, after documentation/reports/Forehead EEG focus literature.md)
  * 9 features a second (MODEL_FEATURES), all from 3-25 Hz except an explicit muscle term, because at the
    forehead the signal below 3 Hz is mostly the eyes and above 20-25 Hz mostly forehead and jaw muscle:
      exponent, offset          1/f slope and level of the spectrum (8 s window)
      theta, alpha, beta        rhythm above that 1/f line in each band (8 s window)
      engage                    beta / (alpha + theta), the NASA engagement index (8 s window)
      mobility, complexity      Hjorth parameters of the 3-25 Hz signal (newest blink-free 2 s)
      muscle                    roughness of the raw signal: forehead / jaw tension (last 2 s, blinks left out)
    Mains hum is filtered out of every sample first (stream.py, features v4, 2026-11-16), so a weak electrode
    contact, which lets the hum in, no longer swamps the muscle feature or trips the movement check. A second is
    not dropped because the band calls its own signal poor (it does so on any weak contact, usable or not):
    it is dropped when the signal itself is unusable, see extract_row.
    A blink does not cost the second (since 2026-11-11, features v3): its samples are cut out of every feature.
    Dropping each second within 2 s of a blink lost about half the data at a resting blink rate, and more of
    it exactly when the mind wanders, because people blink more then.
    The band's own attention / meditation numbers and its 8 band powers are no longer model inputs: they are
    NeuroSky's unpublished transforms of the same signal, and leaving them out cost nothing on Ben's data.
  * extract_row() is the ONLY feature code: live apps, collect and training all call it
  * each collect session keeps its raw EEG, so when FEATURE_VERSION changes, training recomputes every row from
    the raw signal (rows_from_raw) instead of needing the data collected again
  * every feature is z-scored against its own session (session re-centring, below)
  * RBF-SVM with fixed C=1 and gamma="scale" (no grid search, which used to score itself), class-balanced.
    Probabilities by sigmoid calibration on block-grouped folds, so neighbouring seconds of one block are never
    on both sides of the calibration. Back from L1 logistic regression on 2026-11-11 at the user's choice:
    with the re-centring every model scored 76-79% on a new session, so the algorithm matters little
  * validated leave-blocks-out (GroupKFold over session+block); once there are 2+ sessions the headline is
    leave-one-session-out, the question that matters ("does it work tomorrow?"), and it alone decides `usable`
  * live output: EMA, then levels with hysteresis and a LENIENT dwell: quick to go up a level, slow to go down,
    because a false "distracted" is the most annoying mistake this kind of system makes (Fairclough 2009)
  * a minute with fewer than CLEAN_MIN clean seconds makes the level "unknown" rather than a guess
"""
import collections
import csv
import glob
import json
import math
import os
import sys
import time
from datetime import datetime

import numpy as np

from .stream import FS, BLINK_SPAN, XM20Stream
from .features import (FAST_S, SLOW_S, P2P_MAX, hjorth, muscle, p2p_max, window_spectra, log_average, clean_mask,
                       aperiodic,
                       periodic, engage)
from .profile import current_user, SHARED, is_shared, slug as _profile_slug
from .paths import FOCUS_DATA_DIR as DATA_DIR, MODEL_DIR

SESSIONS_INDEX = os.path.join(DATA_DIR, "sessions.csv")
LABELS = ("relax", "focus")                       # collect's two conditions: class 0, class 1
# collect1 (apps/focus_collect1.py) labels the seconds of ONE task "unsteady" / "steady" instead, from how evenly
# the keys were pressed (xm20/steady.py). Both kinds of session train the same model: class 0 is relax or
# unsteady, class 1 is focus or steady. A collect1 row carries task = STEADY_TASK, and its block is a whole run,
# which holds both classes in stretches (a collect block holds one).
CLASS = {"relax": 0, "unsteady": 0, "focus": 1, "steady": 1}
STEADY_TASK = "steady"

# ---------------------------------------------------------------- live levels
# Levels from the smoothed focus probability. LENIENCY lowers every threshold, so a borderline second counts as
# the better level. A higher level is shown once it has held LEVEL_DWELL_UP seconds, a lower one only after
# LEVEL_DWELL_DOWN: a short dip is not called "distracted". Crossing a threshold needs an extra LEVEL_HYST.
# LENIENCY was 0.05 ("focused" from 0.50) until 2026-12-21. Replaying Ben's sessions showed that line let most relaxing
# pass as "focused"; 0.025 ("focused" from 0.525) was the user's pick between that and 0.55
# (documentation/reports/Focus estimate lag.md, threshold test).
LENIENCY = 0.025
BASE_LEVELS = [("much distracted", 0.00), ("distracted", 0.30), ("focused", 0.55), ("deep focus", 0.80)]
LEVELS = [(name, round(max(0.0, thr - LENIENCY), 4) if thr else 0.0) for name, thr in BASE_LEVELS]
LEVEL_DWELL_UP = 2
LEVEL_DWELL_DOWN = 6
LEVEL_HYST = 0.04
CLEAN_WINDOW_S = 60
CLEAN_MIN = 20          # fewer clean seconds than this in the last minute: level "unknown", too noisy to judge


def level_index(p):
    idx = 0
    for i, (_, thr) in enumerate(LEVELS):
        if p >= thr:
            idx = i
    return idx


# ---------------------------------------------------------------- features (training == live)
FEATURE_VERSION = 4      # 3: blinks are cut out of the features instead of dropping the seconds around them
                         # 4: mains hum filtered out of the samples; the band's poorSignal no longer drops a second
MODEL_FEATURES = ["exponent", "offset", "theta", "alpha", "beta", "engage", "mobility", "complexity", "muscle"]
# lapse: a typing second spent in a pause (set by collect); keys: key presses in that second, typing blocks only.
# block_t0: when the row's block started (the slow window does not reach back past it). fv: FEATURE_VERSION.
# steadiness, probe: collect1 only. How erratic the key presses were around this second (higher = more erratic),
# and the answer to the thought probe that came within 10 s after it (steady.PROBE_OPTIONS), blank otherwise.
ROW_FIELDS = (["t", "session", "block", "block_t0", "label", "task", "sec_in_block", "warmup", "artifact", "lapse",
               "keys", "steadiness", "probe", "signal", "hum", "clip", "p2p", "lf", "clench", "blink", "blink_rate",
               "slow_clean", "attention", "meditation", "fv"] + MODEL_FEATURES)
LABEL_FIELDS = ("session", "block", "block_t0", "label", "task", "sec_in_block", "warmup", "lapse", "keys",
                "steadiness", "probe")
CLENCH_SPAN = 0.25
SLOW_CLEAN_MIN = 2      # fewer blink-free 2 s spectra than this in the slow window: the second is an artifact
FAST_N, SLOW_N = int(FAST_S * FS), int(SLOW_S * FS)


def slug(name):
    return _profile_slug(name)          # the one naming rule for focus data, models and logs


def extract_row(stream, now=None, since=None):
    """One feature row from the stream's last seconds, or None until there are 2 s of signal.
    since: when the current collect block started; the slow window then stops there, so a block's first seconds
    are not mixed with the block before (live apps leave it None and always get the full 8 s)."""
    samples = list(stream.raw)
    if len(samples) < FAST_N:
        return None
    now = now or time.time()
    tail = samples[-SLOW_N:]
    if since is not None:
        inside = [s for s in tail if s[0] >= since]
        tail = inside if len(inside) >= FAST_N else tail[-FAST_N:]
    ts = np.array([t for t, _ in tail], dtype=float)
    v = np.array([x for _, x in tail], dtype=float)
    fast = v[-FAST_N:]

    blinks = [b for b in list(stream.blink_times) if now - SLOW_S - 1 < b <= now]
    clenches = [c for c in list(stream.clench_times) if now - SLOW_S - 1 < c <= now]
    bad = stream.bad_intervals(now, SLOW_S + 1)
    fs, clean, every = window_spectra(ts, v, bad)
    n_clean = len(clean)
    P = log_average(clean or every)
    exponent, offset = aperiodic(fs, P)
    # the fast features come from the newest 2 s that miss every blink: the last 2 s when they are clean,
    # otherwise the most recent stretch between blinks (at most a few seconds old)
    mobility, complexity = hjorth(fs, clean[0] if clean else every[0])
    latest = stream.latest
    row = {"t": now, "exponent": exponent, "offset": offset, **periodic(fs, P, exponent, offset),
           "engage": engage(fs, P), "mobility": mobility, "complexity": complexity,
           "muscle": muscle(fast, clean_mask(ts[-len(fast):], bad))}
    # the flags cover the whole 2 s window (plus the blink's own width), not just its last second
    row["blink"] = int(any(now - b < FAST_S + BLINK_SPAN for b in blinks))    # logged; no longer an artifact
    row["clench"] = int(any(now - c < FAST_S + CLENCH_SPAN for c in clenches))
    row["p2p"] = p2p_max(fast)
    row["signal"] = int(latest.get("poorSignal", 200))        # the band's own flag: logged, not a reason to drop
    row["hum"] = float(stream.hum())                          # mains hum being filtered out: how weak the contact is
    row["clip"] = int(stream.clipped(now, FAST_S))            # samples at the band's limit: electrode off the skin
    # A blink does not spoil the second any more: its samples are cut out above. The second is only lost when
    # blinks and clenches leave fewer than SLOW_CLEAN_MIN clean spectra in the whole slow window, or when the
    # signal is unusable: a clench, a swing too large to be EEG (off the skin the noise is far above P2P_MAX),
    # or samples at the band's limit.
    row["artifact"] = int(row["p2p"] > P2P_MAX or row["clench"] or row["clip"] or n_clean < SLOW_CLEAN_MIN)
    row["lf"] = float(fast[-FS:].std())                       # adapt's dead-electrode check
    row["blink_rate"] = sum(1 for b in stream.blink_times if now - 60 < b <= now)   # per minute; logged, not a feature
    row["slow_clean"] = n_clean
    row["attention"] = float(latest.get("attention", 0))       # the band's own score: fallback and logs
    row["meditation"] = float(latest.get("meditation", 0))
    row["fv"] = FEATURE_VERSION
    return row


# ---------------------------------------------------------------- data files
def user_dir(user):
    return os.path.join(DATA_DIR, slug(user))


def all_sessions(user):
    """Every saved session of this person (CSV paths, oldest first), simulated ones included."""
    return sorted(glob.glob(os.path.join(user_dir(user), "*.csv")))


def sim_marker(csv_path):
    return csv_path[:-4] + ".sim"


def simulated_sessions(user):
    """The paths of this person's sessions that were recorded from a made-up signal (--sim, or a hub sharing a
    simulated band). A session says so in two places: an empty <session>.sim file beside it (save_session), and
    sim = 1 in its row of the sessions list, which is how the sessions saved before 2026-12-30 are known."""
    paths = all_sessions(user)
    listed = set()
    try:
        with open(os.path.join(DATA_DIR, "sessions.csv"), newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if str(r.get("sim", "")).strip().lower() in ("1", "true") and slug(r.get("user") or "") == slug(user):
                    listed.add(r.get("session"))
    except (OSError, csv.Error, UnicodeDecodeError):
        pass
    return [p for p in paths if os.path.exists(sim_marker(p)) or os.path.basename(p)[:-4] in listed]


def list_sessions(user):
    """The sessions of this person that training may use (CSV paths, oldest first): the ones recorded from the
    band. Simulated sessions are left out, always: no model is ever trained from a made-up signal, so a name that
    has simulated sessions and nothing else has no model (train() says so)."""
    sim = set(simulated_sessions(user))
    return [p for p in all_sessions(user) if p not in sim]


def raw_path(csv_path):
    return csv_path[:-4] + ".raw.npz"


def model_path(user):
    return os.path.join(MODEL_DIR, f"{slug(user)}_focus.joblib")


def meta_path(user):
    return os.path.join(MODEL_DIR, f"{slug(user)}_focus.json")


def _write_rows(path, rows, session):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ROW_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "session": session})


def save_session(user, rows, raw=None, esense=None, sim=False):
    """Write the labelled rows, and the raw EEG [(t, value)] plus band readings [(t, poorSignal, attention,
    meditation)] they came from. sim: the signal was made up; the session is marked (see simulated_sessions).
    Returns the CSV path."""
    os.makedirs(user_dir(user), exist_ok=True)
    name = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(user_dir(user), name + ".csv")
    _write_rows(path, rows, name)
    if sim:
        with open(sim_marker(path), "w", encoding="utf-8") as fh:
            fh.write("recorded from a made-up signal: left out of training\n")
    if raw:
        es = np.array(esense or [], dtype=float).reshape(-1, 4)
        np.savez_compressed(raw_path(path), raw_t=np.array([t for t, _ in raw], dtype=float),
                            raw_v=np.array([v for _, v in raw], dtype=np.int32),
                            es_t=es[:, 0], es_signal=es[:, 1], es_attention=es[:, 2], es_meditation=es[:, 3])
    return path


def append_session_index(info: dict):
    """Append a row; if the columns changed since the file was created, rewrite it with the union of columns."""
    os.makedirs(DATA_DIR, exist_ok=True)
    rows = []
    if os.path.exists(SESSIONS_INDEX):
        with open(SESSIONS_INDEX, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    rows.append({k: str(v) for k, v in info.items()})
    fields = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(SESSIONS_INDEX, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def _read_rows(path):
    session = os.path.splitext(os.path.basename(path))[0]
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            row = {}
            for k, v in r.items():
                if k in ("label", "session", "task"):
                    row[k] = v
                else:
                    try:
                        row[k] = float(v)
                    except (TypeError, ValueError):
                        row[k] = v
            row["session"] = session
            rows.append(row)
    return rows


def rows_from_raw(rows, raw_file):
    """The same rows with every feature recomputed from the session's raw EEG, by replaying the samples through
    a stream object (its blink / clench detector included) and calling extract_row at each row's time.
    Labels, blocks and typing pauses are kept. Rows the replay cannot rebuild are dropped."""
    d = np.load(raw_file)
    s = XM20Stream(sim=True)                       # never started: only its buffers and detector are used
    rt, rv, et = d["raw_t"], d["raw_v"], d["es_t"]
    es = np.column_stack([d["es_signal"], d["es_attention"], d["es_meditation"]]) if len(et) else np.zeros((0, 3))
    i = j = 0
    out = []
    for r in sorted(rows, key=lambda r: r["t"]):
        while i < len(rt) and rt[i] <= r["t"]:
            s._on_raw(float(rt[i]), int(rv[i]))
            i += 1
        while j < len(et) and et[j] <= r["t"]:
            s._on_esense(float(et[j]), {"poorSignal": int(es[j, 0]), "attention": int(es[j, 1]),
                                        "meditation": int(es[j, 2])})
            j += 1
        since = r.get("block_t0")
        new = extract_row(s, r["t"], since=since if isinstance(since, float) and since > 0 else None)
        if new is not None:
            out.append({**new, **{k: r[k] for k in LABEL_FIELDS if k in r}})
    return out


def load_rows(user, report=None):
    """Every row of every session of this user that training may use (see list_sessions: simulated sessions are
    left out). Sessions saved with older features are recomputed from their raw EEG (and the CSV rewritten, so it
    happens once); sessions without raw EEG are skipped and named in `report` (a list) if one is given."""
    rows = []
    for path in list_sessions(user):
        r = _read_rows(path)
        if any(x.get("fv") != float(FEATURE_VERSION) for x in r):      # older features (or none recorded)
            raw = raw_path(path)
            if not os.path.exists(raw):
                if report is not None:
                    report.append(os.path.basename(path))
                continue
            r = rows_from_raw(r, raw)
            _write_rows(path, r, os.path.splitext(os.path.basename(path))[0])
            r = _read_rows(path)
        rows += r
    return rows


def clean_rows(rows):
    """Rows training may use: labelled, and not an artifact, a block's warm-up or a typing pause."""
    return [r for r in rows if r.get("label") in CLASS and not r.get("artifact") and not r.get("warmup")
            and not r.get("lapse")]


def load_meta(user):
    try:
        with open(meta_path(user), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------- session re-centring
# The same person's features shift from one session to the next (electrode contact, skin, time of day), and a model
# trained on raw features reads that shift as focus or relax. So every feature is z-scored against the session it
# came from:
#   training : each collect session against its own mean and sd. Its focus and relax blocks are balanced, so its
#              mean sits between the two states.
#   live     : against a running mean and sd of THIS session's clean seconds (SessionCentring). The first
#              CENTRE_TAU_S seconds are a plain running average, so a session's offset is learned in a few minutes;
#              after that it moves slowly (time constant CENTRE_TAU_S). For the very first seconds it leans on the
#              average of the training sessions, worth CENTRE_PRIOR_S seconds of data, which then fades out.
# On Ben's two sessions (old features) this lifted every model's score on the other session by 5-13 points.
# The first half-minute of a session is unreliable, because the running average has only seen one state so far.
# The price: a state held for many minutes slowly becomes the new middle, so the estimate is partly relative to your
# own recent level. Adapt freezes the running average while it has changed the room, so it cannot learn away the
# lapse it is responding to.
CENTRE_TAU_S = 900
CENTRE_PRIOR_S = 5
SVM_C, SVM_GAMMA = 1.0, "scale"                   # fixed, not searched: with a handful of blocks a search fits noise
MODEL_KIND = f"rbf-svm C={SVM_C:g} gamma={SVM_GAMMA}, session z-scored, features v{FEATURE_VERSION}"


def session_stats(X):
    """Mean and sd of each feature column; constant columns get sd 1 so they come out as 0, not inf."""
    X = np.asarray(X, dtype=float)
    sd = X.std(axis=0)
    return X.mean(axis=0), np.where(sd > 1e-9, sd, 1.0)


def centre_by_session(X, sessions):
    """Z-score every row against its own session's mean and sd (training). Uses no labels."""
    X, sessions = np.asarray(X, dtype=float), np.asarray(sessions)
    out = np.empty_like(X)
    for s in set(sessions.tolist()):
        m = sessions == s
        mu, sd = session_stats(X[m])
        out[m] = (X[m] - mu) / sd
    return out


class SessionCentring:
    """Live z-scoring against a running mean / sd of this session's clean seconds (see the block comment above).
    observe() one clean feature vector per second; transform() any rows; set frozen to stop learning for a while."""

    def __init__(self, prior_mean, prior_sd, tau_s=CENTRE_TAU_S, prior_s=CENTRE_PRIOR_S):
        self.prior_mean = np.asarray(prior_mean, dtype=float)
        self.prior_var = np.asarray(prior_sd, dtype=float) ** 2
        self.tau, self.prior_s = float(tau_s), float(prior_s)
        self.n = 0.0                                  # effective number of live seconds, grows to tau
        self.seen = 0                                 # clean seconds observed in all
        self.mean, self.var = self.prior_mean.copy(), self.prior_var.copy()
        self.frozen = False

    def observe(self, x):
        if self.frozen:
            return
        self.seen += 1
        self.n = self.n * (1 - 1 / self.tau) + 1
        a = 1 / self.n                                # 1, 1/2, 1/3 ... (running average) then ~1/tau
        d = np.asarray(x, dtype=float) - self.mean
        self.mean = self.mean + a * d
        self.var = (1 - a) * (self.var + a * d * d)

    def weight(self):
        """How much the live statistics count against the training sessions' average: 0 at the start, 0.5 after
        CENTRE_PRIOR_S clean seconds, then on towards 1."""
        return self.seen / (self.seen + self.prior_s)

    def transform(self, X):
        w = self.weight()
        mean = w * self.mean + (1 - w) * self.prior_mean
        var = np.maximum(w * self.var + (1 - w) * self.prior_var, 0.05 * self.prior_var)
        return (np.asarray(X, dtype=float) - mean) / np.sqrt(np.maximum(var, 1e-18))


def make_svm():
    from sklearn.svm import SVC
    return SVC(C=SVM_C, gamma=SVM_GAMMA, class_weight="balanced")


def make_pipeline_svm():
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(StandardScaler(), make_svm())


def calibrated_svm(X, y, blocks):
    """The final model: scaler + SVM whose scores are turned into probabilities by a sigmoid fitted on
    out-of-fold scores, with folds grouped by block (ungrouped folds made the old SVM overconfident)."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.model_selection import GroupKFold, StratifiedKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    k = min(len(set(blocks)), 5)
    try:
        splits = list(GroupKFold(n_splits=k).split(X, y, blocks))
        return make_pipeline(StandardScaler(), CalibratedClassifierCV(make_svm(), cv=splits, ensemble=False)).fit(X, y)
    except ValueError:                             # a training fold with one class only: ungrouped, as a last resort
        cv = StratifiedKFold(n_splits=min(3, int(np.bincount(y).min())))
        return make_pipeline(StandardScaler(), CalibratedClassifierCV(make_svm(), cv=cv, ensemble=False)).fit(X, y)


def attention_bar(att, y, splits):
    """The band's own attention score alone, the bar the model has to beat: in every fold the best fixed
    threshold is picked on the training rows and scored on the held-out ones."""
    pred = np.zeros_like(y)
    thrs = np.arange(10, 95, 5)
    for tr, te in splits:
        best = max(thrs, key=lambda th: float(((att[tr] >= th) == y[tr]).mean()))
        pred[te] = att[te] >= best
    return float((pred == y).mean())


CHANCE_SHUFFLES = 200
CHANCE_BUDGET_S = 90       # stop shuffling after this long (once 20 are done): the refits grow with the data


def block_shuffle_chance(X, y, blocks, sessions, splits, n=None, seed=0, budget_s=None, score=None):
    """What the same validation scores when the labels mean nothing, n times over, on the same folds.
    A collect block has one label: the focus / relax labels are dealt out again among each session's whole blocks
    (a session keeps its number of each). A collect1 run holds both labels in stretches: its label sequence is
    slid along the run by a random amount, wrapping round, which keeps the stretches and their lengths but breaks
    their timing against the signal. With a handful of blocks this luck reaches well past 50%.
    score(labels, predictions) defaults to plain accuracy. Returns the scores, sorted."""
    from sklearn.model_selection import cross_val_predict
    rng = np.random.default_rng(seed)
    block_ids, row_block = np.unique(blocks, return_inverse=True)
    rows_of = [np.flatnonzero(row_block == i) for i in range(len(block_ids))]
    mixed = np.array([len(set(y[idx].tolist())) > 1 for idx in rows_of])
    first = np.array([idx[0] for idx in rows_of])
    block_y, block_s = y[first], sessions[first]
    score = score or (lambda truth, pred: float((pred == truth).mean()))
    stop = time.time() + budget_s if budget_s else None
    out = []
    for _ in range(n or CHANCE_SHUFFLES):
        shuffled = block_y.copy()
        for s in set(block_s.tolist()):
            m = (block_s == s) & ~mixed
            shuffled[m] = rng.permutation(block_y[m])
        yp = shuffled[row_block]
        for i in np.flatnonzero(mixed):
            idx = rows_of[i]
            lo = max(1, min(30, len(idx) // 4))
            yp[idx] = np.roll(y[idx], int(rng.integers(lo, max(lo + 1, len(idx) - lo + 1))))
        try:
            out.append(score(yp, cross_val_predict(make_pipeline_svm(), X, yp, cv=splits)))
        except ValueError:                           # a training fold got one class only: no model, skip this deal
            continue
        if stop and len(out) >= 20 and time.time() > stop:
            break
    return sorted(out)


def balanced_accuracy(y, pred):
    """Mean of the share right in each class present, so a lopsided test set cannot flatter the score."""
    rec = [float((pred[y == c] == c).mean()) for c in (0, 1) if (y == c).any()]
    return sum(rec) / len(rec)


def task_transfer(X, y, tasks, pred, splits):
    """Does the model know focus, or only the focus tasks it was shown? For each focus task in turn: on the same
    folds as the main score, train on relax + the OTHER focus tasks and test on the held-out fold's relax + THIS
    task, so the task is as new to the model as the session is. `pred` are the main score's out-of-fold predictions,
    for the same rows with the task in training. {task: {trained_on, rows, acc, with_task}}, balanced accuracies;
    empty with fewer than two focus tasks."""
    names = sorted({t for t, c in zip(tasks.tolist(), y.tolist()) if c == 1 and t and t != STEADY_TASK})
    blocky = tasks != STEADY_TASK                    # collect1 rows have no relax and no task of their own: left out
    out = {}
    if len(names) < 2:
        return out
    for held in names:
        seen = [n for n in names if n != held]
        got = np.full(len(y), -1)
        for tr, te in splits:
            tr = tr[blocky[tr] & ((y[tr] == 0) | np.isin(tasks[tr], seen))]
            te = te[blocky[te] & ((y[te] == 0) | (tasks[te] == held))]
            if len(set(y[tr].tolist())) == 2 and len(te):
                got[te] = make_pipeline_svm().fit(X[tr], y[tr]).predict(X[te])
        m = got >= 0
        if len(set(y[m].tolist())) == 2:
            out[held] = {"trained_on": seen, "rows": int(m.sum()), "acc": balanced_accuracy(y[m], got[m]),
                         "with_task": balanced_accuracy(y[m], pred[m])}
    return out


def _probe_code(v):
    """A row's probe answer as an int, or -1 when it has none."""
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return -1


def steady_check(X, y, sessions, blocks, sec, probe, pred, budget_s=30):
    """The collect1 rows on their own, since that is the question collect1 exists to answer: can the signal tell a
    steady second from an unsteady one inside one task? X is already z-scored per session; pred are the main
    model's out-of-fold predictions for these rows. Returns None when there is too little to test, else:
      acc          balanced accuracy of a model trained and tested on collect1 rows only, a whole session held out
                   (a whole run, with one session)
      chance_*     the same test with each run's labels slid along the run (block_shuffle_chance)
      clock_acc    the same test for a model that sees only the time within the run: near 0.5 means the labels
                   do not simply follow the clock
      probes       how often the main model said class 1 in the seconds before "on the letters" answers and before
                   "unrelated thoughts" / "blank" answers: {"on": (share, rows), "off": (share, rows)}"""
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from .steady import ON_TASK, OFF_TASK
    several = len(set(sessions.tolist())) >= 2
    groups = sessions if several else blocks
    if len(set(groups.tolist())) < 2 or len(set(y.tolist())) < 2:
        return None
    splits = list(GroupKFold(n_splits=min(len(set(groups.tolist())), 8)).split(X, y, groups))
    try:
        own = cross_val_predict(make_pipeline_svm(), X, y, cv=splits)
        clock = cross_val_predict(make_pipeline_svm(), np.asarray(sec, dtype=float).reshape(-1, 1), y, cv=splits)
    except ValueError:                               # a fold with one class only
        return None
    acc = balanced_accuracy(y, own)
    chance = block_shuffle_chance(X, y, blocks, sessions, splits, budget_s=budget_s, score=balanced_accuracy)
    said = {}
    for key, answers in (("on", ON_TASK), ("off", OFF_TASK)):
        m = np.isin(probe, answers)
        said[key] = (float((pred[m] == 1).mean()) if m.any() else None, int(m.sum()))
    return {"validation": "leave-one-session-out" if several else "leave-runs-out",
            "sessions": len(set(sessions.tolist())), "runs": len(set(blocks.tolist())), "rows": int(len(y)),
            "n_steady": int((y == 1).sum()), "n_unsteady": int((y == 0).sum()), "acc": acc,
            "chance_95": float(np.percentile(chance, 95)) if chance else None,
            "chance_p": (1 + sum(c >= acc for c in chance)) / (1 + len(chance)) if chance else None,
            "chance_shuffles": len(chance), "clock_acc": balanced_accuracy(y, clock), "probes": said}


# ---------------------------------------------------------------- training
KINDS = ("collect", "collect1")
ONLY_SIMULATED = "only simulated sessions"        # in train()'s error for such a name; the collect apps look for it


def train(user, only=None):
    """Train one person's model from their sessions. "user" trains the shared model instead.
    only: "collect" or "collect1" uses that kind of session alone, "all" uses every session, and None keeps
    whatever this person's model was last trained with. The choice is saved with the model, so the retraining
    at the end of every collect or collect1 session keeps to it."""
    if is_shared(user):
        meta = train_shared()
        if meta is None:
            raise ValueError("no focus sessions from anyone yet: run xm20.py collect with your own name first")
        return meta
    if only is None:
        only = (load_meta(user) or {}).get("only")
    if only == "all":
        only = None
    if only is not None and only not in KINDS:
        raise ValueError(f"--only takes {', '.join(KINDS)} or all, not {only!r}")
    simulated = len(simulated_sessions(user))
    if simulated and simulated == len(all_sessions(user)):
        raise ValueError(f"{user} has {ONLY_SIMULATED} ({simulated}): no model is trained from a made-up signal. "
                         f"Run xm20.py collect with the band on.")
    skipped = []
    rows = load_rows(user, skipped)
    every = {r["session"] for r in rows}
    if only:
        rows = [r for r in rows if (r.get("task") == STEADY_TASK) == (only == "collect1")]
    left_out = len(every) - len({r["session"] for r in rows})
    clean = clean_rows(rows)
    if not clean:
        raise ValueError(f"no training data for {user}{f' in {only} sessions' if only else ''}: "
                         f"run xm20.py {only or 'collect'} first")
    blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
    sessions = np.array([r["session"] for r in clean])
    if len(set(sessions.tolist())) >= 2:
        groups, validation = sessions, "leave-one-session-out"
    else:
        groups, validation = blocks, "leave-blocks-out (one session: not yet tested on a new day)"
    return _fit_and_save(slug(user), rows, clean, cv_groups=groups, blocks=blocks,
                         extra={"validation": validation, "skipped_sessions": skipped, "only": only,
                                "sessions_left_out": left_out, "simulated_left_out": simulated})


def _fit_and_save(name, rows, clean, cv_groups, blocks, extra):
    """Z-score per session, validate (GroupKFold over cv_groups), fit the final calibrated SVM, save it."""
    from sklearn.model_selection import GroupKFold, cross_val_predict
    import joblib

    X_raw = np.array([[r[k] for k in MODEL_FEATURES] for r in clean], dtype=float)
    sessions = np.array([r["session"] for r in clean])
    X = centre_by_session(X_raw, sessions)          # each session against itself; uses no labels, so no leak
    y = np.array([CLASS[r["label"]] for r in clean])
    groups, blocks = np.asarray(cv_groups), np.asarray(blocks)
    uniq = sorted(set(blocks.tolist()))
    # a collect block gives one stretch of one class, a collect1 run stretches of both: 4 such pieces, in 2+ blocks
    pieces = set(zip(blocks.tolist(), y.tolist()))
    if len(pieces) < 4 or len(uniq) < 2 or len(set(y.tolist())) < 2:
        raise ValueError(f"need at least 2 focus and 2 relax blocks with clean data, have {len(uniq)} blocks")

    def validate(g):
        splits = list(GroupKFold(n_splits=min(len(set(g.tolist())), 8)).split(X, y, g))
        return cross_val_predict(make_pipeline_svm(), X, y, cv=splits), splits

    # one fixed model, no search: these scores are honest out-of-fold estimates, not the best of many tries
    try:
        pred, splits = validate(groups)
    except ValueError:                               # a held-out group left a fold with one class: fall back to blocks
        groups, extra = blocks, {**extra, "validation": "leave-blocks-out (a session lacked one condition)"}
        pred, splits = validate(groups)
    acc = float((pred == y).mean())
    cm = [[int(((y == a) & (pred == b)).sum()) for b in (0, 1)] for a in (0, 1)]
    blocks_acc = None
    if not np.array_equal(groups, blocks):           # same-day score as well, for comparison
        blocks_acc = float((validate(blocks)[0] == y).mean())

    per_session = {}
    steady = np.array([r.get("task") == STEADY_TASK for r in clean])
    for s in sorted(set(sessions.tolist())):
        idx = sessions == s
        per_session[s] = {"rows": int(idx.sum()), "acc": float((pred[idx] == y[idx]).mean()),
                          "kind": "collect1" if steady[idx].any() else "collect"}

    # the score luck alone gives with this few blocks. Not for the shared model: with several people its folds
    # hold many blocks each, so luck stays near 50%, and 200 refits of the pooled data would take minutes.
    chance = [] if "people" in extra else block_shuffle_chance(X, y, blocks, sessions, splits,
                                                               budget_s=CHANCE_BUDGET_S)

    att_acc = attention_bar(np.array([r.get("attention", 0) for r in clean], dtype=float), y, splits)

    # two checks on WHAT was learned. Muscle is not a brain signal: the same test without it shows how much of the
    # score is EEG. And a focus task held out of training shows whether the model knows focus or only the tasks.
    brain = [i for i, k in enumerate(MODEL_FEATURES) if k != "muscle"]
    no_muscle_acc = float((cross_val_predict(make_pipeline_svm(), X[:, brain], y, cv=splits) == y).mean())
    transfer = task_transfer(X, y, np.array([r.get("task") or "" for r in clean]), pred, splits)
    steady_meta = None                               # the collect1 rows on their own (not for the shared model)
    if steady.any() and "people" not in extra:
        steady_meta = steady_check(X[steady], y[steady], sessions[steady], blocks[steady],
                                   np.array([float(r.get("sec_in_block") or 0) for r in clean])[steady],
                                   np.array([_probe_code(r.get("probe")) for r in clean])[steady], pred[steady])

    # which features separate the classes within a session (Cohen's d, + means higher when focused)
    d = {}
    for i, k in enumerate(MODEL_FEATURES):
        a, b = X[y == 1, i], X[y == 0, i]
        sd = math.sqrt((a.var() + b.var()) / 2) or 1e-9
        d[k] = float((a.mean() - b.mean()) / sd)
    top = sorted(d.items(), key=lambda kv: -abs(kv[1]))

    final = calibrated_svm(X, y, blocks)

    # the live starting point for re-centring: the average session (mean of the sessions' means and sds)
    stats = [session_stats(X_raw[sessions == s]) for s in sorted(set(sessions.tolist()))]
    centring = {"mean": np.mean([m for m, _ in stats], axis=0).tolist(), "sd": np.mean([s for _, s in stats], axis=0).tolist(),
                "tau_s": CENTRE_TAU_S, "prior_s": CENTRE_PRIOR_S}
    meta = {
        "user": name, "trained": datetime.now().isoformat(timespec="seconds"), "model": MODEL_KIND,
        "feature_version": FEATURE_VERSION, "n_sessions": len(per_session), "n_blocks": len(uniq),
        "n_rows": len(rows), "n_clean": len(clean), "n_focus": int((y == 1).sum()), "n_relax": int((y == 0).sum()),
        "cv_accuracy": acc, "cv_confusion": cm, "blocks_accuracy": blocks_acc, "per_session": per_session,
        "attention_only_accuracy": att_acc, "no_muscle_accuracy": no_muscle_acc, "task_transfer": transfer,
        "steady": steady_meta,
        "chance_95": float(np.percentile(chance, 95)) if chance else None,
        "chance_p": (1 + sum(c >= acc for c in chance)) / (1 + len(chance)) if chance else None,
        "chance_shuffles": len(chance),
        "usable": model_usable({"cv_accuracy": acc, "attention_only_accuracy": att_acc}),
        "top_features": top, "features": MODEL_FEATURES,
    }
    meta.update(extra)
    if "people" in extra:                     # shared model: accuracy on each person while they were held out
        meta["per_person"] = {}
        for p in extra["people"]:
            idx = np.array([r.get("person") == p for r in clean])
            if idx.any():
                meta["per_person"][p] = {"rows": int(idx.sum()), "acc": float((pred[idx] == y[idx]).mean())}
    meta["usable"] = meta["usable"] and extra.get("usable", True)
    os.makedirs(MODEL_DIR, exist_ok=True)
    joblib.dump({"pipeline": final, "features": MODEL_FEATURES, "centring": centring, "meta": meta}, model_path(name))
    with open(meta_path(name), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return meta


# ---------------------------------------------------------------- the shared "user"
# "user" is everyone at once: its focus model is trained on every person's collect sessions pooled together. Apps
# use it when no name is given, and for a name that has no usable model of its own. It is rebuilt after every
# collect session.
def people():
    """Real people with focus sessions (never the shared "user")."""
    names = [d for d in os.listdir(DATA_DIR) if os.path.isdir(os.path.join(DATA_DIR, d))] if os.path.isdir(DATA_DIR) else []
    return sorted((n for n in names if not is_shared(n)), key=str.lower)


def train_shared():
    """Pool every person's clean collect data into models/user_focus.*. Validated leave-ONE-PERSON-out, because
    the question is how it does on someone it has never seen; usable only with 2+ people. None if nobody has data."""
    rows, clean = [], []
    for p in people():
        r = load_rows(p)                            # never a simulated session
        for row in r:
            row["person"] = p
            row["session"] = f"{p}/{row['session']}"
        rows += r
        clean += clean_rows(r)
    who = sorted({r["person"] for r in clean}, key=str.lower)
    if not clean:
        for f in (model_path(SHARED), meta_path(SHARED)):
            if os.path.exists(f):
                os.remove(f)
        return None
    blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
    if len(who) >= 2:
        groups, validation = np.array([r["person"] for r in clean]), "leave-one-person-out"
    else:
        groups, validation = blocks, "leave-blocks-out (one person only: not yet tested on anyone new)"
    return _fit_and_save(SHARED, rows, clean, cv_groups=groups, blocks=blocks,
                         extra={"validation": validation, "people": who, "usable": len(who) >= 2})


def rebuild_shared():
    """Rebuild the shared model. Returns (model meta or None, error text or None)."""
    try:
        return train_shared(), None
    except ValueError as e:
        for f in (model_path(SHARED), meta_path(SHARED)):      # too little pooled data: drop a stale model
            if os.path.exists(f):
                os.remove(f)
        return None, str(e)


def is_current(meta):
    """True for a model trained by this file on the current features. Anything older must be retrained."""
    return bool(meta) and meta.get("model") == MODEL_KIND and meta.get("features") == MODEL_FEATURES


def model_usable(meta):
    """Apps use the model only when it is clearly better than guessing and not worse than the band's own score."""
    cv = meta.get("cv_accuracy") or 0.0
    att = meta.get("attention_only_accuracy") or 0.0
    return cv >= 0.6 and cv >= att - 0.05


def verdict(meta):
    acc = meta["cv_accuracy"]
    if acc >= 0.85:
        return "strong: ready for live use"
    if acc >= 0.75:
        return "usable: fine for logs and nudges, expect some flicker"
    if acc >= 0.6:
        return "weak: collect 2-3 more sessions, on other days, and keep your face still during focus blocks"
    return ("near chance: focus and relax did not differ in the signal. Make the focus task harder, "
            "keep your gaze on the dot in both, and collect again")


def format_report(meta):
    cm = meta["cv_confusion"]
    title = (f"Shared focus model 'user' ({len(meta['people'])} {'person' if len(meta['people']) == 1 else 'people'}: "
             f"{', '.join(meta['people'])})" if "people" in meta else f"Focus model for {meta['user']}")
    lines = [
        f"{title}   trained {meta['trained'][:16].replace('T', ' ')}",
        f"  data   : {meta['n_sessions']} session(s), {meta['n_blocks']} blocks, {meta['n_rows']} rows, "
        f"{meta['n_clean']} clean ({meta['n_focus']} focus / {meta['n_relax']} relax)",
    ]
    if meta.get("only"):
        lines.append(f"           only {meta['only']} sessions are used; {meta.get('sessions_left_out', 0)} other session(s) "
                     f"left out  (python tools.py train {meta['user']} --only all  uses every session again)")
    st = meta.get("steady")
    if st:
        lines.append(f"           of these, collect1: {st['sessions']} session(s), {st['runs']} runs, {st['n_steady']} steady "
                     f"/ {st['n_unsteady']} unsteady seconds (counted as focus / relax)")
    lines += [
        f"  model  : {meta.get('model', 'old version: retrain')}",
        f"  score  : {meta.get('validation', 'leave-blocks-out')} accuracy {meta['cv_accuracy']*100:.1f}%"
        + ("   <- harsh with only 4 blocks" if meta["n_blocks"] <= 4 and "people" not in meta and not st else ""),
    ]
    if meta.get("blocks_accuracy") is not None:
        lines.append(f"           same-day (leave-blocks-out): {meta['blocks_accuracy']*100:.1f}%")
    if meta.get("chance_95") is not None:
        beat = meta["cv_accuracy"] > meta["chance_95"]
        lines.append(f"  luck   : with the block labels shuffled ({meta['chance_shuffles']} times) the same test scores up to "
                     f"{meta['chance_95']*100:.1f}% (95th percentile); p = {meta['chance_p']:.3f}"
                     + ("" if beat else "   <- this model is NOT clearly better than luck"))
    lines += [
        f"  bar    : band attention score alone, threshold picked per fold: {meta['attention_only_accuracy']*100:.1f}%",
    ]
    if meta.get("no_muscle_accuracy") is not None:
        lines.append(f"  brain  : the same test without the muscle feature: {meta['no_muscle_accuracy']*100:.1f}%")
    if st:
        luck = ""
        if st.get("chance_95") is not None:
            luck = (f"; luck reaches {st['chance_95']*100:.1f}% (p = {st['chance_p']:.3f})"
                    + ("" if st["acc"] > st["chance_95"] else "   <- NOT clearly better than luck"))
        lines.append(f"  steady : collect1 seconds alone, steady against unsteady ({st['validation']}): "
                     f"{st['acc']*100:.1f}% balanced{luck}")
        lines.append(f"  clock  : the time within the run alone predicts those labels at {st['clock_acc']*100:.1f}% "
                     "(near 50% means they do not just follow the clock)")
        (on, n_on), (off, n_off) = st["probes"]["on"], st["probes"]["off"]
        if n_on and n_off:
            lines.append(f"  probes : the model said focused in {on*100:.0f}% of the seconds before 'on the letters' answers "
                         f"({n_on} s) and in {off*100:.0f}% before 'unrelated / blank' answers ({n_off} s)")
    for task, v in (meta.get("task_transfer") or {}).items():
        lines.append(f"  task   : {task} never seen in training (only {', '.join(v['trained_on'])}): {v['acc']*100:.1f}% "
                     f"balanced, against {v['with_task']*100:.1f}% with it in training"
                     + ("   <- knows the task, not focus" if v["acc"] < 0.6 else ""))
    lines += [
        f"  apps   : {'will USE this model' if meta.get('usable') else 'will NOT use this model yet (attention score instead)'}",
        f"  confusion (rows = truth)      predicted relax   predicted focus",
        f"      actual relax              {cm[0][0]:>13}   {cm[0][1]:>15}",
        f"      actual focus              {cm[1][0]:>13}   {cm[1][1]:>15}",
    ]
    if meta.get("per_person"):
        for p, v in meta["per_person"].items():
            lines.append(f"  {p}, while held out: {v['acc']*100:.0f}% over {v['rows']} rows")
    else:
        for s, v in meta["per_session"].items():
            lines.append(f"  session {s}{' (collect1)' if v.get('kind') == 'collect1' else ''}: "
                         f"{v['acc']*100:.0f}% over {v['rows']} rows")
    feats = ", ".join(f"{k} ({'+' if v > 0 else ''}{v:.1f})" for k, v in meta["top_features"][:6])
    lines.append(f"  most separating features (d, + = higher when focused): {feats}")
    if meta.get("skipped_sessions"):
        lines.append(f"  skipped (old features, no raw EEG to recompute them): {', '.join(meta['skipped_sessions'])}")
    if meta.get("simulated_left_out"):
        lines.append(f"  left out: {meta['simulated_left_out']} simulated session(s), recorded from a made-up signal")
    lines.append(f"  verdict: {verdict(meta)}")
    return "\n".join(lines)


# ---------------------------------------------------------------- whose model the apps use
# The one fallback rule, in order:
#   1. "model"       the person's own focus model, when it is current and usable (see is_current, model_usable)
#   2. "user_model"  the shared model pooled from everyone, when it is usable (2+ people, tested on held-out people)
#   3. "attention"   the band's own attention score
# (Logs written before 2026-11-11 may also say "baseline" / "user_baseline", or "svm" / "user_svm" for 1 and 2.)
SOURCE_LABELS = {"model": "your focus model", "user_model": "the shared 'user' model",
                 "attention": "the band's attention score"}


def known_users():
    """Everyone with focus data or a model, by slug, plus the current user."""
    names = set(people())
    if os.path.isdir(MODEL_DIR):
        names |= {f[:-len("_focus.json")] for f in os.listdir(MODEL_DIR) if f.endswith("_focus.json")}
    cur = current_user()
    if cur:
        names.add(cur)
    return sorted(names, key=str.lower)


def _usable_meta(name):
    meta = load_meta(name)
    return meta if is_current(meta) and model_usable(meta) and meta.get("usable", True) else None


def pick_source(name):
    """(source, own model meta, shared model meta) - the ONE fallback rule."""
    s = slug(name)
    own_meta = None if is_shared(s) else _usable_meta(s)
    sh_meta = _usable_meta(SHARED)
    source = "model" if own_meta else "user_model" if sh_meta else "attention"
    return source, own_meta, sh_meta


def user_summary(name):
    """What data exists for this person and which source the apps will use.
    Returns {"source": ..., "lines": [(text, ok_bool), ...]} for name screens."""
    s = slug(name)
    source, own_meta, sh_meta = pick_source(s)
    lines = []
    if is_shared(s):
        m = load_meta(SHARED)
        if sh_meta:
            lines.append((f"shared model: {len(sh_meta['people'])} people, {sh_meta['cv_accuracy'] * 100:.0f}% on people "
                          "it had not seen", True))
        elif m and not is_current(m):
            lines.append(("shared model: from an older version, rebuilt after the next collect", False))
        elif m and len(m.get("people", [])) < 2:
            lines.append((f"shared model: waiting for a 2nd person ({len(m.get('people', []))} so far)", False))
        elif m:
            lines.append(("shared model: not used yet (does not beat the band's attention score)", False))
        else:
            lines.append(("shared model: nobody has collected focus data yet", False))
        return {"slug": s, "source": source, "lines": lines, "new": False, "shared": True}
    meta = load_meta(s)
    n_sess = len(list_sessions(s))
    if own_meta:
        lines.append((f"focus model: {own_meta['cv_accuracy'] * 100:.0f}% accurate, {own_meta['n_sessions']} session(s)", True))
    elif meta and not is_current(meta):
        lines.append(("focus model: from an older version, run  tools.py train  to rebuild it", False))
    elif meta:
        lines.append((f"focus model: too weak to use yet ({meta['cv_accuracy'] * 100:.0f}%), collect again", False))
    elif n_sess:
        lines.append((f"focus model: {n_sess} session(s) recorded, not trained yet", False))
    else:
        lines.append(("focus model: none yet, run the focus collector", False))
    return {"slug": s, "source": source, "lines": lines, "new": not (meta or n_sess), "shared": False}


# ---------------------------------------------------------------- live classifier
class FocusClassifier:
    """The user's focus estimate from the best data they have: their focus model, else the shared one, else the
    band's attention score. With a model, every clean second also feeds the session re-centring."""

    def __init__(self, user=None, ema=0.35):
        self.user = slug(user or current_user() or SHARED)
        self.model, self.features, self.meta = None, MODEL_FEATURES, {}
        self.centring = None
        self.reason = ""                      # why the person's own model is not being used, if it exists
        self.source, own_meta, _ = pick_source(self.user)
        own = load_meta(self.user) if not is_shared(self.user) else None
        if own and not is_current(own):
            self.reason = "your focus model is from an older version (run tools.py train to rebuild it)"
        elif own and not own_meta:
            self.reason = (f"your focus model is too weak ({(own.get('cv_accuracy') or 0)*100:.0f}% vs attention "
                           f"{(own.get('attention_only_accuracy') or 0)*100:.0f}%)")
        if self.source in ("model", "user_model"):
            try:
                import joblib
                bundle = joblib.load(model_path(self.user if self.source == "model" else SHARED))
                self.model, self.features, self.meta = bundle["pipeline"], bundle["features"], bundle["meta"]
                c = bundle["centring"]
                self.centring = SessionCentring(c["mean"], c["sd"], c.get("tau_s", CENTRE_TAU_S),
                                                c.get("prior_s", CENTRE_PRIOR_S))
                self._focus_col = list(self.model.classes_).index(1)
            except Exception:  # noqa: BLE001  unreadable model file: the band's score is all that is left
                self.model = self.centring = None
                self.source = "attention"
        self._init_live(ema)

    def _init_live(self, ema):
        """The live smoothing and level state (rawfocus.RawFocus starts from this without loading a model)."""
        self.ema = ema
        self.p_raw = None
        self.p = None
        self.state = "unknown"            # "focused" / "unfocused": derived from the level
        self.level = "unknown"            # one of LEVELS, see above
        self.level_since = None
        self.last_artifact = False
        self.noisy = False                # fewer than CLEAN_MIN clean seconds in the last minute
        self.recent = collections.deque() # (t, clean) over the last CLEAN_WINDOW_S
        self.hist = collections.deque(maxlen=3600)
        self._lvl = None
        self._lvl_cand, self._lvl_n = None, 0

    @property
    def fallback(self):
        return self.source != "model"

    @property
    def score(self):
        return int(round(100 * self.p)) if self.p is not None else 0

    def clean_per_min(self):
        return sum(c for _, c in self.recent)

    def describe(self):
        """(one-line explanation of the data in use, True if it is a trained model)."""
        if self.source == "model":
            mt = self.meta
            return (f"Using your focus model  ·  {mt.get('cv_accuracy', 0) * 100:.0f}% accuracy  ·  "
                    f"{mt.get('n_sessions', 0)} session(s)  ·  trained {mt.get('trained', '')[:10]}"), True
        shared = is_shared(self.user)
        tail = "" if shared else (f"  ·  {self.reason or 'no model of your own yet'}: run the focus collector "
                                  f"as {self.user} for a personal estimate")
        if self.source == "user_model":
            mt = self.meta
            return (f"Using the shared 'user' model  ·  {len(mt.get('people', []))} people  ·  "
                    f"{mt.get('cv_accuracy', 0) * 100:.0f}% on people it had not seen" + tail), True
        why = self.reason or "No focus model"
        return (f"{why} for {self.user}, and no shared model yet: showing the band's attention score. "
                "Run the focus collector (xm20.py collect)."), False

    def track(self, row):
        """Count clean seconds over the last minute; sets and returns self.noisy (adapt calls this directly)."""
        t = row.get("t", time.time())
        self.recent.append((t, not row.get("artifact")))
        while self.recent and self.recent[0][0] <= t - CLEAN_WINDOW_S:
            self.recent.popleft()
        full = t - self.recent[0][0] >= CLEAN_WINDOW_S - 1.5
        self.noisy = full and self.clean_per_min() < CLEAN_MIN
        return self.noisy

    def observe(self, row):
        """Feed one CLEAN second to the session re-centring (update() does this itself; adapt calls it directly)."""
        if self.centring is not None and row is not None:
            self.centring.observe([row[k] for k in self.features])

    def predict_raw(self, row):
        """Focus probability of one second. Pure: it does not learn from the row (see observe)."""
        if self.source in ("model", "user_model"):
            x = self.centring.transform(np.array([[row[k] for k in self.features]], dtype=float))
            return float(self.model.predict_proba(x)[0][self._focus_col])
        return float(row.get("attention", 0)) / 100.0

    def update(self, row):
        if row is None:
            return self.p
        self.track(row)
        if not row.get("artifact"):
            self.observe(row)
        self.p_raw = self.predict_raw(row)
        self.last_artifact = bool(row.get("artifact"))
        if not self.last_artifact:                       # hold the estimate through artifacts
            self.p = self.p_raw if self.p is None else self.ema * self.p_raw + (1 - self.ema) * self.p
        t = row.get("t", time.time())
        if self.noisy:
            self._lvl, self._lvl_cand, self._lvl_n = None, None, 0
            self.level, self.state, self.level_since = "unknown", "unknown", None
        elif self.p is not None:
            self._update_level(self.p, t)
        self.hist.append((t, self.p, self.level, self.last_artifact))
        return self.p

    def _update_level(self, p, t):
        new, cur = level_index(p), self._lvl
        if cur is not None:
            if new > cur and p < LEVELS[new][1] + LEVEL_HYST:
                new = cur                                 # not clearly above the higher threshold yet
            elif new < cur and p >= LEVELS[cur][1] - LEVEL_HYST:
                new = cur                                 # not clearly below the current threshold yet
        if new == cur:
            self._lvl_cand, self._lvl_n = None, 0
            return
        if self._lvl_cand == new:
            self._lvl_n += 1
        else:
            self._lvl_cand, self._lvl_n = new, 1
        need = LEVEL_DWELL_UP if cur is None or new > cur else LEVEL_DWELL_DOWN
        if cur is None or self._lvl_n >= need:
            self._lvl = new
            self.level = LEVELS[new][0]
            self.level_since = t
            self.state = "focused" if new >= 2 else "unfocused"
            self._lvl_cand, self._lvl_n = None, 0


# ---------------------------------------------------------------- CLI
def cli(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    only = None
    if "--only" in argv:                              # train --only collect1 | collect | all
        i = argv.index("--only")
        only = argv[i + 1] if len(argv) > i + 1 else ""
        del argv[i:i + 2]
    cmd = argv[0] if argv else "report"
    user = argv[1] if len(argv) > 1 else current_user()
    if cmd == "list":
        users = known_users()
        for u in users:
            info = user_summary(u)
            print(f"{u:20} " + "   ".join(t for t, _ in info["lines"]) + f"   -> apps use {SOURCE_LABELS[info['source']]}")
        if not users:
            print("no users yet: run xm20.py collect")
    elif cmd == "train":
        if not user:
            sys.exit("no current user: pass a name, e.g.  python tools.py train alice")
        try:
            print(format_report(train(user, only=only)))
        except ValueError as e:                      # nothing to train on, or a wrong --only
            sys.exit(str(e))
    else:
        meta = load_meta(user) if user else None
        print(format_report(meta) if meta else f"no model for {user!r}: run xm20.py collect, or  train <user>")


if __name__ == "__main__":
    cli()
