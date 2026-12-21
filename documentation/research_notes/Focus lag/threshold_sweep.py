"""Test stricter level thresholds (and a shorter drop wait) on Ben's recorded collect sessions.

Same replay as measure_lag.py: each session gets a model trained on Ben's other sessions, and its raw EEG goes
through the live path second by second. The smoothed probability does not depend on the thresholds, so each session
is replayed once and the level logic (FocusClassifier._update_level, copied here with its settings as arguments) is
rerun for every setting.

Settings: every level threshold moved together by the leniency (now 0.05, so "focused" starts at 0.50), and the
seconds a lower level must hold before the level drops (now 6). The honest score picks the setting on five sessions
(best balanced accuracy) and scores it on the sixth. Reads data/ only; writes nothing there or to models/.

    python threshold_sweep.py <repo root> [out.json]

Runs in about 15 s.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None
import measure_lag as ml                                              # noqa: E402  (chdirs to the repo, imports xm20)

fm = ml.fm
LENIENCIES = [0.10, 0.05, 0.0, -0.05, -0.10, -0.15]                   # "focused" from 0.45 to 0.70
DWELLS_DOWN = [6, 3]
UP = fm.LEVEL_DWELL_UP
HYST = fm.LEVEL_HYST


def replay_p(raw_file, clf):
    """Per second: t, smoothed p, noisy flag (exactly what the live classifier holds after update)."""
    d = np.load(raw_file)
    s = ml.XM20Stream(sim=True)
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
        out.append((t, np.nan if clf.p is None else clf.p, float(clf.noisy)))
    a = np.array(out, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2].astype(bool)


def levels(p, noisy, leniency, down):
    """Level index per second (-1 = unknown), the live rule with these settings."""
    thr = [max(0.0, b - leniency) if b else 0.0 for _, b in fm.BASE_LEVELS]
    def idx_of(x):
        k = 0
        for n, th in enumerate(thr):
            if x >= th:
                k = n
        return k
    cur, cand, n = None, None, 0
    out = np.full(len(p), -1)
    for k, (x, nz) in enumerate(zip(p, noisy)):
        if nz:
            cur, cand, n = None, None, 0
        elif not np.isnan(x):
            new = idx_of(x)
            if cur is not None:
                if new > cur and x < thr[new] + HYST:
                    new = cur
                elif new < cur and x >= thr[cur] - HYST:
                    new = cur
            if new == cur:
                cand, n = None, 0
            else:
                n = n + 1 if cand == new else 1
                cand = new
                need = UP if cur is None or new > cur else down
                if cur is None or n >= need:
                    cur, cand, n = new, None, 0
        if cur is not None and not nz:
            out[k] = cur
    return out


def labels_per_second(rows, t):
    """'focus' / 'relax' / '' for each replay second (block warm-up and the gaps between blocks are '')."""
    blocks = {}
    for r in rows:
        b = int(r["block"])
        blocks.setdefault(b, {"t0": r["block_t0"], "label": r["label"], "end": r["t"]})
        blocks[b]["end"] = max(blocks[b]["end"], r["t"])
    lab = np.array([""] * len(t), dtype=object)
    for b in blocks.values():
        m = (t >= b["t0"] + fm.DISCARD_S if hasattr(fm, "DISCARD_S") else t >= b["t0"] + 3) & (t <= b["end"])
        lab[m] = b["label"]
    return lab, blocks


def score(sessions, leniency, down):
    """Pooled metrics over the given replayed sessions for one setting."""
    relax_n = relax_off = focus_n = focus_on = drops = unknown = total = 0
    caught, times = 0, []
    switches = 0
    for s in sessions:
        lv = levels(s["p"], s["noisy"], leniency, down)
        foc = lv >= 2
        known = lv >= 0
        lab = s["lab"]
        total += int((lab != "").sum())
        unknown += int(((lab != "") & ~known).sum())
        r = (lab == "relax") & known
        f = (lab == "focus") & known
        relax_n += int(r.sum())
        relax_off += int((~foc[r]).sum())
        focus_n += int(f.sum())
        focus_on += int(foc[f].sum())
        # false drops: the level leaves "focused" during a focus block (a new "distracted" call)
        prev = np.r_[False, foc[:-1] & known[:-1]]
        drops += int((f & prev & ~foc).sum())
        # switches to relax: seconds from the task start until the level sits below "focused" 5 s running
        order = sorted(s["blocks"])
        for a, b in zip(order, order[1:]):
            A, B = s["blocks"][a], s["blocks"][b]
            if B["label"] != "relax" or A["label"] != "focus":
                continue
            switches += 1
            win = (s["t"] >= A["end"]) & (s["t"] <= B["end"])
            tt, off = s["t"][win], (~foc[win]) & known[win]
            for k in range(len(tt) - 4):
                if off[k:k + 5].all():
                    caught += 1
                    times.append(float(tt[k] - B["t0"]))
                    break
    relax_caught = relax_off / max(relax_n, 1)
    focus_kept = focus_on / max(focus_n, 1)
    return {"leniency": leniency, "focused_from": round(0.55 - leniency, 2), "down_s": down,
            "relax_caught": round(relax_caught, 3), "focus_kept": round(focus_kept, 3),
            "balanced": round((relax_caught + focus_kept) / 2, 3),
            "false_drops_per_10min_focus": round(drops / max(focus_n, 1) * 600, 1),
            "unknown": round(unknown / max(total, 1), 3),
            "relax_switches_caught": f"{caught}/{switches}",
            "relax_median_s": None if not times else round(float(np.median(times)), 1)}


def main():
    paths = fm.list_sessions(ml.USER)
    per = {p: ml.session_rows(p) for p in paths}
    all_rows = [r for rows in per.values() for r in rows]
    sessions = []
    for path, rows in per.items():
        held = os.path.splitext(os.path.basename(path))[0]
        model, mean, sd = ml.train_without(all_rows, held)
        t, p, noisy = replay_p(fm.raw_path(path), ml.live_classifier(model, mean, sd))
        lab, blocks = labels_per_second(rows, t)
        sessions.append({"name": held, "t": t, "p": p, "noisy": noisy, "lab": lab, "blocks": blocks})

    grid = [score(sessions, L, D) for D in DWELLS_DOWN for L in LENIENCIES]

    # honest: pick the setting on 5 sessions, apply it to the 6th; pool the held-out seconds
    picks, held_scores = [], []
    for k, s in enumerate(sessions):
        rest = sessions[:k] + sessions[k + 1:]
        best = max(((L, D) for D in DWELLS_DOWN for L in LENIENCIES),
                   key=lambda ld: score(rest, *ld)["balanced"])
        picks.append({"session": s["name"], "leniency": best[0], "down_s": best[1]})
        held_scores.append((s, best))
    # pooled held-out metrics: score each session with its own pick, then pool by re-scoring seconds
    pooled = {"relax_n": 0, "relax_off": 0, "focus_n": 0, "focus_on": 0}
    for s, (L, D) in held_scores:
        lv = levels(s["p"], s["noisy"], L, D)
        foc, known = lv >= 2, lv >= 0
        r, f = (s["lab"] == "relax") & known, (s["lab"] == "focus") & known
        pooled["relax_n"] += int(r.sum()); pooled["relax_off"] += int((~foc[r]).sum())
        pooled["focus_n"] += int(f.sum()); pooled["focus_on"] += int(foc[f].sum())
    rc, fk = pooled["relax_off"] / pooled["relax_n"], pooled["focus_on"] / pooled["focus_n"]
    honest = {"picks": picks, "relax_caught": round(rc, 3), "focus_kept": round(fk, 3), "balanced": round((rc + fk) / 2, 3)}

    # the probability itself: per-session average in relax and focus blocks, to see where a threshold could sit
    sep = []
    for s in sessions:
        ok = ~s["noisy"] & ~np.isnan(s["p"])
        sep.append({"session": s["name"], "relax_p": round(float(np.mean(s["p"][ok & (s["lab"] == "relax")])), 3),
                    "focus_p": round(float(np.mean(s["p"][ok & (s["lab"] == "focus")])), 3)})

    res = {"grid": grid, "honest": honest, "per_session_p": sep}
    if OUT:
        with open(OUT, "w") as fh:
            json.dump(res, fh, indent=1)
    cols = ["focused_from", "down_s", "relax_caught", "focus_kept", "balanced", "false_drops_per_10min_focus",
            "relax_switches_caught", "relax_median_s", "unknown"]
    print("  ".join(cols))
    for g in grid:
        print("  ".join(str(g[c]) for c in cols))
    print("honest:", json.dumps(honest))
    for x in sep:
        print(x)


if __name__ == "__main__":
    main()
