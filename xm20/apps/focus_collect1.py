"""
xm20.py collect1 - a second way to collect training data: STEADY / UNSTEADY inside one task, instead of
collect's FOCUS task against RELAX breathing. It trains the same SVM, on all of the user's sessions of both kinds.

  python xm20.py collect1                      # asks for a name (pre-filled with the current user)
  python xm20.py collect1 --runs 2             # pre-select 2 runs (1 to 3; default 3)
  python xm20.py collect1 --practice           # practise first even if this name has done collect1 before
  python xm20.py collect1 --sim --auto simtest --runs 2 --run-s 60 --probe-s 20    # headless test

Why (reports/Focus and unfocus labelling methods.md): collect's two classes are two different things to do, so
its model learns "on a task" against "resting". Here both classes come from the same task, with the same
screen, eyes and hands, and only how well it is going differs.

The task: one letter a second fades into the next at the dot. Press SPACE for every letter except X; hold back
on X. Be accurate and keep an even pace, no racing. A run lasts 6 minutes; a session is 3 runs with a break
between them (about 22 minutes). During a run nothing is scored on screen and nothing beeps.

About once a minute a question interrupts: "Just before this, your attention was:" with one key per answer
(1 on the letters, 2 on how I am doing, 3 pulled away by something, 4 on unrelated thoughts, 5 blank or sleepy,
0 not sure). The answers do not make the labels. They are saved to check the labels and the model against.

The labels, per second, worked out at the end of the session (xm20/steady.py):
  steady    the third of a run where the reaction times were most even
  unsteady  the third where they were most erratic, the seconds before a wrong press (on X) or a missed press,
            and 3 or more missed presses in a row
  not used  the third in between, the first 10 s of a run, the 5 s after a question, a mistake's own second and
            the seconds after it, 30 s or more without any press
Reaction times are compared with the average of their own quarter of the run, so slowing down over a run is not
read as unsteadiness. "Steady" is not the same as focused: a steady hand with the mind elsewhere exists. The
labels mean "how the task was going", and the thought probes are there to show how far that agrees with what
you noticed yourself.

Saved per session, in data/focus/<user>/: <timestamp>.csv (one feature row a second with its label, steadiness
and probe answer, task = "steady"), <timestamp>.raw.npz (raw EEG, as collect) and <timestamp>.task.json (every
letter, key press and answer, so the labels can be worked out again if the rules change).

Before training, the labels are checked from the key presses alone: are the ups and downs of the steadiness
trace larger than chance (if not, the session is saved but its labels are left out of training), do erratic
stretches hold more mistakes, does the trace repeat between odd and even letters, and were presses more uneven
before "off task" answers. These need no EEG, so they are meaningful even on a weak electrode contact.
"""
import json
import math
import random
import sys
import threading
import time
from datetime import datetime

from xm20 import steady as st
from xm20.stream import FS
from xm20.profile import set_current, is_shared
from xm20.focus_model import (extract_row, save_session, append_session_index, load_rows, clean_rows, load_meta,
                              list_sessions, slug, format_report, FEATURE_VERSION, STEADY_TASK)
from xm20.ui import BG, FG, DIM, PANEL, GREEN, ORANGE, BLUE, FONT, beep, connection_status
from xm20.apps.focus_collect import (CollectApp, SIM, AUTO, arg, CANVAS_W, DOT_Y, INTRO_S, CONTACT_GOOD_S,
                                     CONTACT_TIMEOUT_S)

RUNS = min(3, max(1, arg("--runs", 3, int)))
RUN_S = arg("--run-s", 360.0, float)
PROBE_S = arg("--probe-s", 60.0, float)        # average time between thought probes; each gap is 0.75 to 1.25 of it
PRACTICE_S = 40.0
PROBE_TIMEOUT_S = 30.0                         # an unanswered question is skipped after this long
RESUME_S = 1.5                                 # the dot alone, between an answer and the letters coming back
LATE_PRESS_S = 0.6                             # a press this soon after a run or segment ends still counts for it
REAL_P = 0.05                                  # the labels are used when the trace beats chance at this level
FADE_STEPS = 32
LETTER_FONT = (FONT, 64, "bold")


