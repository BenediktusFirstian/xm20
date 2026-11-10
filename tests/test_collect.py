"""Tests for the collect block schedule and typing score (no window, no band).

    python -m unittest discover tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20.apps.focus_collect import MAX_BLOCKS, MIN_BLOCKS, PASSAGE, accuracy, schedule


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


if __name__ == "__main__":
    unittest.main()
