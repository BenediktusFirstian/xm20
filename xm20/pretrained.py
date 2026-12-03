"""
xm20/pretrained.py - live focus readings from two models that were trained on other people's EEG.

  SingLEM    a one-channel "foundation" model (github.com/ttlabtuat/SingLEM, MIT licence). It turns each second
             of signal into 16 learned numbers and gives no reading by itself: an SVM is trained on those
             numbers from the person's own collect sessions, exactly as their focus model is trained on our own
             features. So it needs collect sessions, like the focus model.
  BrainFlow  BrainFlow's ready-made "mindfulness" score (focused against relaxed): a fixed formula over five
             band powers, trained on a 4-channel BrainBit headband. Used as shipped, no training, anyone.

Measured on Ben's 5 sessions (2026-12-03, experiments/pretrained_models.py): our own features 70%, SingLEM
61-64%, BrainFlow's score 50%, where it called 95% of the seconds focused. They are here to be looked at beside
the focus model, not because they read focus better.

Both need packages the toolkit does not (PyTorch, BrainFlow), so they live in their own Python outside the
project folder, as ezscore-f does (sleepscore.py), and the apps talk to xm20/pretrained_runner.py running there:

    python tools.py pretrained-setup            build that environment, once (about 250 MB to download)
    python tools.py pretrained-setup --check    say whether it is there and working
    python tools.py pretrained-train [user]     train the person's SingLEM classifier now and print its score
                                                (the apps do this by themselves when their sessions have changed)

In an app:
    link = LiveModels(user)                     # starts loading at once; link.state: loading / training / ready
    link.submit(stream, now, artifact)          # once a second: the last 8 s of signal go to the models
    est = ModelFocus(link, "singlem")           # or "brainflow": the usual smoothing and levels on its reading
    est.poll()                                  # once a second; est.p, est.level, est.state as on FocusClassifier
    link.close()
"""
import json
import os
import subprocess
import sys
import threading
import time

import numpy as np

from .focus_model import FocusClassifier, MODEL_FEATURES, slug
from .paths import MODEL_DIR
from .stream import FS

PRE_DIR = os.environ.get("XM20_PRETRAINED") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"), "xm20", "pretrained")
VENV, SRC = os.path.join(PRE_DIR, "venv"), os.path.join(PRE_DIR, "singlem_src")
CHECKPOINT = os.path.join(SRC, "SingLEM", "checkpoints", "singlem_downstream_included.pt")
RAW_URL = "https://raw.githubusercontent.com/ttlabtuat/SingLEM/main/"
FILES = ["LICENSE", "SingLEM/__init__.py", "SingLEM/model.py", "SingLEM/checkpoints/checksums.json",
         "SingLEM/checkpoints/singlem_downstream_included.pt"]
PACKAGES = ["numpy", "scipy", "scikit-learn", "joblib", "brainflow"]
TORCH_INDEX = "https://download.pytorch.org/whl/cpu"           # the CPU build: a tenth the size of the default one
RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pretrained_runner.py")

WINDOW_S = 8                # seconds of signal behind every reading, as the slow window of our own features
MARGIN_S = 0.1              # widening of every cut: sample times arrive in packets about this long
STALE_S = 3.0               # a reading older than this is not shown
KEYS = ("singlem", "brainflow")
NAMES = {"singlem": "SingLEM", "brainflow": "BrainFlow"}
LABELS = {"singlem": "SingLEM + your sessions", "brainflow": "BrainFlow's mindfulness score"}


# ------------------------------------------------------------------------------------------------ the environment
def pre_python():
    return os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")


def ready():
    """(True, "") when the models can be run, else (False, why not)."""
    if not os.path.exists(pre_python()) or not os.path.exists(CHECKPOINT):
        return False, "not installed. Set it up once with:  python tools.py pretrained-setup"
    return True, ""


def model_path(user):
    return os.path.join(MODEL_DIR, f"{slug(user)}_singlem.joblib")


