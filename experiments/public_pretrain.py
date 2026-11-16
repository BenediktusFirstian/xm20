"""
experiments/public_pretrain.py - can a focus model trained on PUBLIC EEG stand in for a personal one?

Public data: EEGMAT (PhysioNet, Zyma 2019): 36 people, forehead channel Fp1, rest (_1) vs mental arithmetic (_2).
    Download the .edf files into data/public/eegmat/ first.
Each recording is replayed through the band's own code path (XM20Stream detector + focus_model.extract_row), so the
public features are computed exactly like the band's.

    python experiments/public_pretrain.py            # all tests
    python experiments/public_pretrain.py --rebuild  # recompute the cached public features

Tests
  1. general model on people it has not seen (leave-one-person-out inside EEGMAT)
  2. general model on the real band: trained on EEGMAT only, tested on each person's collect sessions
  3. personal model on a new session (leave-one-session-out), the number to beat
  4. short calibration: the first CAL_BLOCKS blocks of one session, alone vs added to the public data,
     tested on the other session
"""
import glob
import os
import sys

import numpy as np
from scipy.signal import resample_poly

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xm20 import focus_model as fm                      # noqa: E402
from xm20.stream import FS, XM20Stream                  # noqa: E402

PUBLIC_DIR = os.path.join(ROOT, "data", "public", "eegmat")
CACHE = os.path.join(ROOT, "data", "public", "eegmat_features.npz")
CHANNEL = "FP1"
# The band's samples are ADC counts. NeuroSky's TGAM scale is 0.22 uV a count (documentation/DEVICE.md, unverified for this
# band). Only the blink / clench detector's fixed floors care: every model feature is a log or a ratio, and the
# per-session z-score removes a constant factor.
COUNTS_PER_UV = 1.0 / 0.2197
WARMUP_S = 8                    # the slow window needs 8 s before its features mean anything
BLOCK_S = 30                    # the public recordings are cut into blocks this long, like collect's
REST_TAIL_S = 60                # use the last minute of the 3 min rest, to match the 1 min of arithmetic
CAL_BLOCKS = 4                  # "short calibration": this many 30 s blocks (2 focus + 2 relax = 2 minutes)
F = fm.MODEL_FEATURES


# ---------------------------------------------------------------- public data -> feature rows
def read_edf_channel(path, want):
    """(samples in physical units, sampling rate) of the first channel whose label contains `want`."""
    with open(path, "rb") as fh:
        head = fh.read(256)
        n_rec, rec_s, ns = int(head[236:244]), float(head[244:252]), int(head[252:256])
        sig = fh.read(ns * 256)

        def field(offset, width):
            return [sig[offset * ns + i * width: offset * ns + (i + 1) * width].decode("ascii", "replace").strip()
                    for i in range(ns)]
        labels = field(0, 16)
        pmin, pmax = [float(x) for x in field(104, 8)], [float(x) for x in field(112, 8)]
        dmin, dmax = [float(x) for x in field(120, 8)], [float(x) for x in field(128, 8)]
        n_samp = [int(x) for x in field(216, 8)]
        data = np.frombuffer(fh.read(), dtype="<i2")
    k = next(i for i, name in enumerate(labels) if want in name.upper())
    per_rec = sum(n_samp)
    data = data[: n_rec * per_rec].reshape(n_rec, per_rec)
    start = sum(n_samp[:k])
    x = data[:, start:start + n_samp[k]].ravel().astype(float)
    x = (x - dmin[k]) * (pmax[k] - pmin[k]) / (dmax[k] - dmin[k]) + pmin[k]
    return x, n_samp[k] / rec_s


def replay(v, t0=1000.0):
    """Feature rows, one a second, from a 256 Hz signal in band counts: the same path as rows_from_raw."""
    s = XM20Stream(sim=True)                           # never started: only its buffers and detector are used
    s._on_esense(t0, {"poorSignal": 0, "attention": 0, "meditation": 0})
    rows = []
    for i, x in enumerate(v):
        t = t0 + i / FS
        s._on_raw(t, int(round(x)))
        if (i + 1) % FS == 0:
            r = fm.extract_row(s, t)
            if r is not None:
                r["sec"] = (i + 1) // FS
                rows.append(r)
    return rows


