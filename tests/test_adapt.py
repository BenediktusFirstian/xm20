"""State-machine tests for xm20/apps/adapt.py with a fake clock (time is passed in, so hours run in milliseconds).

    python -m unittest discover tests        (or: python -m pytest tests, if pytest is installed)
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20.apps.adapt import (CONFIG, SCENARIOS, Adapter, DryRunEnvironment, FocusStateMachine, LOW, NEUTRAL,
                             FOCUSED, UNKNOWN, max_per_hour, run_series, scenario_series)


def feed(ad, t0, seconds, score, valid=True):
    """Feed one window per second from t0; returns (end time, transitions, actions)."""
    trans, acts, t = [], [], t0
    for _ in range(int(seconds)):
        tr, act = ad.step(t, score, valid)
        trans += tr
        if act:
            acts.append(act)
        t += 1.0
    return t, trans, acts


class Scenarios(unittest.TestCase):
    def test_every_scenario_meets_its_expectation(self):
        for name, sc in SCENARIOS.items():
            with self.subTest(scenario=name):
                _, actions = run_series(scenario_series(name))
                self.assertLessEqual(max_per_hour(actions), CONFIG["max_changes_per_hour"])
                if sc["expect"] is not None:
                    self.assertEqual([a[2] for a in actions], sc["expect"])

    def test_noisy_scenario_holds_for_other_seeds(self):
        for seed in range(10):
            with self.subTest(seed=seed):
                _, actions = run_series(scenario_series("noisy", seed=seed))
                self.assertEqual([a[2] for a in actions], ["low_focus", "default"])

    def test_no_change_is_reversed_almost_at_once(self):
        """A held-back warm-up must not fire while focus is already recovering (it would undo itself)."""
        _, actions = run_series(scenario_series("cycles"))
        for a, b in zip(actions, actions[1:]):
            self.assertGreaterEqual(b[0] - a[0], CONFIG["dwell_s"])


class Smoothing(unittest.TestCase):
    def test_invalid_windows_do_not_move_the_estimate(self):
        sm = FocusStateMachine(CONFIG, 0)
        for t in range(60):
            sm.update(t, 0.5, True)
        before = sm.smooth
        for t in range(60, 80):
            sm.update(t, 0.0, False)
        self.assertEqual(sm.smooth, before)

    def test_time_constant(self):
        sm = FocusStateMachine(CONFIG, 0)
        sm.update(0, 1.0, True)
        for t in range(1, 61):
            sm.update(t, 0.0, True)
        self.assertAlmostEqual(sm.smooth, 0.3679, delta=0.01)       # e^-1 after one time constant


class Dwell(unittest.TestCase):
    def test_interrupted_candidate_starts_over(self):
        ad = Adapter(CONFIG, 0)
        t, _, _ = feed(ad, 0, 60, 0.5)
        t, _, acts = feed(ad, t, 170, 0.1)          # EMA falls below 0.35 part-way through
        t, _, acts2 = feed(ad, t, 120, 0.9)         # recovers before the 3 min dwell completes
        self.assertEqual(acts + acts2, [])
        self.assertEqual(ad.sm.state, NEUTRAL)

    def test_sustained_low_changes_once(self):
        ad = Adapter(CONFIG, 0)
        _, trans, acts = feed(ad, 0, 1800, 0.1)
        self.assertEqual([a[2] for a in acts], ["low_focus"])
        self.assertEqual([(a, b) for _, a, b, _, _ in trans], [(NEUTRAL, LOW)])


class Governor(unittest.TestCase):
    def test_return_to_default_skips_cooldown(self):
        ad = Adapter(CONFIG, 0)
        t, _, acts = feed(ad, 0, 200, 0.1)         # warm at 3:00
        t, _, acts2 = feed(ad, t, 300, 0.9)        # back well inside the 10 min cooldown
        self.assertEqual([a[2] for a in acts + acts2], ["low_focus", "default"])
        self.assertLess(acts2[0][0] - acts[0][0], CONFIG["cooldown_s"])

    def test_away_respects_cooldown(self):
        ad = Adapter(CONFIG, 0)
        t, _, a1 = feed(ad, 0, 200, 0.1)           # warm at 3:00
        t, _, a2 = feed(ad, t, 250, 0.9)           # back
        t, _, a3 = feed(ad, t, 600, 0.1)           # low again: must wait for 10 min after the last change
        acts = a1 + a2 + a3
        self.assertEqual([a[2] for a in acts], ["low_focus", "default", "low_focus"][:len(acts)])
        if len(acts) == 3:
            self.assertGreaterEqual(acts[2][0] - acts[1][0], CONFIG["cooldown_s"])

    def test_a_slot_is_always_kept_for_the_way_back(self):
        cfg = copy.deepcopy(CONFIG)
        cfg["cooldown_s"] = 0                       # only the hourly budget limits now
        ad = Adapter(cfg, 0)
        acts, t = [], 0
        for _ in range(4):
            t, _, a = feed(ad, t, 300, 0.05)
            acts += a
            t, _, a = feed(ad, t, 300, 0.95)
            acts += a
        self.assertLessEqual(max_per_hour(acts), cfg["max_changes_per_hour"])
        self.assertEqual(ad.gov.env, "default")     # never left warm
        self.assertEqual(acts[-1][2], "default")

    def test_pause_freezes_changes_until_it_ends(self):
        ad = Adapter(CONFIG, 0)
        ad.gov.pause(0, 1800)
        t, _, acts = feed(ad, 0, 1200, 0.1)
        self.assertEqual(acts, [])
        self.assertEqual(ad.sm.state, LOW)          # the state is still tracked
        t, _, acts = feed(ad, 1800, 5, 0.1)
        self.assertEqual([a[2] for a in acts], ["low_focus"])


class BadSignal(unittest.TestCase):
    def test_unknown_holds_the_environment(self):
        ad = Adapter(CONFIG, 0)
        t, _, a1 = feed(ad, 0, 300, 0.1)            # warm
        t, trans, a2 = feed(ad, t, 200, 0.9, valid=False)
        self.assertEqual([a[2] for a in a1], ["low_focus"])
        self.assertEqual(a2, [])
        self.assertEqual(ad.sm.state, UNKNOWN)
        self.assertEqual(ad.gov.env, "low_focus")

    def test_long_unknown_restores_default(self):
        ad = Adapter(CONFIG, 0)
        t, _, _ = feed(ad, 0, 300, 0.1)
        t, _, acts = feed(ad, t, 400, 0.1, valid=False)
        self.assertEqual([a[2] for a in acts], ["default"])

    def test_bad_signal_alone_never_changes_anything(self):
        ad = Adapter(CONFIG, 0)
        _, _, acts = feed(ad, 0, 7200, 0.0, valid=False)
        self.assertEqual(acts, [])

    def test_short_gap_resumes_the_previous_state(self):
        ad = Adapter(CONFIG, 0)
        t, _, _ = feed(ad, 0, 400, 0.9)
        self.assertEqual(ad.sm.state, FOCUSED)
        t, _, _ = feed(ad, t, 60, 0.9, valid=False)
        t, _, _ = feed(ad, t, 1, 0.9)
        self.assertEqual(ad.sm.state, FOCUSED)


class DryRun(unittest.TestCase):
    def test_limits_are_applied(self):
        cfg = copy.deepcopy(CONFIG)
        cfg["environments"]["low_focus"].update(kelvin=2000, volume=0.9)
        env = DryRunEnvironment(cfg)
        changes = dict((a, to) for a, _, to in env.apply("low_focus"))
        self.assertEqual(changes["screen"], f"{cfg['limits']['min_kelvin']} K")
        self.assertTrue(changes["sound"].endswith(f"{cfg['limits']['max_volume']:.2f}"))


if __name__ == "__main__":
    unittest.main()