def _run(cmd, log, **kw):
    log("  > " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    return subprocess.run(cmd, **kw).returncode


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch(log):
    """SingLEM's model code and one checkpoint, into SRC. The checkpoint is checked against the sha256 the
    authors publish beside it; a file that does not match is removed."""
    import urllib.request
    for rel in FILES:
        dest = os.path.join(SRC, *rel.split("/"))
        if os.path.exists(dest) and os.path.getsize(dest):
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        log(f"  {rel}")
        try:
            with urllib.request.urlopen(RAW_URL + rel, timeout=120) as r, open(dest + ".part", "wb") as fh:
                fh.write(r.read())
            os.replace(dest + ".part", dest)
        except OSError as e:
            log(f"could not download {RAW_URL + rel}: {e}")
            return 1
    with open(os.path.join(SRC, "SingLEM", "checkpoints", "checksums.json"), encoding="utf-8") as fh:
        want = json.load(fh)[os.path.basename(CHECKPOINT)]["sha256"]
    if _sha256(CHECKPOINT) != want:
        os.remove(CHECKPOINT)
        log("the checkpoint does not match its published checksum; it was removed. Run this again.")
        return 1
    return 0


def selftest(log=print):
    out = subprocess.run([pre_python(), "-I", RUNNER, "--selftest", "--src", SRC], capture_output=True, text=True)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    if out.returncode or not line:
        log("the self-test failed:\n" + (out.stderr or out.stdout)[-3000:])
        return False
    r = json.loads(line[len("RESULT "):])
    log(f"SingLEM runs: Python {r['python']}, PyTorch {r['torch']}, {r['parameters'] / 1e6:.1f} million weights, "
        f"one reading in {r['singlem_ms']:.0f} ms")
    log(f"BrainFlow runs: version {r['brainflow']}, mindfulness of plain noise {r['brainflow_noise']:.2f}")
    return True


def setup(log=print):
    """Build the environment in PRE_DIR. Safe to run again: finished steps are skipped."""
    from .sleepscore import find_python311
    log(f"SingLEM and BrainFlow go to {PRE_DIR}\n(outside the project folder: about 1 GB once unpacked)")
    os.makedirs(PRE_DIR, exist_ok=True)
    if not os.path.exists(pre_python()):
        py = find_python311()
        if py is None:
            log("Python 3.11 was not found. Install it (https://www.python.org/downloads/, or `py install 3.11`), "
                "then run this again.")
            return 1
        log(f"\n1. A separate environment, with {py}")
        if _run([py, "-m", "venv", VENV], log):
            return 1
    pip = [pre_python(), "-m", "pip", "install", "--disable-pip-version-check", "--use-feature=truststore"]
    log("\n2. PyTorch, the CPU build (from pytorch.org, about 200 MB to download)")
    if _run([*pip, "--index-url", TORCH_INDEX, "torch"], log):
        return 1
    log("\n3. BrainFlow, SciPy and scikit-learn (from PyPI)")
    if _run([*pip, *PACKAGES], log):
        return 1
    log("\n4. SingLEM's model code and weights (from GitHub, 13 MB, MIT licence)")
    if _fetch(log):
        return 1
    log("\n5. Self-test")
    if not selftest(log):
        return 1
    log("\nReady. The focus app shows both readings; the drone can fly on either (M).")
    return 0


# ------------------------------------------------------------------------------------------------ what is sent
def bad_ranges(ts, intervals, margin=MARGIN_S):
    """The (start, end) times of blinks and clenches as [first, one past last] sample positions in a window
    whose sample times are ts, each widened by `margin` seconds. Cuts outside the window are left out."""
    ts = np.asarray(ts, dtype=float)
    out = []
    for a, b in intervals:
        lo = int(np.searchsorted(ts, a - margin, "left"))
        hi = int(np.searchsorted(ts, b + margin, "right"))
        if hi > lo:
            out.append([lo, hi])
    return out


def window(stream, now):
    """(samples, cuts) for one reading: the last WINDOW_S seconds exactly as the band sent them (the runner
    filters them itself, as it did in training) and the blinks and clenches inside them (bad_ranges)."""
    tail = list(stream.raw_in)[-WINDOW_S * FS:]
    ts = [t for t, _ in tail]
    return [int(v) for _, v in tail], bad_ranges(ts, stream.bad_intervals(now, WINDOW_S + 1))


# ------------------------------------------------------------------------------------------------ the live link
class LiveModels:
    """SingLEM and BrainFlow kept loaded in their own Python, for a reading every second.

    state  "off" (not installed, see .error), "loading", "training" (the person's SingLEM classifier is being
           fitted first: their sessions changed), "ready", "failed" (see .error) or "closed"
    info   once ready: {"singlem": the classifier's report, or {"error": why there is none}, "brainflow": {...}}
    last   the newest answer: {"id", "t", "artifact", "singlem": 0..1 or None, "brainflow": 0..1 or None}
    A request is dropped while the one before it is still being answered (an answer takes about 50 ms)."""

    def __init__(self, user):
        self.user = slug(user)
        self.state, self.error, self.info, self.last = "loading", "", {}, None
        self.busy, self.n, self.proc = False, 0, None
        ok, why = ready()
        if not ok:
            self.state, self.error = "off", why
            return
        self.proc = subprocess.Popen(
            [pre_python(), "-I", RUNNER, "--serve", "--src", SRC, "--user", self.user],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            if line.startswith("STATUS "):
                if self.state != "closed":
                    self.state = line.split()[1]
            elif line.startswith("READY "):
                self.info = json.loads(line[len("READY "):])
                if self.state != "closed":
                    self.state = "ready"
            elif line.startswith("RESULT "):
                r = json.loads(line[len("RESULT "):])
                self.busy = False
                if "error" in r:
                    self.error = r["error"]
                else:
                    self.last = r
        if self.state != "closed":
            self.state, self.error = "failed", self.error or "the model process stopped"

    def submit(self, stream, now, artifact=False):
        """Ask for a reading of the signal that ends now. False, and nothing asked, while the models are not
        ready, still answering, or the band has sent under two seconds."""
        if self.state != "ready" or self.busy:
            return False
        raw, cuts = window(stream, now)
        if len(raw) < 2 * FS:
            return False
        self.n += 1
        self.busy = True
        try:
            self.proc.stdin.write(json.dumps({"id": self.n, "t": now, "artifact": bool(artifact), "raw": raw,
                                              "bad": cuts}) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            self.busy = False
            return False
        return True

    def available(self, key):
        """True when this model can give readings for this person (False while loading)."""
        return self.state == "ready" and "error" not in self.info.get(key, {"error": ""})

    def why(self, key):
        """One line on why there is no reading from this model yet, or "" when there can be."""
        if self.state == "off":
            return f"{NAMES[key]} is {self.error}"
        if self.state == "loading":
            return f"loading {NAMES[key]}..."
        if self.state == "training":
            return "training SingLEM on your sessions (about a minute)..." if key == "singlem" else "loading BrainFlow..."
        if self.state in ("failed", "closed"):
            return f"{NAMES[key]} stopped: {self.error}" if self.error else f"{NAMES[key]} stopped"
        return self.info.get(key, {}).get("error", "")

    def describe(self, key):
        """One line on what this model's reading is worth, for a header or a name screen."""
        why = self.why(key)
        if why:
            return why
        if key == "singlem":
            m = self.info["singlem"]
            luck = f", luck reaches {m['chance_95'] * 100:.0f}%" if m.get("chance_95") else ""
            return (f"SingLEM + your {m['n_sessions']} session(s): {m['cv_accuracy'] * 100:.0f}% on a session it had "
                    f"not seen{luck}")
        return "BrainFlow's mindfulness score, as shipped: trained on another headband, not checked against your sessions"

    def close(self):
        self.state = "closed"
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()


class ModelFocus(FocusClassifier):
    """FocusClassifier's smoothing, levels and leniency on one model's reading from a LiveModels link, so it can
    be compared like for like with the focus model, or fly the drone. Call poll() once a second; it takes in
    the link's newest answer once. Seconds the app marked as artifact hold the last estimate, as everywhere."""

    def __init__(self, link, key, ema=0.35):
        self.link, self.key = link, key
        self._seen = None
        self._init_live(ema)
        self.user, self.source = link.user, key
        self.model, self.centring, self.features, self.meta, self.reason = None, None, MODEL_FEATURES, {}, ""

    @property
    def waiting(self):
        """Why there is no reading, or "" when there is one."""
        if self.p is not None and self.fresh:
            return ""
        return self.link.why(self.key) or "reading your signal..."

    @property
    def fresh(self):
        r = self.link.last
        return bool(r) and time.time() - r["t"] < STALE_S

    def describe(self):
        return self.link.describe(self.key), self.key == "singlem" and self.link.available("singlem")

    def predict_raw(self, row):
        return float(row[self.key])

    def poll(self):
        """Take in the link's newest answer, if it has not been taken yet. Returns the smoothed estimate."""
        r = self.link.last
        if not r or r["id"] == self._seen:
            return self.p
        self._seen = r["id"]
        if r.get(self.key) is None:                     # this model had nothing to say about that window
            self.track(r)
            return self.p
        return self.update(r)


# ------------------------------------------------------------------------------------------------ command line
def cli(argv):
    """python tools.py pretrained-setup [--check] / python tools.py pretrained-train [user]"""
    from .profile import current_user
    cmd, rest = argv[0], list(argv[1:])
    if cmd == "setup":
        if "--check" in rest:
            ok, why = ready()
            print(f"SingLEM and BrainFlow are in {PRE_DIR}" if ok else f"SingLEM and BrainFlow are {why}")
            return 0 if ok and selftest() else 1
        return setup()
    ok, why = ready()
    if not ok:
        print(f"SingLEM is {why}")
        return 1
    user = slug(rest[0] if rest else current_user() or "")
    if not user:
        print("whose sessions? give a name:  python tools.py pretrained-train NAME")
        return 2
    print(f"training {user}'s SingLEM classifier (about a minute) ...")
    out = subprocess.run([pre_python(), "-I", RUNNER, "--train", "--src", SRC, "--user", user],
                         capture_output=True, text=True)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    if out.returncode or not line:
        print("training failed:\n" + (out.stderr or out.stdout)[-3000:])
        return 1
    m = json.loads(line[len("RESULT "):])
    if "error" in m:
        print(m["error"])
        return 1
    print(f"SingLEM + {user}'s {m['n_sessions']} session(s), {m['n_clean']} clean seconds, leave-one-session-out:")
    print(f"  {m['cv_accuracy'] * 100:.1f}% of seconds right; with the block labels shuffled the same test reaches "
          f"{m['chance_95'] * 100:.1f}% (95th percentile)")
    print("  per session: " + "  ".join(f"{s} {a * 100:.0f}%" for s, a in m["per_session"].items()))
    print(f"saved: {model_path(user)}")
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:] or ["setup", "--check"]))
