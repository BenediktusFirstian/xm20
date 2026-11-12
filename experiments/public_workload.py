"""
experiments/public_workload.py - the public_pretrain question again, on data from the band's own kind of sensor.

Public data: "Single-Channel EEG Dataset for Task-Based Mental Workload Analysis" (Mendeley Data, gy4sbnn389, CC BY 4.0):
    50 students, NeuroSky MindWave, Fp1, raw 512 Hz. Task 1 = eyes-closed rest, 2 = medium mental maths, 3 = harder maths.
    Download merged_eeg_datas_50_subjects.csv into data/public/mendeley_workload/ first.
Each recording is replayed through the band's own code path, exactly as public_pretrain does for EEGMAT.

    python experiments/public_workload.py            # all tests
    python experiments/public_workload.py --rebuild  # recompute the cached public features

What the file really holds (not what its description says): one row a second, but a row often has a few samples
fewer than 512 (dropped packets, joined here without filling), recordings run 8 to 585 s rather than 60 s, and a few
have every sample repeated. Recordings with repeated samples are skipped; the rest are cut to their first MAX_S.

Tests
  A. eyes-closed rest vs harder maths, on people the model has not seen
  B. medium vs harder maths, on people the model has not seen (no eyes-open / eyes-closed difference to lean on)
  C. model A on the real band: each person's collect sessions, relax vs focus
"""
import csv
import json
import os
import sys

import numpy as np
from scipy.signal import resample_poly

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import public_pretrain as pp                            # noqa: E402
from public_pretrain import F, FS, ROOT, fm             # noqa: E402

CSV = os.path.join(ROOT, "data", "public", "mendeley_workload", "merged_eeg_datas_50_subjects.csv")
CACHE = os.path.join(ROOT, "data", "public", "mendeley_workload_features.npz")
SRC_FS = 512                    # NeuroSky raw rate; the samples are already ADC counts, like the band's
MAX_S = 68                      # warm-up + 60 s: the few long recordings are cut to this
MAX_REPEAT = 0.3                # skip a recording when more than this share of samples equals the one before
MIN_CLEAN_S = 15                # a person counts in a test only with this many clean seconds in each class


