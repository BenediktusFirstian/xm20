"""
xm20/rawfocus.py - a focus estimate with no calibration and no trained model, for comparing with the SVM.

    est = RawFocus()
    est.update(extract_row(stream))     once per second, the same rows the SVM gets
    est.p (0..1 smoothed), est.score, est.level, est.state, est.noisy     as on FocusClassifier
    est.warming                         True until WARMUP_S clean seconds have been seen (est.p is None)

How it works
  * the same features as the model, computed live from the raw EEG (focus_model.extract_row)
  * each one is z-scored against a running mean and sd of THIS session, starting from nothing: no collect
    session, no model file, no numbers from an earlier day
  * a fixed formula (WEIGHTS) adds the z-scores up, and a sigmoid turns the sum into 0..1
  * then the same smoothing, levels and leniency as the SVM, so the two can be compared like for like

What it can and cannot say
  * it is RELATIVE: 50% is "your average so far this session". A session spent focused throughout reads as
    average, not as focused. The SVM is anchored by the labelled blocks it was trained on; this is not.
  * it says nothing for the first WARMUP_S clean seconds, and is shaky until it has seen both states.
  * the formula's signs were picked on Ben's 4 collect sessions (2026-11-12), where they pointed the same way
    in every session: more theta and alpha rhythm, a lower spectrum level and less muscle during the focus
    task. Replayed live over those sessions it called 72% of seconds right (the SVM: 72% on a session it had
    not seen), but the signs were chosen on that same data, so expect less on a new day or a new person.
    The textbook engagement index, beta / (alpha + theta), was at chance there (52%), so it is not used.
"""
import math

import numpy as np

from .focus_model import FocusClassifier, MODEL_FEATURES

WEIGHTS = {"theta": 1.0, "alpha": 1.0, "offset": -1.0, "muscle": -1.0}   # + = higher when focused
WARMUP_S = 30          # clean seconds before the first estimate
TAU_S = 900            # after this many seconds the running average forgets slowly (as the SVM's re-centring)
Z_CLIP = 3.0           # one wild second cannot swing the sum
GAIN = 1.2             # sigmoid steepness: a combined z of +1 reads as about 77%


class RunningStats:
    """Running mean and variance of a feature vector: a plain average for the first tau seconds, then an
    exponential one with time constant tau."""

    def __init__(self, tau_s=TAU_S):
        self.tau = float(tau_s)
        self.n = 0.0
        self.seen = 0
        self.mean = self.var = None

    def observe(self, x):
        x = np.asarray(x, dtype=float)
        self.seen += 1
        self.n = self.n * (1 - 1 / self.tau) + 1
        a = 1 / self.n
        if self.mean is None:
            self.mean, self.var = x.copy(), np.zeros_like(x)
            return
        d = x - self.mean
        self.mean = self.mean + a * d
        self.var = (1 - a) * (self.var + a * d * d)

    def z(self, x):
        return (np.asarray(x, dtype=float) - self.mean) / np.sqrt(np.maximum(self.var, 1e-12))


class RawFocus(FocusClassifier):
    """FocusClassifier's smoothing and levels, fed by the fixed formula instead of a model."""

    def __init__(self, ema=0.35, weights=None, warmup_s=WARMUP_S):
        self.weights = dict(weights or WEIGHTS)
        self.warmup_s = warmup_s
        self.stats = RunningStats()
        self.frozen = False               # True: stop learning the running average for a while
        self._norm = math.sqrt(sum(w * w for w in self.weights.values()))
        self._init_live(ema)
        self.user, self.source = None, "raw"
        self.model, self.centring, self.features, self.meta, self.reason = None, None, MODEL_FEATURES, {}, ""

    @property
    def warming(self):
        return self.stats.seen < self.warmup_s

    def describe(self):
        return ("No calibration  ·  live formula on the raw EEG (theta, alpha, signal level, muscle), "
                "relative to this session's own average"), False

    def observe(self, row):
        if row is not None and not self.frozen:
            self.stats.observe([row[k] for k in MODEL_FEATURES])

    def predict_raw(self, row):
        z = np.clip(self.stats.z([row[k] for k in MODEL_FEATURES]), -Z_CLIP, Z_CLIP)
        s = sum(w * z[MODEL_FEATURES.index(k)] for k, w in self.weights.items()) / self._norm
        return 1.0 / (1.0 + math.exp(-GAIN * s))

    def update(self, row):
        if row is None:
            return self.p
        if self.warming:                              # learn only; no estimate yet
            self.track(row)
            if not row.get("artifact"):
                self.observe(row)
            self.last_artifact = bool(row.get("artifact"))
            return None
        return super().update(row)
