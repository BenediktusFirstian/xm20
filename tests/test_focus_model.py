"""Tests for the focus features, the SVM training, raw-EEG replay and the live classifier (no band).

    python -m unittest discover tests
"""
import json
import math
import os
import random
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import features as ft
from xm20 import focus_model as fm
from xm20.stream import FS, XM20Stream


def fake_session(rng, session, offset, n_blocks=8, secs=25, t0=0.0):
    """Feature rows like collect writes: alternating relax / focus blocks. Focus lowers 'muscle' and raises
    'engage'; every feature of the whole session is shifted by `offset`, like a change in contact between days."""
    rows = []
    for b in range(n_blocks):
        label = "focus" if b % 2 else "relax"
        for s in range(secs):
            r = {k: float(rng.normal()) + offset for k in fm.MODEL_FEATURES}
            r["muscle"] += -1.0 if label == "focus" else 1.0
            r["engage"] += 0.5 if label == "focus" else -0.5
            r["attention"] = float(rng.uniform(0, 100))
            r.update(t=t0 + b * secs + s, session=session, block=b, label=label, artifact=0, warmup=0)
            rows.append(r)
    return rows


def fake_eeg(rng, seconds, focus, t0, blinks=()):
    """Raw samples [(t, value)]: alpha-heavy when relaxed, beta-heavy when focus(t); a big blink at each time in
    `blinks`."""
    out = []
    for n in range(int(seconds * FS)):
        t = t0 + n / FS
        a, b = (10, 24) if focus(t) else (25, 12)
        v = a * math.sin(2 * math.pi * 10 * t) + b * math.sin(2 * math.pi * 20 * t) + rng.gauss(0, 12)
        for bt in blinks:
            if bt <= t < bt + 0.3:
                v += 450 * math.sin(math.pi * (t - bt) / 0.3)
        out.append((t, int(v)))
    return out


def feed(stream, samples, until):
    """Push every sample up to time `until` into the stream (its detector runs as on the band)."""
    while feed.i < len(samples) and samples[feed.i][0] <= until:
        stream._on_raw(*samples[feed.i])
        feed.i += 1


class Features(unittest.TestCase):
    def setUp(self):
        self.f = np.arange(0, 64.5, 0.5)

    def test_aperiodic_fit_recovers_the_slope_and_ignores_the_alpha_peak(self):
        P = 10 ** 2.0 * np.maximum(self.f, 0.5) ** -1.5
        P = P * (1 + 4 * np.exp(-((self.f - 10) ** 2) / 2))          # a strong alpha peak at 10 Hz
        exponent, offset = ft.aperiodic(self.f, P)
        self.assertAlmostEqual(exponent, 1.5, places=2)
        self.assertAlmostEqual(offset, 2.0, places=2)
        per = ft.periodic(self.f, P, exponent, offset)
        self.assertGreater(per["alpha"], 0.2)                          # the peak stands above the line
        self.assertAlmostEqual(per["theta"], 0.0, delta=0.05)          # nothing but the line here

    def test_hjorth_of_a_pure_sine(self):
        t = np.arange(2 * FS) / FS
        mobility, complexity = ft.hjorth(*ft.spectrum(np.sin(2 * math.pi * 12 * t)))
        self.assertAlmostEqual(mobility, 12, delta=0.5)                 # mobility is about the frequency
        self.assertAlmostEqual(complexity, 1.0, delta=0.05)             # a sine is as simple as it gets

    def test_slow_spectrum_skips_spectra_that_touch_a_blink(self):
        ts = np.arange(8 * FS) / FS
        v = np.sin(2 * math.pi * 10 * ts) * 20
        _, _, n_all = ft.slow_spectrum(ts, v)
        _, _, n_some = ft.slow_spectrum(ts, v, bad=[(5.0, 5.3)])
        self.assertEqual(n_all, 13)                                    # 2 s spectra every 0.5 s over 8 s
        self.assertLess(n_some, n_all)
        self.assertGreater(n_some, 0)

    def test_muscle_leaves_masked_samples_out(self):
        ts = np.arange(2 * FS) / FS
        quiet = np.random.default_rng(0).normal(0, 10, len(ts))
        bump = quiet + 450 * np.where((ts >= 1.0) & (ts < 1.3), np.sin(math.pi * (ts - 1.0) / 0.3), 0)
        keep = ft.clean_mask(ts, [(0.9, 1.4)])
        self.assertFalse(keep[int(1.1 * FS)])
        self.assertTrue(keep[int(0.5 * FS)])
        self.assertAlmostEqual(ft.muscle(bump, keep), ft.muscle(quiet, keep), places=9)
        self.assertGreater(ft.muscle(bump), ft.muscle(bump, keep))     # unmasked, the bump's slopes add roughness