def build_public():
    if not os.path.exists(CSV):
        sys.exit(f"no dataset at {CSV}")
    csv.field_size_limit(10 ** 8)
    runs = {}
    with open(CSV, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            runs.setdefault((r["student_id"], int(r["task_id"])), []).extend(json.loads(r["neuro_raw_eeg"]))
    X, task, person, art, skipped = [], [], [], [], 0
    for (who, t), x in sorted(runs.items()):
        x = np.asarray(x, dtype=float)
        if float((np.diff(x) == 0).mean()) > MAX_REPEAT:
            skipped += 1
            continue
        v = resample_poly(x[: MAX_S * SRC_FS], FS, SRC_FS)
        for r in pp.replay(v):
            if r["sec"] <= pp.WARMUP_S:
                continue
            X.append([r[k] for k in F])
            task.append(t)
            person.append(who)
            art.append(r["artifact"])
    print(f"  {len(runs)} recordings, {skipped} skipped for repeated samples, {len(X)} feature rows", flush=True)
    np.savez(CACHE, X=np.array(X), task=np.array(task), person=np.array(person), art=np.array(art),
             fv=fm.FEATURE_VERSION)
    return load_public()


def load_public():
    d = np.load(CACHE)
    if int(d["fv"]) != fm.FEATURE_VERSION:
        return build_public()
    keep = d["art"] == 0
    return d["X"][keep], d["task"][keep], d["person"][keep], float(1 - keep.mean())


def pair(X_raw, task, person, low, high):
    """Rows of the two tasks, for the people with enough clean seconds of both; y = 1 for `high`."""
    ok = [p for p in sorted(set(person.tolist()))
          if min(int(((person == p) & (task == t)).sum()) for t in (low, high)) >= MIN_CLEAN_S]
    m = np.isin(person, ok) & np.isin(task, (low, high))
    return X_raw[m], (task[m] == high).astype(int), person[m]


def unseen_people(X_raw, y, person, title):
    from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
    X = fm.centre_by_session(X_raw, person)
    people = sorted(set(person.tolist()))
    pred = cross_val_predict(fm.make_pipeline_svm(), X, y, cv=LeaveOneGroupOut(), groups=person)
    per = np.array([pp.scores(y[person == q], pred[person == q])[1] for q in people])
    print(f"{title}\n     {len(people)} people, {len(y)} clean seconds: {pp.fmt(y, pred)}")
    print(f"     per person (balanced): median {np.median(per) * 100:.0f}%, worst {per.min() * 100:.0f}%, "
          f"{int((per < 0.6).sum())} of {len(people)} under 60%")
    return X


def main():
    if "--rebuild" in sys.argv or not os.path.exists(CACHE):
        print("computing the public features (a few minutes)...")
        X_raw, task, person, lost = build_public()
    else:
        X_raw, task, person, lost = load_public()
    print(f"\nPUBLIC  Mendeley workload, NeuroSky Fp1: {len(set(person.tolist()))} people, {len(task)} clean seconds "
          f"(rest {int((task == 1).sum())} / medium {int((task == 2).sum())} / hard {int((task == 3).sum())}), "
          f"{lost * 100:.0f}% lost as artifact")
    band = pp.load_band()
    for p, (_, yb, sess, _, _) in band.items():
        print(f"BAND    {p}: {len(set(sess.tolist()))} session(s), {len(yb)} clean seconds")

    Xa_raw, ya, pa = pair(X_raw, task, person, 1, 3)
    Xb_raw, yb_, pb = pair(X_raw, task, person, 2, 3)
    print()
    Xa = unseen_people(Xa_raw, ya, pa, "A. eyes-closed rest vs harder maths, unseen people")
    Xb = unseen_people(Xb_raw, yb_, pb, "B. medium vs harder maths, unseen people")

    general = pp.fit(Xa, ya)
    stats = [fm.session_stats(Xa_raw[pa == q]) for q in sorted(set(pa.tolist()))]
    prior_mean, prior_sd = np.mean([m for m, _ in stats], axis=0), np.mean([s for _, s in stats], axis=0)
    cols = {"rest/hard": pp.cohen_d(Xa, ya), "med/hard": pp.cohen_d(Xb, yb_)}
    print("C. model A (rest vs harder maths) on the real band")
    for p, (Xr, y, sess, _, tb) in band.items():
        Xc = fm.centre_by_session(Xr, sess)
        ses = sorted(set(sess.tolist()))
        print(f"     {p}, whole-session centring        : {pp.fmt(y, general.predict(Xc))}")
        Xl = np.vstack([pp.live_centre(Xr[sess == s], tb[sess == s], prior_mean, prior_sd) for s in ses])
        yl = np.concatenate([y[sess == s] for s in ses])
        print(f"     {p}, live-style running centring   : {pp.fmt(yl, general.predict(Xl))}")
        if len(ses) > 1:
            from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
            pred = cross_val_predict(fm.make_pipeline_svm(), Xc, y, cv=LeaveOneGroupOut(), groups=sess)
            print(f"     {p}'s own model on a new session     : {pp.fmt(y, pred)}")
        cols[p] = pp.cohen_d(Xc, y)

    print("\n===== which way each feature moves (Cohen's d, + = higher in the harder / focused state) =====")
    print("  " + "feature".ljust(12) + "".join(k.rjust(11) for k in cols))
    ref = cols["rest/hard"]
    for i, k in enumerate(F):
        opp = [n for n, v in cols.items() if n in band and np.sign(v[i]) != np.sign(ref[i])]
        print("  " + k.ljust(12) + "".join(f"{v[i]:+11.2f}" for v in cols.values())
              + ("   <- band opposite to rest/hard" if opp else ""))


if __name__ == "__main__":
    main()
