"""
xm20/sleepscore.py - a side test: ezscore-f, a ready-made sleep scorer, checked against the nap recorder's
key presses.

  python tools.py ezscore-setup              build ezscore-f's own environment, once (about 2 GB on disk)
  python tools.py ezscore-setup --check      only say whether it is there
  python tools.py napscore [user]            score that person's newest nap and compare it with the key presses
  python tools.py napscore --session 20261202_140000
  python tools.py napscore --list            every saved nap, with what its key presses say
  python tools.py napscore --keys            the key-press result only, no scorer
  python tools.py napscore --model ez6rt     the scorer's other model, which reads microvolts instead

`python xm20.py nap` with its live view on keeps the scorer loaded and asks it for a reading every 10 seconds
(LiveScorer, below).

ezscore-f (Coon et al. 2025, https://github.com/coonwg1/ezscore, MIT licence) scores sleep in 30 s steps as
wake, N1, N2, N3, REM or artifact. It cannot run in the toolkit's Python: it needs Python 3.9 to 3.11 with
TensorFlow 2.15. So setup puts a Python 3.11 environment and a copy of ezscore's repository (which holds its two
models) in EZ_DIR, outside the project folder, and scoring starts xm20/ezscore_runner.py there.

Why this is a test and not a feature. The scorer was trained on the ZMax band's two forehead channels; the XM20
has one. It is given with a copy of itself 2 s later as the second channel, which on ezscore's own demo night
kept 82 to 84% of the two-channel stages (the same channel twice kept 45%; xm20/ezscore_runner.py). The
difference between left and right, which carries the sideways eye movements of REM sleep, is gone either way.
The XM20 also seems to pass little below 3 Hz, where the slow waves of deep sleep are (seen in awake recordings;
not measured on a sleeping one). On the demo night a gentle cut there kept 64% of the stages and 65% of the
wake; a steep one kept 49% and found no wake at all, calling nearly everything N2. Which of the two the band is
like is not known. The key presses are the only thing here
that knows whether the person slept, so every score is printed beside them, with the share that calling every
half-minute "awake" would have reached. Even then the two do not measure the same thing: people keep answering
through part of N1, so "asleep by the scorer, still answering" in the first minutes need not be the scorer's
mistake.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime

import numpy as np

from . import nap
from .profile import current_user
from .stream import FS

EZ_DIR = os.environ.get("XM20_EZSCORE") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"), "xm20", "ezscore")
VENV, REPO = os.path.join(EZ_DIR, "venv"), os.path.join(EZ_DIR, "repo")
REPO_URL = "https://github.com/coonwg1/ezscore"
PACKAGES = ["tensorflow==2.15.*", "tf_keras==2.15.*", "mne", "huggingface_hub"]
RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ezscore_runner.py")
MODELS = ("ez6", "ez6rt")
CODE = {1: "1", 2: "2", 3: "3", 4: "R", 5: "W", 6: "x"}          # one character per 30 s in the printed strip
NAMES = {5: "wake", 1: "N1", 2: "N2", 3: "N3", 4: "REM", 6: "artifact"}
KEY_CODE = {"awake": "A", "asleep": "S", "mixed": "?", "none": "-"}
MIN_SIGNAL = 0.9            # a half-minute counts when the band sent at least this share of its samples
EPOCH_N = int(nap.EPOCH_S * FS)
LIVE_EPOCHS = 100           # a live reading sees at most this many half-minutes of the past (50 min)


# ------------------------------------------------------------------------------------------------ the environment
def ez_python():
    return os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")


def ready():
    """(True, "") when ezscore-f can be run, else (False, why not)."""
    if not os.path.exists(ez_python()) or not os.path.exists(os.path.join(REPO, "model", "ez6", "saved_model.pb")):
        return False, "not installed. Set it up once with:  python tools.py ezscore-setup"
    return True, ""


def _run(cmd, log, **kw):
    log("  > " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    return subprocess.run(cmd, **kw).returncode


def find_python311():
    for cmd in (["py", "-V:3.11"], ["python3.11"]):
        try:
            out = subprocess.run([*cmd, "-c", "import sys; print(sys.executable)"], capture_output=True, text=True,
                                 timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip().splitlines()[-1]
    return None


def selftest(log=print):
    """Score ezscore's own demo night and say how the result holds up with one channel. True when the runner
    gives exactly what ezscore itself gives."""
    out = subprocess.run([ez_python(), "-I", RUNNER, "--selftest", "--repo", REPO], capture_output=True, text=True)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    if out.returncode or not line:
        log("the self-test failed:\n" + (out.stderr or out.stdout)[-3000:])
        return False
    r = json.loads(line[len("RESULT "):])

    def counts(d):
        return " ".join(f"{k} {v}" for k, v in d.items())

    log(f"ezscore-f runs: Python {r['python']}, TensorFlow {r['tensorflow']}, MNE {r['mne']}")
    log(f"Its demo night ({r['epochs']} half-minutes, ZMax band, two channels): {counts(r['stages_two_channels'])}")
    log(f"  this toolkit's runner gives the same stage as ezscore's own code in {r['runner_matches_ezscore'] * 100:.1f}%")
    log(f"  a 20-minute piece is scored too ({r['short_recording_epochs']} half-minutes)")
    log(f"With one channel, as the XM20 has (the copy comes {r['copy_delay_s']:g} s later), against the two-channel result:")
    log("                                        same   awake/asleep  wake   called")
    log("                                        stage  where scored  found  artifact")
    for v in r["variants"]:
        ws = "  -" if v["same_wake_sleep"] is None else f"{v['same_wake_sleep'] * 100:3.0f}%"
        log(f"  {v['name']:36s}  {v['same_stage'] * 100:3.0f}%      {ws}      {v['wake_found'] * 100:3.0f}%    "
            f"{v['artifact'] * 100:3.0f}%     {counts(v['stages'])}")
    return r["runner_matches_ezscore"] == 1.0


def setup(log=print):
    """Build ezscore-f's environment in EZ_DIR. Safe to run again: finished steps are skipped."""
    log(f"ezscore-f goes to {EZ_DIR}\n(outside the project folder: about 2 GB in tens of thousands of files)")
    os.makedirs(EZ_DIR, exist_ok=True)
    if not os.path.exists(ez_python()):
        py = find_python311()
        if py is None and shutil.which("py"):
            log("\n1. Python 3.11 (from python.org, through the Python install manager)")
            _run(["py", "install", "3.11"], log)
            py = find_python311()
        if py is None:
            log("Python 3.11 was not found. Install it (https://www.python.org/downloads/), then run this again.")
            return 1
        log(f"\n2. A separate environment, with {py}")
        if _run([py, "-m", "venv", VENV], log):
            return 1
    log("\n3. TensorFlow 2.15 and MNE (from PyPI; the large step, about 500 MB to download)")
    # truststore: check certificates against the system's store, as newer pips do by default. Python 3.11's own
    # pip uses a built-in list, which fails behind a network filter that signs with its own certificate.
    if _run([ez_python(), "-m", "pip", "install", "--disable-pip-version-check", "--use-feature=truststore",
             *PACKAGES], log):
        return 1
    if not os.path.exists(os.path.join(REPO, "model", "ez6", "saved_model.pb")):
        log("\n4. ezscore's code, its two models and its demo night (from GitHub, about 100 MB)")
        if _run(["git", "clone", "--depth", "1", REPO_URL, REPO], log):
            return 1
    log("\n5. Self-test (loading TensorFlow takes a minute)")
    if not selftest(log):
        return 1
    log("\nReady. `python tools.py napscore` scores a saved nap.")
    return 0


