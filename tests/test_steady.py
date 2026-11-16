"""Tests for collect1: the letter task's scoring, the steady / unsteady labels, their checks, and training the
same SVM on them (no window, no band).

    python -m unittest discover tests
"""
import math
import os
import random
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import focus_model as fm
from xm20 import steady as st
from xm20.apps import focus_collect1 as c1

T0 = 1000.0


def run_of(n=360, erratic=(), miss=(), wrong_at=(), seed=0, drift=0.0):
    """A run of n letters, one a second from T0, in one segment. Reaction times are 0.80 s give or take 0.04 s,
    or 0.25 s inside the (first, last) trial ranges in `erratic`; `drift` seconds are added evenly over the run.
    Trials in `miss` get no press; trials in `wrong_at` are targets that get one. Returns (onsets, targets, segs,
    presses)."""
    rng = random.Random(seed)
    onsets = [T0 + i * st.LETTER_S for i in range(n)]
    targets = [i in wrong_at for i in range(n)]
    presses = []
    for i in range(n):
        if i in miss:
            continue
        sd = 0.25 if any(a <= i <= b for a, b in erratic) else 0.04
        presses.append(onsets[i] + min(1.25, max(0.60, rng.gauss(0.80 + drift * i / n, sd))))
    return onsets, targets, [0] * n, presses


def traced(onsets, targets, segs, presses):
    rt, outcome = st.score_trials(onsets, targets, segs, presses)
    z = st.deviations(rt, outcome)
    return rt, outcome, z, (st.smooth(z, segs) if z is not None else None)


class Letters(unittest.TestCase):
    def test_sequence_rules(self):
        letters = st.make_letters(5000, random.Random(1))
        self.assertNotIn(st.TARGET, letters[:3])
        for a, b in zip(letters, letters[1:]):
            self.assertNotEqual(a, b)                       # nothing fades into itself, so no two targets in a row
        self.assertAlmostEqual(letters.count(st.TARGET) / len(letters), st.TARGET_RATE, delta=0.015)

    def test_probe_points_keep_their_spacing_and_leave_the_end_alone(self):
        for seed in range(20):
            cuts = st.probe_points(360, 45, 75, random.Random(seed))
            self.assertTrue(4 <= len(cuts) <= 7)
            self.assertTrue(all(45 <= b - a <= 75 for a, b in zip([0] + cuts, cuts)))
            self.assertLessEqual(cuts[-1], 340)


class Scoring(unittest.TestCase):
    def score(self, presses, targets=(), n=6, segs=None, onsets=None):
        onsets = onsets or [T0 + i for i in range(n)]
        return st.score_trials(onsets, [i in targets for i in range(n)], segs or [0] * n, presses)

    def test_the_four_outcomes(self):
        rt, outcome = self.score([T0 + 0.8, T0 + 2.8], targets=(2, 3))
        self.assertEqual(outcome[:4], ["hit", "miss", "wrong", "held"])
        self.assertAlmostEqual(rt[0], 0.8)
        self.assertTrue(math.isnan(rt[1]))

    def test_a_slow_press_still_belongs_to_its_letter(self):
        rt, outcome = self.score([T0 + 1.1])              # 0.1 s into the next letter's fade
        self.assertAlmostEqual(rt[0], 1.1)
        self.assertEqual(outcome[:2], ["hit", "miss"])

    def test_the_faster_of_two_presses_is_kept(self):
        rt, _ = self.score([T0 + 0.7, T0 + 0.95])
        self.assertAlmostEqual(rt[0], 0.7)

    def test_a_press_between_two_letters_goes_to_the_one_without_a_press(self):
        rt, _ = self.score([T0 + 0.8, T0 + 1.4])          # letter 0 has its press: 1.4 is an early press for letter 1
        self.assertAlmostEqual(rt[0], 0.8)
        self.assertAlmostEqual(rt[1], 0.4)

    def test_with_both_free_the_nearer_letter_gets_it(self):
        rt, _ = self.score([T0 + 1.36])                   # just past letter 0's window
        self.assertAlmostEqual(rt[0], 1.36)
        rt, _ = self.score([T0 + 1.52])                   # just short of letter 1's
        self.assertAlmostEqual(rt[1], 0.52)

    def test_the_target_gets_the_benefit_of_the_doubt(self):
        rt, outcome = self.score([T0 + 1.52], targets=(1,))      # nearer the target, but counted for the letter before
        self.assertEqual(outcome[:2], ["hit", "held"])
        rt, outcome = self.score([T0 + 1.36], targets=(0,))
        self.assertEqual(outcome[:2], ["held", "hit"])

    def test_a_press_during_a_probe_belongs_to_no_letter(self):
        onsets = [T0, T0 + 1, T0 + 2, T0 + 12, T0 + 13, T0 + 14]       # a 9 s question after the third letter
        rt, outcome = self.score([T0 + 6.0], segs=[0, 0, 0, 1, 1, 1], onsets=onsets)
        self.assertEqual(outcome, ["miss"] * 6)
        rt, _ = self.score([T0 + 12.2], segs=[0, 0, 0, 1, 1, 1], onsets=onsets)   # too early for the first letter back,
        self.assertAlmostEqual(rt[3], 0.2)                                        # and not the old segment's


