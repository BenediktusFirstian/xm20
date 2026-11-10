"""Headless tests for xm20/screen.py: a fake gamma backend stands in for the displays, and time is passed in.

    python -m unittest discover tests
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20.screen import (ScreenWarmth, channel_factors, identity_ramp, kelvin_to_rgb, mired_mix, restore_backup,
                         save_backup, scale_ramp)


class FakeGamma:
    def __init__(self, ramps=None, refuse_below=None):
        self.ramps = ramps or {"D1": identity_ramp(), "D2": identity_ramp()}
        self.writes = []
        self.refuse_below = refuse_below            # refuse any ramp whose blue top value is below this
        self.closed = False

    def read(self):
        return {n: [list(c) for c in r] for n, r in self.ramps.items()}

    def write(self, ramps):
        refused = [n for n, r in ramps.items() if self.refuse_below is not None and r[2][255] < self.refuse_below]
        if refused:
            return refused
        self.writes.append(ramps)
        self.ramps.update({n: [list(c) for c in r] for n, r in ramps.items()})
        return []

    def close(self):
        self.closed = True


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def warmth(backend=None, **kw):
    clock = Clock()
    path = os.path.join(tempfile.mkdtemp(), "backup.json")
    s = ScreenWarmth(backend or FakeGamma(), backup_path=path, clock=clock, **kw)
    return s, clock, path


class Colour(unittest.TestCase):
    def test_6500_is_unchanged_and_warmer_drops_blue_most(self):
        self.assertEqual(channel_factors(6500), (1.0, 1.0, 1.0))
        r, g, b = channel_factors(4500)
        self.assertEqual(r, 1.0)
        self.assertLess(b, g)
        self.assertLess(g, 1.0)

    def test_warmer_is_monotonic(self):
        prev = channel_factors(6500)
        for k in range(6400, 3300, -100):
            f = channel_factors(k)
            self.assertLessEqual(f[1], prev[1])
            self.assertLessEqual(f[2], prev[2])
            prev = f

    def test_known_points(self):
        self.assertEqual(kelvin_to_rgb(6600)[0], 255.0)
        self.assertAlmostEqual(channel_factors(3400)[2], 0.54, delta=0.02)

    def test_mired_mix(self):
        self.assertAlmostEqual(mired_mix(6500, 4500, 0), 6500)
        self.assertAlmostEqual(mired_mix(6500, 4500, 1), 4500)
        mid = mired_mix(6500, 4500, 0.5)
        self.assertAlmostEqual(1e6 / mid, (1e6 / 6500 + 1e6 / 4500) / 2)

    def test_scaling_keeps_calibration(self):
        ramp = [[min(65535, i * 300) for i in range(256)]] * 3
        out = scale_ramp(ramp, (1.0, 0.5, 0.25))
        self.assertEqual(out[0], ramp[0])
        self.assertEqual(out[1][100], round(ramp[1][100] * 0.5))


class Fading(unittest.TestCase):
    def test_gradual_fade_reaches_target(self):
        s, clock, _ = warmth()
        s.set_kelvin(4500, fade_s=90)
        ks = []
        for t in range(0, 92):
            clock.t = t
            ks.append(s.tick(t))
        self.assertTrue(all(a >= b for a, b in zip(ks, ks[1:])))
        self.assertAlmostEqual(ks[-1], 4500)
        self.assertGreater(len(s.backend.writes), 80)          # about one small step a second
        self.assertLess(6500 - ks[1], 40)                      # no jump at the start

    def test_never_below_min_kelvin(self):
        s, clock, _ = warmth(min_kelvin=3400)
        s.set_kelvin(2000, fade_s=0)
        self.assertEqual(s.kelvin, 3400)

    def test_change_of_mind_mid_fade_continues_from_where_it_is(self):
        s, clock, _ = warmth()
        s.set_kelvin(4500, fade_s=90)
        clock.t = 45
        mid = s.tick(45)
        s.set_kelvin(6500, fade_s=90)
        self.assertAlmostEqual(s.tick(45), mid)
        clock.t = 135
        self.assertAlmostEqual(s.tick(135), 6500)

    def test_backup_while_tinted_and_removed_on_reset(self):
        s, clock, path = warmth()
        self.assertFalse(os.path.exists(path))
        s.set_kelvin(4500, fade_s=0)
        self.assertTrue(os.path.exists(path))
        s.reset()
        self.assertFalse(os.path.exists(path))
        self.assertEqual(s.backend.ramps["D1"], identity_ramp())
        self.assertTrue(s.backend.closed)
        s.reset()                                              # idempotent
        s.set_kelvin(4000, fade_s=0)                           # ignored once closed
        self.assertEqual(s.backend.ramps["D1"], identity_ramp())

    def test_next_start_restores_a_session_that_was_killed(self):
        backend = FakeGamma()
        s, clock, path = warmth(backend)
        s.set_kelvin(4500, fade_s=0)                           # ... and then the process dies: no reset()
        self.assertNotEqual(backend.ramps["D1"], identity_ramp())
        s2 = ScreenWarmth(backend, backup_path=path, clock=clock)
        self.assertTrue(s2.recovered)
        self.assertEqual(backend.ramps["D1"], identity_ramp())
        self.assertEqual(s2.original["D1"], identity_ramp())   # the real original, not the warm one
        self.assertFalse(os.path.exists(path))

    def test_refused_ramp_is_reported_and_stops_changes(self):
        backend = FakeGamma(refuse_below=int(65535 * channel_factors(5000)[2]))
        s, clock, _ = warmth(backend)
        s.set_kelvin(4500, fade_s=90)
        for t in range(0, 100):
            clock.t = t
            s.tick(t)
        self.assertTrue(s.stuck)
        self.assertGreater(s.kelvin, 5000)
        err = s.take_error()
        self.assertIn("refused", err)
        self.assertEqual(s.take_error(), "")                  # reported once
        s.reset()
        self.assertEqual(backend.ramps["D1"], identity_ramp())

    def test_backup_helpers(self):
        path = os.path.join(tempfile.mkdtemp(), "b.json")
        backend = FakeGamma({"D1": [[0] * 256] * 3})
        self.assertFalse(restore_backup(backend, path))
        save_backup({"D1": identity_ramp()}, path)
        self.assertTrue(restore_backup(backend, path))
        self.assertEqual(backend.ramps["D1"], identity_ramp())


if __name__ == "__main__":
    unittest.main()
