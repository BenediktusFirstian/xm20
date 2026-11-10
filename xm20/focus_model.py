"""
xm20_focus_model.py - focused / unfocused SVM shared by the XM20 programs.

Training data : data/focus/<user>/<session>.csv      (written by xm20.py collect)
Model         : models/<user>_focus.joblib + models/<user>_focus.json
Live use      : clf = FocusClassifier(user)
                clf.update(extract_row(stream))      once per second
                clf.p (0..1 smoothed), clf.score (0..100), clf.state ("focused"/"unfocused"/"unknown")

    python xm20.py train  [user]     # (re)train from all of the user's sessions, print report
    python xm20.py report [user]     # print the saved model's report
    python xm20.py models              # users with data and models

Design
  * one feature row per second from a 2 s window; extract_row() is the ONLY feature code,
    used identically for training and live, so there is no train/serve skew
  * SVM, RBF kernel, standardised features, class-balanced, small C/gamma grid
  * validated leave-blocks-out (GroupKFold over session+block), never random windows,
    because neighbouring windows overlap and a random split would flatter the score
  * live output smoothed (EMA) with hysteresis and dwell so the state does not flicker
  * the band's own attention score is also evaluated alone, as the bar the SVM has to beat
"""
import collections
import csv
import glob
import json
import math
import os
import re
import sys
import time
from datetime import datetime

import numpy as np

from .stream import FS, BANDS
from .features import features
from .profile import current_user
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
ROW_FIELDS = ["t", "session", "block", "label", "sec_in_block", "warmup", "artifact",
              "signal", "p2p", "clench", "blink"] + MODEL_FEATURES


def slug(name):
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", (name or "user").strip()) or "user"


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
    return [r for r in rows if r.get("label") in LABELS and not r.get("artifact") and not r.get("warmup")]


