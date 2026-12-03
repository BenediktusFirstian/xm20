"""
xm20/pretrained_runner.py - SingLEM and BrainFlow, run inside their own Python (see xm20/pretrained.py).

This file is started with the Python of the separate environment, never imported by the apps:

  <python> -I pretrained_runner.py --selftest --src <SingLEM files>
  <python> -I pretrained_runner.py --train --src <SingLEM files> --user ben     fit ben's SingLEM classifier
  <python> -I pretrained_runner.py --serve --src <SingLEM files> --user ben     live readings: see serve()

One reading is made from the last 8 seconds of signal, exactly as the band sent it (counts at 256 Hz):

  SingLEM    microvolts, 50 Hz notch, 0.5-50 Hz band-pass, 128 Hz, scaled by 0.01: what the model was trained on.
             Blinks and clenches (found by the app, sent as sample ranges) and samples beyond +-100 uV are cut
             out, and whole seconds ("tokens") are laid in the gaps between them. The model gives 16 numbers per
             token; a row is their mean and sd over the tokens, 32 numbers. The 16 numbers are a code for the 1 s
             waveform itself, so their plain mean is close to nothing; the sd keeps how large they are.
             The person's classifier is then the focus model's own recipe on those 32 numbers: z-scored per
             session (live: against a running average of this session), RBF SVM, probabilities calibrated on
             held-out blocks. Training windows stop at the start of their block, as the focus features do.
  BrainFlow  DataFilter.get_avg_band_powers on the same seconds (it needs about 4.7 s), then its shipped
             mindfulness classifier. Nothing is fitted.

The filter runs on each 8 s window by itself, in training as live, so the two see the same thing.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # -I leaves the project out

from xm20 import focus_model as fm                      # noqa: E402
from xm20.pretrained import WINDOW_S, bad_ranges, model_path      # noqa: E402
from xm20.stream import FS, XM20Stream                  # noqa: E402

UV_PER_COUNT = 1.8 / 4096 / 2000 * 1e6      # NeuroSky's conversion for TGAM boards (documentation/DEVICE.md)
SFS = 128                                   # SingLEM's sample rate; one token is one second
REJECT_UV = 100.0                           # SingLEM's own rule: samples beyond this are not EEG
REJECT_PAD = 13                             # samples at 128 Hz (0.1 s) cut on each side of a rejected one
KIND = "singlem downstream_included, clean tokens, mean + sd, window-wise filter v1"
MIN_TRAIN_S = 3                             # training rows start 3 s into a block (the warm-up is left out)


# ------------------------------------------------------------------------------------------------ the two models
class SingLEM:
    def __init__(self, src):
        import torch
        from scipy import signal
        sys.path.insert(0, src)
        from SingLEM.model import Config, EEGEncoder
        payload = torch.load(os.path.join(src, "SingLEM", "checkpoints", "singlem_downstream_included.pt"),
                             map_location="cpu", weights_only=True)
        cfg = Config()
        for k, v in payload["model_config"].items():
            setattr(cfg, k, v)
        cfg.mask_prob = 0.0
        self.torch = torch
        self.model = EEGEncoder(cfg)
        self.model.load_state_dict(payload["encoder_state_dict"])
        self.model.eval()
        self.scale = float(payload.get("input_scale") or 0.01)
        self.notch = signal.iirnotch(50.0, 30.0, fs=FS)
        self.band = signal.butter(4, [0.5, 50.0], btype="bandpass", fs=FS, output="sos")
        self.signal = signal

    def prepare(self, counts):
        """One window of the band's samples as microvolts at 128 Hz, filtered."""
        x = (np.asarray(counts, dtype=float) - np.median(counts)) * UV_PER_COUNT
        x = self.signal.filtfilt(*self.notch, x)
        x = self.signal.sosfiltfilt(self.band, x)
        return self.signal.resample_poly(x, 1, FS // SFS)

    def tokens(self, uv, cuts):
        """The window's blink-free whole seconds: a list of (n, 128) runs, each laid from the end of a gap
        between cuts backwards. cuts: [first, one past last] positions at 256 Hz."""
        bad = np.abs(uv) > REJECT_UV
        if bad.any():
            bad = np.convolve(bad.astype(float), np.ones(2 * REJECT_PAD + 1), mode="same") > 0
        for lo, hi in cuts:
            bad[max(lo // 2, 0):max((hi + 1) // 2, 0)] = True
        edges = np.flatnonzero(np.diff(np.concatenate([[True], bad, [True]]).astype(int)))
        runs = []
        for lo, hi in zip(edges[::2], edges[1::2]):
            n = (hi - lo) // SFS
            if n:
                runs.append(uv[hi - n * SFS:hi].reshape(n, SFS))
        if sum(len(r) for r in runs) < 2:                 # hardly a clean second: the window whole
            n = len(uv) // SFS
            runs = [uv[len(uv) - n * SFS:].reshape(n, SFS)] if n >= 2 else []
        return runs

    def embed(self, runs):
        """16 numbers for every token of every run, stacked: (tokens, 16)."""
        out = []
        with self.torch.no_grad():
            for r in runs:
                x = self.torch.from_numpy((r * self.scale).astype(np.float32))[None]
                out.append(self.model(x)[0][0].numpy())
        return np.concatenate(out)

    def features(self, counts, cuts):
        """The 32 numbers of one window, or None when it holds under two whole seconds."""
        runs = self.tokens(self.prepare(counts), cuts)
        if not runs:
            return None
        rep = self.embed(runs)
        return np.concatenate([rep.mean(axis=0), rep.std(axis=0)])


class BrainFlow:
    def __init__(self):
        from brainflow.data_filter import DataFilter
        from brainflow.ml_model import MLModel, BrainFlowMetrics, BrainFlowClassifiers, BrainFlowModelParams
        for off in (getattr(DataFilter, "disable_data_logger", None), getattr(MLModel, "disable_ml_logger", None)):
            if off:
                off()
        self.bands = DataFilter.get_avg_band_powers
        self.model = MLModel(BrainFlowModelParams(BrainFlowMetrics.MINDFULNESS.value,
                                                  BrainFlowClassifiers.DEFAULT_CLASSIFIER.value))
        self.model.prepare()

    def score(self, counts):
        """Its mindfulness score, 0..1, for one window, or None when the window is too short for its filter."""
        x = (np.asarray(counts, dtype=float) - np.median(counts)) * UV_PER_COUNT
        try:
            bands = self.bands(x[None, :], [0], FS, True)[0]
            return float(self.model.predict(np.ascontiguousarray(bands))[0])
        except Exception:  # noqa: BLE001 - BrainFlow raises its own error type for a short window
            return None


# ------------------------------------------------------------------------------------------------ training
def session_names(user):
    return sorted(os.path.splitext(os.path.basename(p))[0] for p in fm.list_sessions(user))


def training_rows(net, user):
    """(clean rows that got features, their 32 numbers) from every session of this person that has raw EEG."""
    rows = fm.load_rows(user)
    by_sess = {}
    for r in rows:
        by_sess.setdefault(r["session"], []).append(r)
    paths = {os.path.splitext(os.path.basename(p))[0]: p for p in fm.list_sessions(user)}
    kept, X = [], []
    for name in sorted(by_sess):
        raw = fm.raw_path(paths[name])
        if not os.path.exists(raw):
            continue
        d = np.load(raw)
        rt, rv = d["raw_t"], d["raw_v"]
        s = XM20Stream(sim=True)                          # never started: only its blink / clench detector
        keep = {id(r) for r in fm.clean_rows(by_sess[name])}
        i = 0
        for r in sorted(by_sess[name], key=lambda r: r["t"]):
            while i < len(rt) and rt[i] <= r["t"]:
                s._on_raw(float(rt[i]), int(rv[i]))
                i += 1
            if id(r) not in keep:
                continue
            t0 = r.get("block_t0")
            b = i - WINDOW_S * FS
            if isinstance(t0, float) and t0 > 0:
                b = max(b, int(np.searchsorted(rt, t0, "left")))
            b = max(b, 0)
            if i - b < MIN_TRAIN_S * FS - FS // 4:
                continue
            f = net.features(rv[b:i], bad_ranges(rt[b:i], s.bad_intervals(r["t"], WINDOW_S + 1)))
            if f is not None:
                kept.append(r)
                X.append(f)
    return kept, np.array(X)


def train(net, user):
    """Fit and save the person's classifier on SingLEM's numbers, scored as the focus model is: leave one
    session out, and the luck bar from shuffled block labels. Returns its report, or {"error": why not}."""
    import joblib
    from sklearn.model_selection import GroupKFold, cross_val_predict
    kept, X_raw = training_rows(net, user)
    if not kept:
        return {"error": f"no collect sessions with raw EEG for {user}: SingLEM needs them, like the focus model"}
    y = np.array([fm.CLASS[r["label"]] for r in kept])
    sessions = np.array([r["session"] for r in kept])
    blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in kept])
    if len(set(zip(blocks.tolist(), y.tolist()))) < 4 or len(set(y.tolist())) < 2:
        return {"error": f"too few clean focus and relax blocks for {user} to train SingLEM on"}
    X = fm.centre_by_session(X_raw, sessions)
    groups = sessions if len(set(sessions.tolist())) >= 2 else blocks
    splits = list(GroupKFold(n_splits=min(len(set(groups.tolist())), 8)).split(X, y, groups))
    try:
        pred = cross_val_predict(fm.make_pipeline_svm(), X, y, cv=splits)
    except ValueError:
        return {"error": f"a session of {user} lacks focus or relax blocks: SingLEM could not be tested"}
    acc = float((pred == y).mean())
    chance = fm.block_shuffle_chance(X, y, blocks, sessions, splits, budget_s=30)
    stats = [fm.session_stats(X_raw[sessions == s]) for s in sorted(set(sessions.tolist()))]
    meta = {
        "user": user, "trained": datetime.now().isoformat(timespec="seconds"), "kind": KIND,
        "sessions": session_names(user), "n_sessions": len(set(sessions.tolist())), "n_clean": len(kept),
        "validation": "leave-one-session-out" if groups is sessions else "leave-blocks-out (one session)",
        "cv_accuracy": acc, "chance_95": float(np.percentile(chance, 95)) if chance else None,
        "per_session": {s: float((pred[sessions == s] == y[sessions == s]).mean())
                        for s in sorted(set(sessions.tolist()))},
    }
    centring = {"mean": np.mean([m for m, _ in stats], axis=0).tolist(),
                "sd": np.mean([s for _, s in stats], axis=0).tolist()}
    os.makedirs(os.path.dirname(model_path(user)), exist_ok=True)
    joblib.dump({"pipeline": fm.calibrated_svm(X, y, blocks), "centring": centring, "meta": meta}, model_path(user))
    return meta


def load_classifier(net, user, say=lambda s: None):
    """(pipeline, live centring, column of the focus class, report) for this person, trained first when there
    is none or their sessions (or this file's recipe) changed since. (None, None, None, {"error": ...}) when
    there is nothing to train on."""
    import joblib
    bundle = None
    try:
        bundle = joblib.load(model_path(user))
        if bundle["meta"].get("kind") != KIND or bundle["meta"].get("sessions") != session_names(user):
            bundle = None
    except Exception:  # noqa: BLE001 - no file, or one written by another version
        bundle = None
    if bundle is None:
        if not session_names(user):
            return None, None, None, {"error": f"no collect sessions for {user}: SingLEM needs them, like the focus model"}
        say("training")
        meta = train(net, user)
        if "error" in meta:
            return None, None, None, meta
        bundle = joblib.load(model_path(user))
    c = bundle["centring"]
    pipe = bundle["pipeline"]
    return pipe, fm.SessionCentring(c["mean"], c["sd"]), list(pipe.classes_).index(1), bundle["meta"]


# ------------------------------------------------------------------------------------------------ commands
def serve(args):
    """Stay loaded and answer once a second.

    Prints STATUS loading, then STATUS training if the person's classifier has to be fitted first, then
    READY {"singlem": its report or {"error": why none}, "brainflow": {}}. Then for every line read from the
    standard input, {"id": 7, "t": 1794.2, "artifact": false, "raw": [the last 8 s, counts], "bad": [[first,
    one past last], ...]}, it prints RESULT {"id": 7, "t": ..., "artifact": ..., "singlem": 0..1 or null,
    "brainflow": 0..1 or null}, or RESULT {"id": 7, "error": "..."}. It ends when the input closes."""
    print("STATUS loading", flush=True)
    net, bf = SingLEM(args.src), BrainFlow()
    pipe, centring, col, meta = load_classifier(net, args.user, say=lambda s: print(f"STATUS {s}", flush=True))
    print("READY " + json.dumps({"singlem": meta, "brainflow": {}}), flush=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        out = {}
        try:
            req = json.loads(line)
            out.update(id=req.get("id"), t=req.get("t"), artifact=bool(req.get("artifact")), singlem=None)
            raw = np.asarray(req["raw"], dtype=float)
            if pipe is not None:
                f = net.features(raw, req.get("bad") or [])
                if f is not None:
                    if not out["artifact"]:                 # as FocusClassifier: learn the session first, then read
                        centring.observe(f)
                    out["singlem"] = round(float(pipe.predict_proba(centring.transform(f[None]))[0][col]), 4)
            p = bf.score(raw)
            out["brainflow"] = None if p is None else round(p, 4)
        except Exception as e:  # noqa: BLE001 - one bad request must not end the live readings
            out["error"] = f"{type(e).__name__}: {e}"
        print("RESULT " + json.dumps(out), flush=True)


def selftest(args):
    from importlib.metadata import version
    import torch
    net, bf = SingLEM(args.src), BrainFlow()
    noise = np.random.default_rng(0).standard_normal(WINDOW_S * FS) * 40
    net.features(noise, [])
    t = time.time()
    f = net.features(noise, [[300, 420]])
    ms = (time.time() - t) * 1000
    assert f is not None and f.shape == (32,) and np.isfinite(f).all()
    print("RESULT " + json.dumps({
        "python": sys.version.split()[0], "torch": torch.__version__,
        "brainflow": version("brainflow"),
        "parameters": int(sum(p.numel() for p in net.model.parameters())), "singlem_ms": ms,
        "brainflow_noise": bf.score(noise)}))


def main():
    p = argparse.ArgumentParser(description="SingLEM and BrainFlow readings (see the top of this file).")
    p.add_argument("--src", required=True, help="the folder holding SingLEM/model.py and its checkpoint")
    p.add_argument("--user")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--train", action="store_true")
    p.add_argument("--serve", action="store_true")
    args = p.parse_args()
    if args.selftest:
        selftest(args)
    elif args.train and args.user:
        print("RESULT " + json.dumps(train(SingLEM(args.src), fm.slug(args.user))))
    elif args.serve and args.user:
        args.user = fm.slug(args.user)
        serve(args)
    else:
        p.error("give --selftest, or --train / --serve with --user")


if __name__ == "__main__":
    main()
