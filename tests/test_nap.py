"""Tests for the nap recorder's logic and the scorer comparison (no window, no band, no ezscore).

    python -m unittest discover tests
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import nap, sleepscore
from xm20.stream import FS


def a_nap(awake_ticks=12, asleep_ticks=16, gap=25.0, start=1000.0):
    """A nap whose ticks come every `gap` s: the first ones answered after 1 s, the rest not, alarm at the end."""
    ticks = [start + gap * (i + 1) for i in range(awake_ticks + asleep_ticks)]
    end = ticks[-1] + gap
    return {"t_start": start, "t_end": end + 5, "alarm_t": end, "wake_t": end + 5, "ended_by": "alarm",
            "ticks": ticks, "presses": [t + 1.0 for t in ticks[:awake_ticks]] + [end + 5],
            "contact": [[start + 10 * i, "good", 7.0] for i in range(int((end - start) / 10))]}


class Ticks(unittest.TestCase):
    def test_a_press_answers_the_newest_tick_once(self):
        rts, extra = nap.match_presses([100, 125, 150], [101.5, 102.0, 126.0, 149.0])
        self.assertEqual(rts[:2], [1.5, 1.0])
        self.assertIsNone(rts[2])
        self.assertEqual(extra, [102.0, 149.0])          # a second press, and one 24 s after its tick

    def test_a_late_press_does_not_count(self):
        rts, extra = nap.match_presses([100], [100 + nap.RESPONSE_S + 0.1])
        self.assertEqual((rts, len(extra)), ([None], 1))
        self.assertEqual(nap.match_presses([100], [99.0]), ([None], [99.0]))     # before any tick

    def test_last_tick_is_left_out_when_the_nap_ended_on_it(self):
        self.assertEqual(nap.decided([100, 125], [1.0, None], end=127), 1)
        self.assertEqual(nap.decided([100, 125], [1.0, None], end=125 + nap.RESPONSE_S), 2)
        self.assertEqual(nap.decided([100, 125], [1.0, 0.5], end=126), 2)

    def test_onset_is_the_first_of_three_misses_in_a_row(self):
        ticks = [10, 20, 30, 40, 50, 60, 70]
        self.assertEqual(nap.sleep_onset(ticks, [1, None, None, 1, None, None, None]), 50)
        self.assertIsNone(nap.sleep_onset(ticks, [1, None, None, 1, None, None, 1]))
        self.assertIsNone(nap.sleep_onset([], []))

    def test_time_without_answers(self):
        ticks, rts = [10, 20, 30, 40], [1, None, None, 1]
        self.assertEqual(nap.tick_spans(ticks, 0, 50), [(0, 15), (15, 25), (25, 35), (35, 50)])
        self.assertEqual(nap.asleep_seconds(ticks, rts, 0, 50), 20)

    def test_half_minute_labels(self):
        ticks = [10, 40, 55, 70, 110, 400]
        rts = [1, 1, None, None, None, 1]
        labels = nap.epoch_labels(ticks, rts, 0, 6)
        self.assertEqual(labels[:4], ["awake", "mixed", "asleep", "asleep"])
        self.assertEqual(labels[4], "asleep")            # no tick in 120-150 s: the nearest one, at 110, is close enough
        self.assertEqual(labels[5], "none")              # 150-180 s: no tick within 30 s of its middle


class Analyse(unittest.TestCase):
    def test_a_nap_with_sleep(self):
        info = a_nap()
        a = nap.analyse(info)
        self.assertEqual((a["answered"], a["missed"]), (12, 16))
        self.assertAlmostEqual(a["onset_s"], 13 * 25.0)
        self.assertAlmostEqual(a["median_rt"], 1.0)
        self.assertAlmostEqual(a["wake_s"], 5.0)
        self.assertAlmostEqual(a["asleep_s"], 16 * 25.0 + 12.5)      # from halfway between the last answer and the first miss
        self.assertEqual(a["contact"]["good"], 1.0)
        text = "\n".join(nap.summary_lines(info))
        self.assertIn("Answers stopped at 5:25", text)
        self.assertIn("12 answered, 16 missed", text)

    def test_a_nap_without_sleep(self):
        info = a_nap(awake_ticks=10, asleep_ticks=0)
        self.assertIsNone(nap.analyse(info)["onset_s"])
        self.assertIn("no sleep by the key presses", "\n".join(nap.summary_lines(info)))

    def test_the_press_that_stops_the_alarm_is_not_an_answer(self):
        info = a_nap(awake_ticks=2, asleep_ticks=4)
        info["alarm_t"] = info["ticks"][-1] + 2          # the alarm starts 2 s after the last tick
        info["wake_t"] = info["alarm_t"] + 1
        info["presses"] = info["presses"][:2] + [info["wake_t"]]
        a = nap.analyse(info)
        self.assertEqual(len(a["ticks"]), 5)             # that last tick could not be answered: left out
        self.assertEqual(a["answered"], 2)


class Signal(unittest.TestCase):
    def packets(self, seconds, rate=FS, t0=50.0, per=20):
        """Arrival times as the band gives them: `per` samples share the time their packet arrived."""
        n = int(seconds * rate)
        i = np.arange(n)
        return t0 + ((i // per + 1) * per - 1) / rate, i

    def test_even_grid_from_packet_times(self):
        t, i = self.packets(100)
        v = 100 * np.sin(2 * np.pi * 10 * i / FS)
        x, have, t0 = nap.uniform_signal(t, v)
        self.assertAlmostEqual(len(x) / FS, 100, delta=0.2)
        self.assertGreater(have.mean(), 0.99)
        f = np.fft.rfftfreq(len(x), 1 / FS)[np.argmax(np.abs(np.fft.rfft(x)))]
        self.assertAlmostEqual(f, 10.0, delta=0.05)

    def test_a_slow_band_clock_is_stretched_to_wall_time(self):
        t, i = self.packets(300, rate=FS * 0.995)         # the band really sends 254.7 samples a second
        x, have, _ = nap.uniform_signal(t, 100 * np.sin(2 * np.pi * 10 * i / (FS * 0.995)))
        self.assertAlmostEqual(len(x) / FS, 300, delta=0.2)
        f = np.fft.rfftfreq(len(x), 1 / FS)[np.argmax(np.abs(np.fft.rfft(x)))]
        self.assertAlmostEqual(f, 10.0, delta=0.02)

    def test_a_gap_stays_a_gap(self):
        t1, i1 = self.packets(40)
        t2, i2 = self.packets(40, t0=50.0 + 40 + 15)      # the band was gone for 15 s
        x, have, _ = nap.uniform_signal(np.concatenate([t1, t2]), np.ones(len(i1) + len(i2)))
        self.assertAlmostEqual(len(x) / FS, 95, delta=0.2)
        self.assertAlmostEqual((~have).sum() / FS, 15, delta=0.3)
        self.assertTrue(np.all(x[~have] == 0) and np.allclose(x[have], 1))

    def test_empty(self):
        x, have, _ = nap.uniform_signal([], [])
        self.assertEqual((len(x), len(have)), (0, 0))

    def test_viewer_spectrogram(self):
        t = np.arange(FS * 60) / FS
        x = 50 * np.sin(2 * np.pi * 10 * t)
        have = np.ones(len(x), bool)
        have[FS * 20:FS * 30] = False                     # the band was gone from 20 to 30 s
        when, f, db = nap.spectrogram(x, have)
        self.assertEqual(db.shape, (len(f), len(when)))
        self.assertLessEqual(f[-1], 30.0)
        self.assertAlmostEqual(when[0], 2.0)              # 4 s windows every 2 s: the first is centred at 2 s
        ok = np.isfinite(db[0])
        self.assertTrue(np.all(~ok[(when > 22) & (when < 28)]) and ok[:8].all() and ok[-8:].all())
        self.assertAlmostEqual(f[np.nanargmax(db[:, 0])], 10.0)
        self.assertEqual(nap.spectrogram(x[:100], have[:100])[2].shape[1], 0)     # too short for one window

    def test_viewer_signal_loses_drift_and_hum_only(self):
        t = np.arange(FS * 40) / FS
        eeg = 30 * np.sin(2 * np.pi * 10 * t)
        x = eeg + 500 + 200 * np.sin(2 * np.pi * 0.05 * t) + 80 * np.sin(2 * np.pi * 50 * t)
        y = nap.clean_signal(x)
        self.assertEqual(len(y), len(x))
        self.assertLess(np.abs(y - eeg)[FS:-FS].max(), 5.0)             # of 30: the wave is intact

    def test_nap_viewer_keeps_the_newest_50_minutes(self):
        from xm20.apps.nap_viewer import KEEP_S, newest
        t = list(np.arange(0, KEEP_S + 30, 0.5))          # half a minute too much: left alone for now
        self.assertIs(newest(t, t)[0], t)
        t = list(np.arange(0, KEEP_S + 90, 0.5))          # a minute and a half too much: cut back to 50 minutes
        kept_t, kept_v = newest(t, [2 * x for x in t])
        self.assertAlmostEqual(kept_t[-1] - kept_t[0], KEEP_S, delta=0.5)
        self.assertEqual((kept_t[-1], kept_v[0]), (t[-1], 2 * kept_t[0]))
        self.assertEqual(newest([], []), ([], []))

    def test_nap_samples_run_from_start_to_end(self):
        t = 100.0 + np.arange(FS * 100) / FS
        x, have = nap.nap_samples({"t_start": 110.0, "t_end": 150.0}, t, np.arange(len(t)))
        self.assertEqual((len(x), int(have.sum())), (40 * FS, 40 * FS))
        self.assertAlmostEqual(x[0], 10 * FS, delta=1)


class Files(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(nap, "NAP_DIR", tmp):
            info = a_nap()
            raw_t, raw_v = np.arange(1000) / FS, np.arange(1000) % 200 - 100
            path = nap.save_nap("Ben", "20261202_140000", info, raw_t, raw_v, [(1.0, 0, 50, 60)])
            nap.save_nap("Ben", "20261202_140000", info, raw_t, raw_v)       # a rewrite, as during the nap
            self.assertEqual(nap.list_naps("Ben"), [path])
            self.assertEqual(nap.list_naps(), [path])
            got, t, v = nap.load_nap(path)
            self.assertEqual(got["ticks"], info["ticks"])
            self.assertTrue(np.array_equal(v, raw_v) and np.allclose(t, raw_t))
            self.assertEqual(sorted(os.listdir(os.path.dirname(path))),
                             ["20261202_140000.nap.json", "20261202_140000.raw.npz"])

    def test_volume_is_remembered(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(nap, "NAP_DIR", tmp), \
                mock.patch.object(nap, "SETTINGS", os.path.join(tmp, "settings.json")):
            self.assertEqual(nap.load_volume(), nap.DEFAULT_VOLUME)
            nap.save_volume(0.2)
            self.assertAlmostEqual(nap.load_volume(), 0.2)
            nap.save_settings(live_view=True)             # one setting is saved without losing the other
            self.assertEqual(nap.load_settings(), {"tick_volume": 0.2, "live_view": True})
            with open(nap.SETTINGS, "w") as fh:
                fh.write("not json")
            self.assertEqual((nap.load_settings(), nap.load_volume()), ({}, nap.DEFAULT_VOLUME))


class Track(unittest.TestCase):
    """What the viewer's two ezscore-f graphs are drawn from."""

    def test_readings_laid_out_for_drawing(self):
        c = [0.1, 0.2, 0.3, 0.1, 0.2, 0.1]
        rows = [[1030, 5, *c], [1040, 5, *c], [1050, 1, *c], [1200, 2, *c]]      # then 150 s without a reading
        s, stage, chances = sleepscore.reading_track(rows, 1000)
        self.assertEqual(list(s[:4]), [0, 30, 40, 50])                           # the first reading reaches back 30 s
        self.assertTrue(np.isnan(s[4]) and np.isnan(stage[4]) and np.isnan(chances[4]).all())      # the break
        self.assertEqual(list(s[5:]), [170, 200])
        self.assertEqual([stage[0], stage[3], stage[5], stage[6]], [5, 1, 2, 2])
        self.assertTrue(np.allclose(chances[[0, 3, 6]], c))

    def test_no_readings(self):
        s, stage, chances = sleepscore.reading_track([], 0)
        self.assertEqual((s.shape, stage.shape, chances.shape), ((0,), (0,), (0, 6)))

    def test_saved_score_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            nap_json = os.path.join(tmp, "20261202_140000.nap.json")
            self.assertIsNone(sleepscore.load_result(nap_json))                  # never scored
            result = {"stages": [5, 2], "probs": [[0] * 6, [0] * 6], "usable": [True, True]}
            for text, want in ((json.dumps(result), result), ("{", None), ('{"stages": [5]}', None),
                               (json.dumps({**result, "usable": [True]}), None)):
                with open(sleepscore.result_path(nap_json), "w") as fh:
                    fh.write(text)
                self.assertEqual(sleepscore.load_result(nap_json), want)