class Trace(unittest.TestCase):
    def test_an_erratic_stretch_stands_out(self):
        _, _, _, trace = traced(*run_of(erratic=[(120, 180)]))
        self.assertGreater(trace[130:170].mean(), 2 * np.r_[trace[:100], trace[200:]].mean())

    def test_slowing_down_over_the_run_is_not_unsteadiness(self):
        _, _, z, trace = traced(*run_of(drift=0.3, seed=3))
        quarters = [trace[i * 90:(i + 1) * 90].mean() for i in range(4)]
        self.assertLess(max(quarters) / min(quarters), 1.4)

    def test_too_few_presses_give_no_trace(self):
        rt, outcome = st.score_trials(*run_of(n=360, miss=set(range(20, 360))))
        self.assertIsNone(st.deviations(rt, outcome))

    def test_smoothing_starts_afresh_in_each_segment(self):
        z = np.r_[np.zeros(30), np.ones(30)]
        trace = st.smooth(z, [0] * 30 + [1] * 30)
        self.assertAlmostEqual(trace[29], 0.0)
        self.assertAlmostEqual(trace[30], 1.0)
        self.assertEqual(len(st.smooth(np.ones(5), [0] * 5)), 5)        # shorter than the smoothing window


class Labels(unittest.TestCase):
    def label(self, since=None, **kw):
        onsets, targets, segs, presses = run_of(**kw)
        rt, outcome, z, trace = traced(onsets, targets, segs, presses)
        times = [T0 + s for s in range(1, len(onsets) + 1)]
        out = st.label_run(times, since or [T0] * len(times), T0, onsets, rt, outcome, trace)
        return {int(t - T0): o for t, o in zip(times, out)}

    def test_thirds_and_the_start_of_the_run(self):
        got = self.label(erratic=[(120, 180)])
        self.assertTrue(all(got[s]["why"] == "start" and got[s]["label"] == "" for s in range(1, 10)))
        self.assertTrue(all(got[s]["label"] == "unsteady" for s in range(135, 175)))
        counts = {k: sum(1 for o in got.values() if o["label"] == k) for k in ("steady", "unsteady", "")}
        self.assertAlmostEqual(counts["steady"], 117, delta=3)          # a third of the 351 seconds past the start
        self.assertAlmostEqual(counts["unsteady"], 117, delta=3)
        self.assertGreater(got[150]["steadiness"], got[300]["steadiness"])

    def test_the_seconds_before_a_mistake_are_unsteady_and_those_after_are_dropped(self):
        got = self.label(miss={200})                      # the missed press is over at T0 + 201
        self.assertTrue(all(got[s]["why"] == "before" and got[s]["label"] == "unsteady" for s in range(192, 202)))
        self.assertTrue(all(got[s]["why"] == "after" and got[s]["label"] == "" for s in range(202, 206)))
        self.assertNotIn(got[191]["why"], ("before", "after"))
        self.assertNotIn(got[206]["why"], ("before", "after"))

    def test_a_wrong_press_counts_as_a_mistake_too(self):
        got = self.label(wrong_at={200})
        self.assertEqual(got[200]["why"], "before")
        self.assertEqual(got[203]["why"], "after")

    def test_windows_shrink_when_mistakes_come_often(self):
        self.assertEqual(st.mistake_windows(360, 0), (st.PRE_MISTAKE_S, st.POST_MISTAKE_S))
        self.assertEqual(st.mistake_windows(360, 4), (st.PRE_MISTAKE_S, st.POST_MISTAKE_S))
        self.assertEqual(st.mistake_windows(360, 36), (2.5, 1.25))
        got = self.label(miss=set(range(15, 360, 12)))    # a missed press every 12 s
        steady = sum(1 for o in got.values() if o["label"] == "steady")
        self.assertGreater(steady, 40)                    # with a fixed 10 s window nothing would be left

    def test_missed_presses_in_a_row_and_a_tune_out(self):
        got = self.label(miss={100, 101, 102} | set(range(200, 240)))
        self.assertTrue(all(got[s]["why"] == "missrun" and got[s]["label"] == "unsteady" for s in range(101, 104)))
        self.assertTrue(all(got[s]["why"] == "tuneout" and got[s]["label"] == "" for s in range(201, 241)))

    def test_the_seconds_after_a_probe_are_dropped(self):
        since = [T0] * 100 + [T0 + 100.0] * 260           # a question ended at T0 + 100
        got = self.label(since=since)
        self.assertTrue(all(got[s]["why"] == "probe" for s in range(101, 105)))
        self.assertNotEqual(got[106]["why"], "probe")

    def test_a_run_without_a_trace_gets_no_labels(self):
        got = self.label(miss=set(range(20, 360)))
        self.assertEqual({o["label"] for o in got.values()}, {""})

    def test_probe_answers_go_to_the_ten_seconds_before(self):
        got = st.probe_answers([T0 + s for s in range(1, 31)], [(T0 + 20.2, 4), (T0 + 29.0, None)])
        self.assertEqual(got[:10], [""] * 10)
        self.assertEqual(got[10:20], [4] * 10)
        self.assertEqual(got[20:], [""] * 10)


