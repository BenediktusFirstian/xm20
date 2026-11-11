"""
xm20/focus_model.py - focused / unfocused classifier shared by the XM20 programs.

Training data : data/focus/<user>/<session>.csv      (written by xm20.py collect)
Model         : models/<user>_focus.joblib + models/<user>_focus.json
Live use      : clf = FocusClassifier(user)
                clf.update(extract_row(stream))      once per second
                clf.p (0..1 smoothed), clf.score (0..100), clf.state ("focused"/"unfocused"/"unknown")
                clf.source: "model" (usable model) > "baseline" (the user's eyes-open profile) > "attention"

    python xm20.py train  [user]     # (re)train from all of the user's sessions, print report
    python xm20.py report [user]     # print the saved model's report
    python xm20.py models              # users with data and models

Design
  * one feature row per second from a 2 s window; extract_row() is the ONLY feature code,
    used identically for training and live, so there is no train/serve skew
  * every feature is z-scored against the session it comes from (see "session re-centring" below), because the
    same person's features shift from one session to the next and the model would read that shift as focus
  * L1 logistic regression, class-balanced, fixed C (no grid search to overfit). It gives probabilities directly,
    and the L1 penalty switches off features that do not help. It replaced an RBF-SVM on 2026-11-11: on Ben's two
    sessions, with the re-centring, it scores 78% on held-out blocks and 78% on a session it was not trained on
    (re-centred live-style, second by second), where the SVM scored 72% and 64%. The SVM version is kept,
    unused, in xm20/svm.py for reading
  * validated leave-blocks-out (GroupKFold over session+block), never random windows,
    because neighbouring windows overlap and a random split would flatter the score
  * live output smoothed (EMA) with hysteresis and dwell so the state does not flicker
  * the band's own attention score is also evaluated alone, as the bar the model has to beat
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

from .stream import FS, BANDS
from .features import features
from .profile import current_user, load_profile, list_profiles, profile_path, SHARED, is_shared, slug as _profile_slug
from .paths import FOCUS_DATA_DIR as DATA_DIR, MODEL_DIR

SESSIONS_INDEX = os.path.join(DATA_DIR, "sessions.csv")
LABELS = ("relax", "focus")                       # class 0, class 1
# live levels from the smoothed focus probability: a level must hold for LEVEL_DWELL seconds before it is
# shown, and crossing a threshold needs an extra LEVEL_HYST margin, so the display does not flicker
LEVELS = [("much distracted", 0.00), ("distracted", 0.30), ("focused", 0.55), ("deep focus", 0.80)]
LEVEL_DWELL = 2
LEVEL_HYST = 0.04


def level_index(p):
    idx = 0
    for i, (_, thr) in enumerate(LEVELS):
        if p >= thr:
            idx = i
    return idx
MODEL_FEATURES = ["Delta", "Theta", "Alpha", "Beta", "Gamma",
                  "relax", "engage", "drowsy", "tension", "tbr", "entropy", "hf", "lf",
                  "attention", "meditation"] + [f"dev_{b}" for b in BANDS]
# lapse: a typing second spent in a pause (set by collect); keys: key presses in that second, typing blocks only
ROW_FIELDS = ["t", "session", "block", "label", "task", "sec_in_block", "warmup", "artifact", "lapse", "keys",
              "signal", "p2p", "clench", "blink"] + MODEL_FEATURES


def slug(name):
    return _profile_slug(name)          # same rule as the baseline profiles, so both stay linked per person


# ---------------------------------------------------------------- features (training == live)
def extract_row(stream, now=None):
    """One feature row from the last 2 s of the stream, or None if not enough data yet."""
    if len(stream.raw) < 2 * FS:
        return None
    now = now or time.time()
    raw = np.array([v for _, v in list(stream.raw)[-2 * FS:]], dtype=float)
    m, f, X = features(raw, stream.latest)
    sel = (f >= 1) & (f < 45)
    P = X[sel] / (X[sel].sum() + 1e-9)
    entropy = float(-(P * np.log(P + 1e-12)).sum() / math.log(len(P)))
    last = raw[-FS:]
    row = {k: float(m[k]) for k in ("Delta", "Theta", "Alpha", "Beta", "Gamma",
                                    "relax", "engage", "drowsy", "tension", "p2p")}
    row["attention"] = float(m["attention"])
    row["meditation"] = float(m["meditation"])
    row["signal"] = int(m["signal"])
    row["tbr"] = row["Theta"] / (row["Beta"] + 1e-6)          # theta/beta ratio
    row["entropy"] = entropy                                   # spectral flatness 0..1
    row["hf"] = float(np.sqrt(np.mean(np.diff(last) ** 2)))    # roughness = muscle energy
    row["lf"] = float(last.std())                              # amplitude
    for b in BANDS:
        row[f"dev_{b}"] = math.log10(stream.latest.get(b, 0) + 1)
    row["clench"] = int(stream.seconds_since_clench() < 1.5)
    row["blink"] = int(now - stream.last_blink < 1.0)
    row["artifact"] = int(row["p2p"] > 600 or row["clench"] or row["blink"] or row["signal"] >= 25)
    row["t"] = now
    return row


# ---------------------------------------------------------------- data files
def user_dir(user):
    return os.path.join(DATA_DIR, slug(user))


def list_sessions(user):
    return sorted(glob.glob(os.path.join(user_dir(user), "*.csv")))


def model_path(user):
    return os.path.join(MODEL_DIR, f"{slug(user)}_focus.joblib")


def meta_path(user):
    return os.path.join(MODEL_DIR, f"{slug(user)}_focus.json")


def save_session(user, rows):
    os.makedirs(user_dir(user), exist_ok=True)
    name = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(user_dir(user), name + ".csv")
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ROW_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "session": name})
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


def load_rows(user):
    rows = []
    for path in list_sessions(user):
        session = os.path.splitext(os.path.basename(path))[0]
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                row = {}
                for k, v in r.items():
                    if k in ("label", "session"):
                        row[k] = v
                    else:
                        try:
                            row[k] = float(v)
                        except (TypeError, ValueError):
                            row[k] = v
                row["session"] = session
                rows.append(row)
    return rows


def clean_rows(rows):
    """Rows training may use: labelled, and not an artifact, a block's warm-up or a typing pause (sessions saved
    before the lapse column existed have none, so all their seconds count as before)."""
    return [r for r in rows if r.get("label") in LABELS and not r.get("artifact") and not r.get("warmup")
            and not r.get("lapse")]


def load_meta(user):
    try:
        with open(meta_path(user), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------- session re-centring
# The same person's features shift from one session to the next (electrode contact, skin, time of day), and a model
# trained on raw features reads that shift as focus or relax. On Ben's two sessions, trained on one and tested on the
# other, the logistic regression scored 73% on raw features and 79% with each session z-scored against itself.
# So every feature is z-scored against the session it came from:
#   training : each collect session against its own mean and sd. Its focus and relax blocks are balanced, so its
#              mean sits between the two states.
#   live     : against a running mean and sd of THIS session's clean seconds (SessionCentring). The first
#              CENTRE_TAU_S seconds are a plain running average, so a session's offset is learned in a few minutes;
#              after that it moves slowly (time constant CENTRE_TAU_S). For the very first seconds it leans on the
#              average of the training sessions, worth CENTRE_PRIOR_S seconds of data, which then fades out. Ben's
#              two sessions differ by 1-1.7 sd on many features, so the training average is only a starting
#              point: fading after 5 s, the model scored 78% on the other session (73% without re-centring), and
#              76% when the training average kept a lasting 12% weight. The first half-minute of a session is
#              unreliable either way, because the running average has only seen one state so far.
# The price: a state held for many minutes slowly becomes the new middle, so the estimate is partly relative to your
# own recent level. Once the first 15 min are past, 4 min of steady low focus have absorbed about a fifth of the
# drop; earlier in a session, more. Adapt freezes the running average while it has changed the room, so it cannot
# learn away the lapse it is responding to.
CENTRE_TAU_S = 900
CENTRE_PRIOR_S = 5
MODEL_KIND = "l1-logistic, session z-scored"      # models trained by anything else (the old SVM) must be retrained
L1_C = 0.1                                          # fixed: chosen once on Ben's data, not searched per training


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


def l1_logistic():
    """The classifier: L1 logistic regression, class-balanced. scikit-learn 1.8 replaced penalty= with l1_ratio=."""
    import sklearn
    from sklearn.linear_model import LogisticRegression
    kw = dict(C=L1_C, solver="saga", class_weight="balanced", max_iter=20000)
    if tuple(int(v) for v in sklearn.__version__.split(".")[:2]) >= (1, 8):
        return LogisticRegression(l1_ratio=1.0, **kw)
    return LogisticRegression(penalty="l1", **kw)


def make_pipeline_l1():
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(StandardScaler(), l1_logistic())


# ---------------------------------------------------------------- training
def train(user):
    """Train one person's model from all of their sessions. "user" trains the shared model instead."""
    if is_shared(user):
        meta = train_shared()
        if meta is None:
            raise ValueError("no focus sessions from anyone yet: run xm20.py collect with your own name first")
        return meta
    rows = load_rows(user)
    clean = clean_rows(rows)
    if not clean:
        raise ValueError(f"no training data for {user}: run xm20.py collect first")
    blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
    return _fit_and_save(slug(user), rows, clean, cv_groups=blocks, blocks=blocks,
                         extra={"validation": "leave-blocks-out"})