# ------------------------------------------------------------------------------------------------ scoring
def result_path(nap_json, model="ez6"):
    return nap_json[:-len(".nap.json")] + f".{model}.json"


def nap_signal(info, raw_t, raw_v):
    """(x, usable): the nap's samples from its start, cut to whole half-minutes, and which half-minutes the
    band really sent."""
    x, have = nap.nap_samples(info, raw_t, raw_v)
    n = len(x) // EPOCH_N
    x, have = x[:n * EPOCH_N], have[:n * EPOCH_N]
    return x, [bool(h.mean() >= MIN_SIGNAL) for h in have.reshape(n, EPOCH_N)]


def score(nap_json, model="ez6", timeout=1800):
    """Run ezscore-f on one saved nap. Returns the result (and saves it beside the nap as <name>.<model>.json):
    stages and probs per half-minute, which half-minutes had signal, and the key-press label of each."""
    ok, why = ready()
    if not ok:
        raise RuntimeError("ezscore-f is " + why)
    info, raw_t, raw_v = nap.load_nap(nap_json)
    x, usable = nap_signal(info, raw_t, raw_v)
    if len(usable) < 2:
        raise ValueError("the nap is shorter than a minute: nothing to score")
    if sum(usable) < len(usable) / 2:
        raise ValueError("the band sent no signal for more than half of the nap: not scored")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = os.path.join(tmp, "in.npz"), os.path.join(tmp, "out.json")
        np.savez(src, eeg=x * nap.COUNTS_TO_VOLTS, fs=FS)
        out = subprocess.run([ez_python(), "-I", RUNNER, src, dst, "--repo", REPO, "--model", model],
                             capture_output=True, text=True, timeout=timeout)
        if out.returncode or not os.path.exists(dst):
            raise RuntimeError("the scorer stopped: " + (out.stderr or out.stdout).strip()[-1500:])
        with open(dst, encoding="utf-8") as fh:
            result = json.load(fh)
    a = nap.analyse(info)
    result.update(scored=datetime.now().isoformat(timespec="seconds"), usable=usable,
                  labels=nap.epoch_labels(a["ticks"], a["rts"], info["t_start"], len(result["stages"])))
    with open(result_path(nap_json, model), "w", encoding="utf-8") as fh:
        json.dump(result, fh)
    return result


