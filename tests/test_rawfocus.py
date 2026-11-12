"""Tests for the no-calibration focus estimate (xm20/rawfocus.py). No band, no model files."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import focus_model as fm
from xm20.rawfocus import RawFocus, RunningStats, WARMUP_S


def rows(rng, labels, block_s=30, shift=0.0):
    """One row a second in blocks of block_s: focus raises theta and alpha and lowers offset and muscle.
    shift moves every feature, the way a different person or band position would."""
    out, t = [], 1000.0
    for label in labels:
        up = 1.0 if label == "focus" else -1.0
        for _ in range(block_s):
            r = {k: float(rng.normal(0, 0.5)) + shift for k in fm.MODEL_FEATURES}
            for k, sign in (("theta", 1), ("alpha", 1), ("offset", -1), ("muscle", -1)):
                r[k] += sign * up * 0.6
            r.update(t=t, artifact=0, attention=50.0, label=label)
            out.append(r)
            t += 1.0
    return out


class TestRunningStats(unittest.TestCase):
    def test_matches_plain_mean_and_variance(self):
        rng = np.random.default_rng(0)
        X = rng.normal(3.0, 2.0, size=(200, 2))
        st = RunningStats(tau_s=10_000)
        for x in X:
            st.observe(x)
        np.testing.assert_allclose(st.mean, X.mean(axis=0), rtol=2e-3)     # tau makes it very slightly recency-weighted
        np.testing.assert_allclose(st.var, X.var(axis=0), rtol=0.02)


class TestRawFocus(unittest.TestCase):
    def test_silent_during_warmup(self):
        est = RawFocus()
        for r in rows(np.random.default_rng(1), ["relax"])[:WARMUP_S - 1]:
            self.assertIsNone(est.update(r))
        self.assertTrue(est.warming)
        self.assertEqual(est.level, "unknown")

    def test_artifacts_do_not_count_towards_warmup(self):
        est = RawFocus()
        for r in rows(np.random.default_rng(2), ["relax", "focus"]):
            est.update({**r, "artifact": 1})
        self.assertTrue(est.warming)
        self.assertEqual(est.stats.seen, 0)

    def separation(self, shift):
        est = RawFocus()
        p = {"focus": [], "relax": []}
        for r in rows(np.random.default_rng(3), ["relax", "focus"] * 4, shift=shift):
            if est.update(r) is not None:
                p[r["label"]].append(est.p_raw)
        return float(np.mean(p["focus"])), float(np.mean(p["relax"]))

    def test_separates_the_states_without_any_training(self):
        focus, relax = self.separation(0.0)
        self.assertGreater(focus, 0.7)
        self.assertLess(relax, 0.3)

    def test_does_not_care_about_a_persons_absolute_levels(self):
        a, b = self.separation(0.0), self.separation(25.0)       # same session, every feature 25 units higher
        np.testing.assert_allclose(a, b, atol=1e-6)

    def test_levels_follow_like_the_classifier(self):
        est = RawFocus()
        for r in rows(np.random.default_rng(4), ["relax", "focus", "relax", "focus"]):
            est.update(r)
        self.assertEqual(est.state, "focused")
        self.assertIn(est.level, ("focused", "deep focus"))

    def test_frozen_stops_learning(self):
        est = RawFocus()
        data = rows(np.random.default_rng(5), ["relax", "focus", "relax"])
        for r in data[:60]:
            est.update(r)
        seen = est.stats.seen
        est.frozen = True
        for r in data[60:]:
            est.update(r)
        self.assertEqual(est.stats.seen, seen)


if __name__ == "__main__":
    unittest.main()
