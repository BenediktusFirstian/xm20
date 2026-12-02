"""
ezscore_runner.py - runs the ezscore-f sleep scorer on one recording, inside ezscore's own Python.

This file is not run by the toolkit's Python. ezscore-f needs Python 3.9 to 3.11 with TensorFlow 2.15, so
`python tools.py ezscore-setup` builds a separate environment for it and xm20/sleepscore.py starts this file
there:

  <ezscore python> -I ezscore_runner.py IN.npz OUT.json --repo <ezscore clone> [--model ez6]
  <ezscore python> -I ezscore_runner.py --selftest --repo <ezscore clone>
  <ezscore python> -I ezscore_runner.py --serve --repo <ezscore clone>        (a live reading: see serve())

  IN.npz    eeg: the signal in volts, one row per channel or a single row; fs: samples a second
  OUT.json  stages: one number per 30 s (1 N1, 2 N2, 3 N3, 4 REM, 5 wake, 6 artifact); probs: the six
            probabilities behind each, in that order

It imports nothing from the toolkit (keep it that way, and keep it valid for Python 3.9).

ezscore-f: Coon WG, Zerr P, Milsap G, Sikder N, Smith M, Dresler M, Reid M (2025), bioRxiv,
doi:10.1101/2025.06.02.657451. https://github.com/coonwg1/ezscore (MIT licence). The models were trained on
the two forehead channels of the ZMax band.

One channel. The XM20 has a single channel, and a two-channel scorer has to be given something as the second.
Giving the same channel twice is the obvious choice and a bad one: on ezscore's demo night it kept 45% of the
two-channel stages and found 5% of the wake (the model has never seen two identical channels). The channel
with a copy of itself COPY_DELAY_S later as the second kept 82 to 84%, for either of the night's channels,
and found 75 to 90% of the wake; noise or the inverted channel as the second did worse. So that is what
prepare() does. The delay was picked on that one night, of one person, on another band: --selftest prints the
numbers again.

The scorer's own steps are used as they are (preproc: resample to 64 Hz, high-pass at 0.5 Hz, and for ez6 a
robust normalisation of each channel; reshape_for_decoder: 30 s epochs in runs of 100). Only the prediction
loop is written here, because ezscore's ezpredict fails on a recording shorter than 100 epochs (50 minutes),
which is every nap.
"""
import argparse
import json
import os
import sys

os.environ["TF_USE_LEGACY_KERAS"] = "True"          # as ezscore sets it: its models are Keras 2 saved models
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np  # noqa: E402

ORDER = [2, 1, 0, 3, 4, 5]      # the model's columns are N3 N2 N1 REM W ART; reordered to N1 N2 N3 REM W ART
MODELS = ("ez6", "ez6rt")       # ez6: normalised input. ez6rt: microvolts, for live use
COPY_DELAY_S = 2.0              # one channel: the second is the same signal this much later (see above)


def load(repo, model):
    sys.path.insert(0, os.path.join(repo, "src"))
    import mne
    mne.set_log_level("ERROR")
    from tensorflow.keras.models import load_model
    from ezscore.model_utils import preproc, reshape_for_decoder
    return load_model(os.path.join(repo, "model", model), compile=False), preproc, reshape_for_decoder


def prepare(eeg, fs, preproc, normalize=True):
    """Signal in volts (one row, or two) -> ezscore's model-ready array (2 channels at 64 Hz). A single row
    gets a copy of itself, COPY_DELAY_S later, as the second channel."""
    import mne
    eeg = np.atleast_2d(np.asarray(eeg, dtype=float))
    if eeg.shape[0] == 1:
        eeg = np.vstack([eeg[0], np.roll(eeg[0], int(round(COPY_DELAY_S * fs)))])
    info = mne.create_info(["eegl", "eegr"], sfreq=float(fs), ch_types=["eeg", "eeg"])
    data, _ = preproc(mne.io.RawArray(eeg[:2], info, verbose=False), normalize=normalize)
    return data


def predict(model, data, reshape):
    """(stages, probs) for every full 30 s epoch. Each run of up to 100 epochs is predicted on its own, with
    the empty epochs that pad the last run cut off first."""
    out = []
    for seq in reshape(data_as_array=data, fs=64):
        n = int(np.sum(~np.isnan(seq[:, 0, 0])))
        if n:
            out.append(np.asarray(model.predict(seq[None, :n], verbose=0)).reshape(-1, 6))
    probs = np.concatenate(out)[:, ORDER]
    return probs.argmax(axis=1) + 1, probs


def versions():
    import tensorflow as tf
    import mne
    return {"python": sys.version.split()[0], "tensorflow": tf.__version__, "mne": mne.__version__}


def score(args):
    with np.load(args.input) as z:
        eeg, fs = z["eeg"], float(z["fs"])
    model, preproc, reshape = load(args.repo, args.model)
    stages, probs = predict(model, prepare(eeg, fs, preproc, normalize=args.model != "ez6rt"), reshape)
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump({"model": args.model, "epoch_s": 30, "channels_given": int(np.atleast_2d(eeg).shape[0]),
                   "copy_delay_s": COPY_DELAY_S,
                   "stages": [int(s) for s in stages], "probs": np.round(probs, 4).tolist(), **versions()}, fh)