class ExtractRow(unittest.TestCase):
    def rows(self, blinks, times, seconds=24):
        """extract_row at each time, from the same noise with or without blinks."""
        samples = fake_eeg(random.Random(0), seconds, lambda t: False, 1000.0, blinks=blinks)
        s = XM20Stream(sim=True)
        s.latest.update(poorSignal=0, attention=50, meditation=50)
        feed.i = 0
        out = []
        for t in times:
            feed(s, samples, t)
            out.append(fm.extract_row(s, t))
        return out, s

    def test_a_blink_is_cut_out_instead_of_costing_the_second(self):
        (row,), s = self.rows([1015.0], [1016.5])       # the blink sits inside the last 2 s
        self.assertTrue(s.blink_times, "the stream's detector should have caught the blink")
        self.assertEqual(row["blink"], 1)               # still logged
        self.assertEqual(row["artifact"], 0)            # but the second is kept
        self.assertEqual(row["fv"], fm.FEATURE_VERSION)
        (clean,), _ = self.rows([], [1016.5])           # the same signal with no blink in it
        for k in fm.MODEL_FEATURES:
            self.assertAlmostEqual(row[k], clean[k], delta=0.25 * abs(clean[k]) + 0.1, msg=k)
        self.assertAlmostEqual(row["muscle"], clean["muscle"], delta=0.02)   # the blink's sides are not muscle

    def test_without_blinks_the_fast_features_are_the_last_2s(self):
        (row,), s = self.rows([], [1016.5])
        v = np.array([x for _, x in list(s.raw)[-2 * FS:]], dtype=float)
        mobility, complexity = ft.hjorth(*ft.spectrum(v))
        self.assertAlmostEqual(row["mobility"], mobility, places=9)
        self.assertAlmostEqual(row["complexity"], complexity, places=9)
        self.assertAlmostEqual(row["muscle"], ft.muscle(v), places=9)

    def test_constant_blinking_still_marks_the_second(self):
        blinks = [1008.0 + 1.5 * i for i in range(10)]   # one every 1.5 s: no clean 2 s stretch anywhere
        (row,), _ = self.rows(blinks, [1021.0])
        self.assertLess(row["slow_clean"], fm.SLOW_CLEAN_MIN)
        self.assertEqual(row["artifact"], 1)

    def test_resting_blink_rate_keeps_most_seconds(self):
        blinks = [1003.0 + 3.5 * i for i in range(6)]    # about 17 a minute
        rows, s = self.rows(blinks, [1010.0 + i for i in range(13)])
        self.assertGreaterEqual(len(s.blink_times), 5)
        kept = sum(1 for r in rows if not r["artifact"])
        self.assertGreaterEqual(kept, 11)                # the old rule (any blink in the 2 s window) kept about half

    def test_since_keeps_the_slow_window_inside_the_block(self):
        rng = random.Random(1)
        samples = fake_eeg(rng, 20, lambda t: t >= 1010.0, 1000.0)    # relax, then focus from t = 1010
        s = XM20Stream(sim=True)
        s.latest.update(poorSignal=0)
        feed.i = 0
        feed(s, samples, 1013.0)
        mixed = fm.extract_row(s, 1013.0)
        inside = fm.extract_row(s, 1013.0, since=1010.0)
        self.assertGreater(inside["engage"], mixed["engage"])          # no alpha-heavy relax seconds mixed in


