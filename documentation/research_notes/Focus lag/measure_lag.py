"""Measure how far behind the live focus estimate runs, on Ben's recorded collect sessions.

For each session: train the SVM exactly as train() does, but on Ben's OTHER sessions (so the held-out session is
as new as a fresh day), then replay that session's raw EEG second by second through the live path (extract_row with
no block reset, FocusClassifier.update with fresh session re-centring, EMA, levels). Around every relax<->focus
switch, see how long the estimate takes to move. Reads data/ only; writes nothing there or to models/.

    python measure_lag.py <repo root> [out.json]

Runs in about 15 s.
"""
import csv
import json
import os
import sys

import numpy as np

ROOT = sys.argv[1]
OUT = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None   # before the chdir below
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from xm20 import focus_model as fm                                    # noqa: E402
from xm20.stream import XM20Stream                                   # noqa: E402

USER = "ben"
PRE_S, POST_S = 10, 30          # previous block's last 10 s of task = before; this block's 30 s = after


def session_rows(path):
    rows = fm._read_rows(path)
    if any(r.get("fv") != float(fm.FEATURE_VERSION) for r in rows):   # recompute in memory, never rewrite the CSV
        rows = fm.rows_from_raw(rows, fm.raw_path(path))
        for r in rows:
            r["session"] = os.path.splitext(os.path.basename(path))[0]
    return rows


def train_without(all_rows, held):
    clean = fm.clean_rows([r for r in all_rows if r["session"] != held])
    X_raw = np.array([[r[k] for k in fm.MODEL_FEATURES] for r in clean], dtype=float)
    sessions = np.array([r["session"] for r in clean])
    X = fm.centre_by_session(X_raw, sessions)
    y = np.array([fm.CLASS[r["label"]] for r in clean])
    blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
    model = fm.calibrated_svm(X, y, blocks)
    stats = [fm.session_stats(X_raw[sessions == s]) for s in sorted(set(sessions.tolist()))]
    return model, np.mean([m for m, _ in stats], axis=0), np.mean([s for _, s in stats], axis=0)


def live_classifier(model, mean, sd):
    clf = fm.FocusClassifier.__new__(fm.FocusClassifier)
    clf.user, clf.source, clf.reason, clf.meta = USER, "model", "", {}
    clf.model, clf.features = model, fm.MODEL_FEATURES
    clf.centring = fm.SessionCentring(mean, sd)
    clf._focus_col = list(model.classes_).index(1)
    clf._init_live(0.35)
    return clf


def replay(raw_file, clf):
    """Every second of the recording through the live path. Returns arrays t, p_raw, p, level index, artifact."""
    d = np.load(raw_file)
    s = XM20Stream(sim=True)
    rt, rv, et = d["raw_t"], d["raw_v"], d["es_t"]
    es = np.column_stack([d["es_signal"], d["es_attention"], d["es_meditation"]]) if len(et) else np.zeros((0, 3))
    i = j = 0
    out = []
    for t in np.arange(rt[0] + 1.0, rt[-1], 1.0):
        while i < len(rt) and rt[i] <= t:
            s._on_raw(float(rt[i]), int(rv[i]))
            i += 1
        while j < len(et) and et[j] <= t:
            s._on_esense(float(et[j]), {"poorSignal": int(es[j, 0]), "attention": int(es[j, 1]),
                                        "meditation": int(es[j, 2])})
            j += 1
        row = fm.extract_row(s, float(t))
        if row is None:
            continue
        clf.update(row)
        lvl = clf._lvl if (clf._lvl is not None and not clf.noisy) else -1
        out.append((t, clf.p_raw, clf.p if clf.p is not None else np.nan, lvl, row["artifact"]))
    a = np.array(out, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4]