def _fit_and_save(name, rows, clean, cv_groups, blocks, extra):
    """Z-score per session, validate (GroupKFold over cv_groups), fit the final L1 logistic regression, save it."""
    from sklearn.model_selection import GroupKFold, cross_val_predict
    import joblib

    X_raw = np.array([[r[k] for k in MODEL_FEATURES] for r in clean], dtype=float)
    sessions = np.array([r["session"] for r in clean])
    X = centre_by_session(X_raw, sessions)          # each session against itself; uses no labels, so no leak
    y = np.array([LABELS.index(r["label"]) for r in clean])
    groups = np.asarray(cv_groups)
    uniq = sorted(set(blocks))
    if len(uniq) < 4 or len(set(y)) < 2:
        raise ValueError(f"need at least 2 focus and 2 relax blocks with clean data, have {len(uniq)} blocks")
    cv = GroupKFold(n_splits=min(len(set(groups)), 8))

    # one fixed model, no search: the score below is an honest out-of-fold estimate, not the best of many tries
    pred = cross_val_predict(make_pipeline_l1(), X, y, groups=groups, cv=cv)
    acc = float((pred == y).mean())
    cm = [[int(((y == a) & (pred == b)).sum()) for b in (0, 1)] for a in (0, 1)]

    per_session = {}
    for s in sorted(set(r["session"] for r in clean)):
        idx = np.array([r["session"] == s for r in clean])
        per_session[s] = {"rows": int(idx.sum()), "acc": float((pred[idx] == y[idx]).mean())}

    # second opinion: train on the first half of every block, test on the second half. No block-to-block
    # drift in the way, so it is optimistic, but with only 4 blocks leave-blocks-out can read below chance.
    tr_idx, te_idx = [], []
    for g in uniq:
        idx = sorted((i for i in range(len(clean)) if blocks[i] == g), key=lambda i: clean[i]["t"])
        h = len(idx) // 2
        tr_idx += idx[:h]
        te_idx += idx[h:]
    within = None
    if te_idx and len(set(y[tr_idx])) == 2:
        m2 = make_pipeline_l1().fit(X[tr_idx], y[tr_idx])
        within = float((m2.predict(X[te_idx]) == y[te_idx]).mean())

    # the bar to beat: the band's own attention score with the best fixed threshold (raw, in-sample, so optimistic)
    att = X_raw[:, MODEL_FEATURES.index("attention")]
    att_acc = max(float(((att >= thr).astype(int) == y).mean()) for thr in range(10, 95, 5))

    # which features separate the classes within a session (Cohen's d, + means higher when focused)
    d = {}
    for i, k in enumerate(MODEL_FEATURES):
        a, b = X[y == 1, i], X[y == 0, i]
        sd = math.sqrt((a.var() + b.var()) / 2) or 1e-9
        d[k] = float((a.mean() - b.mean()) / sd)
    top = sorted(d.items(), key=lambda kv: -abs(kv[1]))[:8]

    # final model on everything. Logistic regression gives probabilities directly, so no calibration step.
    final = make_pipeline_l1().fit(X, y)
    coef = final[-1].coef_.ravel()
    weights = sorted(((k, float(c)) for k, c in zip(MODEL_FEATURES, coef) if abs(c) > 1e-9), key=lambda kv: -abs(kv[1]))

    # the live starting point for re-centring: the average session (mean of the sessions' means and sds)
    stats = [session_stats(X_raw[sessions == s]) for s in sorted(set(sessions.tolist()))]
    centring = {"mean": np.mean([m for m, _ in stats], axis=0).tolist(), "sd": np.mean([s for _, s in stats], axis=0).tolist(),
                "tau_s": CENTRE_TAU_S, "prior_s": CENTRE_PRIOR_S}
    meta = {
        "user": name, "trained": datetime.now().isoformat(timespec="seconds"), "model": MODEL_KIND, "C": L1_C,
        "n_sessions": len(per_session), "n_blocks": len(uniq), "n_rows": len(rows), "n_clean": len(clean),
        "n_focus": int((y == 1).sum()), "n_relax": int((y == 0).sum()),
        "cv_accuracy": acc, "cv_confusion": cm, "per_session": per_session,
        "within_split_accuracy": within, "attention_only_accuracy": att_acc,
        "usable": model_usable({"cv_accuracy": acc, "within_split_accuracy": within, "attention_only_accuracy": att_acc}),
        "weights": weights, "top_features": top, "features": MODEL_FEATURES,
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
# "user" is everyone at once: its baseline is the average of every person's resting baseline, and its focus model
# is trained on every person's collect sessions pooled together. Apps use it when no name is given, and for a
# name that has no usable data of its own. It is rebuilt after every baseline and every collect session.
def people(with_sessions=False):
    """Real people (never the shared "user"), optionally only those with focus sessions."""
    if with_sessions:
        names = [d for d in os.listdir(DATA_DIR) if os.path.isdir(os.path.join(DATA_DIR, d))] if os.path.isdir(DATA_DIR) else []
    else:
        names = known_users()
    return sorted((n for n in names if not is_shared(n)), key=str.lower)


def build_shared_baseline():
    """Average everyone's resting baselines into profiles/user.json. Returns the profile, or None if nobody has one.
    Baselines with no alpha response are left out when at least one better one exists. The spread includes how
    much people differ from each other, so the shared baseline reacts a little less than a personal one."""
    path = profile_path(SHARED)
    profs = [(n, load_profile(n)) for n in list_profiles() if not is_shared(n)]
    profs = [(n, p) for n, p in profs if p and baseline_reference(p)]
    trusted = [(n, p) for n, p in profs if p.get("quality") in ("good", "weak")]
    use = trusted or profs
    if not use:
        if os.path.exists(path):
            os.remove(path)
        return None
    shared = {"name": SHARED, "created": datetime.now().isoformat(timespec="seconds"),
              "quality": f"shared by {len(use)} {'person' if len(use) == 1 else 'people'}" + ("" if trusted else ", unverified"),
              "shared_from": [n for n, _ in use]}
    for cond in ("eyes_open", "eyes_closed"):
        means = [p.get(cond, {}).get("mean", {}) for _, p in use]
        sds = [p.get(cond, {}).get("sd", {}) for _, p in use]
        keys = set.intersection(*(set(m) for m in means)) if means else set()
        mean = {k: float(np.mean([m[k] for m in means])) for k in keys}
        sd = {k: float(math.sqrt(np.mean([s.get(k, 0.0) ** 2 for s in sds]) + np.var([m[k] for m in means]))) for k in keys}
        shared[cond] = {"mean": mean, "sd": sd, "n": int(sum(p.get(cond, {}).get("n", 0) for _, p in use))}
    shared["alpha_reactivity"] = float(np.mean([p.get("alpha_reactivity", 0.0) for _, p in use]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(shared, fh, indent=2)
    return shared


def train_shared():
    """Pool every person's clean collect data into models/user_focus.*. Validated leave-ONE-PERSON-out, because
    the question is how it does on someone it has never seen; usable only with 2+ people. None if nobody has data."""
    rows, clean = [], []
    for p in people(with_sessions=True):
        r = load_rows(p)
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
    """Rebuild the shared baseline and model. Returns (baseline or None, model meta or None, error text or None)."""
    base = build_shared_baseline()
    try:
        return base, train_shared(), None
    except ValueError as e:
        for f in (model_path(SHARED), meta_path(SHARED)):      # too little pooled data: drop a stale model
            if os.path.exists(f):
                os.remove(f)
        return base, None, str(e)


def is_current(meta):
    """True for a model trained by this file. Older ones (the RBF-SVM) have no re-centring data and must be retrained."""
    return bool(meta) and meta.get("model") == MODEL_KIND


def model_usable(meta):
    """Apps use the model only when it is clearly better than guessing and than the band's attention score."""
    cv = meta.get("cv_accuracy") or 0.0
    within = meta.get("within_split_accuracy") or 0.0
    att = meta.get("attention_only_accuracy") or 0.0
    return cv >= 0.6 and cv >= att - 0.05 or (cv >= 0.45 and within >= 0.75)


def verdict(meta):
    acc = meta["cv_accuracy"]
    within = meta.get("within_split_accuracy") or 0.0
    if acc >= 0.85:
        return "strong: ready for live use"
    if acc >= 0.75:
        return "usable: fine for logs and nudges, expect some flicker"
    if acc >= 0.65:
        return "weak: collect 2-3 more sessions, keep your face still during focus blocks"
    if within >= 0.75:
        return ("the two conditions differ inside a block but drift between blocks: "
                "another session (ideally with the other condition first) should fix this")
    return ("near chance: focus and relax did not differ in the signal. Make the focus task harder, "
            "keep your gaze on the dot in both, and collect again")


def format_report(meta):
    cm = meta["cv_confusion"]
    within = meta.get("within_split_accuracy")
    title = (f"Shared focus model 'user' ({len(meta['people'])} {'person' if len(meta['people']) == 1 else 'people'}: "
             f"{', '.join(meta['people'])})" if "people" in meta else f"Focus model for {meta['user']}")
    lines = [
        f"{title}   trained {meta['trained'][:16].replace('T', ' ')}",
        f"  data   : {meta['n_sessions']} session(s), {meta['n_blocks']} blocks, {meta['n_rows']} rows, "
        f"{meta['n_clean']} clean ({meta['n_focus']} focus / {meta['n_relax']} relax)",
        f"  model  : {meta.get('model', 'RBF-SVM (old: retrain)')}, C={meta.get('C')}",
        f"  score  : {meta.get('validation', 'leave-blocks-out')} accuracy {meta['cv_accuracy']*100:.1f}%"
        + ("   <- harsh with only 4 blocks, can read below 50%" if meta["n_blocks"] <= 4 and "people" not in meta else ""),
        f"           within-block split (optimistic): {within*100:.1f}%" if within is not None else "           within-block split: n/a",
        f"  bar    : band attention score alone, best threshold: {meta['attention_only_accuracy']*100:.1f}%",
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
            lines.append(f"  session {s}: {v['acc']*100:.0f}% over {v['rows']} rows")
    feats = ", ".join(f"{k} ({'+' if v > 0 else ''}{v:.1f})" for k, v in meta["top_features"][:6])
    lines.append(f"  most separating features (d, + = higher when focused): {feats}")
    if meta.get("weights") is not None:
        w = meta["weights"]
        lines.append(f"  model weights ({len(w)} of {len(meta['features'])} features in use, + = pushes towards focus): "
                     + ", ".join(f"{k} {v:+.2f}" for k, v in w[:8]))
    lines.append(f"  verdict: {verdict(meta)}")
    return "\n".join(lines)


# ---------------------------------------------------------------- one person's data
# Each person's baseline profile (data/profiles/<name>.json) and focus model (models/<name>_focus.*) share
# the same slug, so the live apps can pick the best source that exists for them:
#   1. "model"     their trained focus model, when it is usable (see model_usable) and current (see is_current)
#   2. "baseline"  their eyes-open baseline: how far engagement / alpha-beta / attention move from rest
#   3. "attention" the band's own attention score, when there is neither
#   then the shared "user" (everyone pooled), for anyone without usable data of their own:
#   4. "user_model"    the shared focus model, when it is usable (2+ people, tested on people it had not seen)
#   5. "user_baseline" the shared baseline (everyone's resting baselines averaged)
# The order is: own model > shared model > own baseline > shared baseline > attention. A model that was tested
# on held-out people beats a hand-weighted baseline rule, even when the baseline is your own.
# (Logs written before 2026-11-11 say "svm" / "user_svm" for sources 1 and 4.)
SOURCE_LABELS = {"model": "your focus model", "baseline": "your baseline",
                 "user_model": "the shared 'user' model", "user_baseline": "the shared 'user' baseline",
                 "attention": "the band's attention score"}
BASELINE_KEYS = ("engage", "relax", "attention")
BASELINE_WEIGHTS = {"engage": 0.4, "relax": -0.3, "attention": 0.3}    # + = pushes toward focused


def baseline_reference(profile):
    """Eyes-open mean / sd of the keys the baseline estimate uses, or None if the profile lacks them."""
    eo = (profile or {}).get("eyes_open", {})
    mean, sd = eo.get("mean", {}), eo.get("sd", {})
    if not all(k in mean for k in BASELINE_KEYS):
        return None
    ref = {}
    for k in BASELINE_KEYS:
        floor = 10.0 if k == "attention" else 0.25 * abs(mean[k])     # 20 s of rest gives a narrow sd
        ref[k] = (float(mean[k]), max(float(sd.get(k, 0.0)), floor, 1e-6))
    return {"ref": ref, "created": profile.get("created", ""), "quality": profile.get("quality", "?")}


def baseline_p(row, ref):
    """Focus probability from how far this second sits from the user's resting eyes-open baseline.
    Resting looks like ~45% (distracted side of the line); clearly more engaged than rest climbs past 55%."""
    z = sum(w * (row[k] - ref[k][0]) / ref[k][1] for k, w in BASELINE_WEIGHTS.items())
    z = max(-4.0, min(4.0, z))
    return 1.0 / (1.0 + math.exp(-(1.2 * z - 0.2)))


def known_users():
    """Everyone with a baseline, focus data or a model, by slug."""
    names = set(list_profiles())
    if os.path.isdir(DATA_DIR):
        names |= {d for d in os.listdir(DATA_DIR) if os.path.isdir(os.path.join(DATA_DIR, d))}
    if os.path.isdir(MODEL_DIR):
        names |= {f[:-len("_focus.json")] for f in os.listdir(MODEL_DIR) if f.endswith("_focus.json")}
    return sorted(names, key=str.lower)


def _usable_meta(name):
    meta = load_meta(name)
    return meta if is_current(meta) and model_usable(meta) and meta.get("usable", True) else None


def pick_source(name):
    """(source, own model meta, own baseline ref, shared model meta, shared baseline ref) - the ONE fallback rule."""
    s = slug(name)
    own_meta = None if is_shared(s) else _usable_meta(s)
    own_base = None if is_shared(s) else baseline_reference(load_profile(s))
    sh_meta = _usable_meta(SHARED)
    sh_base = baseline_reference(load_profile(SHARED))
    source = ("model" if own_meta else "user_model" if sh_meta else "baseline" if own_base
              else "user_baseline" if sh_base else "attention")
    return source, own_meta, own_base, sh_meta, sh_base


def user_summary(name):
    """What data exists for this person and which source the apps will use.
    Returns {"source": ..., "lines": [(text, ok_bool), ...]} for name screens."""
    s = slug(name)
    source, own_meta, own_base, sh_meta, sh_base = pick_source(s)
    lines = []
    if is_shared(s):
        m = load_meta(SHARED)
        lines.append((f"shared baseline: {sh_base['quality']}" if sh_base else "shared baseline: nobody has a baseline yet",
                      bool(sh_base)))
        if sh_meta:
            lines.append((f"shared model: {len(sh_meta['people'])} people, {sh_meta['cv_accuracy'] * 100:.0f}% on people "
                          "it had not seen", True))
        elif m and not is_current(m):
            lines.append(("shared model: from the old SVM, rebuilt after the next baseline or collect", False))
        elif m and len(m.get("people", [])) < 2:
            lines.append((f"shared model: waiting for a 2nd person ({len(m.get('people', []))} so far)", False))
        elif m:
            lines.append(("shared model: not used yet (does not beat the band's attention score)", False))
        else:
            lines.append(("shared model: nobody has collected focus data yet", False))
        return {"slug": s, "source": source, "lines": lines, "new": False, "shared": True}
    prof = load_profile(s)
    meta = load_meta(s)
    n_sess = len(list_sessions(s))
    if own_base:
        lines.append((f"baseline: {own_base['created'][:10]}  ({own_base['quality']})", True))
    else:
        lines.append(("baseline: none yet", False))
    if own_meta:
        lines.append((f"focus model: {own_meta['cv_accuracy'] * 100:.0f}% accurate, {own_meta['n_sessions']} session(s)", True))
    elif meta and not is_current(meta):
        lines.append(("focus model: from the old SVM, run  xm20.py train  to rebuild it", False))
    elif meta:
        lines.append((f"focus model: too weak to use yet ({meta['cv_accuracy'] * 100:.0f}%), collect again", False))
    elif n_sess:
        lines.append((f"focus model: {n_sess} session(s) recorded, not trained yet", False))
    else:
        lines.append(("focus model: none yet", False))
    return {"slug": s, "source": source, "lines": lines, "new": not (prof or meta or n_sess), "shared": False}


# ---------------------------------------------------------------- live classifier
class FocusClassifier:
    """The user's focus estimate from the best data they have: focus model, else baseline, else attention score.
    With a focus model, every clean second also feeds the session re-centring (see SessionCentring)."""

    def __init__(self, user=None, on_th=0.6, off_th=0.4, on_dwell=2, off_dwell=3, ema=0.35):
        self.user = slug(user or current_user() or SHARED)
        self.model, self.features, self.meta = None, MODEL_FEATURES, {}
        self.centring = None
        self.reason = ""                      # why the person's own model is not being used, if it exists but is weak
        self.baseline = None
        self.source, own_meta, own_base, sh_meta, sh_base = pick_source(self.user)
        own = load_meta(self.user) if not is_shared(self.user) else None
        if own and not is_current(own):
            self.reason = "your focus model is from the old SVM (run xm20.py train to rebuild it)"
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
            except Exception:  # noqa: BLE001  unreadable or old model file: fall through to the baselines
                self.model = self.centring = None
                self.source = "baseline" if own_base else "user_baseline" if sh_base else "attention"
        if self.source in ("baseline", "user_baseline"):
            self.baseline = own_base if self.source == "baseline" else sh_base
        self.on_th, self.off_th, self.on_dwell, self.off_dwell, self.ema = on_th, off_th, on_dwell, off_dwell, ema
        self.p_raw = None
        self.p = None
        self.state = "unknown"            # "focused" / "unfocused": derived from the level
        self.level = "unknown"            # one of LEVELS, see above
        self.level_since = None
        self.last_artifact = False
        self.hist = collections.deque(maxlen=3600)
        self._lvl = None
        self._lvl_cand, self._lvl_n = None, 0

    @property
    def fallback(self):
        return self.source != "model"

    @property
    def score(self):
        return int(round(100 * self.p)) if self.p is not None else 0

    def describe(self):
        """(one-line explanation of the data in use, True if it is the user's own data)."""
        if self.source == "model":
            mt = self.meta
            return (f"Using your focus model  ·  {mt.get('cv_accuracy', 0) * 100:.0f}% accuracy  ·  "
                    f"{mt.get('n_sessions', 0)} session(s)  ·  trained {mt.get('trained', '')[:10]}"), True
        if self.source == "baseline":
            why = self.reason or "no focus model yet"
            return (f"Using your baseline from {self.baseline['created'][:10]} ({self.baseline['quality']})  ·  "
                    f"{why}: run the focus collector for a sharper estimate"), True
        shared = is_shared(self.user)
        tail = "" if shared else (f"  ·  {self.reason or 'no data of your own yet'}: run the baseline and the focus "
                                  f"collector as {self.user} for a personal estimate")
        if self.source == "user_model":
            mt = self.meta
            return (f"Using the shared 'user' model  ·  {len(mt.get('people', []))} people  ·  "
                    f"{mt.get('cv_accuracy', 0) * 100:.0f}% on people it had not seen" + tail), True
        if self.source == "user_baseline":
            return f"Using the shared 'user' baseline  ·  {self.baseline['quality']}" + tail, True
        why = f"{self.reason}, and no baseline" if self.reason else "No baseline or focus model"
        return (f"{why} for {self.user}, and no shared data yet: showing the band's attention score. "
                "Run the baseline, then the focus collector."), False

    def observe(self, row):
        """Feed one CLEAN second to the session re-centring (update() does this itself; adapt calls it directly)."""
        if self.centring is not None and row is not None:
            self.centring.observe([row[k] for k in self.features])

    def predict_raw(self, row):
        """Focus probability of one second. Pure: it does not learn from the row (see observe)."""
        if self.source in ("model", "user_model"):
            x = self.centring.transform(np.array([[row[k] for k in self.features]], dtype=float))
            return float(self.model.predict_proba(x)[0][self._focus_col])
        if self.source in ("baseline", "user_baseline"):
            return baseline_p(row, self.baseline["ref"])
        return float(row.get("attention", 0)) / 100.0

    def update(self, row):
        if row is None:
            return self.p
        if not row.get("artifact"):
            self.observe(row)
        self.p_raw = self.predict_raw(row)
        self.last_artifact = bool(row.get("artifact"))
        if not self.last_artifact:                       # hold the estimate through artifacts
            self.p = self.p_raw if self.p is None else self.ema * self.p_raw + (1 - self.ema) * self.p
        t = row.get("t", time.time())
        if self.p is not None:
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
        if cur is None or self._lvl_n >= LEVEL_DWELL:
            self._lvl = new
            self.level = LEVELS[new][0]
            self.level_since = t
            self.state = "focused" if new >= 2 else "unfocused"
            self._lvl_cand, self._lvl_n = None, 0


# ---------------------------------------------------------------- CLI
def cli(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    cmd = argv[0] if argv else "report"
    user = argv[1] if len(argv) > 1 else current_user()
    if cmd == "list":
        users = known_users()
        for u in users:
            info = user_summary(u)
            print(f"{u:20} " + "   ".join(t for t, _ in info["lines"]) + f"   -> apps use {SOURCE_LABELS[info['source']]}")
        if not users:
            print("no users yet: run xm20.py baseline, then xm20.py collect")
    elif cmd == "train":
        if not user:
            sys.exit("no current user: pass a name, e.g.  python xm20.py train alice")
        print(format_report(train(user)))
    else:
        meta = load_meta(user) if user else None
        print(format_report(meta) if meta else f"no model for {user!r}: run xm20.py collect, or  train <user>")


if __name__ == "__main__":
    cli()