class RawReplay(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = fm.DATA_DIR
        fm.DATA_DIR = self.tmp.name

    def tearDown(self):
        fm.DATA_DIR = self.saved
        self.tmp.cleanup()

    def record(self):
        """A short collect-like session: rows extracted live, plus the raw EEG they came from."""
        rng = random.Random(2)
        starts, labels = [1010.0, 1025.0], ["relax", "focus"]
        samples = fake_eeg(rng, 40, lambda t: t >= 1025.0, 1000.0, blinks=[1013.0, 1031.5])
        s = XM20Stream(sim=True)
        s.latest.update(poorSignal=0, attention=40, meditation=60)
        feed.i = 0
        rows = []
        for b, (t0, lab) in enumerate(zip(starts, labels)):
            for sec in range(1, 13):
                feed(s, samples, t0 + sec)
                r = fm.extract_row(s, t0 + sec, since=t0)
                r.update(block=b, block_t0=t0, label=lab, task="", sec_in_block=sec, warmup=int(sec < 3), lapse=0)
                rows.append(r)
        return rows, samples

    def test_replaying_the_raw_eeg_rebuilds_the_same_rows(self):
        rows, samples = self.record()
        path = fm.save_session("zz-unit-test", rows, raw=samples, esense=[(1000.0, 0, 40, 60)])
        again = fm.rows_from_raw(fm._read_rows(path), fm.raw_path(path))
        self.assertEqual(len(again), len(rows))
        for a, b in zip(rows, again):
            for k in fm.MODEL_FEATURES:
                self.assertAlmostEqual(a[k], b[k], places=6)
            self.assertEqual(a["artifact"], b["artifact"])
            self.assertEqual(a["label"], b["label"])

    def test_old_feature_sessions_are_recomputed_from_raw(self):
        rows, samples = self.record()
        path = fm.save_session("zz-unit-test", rows, raw=samples, esense=[(1000.0, 0, 40, 60)])
        for r in rows:                                 # pretend the file was written by an older feature set
            r["fv"] = 1
            r["exponent"] = -99.0
        fm._write_rows(path, rows, os.path.basename(path)[:-4])
        loaded = fm.load_rows("zz-unit-test")
        self.assertEqual(len(loaded), len(rows))
        self.assertTrue(all(r["fv"] == fm.FEATURE_VERSION and r["exponent"] != -99.0 for r in loaded))

    def test_old_sessions_without_raw_are_skipped_and_named(self):
        rows, _ = self.record()
        path = fm.save_session("zz-unit-test", [{**r, "fv": 1} for r in rows])
        skipped = []
        self.assertEqual(fm.load_rows("zz-unit-test", skipped), [])
        self.assertEqual(skipped, [os.path.basename(path)])


class Centring(unittest.TestCase):
    def test_centre_by_session_gives_each_session_mean_0_sd_1(self):
        rng = np.random.default_rng(0)
        X = np.vstack([rng.normal(5, 2, (50, 3)), rng.normal(-3, 0.5, (40, 3))])
        sessions = np.array(["a"] * 50 + ["b"] * 40)
        Z = fm.centre_by_session(X, sessions)
        for s in ("a", "b"):
            np.testing.assert_allclose(Z[sessions == s].mean(0), 0, atol=1e-9)
            np.testing.assert_allclose(Z[sessions == s].std(0), 1, atol=1e-9)

    def test_constant_feature_does_not_blow_up(self):
        Z = fm.centre_by_session(np.ones((10, 2)), np.array(["a"] * 10))
        self.assertTrue(np.all(Z == 0))

    def test_live_centring_starts_at_the_prior_and_moves_to_the_session(self):
        c = fm.SessionCentring([0.0, 0.0], [1.0, 1.0], tau_s=900, prior_s=5)
        self.assertEqual(c.weight(), 0)
        np.testing.assert_allclose(c.transform([[1.0, 2.0]]), [[1.0, 2.0]])
        rng = np.random.default_rng(1)
        for _ in range(900):
            c.observe(rng.normal(10, 2, 2))
        self.assertGreater(c.weight(), 0.99)
        z = c.transform([[10.0, 10.0]])[0]            # the session's own mean is now close to the middle
        self.assertTrue(np.all(np.abs(z) < 1.0))

    def test_frozen_centring_does_not_learn(self):
        c = fm.SessionCentring([0.0], [1.0])
        c.frozen = True
        for _ in range(100):
            c.observe([50.0])
        self.assertEqual(c.seen, 0)
        np.testing.assert_allclose(c.transform([[50.0]]), [[50.0]])


class Training(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_dir = fm.MODEL_DIR
        fm.MODEL_DIR = self.tmp.name                  # never touch the real models/

    def tearDown(self):
        fm.MODEL_DIR = self.saved_dir
        self.tmp.cleanup()

    def train(self, name="zz-unit-test", two_sessions=True):
        rng = np.random.default_rng(2)
        rows = fake_session(rng, "s1", 0.0)
        if two_sessions:
            rows += fake_session(rng, "s2", 4.0, t0=1000)
        clean = fm.clean_rows(rows)
        blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
        sessions = np.array([r["session"] for r in clean])
        groups, validation = (sessions, "leave-one-session-out") if two_sessions else (blocks, "leave-blocks-out")
        return fm._fit_and_save(name, rows, clean, cv_groups=groups, blocks=blocks, extra={"validation": validation})

    def test_trains_a_current_usable_svm_despite_a_session_offset(self):
        meta = self.train()
        self.assertTrue(fm.is_current(meta))
        self.assertIn("rbf-svm", meta["model"])
        self.assertEqual(meta["validation"], "leave-one-session-out")
        self.assertGreater(meta["cv_accuracy"], 0.75)        # trained on one day, tested on the other
        self.assertIsNotNone(meta["blocks_accuracy"])         # the same-day score is reported beside it
        self.assertTrue(meta["usable"])
        top = dict(meta["top_features"])
        self.assertLess(top["muscle"], 0)                     # less muscle when focused, as in the fake data
        self.assertIn("top_features", fm.load_meta("zz-unit-test"))

    def test_reports_the_score_without_muscle(self):
        meta = self.train()
        self.assertLess(meta["no_muscle_accuracy"], meta["cv_accuracy"])     # muscle carries the fake data
        self.assertEqual(meta["task_transfer"], {})                         # the fake rows name no focus task
        self.assertIn("without the muscle feature", fm.format_report(meta))

    def test_task_transfer_catches_a_model_that_only_knows_one_task(self):
        # relax sits at 0, task "a" at +3 and task "b" at -3 on the one feature: each task is easy to tell from
        # relax, but a model shown only one of them puts the other on the relax side.
        rng = np.random.default_rng(4)
        tasks = np.array((["", "a", "", "b"] * 2) * 2).repeat(20)
        y = (tasks != "").astype(int)
        X = rng.normal(0, 0.5, (len(y), 1)) + np.where(tasks == "a", 3.0, np.where(tasks == "b", -3.0, 0.0))[:, None]
        half = len(y) // 2
        splits = [(np.arange(half, len(y)), np.arange(half)), (np.arange(half), np.arange(half, len(y)))]
        from sklearn.model_selection import cross_val_predict
        pred = cross_val_predict(fm.make_pipeline_svm(), X, y, cv=splits)
        out = fm.task_transfer(X, y, tasks, pred, splits)
        self.assertEqual(sorted(out), ["a", "b"])
        for v in out.values():
            self.assertGreater(v["with_task"], 0.9)
            self.assertLess(v["acc"], 0.6)

    def test_one_session_is_validated_on_held_out_blocks(self):
        meta = self.train(two_sessions=False)
        self.assertIsNone(meta["blocks_accuracy"])
        self.assertIn("leave-blocks-out", meta["validation"])

    def test_live_classifier_recentres_a_new_shifted_session(self):
        self.train()
        clf = fm.FocusClassifier("zz-unit-test")
        self.assertEqual(clf.source, "model")
        self.assertIsNotNone(clf.centring)
        new = fake_session(np.random.default_rng(3), "s3", -6.0, n_blocks=12, t0=5000)
        p = []
        for r in new:
            clf.update(r)
            p.append(clf.p_raw)
        p, lab = np.array(p[150:]), np.array([r["label"] == "focus" for r in new[150:]])
        self.assertTrue(np.all((p >= 0) & (p <= 1)))
        self.assertGreater(((p >= 0.5) == lab).mean(), 0.7)

    def test_a_model_from_an_older_version_is_not_used(self):
        self.train()
        meta = fm.load_meta("zz-unit-test")
        meta["model"] = "l1-logistic, session z-scored"           # what the 2026-11-11 morning model said
        with open(fm.meta_path("zz-unit-test"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
        clf = fm.FocusClassifier("zz-unit-test")
        self.assertEqual(clf.source, "attention")                 # no shared model in the temporary folder
        self.assertIn("older version", clf.reason)


class SimulatedSessions(unittest.TestCase):
    """A session recorded from a made-up signal must never enter a real person's model, nor the shared one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = fm.DATA_DIR, fm.MODEL_DIR
        fm.DATA_DIR = os.path.join(self.tmp.name, "focus")       # never the real data/ and models/
        fm.MODEL_DIR = os.path.join(self.tmp.name, "models")
        os.makedirs(fm.DATA_DIR)
        os.makedirs(fm.MODEL_DIR)
        self.rng = np.random.default_rng(3)

    def tearDown(self):
        fm.DATA_DIR, fm.MODEL_DIR = self.saved
        self.tmp.cleanup()

    def session(self, user, name, sim=None, t0=0.0):
        """A saved session. sim: "file" marks it with its .sim file, "list" in the sessions list (the old way)."""
        os.makedirs(fm.user_dir(user), exist_ok=True)
        path = os.path.join(fm.user_dir(user), name + ".csv")
        rows = [{**r, "fv": fm.FEATURE_VERSION} for r in fake_session(self.rng, name, 0.0, t0=t0)]
        fm._write_rows(path, rows, name)
        if sim == "file":
            open(fm.sim_marker(path), "w").close()
        with open(os.path.join(fm.DATA_DIR, "sessions.csv"), "a", newline="", encoding="utf-8") as fh:
            if fh.tell() == 0:
                fh.write("session,user,sim\n")
            fh.write(f"{name},{user},{int(sim == 'list')}\n")
        return path

    def names(self, paths):
        return [os.path.basename(p)[:-4] for p in paths]

    def test_a_real_persons_simulated_sessions_are_left_out_of_training(self):
        self.session("Anna", "d1")
        self.session("Anna", "d2", t0=1000)
        self.session("Anna", "fake1", sim="file", t0=2000)
        self.session("Anna", "fake2", sim="list", t0=3000)
        self.assertEqual(self.names(fm.simulated_sessions("Anna")), ["fake1", "fake2"])
        self.assertEqual(self.names(fm.list_sessions("Anna")), ["d1", "d2"])
        self.assertEqual({r["session"] for r in fm.load_rows("Anna")}, {"d1", "d2"})
        meta = fm.train("Anna")
        self.assertEqual((meta["n_sessions"], meta["simulated_left_out"]), (2, 2))
        self.assertEqual(sorted(meta["per_session"]), ["d1", "d2"])
        self.assertIn("left out: 2 simulated session(s)", fm.format_report(meta))

    def test_the_mark_in_the_list_belongs_to_one_person(self):
        self.session("Anna", "same")
        self.session("Budi", "same", sim="list")
        self.assertEqual(fm.simulated_sessions("Anna"), [])
        self.assertEqual(self.names(fm.simulated_sessions("Budi")), ["same"])

    def test_a_name_with_nothing_but_simulated_sessions_gets_no_model(self):
        self.session("simtest", "fake1", sim="file")
        self.session("simtest", "fake2", sim="file", t0=1000)
        self.assertEqual(fm.list_sessions("simtest"), [])
        self.assertEqual(fm.load_rows("simtest"), [])
        with self.assertRaises(ValueError) as e:
            fm.train("simtest")
        self.assertIn(fm.ONLY_SIMULATED, str(e.exception))
        self.assertIsNone(fm.load_meta("simtest"))
        self.assertEqual(os.listdir(fm.MODEL_DIR), [])           # nothing was written
        self.session("simtest", "real", t0=2000)                # sessions from the band are used as ever
        self.session("simtest", "real2", t0=3000)
        self.assertEqual(self.names(fm.list_sessions("simtest")), ["real", "real2"])
        self.assertEqual(fm.train("simtest")["simulated_left_out"], 2)

    def test_the_shared_model_never_pools_a_simulated_session(self):
        self.session("Anna", "d1")
        self.session("Anna", "fake", sim="file", t0=1000)
        self.session("simtest", "fake1", sim="file")
        meta = fm.train_shared()
        self.assertEqual(meta["people"], ["Anna"])
        self.assertEqual(meta["n_sessions"], 1)

    def test_save_session_marks_it(self):
        rows = [{**r, "fv": fm.FEATURE_VERSION} for r in fake_session(self.rng, "x", 0.0)]
        path = fm.save_session("Anna", rows, sim=True)
        self.assertTrue(os.path.exists(fm.sim_marker(path)))
        self.assertEqual(fm.simulated_sessions("Anna"), [path])
        self.assertEqual(fm.list_sessions("Anna"), [])


class LiveLevels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_dir = fm.MODEL_DIR
        fm.MODEL_DIR = self.tmp.name
        self.clf = fm.FocusClassifier("zz-nobody")                   # no model: the band's attention score
        self.clf.ema = 1.0                                           # no smoothing, so the test drives p directly
        self.t = 0

    def tearDown(self):
        fm.MODEL_DIR = self.saved_dir
        self.tmp.cleanup()

    def step(self, attention, artifact=0, n=1):
        for _ in range(n):
            self.t += 1
            self.clf.update({"t": self.t, "attention": attention, "artifact": artifact})

    def test_no_model_falls_back_to_the_attention_score(self):
        self.assertEqual(self.clf.source, "attention")
        self.step(70)
        self.assertAlmostEqual(self.clf.p, 0.70)

    def test_quick_to_rise_slow_to_fall(self):
        self.step(65, n=5)
        self.assertEqual(self.clf.level, "focused")
        self.step(20, n=fm.LEVEL_DWELL_DOWN - 1)                       # a short dip is not called distraction
        self.assertEqual(self.clf.level, "focused")
        self.step(20, n=1)
        self.assertEqual(self.clf.level, "much distracted")
        self.step(65, n=fm.LEVEL_DWELL_UP)                             # coming back is shown quickly
        self.assertEqual(self.clf.level, "focused")

    def test_leniency_lowers_the_thresholds(self):
        self.assertEqual([thr for _, thr in fm.LEVELS], [0.0, 0.275, 0.525, 0.775])
        self.step(53, n=3)                                             # under the old 0.55 line, over the new one
        self.assertEqual(self.clf.level, "focused")

    def test_a_noisy_minute_gives_no_level(self):
        self.step(65, n=5)
        self.step(65, artifact=1, n=60)                                # a minute of artifacts
        self.assertTrue(self.clf.noisy)
        self.assertEqual(self.clf.level, "unknown")
        self.step(65, n=fm.CLEAN_MIN)                                  # clean seconds return
        self.assertFalse(self.clf.noisy)
        self.assertEqual(self.clf.level, "focused")


class WeakContact(unittest.TestCase):
    """A weak electrode contact lets mains hum in and makes the band report poorSignal 200. The hum is filtered
    out of every sample and the contact is judged from the signal itself."""

    def stream(self, hum=0.0, noise=12.0, seconds=12, clip_at=None, sig=200):
        rng = random.Random(3)
        s = XM20Stream(sim=True)
        s.latest.update(poorSignal=sig, attention=0, meditation=0)
        for n in range(int(seconds * FS)):
            t = 1000.0 + n / FS
            v = (25 * math.sin(2 * math.pi * 10 * t) + rng.gauss(0, noise)
                 + hum * math.sin(2 * math.pi * 50 * t) + 0.2 * hum * math.sin(2 * math.pi * 100 * t))
            if clip_at is not None and abs(t - clip_at) < 0.01:
                v = 2047
            s._on_raw(t, int(max(-2048, min(2047, v))))
        return s, 1000.0 + seconds

    def test_notch_frequencies_fold_the_third_harmonic_and_stay_out_of_the_eeg_range(self):
        from xm20.stream import notch_frequencies
        self.assertEqual(notch_frequencies(50.0, 256), [50.0, 100.0, 106.0])
        self.assertTrue(all(f > 25 for f in notch_frequencies(60.0, 256)))

    def test_hum_is_removed_and_the_eeg_range_is_untouched(self):
        clean, _ = self.stream(hum=0.0)
        hummy, _ = self.stream(hum=160.0)                  # the same noise and alpha, plus hum 6 times as large
        a = np.array([v for _, v in list(clean.raw)[-4 * FS:]])
        b = np.array([v for _, v in list(hummy.raw)[-4 * FS:]])
        raw_in = np.array([v for _, v in list(hummy.raw_in)[-4 * FS:]])
        self.assertGreater(raw_in.std(), 100)              # what the band sent is mostly hum
        self.assertLess(abs(b.std() / a.std() - 1), 0.1)   # what the apps see is not
        f, A = ft.spectrum(a)
        _, B = ft.spectrum(b)
        eeg = (f >= 3) & (f <= 25)
        self.assertLess(abs(B[eeg].sum() / A[eeg].sum() - 1), 0.05)

    def test_contact_is_judged_from_the_signal_not_the_bands_flag(self):
        good, t = self.stream(hum=5.0, sig=0)
        self.assertEqual(good.contact(t)[0], "good")
        weak, t = self.stream(hum=160.0, sig=200)          # the band says "off skin"
        state, hum = weak.contact(t)
        self.assertEqual(state, "weak")
        self.assertGreater(hum, 80)
        row = fm.extract_row(weak, t)
        self.assertEqual(row["signal"], 200)               # still logged
        self.assertFalse(row["artifact"])                  # but the second is used
        off, t = self.stream(hum=160.0, noise=400.0, sig=200)     # nothing but large noise
        self.assertEqual(off.contact(t)[0], "off")
        self.assertTrue(fm.extract_row(off, t)["artifact"])

    def test_samples_at_the_bands_limit_spoil_the_second(self):
        s, t = self.stream(hum=5.0, clip_at=1011.5, sig=0)
        self.assertEqual(s.contact(t)[0], "off")
        row = fm.extract_row(s, t)
        self.assertTrue(row["clip"] and row["artifact"])

    def test_weak_contact_features_match_the_clean_ones(self):
        clean, t = self.stream(hum=0.0)
        hummy, _ = self.stream(hum=160.0)
        a, b = fm.extract_row(clean, t), fm.extract_row(hummy, t)
        for k in ("theta", "alpha", "beta", "engage", "exponent"):
            self.assertAlmostEqual(a[k], b[k], delta=0.05, msg=k)
        self.assertAlmostEqual(a["muscle"], b["muscle"], delta=0.1)     # unfiltered, the hum is all "muscle"


if __name__ == "__main__":
    unittest.main()