def selftest(args):
    """Score ezscore's own demo night (ZMax, two channels) several ways and print how they compare with its
    two-channel result:
      - ezscore's ezpredict against predict() above: must be identical
      - one channel with its delayed copy, as the XM20 is scored, for each of the two channels
      - one channel given twice: the obvious way, kept here to show why it is not used
      - one channel with its delayed copy after a gentle and after a steep high-pass at 3 Hz, because the XM20
        seems to pass little below 3 Hz and how steeply it cuts is not known"""
    from scipy.signal import butter, sosfilt
    model, preproc, reshape = load(args.repo, args.model)
    from ezscore.model_utils import ezpredict, load_zmax
    raw = load_zmax(os.path.join(args.repo, "data", "zmax", "EEG_L.edf"))
    left, right = raw.get_data(picks="eegl")[0].copy(), raw.get_data(picks="eegr")[0].copy()
    fs = raw.info["sfreq"]
    data, _ = preproc(raw, normalize=True)
    theirs, _ = ezpredict(model=model, data=data)
    two, _ = predict(model, data, reshape)
    short, _ = predict(model, data[:, :int(64 * 30 * 40)], reshape)        # 20 minutes: the nap case
    names = ["N1", "N2", "N3", "REM", "W", "ART"]

    def counts(s):
        return {n: int(np.sum(s == i + 1)) for i, n in enumerate(names)}

    def variant(name, eeg):
        s, _ = predict(model, prepare(eeg, fs, preproc), reshape)
        both = (s != 6) & (two != 6)
        return {"name": name, "same_stage": float(np.mean(s == two)),
                "same_wake_sleep": float(np.mean((s[both] <= 4) == (two[both] <= 4))) if both.any() else None,
                "wake_found": float(np.mean(s[two == 5] == 5)), "artifact": float(np.mean(s == 6)), "stages": counts(s)}

    def cut(x, order):
        return sosfilt(butter(order, 3.0, "hp", fs=fs, output="sos"), x)

    result = {
        "epochs": int(len(two)), "runner_matches_ezscore": float(np.mean(np.asarray(theirs) == two)),
        "short_recording_epochs": int(len(short)), "stages_two_channels": counts(two), "copy_delay_s": COPY_DELAY_S,
        "variants": [variant("left channel + delayed copy", left), variant("right channel + delayed copy", right),
                     variant("left channel given twice", np.vstack([left, left])),
                     variant("left + copy, gentle cut below 3 Hz", cut(left, 1)),
                     variant("left + copy, steep cut below 3 Hz", cut(left, 2))],
        **versions(),
    }
    print("RESULT " + json.dumps(result))


def serve(args):
    """Stay loaded and score on request, for a reading while a recording is still running. Loading the model
    takes most of a minute and one scoring a fraction of a second, so the model is loaded once here.

    When ready this prints the line READY. Then for every line read from the standard input, {"id": 7, "input":
    "IN.npz"} (the file as for a normal run: the signal so far, or its last part), it prints one line: RESULT
    {"id": 7, "stage": 2, "probs": [six numbers]} for the last full 30 s of that signal, or RESULT {"id": 7,
    "error": "..."}. It ends when the input closes. Other lines it prints (ezscore's own messages) mean nothing."""
    model, preproc, reshape = load(args.repo, args.model)
    normalize = args.model != "ez6rt"
    warm = np.random.default_rng(0).standard_normal(64 * 30 * 3) * 1e-5        # the first prediction is the slow one
    predict(model, prepare(warm, 64, preproc, normalize=normalize), reshape)
    print("READY", flush=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        out = {}
        try:
            req = json.loads(line)
            out["id"] = req.get("id")
            with np.load(req["input"]) as z:
                eeg, fs = z["eeg"], float(z["fs"])
            stages, probs = predict(model, prepare(eeg, fs, preproc, normalize=normalize), reshape)
            out.update(stage=int(stages[-1]), probs=[round(float(p), 4) for p in probs[-1]])
        except Exception as e:  # noqa: BLE001 - one bad request must not end the live reading
            out["error"] = f"{type(e).__name__}: {e}"
        print("RESULT " + json.dumps(out), flush=True)


def main():
    p = argparse.ArgumentParser(description="Run ezscore-f on one recording (see the top of this file).")
    p.add_argument("input", nargs="?")
    p.add_argument("output", nargs="?")
    p.add_argument("--repo", required=True, help="a clone of https://github.com/coonwg1/ezscore")
    p.add_argument("--model", default="ez6", choices=MODELS)
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--serve", action="store_true")
    args = p.parse_args()
    if args.selftest:
        selftest(args)
    elif args.serve:
        serve(args)
    elif args.input and args.output:
        score(args)
    else:
        p.error("give IN.npz and OUT.json, or --selftest")


if __name__ == "__main__":
    main()