def load_meta(user):
    try:
        with open(meta_path(user), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------- training
def train(user):
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC
    import joblib

    rows = load_rows(user)
    clean = clean_rows(rows)
    if not clean:
        raise ValueError(f"no training data for {user}: run xm20.py collect first")
    X = np.array([[r[k] for k in MODEL_FEATURES] for r in clean], dtype=float)
    y = np.array([LABELS.index(r["label"]) for r in clean])
    groups = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
    uniq = sorted(set(groups))
    if len(uniq) < 4 or len(set(y)) < 2:
        raise ValueError(f"need at least 2 focus and 2 relax blocks with clean data, have {len(uniq)} blocks")
    cv = GroupKFold(n_splits=min(len(uniq), 8))

    best = None
    for C in (0.5, 1, 2, 5, 10):
        for gamma in ("scale", 0.01, 0.03, 0.1):
            pipe = make_pipeline(StandardScaler(), SVC(C=C, gamma=gamma, class_weight="balanced"))
            pred = cross_val_predict(pipe, X, y, groups=groups, cv=cv)
            acc = float((pred == y).mean())
            if best is None or acc > best["acc"] + 1e-9:
                best = {"acc": acc, "C": C, "gamma": gamma, "pred": pred}
    pred = best["pred"]
    cm = [[int(((y == a) & (pred == b)).sum()) for b in (0, 1)] for a in (0, 1)]

    per_session = {}
    for s in sorted(set(r["session"] for r in clean)):
        idx = np.array([r["session"] == s for r in clean])
        per_session[s] = {"rows": int(idx.sum()), "acc": float((pred[idx] == y[idx]).mean())}

    # second opinion: train on the first half of every block, test on the second half. No block-to-block
    # drift in the way, so it is optimistic, but with only 4 blocks leave-blocks-out can read below chance.
    tr_idx, te_idx = [], []
    for g in uniq:
        idx = sorted((i for i in range(len(clean)) if groups[i] == g), key=lambda i: clean[i]["t"])
        h = len(idx) // 2
        tr_idx += idx[:h]
        te_idx += idx[h:]
    within = None
    if te_idx and len(set(y[tr_idx])) == 2:
        m2 = make_pipeline(StandardScaler(), SVC(C=best["C"], gamma=best["gamma"], class_weight="balanced")).fit(X[tr_idx], y[tr_idx])
        within = float((m2.predict(X[te_idx]) == y[te_idx]).mean())

    # the bar to beat: the band's own attention score with the best fixed threshold (in-sample, so optimistic)
    att = X[:, MODEL_FEATURES.index("attention")]
    att_acc = max(float(((att >= thr).astype(int) == y).mean()) for thr in range(10, 95, 5))

    # which features separate the classes (Cohen's d, + means higher when focused)
    d = {}
    for i, k in enumerate(MODEL_FEATURES):
        a, b = X[y == 1, i], X[y == 0, i]
        sd = math.sqrt((a.var() + b.var()) / 2) or 1e-9
        d[k] = float((a.mean() - b.mean()) / sd)
    top = sorted(d.items(), key=lambda kv: -abs(kv[1]))[:8]

    # final model with calibrated probabilities (SVC(probability=True) is deprecated in sklearn 1.9)
    svc = SVC(C=best["C"], gamma=best["gamma"], class_weight="balanced")
    try:
        from sklearn.calibration import CalibratedClassifierCV
        folds = int(max(2, min(5, (y == 0).sum(), (y == 1).sum())))
        final = make_pipeline(StandardScaler(), CalibratedClassifierCV(svc, cv=folds, ensemble=False))
        final.fit(X, y)
    except Exception:  # noqa: BLE001  very small data sets: fall back to Platt scaling inside SVC
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            final = make_pipeline(StandardScaler(), SVC(C=best["C"], gamma=best["gamma"], class_weight="balanced", probability=True))
            final.fit(X, y)
    meta = {
        "user": slug(user), "trained": datetime.now().isoformat(timespec="seconds"),
        "n_sessions": len(per_session), "n_blocks": len(uniq), "n_rows": len(rows), "n_clean": len(clean),
        "n_focus": int((y == 1).sum()), "n_relax": int((y == 0).sum()),
        "cv_accuracy": best["acc"], "cv_confusion": cm, "per_session": per_session,
        "within_split_accuracy": within, "attention_only_accuracy": att_acc,
        "usable": model_usable({"cv_accuracy": best["acc"], "within_split_accuracy": within, "attention_only_accuracy": att_acc}),
        "C": best["C"], "gamma": best["gamma"],
        "top_features": top, "features": MODEL_FEATURES,
    }
    os.makedirs(MODEL_DIR, exist_ok=True)
    joblib.dump({"pipeline": final, "features": MODEL_FEATURES, "meta": meta}, model_path(user))
    with open(meta_path(user), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return meta


def model_usable(meta):
    """Apps use the SVM only when it is clearly better than guessing and than the band's attention score."""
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
    lines = [
        f"Focus model for {meta['user']}   trained {meta['trained'][:16].replace('T', ' ')}",
        f"  data   : {meta['n_sessions']} session(s), {meta['n_blocks']} blocks, {meta['n_rows']} rows, "
        f"{meta['n_clean']} clean ({meta['n_focus']} focus / {meta['n_relax']} relax)",
        f"  SVM    : leave-blocks-out accuracy {meta['cv_accuracy']*100:.1f}%   (C={meta['C']}, gamma={meta['gamma']})"
        + ("   <- harsh with only 4 blocks, can read below 50%" if meta["n_blocks"] <= 4 else ""),
        f"           within-block split (optimistic): {within*100:.1f}%" if within is not None else "           within-block split: n/a",
        f"  bar    : band attention score alone, best threshold: {meta['attention_only_accuracy']*100:.1f}%",
        f"  apps   : {'will USE this model' if meta.get('usable') else 'will NOT use this model yet (attention score instead)'}",
        f"  confusion (rows = truth)      predicted relax   predicted focus",
        f"      actual relax              {cm[0][0]:>13}   {cm[0][1]:>15}",
        f"      actual focus              {cm[1][0]:>13}   {cm[1][1]:>15}",
    ]
    for s, v in meta["per_session"].items():
        lines.append(f"  session {s}: {v['acc']*100:.0f}% over {v['rows']} rows")
    feats = ", ".join(f"{k} ({'+' if v > 0 else ''}{v:.1f})" for k, v in meta["top_features"][:6])
    lines.append(f"  most separating features (d, + = higher when focused): {feats}")
    lines.append(f"  verdict: {verdict(meta)}")
    return "\n".join(lines)


# ---------------------------------------------------------------- live classifier
class FocusClassifier:
    """Loads models/<user>_focus.joblib. Without a model it falls back to the band's attention score."""

    def __init__(self, user=None, on_th=0.6, off_th=0.4, on_dwell=2, off_dwell=3, ema=0.35):
        self.user = slug(user or current_user() or "user")
        self.model, self.features, self.meta = None, MODEL_FEATURES, {}
        self.fallback = True
        self.reason = ""                      # why the model is not being used, if it exists but is weak
        try:
            import joblib
            bundle = joblib.load(model_path(self.user))
            self.model, self.features, self.meta = bundle["pipeline"], bundle["features"], bundle["meta"]
            self._focus_col = list(self.model.classes_).index(1)
            self.fallback = False
        except Exception:
            pass
        if self.model is not None and not model_usable(self.meta):
            self.reason = (f"focus SVM too weak ({(self.meta.get('cv_accuracy') or 0)*100:.0f}% vs attention "
                           f"{(self.meta.get('attention_only_accuracy') or 0)*100:.0f}%): using the attention score, collect again")
            self.model = None
            self.fallback = True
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
    def score(self):
        return int(round(100 * self.p)) if self.p is not None else 0

    def predict_raw(self, row):
        if self.model is None:
            return float(row.get("attention", 0)) / 100.0
        x = np.array([[row[k] for k in self.features]], dtype=float)
        return float(self.model.predict_proba(x)[0][self._focus_col])

    def update(self, row):
        if row is None:
            return self.p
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
        users = sorted(os.path.basename(p) for p in glob.glob(os.path.join(DATA_DIR, "*")) if os.path.isdir(p))
        for u in users:
            meta = load_meta(u)
            acc = f"model cv {meta['cv_accuracy']*100:.0f}% ({meta['trained'][:10]})" if meta else "no model"
            print(f"{u:20} {len(list_sessions(u))} session(s)   {acc}")
        if not users:
            print("no focus data yet: run xm20.py collect")
    elif cmd == "train":
        if not user:
            sys.exit("no current user: pass a name, e.g.  python xm20.py train alice")
        print(format_report(train(user)))
    else:
        meta = load_meta(user) if user else None
        print(format_report(meta) if meta else f"no model for {user!r}: run xm20.py collect, or  train <user>")


if __name__ == "__main__":
    cli()
