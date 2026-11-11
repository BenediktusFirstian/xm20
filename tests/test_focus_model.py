"""Tests for the focus model: session re-centring, L1 logistic training and the live classifier (no band).

    python -m unittest discover tests
"""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import focus_model as fm


def fake_session(rng, session, offset, n_blocks=8, secs=25, t0=0.0):
    """Rows like collect writes: alternating relax / focus blocks. Focus lowers 'hf' (as in real data); every
    feature of the whole session is shifted by `offset`, like a change in electrode contact between days."""
    rows = []
    for b in range(n_blocks):
        label = "focus" if b % 2 else "relax"
        for s in range(secs):
            r = {k: float(rng.normal()) + offset for k in fm.MODEL_FEATURES}
            r["hf"] += -1.0 if label == "focus" else 1.0
            r["attention"] = float(rng.uniform(0, 100))
            r.update(t=t0 + b * secs + s, session=session, block=b, label=label, artifact=0, warmup=0)
            rows.append(r)
    return rows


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

    def train(self, name="zz-unit-test"):
        rng = np.random.default_rng(2)
        rows = fake_session(rng, "s1", 0.0) + fake_session(rng, "s2", 4.0, t0=1000)
        clean = fm.clean_rows(rows)
        blocks = np.array([f"{r['session']}#{int(r['block'])}" for r in clean])
        return fm._fit_and_save(name, rows, clean, cv_groups=blocks, blocks=blocks,
                                extra={"validation": "leave-blocks-out"})

    def test_trains_a_current_sparse_model_despite_a_session_offset(self):
        meta = self.train()
        self.assertTrue(fm.is_current(meta))
        self.assertGreater(meta["cv_accuracy"], 0.75)     # the fake data allows about 84% per second
        weights = dict(meta["weights"])
        self.assertLess(weights["hf"], 0)                 # less roughness pushes towards focus
        self.assertLess(len(weights), len(fm.MODEL_FEATURES))
        self.assertIn("weights", json.load(open(fm.meta_path("zz-unit-test"), encoding="utf-8")))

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
        self.assertGreater(((p >= 0.5) == lab).mean(), 0.7)   # the fake data allows about 84%

    def test_old_svm_model_is_not_used(self):
        self.train()
        meta = json.load(open(fm.meta_path("zz-unit-test"), encoding="utf-8"))
        del meta["model"]                                 # what an SVM-era model file looks like
        with open(fm.meta_path("zz-unit-test"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
        clf = fm.FocusClassifier("zz-unit-test")
        self.assertNotEqual(clf.source, "model")
        self.assertIn("old SVM", clf.reason)


if __name__ == "__main__":
    unittest.main()
