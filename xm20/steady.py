"""
xm20/steady.py - the logic of the collect1 task (no window, no band): the letter sequence, which key press
belongs to which letter, the steadiness trace, the label of each second and the checks on those labels.

The task (documentation/reports/Focus and unfocus labelling methods.md): one letter a second fades into the next at the dot;
press SPACE for every letter except the target, hold back on the target. Both training classes come from this
one task, so the screen, the eyes and the hands are the same in both:

  steady    the stretches where the reaction times are most even
  unsteady  the stretches where they are most erratic, and the seconds before a mistake

It follows the gradual-onset continuous performance task (Esterman 2014; Fortenbaugh 2015, 2018). What is this
project's own, and untested: letters instead of pictures, thirds instead of a median split, and the way the
window before a mistake shrinks when mistakes come often (see label_run).

Words used below:
  trial     one letter. Its onset is when it starts to fade in.
  hit       a press on an ordinary letter         miss   no press on an ordinary letter ("missed press")
  wrong     a press on the target ("wrong press")  held   no press on the target
  segment   the trials between two thought probes; a run is a few segments.
"""
import bisect
import collections
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

LETTER_S, FADE_S = 1.0, 0.8          # a letter starts every second: 0.8 s fading in, 0.2 s fully there
TARGET = "X"                         # the one letter not to press on, the same in every session
OTHERS = "ABCDEFGHJKLMNPRSTUVYZ"     # no I, O, Q, W (as in collect) and no X
TARGET_RATE = 0.10
# A press counts for a letter without doubt from the moment the letter is 70% there until the next one is 40%
# there (Esterman 2014, applied to this timing). Presses in between are settled by assign rules in score_trials.
EARLY_S = 0.7 * FADE_S               # 0.56 s after the letter's onset
LATE_S = LETTER_S + 0.4 * FADE_S     # 1.32 s after it
SMOOTH_N, SMOOTH_FWHM = 20, 9.0      # the steadiness trace: Gaussian over 20 trials, 9 trials wide at half height
MIN_HITS = 30                        # a run with fewer correct presses has no trace to speak of
ROW_SPAN_S = 8.0                     # a feature row's slow window (features.SLOW_S)
RUN_START_S = 10.0                   # dropped at the start of a run
POST_PROBE_S = 5.0                   # dropped after a thought probe
PRE_MISTAKE_S = 10.0                 # at most this long before a mistake counts as unsteady ...
POST_MISTAKE_S = 3.0                 # ... and at most this long after it is dropped (the mistake's own second too)
TUNE_OUT_S = 30.0                    # this long with no press at all: not doing the task, dropped
MISS_RUN = 3                         # this many missed presses in a row: unsteady
REAL_P = 0.05                        # a session's labels are used when its trace beats chance at this level
PROBE_ROW_S = 10.0                   # a probe's answer is attached to the rows this long before it
PROBE_OPTIONS = [(1, "on the letters"),
                 (2, "on how I am doing, or how long this is taking"),
                 (3, "pulled away by something around me or in my body"),
                 (4, "on unrelated thoughts"),
                 (5, "nowhere: blank or sleepy"),
                 (0, "not sure")]
ON_TASK, OFF_TASK = (1,), (4, 5)     # the probe answers compared in the checks


def make_letters(n, rng):
    """n letters for a run. The target comes about TARGET_RATE of the time, never twice in a row and not among
    the first three; no letter follows itself (a letter fading into itself would show nothing)."""
    p = TARGET_RATE / (1 - TARGET_RATE)          # a target cannot follow a target, so ask a little more often
    out = []
    for i in range(n):
        prev = out[-1] if out else ""
        if i >= 3 and prev != TARGET and rng.random() < p:
            out.append(TARGET)
        else:
            out.append(rng.choice([c for c in OTHERS if c != prev]))
    return out


