"""The focus app's log: seconds read from a made-up signal are marked, and --report leaves them out. No window is
opened and nothing is read from or written to the real data/.

    python -m unittest tests.test_focus_app
"""
import contextlib
import csv
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20.apps import focus


class Log(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = focus.LOG_DIR, focus.ARG_USER
        focus.LOG_DIR, focus.ARG_USER = self.tmp.name, "zz-unit-test"
        os.makedirs(os.path.join(self.tmp.name, "zz-unit-test"))
        self.path = os.path.join(self.tmp.name, "zz-unit-test", "2026-12-30.csv")

    def tearDown(self):
        focus.LOG_DIR, focus.ARG_USER = self.saved
        self.tmp.cleanup()

    def write(self, rows, fields=None):
        """rows: (second of 09:00, level, sim or None for a row from before the column existed)."""
        with open(self.path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields or focus.LOG_FIELDS)
            w.writeheader()
            for s, level, sim in rows:
                r = {"t": s, "time": f"2026-12-30T09:{s // 60:02d}:{s % 60:02d}", "level": level, "artifact": 0}
                if sim is not None:
                    r["sim"] = sim
                w.writerow({k: v for k, v in r.items() if k in w.fieldnames})

    def report(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            focus.report("2026-12-30")
        return out.getvalue()

    def test_the_log_has_a_column_for_it(self):
        self.assertEqual(focus.LOG_FIELDS[-1], "sim")

    def test_simulated_seconds_are_left_out_of_the_report(self):
        self.write([(s, "distracted", 0) for s in range(60)] + [(60 + s, "deep focus", 1) for s in range(120)])
        text = self.report()
        self.assertIn("left out: 2.0 min read from a simulated signal", text)
        self.assertIn("total 1.0 min: deep 0%, focused 0%, distracted 100%", text)
        self.assertIn("longest deep focus 00:00", text)

    def test_a_day_of_only_simulated_seconds_reports_nothing_else(self):
        self.write([(s, "deep focus", 1) for s in range(60)])
        text = self.report()
        self.assertIn("left out: 1.0 min", text)
        self.assertIn("nothing else was logged", text)
        self.assertNotIn("total", text)

    def test_a_log_from_before_the_column_counts_as_real_and_is_widened(self):
        self.write([(s, "focused", None) for s in range(60)], fields=focus.LOG_FIELDS[:-1])
        self.assertIn("total 1.0 min: deep 0%, focused 100%", self.report())
        focus.widen_log(self.path)                              # what the app does before adding today's rows
        with open(self.path, newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(list(rows[0]), focus.LOG_FIELDS)
        self.assertEqual({r["sim"] for r in rows}, {None})       # the old rows are one column short: not simulated
        self.assertNotIn("left out", self.report())


if __name__ == "__main__":
    unittest.main()
