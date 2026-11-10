"""
xm20.py adapt - Adaptive Focus Environment: gently adapts the room to a SUSTAINED change in focus.

  python xm20.py adapt                          # current user, real band
  python xm20.py adapt --user Ben               # pick the person (their focus model, else their baseline)
  python xm20.py adapt --sim                    # fake band; the fake brain switches focus / relax every 8 min
  python xm20.py adapt --simulate-score         # run the scripted scenarios through the state machine, instantly
  python xm20.py adapt --simulate-score spec    # one scenario: dip, spec, flicker, flicker-exit, bad-signal,
                                                #   signal-lost-while-low, cycles, noisy
  python xm20.py adapt --seconds 600            # stop by itself after 10 min
  python xm20.py adapt --no-sound               # no audio; --dry-run touches nothing at all

Where the focus number comes from
  The same per-second estimate the focus app and the drone use, from the person's own data
  (xm20.focus_model.FocusClassifier): their focus SVM from `xm20.py collect` when it is usable, otherwise their
  eyes-open baseline from `xm20.py baseline`, otherwise the band's attention score. Each second the last 2 s of
  EEG become one feature row (extract_row); seconds with a clench, blink, big movement, poor contact or a flat
  line are INVALID and never move the estimate.

What it reacts to (all numbers in CONFIG below)
  * smoothing  : exponential average of the per-second probability, time constant 60 s; invalid seconds skipped
  * hysteresis : FOCUSED above 0.65, leaves below 0.55; LOW_FOCUS below 0.35, leaves above 0.45
  * dwell      : a new state must hold for 3 min without a break before it is accepted
  * cooldown   : 10 min between environment changes, at most 3 per hour. Going back to the default environment
                 skips the cooldown, and a slot in the hourly budget is always kept for it, so the room is never
                 stuck warm
  * bad signal : invalid for 30 s -> UNKNOWN (nothing changes); UNKNOWN for 5 min -> back to the default environment

What it changes (build phase 3, first half)
  * sound  : REAL. A soundscape plays all session (xm20/soundscape.py): brown noise 0.20 by default, an
             equal-power 20 s crossfade to pink noise 0.25 (or a WAV such as sounds/rain.wav) on LOW_FOCUS. Only this
             app's own volume, capped at 0.5. It fades out on exit, Ctrl+C, SIGTERM or a crash.
  * screen : still a dry run; its backend comes next behind the same Environment.apply()/reset().
  --dry-run touches nothing and --no-sound keeps quiet; either way the action log has the same rows, each marked
  with whether it really happened.

  python xm20.py adapt --sound-test [FADE_S]    # hear both soundscapes and the crossfades, then exit

Log: data/adapt.db (SQLite): windows (one row per second), states, actions, self_reports, sessions.
"""
import argparse
import collections
import copy
import json
import math
import os
import random
import signal
import sqlite3
import sys
import time
from datetime import datetime

from xm20.paths import DATA_DIR

# ------------------------------------------------------------------------------------------------ config
CONFIG = {
    "step_s": 1.0,                  # one estimate per second (2 s window), as in the rest of the toolkit
    "smoothing_tau_s": 60.0,
    "thresholds": {"focused_enter": 0.65, "focused_exit": 0.55, "low_enter": 0.35, "low_exit": 0.45},
    "dwell_s": 180.0,
    "cooldown_s": 600.0,
    "max_changes_per_hour": 3,
    "bad_signal_freeze_s": 30.0,
    "bad_signal_reset_s": 300.0,
    "flat_signal": 1.0,             # a window whose last-second amplitude is below this is a dead electrode
    "environments": {
        "default":   {"kelvin": 6500, "sound": "brown_noise", "volume": 0.20},
        "low_focus": {"kelvin": 4500, "sound": "pink_noise", "volume": 0.25},
    },
    "state_env": {"FOCUSED": "default", "NEUTRAL": "default", "LOW_FOCUS": "low_focus"},
    "transitions": {"screen_s": 90, "sound_crossfade_s": 20, "sound_fade_in_s": 5, "sound_fade_out_s": 1},
    "limits": {"min_kelvin": 3400, "max_volume": 0.5},
}

