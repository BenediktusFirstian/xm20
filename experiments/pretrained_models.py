"""
experiments/pretrained_models.py - do ready-made models from elsewhere read focus from the band?

    "%LOCALAPPDATA%\\xm20\\pretrained\\venv\\Scripts\\python" experiments/pretrained_models.py [user]

Two models that were trained on other people's EEG, tried on the user's collect sessions (raw EEG + labels):

  SingLEM    a one-channel "foundation" model (github.com/ttlabtuat/SingLEM, MIT). It turns every second of
             signal into 16 learned numbers. It gives no reading by itself: its numbers replace our 9
             hand-made features, and the same SVM is trained on them.
  BrainFlow  its ready-made "mindfulness" score (focused vs relaxed), a fixed formula over 5 band powers
             (2-4, 4-8, 8-13, 13-30, 30-45 Hz), trained on a 4-channel BrainBit headband. Used as shipped,
             and its 5 band powers are also given to our SVM.

Everything is scored as `tools.py train` scores the user's model: features z-scored per session, RBF SVM,
leave-one-session-out, and the luck bar from shuffled block labels. All rows are the same for every method:
the clean rows whose block is old enough for BrainFlow's shortest window (MIN_S seconds).

Windows end at the row's time and never reach back past the start of its block (as extract_row's `since`).
SingLEM's numbers are used three ways: the last 5 seconds joined end to end (5 x 16 numbers, as its paper feeds
an SVM); "clean", with blinks and clenches cut out the way our features do (tokens are laid in the gaps between
them) and summed up as mean and sd over the tokens; and "as is", the same summary over the last seconds whole.

Result, 2026-12-03, Ben's 5 sessions (775 rows, luck bar about 60%):
  our 9 features 69.8%;  SingLEM 61-64% (clearly above luck, below ours);  ours + SingLEM 68.8% (no gain);
  BrainFlow's band powers in our SVM 58.7% (not above luck);  BrainFlow's shipped score 50% (it calls 95% of
  seconds focused).  SingLEM's numbers follow the signal's level and slope but not its theta / alpha / beta rhythm.

Setup (its own Python, kept apart from the toolkit's, in %LOCALAPPDATA%\\xm20\\pretrained):
  py -3.11 -m venv venv
  venv\\Scripts\\python -m pip install --use-feature=truststore --index-url https://download.pytorch.org/whl/cpu torch
  venv\\Scripts\\python -m pip install --use-feature=truststore numpy scipy scikit-learn joblib brainflow
  singlem_src\\ : from github.com/ttlabtuat/SingLEM, in the same layout, SingLEM/model.py, SingLEM/__init__.py and
                 SingLEM/checkpoints/singlem_downstream_included.pt (13 MB; its sha256 is in checksums.json there)
Nothing is saved; the user's model is not touched.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import focus_model as fm                      # noqa: E402
from xm20.profile import current_user                   # noqa: E402
from xm20.stream import FS, XM20Stream                  # noqa: E402

PRETRAINED = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "xm20", "pretrained")
SINGLEM_SRC = os.path.join(PRETRAINED, "singlem_src")
SINGLEM_CKPT = os.path.join(SINGLEM_SRC, "SingLEM", "checkpoints", "singlem_downstream_included.pt")

UV_PER_COUNT = 1.8 / 4096 / 2000 * 1e6      # NeuroSky's conversion for TGAM boards (documentation/DEVICE.md)
WINDOW_S = 8                                # as the slow window of our own features
MIN_S = 5                                   # BrainFlow's filter needs about 4.7 s; rows younger than this are left out
SFS = 128                                   # SingLEM's sample rate; one token is 1 s
REJECT_UV = 100.0                           # SingLEM's own rule: samples beyond this are not EEG
MARGIN_S = 0.1                              # widening of every cut (sample times arrive in ~0.1 s packets)


# ---------------------------------------------------------------- SingLEM
def load_singlem():
    import torch
    sys.path.insert(0, SINGLEM_SRC)
    from SingLEM.model import Config, EEGEncoder
    payload = torch.load(SINGLEM_CKPT, map_location="cpu", weights_only=True)
    cfg = Config()
    for k, v in payload["model_config"].items():
        setattr(cfg, k, v)
    cfg.mask_prob = 0.0
    model = EEGEncoder(cfg)
    model.load_state_dict(payload["encoder_state_dict"])
    model.eval()
    info = {k: payload.get(k) for k in ("input_scale", "input_unit", "sample_rate_hz", "token_samples")}
    return model, info


def singlem_signal(raw_v, scale):
    """The session's samples as SingLEM was trained to see them: microvolts, 50 Hz notch, 0.5-50 Hz zero-phase
    FIR band-pass, 128 Hz. Returns (model input, the same in microvolts for the +-100 uV rule)."""
    from scipy import signal
    x = (np.asarray(raw_v, dtype=float) - np.median(raw_v)) * UV_PER_COUNT
    b, a = signal.iirnotch(50.0, 30.0, fs=FS)
    x = signal.filtfilt(b, a, x)
    taps = signal.firwin(int(3.3 * FS / 0.5) | 1, [0.5, 50.0], pass_zero=False, fs=FS)
    x = np.convolve(np.pad(x, len(taps) // 2, mode="reflect"), taps, mode="valid")
    uv = signal.resample_poly(x, 1, FS // SFS)
    return uv * scale, uv


def embed(model, seqs):
    """Token representations of many (n_tokens, 128) sequences, batched by length. Returns a list of
    (n_tokens, 16) arrays in the same order."""
    import torch
    out = [None] * len(seqs)
    by_len = {}
    for i, s in enumerate(seqs):
        by_len.setdefault(len(s), []).append(i)
    with torch.no_grad():
        for n, idx in by_len.items():
            for k in range(0, len(idx), 256):
                part = idx[k:k + 256]
                x = torch.from_numpy(np.stack([seqs[i] for i in part]).astype(np.float32))
                rep = model(x)[0].numpy()
                for i, r in zip(part, rep):
                    out[i] = r
    return out


def clean_runs(bad):
    """(start, end) of every run of False in a boolean mask."""
    edges = np.flatnonzero(np.diff(np.concatenate([[True], bad, [True]]).astype(int)))
    return list(zip(edges[::2], edges[1::2]))


# ---------------------------------------------------------------- one session
def session_features(model, scale, raw_file, rows):
    """For every clean, old-enough row of one session: SingLEM's 16 numbers (clean and as-is), BrainFlow's 5
    band powers and its two scores. Returns (kept rows, dict of arrays, number of rows with no clean token)."""
    from brainflow.data_filter import DataFilter
    d = np.load(raw_file)
    rt, rv = d["raw_t"], d["raw_v"]
    x128, uv128 = singlem_signal(rv, scale)
    over = np.abs(uv128) > REJECT_UV
    pad = int(MARGIN_S * SFS)
    if over.any():                                           # widen each rejected sample a little
        over = np.convolve(over.astype(float), np.ones(2 * pad + 1), mode="same") > 0
    uv256 = (rv.astype(float) - np.median(rv)) * UV_PER_COUNT

    s = XM20Stream(sim=True)                                  # never started: only its blink / clench detector
    keep = {id(r) for r in fm.clean_rows(rows)}
    i = 0
    kept, clean_seqs, clean_owner, asis_seqs, bands, no_clean = [], [], [], [], [], 0
    for r in sorted(rows, key=lambda r: r["t"]):
        while i < len(rt) and rt[i] <= r["t"]:
            s._on_raw(float(rt[i]), int(rv[i]))
            i += 1
        t0 = r.get("block_t0")
        if id(r) not in keep or not isinstance(t0, float) or r["t"] - t0 < MIN_S:
            continue
        e256 = i
        b256 = max(e256 - WINDOW_S * FS, int(np.searchsorted(rt, t0, "left")))
        if e256 - b256 < MIN_S * FS - FS // 4:
            continue
        try:
            bp = DataFilter.get_avg_band_powers(uv256[None, b256:e256], [0], FS, True)[0]
        except Exception:                                     # window too short for its filter
            continue
        e, b = e256 // 2, (b256 + 1) // 2
        bad = over[b:e].copy()
        for a_t, b_t in s.bad_intervals(r["t"], WINDOW_S + 1):
            lo = int(np.searchsorted(rt, a_t - MARGIN_S, "left")) // 2 - b
            hi = int(np.searchsorted(rt, b_t + MARGIN_S, "right")) // 2 - b
            bad[max(lo, 0):max(hi, 0)] = True
        n_before = len(clean_seqs)
        for lo, hi in clean_runs(bad):                        # whole seconds laid from each gap's end backwards
            n = (hi - lo) // SFS
            if n:
                clean_seqs.append(x128[b + hi - n * SFS:b + hi].reshape(n, SFS))
                clean_owner.append(len(kept))
        n_all = (e - b) // SFS
        asis_seqs.append(x128[e - n_all * SFS:e].reshape(n_all, SFS))
        if len(clean_seqs) == n_before:                       # no blink-free second at all: use the window whole
            no_clean += 1
            clean_seqs.append(asis_seqs[-1])
            clean_owner.append(len(kept))
        bands.append(bp)
        kept.append(r)

    asis = embed(model, asis_seqs)                           # per row: (tokens, 16), newest last
    reps, owner = embed(model, clean_seqs), np.array(clean_owner)
    clean = [np.concatenate([reps[j] for j in np.flatnonzero(owner == k)]) for k in range(len(kept))]
    clean = [c if len(c) >= 2 else a for c, a in zip(clean, asis)]      # sd needs two tokens
    return kept, {"singlem_last": np.array([a[-MIN_S:].reshape(-1) for a in asis]),
                  "singlem_clean": np.array([pool(c) for c in clean]),
                  "singlem_asis": np.array([pool(a) for a in asis]), "bf_bands": np.array(bands)}, no_clean


def pool(tokens):
    """Mean and sd over a row's tokens, 32 numbers. SingLEM's 16 numbers are a code for the 1 s waveform itself
    (its training rebuilds the samples from them with one linear layer), so they swing with the waveform's
    phase and their plain mean over tokens is close to nothing; the sd keeps how large they are."""
    return np.concatenate([tokens.mean(axis=0), tokens.std(axis=0)])


def brainflow_scores(bands):
    """BrainFlow's shipped mindfulness and restfulness scores (0..1) for every row of band powers."""
    from brainflow.ml_model import MLModel, BrainFlowMetrics, BrainFlowClassifiers, BrainFlowModelParams
    out = {}
    for name, metric in (("mindfulness", BrainFlowMetrics.MINDFULNESS), ("restfulness", BrainFlowMetrics.RESTFULNESS)):
        m = MLModel(BrainFlowModelParams(metric.value, BrainFlowClassifiers.DEFAULT_CLASSIFIER.value))
        m.prepare()
        out[name] = np.array([float(m.predict(np.ascontiguousarray(b))[0]) for b in bands])
        m.release()
    return out


