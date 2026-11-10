"""Headless tests for xm20/soundscape.py: the mixer is driven directly, no audio device needed.

    python -m unittest discover tests
"""
import math
import os
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20.paths import SOUNDS_DIR
from xm20.soundscape import Mixer, Ramp, colored_noise, label, resolve, wav_source

SR = 8000


def dc_loader(name, sr):
    """Every 'sound' is a constant 1.0, so the rendered output is exactly the sum of the gains."""
    return np.ones((sr, 2), np.float32)


def slope(x, sr, lo=100, hi=3000):
    """Log-log slope of the power spectrum between lo and hi Hz."""
    p = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    edges = np.geomspace(lo, hi, 12)
    fc, pc = [], []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (f >= a) & (f < b)
        fc.append(math.sqrt(a * b))
        pc.append(p[m].mean())
    return np.polyfit(np.log(fc), np.log(pc), 1)[0]


class Noise(unittest.TestCase):
    def test_loops_without_a_seam(self):
        for kind in ("brown_noise", "pink_noise", "white_noise"):
            with self.subTest(kind=kind):
                x = colored_noise(kind, seconds=2, sr=SR)
                inner = np.abs(np.diff(x, axis=0)).max()
                seam = np.abs(x[0] - x[-1]).max()
                self.assertLessEqual(seam, inner)
                self.assertAlmostEqual(float(np.abs(x).max()), 1.0, places=5)
                self.assertEqual(x.shape, (2 * SR, 2))

    def test_spectral_colour(self):
        self.assertAlmostEqual(slope(colored_noise("pink_noise", 4, SR)[:, 0], SR), -1.0, delta=0.25)
        self.assertAlmostEqual(slope(colored_noise("brown_noise", 4, SR)[:, 0], SR), -2.0, delta=0.25)
        self.assertAlmostEqual(slope(colored_noise("white_noise", 4, SR)[:, 0], SR), 0.0, delta=0.25)

    def test_channels_are_independent(self):
        x = colored_noise("pink_noise", 2, SR)
        self.assertLess(abs(np.corrcoef(x[:, 0], x[:, 1])[0, 1]), 0.2)


class Ramps(unittest.TestCase):
    def test_crossfade_keeps_power_constant(self):
        v, n = 0.3, 1000
        out, inn = Ramp(v, 0, 0, n), Ramp(0, v, 0, n)
        f = np.arange(0, n + 1)
        np.testing.assert_allclose(out.at(f) ** 2 + inn.at(f) ** 2, v * v, rtol=1e-9)

    def test_level_change_is_monotonic(self):
        g = Ramp(0.2, 0.25, 0, 1000).at(np.arange(1001))
        self.assertTrue(np.all(np.diff(g) >= 0))
        self.assertAlmostEqual(g[0], 0.2)
        self.assertAlmostEqual(g[-1], 0.25)


class Mixing(unittest.TestCase):
    def mixer(self, **kw):
        return Mixer(sr=SR, loader=dc_loader, **kw)

    def test_fade_in_reaches_the_volume(self):
        m = self.mixer()
        m.play("brown_noise", 0.2, fade_s=1)
        out = m.render(2 * SR)[:, 0]
        self.assertAlmostEqual(float(out[0]), 0.0, places=3)
        self.assertAlmostEqual(float(out[-1]), 0.2, places=5)
        self.assertTrue(np.all(np.diff(out) >= -1e-7))

    def test_crossfade_is_equal_power_and_ends_with_one_sound(self):
        m = self.mixer()
        m.play("a", 0.25, fade_s=0)
        m.render(10)
        m.play("b", 0.25, fade_s=1)
        m.render(SR // 2)
        lv = m.level()
        self.assertAlmostEqual(lv["a"] ** 2 + lv["b"] ** 2, 0.25 ** 2, places=6)
        m.render(SR)
        self.assertEqual(list(m.level()), ["b"])          # the faded-out voice is dropped

    def test_interrupted_fade_continues_from_where_it_was(self):
        m = self.mixer()
        m.play("a", 0.4, fade_s=1)
        m.render(SR // 2)
        before = m.level()["a"]
        m.play("b", 0.4, fade_s=1)                        # change of mind halfway through the fade-in
        self.assertAlmostEqual(m.level()["a"], before, places=9)
        self.assertEqual(m.level()["b"], 0.0)
        m.play("a", 0.4, fade_s=1)                        # and back again: still no jump
        self.assertAlmostEqual(m.level()["a"], before, places=9)

    def test_volume_is_capped(self):
        m = self.mixer(max_volume=0.5)
        m.play("a", 0.9, fade_s=0)
        out = m.render(100)
        self.assertAlmostEqual(float(out.max()), 0.5, places=6)

    def test_output_never_clips_past_full_scale(self):
        m = Mixer(sr=SR, loader=lambda n, sr: np.full((sr, 2), 5.0, np.float32), max_volume=1.0)
        m.play("a", 1.0, fade_s=0)
        self.assertLessEqual(float(np.abs(m.render(100)).max()), 1.0)

    def test_mute_fades_to_silence_and_back(self):
        m = self.mixer()
        m.play("a", 0.2, fade_s=0)
        m.render(10)
        m.mute(True, fade_s=0.1)
        out = m.render(SR // 5)[:, 0]
        self.assertAlmostEqual(float(out[0]), 0.2, places=3)
        self.assertEqual(float(out[-1]), 0.0)
        self.assertTrue(np.all(np.diff(out) <= 1e-7))
        m.mute(False, fade_s=0.1)
        self.assertAlmostEqual(float(m.render(SR // 5)[-1, 0]), 0.2, places=5)

    def test_playback_is_continuous_across_blocks_and_loops(self):
        m = Mixer(sr=SR, loader=lambda n, sr: colored_noise("pink_noise", 0.5, sr))
        m.play("pink_noise", 0.25, fade_s=0)
        out = np.concatenate([m.render(n) for n in [100, 257, 1024, 3000, 4000]])     # crosses the 0.5 s loop
        whole = 0.25 * np.concatenate([colored_noise("pink_noise", 0.5, SR)] * 3)[:len(out)]
        np.testing.assert_allclose(out, whole, atol=1e-6)


class Files(unittest.TestCase):
    def test_wav_is_loaded_resampled_and_made_seamless(self):
        path = os.path.join(tempfile.mkdtemp(), "tone.wav")
        rate, secs = 4000, 1.0
        t = np.arange(int(rate * secs)) / rate
        x = (0.5 * np.sin(2 * math.pi * 3.3 * t) * 32767).astype("<i2")      # 3.3 cycles: the loop point jumps
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(x.tobytes())
        y = wav_source(path, sr=SR)
        self.assertEqual(y.shape[1], 2)
        self.assertAlmostEqual(len(y), SR * secs - int(0.05 * SR), delta=2)
        self.assertAlmostEqual(float(np.abs(y).max()), 1.0, places=5)
        inner = np.abs(np.diff(y[:, 0])).max()
        self.assertLessEqual(abs(y[0, 0] - y[-1, 0]), inner * 1.5)

    def test_names(self):
        self.assertEqual(resolve("pink_noise"), "noise")
        self.assertEqual(resolve("rain"), os.path.join(SOUNDS_DIR, "rain.wav"))
        self.assertEqual(resolve("rain.wav"), os.path.join(SOUNDS_DIR, "rain.wav"))
        self.assertEqual(label(os.path.join("x", "y", "rain.wav")), "rain.wav")


if __name__ == "__main__":
    unittest.main()