FOCUSED, NEUTRAL, LOW, UNKNOWN = "FOCUSED", "NEUTRAL", "LOW_FOCUS", "UNKNOWN"
DEFAULT_ENV = "default"
DB_PATH = os.path.join(DATA_DIR, "adapt.db")


def mmss(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


# ------------------------------------------------------------------------------------------------ state machine
class FocusStateMachine:
    """Smoothed focus -> FOCUSED / NEUTRAL / LOW_FOCUS / UNKNOWN, with hysteresis, dwell and bad-signal handling.

    Time is always passed in (update(t, ...)), never read from the system clock, so tests can fast-forward."""

    def __init__(self, cfg, t0):
        self.cfg = cfg
        self.alpha = 1.0 - math.exp(-cfg["step_s"] / cfg["smoothing_tau_s"])
        self.smooth = None
        self.state = NEUTRAL
        self.state_since = t0
        self.cand, self.cand_since = None, None
        self.last_valid_t = t0
        self.before_unknown = None
        self.unknown_reset = False          # UNKNOWN lasted long enough that the room goes back to default

    def _target(self, s):
        th, st = self.cfg["thresholds"], self.state
        if st == FOCUSED and s >= th["focused_exit"]:
            return FOCUSED
        if st == LOW and s <= th["low_exit"]:
            return LOW
        if s > th["focused_enter"]:
            return FOCUSED
        if s < th["low_enter"]:
            return LOW
        return NEUTRAL

    def _why(self, target, s):
        th = self.cfg["thresholds"]
        d = mmss(self.cfg["dwell_s"])
        if target == FOCUSED:
            return f"smoothed focus {s:.2f}, above {th['focused_enter']} for {d}"
        if target == LOW:
            return f"smoothed focus {s:.2f}, below {th['low_enter']} for {d}"
        if self.state == FOCUSED:
            return f"smoothed focus {s:.2f}, below {th['focused_exit']} for {d}"
        return f"smoothed focus {s:.2f}, above {th['low_exit']} for {d}"

    def _go(self, t, new, reason):
        tr = (t, self.state, new, reason, self.smooth)
        self.state, self.state_since = new, t
        self.cand, self.cand_since = None, None
        return tr

    def update(self, t, score, valid):
        """Feed one window. Returns a list of transitions (t, from, to, reason, smoothed)."""
        out = []
        if valid and score is not None:
            if self.state == UNKNOWN:
                if self.unknown_reset or self.smooth is None:
                    self.smooth = score                       # stale after a long gap: start over
                    out.append(self._go(t, NEUTRAL, "signal back after a long gap: starting over"))
                else:
                    out.append(self._go(t, self.before_unknown, "signal back"))
                self.unknown_reset = False
            else:
                self.smooth = score if self.smooth is None else self.smooth + self.alpha * (score - self.smooth)
            self.last_valid_t = t
            target = self._target(self.smooth)
            if target == self.state:
                self.cand, self.cand_since = None, None
            elif target != self.cand:
                self.cand, self.cand_since = target, t
            elif t - self.cand_since >= self.cfg["dwell_s"]:
                out.append(self._go(t, target, self._why(target, self.smooth)))
        else:
            gap = t - self.last_valid_t
            if self.state != UNKNOWN and gap > self.cfg["bad_signal_freeze_s"]:
                self.before_unknown = self.state
                out.append(self._go(t, UNKNOWN, f"no clean signal for {gap:.0f} s: holding the environment"))
            elif self.state == UNKNOWN and not self.unknown_reset and t - self.state_since >= self.cfg["bad_signal_reset_s"]:
                self.unknown_reset = True
        return out

    def desired_env(self):
        """Environment this state asks for, or None to hold whatever is there."""
        if self.state == UNKNOWN:
            return DEFAULT_ENV if self.unknown_reset else None
        return self.cfg["state_env"][self.state]

    def pending(self, t):
        """(candidate state, seconds left of its dwell) or None."""
        if self.cand is None:
            return None
        return self.cand, max(0.0, self.cfg["dwell_s"] - (t - self.cand_since))


class EnvironmentGovernor:
    """Decides WHEN the environment may change: cooldown, hourly budget, pause. Says nothing about how."""

    def __init__(self, cfg, env=DEFAULT_ENV):
        self.cfg = cfg
        self.env = env
        self.changes = collections.deque()       # times of recent changes
        self.last_change_t = -math.inf
        self.paused_until = -math.inf
        self.blocked = ""                         # why the wanted change is waiting, for the status line

    def pause(self, t, seconds):
        self.paused_until = t + seconds

    def resume(self):
        self.paused_until = -math.inf

    def step(self, t, want, reason):
        """Returns (t, from_env, to_env, reason) when the environment should change now, else None."""
        self.blocked = ""
        if want is None or want == self.env:
            return None
        if t < self.paused_until:
            self.blocked = f"paused for {mmss(self.paused_until - t)}"
            return None
        while self.changes and t - self.changes[0] >= 3600:
            self.changes.popleft()
        n, cap = len(self.changes), self.cfg["max_changes_per_hour"]
        if want == DEFAULT_ENV:
            if n + 1 > cap:                      # cannot happen while away-moves keep a slot free; kept as a guard
                self.blocked = "hourly limit reached"
                return None
        else:
            wait = self.cfg["cooldown_s"] - (t - self.last_change_t)
            if wait > 0:
                self.blocked = f"cooldown {mmss(wait)}"
                return None
            if n + 2 > cap:                      # keep one slot for the way back to default
                self.blocked = f"hourly limit: {mmss(3600 - (t - self.changes[0]))}"
                return None
        action = (t, self.env, want, reason)
        self.env = want
        self.changes.append(t)
        self.last_change_t = t
        return action


class Adapter:
    """State machine + governor. One call per window: step(t, score, valid) -> (transitions, action or None)."""

    def __init__(self, cfg, t0, env=DEFAULT_ENV):
        self.cfg = cfg
        self.sm = FocusStateMachine(cfg, t0)
        self.gov = EnvironmentGovernor(cfg, env)
        self.last_reason = ""

    def step(self, t, score, valid):
        trans = self.sm.update(t, score, valid)
        if trans:
            self.last_reason = f"{trans[-1][1]} -> {trans[-1][2]}: {trans[-1][3]}"
        if self.sm.state == UNKNOWN and self.sm.unknown_reset:
            self.last_reason = f"no clean signal for {mmss(self.cfg['bad_signal_reset_s'])}: back to default"
        want = self.sm.desired_env()
        if want not in (None, DEFAULT_ENV) and want != self.gov.env and self.sm.cand is not None:
            # a change held back by cooldown / budget must not fire while the state is already on its way out
            self.gov.blocked = f"state leaving {self.sm.state}"
            return trans, None
        return trans, self.gov.step(t, want, self.last_reason)


# ------------------------------------------------------------------------------------------------ environment
def describe_change(cfg, frm, to):
    from xm20.soundscape import label
    a, b = cfg["environments"][frm], cfg["environments"][to]
    k = max(b["kelvin"], cfg["limits"]["min_kelvin"])
    v = min(b["volume"], cfg["limits"]["max_volume"])
    tr = cfg["transitions"]
    return (f"screen {a['kelvin']} K -> {k} K over {tr['screen_s']} s, sound {label(a['sound'])} {a['volume']:.2f} "
            f"-> {label(b['sound'])} {v:.2f} (crossfade {tr['sound_crossfade_s']} s)")


class Environment:
    """Puts an environment on the actuators. Each actuator is real or a dry run, and the log rows are the same either
    way: [(actuator, from_value, to_value, dry_run)]. Sound is real when a SoundPlayer is given; the screen is always
    a dry run until its backend lands."""

    def __init__(self, cfg, sound=None):
        self.cfg = cfg
        self.env = DEFAULT_ENV
        self.sound = sound

    @property
    def dry_run(self):
        return self.sound is None              # True while nothing at all is touched

    def _target(self, env):
        e = self.cfg["environments"][env]
        return max(e["kelvin"], self.cfg["limits"]["min_kelvin"]), e["sound"], min(e["volume"], self.cfg["limits"]["max_volume"])

    def _sound_label(self, env):
        from xm20.soundscape import label
        _, name, vol = self._target(env)
        return f"{label(name)} {vol:.2f}"

    def start(self):
        """Session start: the default soundscape fades in. The screen is assumed to be at its default."""
        _, name, vol = self._target(DEFAULT_ENV)
        if self.sound:
            self.sound.play(name, vol, self.cfg["transitions"]["sound_fade_in_s"])
        return [("sound", "off", self._sound_label(DEFAULT_ENV), self.sound is None)]

    def apply(self, env):
        k0 = self._target(self.env)[0]
        k, name, vol = self._target(env)
        rows = [("screen", f"{k0} K", f"{k} K", True),
                ("sound", self._sound_label(self.env), self._sound_label(env), self.sound is None)]
        if self.sound:
            self.sound.play(name, vol, self.cfg["transitions"]["sound_crossfade_s"])
        self.env = env
        return rows

    def reset(self):
        """Session end (also on Ctrl+C, SIGTERM or a crash): screen back to default, sound faded out and closed."""
        rows = []
        if self.env != DEFAULT_ENV:
            rows.append(("screen", f"{self._target(self.env)[0]} K", f"{self._target(DEFAULT_ENV)[0]} K", True))
        rows.append(("sound", self._sound_label(self.env), "off", self.sound is None))
        if self.sound:
            self.sound.stop(self.cfg["transitions"]["sound_fade_out_s"])
        self.env = DEFAULT_ENV
        return rows


# ------------------------------------------------------------------------------------------------ log
class SessionLog:
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS sessions (session TEXT PRIMARY KEY, user TEXT, started TEXT, source TEXT,
                                         dry_run INTEGER, sim INTEGER, config TEXT);
    CREATE TABLE IF NOT EXISTS windows (ts REAL, session TEXT, valid INTEGER, raw_score REAL, smooth_score REAL,
                                        state TEXT, features TEXT);
    CREATE TABLE IF NOT EXISTS states (ts REAL, session TEXT, from_state TEXT, to_state TEXT, reason TEXT,
                                       smooth_score REAL);
    CREATE TABLE IF NOT EXISTS actions (ts REAL, session TEXT, actuator TEXT, from_value TEXT, to_value TEXT,
                                        reason TEXT, dry_run INTEGER);
    CREATE TABLE IF NOT EXISTS self_reports (ts REAL, session TEXT, rating INTEGER);
    """

    def __init__(self, path, user, source, dry_run, sim, cfg):
        if path != ":memory:":
            os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(self.SCHEMA)
        self.session = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.dry_run = int(dry_run)
        self.db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?)",
                        (self.session, user, datetime.now().isoformat(timespec="seconds"), source,
                         self.dry_run, int(sim), json.dumps(cfg)))
        self.n = 0

    def window(self, t, valid, raw, smooth, state, row):
        feats = None
        if row:
            feats = json.dumps({k: (round(v, 5) if isinstance(v, float) else v) for k, v in row.items() if k != "t"})
        self.db.execute("INSERT INTO windows VALUES (?,?,?,?,?,?,?)",
                        (t, self.session, int(valid), raw, smooth, state, feats))
        self.n += 1
        if self.n % 10 == 0:
            self.db.commit()

    def state(self, t, frm, to, reason, smooth):
        self.db.execute("INSERT INTO states VALUES (?,?,?,?,?,?)", (t, self.session, frm, to, reason, smooth))
        self.db.commit()

    def action(self, t, actuator, frm, to, reason, dry_run):
        self.db.execute("INSERT INTO actions VALUES (?,?,?,?,?,?,?)",
                        (t, self.session, actuator, frm, to, reason, int(dry_run)))
        self.db.commit()

    def actions(self, t, rows, reason):
        for actuator, frm, to, dry in rows:
            self.action(t, actuator, frm, to, reason, dry)

    def close(self):
        try:
            self.db.commit()
            self.db.close()
        except sqlite3.Error:
            pass


# ------------------------------------------------------------------------------------------------ scenarios
def _square(mid, amp, half):
    return lambda lt, rng: mid + (amp if int(lt // half) % 2 == 0 else -amp)


def _noisy(mean, sd):
    return lambda lt, rng: rng.gauss(mean, sd)


SCENARIOS = {
    "dip": {
        "about": "10 min focused, a 30 s dip, 10 min focused: the dip must change nothing",
        "segments": [(600, 0.8), (30, 0.2), (600, 0.8)],
        "expect": [],
    },
    "spec": {
        "about": "10 min high -> 30 s dip -> 10 min low -> 10 min recovery: one change to warm, one back",
        "segments": [(600, 0.8), (30, 0.2), (600, 0.2), (600, 0.8)],
        "expect": ["low_focus", "default"],
    },
    "flicker": {
        "about": "neutral, then 10 min flickering +-0.05 around 0.65, then 10 min around 0.35: nothing changes",
        "segments": [(300, 0.5), (600, _square(0.65, 0.05, 20)), (300, 0.5), (600, _square(0.35, 0.05, 20))],
        "expect": [],
    },
    "flicker-exit": {
        "about": "8 min low (one change), then 15 min flickering around the 0.45 exit: no change back",
        "segments": [(480, 0.15), (900, _square(0.45, 0.05, 20))],
        "expect": ["low_focus"],
    },
    "bad-signal": {
        "about": "5 min neutral, then 10 min of very low scores on INVALID windows, then neutral: nothing changes",
        "segments": [(300, 0.5), (600, 0.1, False), (300, 0.5)],
        "expect": [],
    },
    "signal-lost-while-low": {
        "about": "8 min low (warm), 6 min no signal (back to default after 5 min), 6 min low again: "
                 "the second warm-up waits for cooldown and the hourly budget",
        "segments": [(480, 0.15), (360, 0.15, False), (360, 0.15)],
        "expect": ["low_focus", "default"],
    },
    "cycles": {
        "about": "3 hours alternating 7 min low / 7 min high: never more than 3 changes in any hour",
        "segments": [(420, 0.15), (420, 0.85)] * 13,
        "expect": None,
    },
    "noisy": {
        "about": "realistic: per-second noise (sd 0.2) and 15% artifact seconds, mean 0.6 -> 0.25 -> 0.6, 15 min each",
        "segments": [(900, _noisy(0.6, 0.2), 0.15), (900, _noisy(0.25, 0.2), 0.15), (900, _noisy(0.6, 0.2), 0.15)],
        "expect": ["low_focus", "default"],
    },
}


def scenario_series(name, step=1.0, seed=7):
    """[(t, score, valid)] for a scenario. A segment is (seconds, score[, valid]) where score is a number or
    f(t_in_segment, rng), and valid is True / False / a probability of an invalid window."""
    rng = random.Random(seed)
    out, t = [], 0.0
    for seg in SCENARIOS[name]["segments"]:
        dur, score = seg[0], seg[1]
        valid = seg[2] if len(seg) > 2 else True
        for i in range(int(dur / step)):
            s = score(i * step, rng) if callable(score) else score
            v = valid if isinstance(valid, bool) else rng.random() >= valid
            out.append((t, min(1.0, max(0.0, s)), v))
            t += step
    return out


def run_series(series, cfg=CONFIG):
    """Push a series through a fresh Adapter. Returns (transitions, actions)."""
    ad = Adapter(cfg, series[0][0])
    transitions, actions = [], []
    for t, s, v in series:
        tr, act = ad.step(t, s, v)
        transitions += tr
        if act:
            actions.append(act)
    return transitions, actions


def max_per_hour(actions):
    times = [a[0] for a in actions]
    return max((sum(1 for u in times if t <= u < t + 3600) for t in times), default=0)


def simulate(names, cfg=CONFIG, quiet=False):
    """Run scenarios at full speed and print their timelines. Returns True if every expectation held."""
    ok_all = True
    for name in names:
        sc = SCENARIOS[name]
        series = scenario_series(name, cfg["step_s"])
        transitions, actions = run_series(series, cfg)
        print(f"\n== {name}: {sc['about']}")
        if not quiet:
            events = [(t, 0, f"state  {a} -> {b}   ({why})") for t, a, b, why, _ in transitions]
            events += [(t, 1, f"ACTION {a} -> {b}: {describe_change(cfg, a, b)}") for t, a, b, _ in actions]
            for t, _, text in sorted(events):
                print(f"   {mmss(t)}  {text}")
            print(f"   {mmss(series[-1][0])}  end")
        got = [a[2] for a in actions]
        mph = max_per_hour(actions)
        ok = mph <= cfg["max_changes_per_hour"] and (sc["expect"] is None or got == sc["expect"])
        ok_all &= ok
        exp = "at most %d per hour" % cfg["max_changes_per_hour"] if sc["expect"] is None else (sc["expect"] or "none")
        print(f"   result: {len(actions)} action(s) {got or ''}, max {mph} in any hour; expected {exp}   "
              f"{'PASS' if ok else 'FAIL'}")
    return ok_all


# ------------------------------------------------------------------------------------------------ live
def run_live(args, cfg=CONFIG):
    from xm20.stream import XM20Stream
    from xm20.profile import current_user, set_current, is_shared
    from xm20.focus_model import FocusClassifier, extract_row, slug
    from xm20.ui import connection_status

    user = slug(args.user or current_user() or "")       # no name at all: the shared "user"
    if not is_shared(user):
        set_current(user)
    clf = FocusClassifier(user)
    info, own = clf.describe()
    print(f"Adaptive focus environment  -  {user}" + ("  (simulated band)" if args.sim else ""))
    print(f"  {info.replace(' · ', ' | ')}")
    if not own:
        print("  !! No baseline or focus model for this name: the band's attention score is a weak stand-in.")
    sound = None if args.dry_run or args.no_sound else open_sound(cfg)
    env = Environment(cfg, sound)
    d = cfg["environments"][DEFAULT_ENV]
    if sound:
        print(f"  SOUND: on ({sound.device()}): {env._sound_label(DEFAULT_ENV)}, fading in. "
              f"This app's own volume only (cap {cfg['limits']['max_volume']}).")
    else:
        print("  SOUND: dry run (" + ("--dry-run" if args.dry_run else "--no-sound" if args.no_sound else "no audio")
              + "): changes are printed and logged only.")
    print(f"  SCREEN: dry run (backend not built yet): stays at {d['kelvin']} K.")
    print(f"  dwell {mmss(cfg['dwell_s'])}, cooldown {mmss(cfg['cooldown_s'])}, "
          f"max {cfg['max_changes_per_hour']} changes/hour, smoothing {cfg['smoothing_tau_s']:.0f} s")
    print(f"  log: {DB_PATH}    Ctrl+C to stop\n")

    stream = XM20Stream(sim=args.sim).start()
    log = SessionLog(DB_PATH, user, clf.source, env.dry_run, args.sim, cfg)
    t0 = time.time()
    log.actions(t0, env.start(), "session start")
    ad = Adapter(cfg, t0)
    stopping = {"flag": False}

    def on_term(*_):
        stopping["flag"] = True
    try:
        signal.signal(signal.SIGTERM, on_term)
    except (ValueError, OSError):
        pass

    n_valid = n_total = 0
    last_print = 0.0
    next_t = t0
    try:
        while not stopping["flag"]:
            now = time.time()
            if now < next_t:
                time.sleep(min(0.2, next_t - now))
                continue
            next_t += cfg["step_s"]
            if args.sim:
                stream.sim_state = "focus" if int((now - t0) // args.sim_period) % 2 == 0 else "relax"
            _, _, connected, _ = connection_status(stream)
            row = extract_row(stream, now) if connected else None
            raw = clf.predict_raw(row) if row else None
            valid = bool(row) and not row["artifact"] and row["lf"] >= cfg["flat_signal"]
            transitions, action = ad.step(now, raw if valid else None, valid)
            n_total += 1
            n_valid += valid
            log.window(now, valid, raw, ad.sm.smooth, ad.sm.state, row)
            stamp = datetime.fromtimestamp(now).strftime("%H:%M:%S")
            for t, a, b, why, s in transitions:
                log.state(t, a, b, why, s)
                print(f"{stamp}  state  {a} -> {b}   ({why})")
            if action:
                t, a, b, why = action
                rows = env.apply(b)
                log.actions(t, rows, why)
                dry = [r[0] for r in rows if r[3]]
                print(f"{stamp}  ACTION {a} -> {b}: {describe_change(cfg, a, b)}"
                      + (f"  [dry run: {', '.join(dry)}]" if dry else ""))
            if now - last_print >= 15:
                last_print = now
                s = ad.sm.smooth
                pend = ad.sm.pending(now)
                bits = [f"{stamp}  {ad.sm.state:9}",
                        f"focus {s:.2f}" if s is not None else "focus --",
                        f"(now {raw:.2f})" if raw is not None and valid else "(artifact)" if row else "(no signal)",
                        f"env {ad.gov.env}"]
                if pend:
                    bits.append(f"-> {pend[0]} in {mmss(pend[1])}")
                if ad.gov.blocked:
                    bits.append(f"waiting: {ad.gov.blocked}")
                bits.append(f"clean {n_valid * 100 // max(n_total, 1)}%")
                print("  ".join(bits))
            if args.seconds and now - t0 >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        try:
            log.actions(time.time(), env.reset(), "session end")
        finally:
            stream.stop()
            log.close()
        print(f"\nstopped after {mmss(time.time() - t0)}; {n_valid}/{n_total} clean seconds; "
              f"environment reset to default, sound off. Log: {DB_PATH} (session {log.session})")


def open_sound(cfg):
    """SoundPlayer with every environment's sound loaded, or None (with the reason printed) if audio is unavailable."""
    try:
        from xm20.soundscape import SoundPlayer
        player = SoundPlayer(cfg["limits"]["max_volume"])
        for e in cfg["environments"].values():
            player.preload(e["sound"])          # a missing WAV fails here, before anything plays
        return player.start()
    except Exception as e:
        print(f"  !! sound unavailable: {e}")
        return None


def sound_test(cfg, fade_s):
    """Play the two soundscapes and the crossfades between them, with shorter fades, then stop."""
    player = open_sound(cfg)
    if not player:
        return 1
    env = Environment(cfg, player)
    low = cfg["state_env"][LOW]
    t0 = time.time()

    def hold(seconds, what):
        print(f"  {mmss(time.time() - t0)}  {what}")
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(min(2.0, max(0.0, end - time.time())))
            lv = "  ".join(f"{k} {v:.2f}" for k, v in player.mixer.level().items())
            print(f"         {lv or 'silent'}")

    print(f"Sound test on {player.device()}: crossfades of {fade_s:g} s (live adapt uses "
          f"{cfg['transitions']['sound_crossfade_s']} s). Ctrl+C to stop.")
    try:
        env.start()
        hold(cfg["transitions"]["sound_fade_in_s"] + 5, f"default: {env._sound_label(DEFAULT_ENV)}, fading in")
        cfg_fade = cfg["transitions"]["sound_crossfade_s"]
        cfg["transitions"]["sound_crossfade_s"] = fade_s
        try:
            env.apply(low)
            hold(fade_s + 6, f"-> {low}: {env._sound_label(low)}, equal-power crossfade")
            env.apply(DEFAULT_ENV)
            hold(fade_s + 4, f"-> default: {env._sound_label(DEFAULT_ENV)}")
        finally:
            cfg["transitions"]["sound_crossfade_s"] = cfg_fade
    except KeyboardInterrupt:
        pass
    finally:
        env.reset()
    print(f"  {mmss(time.time() - t0)}  stopped" + (f" ({player.underruns} audio underruns)" if player.underruns else ""))
    return 0


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="xm20.py adapt", description="Adaptive focus environment")
    ap.add_argument("--user", help="whose focus model / baseline to use (default: last user)")
    ap.add_argument("--sim", action="store_true", help="fake band instead of the real one")
    ap.add_argument("--sim-period", type=float, default=480, help="with --sim: seconds per focus / relax phase")
    ap.add_argument("--dry-run", action="store_true", help="touch nothing: log the intended changes only")
    ap.add_argument("--no-sound", action="store_true", help="no audio (sound changes are logged as a dry run)")
    ap.add_argument("--sound-test", nargs="?", type=float, const=6.0, metavar="FADE_S",
                    help="play both soundscapes and the crossfades between them (default 6 s fades), then exit")
    ap.add_argument("--simulate-score", nargs="?", const="all", metavar="SCENARIO",
                    help="run scripted scenarios through the state machine instantly: "
                         + ", ".join(SCENARIOS) + " or all")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this many seconds")
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)

    if args.simulate_score:
        names = list(SCENARIOS) if args.simulate_score == "all" else [args.simulate_score]
        bad = [n for n in names if n not in SCENARIOS]
        if bad:
            ap.error(f"unknown scenario {bad[0]!r}; choose from {', '.join(SCENARIOS)}")
        return 0 if simulate(names) else 1
    if args.sound_test is not None:
        return sound_test(copy.deepcopy(CONFIG), args.sound_test)
    run_live(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