def build_public():
    files = sorted(glob.glob(os.path.join(PUBLIC_DIR, "Subject*_1.edf")))
    if not files:
        sys.exit(f"no EEGMAT recordings in {PUBLIC_DIR}")
    X, y, person, block, art = [], [], [], [], []
    for f1 in files:
        name = os.path.basename(f1)[:-6]
        for label, path in ((0, f1), (1, f1[:-5] + "2.edf")):
            uv, fs = read_edf_channel(path, CHANNEL)
            v = resample_poly(uv, FS, int(round(fs))) * COUNTS_PER_UV
            if label == 0:
                v = v[-(REST_TAIL_S + WARMUP_S) * FS:]
            for r in replay(v):
                if r["sec"] <= WARMUP_S:
                    continue
                X.append([r[k] for k in F])
                y.append(label)
                person.append(name)
                block.append(f"{name}#{label}{(r['sec'] - WARMUP_S - 1) // BLOCK_S}")
                art.append(r["artifact"])
        print(f"  {name}: {sum(1 for p in person if p == name)} rows", flush=True)
    np.savez(CACHE, X=np.array(X), y=np.array(y), person=np.array(person), block=np.array(block),
             art=np.array(art), fv=fm.FEATURE_VERSION)
    return load_public()


def load_public():
    d = np.load(CACHE)
    if int(d["fv"]) != fm.FEATURE_VERSION:
        return build_public()
    keep = d["art"] == 0
    return d["X"][keep], d["y"][keep], d["person"][keep], d["block"][keep], float(1 - keep.mean())


# ---------------------------------------------------------------- band data
def load_band():
    """{person: (X, y, session, block)} of every person's clean collect rows."""
    out = {}
    for p in fm.people():
        rows = fm.clean_rows(fm.load_rows(p))
        if not rows:
            continue
        out[p] = (np.array([[r[k] for k in F] for r in rows], dtype=float),
                  np.array([fm.CLASS[r["label"]] for r in rows]),
                  np.array([r["session"] for r in rows]),
                  np.array([f"{r['session']}#{int(r['block'])}" for r in rows]),
                  np.array([r["t"] for r in rows], dtype=float))
    return out


# ---------------------------------------------------------------- scoring
def scores(y, pred):
    acc = float((pred == y).mean())
    rec = [float((pred[y == c] == c).mean()) for c in (0, 1)]
    return acc, sum(rec) / 2, rec          # accuracy, balanced accuracy, (relax recall, focus recall)


def fmt(y, pred):
    acc, bal, (r0, r1) = scores(y, pred)
    return f"{acc * 100:5.1f}%  (balanced {bal * 100:4.1f}%; relax {r0 * 100:3.0f}%, focus {r1 * 100:3.0f}% right)"


def cohen_d(X, y):
    a, b = X[y == 1], X[y == 0]
    sd = np.sqrt((a.var(axis=0) + b.var(axis=0)) / 2) + 1e-9
    return (a.mean(axis=0) - b.mean(axis=0)) / sd


def live_centre(X_raw, order, prior_mean, prior_sd):
    """Z-score a session the way the live apps do: each second against the running statistics so far."""
    c = fm.SessionCentring(prior_mean, prior_sd)
    out = np.empty_like(X_raw)
    for i in np.argsort(order):
        c.observe(X_raw[i])
        out[i] = c.transform(X_raw[i:i + 1])[0]
    return out


def fit(X, y, weight=None):
    m = fm.make_pipeline_svm()
    m.fit(X, y, **({"svc__sample_weight": weight} if weight is not None else {}))
    return m


