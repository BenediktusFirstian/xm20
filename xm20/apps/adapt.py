"""
xm20.py adapt - Adaptive Focus Environment: gently adapts the room to a SUSTAINED change in focus.

  python xm20.py adapt                          # current user, real band
  python xm20.py adapt --user Ben               # pick the person (their focus model, else the shared one)
  python xm20.py adapt --sim                    # fake band; the fake brain switches focus / relax every 8 min
  python xm20.py adapt --simulate-score         # run the scripted scenarios through the state machine, instantly
  python xm20.py adapt --simulate-score spec    # one scenario: dip, spec, flicker, flicker-exit, bad-signal,
                                                #   signal-lost-while-low, cycles, noisy
  python xm20.py adapt --seconds 600            # stop by itself after 10 min
  python xm20.py adapt --no-sound               # leave out the sound (--no-screen: the screen); --dry-run: both
  python xm20.py adapt --no-window              # terminal only, without the small Pause / Quit window
  python xm20.py adapt --demo [FADE_S]          # see and hear default -> low focus -> default in ~40 s, then exit
  python xm20.py adapt --reset-screen           # screen colours back after a session that was killed

Where the focus number comes from
  The same per-second estimate the focus app and the drone use, from the person's own data
  (xm20.focus_model.FocusClassifier): their focus model from `xm20.py collect` when it is usable, otherwise the
  shared 'user' model, otherwise the band's attention score. Each second the last seconds of EEG become one
  feature row (extract_row); seconds with a clench, big movement, poor contact or a flat line are INVALID
  and never move the estimate, and so is every second of a minute with fewer than 20 clean seconds. The focus model z-scores features against a running average of
  this session's valid seconds; that average is frozen while the room is in a changed environment.

What it reacts to (all numbers in CONFIG below)
  * smoothing  : exponential average of the per-second probability, time constant 60 s; invalid seconds skipped
  * hysteresis : FOCUSED above 0.65, leaves below 0.55; LOW_FOCUS below 0.35, leaves above 0.45
  * dwell      : a new state must hold for 3 min without a break before it is accepted
  * cooldown   : 10 min between environment changes, at most 3 per hour. Going back to the default environment
                 skips the cooldown, and a slot in the hourly budget is always kept for it, so the room is never
                 stuck warm
  * bad signal : invalid for 30 s -> UNKNOWN (nothing changes); UNKNOWN for 5 min -> back to the default environment

What it changes
  * screen : warms from 6500 K to 4500 K over 90 s on LOW_FOCUS, and back (xm20/screen.py: the Windows gamma ramp,
             never below 3400 K). Original colours come back on exit, Quit, Ctrl+C, SIGTERM, a crash and when the
             console window is closed; after a hard kill, the next start (or --reset-screen) restores them from
             data/adapt_gamma_backup.json. Warns if Night Light or f.lux would fight over the screen.
  * sound  : a soundscape plays all session (xm20/soundscape.py): brown noise 0.20 by default, an equal-power 20 s
             crossfade to pink noise 0.25 (or a WAV such as sounds/rain.wav) on LOW_FOCUS. Only this app's own
             volume, capped at 0.5. It fades out whenever the session ends.
  --dry-run touches nothing; either way the action log has the same rows, each marked with whether it happened.

Window
  A small always-on-top window shows the state, the smoothed focus and what the room is doing. Pause holds the room
  as it is until Resume (the focus estimate keeps running); Quit, or closing the window, ends the session.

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
import threading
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
            self.blocked = "paused" if math.isinf(self.paused_until) else f"paused for {mmss(self.paused_until - t)}"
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
    way: [(actuator, from_value, to_value, dry_run)]. Sound is real when a SoundPlayer is given, the screen when a
    ScreenWarmth is given."""

    def __init__(self, cfg, sound=None, screen=None):
        self.cfg = cfg
        self.env = DEFAULT_ENV
        self.sound = sound
        self.screen = screen
        self.lock = threading.RLock()          # reset() can come from the console-close handler thread
        self.closed = False

    @property
    def dry_run(self):
        return self.sound is None and self.screen is None      # True when nothing at all is touched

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
        rows = [("screen", f"{k0} K", f"{k} K", self.screen is None),
                ("sound", self._sound_label(self.env), self._sound_label(env), self.sound is None)]
        with self.lock:
            if self.closed:
                return []
            if self.screen:
                self.screen.set_kelvin(k, self.cfg["transitions"]["screen_s"])
            if self.sound:
                self.sound.play(name, vol, self.cfg["transitions"]["sound_crossfade_s"])
            self.env = env
        return rows

    def reset(self):
        """Session end (normal exit, Quit, Ctrl+C, SIGTERM, a crash, console closed): the screen's original colours
        back at once, sound faded out and closed. Safe to call more than once; later calls return no rows."""
        with self.lock:
            if self.closed:
                return []
            self.closed = True
            rows = []
            if self.env != DEFAULT_ENV or (self.screen and self.screen.kelvin != self._target(DEFAULT_ENV)[0]):
                rows.append(("screen", f"{self._target(self.env)[0]} K", f"{self._target(DEFAULT_ENV)[0]} K",
                             self.screen is None))
            rows.append(("sound", self._sound_label(self.env), "off", self.sound is None))
            try:
                if self.screen:
                    self.screen.reset()            # first: it is the one that would otherwise stay wrong
            finally:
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
STATE_COLORS = {FOCUSED: "#05c46b", NEUTRAL: "#0fbcf9", LOW: "#ffa801", UNKNOWN: "#57606f", "PAUSED": "#a55eea"}