class Checks(unittest.TestCase):
    def test_real_ups_and_downs_beat_a_reshuffle_and_noise_does_not(self):
        _, _, z, _ = traced(*run_of(erratic=[(60, 100), (200, 250)]))
        self.assertLess(st.check_real([(z, [0] * 360)], n=200), 0.02)
        _, _, flat, _ = traced(*run_of(seed=5))
        self.assertGreater(st.check_real([(flat, [0] * 360)], n=200), 0.05)
        self.assertIsNone(st.check_real([(None, [0] * 360)]))

    def test_the_trace_repeats_between_odd_and_even_letters(self):
        _, _, z, _ = traced(*run_of(erratic=[(60, 100), (200, 250)]))
        self.assertGreater(st.check_split([(z, [0] * 360)]), 0.5)

    def test_mistakes_are_counted_by_third(self):
        erratic = [(60, 100), (200, 250)]
        onsets, targets, segs, presses = run_of(erratic=erratic, miss={70, 80, 90, 210, 300}, wrong_at={75, 220, 320})
        _, outcome, _, trace = traced(onsets, targets, segs, presses)
        got = st.check_mistakes([(trace, outcome)])
        (we, wn), (ws, wsn) = got["wrong"]
        (me, mn), (ms, msn) = got["miss"]
        self.assertEqual((we, wn), (2, 2))                 # both wrong presses in the erratic stretches
        self.assertLessEqual(ws, 1)
        self.assertGreaterEqual(me, 3)
        self.assertGreater(me / mn, ms / msn)

    def test_presses_are_more_uneven_before_off_task_answers(self):
        onsets, targets, segs, presses = run_of(erratic=[(60, 100)])
        _, _, z, _ = traced(onsets, targets, segs, presses)
        got = st.check_probes([(onsets, z, [(T0 + 95, 4), (T0 + 300, 1), (T0 + 320, 0)])])
        self.assertEqual((got["on"][1], got["off"][1]), (1, 1))
        self.assertGreater(got["off"][0], got["on"][0])