def main():
    paths = fm.list_sessions(USER)
    per = {p: session_rows(p) for p in paths}
    all_rows = [r for rows in per.values() for r in rows]
    grid = np.arange(-PRE_S - 15, POST_S + 1)             # seconds from the new block's start
    curves = {"p_raw": [], "p": [], "focused": []}
    events = []
    gaps = []
    dirs = []
    for path, rows in per.items():
        held = os.path.splitext(os.path.basename(path))[0]
        model, mean, sd = train_without(all_rows, held)
        t, p_raw, p, lvl, art = replay(fm.raw_path(path), live_classifier(model, mean, sd))
        blocks = {}
        for r in rows:
            b = int(r["block"])
            blocks.setdefault(b, {"t0": r["block_t0"], "label": r["label"], "end": r["t"]})
            blocks[b]["end"] = max(blocks[b]["end"], r["t"])
        order = sorted(blocks)
        for prev, cur in zip(order, order[1:]):
            a, b = blocks[prev], blocks[cur]
            if a["label"] == b["label"] or b["label"] not in fm.CLASS:
                continue
            to_focus = fm.CLASS[b["label"]] == 1
            toward = (lambda x: x) if to_focus else (lambda x: 1 - x)
            rel = t - b["t0"]
            def on_grid(v):
                return np.interp(grid, rel, v, left=np.nan, right=np.nan)
            fz = np.where(lvl < 0, np.nan, (lvl >= 2).astype(float))
            q_raw, q, qf = toward(on_grid(p_raw)), toward(on_grid(p)), toward(on_grid(fz))
            curves["p_raw"].append(q_raw)
            curves["p"].append(q)
            curves["focused"].append(qf)
            dirs.append(b["label"])
            # per-switch: first second after the start from which the level sits on the new side for 5 s running
            gap = b["t0"] - a["end"]
            right = (qf == 1)
            first = None
            for k, g in enumerate(grid):
                if g >= 0 and k + 5 <= len(grid) and right[k:k + 5].all():
                    first = int(g)
                    break
            pre = (grid >= -gap - PRE_S) & (grid < -gap)
            old_side = bool(np.nanmean(qf[pre]) < 0.5) if np.isfinite(qf[pre]).any() else None
            events.append({"session": held, "to": b["label"], "gap_s": round(float(gap), 1), "level_settles_s": first,
                           "was_on_old_side": old_side})
            gaps.append(gap)
    res = {"n_switches": len(events), "grid": grid.tolist(), "events": events, "curves": {}}
    for k, cs in curves.items():
        m = np.nanmean(np.array(cs), axis=0)
        res["curves"][k] = [None if np.isnan(x) else round(float(x), 3) for x in m]
    # half-way point: from the old block's last PRE_S s of task to this block's last 10 s
    for k in curves:
        m = np.array([np.nan if x is None else x for x in res["curves"][k]])
        before = np.nanmean([np.nanmean(np.array(c)[(grid >= -g - PRE_S) & (grid < -g)]) for c, g in zip(curves[k], gaps)])
        after = np.nanmean(m[(grid >= POST_S - 10) & (grid <= POST_S)])
        half = before + 0.5 * (after - before)
        cross = next((int(g) for g, v in zip(grid, m) if g > -6 and v >= half), None)
        res[k] = {"before": round(float(before), 3), "after": round(float(after), 3), "half_at_s": cross}
        # per-switch spread: bootstrap the half-way time over switches
        rng = np.random.default_rng(0)
        arr = np.array(curves[k])
        boots = []
        for _ in range(500):
            pick = rng.integers(0, len(arr), len(arr))
            mm = np.nanmean(arr[pick], axis=0)
            bb = np.nanmean([np.nanmean(arr[i][(grid >= -gaps[i] - PRE_S) & (grid < -gaps[i])]) for i in pick])
            aa = np.nanmean(mm[(grid >= POST_S - 10)])
            hh = bb + 0.5 * (aa - bb)
            c = next((int(g) for g, v in zip(grid, mm) if g > -6 and v >= hh), None)
            if c is not None:
                boots.append(c)
        res[k]["half_ci"] = [int(np.percentile(boots, 10)), int(np.percentile(boots, 90))] if boots else None
    fair = [e for e in events if e["was_on_old_side"]]          # the level was on the old side before the switch
    res["level_fair"] = {"n": len(fair), "settled": [e["level_settles_s"] for e in fair if e["level_settles_s"] is not None]}
    settled = [e["level_settles_s"] for e in events if e["level_settles_s"] is not None]
    res["level_settles"] = {"settled": len(settled), "never": len(events) - len(settled),
                            "median_s": float(np.median(settled)) if settled else None,
                            "all": settled}
    res["by_direction"] = {}
    for dname in ("focus", "relax"):
        idx = [i for i, x in enumerate(dirs) if x == dname]
        res["by_direction"][dname] = {"n": len(idx)}
        for k in curves:
            arr = np.array(curves[k])[idx]
            m = np.nanmean(arr, axis=0)
            bb = np.nanmean([np.nanmean(arr[n][(grid >= -gaps[i] - PRE_S) & (grid < -gaps[i])]) for n, i in enumerate(idx)])
            aa = np.nanmean(m[(grid >= POST_S - 10)])
            hh = bb + 0.5 * (aa - bb)
            c = next((int(g) for g, v in zip(grid, m) if g > -6 and v >= hh), None)
            res["by_direction"][dname][k] = {"before": round(float(bb), 3), "after": round(float(aa), 3), "half_at_s": c}
    out = OUT
    if out:
        with open(out, "w") as fh:
            json.dump(res, fh, indent=1)
    print(json.dumps(res["by_direction"], indent=1))
    print("gaps between blocks (s):", sorted({e["gap_s"] for e in events}))
    for k in curves:
        print(k, " ".join(f"{g}:{v}" for g, v in zip(grid, res["curves"][k]) if g % 2 == 0))


if __name__ == "__main__":
    main()