class LiveSession:
    """One adapt session on the band. tick() does at most one 1 s step and returns False once it should stop;
    the terminal loop or the little window drives it. close() always runs and always resets the room."""

    def __init__(self, args, cfg=CONFIG):
        from xm20.stream import XM20Stream
        from xm20.profile import current_user, set_current, is_shared
        from xm20.focus_model import FocusClassifier, slug

        self.args, self.cfg = args, cfg
        self.user = slug(args.user or current_user() or "")      # no name at all: the shared "user"
        if not is_shared(self.user):
            set_current(self.user)
        self.clf = FocusClassifier(self.user)
        info, own = self.clf.describe()
        print(f"Adaptive focus environment  -  {self.user}" + ("  (simulated band)" if args.sim else ""))
        print(f"  {info.replace(' · ', ' | ')}")
        if not own:
            print("  !! No focus model for this name: the band's attention score is a weak stand-in.")
        sound = None if args.dry_run or args.no_sound else open_sound(cfg)
        screen = None if args.dry_run or args.no_screen else open_screen(cfg)
        self.env = env = Environment(cfg, sound, screen)
        print_actuators(cfg, env, args)
        print(f"  dwell {mmss(cfg['dwell_s'])}, cooldown {mmss(cfg['cooldown_s'])}, "
              f"max {cfg['max_changes_per_hour']} changes/hour, smoothing {cfg['smoothing_tau_s']:.0f} s")
        print(f"  log: {DB_PATH}    stop with Quit, Ctrl+C or by closing this window\n")

        self.stream = XM20Stream(sim=args.sim).start()
        self.log = SessionLog(DB_PATH, self.user, self.clf.source, env.dry_run, args.sim, cfg)
        self.t0 = self.next_t = time.time()
        self.log.actions(self.t0, env.start(), "session start")
        self.ad = Adapter(cfg, self.t0)
        self.stopping = False
        self.closed = False
        self.paused = False
        self.n_valid = self.n_total = 0
        self.last_print = 0.0
        self.raw, self.valid, self.has_row = None, False, False

    def stop(self, *_):
        self.stopping = True

    def toggle_pause(self):
        """Pause holds the room as it is (no changes) until Resume; the focus estimate keeps running."""
        now = time.time()
        self.paused = not self.paused
        if self.paused:
            self.ad.gov.pause(now, math.inf)
        else:
            self.ad.gov.resume()
        self.log.action(now, "control", "running" if self.paused else "paused",
                        "paused" if self.paused else "running", "button", False)
        print(f"{datetime.fromtimestamp(now):%H:%M:%S}  "
              + ("PAUSED: no changes until Resume" if self.paused else "RESUMED"))

    def tick(self):
        from xm20.focus_model import extract_row
        from xm20.ui import connection_status
        if self.stopping:
            return False
        now = time.time()
        if self.args.seconds and now - self.t0 >= self.args.seconds:
            return False
        if now < self.next_t:
            return True
        self.next_t += self.cfg["step_s"]
        if now - self.next_t > 5:                         # held up (window dragged, PC asleep): don't catch up
            self.next_t = now + self.cfg["step_s"]
        cfg, ad, log, env = self.cfg, self.ad, self.log, self.env
        if self.args.sim:
            self.stream.sim_state = "focus" if int((now - self.t0) // self.args.sim_period) % 2 == 0 else "relax"
        _, _, connected, _ = connection_status(self.stream)
        row = extract_row(self.stream, now) if connected else None
        noisy = self.clf.track(row) if row else False         # under 20 clean seconds in the last minute
        valid = bool(row) and not row["artifact"] and row["lf"] >= cfg["flat_signal"] and not noisy
        if valid:
            # the session re-centring learns from clean seconds, but not while the room is changed: it would
            # slowly learn away the very lapse the change is answering
            if self.clf.centring is not None:
                self.clf.centring.frozen = env.env != DEFAULT_ENV
            self.clf.observe(row)
        raw = self.clf.predict_raw(row) if row else None
        self.raw, self.valid, self.has_row = raw, valid, bool(row)
        transitions, action = ad.step(now, raw if valid else None, valid)
        self.n_total += 1
        self.n_valid += valid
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
        if env.screen:
            err = env.screen.take_error()
            if err:
                log.action(now, "screen", f"{env.screen.kelvin:.0f} K", "refused", err, False)
                print(f"{stamp}  !! {err}")
        if now - self.last_print >= 15:
            self.last_print = now
            print(f"{stamp}  " + "  ".join(self.status_bits(now)))
        return True

    def status_bits(self, now):
        ad, s = self.ad, self.ad.sm.smooth
        bits = ["PAUSED" if self.paused else f"{ad.sm.state:9}", f"focus {s:.2f}" if s is not None else "focus --",
                f"(now {self.raw:.2f})" if self.raw is not None and self.valid else
                "(artifact)" if self.has_row else "(no signal)", f"env {ad.gov.env}"]
        if self.env.screen:
            bits.append(f"screen {self.env.screen.kelvin:.0f} K")
        pend = ad.sm.pending(now)
        if pend:
            bits.append(f"-> {pend[0]} in {mmss(pend[1])}")
        if ad.gov.blocked and not self.paused:
            bits.append(f"waiting: {ad.gov.blocked}")
        bits.append(f"clean {self.n_valid * 100 // max(self.n_total, 1)}%")
        return bits

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.log.actions(time.time(), self.env.reset(), "session end")
        finally:
            self.stream.stop()
            self.log.close()
        print(f"\nstopped after {mmss(time.time() - self.t0)}; {self.n_valid}/{self.n_total} clean seconds; "
              f"screen and sound back to normal. Log: {DB_PATH} (session {self.log.session})")


def print_actuators(cfg, env, args):
    d = cfg["environments"][DEFAULT_ENV]
    why = "--dry-run" if args.dry_run else None
    if env.sound:
        print(f"  SOUND: on ({env.sound.device()}): {env._sound_label(DEFAULT_ENV)}, fading in. "
              f"This app's own volume only (cap {cfg['limits']['max_volume']}).")
    else:
        print(f"  SOUND: dry run ({why or ('--no-sound' if args.no_sound else 'no audio')}): logged only.")
    if env.screen:
        lo = max(cfg["environments"][cfg["state_env"][LOW]]["kelvin"], cfg["limits"]["min_kelvin"])
        print(f"  SCREEN: on: {d['kelvin']} K now, warms to {lo} K over {cfg['transitions']['screen_s']} s on "
              f"sustained low focus; original colours restored on exit.")
    else:
        print(f"  SCREEN: dry run ({why or ('--no-screen' if args.no_screen else 'not available')}): logged only.")


def install_console_close_handler(on_close):
    """Windows: run on_close() when the console window is closed, the user logs off or the PC shuts down (Python
    gets no signal for those and is killed a few seconds later). Ctrl+C / Ctrl+Break are left to Python."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

    def handler(event):
        if event in (2, 5, 6):                  # CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT
            try:
                on_close()
            except Exception:
                pass
            return True
        return False
    fn = handler_type(handler)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(fn, True)
    return fn                                   # keep a reference, or ctypes frees the callback


def run_live(args, cfg=CONFIG):
    session = LiveSession(args, cfg)
    keep = install_console_close_handler(session.env.reset)     # the screen must not stay warm
    try:
        signal.signal(signal.SIGTERM, session.stop)
    except (ValueError, OSError):
        pass
    try:
        if args.no_window or not run_window(session):
            while session.tick():
                time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        session.close()
        del keep


def run_window(session):
    """A small always-on-top window: state, focus, what the room is doing, Pause / Resume and Quit.
    Returns False if Tk is not available (the caller then runs in the terminal only)."""
    try:
        import tkinter as tk
        from xm20.ui import BG, FG, DIM, PANEL, FONT, sharp_windows
        sharp_windows()
        root = tk.Tk()
    except Exception as e:
        print(f"  (no window: {e}; running in the terminal)")
        return False
    root.title(f"XM20 adapt - {session.user}")
    root.configure(bg=BG)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    state = tk.Label(root, font=(FONT, 20, "bold"), fg="#1e272e", width=16, pady=8)
    state.pack(fill="x", padx=10, pady=(10, 4))
    line1 = tk.Label(root, font=(FONT, 11), fg=FG, bg=BG)
    line1.pack(padx=10)
    line2 = tk.Label(root, font=(FONT, 10), fg=DIM, bg=BG)
    line2.pack(padx=10, pady=(0, 8))
    row = tk.Frame(root, bg=BG)
    row.pack(pady=(0, 10))
    style = dict(font=(FONT, 11, "bold"), width=10, relief="flat", bg=PANEL, fg=FG, activebackground="#485460",
                 activeforeground=FG, cursor="hand2")
    pause = tk.Button(row, text="Pause", command=session.toggle_pause, **style)
    pause.pack(side="left", padx=5)
    tk.Button(row, text="Quit", command=session.stop, **style).pack(side="left", padx=5)
    root.protocol("WM_DELETE_WINDOW", session.stop)
    signal.signal(signal.SIGINT, session.stop)            # Ctrl+C in the terminal while Tk owns the main loop
    errors = []

    def report(exc, val, tb):
        import traceback
        traceback.print_exception(exc, val, tb)
        errors.append(val)
        session.stop()
    root.report_callback_exception = report

    def loop():
        if not session.tick():
            root.destroy()
            return
        now = time.time()
        ad, env = session.ad, session.env
        name = "PAUSED" if session.paused else ad.sm.state
        state.configure(text=name.replace("_", " "), bg=STATE_COLORS.get(name, "#808e9b"))
        s = ad.sm.smooth
        focus = f"focus {s:.2f}" if s is not None else "focus --"
        room = "warm" if ad.gov.env != DEFAULT_ENV else "normal"
        scr = f"screen {env.screen.kelvin:.0f} K" if env.screen else "screen: dry run"
        line1.configure(text=f"{focus}   room {room}   {scr}")
        pend = ad.sm.pending(now)
        bits = [f"-> {pend[0].replace('_', ' ')} in {mmss(pend[1])}"] if pend else []
        if ad.gov.blocked and not session.paused:
            bits.append(f"waiting: {ad.gov.blocked}")
        if not bits:
            bits.append(f"clean signal {session.n_valid * 100 // max(session.n_total, 1)}%")
        line2.configure(text="   ".join(bits))
        pause.configure(text="Resume" if session.paused else "Pause")
        root.after(200, loop)

    root.after(0, loop)
    root.mainloop()
    import gc
    del root, state, line1, line2, row, pause, loop, report
    gc.collect()                    # free Tk here, on its own thread, not later in the band's thread
    if errors:
        raise errors[0]
    return True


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


def open_screen(cfg):
    """ScreenWarmth for the displays, or None (with the reason printed). Warns about Night Light / f.lux."""
    try:
        from xm20.screen import ScreenWarmth, display_conflicts
        screen = ScreenWarmth.open(cfg["limits"]["min_kelvin"])
    except Exception as e:
        print(f"  !! screen unavailable: {e}")
        return None
    if screen.recovered:
        print("  !! the screen was still tinted by a session that did not exit cleanly: original colours restored.")
    for w in display_conflicts():
        print(f"  !! {w}: it changes the screen colour too and will fight with adapt. Turn it off while adapt runs.")
    return screen.start()


def describe_env(cfg, env):
    from xm20.soundscape import label
    e = cfg["environments"][env]
    return (f"{max(e['kelvin'], cfg['limits']['min_kelvin'])} K, "
            f"{label(e['sound'])} {min(e['volume'], cfg['limits']['max_volume']):.2f}")


def demo(cfg, fade_s, args):
    """Run the room through default -> low focus -> default with short fades: hear and see both, then stop."""
    sound = None if args.no_sound else open_sound(cfg)
    screen = None if args.no_screen else open_screen(cfg)
    if not sound and not screen:
        print("nothing to demo: no sound and no screen")
        return 1
    cfg["transitions"].update(sound_crossfade_s=fade_s, screen_s=fade_s)
    env = Environment(cfg, sound, screen)
    keep = install_console_close_handler(env.reset)
    low = cfg["state_env"][LOW]
    t0 = time.time()

    def hold(seconds, what):
        print(f"  {mmss(time.time() - t0)}  {what}")
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(min(2.0, max(0.0, end - time.time())))
            bits = [f"screen {screen.kelvin:.0f} K"] if screen else []
            if sound:
                bits += [f"{k} {v:.2f}" for k, v in sound.mixer.level().items()]
            print(f"         {'  '.join(bits)}")

    print(f"Demo: {'screen ' if screen else ''}{'sound ' if sound else ''}with {fade_s:g} s fades "
          f"(live adapt uses {CONFIG['transitions']['screen_s']} s screen, "
          f"{CONFIG['transitions']['sound_crossfade_s']} s sound). Ctrl+C to stop.")
    try:
        env.start()
        hold(cfg["transitions"]["sound_fade_in_s"] + 3, f"default: {describe_env(cfg, DEFAULT_ENV)}")
        env.apply(low)
        hold(fade_s + 6, f"-> {low}: {describe_env(cfg, low)}")
        env.apply(DEFAULT_ENV)
        hold(fade_s + 4, f"-> default: {describe_env(cfg, DEFAULT_ENV)}")
    except KeyboardInterrupt:
        pass
    finally:
        env.reset()
        del keep
    print(f"  {mmss(time.time() - t0)}  stopped; screen and sound back to normal"
          + (f" ({sound.underruns} audio underruns)" if sound and sound.underruns else ""))
    return 0


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="xm20.py adapt", description="Adaptive focus environment")
    ap.add_argument("--user", help="whose focus model to use (default: last user)")
    ap.add_argument("--sim", action="store_true", help="fake band instead of the real one")
    ap.add_argument("--sim-period", type=float, default=480, help="with --sim: seconds per focus / relax phase")
    ap.add_argument("--dry-run", action="store_true", help="touch nothing: log the intended changes only")
    ap.add_argument("--no-sound", action="store_true", help="no audio (sound changes are logged as a dry run)")
    ap.add_argument("--no-screen", action="store_true", help="leave the screen alone (logged as a dry run)")
    ap.add_argument("--no-window", action="store_true", help="terminal only, no Pause / Quit window")
    ap.add_argument("--demo", "--sound-test", dest="demo", nargs="?", type=float, const=8.0, metavar="FADE_S",
                    help="show both environments and the changes between them with short fades (default 8 s), "
                         "then exit; --no-sound / --no-screen leave one out")
    ap.add_argument("--reset-screen", action="store_true",
                    help="put the screen's colours back after a session that did not exit cleanly, then exit")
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
    if args.reset_screen:
        from xm20.screen import reset_screen
        print(reset_screen())
        return 0
    if args.demo is not None:
        return demo(copy.deepcopy(CONFIG), args.demo, args)
    run_live(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
