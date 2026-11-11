"""Tests for the collect block schedule and typing score (no window, no band).

    python -m unittest discover tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import focus_model as fm
from xm20.apps.focus_collect import (MAX_BLOCKS, MIN_BLOCKS, PASSAGE, PAUSE_MIN_S, accuracy, lapse_flags,
                                     pause_threshold, schedule, typing_stats, typing_summary)


def steady(t0, t1, gap):
    """Key times every `gap` seconds from t0 + gap to t1."""
    n = int((t1 - t0) / gap)
    return [t0 + gap * (i + 1) for i in range(n) if t0 + gap * (i + 1) < t1]


class Schedule(unittest.TestCase):
    def test_every_two_focus_blocks_hold_one_letters_and_one_typing(self):
        for previous in (0, 1, 2, 7):
            for n in range(MIN_BLOCKS, MAX_BLOCKS + 1):
                with self.subTest(previous=previous, n=n):
                    blocks, tasks = schedule(n, previous, "mixed")
                    focus = [t for b, t in zip(blocks, tasks) if b == "focus"]
                    self.assertTrue(all(t is None for b, t in zip(blocks, tasks) if b == "relax"))
                    for i in range(0, len(focus) - 1, 2):
                        self.assertEqual(sorted(focus[i:i + 2]), ["letters", "typing"])

    def test_order_alternates_between_sessions(self):
        self.assertEqual(schedule(4, 0, "mixed"), (["relax", "focus", "relax", "focus"],
                                                   [None, "letters", None, "typing"]))
        self.assertEqual(schedule(4, 1, "mixed"), (["focus", "relax", "focus", "relax"],
                                                   ["typing", None, "letters", None]))
        # a 2-block top-up still gets the other focus task next time
        self.assertEqual(schedule(2, 0, "mixed")[1], [None, "letters"])
        self.assertEqual(schedule(2, 1, "mixed")[1], ["typing", None])

    def test_single_task_modes(self):
        for task in ("letters", "typing", "subtract"):
            _, tasks = schedule(8, 0, task)
            self.assertEqual({t for t in tasks if t}, {task})


class Typing(unittest.TestCase):
    def test_accuracy(self):
        self.assertEqual(accuracy(200, 0), 100)
        self.assertAlmostEqual(accuracy(200, 10), 95)
        self.assertIsNone(accuracy(0, 0))

    def test_one_plain_passage(self):
        self.assertTrue(PASSAGE.isascii() and PASSAGE.isprintable())
        self.assertGreater(len(PASSAGE), 250)

    def test_steady_typing_has_net_speed_and_no_pauses(self):
        keys = steady(0, 30, 0.25)                        # 4 keys a second for 30 s
        st = typing_stats(keys, len(keys), 6, 0, 30)
        self.assertEqual(st["pauses"], [])
        self.assertEqual(st["threshold"], PAUSE_MIN_S)               # 3x a 0.25 s gap is shorter than the floor
        self.assertAlmostEqual(st["wpm"], (len(keys) - 6) / 5 / 0.5)   # only correct letters count
        self.assertFalse(st["off_task"])
        self.assertFalse(any(lapse_flags([float(t) for t in range(1, 31)], st)))
        self.assertEqual(typing_summary(st), f"{st['accuracy']:.0f}% {st['wpm']:.0f} wpm")

    def test_a_stop_marks_only_the_seconds_inside_it(self):
        keys = steady(0, 10, 0.25) + steady(15, 30, 0.25)   # stops from 10 s to 15.25 s
        st = typing_stats(keys, len(keys), 0, 0, 30)
        self.assertEqual(len(st["pauses"]), 1)
        a, b = st["pauses"][0]
        self.assertAlmostEqual(a, 9.75)
        self.assertAlmostEqual(b, 15.25)
        rows = [float(t) for t in range(1, 31)]             # a row at t describes the EEG from t-2 to t
        flagged = [t for t, f in zip(rows, lapse_flags(rows, st)) if f]
        self.assertEqual(flagged, [11.0, 12.0, 13.0, 14.0, 15.0, 16.0])
        self.assertIn("1 pause (6 s)", typing_summary(st))

    def test_slow_steady_typist_is_not_pausing(self):
        keys = steady(0, 30, 1.2)                           # hunt and peck: one key every 1.2 s
        self.assertAlmostEqual(pause_threshold(keys), 3.6)
        st = typing_stats(keys, len(keys), 0, 0, 30)
        self.assertEqual(st["pauses"], [])
        # a 3 s gap would be a pause for a fast typist but is within 3x this person's own pace
        keys2 = steady(0, 12.5, 1.2) + steady(13.8, 30, 1.2)     # 12.0 -> 15.0
        self.assertEqual(typing_stats(keys2, len(keys2), 0, 0, 30)["pauses"], [])

    def test_late_start_and_early_stop_count_as_pauses(self):
        keys = steady(5, 20, 0.25)
        st = typing_stats(keys, len(keys), 0, 0, 30)
        self.assertEqual([round(a, 2) for a, _ in st["pauses"]], [0, 19.75])

    def test_nothing_typed_or_sloppy_is_off_task(self):
        st = typing_stats([], 0, 0, 0, 30)
        self.assertTrue(st["off_task"])
        self.assertEqual(typing_summary(st), "nothing typed")
        keys = steady(0, 30, 0.25)
        sloppy = typing_stats(keys, len(keys), len(keys) // 4, 0, 30)    # 75% accurate
        self.assertTrue(sloppy["off_task"])
        self.assertTrue(all(lapse_flags([5.0, 20.0], sloppy)))
        self.assertTrue(typing_summary(sloppy).endswith("off task"))

    def test_training_skips_pause_seconds_but_reads_old_sessions(self):
        rows = [{"label": "focus", "artifact": 0.0, "warmup": 0.0, "lapse": 1.0},
                {"label": "focus", "artifact": 0.0, "warmup": 0.0, "lapse": 0.0},
                {"label": "relax", "artifact": 0.0, "warmup": 0.0, "lapse": ""},   # relax rows: blank keys/lapse
                {"label": "focus", "artifact": 0.0, "warmup": 0.0}]                 # saved before the column
        self.assertEqual(len(fm.clean_rows(rows)), 3)
        self.assertIn("lapse", fm.ROW_FIELDS)


if __name__ == "__main__":
    unittest.main()