class Compare(unittest.TestCase):
    def test_counts(self):
        #            agree  agree  scorer asleep/answering  scorer awake/silent  artifact  mixed   no signal
        stages = [5,     2,     1,                       5,                   6,        2,      2]
        labels = ["awake", "asleep", "awake",            "asleep",            "asleep", "mixed", "asleep"]
        usable = [True, True, True, True, True, True, False]
        c = sleepscore.compare(stages, labels, usable)
        self.assertEqual((c["n"], c["agree"], c["asleep_but_answering"], c["awake_but_silent"]), (4, 2, 1, 1))
        self.assertEqual(c["base"], 0.5)
        self.assertAlmostEqual(c["kappa"], 0.0)

    def test_perfect_and_onset(self):
        stages = [5, 5, 1, 5, 2, 2, 3]
        labels = ["awake", "awake", "awake", "awake", "asleep", "asleep", "asleep"]
        c = sleepscore.compare(stages[:2] + [5] + stages[3:], labels)
        self.assertEqual((c["agree"], c["n"]), (7, 7))
        self.assertAlmostEqual(c["kappa"], 1.0)
        self.assertEqual(sleepscore.compare(stages, labels)["onset_s"], 4 * 30)      # one sleep half-minute alone is not onset

    def test_nothing_to_compare(self):
        c = sleepscore.compare([6, 6], ["awake", "asleep"])
        self.assertEqual((c["n"], c["base"], c["kappa"], c["onset_s"]), (0, None, None, None))

    def test_report(self):
        info = a_nap()                                    # answers for 5 min, then none for about 7
        n = int((info["t_end"] - info["t_start"]) // 30)
        a = nap.analyse(info)
        labels = nap.epoch_labels(a["ticks"], a["rts"], info["t_start"], n)
        stages = [5] * 12 + [2] * (n - 12)
        text = "\n".join(sleepscore.report_lines(info, {"model": "ez6", "stages": stages, "labels": labels,
                                                        "usable": [True] * n}))
        self.assertIn("ezscore-f  WWWWWWWWWWWW2222", text)
        self.assertIn("key press  AAAAAAAAAA", text)
        self.assertIn("Sleep onset: key presses 5:25, ezscore-f 6:00", text)

    def test_nap_signal_starts_at_the_nap_and_marks_gaps(self):
        t = 100.0 + np.arange(FS * 200) / FS              # 200 s of samples, the nap starts 20 s in
        t = np.concatenate([t[:FS * 60], t[FS * 80:]])    # ... and the band is gone from 60 to 80 s
        x, usable = sleepscore.nap_signal({"t_start": 120.0, "t_end": 299.0}, t, np.ones(len(t)))
        self.assertEqual(len(x), 5 * 30 * FS)             # 179 s: five whole half-minutes
        self.assertEqual(usable, [True, False, True, True, True])


if __name__ == "__main__":
    unittest.main()