# ---------------------------------------------------------------- scoring
def svm_test(X_raw, y, sessions, blocks, luck=True):
    """Leave-one-session-out as tools.py train: (accuracy, balanced accuracy, per-session accuracy, luck 95%, p)."""
    from sklearn.model_selection import GroupKFold, cross_val_predict
    X = fm.centre_by_session(X_raw, sessions)
    splits = list(GroupKFold(n_splits=len(set(sessions.tolist()))).split(X, y, sessions))
    pred = cross_val_predict(fm.make_pipeline_svm(), X, y, cv=splits)
    acc = float((pred == y).mean())
    per = {s: float((pred[sessions == s] == y[sessions == s]).mean()) for s in sorted(set(sessions.tolist()))}
    chance = fm.block_shuffle_chance(X, y, blocks, sessions, splits, budget_s=60) if luck else []
    c95 = float(np.percentile(chance, 95)) if chance else float("nan")
    p = (1 + sum(c >= acc for c in chance)) / (1 + len(chance)) if chance else float("nan")
    return acc, fm.balanced_accuracy(y, pred), per, c95, p


def reproduces(X_raw, targets_raw, sessions):
    """R2 of a ridge regression from X to each column of targets, leave-one-session-out, both z-scored per
    session. A check that the model's numbers describe the signal at all."""
    from sklearn.linear_model import RidgeCV
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    X, T = fm.centre_by_session(X_raw, sessions), fm.centre_by_session(targets_raw, sessions)
    splits = list(GroupKFold(n_splits=len(set(sessions.tolist()))).split(X, T[:, 0], sessions))
    out = []
    for i in range(T.shape[1]):
        p = cross_val_predict(make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 12))), X, T[:, i],
                              cv=splits)
        out.append(1 - ((T[:, i] - p) ** 2).sum() / ((T[:, i] - T[:, i].mean()) ** 2).sum())
    return out