def _mix(x):
    """The colour x of the way from the background to the text colour (0 = invisible, 1 = fully there)."""
    a, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5)), (int(FG[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(p + (q - p) * x):02x}" for p, q in zip(a, b))


SHADES = [_mix(i / FADE_STEPS) for i in range(FADE_STEPS + 1)]


def new_run(t0, run_s, probe_s, rng, practice=False):
    """A run about to start: its letters, after how many letters each thought probe comes, and empty logs."""
    n = int(round(run_s / st.LETTER_S))
    cuts = [] if practice else st.probe_points(n, 0.75 * probe_s, 1.25 * probe_s, rng)
    return {"t0": t0, "t1": None, "letters": st.make_letters(n, rng), "bounds": [0] + cuts + [n], "seg": 0,
            "seg_t0": t0, "onsets": [], "segs": [], "presses": [], "probes": [], "practice": practice}


def score_run(run):
    """Reaction times, outcomes and the steadiness trace of a finished run (see xm20/steady.py)."""
    n = len(run["onsets"])
    targets = [c == st.TARGET for c in run["letters"][:n]]
    rt, outcome = st.score_trials(run["onsets"], targets, run["segs"], run["presses"])
    z = st.deviations(rt, outcome)
    return {"rt": rt, "outcome": outcome, "z": z, "trace": st.smooth(z, run["segs"]) if z is not None else None}


def label_session(rows, runs, scored):
    """Fill in label, steadiness and probe on every row from its run's key presses. Returns the checks:
    {"real_p", "mistakes", "split", "probes", "valid"}. If the trace does not beat chance (valid False) every
    label is blanked, so the session is saved but training leaves it out."""
    for i, (run, sc) in enumerate(zip(runs, scored)):
        mine = [r for r in rows if r["block"] == i]
        times = [r["t"] for r in mine]
        labels = st.label_run(times, [r["block_t0"] for r in mine], run["t0"], run["onsets"], sc["rt"],
                              sc["outcome"], sc["trace"])
        answers = st.probe_answers(times, [(p["t"], p["answer"]) for p in run["probes"]])
        for r, lab, ans in zip(mine, labels, answers):
            r.update(label=lab["label"], steadiness=lab["steadiness"], probe=ans, why=lab["why"])
    real_p = st.check_real([(sc["z"], run["segs"]) for run, sc in zip(runs, scored)])
    checks = {
        "real_p": real_p,
        "valid": real_p is not None and real_p < REAL_P,
        "mistakes": st.check_mistakes([(sc["trace"], sc["outcome"]) for sc in scored]),
        "split": st.check_split([(sc["z"], run["segs"]) for run, sc in zip(runs, scored)]),
        "probes": st.check_probes([(run["onsets"], sc["z"], [(p["t"], p["answer"]) for p in run["probes"]])
                                   for run, sc in zip(runs, scored)]),
    }
    if not checks["valid"]:
        for r in rows:
            r["label"] = ""
    return checks


def checks_text(checks, scored):
    """The label checks in plain words, for the end-of-session report."""
    wrong = sum(sc["outcome"].count("wrong") for sc in scored)
    targets = wrong + sum(sc["outcome"].count("held") for sc in scored)
    miss = sum(sc["outcome"].count("miss") for sc in scored)
    plain = miss + sum(sc["outcome"].count("hit") for sc in scored)
    lines = ["Label checks (from the key presses alone, no EEG)",
             f"  task     : wrong presses on {wrong} of {targets} X's, missed presses on {miss} of {plain} other letters"]
    p = checks["real_p"]
    if p is None:
        lines.append("  real     : too few correct presses to build a steadiness trace")
    else:
        lines.append(f"  real     : the trace's ups and downs beat a random reshuffle of the same presses, p = {p:.3f}"
                     + ("" if checks["valid"] else f"   <- not under {REAL_P}: no better than chance"))
    (we, wn), (ws, wsn) = checks["mistakes"]["wrong"]
    (me, mn), (ms, msn) = checks["mistakes"]["miss"]
    if wn and wsn and mn and msn:
        more = (we / wn > ws / wsn) + (me / mn > ms / msn)
        lines.append(f"  mistakes : erratic third {we}/{wn} wrong, {me}/{mn} missed; steady third {ws}/{wsn} wrong, "
                     f"{ms}/{msn} missed   ({('neither', 'one', 'both')[more]} higher when erratic)")
    if checks["split"] is not None:
        lines.append(f"  repeats  : traces from the odd and the even letters correlate r = {checks['split']:.2f}")
    (on, n_on), (off, n_off) = checks["probes"]["on"], checks["probes"]["off"]
    if n_on and n_off:
        lines.append(f"  probes   : unevenness before {n_off} 'unrelated / blank' answer(s) {off:.2f}, before {n_on} "
                     f"'on the letters' answer(s) {on:.2f}   ({'higher' if off > on else 'not higher'} when off task)")
    else:
        lines.append(f"  probes   : {n_on} 'on the letters' and {n_off} 'unrelated / blank' answers: both are needed to compare")
    if not checks["valid"]:
        lines.append("  -> this session is saved, but its labels are left out of training.")
    return "\n".join(lines)


class Collect1App(CollectApp):
    TITLE = "XM20 steadiness data collector (collect1)"
    PICK_LABEL, PICK_RANGE, PICK_DEFAULT = "Runs", range(1, 4), RUNS

    def __init__(self):
        self.runs = []                    # this session's finished runs
        self.run = None                   # the run, or practice, in progress
        self.last_run = None              # the one that just ended: a late key press may still belong to it
        self.run_i = 0
        self.practice = False
        self.space_down = False           # so a held key counts once
        self.fade_items = None            # the two canvas letters while a run is on screen
        self.rng = random.Random()
        self.auto_due = []                # --auto: key presses still to come
        self.auto_erratic = False
        self.auto_flip_t = 0.0
        self.status_t = 0.0
        self.connected = False
        self.contact_state = "off"
        self.shared_line = ""
        self._prev1 = {}
        super().__init__()
        self.bind("<KeyRelease-space>", lambda e: setattr(self, "space_down", False))

    # ------------------------------------------------------------ name screen
    def show_name(self):
        super().show_name()
        self.instr.config(text="Steady / unsteady data collection")

    def previous1(self, name):
        """(sessions of any kind, collect1 sessions, clean labelled seconds, model meta) this person has."""
        s = slug(name)
        if s not in self._prev1:
            rows = load_rows(s) if list_sessions(s) else []
            ones = {r["session"] for r in rows if r.get("task") == STEADY_TASK}
            self._prev1[s] = (len(list_sessions(s)), len(ones), len(clean_rows(rows)), load_meta(s))
        return self._prev1[s]

    def update_name_info(self):
        n = self.n_blocks
        for k, b in self.block_btns.items():
            b.config(bg=BLUE if k == n else PANEL, fg="white" if k == n else DIM)
        total = (n * (RUN_S + INTRO_S) + (n - 1) * 60) / 60
        self.sub.config(text=f"{n} run{'s' if n > 1 else ''} of {RUN_S / 60:.0f} min, about {total:.0f} min with breaks. "
                             "A letter a second fades in at the dot.\n"
                             f"Press SPACE for every letter except  {st.TARGET};  hold back on  {st.TARGET}.  "
                             "Even pace, no racing.\n"
                             "Now and then a question asks where your attention was just before. Face still.", fg=DIM)
        name = self.name_var.get().strip()
        if not name:
            self.user_info.config(text="", fg=DIM)
            return
        if is_shared(name):
            self.user_info.config(text="'user' is the shared model built from everyone's sessions: it cannot "
                                       "collect data itself. Type your own name.", fg=ORANGE)
            return
        n_sess, n_one, secs, meta = self.previous1(name)
        if n_sess:
            model = f"model {meta['cv_accuracy'] * 100:.0f}% accurate" if meta else "no model trained yet"
            text = (f"{slug(name)} already has {n_sess} session(s), {n_one} of them collect1: {secs} clean labelled "
                    f"seconds, {model}.\nThis session adds to them and the same model retrains on all of them.")
            col = GREEN
        else:
            text = f"New data for {slug(name)}: this is the first session."
            col = FG
        if not n_sess and n < 2:
            text += "\nA model needs 2 runs or more to be tested: pick 2 or 3, or this session is only saved for next time."
            col = ORANGE
        self.user_info.config(text=text, fg=col)

    def start(self):
        name = self.name_var.get().strip()
        if not name:
            self.sub.config(text="Please type a name first.", fg=ORANGE)
            return
        if is_shared(name):
            self.sub.config(text="'user' is the shared model, built from everyone's sessions. Type your own name.",
                            fg=ORANGE)
            return
        self.user = name
        set_current(name)                         # the other apps pre-fill this name from now on
        self.start_recording()
        self.meta_before = load_meta(name)
        self.practice = "--practice" in sys.argv or (not AUTO and self.previous1(name)[1] == 0)
        self.rows, self.runs = [], []
        self.run = self.last_run = None
        self.run_i = 0
        self.train_result = None
        self.name_frame.pack_forget()
        self.summary.pack_forget()
        self.btn.pack_forget()
        self.btn2.pack_forget()
        self.count.pack(before=self.blocks_lbl)
        self.canvas.pack(pady=4, before=self.count)
        self.bar.pack(pady=(6, 0), before=self.blocks_lbl)
        self.set_phase("contact")

    # ------------------------------------------------------------ drawing
    def draw_dot(self, *args, **kwargs):
        self.fade_items = None
        super().draw_dot(*args, **kwargs)

    def draw_fade(self, prev, cur, frac):
        """The letter `cur` `frac` of the way in, over `prev` on its way out. The stronger one is drawn on top."""
        c = self.canvas
        if self.fade_items is None:
            c.delete("all")
            self.fade_items = tuple(c.create_text(CANVAS_W // 2, DOT_Y, text="", font=LETTER_FONT) for _ in range(2))
        a, b = self.fade_items
        step = int(round(frac * FADE_STEPS))
        c.itemconfig(a, text=prev, fill=SHADES[FADE_STEPS - step])
        c.itemconfig(b, text=cur, fill=SHADES[step])
        c.tag_raise(b if step * 2 >= FADE_STEPS else a)

    # ------------------------------------------------------------ phases
    def set_phase(self, phase):
        self.phase = phase
        self.phase_t0 = time.time()
        self.btn.pack_forget()
        self.bar["value"] = 0
        self.sub.config(fg=DIM, justify="center")
        self.count.config(text="", fg=FG)
        self.blocks_lbl.config(text="")
        if phase == "contact":
            self.instr.config(text="Checking electrode contact")
            self.sub.config(text="Adjust the band until the signal reads GOOD, or WEAK CONTACT, for 3 seconds.\n"
                                 "A little moisture on the forehead helps.")
            self.draw_dot()
        elif phase == "intro":
            what = (f"Practice: {PRACTICE_S:.0f} s, not recorded" if self.practice
                    else f"Run {self.run_i + 1} of {self.n_blocks}")
            self.instr.config(text=f"Next: {what}")
            self.sub.config(text=f"Press SPACE for every letter except  {st.TARGET}.  Hold back on  {st.TARGET}.\n"
                                 "Be accurate and keep an even pace: do not race. Eyes on the letters, face still."
                                 + ("" if self.practice else
                                    "\nWhen a question appears, answer with the number key for what was true just before it."))
            self.draw_dot()
        elif phase == "probe":
            self.run["probes"].append({"t": self.phase_t0, "answer": None, "t_answer": None})
            self.instr.config(text="Just before this, your attention was:")
            self.sub.config(text="\n".join(f"{k}    {text}" for k, text in st.PROBE_OPTIONS), justify="left", fg=FG)
            self.draw_dot(colour=PANEL)
        elif phase == "resume":
            self.instr.config(text="")
            self.sub.config(text=f"SPACE for every letter except  {st.TARGET}")
            self.draw_dot()
        elif phase == "practice_done":
            sc = score_run(self.last_run)
            hits, miss = sc["outcome"].count("hit"), sc["outcome"].count("miss")
            held, wrong = sc["outcome"].count("held"), sc["outcome"].count("wrong")
            self.instr.config(text="Practice done")
            self.sub.config(text=f"You pressed on {hits} of {hits + miss} letters and held back on {held} of "
                                 f"{held + wrong}  {st.TARGET}'s.\n"
                                 "Enter = start the real runs (nothing is scored on screen during them)      "
                                 "P = practise again")
            self.draw_dot(colour=PANEL)
        elif phase == "break":
            self.instr.config(text=f"Run {self.run_i} of {self.n_blocks} done")
            self.sub.config(text="Rest your eyes and move a little. Press Enter when you are ready for the next run.")
            self.draw_dot(colour=PANEL)
        elif phase == "done":
            self.finish()

    def begin_run(self):
        now = time.time()
        self.run = new_run(now, PRACTICE_S if self.practice else RUN_S, PROBE_S, self.rng, self.practice)
        self.auto_due, self.auto_flip_t = [], now
        self.phase, self.phase_t0 = "run", now
        self.count.config(text="")
        self.instr.config(text="")
        self.sub.config(text=f"SPACE for every letter except  {st.TARGET}", fg=DIM)
        self.canvas.focus_set()                   # keys go to the window binding, not the hidden name box
        self.last_sample_t = now
        beep(1100, 120)

    def resume_run(self):
        now = time.time()
        self.run["seg_t0"] = now
        self.phase, self.phase_t0 = "run", now
        self.last_sample_t = now
        self.canvas.focus_set()

    def end_run(self, now):
        run, self.run = self.run, None
        run["t1"] = now
        run["presses"] += [p for p in self.auto_due if p <= now + LATE_PRESS_S]
        self.auto_due = []
        self.last_run = run
        if SIM:
            self.stream.sim_state = "relax"
        beep(880, 150)
        if run["practice"]:
            self.set_phase("practice_done")
            return
        self.runs.append(run)
        self.run_i += 1
        self.set_phase("break" if self.run_i < self.n_blocks else "done")

    def answer_probe(self, answer):
        if self.phase != "probe":
            return
        self.run["probes"][-1].update(answer=answer, t_answer=time.time())
        self.run["seg"] += 1
        self.set_phase("resume")

    def next_step(self):
        """Enter on the practice result or in a break: on to the next run."""
        if self.phase in ("practice_done", "break"):
            self.practice = False
            self.set_phase("intro")

    def on_key(self, e):
        now = time.time()
        if e.keysym == "space":
            run = self.run if self.phase in ("run", "probe") else self.last_run
            late = self.phase != "run" and (run is None or now - (run["t1"] or self.phase_t0) > LATE_PRESS_S)
            if run is not None and not late and not self.space_down:
                run["presses"].append(now)
            self.space_down = True
            return "break" if self.phase != "name" else None
        if self.phase == "probe" and len(e.char) == 1 and e.char in "012345":
            self.answer_probe(int(e.char))
            return "break"
        if self.phase in ("practice_done", "break"):
            if e.keysym in ("Return", "KP_Enter"):
                self.next_step()
                return "break"
            if self.phase == "practice_done" and e.char.lower() == "p":
                self.practice = True
                self.set_phase("intro")
                return "break"
        return None

    # ------------------------------------------------------------ main loop
    def auto_trial(self, i, onset):
        """--auto: a pretend person. Now and then they turn erratic: uneven timing, more mistakes."""
        if onset >= self.auto_flip_t:
            self.auto_erratic = not self.auto_erratic
            self.auto_flip_t = onset + self.rng.uniform(15, 35)
            if SIM:
                self.stream.sim_state = "relax" if self.auto_erratic else "focus"
        if self.run["letters"][i] == st.TARGET:
            press = self.rng.random() < (0.45 if self.auto_erratic else 0.12)
        else:
            press = self.rng.random() < (0.88 if self.auto_erratic else 0.99)
        if press:
            self.auto_due.append(onset + max(0.45, self.rng.gauss(0.80, 0.22 if self.auto_erratic else 0.05)))

    def tick_run(self, now):
        run = self.run
        if AUTO:
            run["presses"] += [p for p in self.auto_due if p <= now]
            self.auto_due = [p for p in self.auto_due if p > now]
        a, b = run["bounds"][run["seg"]], run["bounds"][run["seg"] + 1]
        k = int((now - run["seg_t0"]) // st.LETTER_S)
        while len(run["onsets"]) < min(a + k + 1, b):       # every letter that has started by now
            i = len(run["onsets"])
            run["onsets"].append(run["seg_t0"] + (i - a) * st.LETTER_S)
            run["segs"].append(run["seg"])
            if AUTO:
                self.auto_trial(i, run["onsets"][-1])
        if k >= b - a:                                      # this segment's last letter has had its second
            if run["seg"] + 2 < len(run["bounds"]):
                self.set_phase("probe")
            else:
                self.end_run(now)
            return
        frac = min(1.0, (now - run["seg_t0"] - k * st.LETTER_S) / st.FADE_S)
        self.draw_fade(run["letters"][a + k - 1] if k else "", run["letters"][a + k], frac)
        if not run["practice"] and now - self.last_sample_t >= 1.0 and self.connected:
            self.last_sample_t = now
            row = extract_row(self.stream, now, since=run["seg_t0"])   # slow features stay inside this segment
            if row:
                row.update(block=self.run_i, block_t0=run["seg_t0"], label="", task=STEADY_TASK,
                           sec_in_block=int(now - run["t0"]), warmup=0, lapse=0, steadiness="", probe="",
                           keys=sum(1 for p in run["presses"] if p > now - 1))
                self.rows.append(row)

    def tick(self):
        s = self.stream
        now = time.time()
        el = now - self.phase_t0
        if now - self.status_t >= 0.5 or self.phase == "contact":     # not on every frame of a fade
            self.status_t = now
            text, col, self.connected, self.contact_state = connection_status(s)
            quiet = self.phase == "run" and col == GREEN               # nothing to catch the eye during a run
            self.status.config(text="" if quiet else f"{text}      samples {s.samples}", fg=col)
        if self.phase == "contact":
            good = self.connected and self.contact_state != "off"
            self.good_since = (self.good_since or now) if good else None
            held = now - self.good_since if self.good_since else 0
            self.count.config(text=f"{min(held, CONTACT_GOOD_S):.0f}/{CONTACT_GOOD_S}", fg=GREEN if good else DIM)
            self.bar["value"] = min(100, held / CONTACT_GOOD_S * 100)
            if held >= CONTACT_GOOD_S or self.force or (SIM and self.connected):
                self.set_phase("intro")
            elif el > CONTACT_TIMEOUT_S and not self.btn.winfo_ismapped():
                self.btn.config(text="Contact still poor. Continue anyway", command=lambda: setattr(self, "force", True))
                self.btn.pack(pady=6)
        elif self.phase == "intro":
            left = INTRO_S - el
            self.count.config(text=f"{int(left) + 1}")
            if left <= 0:
                self.begin_run()
        elif self.phase == "run":
            self.tick_run(now)
        elif self.phase == "probe":
            if AUTO and el > 0.3:
                self.answer_probe(4 if self.auto_erratic else 1)
            elif el > PROBE_TIMEOUT_S:
                self.answer_probe(None)
        elif self.phase == "resume":
            if el >= RESUME_S:
                self.resume_run()
        elif self.phase in ("practice_done", "break"):
            if AUTO and el > 1.0:
                self.next_step()
        if self.phase != "done":
            self.after(15 if self.phase == "run" else 50, self.tick)

    # ------------------------------------------------------------ results
    def finish(self):
        self.count.pack_forget()                  # the report is long: it gets the room of the dot and the countdown
        self.canvas.pack_forget()
        self.bar.pack_forget()
        self.summary.config(height=28)
        raw, es = self.stop_recording()
        if not self.rows:
            self.instr.config(text="No data recorded")
            self.sub.config(text="The band was not connected during the runs. Nothing saved.", fg=ORANGE)
            self.btn.config(text="Close", command=self.close)
            self.btn.pack(pady=10)
            return
        scored = [score_run(r) for r in self.runs]
        checks = label_session(self.rows, self.runs, scored)
        path = save_session(self.user, self.rows, raw=raw, esense=es)
        session = path.replace("\\", "/").split("/")[-1][:-4]
        clean = clean_rows(self.rows)
        ns = sum(1 for r in clean if r["label"] == "steady")
        nu = len(clean) - ns
        answers = [p["answer"] for run in self.runs for p in run["probes"]]
        with open(path[:-4] + ".task.json", "w", encoding="utf-8") as fh:
            json.dump({
                "protocol": "collect1", "session": session, "user": self.user, "target": st.TARGET,
                "letter_s": st.LETTER_S, "fade_s": st.FADE_S, "run_s": RUN_S, "probe_s": PROBE_S,
                "probe_options": st.PROBE_OPTIONS, "checks": checks, "sim": int(SIM),
                "runs": [{"t0": run["t0"], "t1": run["t1"], "letters": "".join(run["letters"][:len(run["onsets"])]),
                          "onsets": run["onsets"], "segs": run["segs"], "presses": sorted(run["presses"]),
                          "probes": run["probes"], "outcome": sc["outcome"],
                          "rt": [None if math.isnan(x) else round(float(x), 4) for x in sc["rt"]],
                          "mistake_windows": st.mistake_windows(len(run["onsets"]),
                                                                len(st.mistakes(run["onsets"], sc["rt"], sc["outcome"])))}
                         for run, sc in zip(self.runs, scored)],
            }, fh)
        append_session_index({
            "session": session, "user": self.user, "created": datetime.now().isoformat(timespec="seconds"),
            "protocol": "collect1", "blocks": len(self.runs), "block_s": RUN_S, "task": STEADY_TASK,
            "rows": len(self.rows), "clean_rows": len(clean), "clean_steady": ns, "clean_unsteady": nu,
            "wrong_presses": ";".join(str(sc["outcome"].count("wrong")) for sc in scored),
            "missed_presses": ";".join(str(sc["outcome"].count("miss")) for sc in scored),
            "probe_answers": ";".join("-" if a is None else str(a) for a in answers),
            "labels_valid": int(checks["valid"]), "real_p": "" if checks["real_p"] is None else f"{checks['real_p']:.4f}",
            "sim": int(SIM), "features": FEATURE_VERSION, "raw_s": round(len(raw) / FS),
        })
        self.checks_report = checks_text(checks, scored)
        self.instr.config(text=f"Session saved, {self.user}")
        self.sub.config(text=f"{len(self.rows)} seconds recorded: {ns} steady and {nu} unsteady ones labelled.\n"
                             + ("Training the model on all your sessions..." if checks["valid"]
                                else "The labels did not pass their check: retraining on your other sessions..."),
                        fg=DIM)
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", f"Saved {path}\n\n{self.checks_report}\n\nTraining...")
        self.summary.pack(pady=8)
        threading.Thread(target=self._train_bg, daemon=True).start()
        self.after(300, self.poll_train)

    def poll_train(self):
        if self.train_result is None:
            self.after(300, self.poll_train)
            return
        kind, res = self.train_result
        self._prev1.clear()
        self._prev_cache.clear()
        if kind == "ok":
            report = format_report(res)
            built = f"Trained on all {res['n_sessions']} session(s), {res['n_clean']} clean seconds"
            before = self.meta_before
            if before:
                built += f": {before['cv_accuracy'] * 100:.0f}% before, {res['cv_accuracy'] * 100:.0f}% now"
            if res.get("usable"):
                self.sub.config(text=f"{built}. The focus app, drone and adapt use it now.",
                                fg=GREEN if res["cv_accuracy"] >= 0.75 else ORANGE)
            else:
                self.sub.config(text=f"{built}. Still too weak to use: see the report below.", fg=ORANGE)
        elif "need at least" in res or "no training data" in res:
            report = ("Not enough labelled data to train a model yet. It takes 2 runs or more with both steady and "
                      "unsteady seconds.\nThis session is saved: the next one for the same name builds on it.")
            self.sub.config(text="Session saved. Collect another session to reach enough data for a model.", fg=ORANGE)
        else:
            report = f"Training failed: {res}\n\nIf scikit-learn is missing:  pip install scikit-learn"
            self.sub.config(text="Data saved, but training failed (see below).", fg=ORANGE)
        report = f"{self.checks_report}\n\n{report}\n\n{self.shared_line}"
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", report)
        print(report)
        self.btn.config(text="Close", command=self.close)
        self.btn.pack(side="left", padx=(220, 10), pady=6)
        self.btn2.config(text="Collect another session", command=self.start)
        self.btn2.pack(side="left", pady=6)
        if AUTO:
            self.after(2500, self.close)


def main():
    app = Collect1App()
    try:
        app.mainloop()
    except KeyboardInterrupt:        # Ctrl+C in the terminal: still disconnect cleanly so the band is free
        app.stream.stop()


if __name__ == "__main__":
    main()
