"""
xm20/features.py - signal maths behind the focus features (see focus_model.extract_row, which puts them together).

The forehead electrode sees three things besides the brain: eye movements and blinks below about 3 Hz, and
forehead / jaw muscle above about 20-25 Hz (Whitham 2007: scalp power above 20 Hz fell 10- to 200-fold under
muscle paralysis). So every EEG feature here is taken from 3-25 Hz, and muscle gets one explicit feature of its
own instead of hiding inside "beta" and "gamma".

Fast, from the last 2 s (changes every second):
    f, X = spectrum(raw)              Hann-windowed power spectrum, 0.5 Hz bins
    hjorth(f, X)                      (mobility, complexity) of the 3-25 Hz signal, from its spectral moments
    muscle(raw)                       log10 roughness (RMS of the first difference): forehead and jaw tension
    p2p_max(raw)                      largest peak-to-peak swing in any 0.5 s of the window (big movements)
Slow, from the last 8 s (smoother, about 4 s behind):
    f, P, n = slow_spectrum(ts, v, bad)   median of the 2 s spectra taken every 0.5 s that miss every blink
                                          and clench; n = how many were clean
    aperiodic(f, P)                   (exponent, offset) of a robust 1/f line over 3-25 Hz, the alpha peak left out.
                                      The theta/beta ratio is mostly a stand-in for this exponent (r = 0.77 in 111
                                      people, Donoghue 2020), and the exponent tracks arousal (Lendner 2020)
    periodic(f, P, exp, off)          log10 power ABOVE that 1/f line in theta, alpha and beta: the rhythms
                                      without the slope mixed in
    engage(f, P)                      log10 beta / (alpha + theta), the NASA engagement index (Pope 1995),
                                      beta capped at 25 Hz
"""
import numpy as np

from .stream import FS

FIT_LO, FIT_HI = 3.0, 25.0          # the EEG range: above the eye-movement band, below most of the muscle
ALPHA_SKIP = (7.0, 14.0)            # left out of the 1/f fit, so the alpha peak does not bend the line
BANDS = {"theta": (4.0, 8.0), "alpha": (8.0, 13.0), "beta": (13.0, 25.0)}
FAST_S = 2.0                        # seconds in the fast window
SLOW_S = 8.0                        # seconds in the slow window
SEG_HOP_S = 0.5                     # the slow window's 2 s spectra start every 0.5 s (13 of them in 8 s)
P2P_MAX = 600                       # a 0.5 s swing larger than this is movement, not EEG


def spectrum(sig):
    sig = np.asarray(sig, dtype=float)
    x = sig - sig.mean()
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / FS)
    return f, X


def p2p_max(sig, span=FS // 2):
    """Largest peak-to-peak swing in any non-overlapping `span`-sample piece of the signal."""
    sig = np.asarray(sig, dtype=float)
    return float(max(np.ptp(sig[i:i + span]) for i in range(0, max(len(sig) - span, 0) + 1, span)))


def muscle(sig):
    """log10 of the RMS first difference: fast wiggle, which at the forehead is mostly muscle."""
    sig = np.asarray(sig, dtype=float)
    return float(np.log10(np.sqrt(np.mean(np.diff(sig) ** 2)) + 1e-6))


def hjorth(f, X):
    """Hjorth mobility (Hz, roughly the signal's mean frequency) and complexity (how far from a pure sine,
    1 = a sine), computed on the 3-25 Hz part of the spectrum so blinks and muscle do not dominate them."""
    sel = (f >= FIT_LO) & (f <= FIT_HI)
    fs, p = f[sel], X[sel]
    m0, m2, m4 = p.sum() + 1e-12, (fs ** 2 * p).sum() + 1e-12, (fs ** 4 * p).sum() + 1e-12
    mobility = np.sqrt(m2 / m0)
    return float(mobility), float(np.sqrt(m4 / m2) / mobility)


def slow_spectrum(ts, v, bad=(), seg_s=FAST_S, hop_s=SEG_HOP_S, margin=0.1):
    """Median of the 2 s Hann spectra that start every 0.5 s across the given samples (newest first), skipping
    any that touch a bad (start, end) interval or swing more than P2P_MAX. If none is clean, all of them are
    used. Returns (f, P, number of clean spectra). The median also shrugs off an artifact the detector missed."""
    ts, v = np.asarray(ts, dtype=float), np.asarray(v, dtype=float)
    n, hop = int(seg_s * FS), int(hop_s * FS)
    ends = list(range(len(v), n - 1, -hop)) or [len(v)]
    clean, every = [], []
    for e in ends:
        s = max(e - n, 0)
        f, X = spectrum(v[s:e])
        every.append(X)
        t0, t1 = ts[s] - margin, ts[e - 1] + margin
        if not any(a < t1 and b > t0 for a, b in bad) and p2p_max(v[s:e]) <= P2P_MAX:
            clean.append(X)
    use = clean or every
    return f, np.median(np.vstack(use), axis=0), len(clean)


def aperiodic(f, P):
    """(exponent, offset) of log10 P = offset - exponent * log10 f over 3-25 Hz without the alpha range.
    Theil-Sen (median of all pairwise slopes), so a beta bump or one odd bin cannot tip the line."""
    sel = (f >= FIT_LO) & (f <= FIT_HI) & ~((f >= ALPHA_SKIP[0]) & (f <= ALPHA_SKIP[1]))
    x, y = np.log10(f[sel]), np.log10(P[sel] + 1e-12)
    i, j = np.triu_indices(len(x), 1)
    slope = float(np.median((y[j] - y[i]) / (x[j] - x[i])))
    offset = float(np.median(y - slope * x))
    return -slope, offset


def periodic(f, P, exponent, offset):
    """Mean log10 power above the 1/f line in each band: how much real rhythm there is beyond the slope."""
    resid = np.log10(P + 1e-12) - (offset - exponent * np.log10(np.maximum(f, 1e-6)))
    return {name: float(resid[(f >= lo) & (f < hi)].mean()) for name, (lo, hi) in BANDS.items()}


def engage(f, P):
    """log10 of beta / (alpha + theta) power, beta 13-25 Hz."""
    band = {name: P[(f >= lo) & (f < hi)].sum() for name, (lo, hi) in BANDS.items()}
    return float(np.log10((band["beta"] + 1e-12) / (band["alpha"] + band["theta"] + 1e-12)))
