"""Tests for the viewer's analysis (no band, no window).

    python -m unittest discover tests
"""
import math
import os
import random
import sys
import unittest
from unittest import mock

os.environ.setdefault("MPLBACKEND", "Agg")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20.apps import viewer
from xm20.stream import FS, XM20Stream

NOW = 1_000_000.0


def analysed(blinks=(), muscle=0.0, seconds=20):
    """Analyzer.step() at time NOW on `seconds` of broadband noise with a little alpha and beta, ending at NOW;
    a blink at each offset (s before NOW) in `blinks`, and `muscle` counts of extra 35 Hz activity (what
    forehead muscle adds)."""
    rng = random.Random(0)
    s = XM20Stream(sim=True)
    s.latest.update(poorSignal=0)
    for n in range(int(seconds * FS)):
        t = NOW - seconds + (n + 1) / FS
        v = 8 * math.sin(2 * math.pi * 10 * t) + 6 * math.sin(2 * math.pi * 20 * t) + rng.gauss(0, 25)
        v += muscle * math.sin(2 * math.pi * 35 * t)
        for ago in blinks:
            bt = NOW - ago
            if bt <= t < bt + 0.3:
                v += 450 * math.sin(math.pi * (t - bt) / 0.3)
        s._on_raw(t, int(v))
    with mock.patch.object(viewer.time, "time", return_value=NOW):
        return viewer.Analyzer(s).step(), s


def old_drowsy(m):
    """The ratio the viewer used before: delta counted as a slow brain wave."""
    return (m["Theta"] + m["Delta"]) / (m["Alpha"] + m["Beta"])


class ViewerAnalysis(unittest.TestCase):
    def test_blinks_do_not_read_as_drowsy(self):
        quiet, _ = analysed()
        blinky, s = analysed(blinks=[1.2, 5.2])                  # one inside the last 2 s
        self.assertEqual(len(s.blink_times), 2)
        self.assertGreater(blinky["Delta"], 2 * quiet["Delta"])   # the graph still shows the eye movement
        self.assertGreater(old_drowsy(blinky), 3 * old_drowsy(quiet))   # which the old ratio called drowsiness
        self.assertFalse(blinky["skip"])
        for k in ("drowsy", "engage", "relax", "alpha"):          # the state's ratios barely move
            self.assertAlmostEqual(blinky[k], quiet[k], delta=0.3 * quiet[k], msg=k)

    def test_muscle_raises_tension_but_not_engagement(self):
        quiet, _ = analysed()
        tense, _ = analysed(muscle=60)
        self.assertFalse(tense["skip"])
        self.assertGreater(tense["tension"], quiet["tension"] + 0.1)          # log10 roughness
        self.assertAlmostEqual(tense["engage"], quiet["engage"], delta=0.1 * quiet["engage"])   # beta stops at 25 Hz
        self.assertGreater(tense["Gamma"], 2 * quiet["Gamma"])                # and the graph shows it as muscle

    def test_constant_blinking_is_skipped_not_guessed(self):
        m, _ = analysed(blinks=[0.5 + 1.5 * i for i in range(8)])
        self.assertTrue(m["skip"])
        self.assertFalse(m["artifact"])                           # it is not shown as "movement / muscle"


class ViewerBand(unittest.TestCase):
    """What the viewer says about which band it is connecting to."""
    SAVED, NEW = "D0:11:22:33:44:55", "C1:22:33:44:55:66"

    def stream(self, status, **attrs):
        s = XM20Stream(sim=True)
        s.status = status
        for k, v in attrs.items():
            setattr(s, k, v)
        return s

    def test_banner_names_the_band_it_is_looking_for(self):
        label, _, connected = viewer.connection_state(self.stream("scanning", seeking=self.SAVED), False)
        self.assertEqual(label, f"SEARCHING  for the saved band {self.SAVED}...")
        self.assertFalse(connected)
        label, _, _ = viewer.connection_state(self.stream("scanning"), False)
        self.assertIn("no saved band yet", label)
        label, _, _ = viewer.connection_state(self.stream("connecting", band=self.NEW), False)
        self.assertEqual(label, f"CONNECTING  to the band {self.NEW}...")
        label, _, _ = viewer.connection_state(self.stream("no other band found"), False)
        self.assertIn("no other band in range", label)

    def test_search_panel_lists_saved_band_and_bands_heard(self):
        s = self.stream("scanning", in_range={self.NEW: (-52, True), self.SAVED: (-70, True),
                                              "AA:BB:CC:DD:EE:FF": (-80, False)})
        with mock.patch.object(viewer, "remembered_band", return_value=self.SAVED.lower()):
            lines = viewer.band_search_lines(s)
        self.assertEqual(lines[0], f"Saved band   {self.SAVED.lower()}")
        heard = [ln for ln in lines if "dBm" in ln]
        self.assertEqual([ln.split()[0] for ln in heard], [self.NEW, self.SAVED, "AA:BB:CC:DD:EE:FF"])   # nearest first
        self.assertTrue(heard[1].endswith("saved") and heard[2].endswith("no name"))
        self.assertIn("N = connect to another band now", lines)

    def test_search_panel_with_nothing_saved_or_heard(self):
        with mock.patch.object(viewer, "remembered_band", return_value=None):
            lines = viewer.band_search_lines(self.stream("scanning"))
        self.assertEqual(lines[0], "Saved band   none yet")
        self.assertIn("  none heard yet", lines)
        self.assertFalse(any(ln.startswith("N =") for ln in lines))   # nothing to switch away from

    def test_restart_forgets_the_last_bands_normal(self):
        m, s = analysed()
        an = viewer.Analyzer(s)
        with mock.patch.object(viewer.time, "time", return_value=NOW):
            an.step()
        self.assertTrue(an.hist)
        an.restart()
        self.assertEqual((len(an.hist), an.state, an.sm), (0, "warming up", None))
        self.assertTrue(all(len(d) == 0 for d in an.base.values()))


if __name__ == "__main__":
    unittest.main()