def fake_collect1(rng, session, offset=0.0, runs=3, secs=300, t0=0.0, effect=1.0):
    """Feature rows like collect1 writes: each run is stretches of 15 steady, 5 unused and 15 unsteady seconds.
    Steady lowers 'muscle' and raises 'engage' by `effect`; the session is shifted by `offset`."""
    rows = []
    for b in range(runs):
        for s in range(secs):
            label = ("steady", "steady", "steady", "", "unsteady", "unsteady", "unsteady", "")[(s // 5) % 8]
            r = {k: float(rng.normal()) + offset for k in fm.MODEL_FEATURES}
            if label:
                sign = 1.0 if label == "steady" else -1.0
                r["muscle"] -= sign * effect
                r["engage"] += sign * effect / 2
            r["attention"] = float(rng.uniform(0, 100))
            r.update(t=t0 + b * 400 + s, session=session, block=b, label=label, task=fm.STEADY_TASK, artifact=0,
                     warmup=0, lapse=0, sec_in_block=s, steadiness=0.5,
                     probe=(1 if label == "steady" else 4) if s % 60 >= 50 and label else "")
            rows.append(r)
    return rows


class Training(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (fm.MODEL_DIR, fm.DATA_DIR, fm.CHANCE_SHUFFLES)
        fm.MODEL_DIR = fm.DATA_DIR = self.tmp.name
        fm.CHANCE_SHUFFLES = 40                        # enough for these tests, and several times faster

    def tearDown(self):
        fm.MODEL_DIR, fm.DATA_DIR, fm.CHANCE_SHUFFLES = self.saved
        self.tmp.cleanup()

    def fit(self, rows, by="blocks"):
        clean = fm.clean_rows(rows)
        blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
        groups = blocks if by == "blocks" else np.array([r["session"] for r in clean])
        return fm._fit_and_save("zz-unit-test", rows, clean, cv_groups=groups, blocks=blocks, extra={"validation": by})

    def test_unlabelled_seconds_are_left_out_and_the_new_labels_are_classes(self):
        rows = fake_collect1(np.random.default_rng(0), "s1", runs=1, secs=40)
        self.assertEqual({r["label"] for r in fm.clean_rows(rows)}, {"steady", "unsteady"})
        self.assertEqual((fm.CLASS["steady"], fm.CLASS["unsteady"]), (fm.CLASS["focus"], fm.CLASS["relax"]))

    def test_one_collect1_session_trains_the_same_svm(self):
        meta = self.fit(fake_collect1(np.random.default_rng(1), "s1"))
        self.assertTrue(fm.is_current(meta))
        self.assertGreater(meta["cv_accuracy"], 0.75)
        s = meta["steady"]
        self.assertEqual((s["sessions"], s["runs"], s["validation"]), (1, 3, "leave-runs-out"))
        self.assertGreater(s["acc"], 0.75)
        self.assertGreater(s["acc"], s["chance_95"])               # sliding the labels along the runs loses it
        self.assertLess(s["clock_acc"], 0.6)                       # the labels do not follow the clock
        (on, n_on), (off, n_off) = s["probes"]["on"], s["probes"]["off"]
        self.assertTrue(n_on and n_off)
        self.assertGreater(on, off)                                # said focused more before 'on the letters' answers
        self.assertEqual(meta["per_session"]["s1"]["kind"], "collect1")
        report = fm.format_report(meta)
        for word in ("collect1", "steady :", "clock  :", "probes :"):
            self.assertIn(word, report)

    def test_labels_that_mean_nothing_do_not_beat_luck(self):
        meta = self.fit(fake_collect1(np.random.default_rng(2), "s1", effect=0.0))
        s = meta["steady"]
        self.assertLess(s["acc"], 0.6)
        self.assertGreater(s["chance_p"], 0.05)

    def test_a_single_run_is_not_enough(self):
        with self.assertRaisesRegex(ValueError, "need at least"):
            self.fit(fake_collect1(np.random.default_rng(3), "s1", runs=1))

    def test_collect_and_collect1_sessions_train_one_model(self):
        from tests.test_focus_model import fake_session
        rng = np.random.default_rng(4)
        rows = fake_session(rng, "old", 0.0) + fake_collect1(rng, "new", offset=3.0, t0=5000)
        meta = self.fit(rows, by="sessions")
        self.assertEqual(meta["n_sessions"], 2)
        self.assertEqual({v["kind"] for v in meta["per_session"].values()}, {"collect", "collect1"})
        self.assertGreater(meta["cv_accuracy"], 0.7)               # each kind predicts the other in the fake data
        self.assertEqual(meta["task_transfer"], {})                # "steady" is not a focus task to hold out
        self.assertEqual(meta["steady"]["validation"], "leave-runs-out")
        clf = fm.FocusClassifier("zz-unit-test")
        self.assertEqual(clf.source, "model")

    def test_rows_keep_their_collect1_columns_on_disk(self):
        rows = fake_collect1(np.random.default_rng(5), "s1", runs=1, secs=60)
        for r in rows:
            r["fv"] = fm.FEATURE_VERSION
        path = fm.save_session("zz-unit-test", rows)
        back = fm.load_rows("zz-unit-test")
        self.assertEqual(len(back), len(rows))
        self.assertEqual([r["label"] for r in back], [r["label"] for r in rows])
        self.assertEqual({r["task"] for r in back}, {fm.STEADY_TASK})
        self.assertEqual([fm._probe_code(r["probe"]) for r in back], [fm._probe_code(r["probe"]) for r in rows])
        self.assertTrue(os.path.exists(path))


class Session(unittest.TestCase):
    """The app's own steps between the last key press and the saved rows, without its window."""

    def session(self, erratic=True, seed=0):
        rng = random.Random(seed)
        run = c1.new_run(T0, 240, 60, rng)
        n = len(run["letters"])
        cuts = run["bounds"]
        self.assertEqual((cuts[0], cuts[-1]), (0, n))
        t, rows = T0, []
        for seg, (a, b) in enumerate(zip(cuts, cuts[1:])):
            run["seg_t0"] = t
            for i in range(a, b):
                onset = t + (i - a)
                run["onsets"].append(onset)
                run["segs"].append(seg)
                wild = erratic and (i // 30) % 2 == 1
                if run["letters"][i] != st.TARGET or (wild and rng.random() < 0.5):
                    if not (wild and rng.random() < 0.1):
                        run["presses"].append(onset + min(1.2, max(0.6, rng.gauss(0.8, 0.25 if wild else 0.04))))
                rows.append({"t": onset + 1.0, "block": 0, "block_t0": t, "label": "", "artifact": 0, "warmup": 0})
            t += b - a
            if b < n:
                run["probes"].append({"t": t, "answer": 4 if (b // 30) % 2 == 1 else 1, "t_answer": t + 2})
                t += 4.0
        run["t1"] = t
        return rows, run

    def test_a_run_gets_its_letters_probes_and_labels(self):
        rows, run = self.session()
        self.assertTrue(2 <= len(run["probes"]) <= 4)
        scored = [c1.score_run(run)]
        checks = c1.label_session(rows, [run], scored)
        self.assertTrue(checks["valid"])
        labels = [r["label"] for r in rows]
        self.assertGreater(labels.count("steady"), 30)
        self.assertGreater(labels.count("unsteady"), 30)
        self.assertTrue(any(r["probe"] != "" for r in rows))
        text = c1.checks_text(checks, scored)
        self.assertIn("wrong presses on", text)
        self.assertNotIn("left out of training", text)

    def test_a_session_whose_trace_is_noise_keeps_its_rows_but_loses_its_labels(self):
        rows, run = self.session(erratic=False, seed=4)
        scored = [c1.score_run(run)]
        checks = c1.label_session(rows, [run], scored)
        self.assertFalse(checks["valid"])
        self.assertEqual({r["label"] for r in rows}, {""})
        self.assertTrue(any(r["steadiness"] != "" for r in rows))      # the trace itself is still saved
        self.assertIn("left out of training", c1.checks_text(checks, scored))


class OnDisk(unittest.TestCase):
    """relabel and train --only, which work from a person's saved sessions."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (fm.MODEL_DIR, fm.DATA_DIR, fm.CHANCE_SHUFFLES)
        fm.MODEL_DIR = fm.DATA_DIR = self.tmp.name
        fm.CHANCE_SHUFFLES = 25

    def tearDown(self):
        fm.MODEL_DIR, fm.DATA_DIR, fm.CHANCE_SHUFFLES = self.saved
        self.tmp.cleanup()

    def save(self, name, rows):
        os.makedirs(fm.user_dir("zz-unit-test"), exist_ok=True)
        path = os.path.join(fm.user_dir("zz-unit-test"), name + ".csv")
        fm._write_rows(path, [{**r, "fv": fm.FEATURE_VERSION} for r in rows], name)
        return path

    def test_training_can_keep_to_one_kind_of_session(self):
        from tests.test_focus_model import fake_session
        rng = np.random.default_rng(6)
        self.save("20260101_000000", fake_session(rng, "old", 0.0))
        self.save("20260102_000000", fake_collect1(rng, "new", offset=3.0, t0=5000))
        meta = fm.train("zz-unit-test", only="collect1")
        self.assertEqual((meta["only"], meta["n_sessions"], meta["sessions_left_out"]), ("collect1", 1, 1))
        self.assertIn("only collect1 sessions are used", fm.format_report(meta))
        self.assertEqual(fm.train("zz-unit-test")["only"], "collect1")          # the choice stays with the model
        self.assertEqual(fm.train("zz-unit-test", only="collect")["per_session"]["20260101_000000"]["kind"], "collect")
        meta = fm.train("zz-unit-test", only="all")
        self.assertEqual((meta["only"], meta["n_sessions"], meta["sessions_left_out"]), (None, 2, 0))
        with self.assertRaisesRegex(ValueError, "--only takes"):
            fm.train("zz-unit-test", only="nonsense")

    def test_asking_for_a_kind_nobody_recorded_says_so(self):
        from tests.test_focus_model import fake_session
        self.save("20260101_000000", fake_session(np.random.default_rng(7), "old", 0.0))
        with self.assertRaisesRegex(ValueError, "no training data .* in collect1 sessions"):
            fm.train("zz-unit-test", only="collect1")

    def test_relabel_rebuilds_the_labels_from_the_saved_key_presses(self):
        import json
        rows, run = Session.session(self)
        for r in rows:
            r.update({k: 0.0 for k in fm.MODEL_FEATURES}, task=fm.STEADY_TASK, sec_in_block=0, lapse=0)
        st.label_session(rows, [run], [st.score_run(run)])
        want = [r["label"] for r in rows]
        path = self.save("20260103_000000", [{**r, "label": "", "steadiness": "", "probe": ""} for r in rows])
        with open(path[:-4] + ".task.json", "w", encoding="utf-8") as fh:
            json.dump({"runs": [{**run, "letters": "".join(run["letters"])}]}, fh)
        self.save("20260101_000000", [{**r, "task": "", "label": "relax"} for r in rows[:5]])   # no .task.json: skipped
        (session, before, after, checks, _), = st.relabel("zz-unit-test")
        self.assertEqual(session, "20260103_000000")
        self.assertEqual(before["-"], len(rows))
        self.assertEqual((after["steady"], after["unsteady"]), (want.count("steady"), want.count("unsteady")))
        self.assertTrue(checks["valid"])
        back = [r for r in fm.load_rows("zz-unit-test") if r["session"] == session]
        self.assertEqual([r["label"] for r in back], want)
        with open(path[:-4] + ".task.json", encoding="utf-8") as fh:
            self.assertIn("relabelled", json.load(fh))


class Breathe(unittest.TestCase):
    def test_six_breaths_a_minute_is_four_seconds_in_and_six_out(self):
        from xm20.apps import breathe as b
        self.assertEqual(b.breath(0.0), (0.0, "in"))
        self.assertAlmostEqual(b.breath(2.0)[0], 0.5)
        self.assertEqual(b.breath(3.99)[1], "in")
        full, way = b.breath(4.0)
        self.assertAlmostEqual(full, 1.0)
        self.assertEqual(way, "out")
        self.assertAlmostEqual(b.breath(7.0)[0], 0.5)
        self.assertAlmostEqual(b.breath(10.0)[0], 0.0)                 # the next breath starts
        self.assertAlmostEqual(b.breath(6.0, rate=5.0)[0], b.breath(5.0, rate=6.0)[0])   # the same point of a 12 s breath

    def test_a_break_is_logged(self):
        import csv
        from xm20.apps import breathe as b
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "log.csv")
            b.log_break(4.0, 6.0, 2, 4, user="zz", path=path)
            b.log_break(1.5, 5.5, None, None, user="zz", path=path)
            with open(path, newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
        self.assertEqual([(r["minutes"], r["calm_before"], r["calm_after"]) for r in rows], [("4.0", "2", "4"), ("1.5", "", "")])


if __name__ == "__main__":
    unittest.main()
