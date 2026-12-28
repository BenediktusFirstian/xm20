"""The clench switch: the long-clench rules, the keys, and the window's handling (no band, no key is pressed).

    python -m unittest tests.test_clench_switch
"""
import ctypes
import csv
import gc
import math
import os
import random
import sys
import tempfile
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import clench_switch as cs
from xm20.clench_switch import LongClench
from xm20.stream import FS, XM20Stream

C = cs.CHUNK_S
QUIET, CLENCH, WAVER = 0.2, 1.3, 0.8


def run(det, ratios, t0=0.0, ok=True):
    """Feed one ratio per chunk; return (events, time of the last chunk)."""
    events, t = [], t0
    for r in ratios:
        t += C
        ev = det.feed(t, r, ok)
        if ev:
            events.append(ev)
    return events, t


def results(events):
    return [e["result"] for e in events]


class Rules(unittest.TestCase):
    def test_a_one_second_clench_switches_on_release(self):
        ev, _ = run(LongClench(), [QUIET] * 4 + [CLENCH] * 8 + [QUIET] * 4)
        self.assertEqual(results(ev), ["switch"])
        self.assertAlmostEqual(ev[0]["held_s"], 1.0)

    def test_short_and_long_clenches_do_nothing(self):
        self.assertEqual(results(run(LongClench(), [CLENCH] * 3 + [QUIET] * 3)[0]), ["too short"])
        self.assertEqual(results(run(LongClench(), [CLENCH] * 4 + [QUIET] * 3)[0]), ["switch"])       # 0.5 s: just enough
        self.assertEqual(results(run(LongClench(), [CLENCH] * 24 + [QUIET] * 3)[0]), ["too long"])

    def test_one_dip_is_forgiven_two_end_it(self):
        ev, _ = run(LongClench(), [CLENCH] * 3 + [0.3] + [CLENCH] * 3 + [QUIET] * 3)
        self.assertEqual(results(ev), ["switch"])
        ev, _ = run(LongClench(), [CLENCH] * 3 + [0.3, 0.3] + [CLENCH] * 3 + [QUIET] * 3)
        self.assertEqual(results(ev), ["too short", "too short"])

    def test_a_wavering_clench_holds_but_only_a_strong_one_starts(self):
        self.assertEqual(results(run(LongClench(), [CLENCH] + [WAVER] * 8 + [QUIET] * 3)[0]), ["switch"])
        self.assertEqual(run(LongClench(), [WAVER] * 12 + [QUIET] * 3)[0], [])

    def test_no_second_switch_right_after_one(self):
        det = LongClench()
        once = [CLENCH] * 8 + [QUIET] * 2
        ev, t = run(det, once)
        ev2, t = run(det, once, t0=t)
        self.assertEqual(results(ev + ev2), ["switch", "after a switch"])
        ev3, _ = run(det, [QUIET] * 16 + once, t0=t)          # two seconds later it works again
        self.assertEqual(results(ev3), ["switch"])

    def test_hold_mode_switches_once_when_long_enough(self):
        det = LongClench(mode="hold")
        ev, t = run(det, [CLENCH] * 7)
        self.assertEqual(results(ev), ["switch"])
        self.assertAlmostEqual(ev[0]["t"], 4 * C)              # as soon as 0.5 s was reached, not at the release
        ev, _ = run(det, [CLENCH] * 30 + [QUIET] * 3, t0=t)    # holding on, even into a yawn: nothing more
        self.assertEqual(ev, [])

    def test_bad_signal_forgets_the_clench(self):
        det = LongClench()
        ev, t = run(det, [CLENCH] * 5)
        det.feed(t + C, CLENCH, ok=False)
        ev, _ = run(det, [CLENCH] * 3 + [QUIET] * 3, t0=t + C)
        self.assertEqual(results(ev), ["too short"])

    def test_hold_is_timed_by_chunks_not_by_bunched_arrival_times(self):
        det = LongClench()
        ev = [det.feed(100.0 + (i // 4) * 0.5, r) for i, r in enumerate([CLENCH] * 8 + [QUIET] * 2)]
        self.assertEqual([e["result"] for e in ev if e], ["switch"])
        self.assertAlmostEqual(det.blocked_until, 101.0 + cs.REFRACTORY_S)

    def test_held_follows_the_clench(self):
        det = LongClench()
        run(det, [CLENCH] * 6)
        self.assertAlmostEqual(det.held(), 0.75)
        run(det, [QUIET] * 2, t0=10.0)
        self.assertEqual(det.held(), 0.0)


class OnTheSignal(unittest.TestCase):
    """The rules on the stream's own clench ratio, from a made-up forehead signal."""

    def test_one_long_clench_among_quiet_and_short_ones(self):
        random.seed(3)
        s = XM20Stream(sim=True)
        det = LongClench()
        events = []
        s.on_chunk_cb = lambda t, r, _b: events.append(det.feed(t, r))
        plan = [(4.0, 0), (1.2, 350), (3.0, 0), (0.15, 350), (3.0, 0), (3.5, 350), (2.0, 0)]
        t, n = 1000.0, 0
        for seconds, emg in plan:
            for _ in range(int(seconds * FS)):
                v = 25 * math.sin(2 * math.pi * 10 * n / FS) + random.gauss(0, 12) + (random.gauss(0, emg) if emg else 0)
                s._on_raw(t + n / FS, int(v))
                n += 1
        got = [e["result"] for e in events if e and e["held_s"] >= cs.LOG_MIN_S]
        self.assertEqual(got, ["switch", "too short", "too long"])


class Keys(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(cs.parse_keys("ctrl+tab"), [0x11, 0x09])
        self.assertEqual(cs.parse_keys(" Alt + Tab "), [0x12, 0x09])
        self.assertEqual(cs.parse_keys("ctrl+shift+t"), [0x11, 0x10, ord("T")])
        with self.assertRaises(ValueError):
            cs.parse_keys("ctrl+banana")
        with self.assertRaises(ValueError):
            cs.parse_keys("")
        self.assertEqual(cs.pretty_keys("ctrl+tab"), "Ctrl+Tab")

    @unittest.skipUnless(sys.platform == "win32", "SendInput is Windows only")
    def test_press_in_order_let_go_in_reverse(self):
        seen = []

        def fake_send(n, arr, size):
            seen.extend((arr[i].u.ki.wVk, arr[i].u.ki.dwFlags) for i in range(n))
            return n
        with unittest.mock.patch.object(ctypes.windll.user32, "SendInput", fake_send):
            self.assertTrue(cs.send_keys([0x11, 0x09]))
        self.assertEqual(seen, [(0x11, 0), (0x09, 0), (0x09, 2), (0x11, 2)])

    def test_log(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "log.csv")
            cs.log_clench({"held_s": 1.1, "peak": 3.2, "result": "switch"}, True, "release", "ctrl+tab", "hub", path)
            cs.log_clench({"held_s": 0.4, "peak": 1.5, "result": "too short"}, False, "release", "ctrl+tab", "hub", path)
            with open(path, encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
        self.assertEqual([r["result"] for r in rows], ["switch", "too short"])
        self.assertEqual(rows[0]["sent"], "1")


class Window(unittest.TestCase):
    """The window's handling, built hidden, fed chunks by hand; keys replaced by a stand-in."""

    def make(self, d, **kw):
        from xm20.apps.switch import SwitchApp
        s = XM20Stream(sim=True)
        t0 = time.time() - 3
        for n in range(3 * FS):                                 # 3 s of quiet signal: connected, good contact
            s._on_raw(t0 + n / FS, int(20 * math.sin(n / 3) + random.gauss(0, 10)))
        app = SwitchApp(stream=s, log_path=os.path.join(d, "log.csv"),
                        settings_path=os.path.join(d, "settings.json"), hidden=True, **kw)
        self.addCleanup(gc.collect)                             # Tk freed here, in its own thread
        self.addCleanup(app.destroy)
        return app

    def feed(self, app, ratios):
        t = time.time()
        for i, r in enumerate(ratios):
            app.chunks.put((t + i * C, r))
        app.tick()

    def test_switch_presses_the_keys_unless_dry_run(self):
        with tempfile.TemporaryDirectory() as d, \
                unittest.mock.patch.object(cs, "send_keys", return_value=True) as send:
            app = self.make(d, keys="alt+tab")
            self.feed(app, [CLENCH] * 8 + [QUIET] * 2)
            send.assert_called_once_with([0x12, 0x09])
            self.assertEqual(app.counts, {"switch": 1})
            self.assertIn("switched", app.last_text)
            dry = self.make(d, dry_run=True)
            self.feed(dry, [CLENCH] * 8 + [QUIET] * 2)
            self.assertEqual(send.call_count, 1)
            self.assertIn("would switch", dry.last_text)
            with open(os.path.join(d, "log.csv"), encoding="utf-8") as fh:
                self.assertEqual([r["sent"] for r in csv.DictReader(fh)], ["1", "0"])

    def test_pause_and_sensitivity(self):
        with tempfile.TemporaryDirectory() as d, \
                unittest.mock.patch.object(cs, "send_keys", return_value=True) as send:
            app = self.make(d)
            app.toggle_pause()
            self.feed(app, [CLENCH] * 8 + [QUIET] * 2)
            send.assert_not_called()
            app.nudge(0.1)
            self.assertAlmostEqual(app.stream.sensitivity, 1.1)
            from xm20.apps.switch import load_settings
            self.assertAlmostEqual(load_settings(os.path.join(d, "settings.json"))["sensitivity"], 1.1)

    def test_a_clench_looking_off_skin_is_not_cut_short_but_cannot_start(self):
        off = unittest.mock.patch("xm20.apps.switch.connection_status", return_value=("OFF SKIN", "#ff3f34", True, "off"))
        with tempfile.TemporaryDirectory() as d,                 unittest.mock.patch.object(cs, "send_keys", return_value=True):
            app = self.make(d)
            self.feed(app, [CLENCH])                            # starts on a good signal
            with off:
                self.feed(app, [CLENCH] * 7 + [QUIET] * 2)
            self.assertEqual(app.counts, {"switch": 1})
            app2 = self.make(d)
            with off:
                self.feed(app2, [CLENCH] * 8 + [QUIET] * 2)
            self.assertEqual(app2.counts, {})

    def test_simulation_never_presses_keys(self):
        with tempfile.TemporaryDirectory() as d, \
                unittest.mock.patch.object(cs, "send_keys", return_value=True) as send:
            app = self.make(d, sim=True)
            self.feed(app, [CLENCH] * 8 + [QUIET] * 2)
            send.assert_not_called()
            self.assertEqual(app.counts, {"switch": 1})


if __name__ == "__main__":
    unittest.main()
