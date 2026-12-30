"""What the home window says a person did lately (xm20/activity.py), against made-up files in a temporary folder.

Run: python -m unittest tests.test_activity
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import activity  # noqa: E402

TODAY = date(2026, 12, 30)                  # a Wednesday: the week is 28 Dec to 3 Jan
HEAD = "t,time,p,score,level,artifact,attention,meditation,model,sim"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        for name, folder in (("DATA_DIR", ""), ("FOCUS_LOG_DIR", "focus_log"), ("NAP_DIR", "nap"),
                             ("FOCUS_DATA_DIR", "focus"), ("MODEL_DIR", "models")):
            path = os.path.join(self.root, folder)
            os.makedirs(path, exist_ok=True)
            patch = mock.patch.object(activity.paths, name, path)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, relative, text):
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def log(self, user, day, rows, head=HEAD):
        """rows: (level, artifact, sim) per second."""
        n = len(head.split(","))
        lines = [",".join((["0", f"{day}T10:00:00", "0.5", "50", level, artifact, "50", "50", "model", sim])[:n])
                 for level, artifact, sim in rows]
        return self.write(f"focus_log/{user}/{day}.csv", "\r\n".join([head] + lines) + "\r\n")

    def nap(self, user, name, started, seconds, sim=False):
        self.write(f"nap/{user}/{name}.nap.json", json.dumps(
            {"user": user, "sim": sim, "started": started, "t_start": 100.0, "t_end": 100.0 + seconds}))


class FocusLog(Case):
    def test_simulated_and_artifact_seconds(self):
        path = self.log("ben", "2026-12-29", [("focused", "0", "0")] * 6 + [("deep focus", "0", "")] * 2
                        + [("distracted", "0", "0")] * 2 + [("focused", "1", "0")] * 5 + [("focused", "0", "1")] * 9)
        self.assertEqual(activity.focus_day(path), (15, 10, 8))

    def test_a_log_from_before_the_sim_column_and_a_changed_file(self):
        path = self.log("ben", "2026-12-29", [("focused", "0", "")] * 3, head=HEAD[:-len(",sim")])
        self.assertEqual(activity.focus_day(path), (3, 3, 3))
        self.log("ben", "2026-12-29", [("distracted", "0", "0")] * 40)
        self.assertEqual(activity.focus_day(path), (40, 40, 0))
        self.assertEqual(activity.focus_day(os.path.join(self.root, "no such file.csv")), (0, 0, 0))


class TheSummary(Case):
    def test_nobody_and_nothing(self):
        for who in (None, "", "user"):
            s = activity.summary(who, TODAY)
            self.assertEqual(s.line, "Choose a person to see their week.")
            self.assertEqual([r.value for r in s.recent], ["", "", "", ""])
        s = activity.summary("ben", TODAY)
        self.assertEqual(s.line, "Nothing recorded this week yet.")
        self.assertEqual([(d.day.isoformat(), d.did, d.today) for d in s.week][::2],
                         [("2026-12-28", (), False), ("2026-12-30", (), True), ("2027-01-01", (), False),
                          ("2027-01-03", (), False)])
        self.assertEqual([(r.kind, r.title, r.when) for r in s.recent],
                         [("focus", "Focus", ""), ("nap", "Nap", ""), ("breathe", "Breathing break", ""),
                          ("collect", "Calibration", "")])
        self.assertIn("Sessions", s.recent[1].detail)

    def test_a_week_with_everything(self):
        self.log("ben", "2026-12-09", [("focused", "0", "0")] * 600)                    # before this week
        self.log("ben", "2026-12-28", [("focused", "0", "0")] * 90 + [("distracted", "0", "0")] * 30)
        self.log("ben", "2026-12-30", [("focused", "0", "0")] * 30 + [("distracted", "0", "0")] * 90)
        self.log("ben", "2026-12-29", [("focused", "0", "1")] * 500)                    # only a made-up signal
        self.log("anna", "2026-12-30", [("focused", "0", "0")] * 999)                   # someone else
        self.nap("ben", "a", "2026-12-29T13:00:00", 25 * 60)
        self.nap("ben", "b", "2026-12-30T13:00:00", 40 * 60, sim=True)
        self.nap("ben", "c", "2026-11-02T13:00:00", 20)
        self.write("breathe_log.csv", "time,user,minutes,rate,calm_before,calm_after\r\n"
                   "2026-12-30T09:00:00,ben,5.0,6,,\r\n2026-12-30T09:30:00,anna,3.0,6,,\r\n"
                   "2026-12-30T09:40:00,,3.0,6,,\r\n")
        self.write("focus/sessions.csv", "session,user,created,sim\r\ns1,ben,2026-11-25T10:00:00,\r\n"
                   "s2,ben,2026-12-28T10:00:00,0\r\ns3,ben,2026-12-30T10:00:00,1\r\ns4,anna,2026-12-30T10:00:00,0\r\n")
        s = activity.summary("ben", TODAY)
        self.assertEqual([d.did for d in s.week], [("focus", "collect"), ("nap",), ("focus", "breathe"), (), (), (), ()])
        self.assertEqual(s.line, "4 min of focus logged, 1 nap, 1 breathing break, 1 calibration.")
        focus, nap, breathe, collect = s.recent
        self.assertEqual((focus.value, focus.detail, focus.when), ("25% focused", "2 min logged", "today"))
        self.assertEqual((nap.value, nap.detail, nap.when), ("25 min", "2 naps recorded", "yesterday"))
        self.assertEqual((breathe.value, breathe.detail, breathe.when), ("5 min", "6 breaths a minute", "today"))
        self.assertEqual((collect.value, collect.detail, collect.when), ("2 sessions", "no focus model yet", "28 Dec"))
        self.write("models/ben_focus.json", "{}")
        self.assertEqual(activity.summary("ben", TODAY).recent[3].detail, "your focus model is trained")

    def test_older_days_are_named_by_date(self):
        self.log("ben", "2025-12-09", [("focused", "0", "0")] * 60 + [("focused", "1", "0")] * 60)
        self.log("ben", "2026-12-20", [("focused", "0", "1")] * 60)                     # simulated: not the latest
        s = activity.summary("ben", TODAY)
        self.assertEqual((s.recent[0].value, s.recent[0].detail, s.recent[0].when),
                         ("100% focused", "2 min logged", "9 Dec 2025"))
        self.assertEqual(s.line, "Nothing recorded this week yet.")

    def test_words(self):
        self.assertEqual([activity.minutes(m) for m in (0.2, 1, 42.4, 89, 90, 135)],
                         ["under 1 min", "1 min", "42 min", "89 min", "1.5 h", "2.2 h"])
        self.assertEqual(activity.day_words(date(2026, 11, 2), TODAY), "2 Nov")


if __name__ == "__main__":
    unittest.main()