def probe_points(n_trials, lo_s, hi_s, rng):
    """After how many trials each thought probe comes: gaps of lo_s to hi_s seconds, none in a run's last 20 s."""
    out, at = [], 0
    while True:
        at += int(round(rng.uniform(lo_s, hi_s) / LETTER_S))
        if at > n_trials - int(20 / LETTER_S):
            return out
        out.append(at)


def score_trials(onsets, targets, segs, presses):
    """Give every key press to a letter. Returns (rt, outcome): the reaction time from each letter's onset (nan
    where no press belongs to it) and "hit" / "miss" / "wrong" / "held".
    A press 0.56 to 1.32 s after an onset belongs to that letter; if two fit one letter the faster is kept. A
    press in the gap between two letters' windows goes to the one that has no press yet; if neither has, to the
    ordinary letter when the other is the target (the benefit of the doubt), otherwise to the nearer one."""
    n = len(onsets)
    rt = [math.nan] * n
    doubtful = []
    for p in sorted(presses):
        i = bisect.bisect_right(onsets, p) - 1
        if i < 0:
            continue
        d = p - onsets[i]
        prev_ok = i > 0 and segs[i - 1] == segs[i]
        if d >= LATE_S + (EARLY_S - (LATE_S - LETTER_S)):      # more than 1.56 s after the segment's last letter
            continue
        if EARLY_S <= d < LATE_S:
            j = i
        elif d < LATE_S - LETTER_S and prev_ok:                # the first 0.32 s of a letter: still the one before
            j = i - 1
        else:
            doubtful.append((p, i, d, prev_ok))
            continue
        if math.isnan(rt[j]) or p - onsets[j] < rt[j]:
            rt[j] = p - onsets[j]
    middle = (LATE_S - LETTER_S + EARLY_S) / 2
    for p, i, d, prev_ok in doubtful:
        cands = ([i - 1] if prev_ok and d < EARLY_S else []) + [i]
        free = [c for c in cands if math.isnan(rt[c])]
        if not free:
            continue
        if len(free) == 2:
            if targets[free[0]] != targets[free[1]]:
                j = free[1] if targets[free[0]] else free[0]
            else:
                j = free[0] if d < middle else free[1]
        else:
            j = free[0]
        rt[j] = p - onsets[j]
    outcome = [("wrong" if t else "hit") if not math.isnan(r) else ("held" if t else "miss")
               for r, t in zip(rt, targets)]
    return np.array(rt, dtype=float), outcome


