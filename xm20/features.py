"""
xm20_features.py - signal maths shared by the XM20 programs.

    f, X = spectrum(raw_2s)            # power spectrum of a raw window (numpy array)
    rb   = rel_bands(f, X)             # {'Delta':..,'Theta':..,'Alpha':..,'Beta':..,'Gamma':..} shares of 1-45 Hz
    m    = features(raw_2s, latest)    # rel bands + derived indices + attention/meditation/signal
"""
import numpy as np

from .stream import FS

BAND_DEFS = [("Delta", 1, 4), ("Theta", 4, 8), ("Alpha", 8, 13), ("Beta", 13, 30), ("Gamma", 30, 45)]
INDEX_KEYS = ("relax", "engage", "drowsy", "tension")
FEATURE_KEYS = [b[0] for b in BAND_DEFS] + list(INDEX_KEYS) + ["attention", "meditation"]


def spectrum(sig):
    sig = np.asarray(sig, dtype=float)
    x = sig - sig.mean()
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / FS)
    return f, X


def rel_bands(f, X):
    tot = X[(f >= 1) & (f < 45)].sum() + 1e-9
    return {name: float(X[(f >= lo) & (f < hi)].sum() / tot) for name, lo, hi in BAND_DEFS}


def indices(rb):
    a, b, th, d, g = rb["Alpha"], rb["Beta"], rb["Theta"], rb["Delta"], rb["Gamma"]
    return {
        "relax": a / (b + 1e-6),               # alpha/beta           calm, idle
        "engage": b / (a + th + 1e-6),         # beta/(alpha+theta)   task engagement
        "drowsy": (th + d) / (a + b + 1e-6),   # slow/fast            drowsiness
        "tension": (b + g) / (a + th + 1e-6),  # fast incl. gamma     tension / muscle tone
    }


def features(raw, latest):
    """raw: iterable of the last ~2 s of samples. latest: stream.latest dict."""
    raw = np.asarray(raw, dtype=float)
    f, X = spectrum(raw)
    rb = rel_bands(f, X)
    m = {**rb, **indices(rb),
         "attention": latest.get("attention", 0),
         "meditation": latest.get("meditation", 0),
         "signal": latest.get("poorSignal", 200),
         "p2p": float(raw[-FS // 2:].max() - raw[-FS // 2:].min())}
    return m, f, X


def zscore(value, mean, sd):
    return float((value - mean) / sd) if sd and sd > 1e-9 else 0.0