def main():
    from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
    if "--rebuild" in sys.argv or not os.path.exists(CACHE):
        print("computing the public features (a few minutes)...")
        Xp_raw, yp, person, pblock, lost = build_public()
    else:
        Xp_raw, yp, person, pblock, lost = load_public()
    Xp = fm.centre_by_session(Xp_raw, person)
    people = sorted(set(person.tolist()))
    print(f"\nPUBLIC  EEGMAT, channel {CHANNEL}: {len(people)} people, {len(yp)} clean seconds "
          f"({int((yp == 1).sum())} arithmetic / {int((yp == 0).sum())} rest), {lost * 100:.0f}% lost as artifact")

    band = load_band()
    for p, (Xb, yb, sess, _, _) in band.items():
        print(f"BAND    {p}: {len(set(sess.tolist()))} session(s), {len(yb)} clean seconds")

    def run(cols, title):
        idx = [F.index(c) for c in cols]
        print(f"\n===== {title} =====")
        # 1. general model, on public people it has not seen
        pred = cross_val_predict(fm.make_pipeline_svm(), Xp[:, idx], yp, cv=LeaveOneGroupOut(), groups=person)
        per = np.array([float((pred[person == q] == yp[person == q]).mean()) for q in people])
        print(f"1. general model on unseen PUBLIC people : {fmt(yp, pred)}")
        print(f"     per person: median {np.median(per) * 100:.0f}%, worst {per.min() * 100:.0f}%, "
              f"{int((per < 0.6).sum())} of {len(people)} under 60%")
        general = fit(Xp[:, idx], yp)
        stats = [fm.session_stats(Xp_raw[person == q]) for q in people]
        prior_mean, prior_sd = np.mean([m for m, _ in stats], axis=0), np.mean([s for _, s in stats], axis=0)

        for p, (Xb_raw, yb, sess, blk, tb) in band.items():
            Xb = fm.centre_by_session(Xb_raw, sess)
            ses = sorted(set(sess.tolist()))
            # 2. general model on the band
            print(f"2. general model on {p}'s band sessions   : {fmt(yb, general.predict(Xb[:, idx]))}")
            Xl = np.vstack([live_centre(Xb_raw[sess == s], tb[sess == s], prior_mean, prior_sd) for s in ses])
            yl = np.concatenate([yb[sess == s] for s in ses])
            print(f"     with live-style running re-centring : {fmt(yl, general.predict(Xl[:, idx]))}")
            if len(ses) < 2:
                continue
            # 3. personal model on a new session
            pred = cross_val_predict(fm.make_pipeline_svm(), Xb[:, idx], yb, cv=LeaveOneGroupOut(), groups=sess)
            print(f"3. {p}'s personal model, new session      : {fmt(yb, pred)}")
            # 4. short calibration from one session, tested on the others
            alone, both, truth = [], [], []
            for s in ses:
                first = sorted(set(blk[sess == s].tolist()), key=lambda b: int(b.split("#")[1]))[:CAL_BLOCKS]
                cal = np.isin(blk, first)
                test = sess != s
                if len(set(yb[cal].tolist())) < 2:
                    continue
                truth.append(yb[test])
                alone.append(fit(Xb[cal][:, idx], yb[cal]).predict(Xb[test][:, idx]))
                Xa, ya = np.vstack([Xp[:, idx], Xb[cal][:, idx]]), np.concatenate([yp, yb[cal]])
                w = np.concatenate([np.ones(len(yp)), np.full(int(cal.sum()), len(yp) / cal.sum())])   # half and half
                both.append(fit(Xa, ya, w).predict(Xb[test][:, idx]))
            if truth:
                t = np.concatenate(truth)
                print(f"4. {CAL_BLOCKS * 30 // 60} min calibration alone, other session : {fmt(t, np.concatenate(alone))}")
                print(f"   {CAL_BLOCKS * 30 // 60} min calibration + public data        : {fmt(t, np.concatenate(both))}")

    run(F, "all 9 features")
    run([c for c in F if c != "muscle"], "without the muscle feature")

    print("\n===== which way each feature moves when focused (Cohen's d, + = higher when focused) =====")
    dp = cohen_d(Xp, yp)
    cols = {"public": dp}
    for p, (Xb_raw, yb, sess, _, _) in band.items():
        cols[p] = cohen_d(fm.centre_by_session(Xb_raw, sess), yb)
    print("  " + "feature".ljust(12) + "".join(k.rjust(9) for k in cols))
    for i, k in enumerate(F):
        flag = "" if len(cols) < 2 or all(np.sign(v[i]) == np.sign(dp[i]) for v in cols.values()) else "   <- opposite"
        print("  " + k.ljust(12) + "".join(f"{v[i]:+9.2f}" for v in cols.values()) + flag)


if __name__ == "__main__":
    main()