def deviations(rt, outcome):
    """How far each correct press lies from the usual reaction time, as a positive number (nan for every other
    trial). "Usual" is the average of the same quarter of the run, so that slowing or speeding over the run is
    not read as unsteadiness and the end of a run is not marked unsteady just for being the end. None when the
    run has too few correct presses."""
    rt = np.asarray(rt, dtype=float)
    hit = np.array([o == "hit" for o in outcome])
    n = len(rt)
    if hit.sum() < MIN_HITS:
        return None
    dev = np.full(n, np.nan)
    quarter = np.minimum(np.arange(n) * 4 // n, 3)
    for k in range(4):
        m = hit & (quarter == k)
        if m.any():
            dev[m] = rt[m] - (rt[m].mean() if m.sum() >= 5 else rt[hit].mean())
    sd = float(np.nanstd(dev))
    return np.abs(dev) / (sd if sd > 1e-9 else 1.0)


_WEIGHTS = {}


def _weights(n):
    """Row-normalised Gaussian weights for a stretch of n trials (each trial averages its neighbours up to
    SMOOTH_N / 2 away; near an end the weights that remain are scaled up to sum to 1)."""
    if n not in _WEIGHTS:
        d = np.arange(n)[:, None] - np.arange(n)[None, :]
        w = np.exp(-0.5 * (d / (SMOOTH_FWHM / 2.3548)) ** 2) * (np.abs(d) <= SMOOTH_N // 2)
        _WEIGHTS[n] = w / w.sum(axis=1, keepdims=True)
    return _WEIGHTS[n]


def smooth(z, segs):
    """The steadiness trace: z with its gaps filled in from the neighbouring trials, then smoothed. Each segment
    is done separately, so the trace starts afresh after a thought probe. Higher = more erratic."""
    z = np.asarray(z, dtype=float)
    segs = np.asarray(segs)
    out = np.full(len(z), float(np.nanmean(z)) if np.isfinite(z).any() else 0.0)
    for s in np.unique(segs):
        idx = np.flatnonzero(segs == s)
        ok = np.isfinite(z[idx])
        if not ok.any():
            continue
        out[idx] = _weights(len(idx)) @ np.interp(idx, idx[ok], z[idx][ok])
    return out


def mistakes(onsets, rt, outcome):
    """[(time, kind)] of every wrong press (when the key went down) and every missed press (when its letter ended)."""
    out = []
    for o, r, k in zip(onsets, rt, outcome):
        if k == "wrong":
            out.append((o + r, "wrong"))
        elif k == "miss":
            out.append((o + LETTER_S, "miss"))
    return sorted(out)


def no_press_stretches(onsets, outcome):
    """(miss runs, tune-outs) as lists of (start, end) times. A stretch is a row of trials without a press; a
    target correctly left alone neither breaks it nor counts. TUNE_OUT_S or more of it is a tune-out; MISS_RUN
    or more missed presses in a shorter one is a miss run."""
    runs, tune = [], []
    start = last = None
    misses = 0

    def close():
        if start is None or not misses:
            return
        a, b = onsets[start], onsets[last] + LETTER_S
        if b - a >= TUNE_OUT_S:
            tune.append((a, b))
        elif misses >= MISS_RUN:
            runs.append((a, b))

    for i, k in enumerate(outcome):
        if k == "miss":
            if start is None:
                start = i
            last = i
            misses += 1
        elif k != "held":
            close()
            start = last = None
            misses = 0
    close()
    return runs, tune


def mistake_windows(n_trials, n_mistakes):
    """(seconds before a mistake that count as unsteady, seconds after it that are dropped).
    PRE_MISTAKE_S and POST_MISTAKE_S when mistakes are rare. When they come often the windows shrink to a quarter
    and an eighth of the average gap between mistakes, so the rule cannot swallow the whole run. (This project's
    own rule: at the published error rates a fixed 10 s before every mistake would cover most of a run.)"""
    if not n_mistakes:
        return PRE_MISTAKE_S, POST_MISTAKE_S
    gap = n_trials * LETTER_S / n_mistakes
    return min(PRE_MISTAKE_S, gap / 4), min(POST_MISTAKE_S, gap / 8)


def label_run(row_t, row_since, run_t0, onsets, rt, outcome, trace):
    """The label of every feature row of one run. row_t: the time each row was taken (it describes the seconds
    before it); row_since: when that row's segment started. trace: smooth(deviations(...)), or None.
    Returns one dict per row: label ("steady", "unsteady" or "" = not used), steadiness (the trace averaged over
    the row's window) and why. In order:
      start / probe   the first RUN_START_S of the run, the first POST_PROBE_S after a thought probe: not used
      tuneout         inside TUNE_OUT_S or more without any press: not used
      missrun         inside MISS_RUN or more missed presses in a row: unsteady
      after           the second of a mistake and the seconds after it: not used
      before          the seconds before a mistake: unsteady
      erratic         the most erratic third of the run's remaining rows: unsteady
      steady          the steadiest third: steady
      middle          the third in between: not used"""
    onsets = np.asarray(onsets, dtype=float)
    out = []
    if trace is None:
        return [{"label": "", "steadiness": "", "why": "norun"} for _ in row_t]
    values = []
    for t, since in zip(row_t, row_since):
        m = (onsets >= max(t - ROW_SPAN_S, since)) & (onsets < t)
        values.append(float(trace[m].mean()) if m.any() else math.nan)
    errs = [t for t, _ in mistakes(onsets, rt, outcome)]
    pre, post = mistake_windows(len(onsets), len(errs))
    miss_runs, tune = no_press_stretches(onsets, outcome)

    def inside(t, spans):
        return any(a < t <= b + 1 for a, b in spans)

    why = []
    for t, since, v in zip(row_t, row_since, values):
        if t - run_t0 < RUN_START_S:
            why.append("start")
        elif since > run_t0 + 1e-6 and t - since < POST_PROBE_S:
            why.append("probe")
        elif inside(t, tune):
            why.append("tuneout")
        elif math.isnan(v):
            why.append("novalue")
        elif inside(t, miss_runs):
            why.append("missrun")
        elif any(e < t <= e + 1 + post for e in errs):
            why.append("after")
        elif any(e - pre < t <= e for e in errs):
            why.append("before")
        else:
            why.append("")
    ranked = [v for v, w in zip(values, why) if w not in ("start", "probe", "tuneout", "novalue")]
    lo, hi = (np.percentile(ranked, [100 / 3, 200 / 3]) if len(ranked) >= 3 else (-math.inf, math.inf))
    for v, w in zip(values, why):
        if not w:
            w = "erratic" if v >= hi else "steady" if v <= lo else "middle"
        label = {"missrun": "unsteady", "before": "unsteady", "erratic": "unsteady", "steady": "steady"}.get(w, "")
        out.append({"label": label, "steadiness": "" if math.isnan(v) else round(v, 4), "why": w})
    return out


def probe_answers(row_t, probes):
    """For each row, the answer of the thought probe that came within PROBE_ROW_S after it, or "".
    probes: [(time shown, answer or None)]."""
    out = []
    for t in row_t:
        got = [a for tp, a in probes if a is not None and tp - PROBE_ROW_S < t <= tp + 0.5]
        out.append(got[0] if got else "")
    return out


# ---------------------------------------------------------------- checks on the labels (key presses only, no EEG)
def check_mistakes(runs):
    """Do the erratic stretches hold more mistakes than the steady ones? Uses the trace's thirds alone, before
    any mistake rule. runs: [(trace, outcome)]. Returns {"wrong": ((k, n) erratic, (k, n) steady), "miss": ...}:
    wrong presses out of targets, missed presses out of ordinary letters."""
    count = {"wrong": [[0, 0], [0, 0]], "miss": [[0, 0], [0, 0]]}
    for trace, outcome in runs:
        if trace is None:
            continue
        lo, hi = np.percentile(trace, [100 / 3, 200 / 3])
        for v, k in zip(trace, outcome):
            third = 0 if v >= hi else 1 if v <= lo else None
            if third is None:
                continue
            kind = "wrong" if k in ("wrong", "held") else "miss"
            count[kind][third][1] += 1
            count[kind][third][0] += k in ("wrong", "miss")
    return {k: (tuple(v[0]), tuple(v[1])) for k, v in count.items()}


def check_real(runs, n=500, seed=0):
    """Are the ups and downs of the trace more than chance would give? The correct presses' deviations are dealt
    out again in a random order n times; a trace built from independent noise still wobbles, so the real trace
    has to vary more than those do. runs: [(z, segs)] with z from deviations(). Returns the share of shuffles
    that varied at least as much as the real trace (small = real), or None with no usable run."""
    rng = np.random.default_rng(seed)
    runs = [(np.asarray(z, dtype=float), np.asarray(s)) for z, s in runs if z is not None]
    if not runs:
        return None
    real = sum(float(smooth(z, s).var()) for z, s in runs)
    beat = 0
    for _ in range(n):
        total = 0.0
        for z, s in runs:
            ok = np.isfinite(z)
            zz = z.copy()
            zz[ok] = rng.permutation(z[ok])
            total += float(smooth(zz, s).var())
        beat += total >= real
    return (1 + beat) / (1 + n)


def check_split(runs):
    """Does the trace repeat? It is built once from the odd letters and once from the even ones; the two should
    rise and fall together. runs: [(z, segs)]. Returns their correlation, averaged over the runs, or None."""
    rs = []
    for z, s in runs:
        if z is None:
            continue
        z = np.asarray(z, dtype=float)
        halves = []
        for parity in (0, 1):
            zz = z.copy()
            zz[np.arange(len(z)) % 2 != parity] = np.nan
            if np.isfinite(zz).sum() < MIN_HITS // 3:
                break
            halves.append(smooth(zz, s))
        if len(halves) == 2 and halves[0].std() > 0 and halves[1].std() > 0:
            rs.append(float(np.corrcoef(halves[0], halves[1])[0, 1]))
    return float(np.mean(rs)) if rs else None


def check_probes(runs, window_s=20.0):
    """Were the presses more uneven before "off task" answers than before "on the letters" answers?
    runs: [(onsets, z, probes)] with probes [(time shown, answer)]. Returns {"on": (mean z, probes),
    "off": (mean z, probes)}; a mean is None when there was no such answer."""
    got = {"on": [], "off": []}
    for onsets, z, probes in runs:
        if z is None:
            continue
        onsets, z = np.asarray(onsets, dtype=float), np.asarray(z, dtype=float)
        for tp, answer in probes:
            key = "on" if answer in ON_TASK else "off" if answer in OFF_TASK else None
            m = (onsets >= tp - window_s) & (onsets < tp) & np.isfinite(z)
            if key and m.any():
                got[key].append(float(z[m].mean()))
    return {k: ((float(np.mean(v)) if v else None), len(v)) for k, v in got.items()}


# ---------------------------------------------------------------- a whole session: score, label, report, relabel
def score_run(run):
    """Reaction times, outcomes and the steadiness trace of a finished run (see xm20/steady.py)."""
    n = len(run["onsets"])
    targets = [c == TARGET for c in run["letters"][:n]]
    rt, outcome = score_trials(run["onsets"], targets, run["segs"], run["presses"])
    z = deviations(rt, outcome)
    return {"rt": rt, "outcome": outcome, "z": z, "trace": smooth(z, run["segs"]) if z is not None else None}


def label_session(rows, runs, scored):
    """Fill in label, steadiness and probe on every row from its run's key presses. Returns the checks:
    {"real_p", "mistakes", "split", "probes", "valid"}. If the trace does not beat chance (valid False) every
    label is blanked, so the session is saved but training leaves it out."""
    for i, (run, sc) in enumerate(zip(runs, scored)):
        mine = [r for r in rows if r["block"] == i]
        times = [r["t"] for r in mine]
        labels = label_run(times, [r["block_t0"] for r in mine], run["t0"], run["onsets"], sc["rt"],
                              sc["outcome"], sc["trace"])
        answers = probe_answers(times, [(p["t"], p["answer"]) for p in run["probes"]])
        for r, lab, ans in zip(mine, labels, answers):
            r.update(label=lab["label"], steadiness=lab["steadiness"], probe=ans, why=lab["why"])
    real_p = check_real([(sc["z"], run["segs"]) for run, sc in zip(runs, scored)])
    checks = {
        "real_p": real_p,
        "valid": real_p is not None and real_p < REAL_P,
        "mistakes": check_mistakes([(sc["trace"], sc["outcome"]) for sc in scored]),
        "split": check_split([(sc["z"], run["segs"]) for run, sc in zip(runs, scored)]),
        "probes": check_probes([(run["onsets"], sc["z"], [(p["t"], p["answer"]) for p in run["probes"]])
                                   for run, sc in zip(runs, scored)]),
    }
    if not checks["valid"]:
        for r in rows:
            r["label"] = ""
    return checks


def checks_text(checks, scored):
    """The label checks in plain words, for the end-of-session report."""
    wrong = sum(sc["outcome"].count("wrong") for sc in scored)
    targets = wrong + sum(sc["outcome"].count("held") for sc in scored)
    miss = sum(sc["outcome"].count("miss") for sc in scored)
    plain = miss + sum(sc["outcome"].count("hit") for sc in scored)
    lines = ["Label checks (from the key presses alone, no EEG)",
             f"  task     : wrong presses on {wrong} of {targets} X's, missed presses on {miss} of {plain} other letters"]
    p = checks["real_p"]
    if p is None:
        lines.append("  real     : too few correct presses to build a steadiness trace")
    else:
        lines.append(f"  real     : the trace's ups and downs beat a random reshuffle of the same presses, p = {p:.3f}"
                     + ("" if checks["valid"] else f"   <- not under {REAL_P}: no better than chance"))
    (we, wn), (ws, wsn) = checks["mistakes"]["wrong"]
    (me, mn), (ms, msn) = checks["mistakes"]["miss"]
    if wn and wsn and mn and msn:
        more = (we / wn > ws / wsn) + (me / mn > ms / msn)
        lines.append(f"  mistakes : erratic third {we}/{wn} wrong, {me}/{mn} missed; steady third {ws}/{wsn} wrong, "
                     f"{ms}/{msn} missed   ({('neither', 'one', 'both')[more]} higher when erratic)")
    if checks["split"] is not None:
        lines.append(f"  repeats  : traces from the odd and the even letters correlate r = {checks['split']:.2f}")
    (on, n_on), (off, n_off) = checks["probes"]["on"], checks["probes"]["off"]
    if n_on and n_off:
        lines.append(f"  probes   : unevenness before {n_off} 'unrelated / blank' answer(s) {off:.2f}, before {n_on} "
                     f"'on the letters' answer(s) {on:.2f}   ({'higher' if off > on else 'not higher'} when off task)")
    else:
        lines.append(f"  probes   : {n_on} 'on the letters' and {n_off} 'unrelated / blank' answers: both are needed to compare")
    if not checks["valid"]:
        lines.append("  -> this session is saved, but its labels are left out of training.")
    return "\n".join(lines)


def relabel(user):
    """Work out the labels of every collect1 session of this user again, from the letters, key presses and
    answers saved in its .task.json, with the rules as they are now in this file. The rows' features are not
    touched. Returns [(session, labels before, labels after, checks, scored)], the label counts as Counters with
    "-" for unused seconds. Retrain afterwards (tools.py train)."""
    from . import focus_model as fm
    fm.load_rows(user)                              # brings every session's features up to date first
    out = []
    for path in fm.list_sessions(user):
        task = path[:-4] + ".task.json"
        if not os.path.exists(task):
            continue                                # a collect session
        with open(task, encoding="utf-8") as fh:
            info = json.load(fh)
        session = os.path.basename(path)[:-4]
        rows = fm._read_rows(path)
        before = collections.Counter(r.get("label") or "-" for r in rows)
        scored = [score_run(run) for run in info["runs"]]
        checks = label_session(rows, info["runs"], scored)
        fm._write_rows(path, rows, session)
        info.update(checks=checks, relabelled=datetime.now().isoformat(timespec="seconds"))
        with open(task, "w", encoding="utf-8") as fh:
            json.dump(info, fh)
        out.append((session, before, collections.Counter(r.get("label") or "-" for r in rows), checks, scored))
    return out


def cli(argv=None):
    """python tools.py relabel [user]"""
    from . import focus_model as fm
    argv = sys.argv[1:] if argv is None else list(argv)
    user = argv[0] if argv else fm.current_user()
    if not user:
        sys.exit("no current user: pass a name, e.g.  python tools.py relabel alice")
    done = relabel(user)
    if not done:
        print(f"{user} has no collect1 sessions to relabel")
        return
    for session, before, after, checks, scored in done:
        def count(c):
            return f"{c['steady']} steady / {c['unsteady']} unsteady / {c['-']} unused"
        print(f"session {session}: was {count(before)}, now {count(after)}")
        print(checks_text(checks, scored) + "\n")
    print(f"Labels rewritten. Retrain with:  python tools.py train {user}")