def load_result(nap_json, model="ez6"):
    """What score() saved for this nap, or None when it was never scored or the file cannot be read."""
    try:
        with open(result_path(nap_json, model), encoding="utf-8") as fh:
            r = json.load(fh)
        return r if len(r["stages"]) == len(r["probs"]) == len(r["usable"]) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def reading_track(readings, t0, epoch_s=nap.EPOCH_S):
    """Readings laid out for drawing against time. readings: [time, stage, six chances], rising in time, each
    one about the epoch_s seconds before its time; t0: the time that is 0 on the graph.
    Returns (s, stage, chances): seconds from t0, the stage and the six chances, one row per point. A run of
    readings begins with one more point, epoch_s before its first reading and with that reading's values, so
    that even a single reading has a width. Runs more than epoch_s apart are separated by a row of NaN, where
    a drawing breaks."""
    rows, before = [], None
    for when, stage, *chances in readings:
        if before is None or when - before > epoch_s:
            if rows:
                rows.append([np.nan] * 8)
            rows.append([when - epoch_s - t0, stage, *chances])
        rows.append([when - t0, stage, *chances])
        before = when
    out = np.array(rows, float).reshape(-1, 8)
    return out[:, 0], out[:, 1], out[:, 2:]


class LiveScorer:
    """ezscore-f kept loaded in its own Python, for a reading while a nap is still being recorded.

        live = LiveScorer()                 # starts loading at once; live.state goes "loading" -> "ready"
        live.submit(x, have, t)             # x: the nap's samples so far (counts, even grid); t: the time now
        for t, stage, probs in live.take(): # the readings that have come back since the last call
        live.close()

    A reading is the stage of the last 30 s, scored together with up to LIVE_EPOCHS half-minutes before it,
    which is all a live reading can know. On ezscore's demo night such a reading matched the one made
    afterwards on the whole night in 79% of half-minutes (92% on awake or asleep), with one channel in both.
    While one request is being scored another is not accepted; a scoring takes under a second."""

    def __init__(self, model="ez6"):
        self.state, self.busy, self.error = "loading", False, ""
        self.results, self.sent, self.n = [], {}, 0
        self.tmp = tempfile.mkdtemp(prefix="xm20_live_")
        ok, why = ready()
        if not ok:
            self.state, self.error = "failed", why
            self.proc = None
            return
        self.proc = subprocess.Popen([ez_python(), "-I", RUNNER, "--serve", "--repo", REPO, "--model", model],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            if line.startswith("READY"):
                self.state = "ready"
            elif line.startswith("RESULT "):
                r = json.loads(line[len("RESULT "):])
                t = self.sent.pop(r.get("id"), None)
                self.busy = False
                if "error" in r:
                    self.error = r["error"]
                elif t is not None:
                    self.results.append((t, r["stage"], r["probs"]))
        if self.state != "closed":
            self.state, self.error = "failed", self.error or "the scorer stopped"

    def submit(self, x, have, t):
        """Ask for a reading of the signal that ends at time t. False, and nothing asked, while the scorer is
        loading or busy, before the first full 30 s, or when the band sent too little of the last 30 s."""
        n = min(len(x) // EPOCH_N, LIVE_EPOCHS)
        if self.state != "ready" or self.busy or n < 1 or have[-EPOCH_N:].mean() < MIN_SIGNAL:
            return False
        path = os.path.join(self.tmp, "live.npz")
        np.savez(path, eeg=np.asarray(x[-n * EPOCH_N:], float) * nap.COUNTS_TO_VOLTS, fs=FS)
        self.n += 1
        self.sent[self.n], self.busy = t, True
        try:
            self.proc.stdin.write(json.dumps({"id": self.n, "input": path}) + "\n")
            self.proc.stdin.flush()
        except OSError:
            self.busy = False
            return False
        return True

    def take(self):
        got, self.results = self.results, []
        return got

    def close(self):
        self.state = "closed"
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)


def compare(stages, labels, usable=None):
    """The scorer's awake / asleep call against the key presses, over the half-minutes where both have one:
    the scorer's stage is not artifact, the band sent signal, and the ticks in it were all answered or all
    missed. base is what calling every half-minute by the commoner key-press label would reach."""
    usable = usable or [True] * len(stages)
    pairs = [(s <= 4, lab == "asleep") for s, lab, ok in zip(stages, labels, usable)
             if ok and s != 6 and lab in ("awake", "asleep")]
    n = len(pairs)
    out = {"n": n, "agree": sum(a == b for a, b in pairs), "keys_asleep": sum(b for _, b in pairs),
           "scorer_asleep": sum(a for a, _ in pairs),
           "asleep_but_answering": sum(a and not b for a, b in pairs),
           "awake_but_silent": sum(b and not a for a, b in pairs), "base": None, "kappa": None, "onset_s": None}
    if n:
        p_keys, p_scorer = out["keys_asleep"] / n, out["scorer_asleep"] / n
        out["base"] = max(p_keys, 1 - p_keys)
        chance = p_keys * p_scorer + (1 - p_keys) * (1 - p_scorer)
        out["kappa"] = (out["agree"] / n - chance) / (1 - chance) if chance < 1 else None
    for k in range(len(stages) - 1):            # the scorer's onset: its first two sleep half-minutes in a row
        if stages[k] <= 4 and stages[k + 1] <= 4:
            out["onset_s"] = k * nap.EPOCH_S
            break
    return out


def strip_lines(stages, labels, usable, per_row=80):
    """The nap as rows of one character per half-minute under a ruler in minutes, 40 minutes to a row."""
    out = []
    for i in range(0, len(stages), per_row):
        j = min(len(stages), i + per_row)
        out += ["  minute     " + "".join(str(k // 2).ljust(10) for k in range(i, j, 10))[:j - i],
                "  ezscore-f  " + "".join(CODE[s] if ok else "." for s, ok in zip(stages[i:j], usable[i:j])),
                "  key press  " + "".join(KEY_CODE[lab] for lab in labels[i:j])]
    return out + ["             W wake   1 2 3 = N1 N2 N3   R REM   x artifact   . no signal",
                  "             A answered   S missed   ? both   - no tick"]


def report_lines(info, result):
    """ezscore-f's result for one nap, beside what the key presses say."""
    stages, labels, usable = result["stages"], result["labels"], result["usable"]
    c = compare(stages, labels, usable)
    a = nap.analyse(info)
    got = [s for s, ok in zip(stages, usable) if ok]
    out = [f"ezscore-f ({result['model']}), from the band's one channel and a delayed copy of it:",
           *strip_lines(stages, labels, usable),
           "  Time in each: " + ", ".join(f"{NAMES[s]} {nap.clock(got.count(s) * nap.EPOCH_S)}"
                                          for s in (5, 1, 2, 3, 4, 6) if got.count(s))]
    if not c["n"]:
        out.append("  No half-minute where both the scorer and the key presses have a call: nothing to compare.")
        return out
    out.append(f"  Same call, awake or asleep, in {c['agree']} of {c['n']} half-minutes: {c['agree'] / c['n'] * 100:.0f}%"
               + (f"  (kappa {c['kappa']:.2f})." if c["kappa"] is not None else "."))
    out.append(f"  Calling every half-minute \"{'asleep' if c['keys_asleep'] * 2 > c['n'] else 'awake'}\" would reach "
               f"{c['base'] * 100:.0f}%: the score has to beat that.")
    out.append(f"  Scorer says asleep while you answered: {c['asleep_but_answering']}.   "
               f"Scorer says awake while you did not answer: {c['awake_but_silent']}.")
    if c["keys_asleep"] in (0, c["n"]):
        out.append("  The key presses give one label only: this nap cannot show whether the scorer tells sleep from wake.")

    def when(s):
        return "none" if s is None else nap.clock(s)

    out.append(f"  Sleep onset: key presses {when(a['onset_s'])}, ezscore-f {when(c['onset_s'])} "
               "(its first two sleep half-minutes in a row).")
    return out


# ------------------------------------------------------------------------------------------------ command line
def cli(argv):
    """python tools.py napscore ... / python tools.py ezscore-setup ..."""
    cmd, rest = argv[0], list(argv[1:])
    if cmd == "setup":
        if "--check" in rest:
            ok, why = ready()
            print(f"ezscore-f is ready in {EZ_DIR}" if ok else f"ezscore-f is {why}")
            return 0 if ok and selftest() else 1
        return setup()

    def opt(flag, default=None):
        if flag in rest and len(rest) > rest.index(flag) + 1:
            value = rest[rest.index(flag) + 1]
            del rest[rest.index(flag):rest.index(flag) + 2]
            return value
        return default

    model, session = opt("--model", "ez6"), opt("--session")
    flags = {f for f in rest if f.startswith("--")}
    names = [r for r in rest if not r.startswith("--")]
    if model not in MODELS:
        print(f"--model must be one of: {', '.join(MODELS)}")
        return 2
    user = names[0] if names else current_user()
    if "--list" in flags:
        naps = nap.list_naps(names[0] if names else None)
        for path in naps:
            info = nap.load_nap(path)[0]
            print(f"{info['user']}  {info['name']}  " + "  ".join(nap.summary_lines(info)[:2]))
        print(f"{len(naps)} nap{'s' if len(naps) != 1 else ''}" if naps else "no naps saved yet:  python xm20.py nap")
        return 0
    naps = nap.list_naps(user) if user else []
    if session:
        naps = [p for p in naps if os.path.basename(p).startswith(session)]
    if not naps:
        print(f"no nap found for {user or 'anyone (no current user: give a name)'}"
              + (f" named {session}" if session else "") + ".  python tools.py napscore --list shows what is saved.")
        return 1
    path = naps[-1]
    info = nap.load_nap(path)[0]
    print(f"{info['user']}  {info['name']}" + ("  (simulated signal)" if info.get("sim") else ""))
    print("\n".join(nap.summary_lines(info)))
    if "--keys" in flags:
        return 0
    ok, why = ready()
    if not ok:
        print(f"\nezscore-f is {why}")
        return 1
    print("\nscoring with ezscore-f (loading TensorFlow takes a minute) ...")
    try:
        result = score(path, model)
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
        print(e)
        return 1
    print("\n".join(report_lines(info, result)))
    print(f"saved: {result_path(path, model)}")
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:] or ["score"]))
