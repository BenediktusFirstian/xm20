"""
experiments/short_calibration.py - does a 2 minute calibration work as well as the full model?

    python experiments/short_calibration.py [user] [--blocks 4]

For every session of the user, in turn as the calibration session:
  short : train on its first N blocks only (default 4 = 2 focus + 2 relax = 2 minutes)
  whole : train on that whole session
and score each on every OTHER session. Beside that, the report's own number for each test session:
  full  : trained on all the other sessions (leave-one-session-out, what `tools.py train` reports)

Two ways to re-centre the test session (see focus_model, session re-centring):
  offline : z-scored against the whole test session's mean and sd, as `tools.py train` scores it
  live    : replayed second by second through SessionCentring, starting from the calibration data's mean and
            sd, as the focus app would run it. This is the honest "out of the gate" number: the app does not
            know the session's mean in advance.
Nothing is saved; the user's model is not touched.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import focus_model as fm          # noqa: E402
from xm20.profile import current_user       # noqa: E402

FEATS = fm.MODEL_FEATURES


def matrix(rows):
    return np.array([[r[k] for k in FEATS] for r in rows], dtype=float)


def labels(rows):
    return np.array([fm.CLASS[r["label"]] for r in rows])


def fit(train_rows):
    """SVM on rows z-scored per session (as training does); returns (model, centring prior mean, prior sd)."""
    X_raw = matrix(train_rows)
    sess = np.array([r["session"] for r in train_rows])
    model = fm.make_pipeline_svm().fit(fm.centre_by_session(X_raw, sess), labels(train_rows))
    stats = [fm.session_stats(X_raw[sess == s]) for s in sorted(set(sess.tolist()))]
    return model, np.mean([m for m, _ in stats], axis=0), np.mean([s for _, s in stats], axis=0)


def score(model, prior_mean, prior_sd, all_rows):
    """(offline, live) balanced accuracy on one test session. all_rows: every row of it, in time order."""
    clean = fm.clean_rows(all_rows)
    y = labels(clean)
    X = matrix(clean)
    mu, sd = fm.session_stats(X)
    offline = model.predict((X - mu) / sd)
    c = fm.SessionCentring(prior_mean, prior_sd)
    live, keep = [], {id(r) for r in clean}
    for r in sorted(all_rows, key=lambda r: r["t"]):
        if r.get("artifact"):
            continue
        x = np.array([[r[k] for k in FEATS]], dtype=float)
        c.observe(x[0])                               # the live app observes first, then predicts
        if id(r) in keep:
            live.append(int(model.predict(c.transform(x))[0]))
    return fm.balanced_accuracy(y, offline), fm.balanced_accuracy(y, np.array(live))


def main(argv):
    n_blocks = 4
    if "--blocks" in argv:
        n_blocks = int(argv[argv.index("--blocks") + 1])
        del argv[argv.index("--blocks"):argv.index("--blocks") + 2]
    user = argv[0] if argv else current_user()
    rows = fm.load_rows(user)
    by_sess = {}
    for r in rows:
        by_sess.setdefault(r["session"], []).append(r)
    names = sorted(by_sess)
    if len(names) < 2:
        sys.exit(f"{user} has {len(names)} session(s); this test needs 2 or more")

    print(f"{user}: {len(names)} sessions. Balanced accuracy on each OTHER session, offline / live re-centring.")
    print(f"short = first {n_blocks} blocks ({n_blocks * 30 / 60:g} min) of the calibration session; "
          "whole = all of it\n")
    res = {"short": [], "whole": []}
    for cal in names:
        cal_clean = fm.clean_rows(by_sess[cal])
        first = sorted({int(r["block"]) for r in by_sess[cal]})[:n_blocks]
        short = [r for r in cal_clean if int(r["block"]) in first]
        if len({r["label"] for r in short}) < 2:
            print(f"  {cal}: its first {n_blocks} blocks lack one condition, skipped")
            continue
        models = {"short": fit(short), "whole": fit(cal_clean)}
        n_cal_blocks = len({int(r["block"]) for r in by_sess[cal]})
        print(f"  calibrate on {cal} ({n_cal_blocks} blocks, {len(short)} clean s in the first {n_blocks})")
        for test in names:
            if test == cal:
                continue
            line = f"      test {test}:"
            for kind, (m, pm, ps) in models.items():
                off, live = score(m, pm, ps, by_sess[test])
                res[kind].append((off, live))
                line += f"   {kind} {off * 100:4.0f}% / {live * 100:4.0f}%"
            print(line)

    # the full model, leave-one-session-out, scored the same two ways
    full = []
    for test in names:
        train_rows = [r for s in names if s != test for r in fm.clean_rows(by_sess[s])]
        full.append(score(*fit(train_rows), by_sess[test]))
    print("\n  full model (all other sessions), per test session:")
    for test, (off, live) in zip(names, full):
        print(f"      test {test}:   full {off * 100:4.0f}% / {live * 100:4.0f}%")

    print("\nmean over test sessions          offline    live")
    for kind, vals in (("short", res["short"]), ("whole", res["whole"]), ("full", full)):
        if vals:
            a = np.array(vals)
            print(f"  {kind:6} ({len(vals):2} pairs/sessions)     {a[:, 0].mean() * 100:5.1f}%   {a[:, 1].mean() * 100:5.1f}%")


if __name__ == "__main__":
    main(sys.argv[1:])
