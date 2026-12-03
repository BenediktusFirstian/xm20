"""Tests for the SingLEM / BrainFlow readings (xm20/pretrained.py) and the apps' use of them. No band.
The models themselves run only where their environment is installed (python tools.py pretrained-setup)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import pretrained
from xm20.pretrained import LiveModels, ModelFocus, bad_ranges


class FakeLink:
    """A LiveModels that answers what the test puts in .last."""

    def __init__(self, user="tester"):
        self.user, self.state, self.error, self.last, self.closed = user, "ready", "", None, False
        self.info = {"singlem": {"cv_accuracy": 0.65, "n_sessions": 5, "chance_95": 0.58}, "brainflow": {}}

    why = LiveModels.why
    describe = LiveModels.describe
    available = LiveModels.available

    def answer(self, n, singlem=None, brainflow=None, artifact=False, age=0.0):
        self.last = {"id": n, "t": time.time() - age, "artifact": artifact, "singlem": singlem, "brainflow": brainflow}

    def close(self):
        self.closed = True


class TestBadRanges(unittest.TestCase):
    def test_times_become_sample_positions_with_a_margin(self):
        ts = [k / 256 for k in range(2048)]                       # 8 s
        (lo, hi), = bad_ranges(ts, [(2.0, 2.5)], margin=0.1)
        self.assertAlmostEqual(lo / 256, 1.9, delta=0.01)
        self.assertAlmostEqual(hi / 256, 2.6, delta=0.01)

    def test_cuts_outside_the_window_are_left_out(self):
        ts = [100 + k / 256 for k in range(512)]
        self.assertEqual(bad_ranges(ts, [(10.0, 11.0), (300.0, 301.0)]), [])
        (lo, hi), = bad_ranges(ts, [(99.0, 100.5)])               # starts before the window: clipped to it
        self.assertEqual(lo, 0)
        self.assertGreater(hi, 100)


class TestModelFocus(unittest.TestCase):
    def test_takes_each_answer_once_and_smooths(self):
        link = FakeLink()
        est = ModelFocus(link, "singlem")
        self.assertIsNone(est.poll())                             # nothing answered yet
        link.answer(1, singlem=0.8)
        self.assertAlmostEqual(est.poll(), 0.8)
        self.assertAlmostEqual(est.poll(), 0.8)                   # the same answer again changes nothing
        link.answer(2, singlem=0.2)
        self.assertAlmostEqual(est.poll(), 0.35 * 0.2 + 0.65 * 0.8)
        self.assertEqual(est.waiting, "")

    def test_reads_its_own_key(self):
        link = FakeLink()
        a, b = ModelFocus(link, "singlem"), ModelFocus(link, "brainflow")
        link.answer(1, singlem=0.9, brainflow=0.1)
        self.assertAlmostEqual(a.poll(), 0.9)
        self.assertAlmostEqual(b.poll(), 0.1)

    def test_artifact_seconds_and_empty_answers_hold_the_estimate(self):
        link = FakeLink()
        est = ModelFocus(link, "singlem")
        link.answer(1, singlem=0.7)
        est.poll()
        link.answer(2, singlem=0.0, artifact=True)
        self.assertAlmostEqual(est.poll(), 0.7)
        link.answer(3, singlem=None)                              # the window was too short for this model
        self.assertAlmostEqual(est.poll(), 0.7)

    def test_levels_follow_the_reading(self):
        link = FakeLink()
        est = ModelFocus(link, "brainflow")
        for n in range(1, 6):
            link.answer(n, brainflow=0.95)
            est.poll()
        self.assertEqual(est.level, "deep focus")
        self.assertEqual(est.state, "focused")

    def test_says_why_there_is_no_reading(self):
        link = FakeLink()
        est = ModelFocus(link, "singlem")
        link.state = "loading"
        self.assertIn("loading", est.waiting)
        link.state = "training"
        self.assertIn("training", est.waiting)
        link.state, link.info = "ready", {"singlem": {"error": "no collect sessions for tester"}, "brainflow": {}}
        self.assertIn("no collect sessions", est.waiting)
        self.assertEqual(ModelFocus(link, "brainflow").waiting, "reading your signal...")

    def test_an_old_reading_is_not_shown_as_current(self):
        link = FakeLink()
        est = ModelFocus(link, "singlem")
        link.answer(1, singlem=0.6, age=pretrained.STALE_S + 1)
        est.poll()
        self.assertTrue(est.waiting)

    def test_describe_gives_the_score_on_unseen_sessions(self):
        text, trained = ModelFocus(FakeLink(), "singlem").describe()
        self.assertIn("65%", text)
        self.assertTrue(trained)


class TestLiveModelsNotInstalled(unittest.TestCase):
    def test_off_with_the_setup_command(self):
        with mock.patch.object(pretrained, "ready", return_value=(False, "not installed. Set it up once with:  "
                                                                         "python tools.py pretrained-setup")):
            link = LiveModels("tester")
        self.assertEqual(link.state, "off")
        self.assertIn("pretrained-setup", link.why("singlem"))
        self.assertFalse(link.submit(None, time.time()))
        link.close()


@unittest.skipUnless(pretrained.ready()[0], "SingLEM / BrainFlow are not installed (tools.py pretrained-setup)")
class TestInstalledModels(unittest.TestCase):
    def test_selftest(self):
        said = []
        self.assertTrue(pretrained.selftest(said.append), said)


class TestFocusLog(unittest.TestCase):
    def test_an_older_log_gets_the_new_columns(self):
        from xm20.apps import focus
        old = focus.LOG_FIELDS[:focus.LOG_FIELDS.index("p_singlem")]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "log.csv")
            with open(path, "w", newline="") as fh:
                fh.write(",".join(old) + "\r\n" + ",".join("1" for _ in old) + "\r\n")
            focus.widen_log(path)
            with open(path, newline="") as fh:
                lines = fh.read().splitlines()
            self.assertEqual(lines[0].split(","), focus.LOG_FIELDS)
            self.assertEqual(len(lines), 2)
            focus.widen_log(path)                                 # a current header is left alone
            with open(path, newline="") as fh:
                self.assertEqual(fh.read().splitlines(), lines)


class TestDroneModelChoice(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from xm20.apps import drone
        self.drone = drone
        self.patch = mock.patch.object(pretrained, "LiveModels", FakeLink)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_m_goes_round_the_four_models(self):
        d = self.drone
        g = d.Viewer(stream=None, user="nobody_in_tests", ask_name=False)
        self.assertEqual(g.model_key, "svm")
        self.assertIsNone(g.link)                                 # the model process starts only when asked for
        seen = []
        for _ in range(4):
            g.next_model()
            seen.append((g.model_key, type(g.clf).__name__))
        self.assertEqual(seen, [("nocal", "RawFocus"), ("singlem", "ModelFocus"), ("brainflow", "ModelFocus"),
                                ("svm", "FocusClassifier")])
        self.assertIsNotNone(g.link)

    def test_a_switch_starts_a_fresh_view_and_a_new_person_a_new_link(self):
        d = self.drone
        g = d.Viewer(stream=None, user="nobody_in_tests", ask_name=False)
        g.trail, g.vt, g.zone_t = [(1.0, 0.5)], 12.0, [1.0, 2.0, 3.0, 4.0]
        g.set_model("singlem")
        self.assertEqual((g.trail, g.vt, sum(g.zone_t)), ([], 0.0, 0.0))
        self.assertEqual(g.model_label(), "SingLEM")
        first = g.link
        g.set_user("someone_else_in_tests")
        self.assertTrue(first.closed)
        self.assertIsNot(g.link, first)
        self.assertEqual(g.link.user, "someone_else_in_tests")
        self.assertEqual(g.model_key, "singlem")                  # the choice outlives the change of person


if __name__ == "__main__":
    unittest.main()