def auc(score, y):
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, score))


def main(argv):
    user = argv[0] if argv else current_user()
    rows = fm.load_rows(user)
    by_sess = {}
    for r in rows:
        by_sess.setdefault(r["session"], []).append(r)
    paths = {os.path.splitext(os.path.basename(p))[0]: p for p in fm.list_sessions(user)}

    model, info = load_singlem()
    print(f"SingLEM checkpoint expects: {info}")
    scale = float(info.get("input_scale") or 0.01)

    kept, feats, no_clean = [], {}, 0
    for name in sorted(by_sess):
        raw = fm.raw_path(paths[name])
        if not os.path.exists(raw):
            print(f"  {name}: no raw EEG saved, skipped")
            continue
        k, f, nc = session_features(model, scale, raw, by_sess[name])
        kept += k
        no_clean += nc
        for key, val in f.items():
            feats.setdefault(key, []).append(val)
        print(f"  {name}: {len(k)} rows used of {len(fm.clean_rows(by_sess[name]))} clean")
    feats = {k: np.vstack(v) for k, v in feats.items()}
    y = np.array([fm.CLASS[r["label"]] for r in kept])
    sessions = np.array([r["session"] for r in kept])
    blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in kept])
    ours = np.array([[r[k] for k in fm.MODEL_FEATURES] for r in kept], dtype=float)
    print(f"\n{user}: {len(kept)} rows ({int(y.sum())} focus, {int((1 - y).sum())} relax) in "
          f"{len(set(sessions.tolist()))} sessions; {no_clean} rows had no blink-free second for SingLEM\n")

    tests = [("our 9 features (the current model)", ours),
             (f"SingLEM, last {MIN_S} s joined (as its paper)", feats["singlem_last"]),
             ("SingLEM clean, mean + sd", feats["singlem_clean"]),
             ("SingLEM as is, mean + sd", feats["singlem_asis"]),
             ("our 9 + SingLEM clean", np.hstack([ours, feats["singlem_clean"]])),
             ("BrainFlow's 5 band powers", np.log10(feats["bf_bands"] + 1e-12))]
    print("Plumbing check, no labels used: how much of our own features SingLEM's numbers reproduce on a session")
    print("they were not fitted on (R2, 1 = all, 0 = nothing):")
    for key in ("singlem_last", "singlem_clean", "singlem_asis"):
        r2 = reproduces(feats[key], ours, sessions)
        print(f"  {key:14} " + "  ".join(f"{k} {v:.2f}" for k, v in zip(fm.MODEL_FEATURES, r2)))
    print()
    names = sorted(set(sessions.tolist()))
    print("Same SVM, leave-one-session-out            accuracy  balanced   luck 95%      p    per session")
    for label, X in tests:
        acc, bal, per, c95, p = svm_test(X, y, sessions, blocks)
        print(f"  {label:38} {acc * 100:7.1f}%  {bal * 100:7.1f}%  {c95 * 100:7.1f}%  {p:6.3f}   "
              + " ".join(f"{per[s] * 100:3.0f}" for s in names))

    sc = brainflow_scores(feats["bf_bands"])
    print("\nBrainFlow's ready-made scores, no training on the band")
    for name, focus_is_high in (("mindfulness", True), ("restfulness", False)):
        v = sc[name]
        said_focus = (v > 0.5) if focus_is_high else (v <= 0.5)
        rel = np.zeros(len(v), dtype=bool)                    # relative use: above this session's own median
        for s in names:
            m = sessions == s
            rel[m] = (v[m] > np.median(v[m])) if focus_is_high else (v[m] < np.median(v[m]))
        aucs = [auc(v[sessions == s] if focus_is_high else -v[sessions == s], y[sessions == s]) for s in names]
        print(f"  {name:12} at 0.5: {fm.balanced_accuracy(y, said_focus.astype(int)) * 100:5.1f}% balanced "
              f"({said_focus.mean() * 100:3.0f}% of seconds called focus);  against the session's median: "
              f"{fm.balanced_accuracy(y, rel.astype(int)) * 100:5.1f}%;  AUC per session "
              + " ".join(f"{a:.2f}" for a in aucs)
              + f";  score 5 / 50 / 95%: {np.percentile(v, 5):.3f} {np.percentile(v, 50):.3f} {np.percentile(v, 95):.3f}")

    att = np.array([r.get("attention", 0) for r in kept], dtype=float)
    aucs = [auc(att[sessions == s], y[sessions == s]) for s in names]
    print("\nFor reference, the band's own attention score: AUC per session " + " ".join(f"{a:.2f}" for a in aucs))
    print("(AUC: 0.50 = no information, 1.00 = always higher when focused, below 0.50 = points the wrong way)")


if __name__ == "__main__":
    main(sys.argv[1:])
