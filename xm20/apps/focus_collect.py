"""
xm20.py collect - collect labelled FOCUS / RELAX data and (re)train the user's focus model.

This is the only calibration step: type your name, run the blocks, and the model is trained at the end. The name
becomes the current user, so the other apps pre-fill it.

  python xm20.py collect                       # asks for a name (pre-filled with the current user)
  python xm20.py collect --blocks 6 --block-s 30
  python xm20.py collect --task letters        # only one focus task: letters, typing or subtract
  python xm20.py collect --sim --auto simtest --block-s 8    # headless test

Protocol: contact check, then alternating RELAX / FOCUS blocks. The start screen picks 2 to 8 blocks in total
(default 8, 30 s each, about 5 min); --blocks N pre-selects it.

Every session adds to the same user's earlier ones: the start screen shows what that name already has, and
training always uses ALL of their sessions, so short top-up sessions (even 2 blocks) keep improving one model.
The first session needs at least 4 blocks (2 focus + 2 relax) before a model can be trained.
  FOCUS blocks take turns between two tasks, so every 2 focus blocks hold one of each:
  FOCUS  (letters) : letters flash one at a time AT the dot; count how often the target letter
                     appears; type your count afterwards. Forces continuous attention with no eye
                     movement, and the answer shows whether you really were on task.
  FOCUS  (typing)  : one short passage slides along a line through the dot; type the letter above
                     the dot, accurately and at a steady pace of your own (no rushing). Backspace
                     fixes a slip but the wrong key still counts. The passage repeats if someone
                     reaches its end. Scored on accuracy (right keys / keys pressed), net speed
                     (correct keys a minute, as words of 5 characters) and pauses. Speed is shown,
                     never pushed: it mostly measures typing skill, the same passage gets faster with
                     practice, and rushing tenses the muscles the forehead electrode picks up. What
                     counts for focus is a stop: a pause of 2 s or more (or 3x this block's own median
                     key gap, for slow typists) marks the seconds inside it as off task, and a block
                     under 80% accuracy is off task as a whole. Only the scores and the keys pressed
                     each second are saved, never the typed text.
  RELAX            : the dot slowly grows and shrinks; breathe with it. Eyes stay on the dot.
Which condition comes first, and which focus task comes first, alternate from session to session.

One feature row per second (the same extract_row the live apps use) goes to
data/focus/<user>/<timestamp>.csv with its label, and the session's raw EEG and band readings to
<timestamp>.raw.npz next to it, so the features can be recomputed when they change. A row's slow
(8 s) features never reach back past the start of its block. The first 3 s of each block, any
second whose 2 s window holds a clench, big movement or poor contact, and any typing second
spent in a pause (the "lapse" column) are flagged so training skips them.
At the end the model is retrained on ALL of this user's sessions and the report is shown.
"""
import math
import random
import statistics
import string
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from datetime import datetime

from xm20.stream import XM20Stream, FS
from xm20.profile import current_user, set_current, is_shared
from xm20.focus_model import (extract_row, save_session, list_sessions, append_session_index, train, format_report,
                              load_rows, clean_rows, load_meta, slug, rebuild_shared, known_users, FEATURE_VERSION,
                              ONLY_SIMULATED)
from xm20.ui import (BG, FG, DIM, PANEL, GREEN, ORANGE, RED, BLUE, ACCENT, RAISED, FONT, beep, connection_status, SmoothDot,
                     fine_timer, fit_window, sharp_windows)


def arg(flag, default=None, cast=str):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1:
        try:
            return cast(sys.argv[sys.argv.index(flag) + 1])
        except ValueError:
            return default
    return default


SIM = "--sim" in sys.argv
AUTO = arg("--auto")
MIN_BLOCKS, MAX_BLOCKS = 2, 8
BLOCKS = min(MAX_BLOCKS, max(MIN_BLOCKS, arg("--blocks", 8, int)))   # in total, alternating; the start screen can change it
TRAIN_MIN_BLOCKS = 4                      # the trainer needs 2 focus + 2 relax clean blocks across all sessions
BLOCK_S = arg("--block-s", 30.0, float)
TASK = arg("--task", "mixed")             # "mixed" (letters and typing take turns), "letters", "typing" or "subtract"
FOCUS_TASKS = {"mixed": ("letters", "typing"), "letters": ("letters",), "typing": ("typing",),
               "subtract": ("subtract",)}
DISCARD_S, INTRO_S = 3, 5
# Layout pixels, multiplied by the screen's scaling in the window (self.k; the dot's place is self.cx, self.cy)
CANVAS_W, CANVAS_H = 820, 200             # wide enough for the typing line; the dot is always at its centre
DOT_Y = 100
DOT_R_MAX = 60                            # the largest the dot gets (the breathing guide)
TYPE_FONT = ("Consolas", 24)              # monospaced, so every character sits in a fixed slot
# The one typing passage. Every typing block uses it; it loops if someone types past the end.
PASSAGE = ("The old lighthouse stood at the end of a narrow road that few people used anymore. "
           "Every evening the keeper climbed the spiral stairs, wiped the salt from the glass and lit "
           "the lamp before the sun went down. Ships no longer needed the light to find the port, but "
           "the town liked to see it turning, slow and steady, across the dark water.")
PASSAGE_LOOP = PASSAGE + " "
CONTACT_GOOD_S, CONTACT_TIMEOUT_S = 3, 60
LETTER_ON, LETTER_GAP = 0.5, 0.25         # letter task timing
TARGET_RATE = 0.22
BREATH_IN, BREATH_OUT = 4.0, 6.0           # relax breathing guide
ANSWER_TIMEOUT_S = 12
# Typing: a lapse in attention shows first as the rhythm slowing and stopping, before keys go wrong
# (Seli et al. 2013; Henríquez et al. 2016), so stops count, not raw speed.
PAUSE_MIN_S = 2.0          # a stop this long is a pause (the usual cut-off in keystroke-logging research)
PAUSE_X = 3.0              # ... or 3x this block's own median key gap, if longer, so slow typists are not flagged
MIN_TYPING_ACC = 80        # a typing block below this accuracy (%) is off task as a whole
ROW_WINDOW_S = 2.0         # each feature row describes the 2 s of EEG before its time (extract_row)
RAW_LEAD_S = 30            # raw EEG kept from this long before the session, so a replay's blink detector is settled


def schedule(n_blocks, previous, task=TASK):
    """(blocks, tasks) for a session: blocks alternate relax/focus, and each focus block gets the next task
    from FOCUS_TASKS[task] in turn. `previous` (this person's earlier session count) flips both orders."""
    first, other = ("relax", "focus") if previous % 2 == 0 else ("focus", "relax")
    blocks = ([first, other] * MAX_BLOCKS)[:n_blocks]
    order = FOCUS_TASKS[task][::-1] if previous % 2 else FOCUS_TASKS[task]
    tasks, k = [], 0
    for b in blocks:
        tasks.append(order[k % len(order)] if b == "focus" else None)
        k += b == "focus"
    return blocks, tasks


def accuracy(keys, errors):
    """Typing accuracy in percent (keys that were right / keys pressed), or None if nothing was typed."""
    return (keys - errors) / keys * 100 if keys else None


def pause_threshold(key_times):
    """How long a stop must last to count as a pause: PAUSE_MIN_S, or PAUSE_X times the median gap between
    this block's key presses if that is longer (it needs a few presses to know the person's pace)."""
    gaps = [b - a for a, b in zip(key_times, key_times[1:])]
    return max(PAUSE_MIN_S, PAUSE_X * statistics.median(gaps)) if len(gaps) >= 5 else PAUSE_MIN_S


def typing_stats(key_times, keys, errors, t0, t1):
    """Score one typing block that ran from t0 to t1. key_times: every key press (Backspace too, it is on-task
    work); keys / errors: letters typed / letters wrong. Net speed counts correct letters only, 5 to a word.
    Pauses are (start, end) stops of at least pause_threshold(), including the wait before the first key and
    after the last one. off_task: nothing typed, or accuracy under MIN_TYPING_ACC."""
    thr = pause_threshold(key_times)
    edges = [t0, *key_times, t1]
    pauses = [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= thr]
    acc = accuracy(keys, errors)
    return {"keys": keys, "accuracy": acc, "wpm": (keys - errors) / 5 / (max(t1 - t0, 1e-9) / 60),
            "threshold": thr, "pauses": pauses, "paused_s": sum(b - a for a, b in pauses),
            "off_task": acc is None or acc < MIN_TYPING_ACC}


def lapse_flags(row_times, stats):
    """For each feature row of a typing block, True if it must not count as focus: every row of an off-task
    block, otherwise the rows whose 2 s EEG window is centred inside a pause."""
    if stats["off_task"]:
        return [True] * len(row_times)
    return [any(a < t - ROW_WINDOW_S / 2 < b for a, b in stats["pauses"]) for t in row_times]


def typing_summary(stats):
    """One block's typing result in a few words, e.g. '96% 41 wpm' or '93% 30 wpm, 2 pauses (7 s)'."""
    if not stats["keys"]:
        return "nothing typed"
    text = f"{stats['accuracy']:.0f}% {stats['wpm']:.0f} wpm"
    n = len(stats["pauses"])
    if n:
        text += f", {n} pause{'s' if n > 1 else ''} ({stats['paused_s']:.0f} s)"
    return text + (", off task" if stats["off_task"] else "")


class CollectApp(tk.Tk):
    # what collect1 (focus_collect1.py, the same window around another task) sets differently
    TITLE = "XM20 focus data collector"
    PICK_LABEL, PICK_RANGE, PICK_DEFAULT = "Blocks", range(MIN_BLOCKS, MAX_BLOCKS + 1), BLOCKS

    def __init__(self):
        sharp_windows()
        fine_timer()
        super().__init__()
        self.title(self.TITLE + (" (simulation)" if SIM else ""))
        self.k = k = fit_window(self, 880, 660)

        def px(v):
            return int(round(v * k))

        self.px = px
        self.configure(bg=BG)
        self.resizable(False, False)
        self.stream = XM20Stream(sim=SIM)
        self.raw_cap = self.es_cap = None         # this session's raw EEG and band readings, while it runs
        self.stream.on_raw_cb = self.on_raw
        self.stream.on_esense_cb = self.on_esense
        self.stream.start()

        self.status = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 11))
        self.status.pack(pady=(14, 0))
        self.instr = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 26, "bold"), wraplength=px(800), justify="center")
        self.instr.pack(pady=(18, 6))
        self.sub = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 14), wraplength=px(780), justify="center")
        self.sub.pack()
        # one canvas for the dot, the breathing circle and the letters, so the gaze never has to move
        self.canvas = tk.Canvas(self, width=px(CANVAS_W), height=px(CANVAS_H), bg=BG, highlightthickness=0)
        self.canvas.pack(pady=4)
        self.cx, self.cy = px(CANVAS_W) // 2, px(DOT_Y)
        # The dot stays on the canvas for good: soft-edged and of any size, so the breathing guide grows evenly.
        # Everything else drawn on the canvas carries the tag "over" and is what a redraw throws away.
        self.dot = SmoothDot(self.canvas, self.cx, self.cy, DOT_R_MAX * k)
        self.dot_state = None                     # what draw_dot drew last: (r, text, colour)
        self.type_cw = tkfont.Font(family=TYPE_FONT[0], size=TYPE_FONT[1]).measure("0")
        self.bind("<Key>", self.on_key)           # typing blocks; every widget's events reach the window binding
        self.count = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 40, "bold"))
        self.count.pack()
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("x.Horizontal.TProgressbar", troughcolor=PANEL, background=BLUE, thickness=px(14))
        self.bar = ttk.Progressbar(self, length=px(640), mode="determinate", style="x.Horizontal.TProgressbar")
        self.bar.pack(pady=(6, 0))
        self.blocks_lbl = tk.Label(self, text="", bg=BG, fg=DIM, font=("Consolas", 12))
        self.blocks_lbl.pack(pady=(8, 0))
        self.answer_var = tk.StringVar()
        self.answer = tk.Entry(self, textvariable=self.answer_var, font=(FONT, 22), width=6, justify="center")
        self.answer.bind("<Return>", lambda e: self.submit_answer())
        self.btn = tk.Button(self, text="", bg=RAISED, fg=FG, font=(FONT, 12), relief="flat", padx=16, pady=6)
        self.btn2 = tk.Button(self, text="", bg=ACCENT, fg="white", font=(FONT, 12, "bold"), relief="flat", padx=16, pady=6)
        self.summary = tk.Text(self, height=17, width=100, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat")

        # name screen
        self.name_frame = tk.Frame(self, bg=BG)
        tk.Label(self.name_frame, text="User", bg=BG, fg=FG, font=(FONT, 14)).grid(row=0, column=0, sticky="w")
        self.name_var = tk.StringVar(value=current_user() or "")
        self.entry = tk.Entry(self.name_frame, textvariable=self.name_var, font=(FONT, 16), width=22)
        self.entry.grid(row=1, column=0, pady=6, sticky="w")
        tk.Button(self.name_frame, text="Start session", command=self.start, bg=ACCENT, fg="white",
                  font=(FONT, 13, "bold"), relief="flat", padx=18, pady=6).grid(row=1, column=1, padx=14)
        self.entry.bind("<Return>", lambda e: self.start())
        picker = tk.Frame(self.name_frame, bg=BG)
        picker.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        tk.Label(picker, text=self.PICK_LABEL, bg=BG, fg=FG, font=(FONT, 12)).pack(side="left", padx=(0, 10))
        self.block_btns = {}
        for n in self.PICK_RANGE:
            b = tk.Label(picker, text=str(n), bg=PANEL, fg=DIM, font=(FONT, 12, "bold"), width=3, pady=4, cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda e, n=n: self.set_blocks(n))
            self.block_btns[n] = b
        self.user_info = tk.Label(self.name_frame, text="", bg=BG, fg=DIM, font=(FONT, 11), justify="left",
                                  anchor="w", wraplength=px(720))
        self.user_info.grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        hint = []
        users = [u for u in known_users() if not is_shared(u)]
        if users:
            hint.append("known: " + ", ".join(users))
        if not current_user():
            hint.append("first time? type your name: this session is your calibration, the other apps then know you")
        tk.Label(self.name_frame, text="\n".join(hint), bg=BG, fg=DIM, font=(FONT, 10), justify="left").grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.n_blocks = self.PICK_DEFAULT
        self._prev_cache = {}
        self.meta_before = None
        self.name_var.trace_add("write", lambda *a: self.update_name_info())

        self.phase = "name"
        self.phase_t0 = time.time()
        self.user = None
        self.rows = []
        self.blocks = []
        self.tasks = []                   # focus task per block ("letters", "typing", "subtract"), None for relax
        self.block_i = 0
        self.num = self.step = 0
        self.target = ""
        self.letters = []
        self.n_targets = 0
        self.answers = []                 # (truth, answered) per letters block
        self.typing_results = []          # typing_stats() per typing block
        self.type_pos = self.type_keys = self.type_errors = 0
        self.type_marks = []              # right/wrong for each character typed so far (Backspace removes)
        self.key_times = []               # time of every key press in this typing block, Backspace included
        self.auto_key_t = 0
        self.good_since = None
        self.force = False
        self.last_sample_t = 0
        self.train_result = None
        self.status_t, self.conn = 0.0, None      # when the status line was last worked out, and what it said
        self.show_name()
        self.after(50, self.tick)
        self.protocol("WM_DELETE_WINDOW", self.close)
        if AUTO:
            self.name_var.set(AUTO)
            self.after(500, self.start)

    # ------------------------------------------------------------ raw recording (runs on the Bluetooth thread)
    def on_raw(self, t, v):
        cap = self.raw_cap
        if cap is not None:
            cap.append((t, v))

    def on_esense(self, t, es):
        cap = self.es_cap
        if cap is not None:
            la = self.stream.latest
            cap.append((t, la.get("poorSignal", 200), la.get("attention", 0), la.get("meditation", 0)))

    def start_recording(self):
        """Keep this session's raw EEG from RAW_LEAD_S before now, and every band reading from now on."""
        now = time.time()
        la = self.stream.latest
        self.es_cap = [(now, la.get("poorSignal", 200), la.get("attention", 0), la.get("meditation", 0))]
        self.raw_cap = [s for s in list(self.stream.raw_in) if s[0] >= now - RAW_LEAD_S]    # unfiltered, as on_raw gets them

    def stop_recording(self):
        raw, es = self.raw_cap or [], self.es_cap or []
        self.raw_cap = self.es_cap = None
        return raw, es

    def made_up(self):
        """The signal of this session was not a person's: --sim, or a hub that shares a simulated band, which this
        app is not told about when it starts. The saved session says so, and training leaves it out."""
        return bool(SIM or self.stream.simulated)

    # ------------------------------------------------------------ drawing helpers
    def draw_dot(self, r=12, text="", colour=BLUE):
        """The dot (r in layout pixels, fractions welcome), with a letter over it if text is given. Called on
        every tick: nothing is touched unless something changed."""
        state = (round(r, 2), text, colour)
        if state == self.dot_state:
            return
        c = self.canvas
        if self.dot_state is None or text != self.dot_state[1]:
            c.delete("over")
            if text:
                c.create_text(self.cx, self.cy, text=text, fill=FG, font=(FONT, 64, "bold"), tags="over")
        self.dot.draw(r * self.k, colour)
        self.dot_state = state

    def draw_typing(self):
        """One line of the passage through the screen centre, the character to type right above the dot.
        Typed characters slide off to the left (grey if right, red and underlined if wrong)."""
        c, px = self.canvas, self.px
        c.delete("over")
        self.dot_state = None
        cx, cw, pos = self.cx, self.type_cw, self.type_pos
        y = self.cy - px(44)
        top, under, bottom = y - px(22), y + px(20), y + px(24)      # the slot of one character, and its underline
        ahead = (cx - px(10)) // cw
        for i in range(max(0, pos - ahead // 2), pos + ahead + 1):
            x = cx + (i - pos) * cw
            colour = FG
            if i < pos:
                ok = self.type_marks[i]
                colour = DIM if ok else RED
                if not ok:
                    c.create_rectangle(x - cw / 2, under, x + cw / 2, bottom, fill=RED, outline="", tags="over")
            elif i == pos:
                c.create_rectangle(x - cw / 2 - 1, top, x + cw / 2 + 1, bottom, fill=PANEL, outline="", tags="over")
                c.create_rectangle(x - cw / 2, under, x + cw / 2, bottom, fill=BLUE, outline="", tags="over")
            c.create_text(x, y, text=PASSAGE_LOOP[i % len(PASSAGE_LOOP)], fill=colour, font=TYPE_FONT, tags="over")
        self.dot.draw(6 * self.k, BLUE)

    def current_task(self):
        return self.tasks[self.block_i] if self.block_i < len(self.tasks) else None

    def on_key(self, e):
        if self.phase != "block" or self.current_task() != "typing":
            return None
        if e.keysym == "BackSpace":
            self.type_backspace()
        elif len(e.char) == 1 and e.char.isprintable():
            self.type_key(e.char)
        else:
            return None                          # Shift, arrows, Tab, Enter...: ignored
        return "break"

    def type_key(self, ch):
        ok = ch == PASSAGE_LOOP[self.type_pos % len(PASSAGE_LOOP)]
        self.key_times.append(time.time())
        self.type_keys += 1
        self.type_errors += not ok
        self.type_marks.append(ok)
        self.type_pos += 1
        self.draw_typing()

    def type_backspace(self):
        self.key_times.append(time.time())       # fixing a slip is still on task, so it is no pause
        if self.type_pos:                        # fixes the text on screen; the wrong key stays counted
            self.type_pos -= 1
            self.type_marks.pop()
            self.draw_typing()

    # ------------------------------------------------------------ screens
    def show_name(self):
        self.instr.config(text="Focus / relax data collection")
        self.count.config(text="")
        self.canvas.pack_forget()                   # dot, countdown and bar come back in start(); the form needs the room
        self.count.pack_forget()
        self.bar.pack_forget()
        self.name_frame.pack(pady=(24, 10))
        self.entry.focus_set()
        self.entry.icursor("end")
        self.update_name_info()

    def set_blocks(self, n):
        self.n_blocks = n
        self.update_name_info()

    def previous_data(self, name):
        """What this person already has: (sessions, clean blocks, clean seconds, model meta). Cached per name."""
        s = slug(name)
        if s not in self._prev_cache:
            n_sess = len(list_sessions(s))
            clean = clean_rows(load_rows(s)) if n_sess else []
            blocks = len({(r["session"], int(r["block"])) for r in clean})
            self._prev_cache[s] = (n_sess, blocks, len(clean), load_meta(s))
        return self._prev_cache[s]

    def update_name_info(self):
        n = self.n_blocks
        for k, b in self.block_btns.items():
            b.config(bg=ACCENT if k == n else PANEL, fg="white" if k == n else DIM)
        nf = n // 2                                  # relax or focus gets the odd block; the order alternates per session
        n_letters = {"mixed": (nf + 1) // 2, "letters": nf}.get(TASK, 0)   # each ends with ~6 s to type the count
        total = (n * (BLOCK_S + INTRO_S) + n_letters * 6) / 60
        task = {"mixed": "count a letter at the dot, or type a short text accurately and steadily (they take turns)",
                "letters": "count a target letter at the dot",
                "typing": "type a short text accurately and steadily",
                "subtract": "silent subtraction"}[TASK]
        self.sub.config(text=f"{n} blocks of {BLOCK_S:.0f} s, FOCUS and RELAX alternating (about {total:.1f} min).\n"
                             f"Focus = {task}. Relax = breathe with the dot.\n"
                             "Eyes stay on the dot in both. Band on bare skin, phone app closed, face still.", fg=DIM)
        name = self.name_var.get().strip()
        if not name:
            self.user_info.config(text="", fg=DIM)
            return
        if is_shared(name):
            self.user_info.config(text="'user' is the shared model built from everyone's sessions: it cannot "
                                       "collect data itself. Type your own name.", fg=ORANGE)
            return
        n_sess, blocks, secs, meta = self.previous_data(name)
        if n_sess:
            model = (f"model {meta['cv_accuracy'] * 100:.0f}% accurate" if meta else "no model trained yet")
            text = (f"{slug(name)} already has {n_sess} session(s): {blocks} clean blocks, {secs} clean seconds, {model}.\n"
                    f"This session adds {n} more blocks and the model retrains on all of them.")
            col = GREEN
        else:
            text = f"New data for {slug(name)}: this is the first focus session."
            col = FG
        if blocks + n < TRAIN_MIN_BLOCKS:
            text += (f"\nA model needs at least {TRAIN_MIN_BLOCKS} blocks in total: pick {TRAIN_MIN_BLOCKS - blocks} or more, "
                     "or this session is only saved for next time.")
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
        previous = len(list_sessions(name))
        self.meta_before = load_meta(name)
        self.blocks, self.tasks = schedule(self.n_blocks, previous)
        self.block_i = 0
        self.rows = []
        self.answers = []
        self.typing_results = []
        self.train_result = None
        self.name_frame.pack_forget()
        self.summary.pack_forget()
        self.btn.pack_forget()
        self.btn2.pack_forget()
        self.answer.pack_forget()
        self.count.pack(before=self.blocks_lbl)
        self.canvas.pack(pady=4, before=self.count)
        self.bar.pack(pady=(6, 0), before=self.blocks_lbl)
        self.set_phase("contact")

    def blocks_text(self):
        parts = []
        for i, b in enumerate(self.blocks):
            ch = {"letters": "L", "typing": "T", "subtract": "F", None: "R"}[self.tasks[i]]
            parts.append(f"[{ch}]" if i == self.block_i else f" {ch} ")
        return f"block {min(self.block_i + 1, len(self.blocks))}/{len(self.blocks)}    " + "".join(parts)

    def set_phase(self, phase):
        self.phase = phase
        self.phase_t0 = time.time()
        self.btn.pack_forget()
        self.answer.pack_forget()
        self.bar["value"] = 0
        self.sub.config(fg=DIM)
        self.count.config(text="", fg=FG)
        self.blocks_lbl.config(text=self.blocks_text() if phase in ("intro", "block", "answer") else "")
        if SIM:
            self.stream.sim_state = "relax"
        if phase == "contact":
            self.instr.config(text="Checking electrode contact")
            self.sub.config(text="Adjust the band until the signal reads GOOD, or WEAK CONTACT, for 3 seconds.\n"
                                 "A little moisture on the forehead helps.")
            self.draw_dot()
        elif phase == "intro":
            task = self.current_task()
            if task == "letters":
                self.target = random.choice("ABCDEFGHJKLMNPRSTUVXYZ")
                n = int(math.ceil(BLOCK_S / (LETTER_ON + LETTER_GAP)))
                others = [ch for ch in string.ascii_uppercase if ch not in (self.target, "I", "O", "Q", "W")]
                self.letters = [self.target if random.random() < TARGET_RATE else random.choice(others) for _ in range(n)]
                self.n_targets = self.letters.count(self.target)
                self.instr.config(text=f"Next: FOCUS. Count the letter  {self.target}")
                self.sub.config(text=f"Letters will flash at the dot. Count every  {self.target}  silently.\n"
                                     "Eyes on the dot, face and jaw still. You will type your count afterwards.")
            elif task == "typing":
                self.type_pos = self.type_keys = self.type_errors = 0
                self.type_marks = []
                self.key_times = []
                self.instr.config(text="Next: FOCUS. Type the text")
                self.sub.config(text="A line of text slides through the dot: type the letter just above it.\n"
                                     "Accurately, at your own steady pace: no need to rush, but keep going.\n"
                                     "Backspace fixes a slip. Eyes on the dot, face still.")
            elif task == "subtract":
                self.num, self.step = random.randint(300, 999), random.choice((6, 7, 8))
                self.instr.config(text="Next: FOCUS")
                self.sub.config(text=f"Start at {self.num} and keep subtracting {self.step} in your head.\n"
                                     "Eyes open on the dot. Do not move lips or jaw.")
            else:
                self.instr.config(text="Next: RELAX")
                self.sub.config(text="The dot will slowly grow and shrink. Breathe in as it grows, out as it shrinks.\n"
                                     "Eyes on the dot, nothing to think about, face loose.")
            self.draw_dot()
        elif phase == "block":
            label, task = self.blocks[self.block_i], self.current_task()
            if task == "letters":
                self.instr.config(text=f"FOCUS    count the  {self.target}")
                self.sub.config(text="eyes on the dot, face still")
                beep(1100, 120)
                self.after(180, lambda: beep(1100, 120))
            elif task == "typing":
                self.instr.config(text="FOCUS    type the text above the dot")
                self.sub.config(text="accurate and steady, no rush")
                self.canvas.focus_set()          # keys go to the window binding, not a hidden entry box
                self.draw_typing()
                self.auto_key_t = time.time() + 0.5
                beep(1100, 120)
                self.after(180, lambda: beep(1100, 120))
            elif task == "subtract":
                self.instr.config(text=f"FOCUS    {self.num}  -  {self.step}  -  {self.step}  -  ...")
                self.sub.config(text="keep subtracting silently, face still")
                beep(1100, 120)
                self.after(180, lambda: beep(1100, 120))
            else:
                self.instr.config(text="RELAX    breathe with the dot")
                self.sub.config(text="in as it grows, out as it shrinks")
                beep(600, 350)
            if SIM:
                self.stream.sim_state = label
        elif phase == "answer":
            self.instr.config(text=f"How many  {self.target}  did you count?")
            self.sub.config(text="type the number and press Enter")
            self.draw_dot(colour=PANEL)
            self.answer_var.set("")
            self.answer.pack(pady=4)
            self.answer.focus_set()
            if AUTO:
                self.answer_var.set(str(self.n_targets))
                self.after(300, self.submit_answer)
        elif phase == "done":
            self.finish()

    def submit_answer(self):
        if self.phase != "answer":
            return
        try:
            given = int(self.answer_var.get().strip())
        except ValueError:
            given = None
        self.answers.append((self.n_targets, given))
        self.next_block()

    def next_block(self):
        self.block_i += 1
        self.set_phase("intro" if self.block_i < len(self.blocks) else "done")

    # ------------------------------------------------------------ main loop
    def tick(self):
        s = self.stream
        now = time.time()
        el = now - self.phase_t0
        if now - self.status_t >= 0.1:            # not on every frame of the breathing guide
            self.status_t = now
            self.conn = connection_status(s)
            self.status.config(text=f"{self.conn[0]}      samples {s.samples}", fg=self.conn[1])
        _, _, connected, contact = self.conn

        if self.phase == "contact":
            good = connected and contact != "off"         # a weak contact is usable: the hum is filtered out
            self.good_since = (self.good_since or now) if good else None
            held = now - self.good_since if self.good_since else 0
            self.count.config(text=f"{min(held, CONTACT_GOOD_S):.0f}/{CONTACT_GOOD_S}", fg=GREEN if good else DIM)
            self.bar["value"] = min(100, held / CONTACT_GOOD_S * 100)
            if held >= CONTACT_GOOD_S or self.force or (SIM and connected):
                self.set_phase("intro")
            elif el > CONTACT_TIMEOUT_S and not self.btn.winfo_ismapped():
                self.btn.config(text="Contact still poor. Continue anyway", command=lambda: setattr(self, "force", True))
                self.btn.pack(pady=6)
        elif self.phase == "intro":
            left = INTRO_S - el
            self.count.config(text=f"{int(left) + 1}")
            if left <= 0:
                self.set_phase("block")
        elif self.phase == "block":
            label, task = self.blocks[self.block_i], self.current_task()
            left = BLOCK_S - el
            self.bar["value"] = min(100, el / BLOCK_S * 100)
            if task == "letters":
                i = int(el // (LETTER_ON + LETTER_GAP))
                showing = (el - i * (LETTER_ON + LETTER_GAP)) < LETTER_ON and i < len(self.letters)
                self.draw_dot(r=6, text=self.letters[i] if showing else "")
            elif task == "typing":                # redrawn on every key; --auto types ~4 keys/s, 1 in 20 wrong
                if AUTO and now >= self.auto_key_t:
                    self.auto_key_t = now + 0.25
                    want = PASSAGE_LOOP[self.type_pos % len(PASSAGE_LOOP)]
                    self.type_key(want if random.random() > 0.05 else "#")
            elif label == "relax":
                cycle = BREATH_IN + BREATH_OUT
                t = el % cycle                    # eased at both ends, so the dot turns round without a jerk
                frac = (0.5 - 0.5 * math.cos(math.pi * t / BREATH_IN) if t < BREATH_IN
                        else 0.5 + 0.5 * math.cos(math.pi * (t - BREATH_IN) / BREATH_OUT))
                self.draw_dot(r=14 + 40 * frac)
                way = "breathe in" if t < BREATH_IN else "breathe out"
                if self.count.cget("text") != way:
                    self.count.config(text=way, fg=DIM)
            else:
                self.draw_dot()
                self.count.config(text=f"{int(max(left, 0)) + (1 if left > 0 else 0)}")
            if now - self.last_sample_t >= 1.0 and connected:
                self.last_sample_t = now
                row = extract_row(s, now, since=self.phase_t0)     # slow features stay inside this block
                if row:
                    row.update(block=self.block_i, block_t0=self.phase_t0, label=label, task=task or "", sec_in_block=int(el),
                               warmup=int(el < DISCARD_S), lapse=0,      # typing pauses are set at the block's end
                               keys=sum(1 for k in self.key_times if k > now - 1) if task == "typing" else "")
                    self.rows.append(row)
                    clean = sum(1 for r in self.rows if r["block"] == self.block_i and not r["artifact"] and not r["warmup"])
                    base = {"relax": "in as it grows, out as it shrinks",
                            "typing": "accurate and steady, no rush"}.get(task or label, "eyes on the dot, face still")
                    self.sub.config(text=f"{base}      clean seconds: {clean}      {int(max(left, 0))} s left")
            if left <= 0:
                if task == "letters":
                    beep(880, 150)
                    self.set_phase("answer")
                else:
                    if task == "typing":
                        st = typing_stats(self.key_times, self.type_keys, self.type_errors, self.phase_t0, now)
                        mine = [r for r in self.rows if r["block"] == self.block_i]
                        for r, lapse in zip(mine, lapse_flags([r["t"] for r in mine], st)):
                            r["lapse"] = int(lapse)
                        self.typing_results.append(st)
                        beep(880, 150)
                    self.next_block()
        elif self.phase == "answer":
            if el > ANSWER_TIMEOUT_S:
                self.submit_answer()
        if self.phase != "done":                  # the breathing guide moves all the time: about 60 frames a second
            breathing = self.phase == "block" and self.block_i < len(self.blocks) and self.blocks[self.block_i] == "relax"
            self.after(16 if breathing else 50, self.tick)

    # ------------------------------------------------------------ results
    def finish(self):
        self.count.config(text="")
        self.bar.pack_forget()
        self.blocks_lbl.config(text="")
        self.draw_dot(colour=PANEL)
        raw, es = self.stop_recording()
        if not self.rows:
            self.instr.config(text="No data recorded")
            self.sub.config(text="The band was not connected during the blocks. Nothing saved.", fg=ORANGE)
            self.btn.config(text="Close", command=self.close)
            self.btn.pack(pady=10)
            return
        sim = self.session_sim = self.made_up()
        path = save_session(self.user, self.rows, raw=raw, esense=es, sim=sim)
        n = len(self.rows)
        clean = [r for r in self.rows if not r["artifact"] and not r["warmup"] and not r["lapse"]]
        lapsed = sum(1 for r in self.rows if r["lapse"] and not r["artifact"] and not r["warmup"])
        nf = sum(1 for r in clean if r["label"] == "focus")
        nr = sum(1 for r in clean if r["label"] == "relax")
        checks = []
        if self.answers:
            hits = sum(1 for truth, given in self.answers if given is not None and abs(given - truth) <= 1)
            checks.append("letters " + ", ".join(f"{g if g is not None else '-'}/{t}" for t, g in self.answers)
                          + f"  ({hits}/{len(self.answers)} within 1)")
        typed = self.typing_results
        if typed:
            checks.append("typing " + ";  ".join(typing_summary(st) for st in typed)
                          + (f"  ({lapsed} s of pauses left out)" if lapsed else ""))
        task_line = ("   task check: " + ";  ".join(checks)) if checks else ""
        append_session_index({
            "session": path.replace("\\", "/").split("/")[-1][:-4], "user": self.user,
            "created": datetime.now().isoformat(timespec="seconds"),
            "blocks": len(self.blocks), "block_s": BLOCK_S, "first": self.blocks[0], "task": TASK,
            "rows": n, "clean_rows": len(clean), "clean_focus": nf, "clean_relax": nr,
            "task_answers": ";".join(f"{g}/{t}" for t, g in self.answers),
            "typing_accuracy": ";".join("" if st["accuracy"] is None else f"{st['accuracy']:.1f}" for st in typed),
            "typing_keys": ";".join(str(st["keys"]) for st in typed),
            "typing_wpm": ";".join(f"{st['wpm']:.1f}" for st in typed),
            "typing_pauses": ";".join(str(len(st["pauses"])) for st in typed),
            "typing_paused_s": ";".join(f"{st['paused_s']:.1f}" for st in typed),
            "lapse_rows": lapsed,
            "sim": int(sim), "features": FEATURE_VERSION, "raw_s": round(len(raw) / FS),
        })
        self.instr.config(text=f"Session saved, {self.user}")
        self.sub.config(text=f"{n} rows, {len(clean)} clean ({nf} focus / {nr} relax).{task_line}\nTraining the model on all your sessions..."
                             + ("\nThe signal was made up: the session is marked simulated and kept out of every model." if sim else ""), fg=DIM)
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", f"Saved {path}\n\nTraining...")
        self.summary.pack(pady=8)
        threading.Thread(target=self._train_bg, daemon=True).start()
        self.after(300, self.poll_train)

    def _train_bg(self):
        try:
            result = ("ok", train(self.user))
        except Exception as e:  # noqa: BLE001
            result = ("err", f"{type(e).__name__}: {e}")
        try:                                       # then the shared "user", which pools everyone's sessions
            meta, err = rebuild_shared()
            if meta:
                self.shared_line = (f"Shared 'user' model rebuilt: {len(meta['people'])} "
                                    f"{'person' if len(meta['people']) == 1 else 'people'}, "
                                    + (f"{meta['cv_accuracy']*100:.0f}% on people it had not seen"
                                       + ("" if meta["usable"] else ", not used yet") if len(meta["people"]) >= 2
                                       else "needs a 2nd person before it is used for anyone else"))
            else:
                self.shared_line = f"Shared 'user' model not built: {err or 'no data'}"
        except Exception as e:  # noqa: BLE001  never lose the person's own result over the shared model
            self.shared_line = f"Shared 'user' model not updated: {e}"
        self.train_result = result

    def poll_train(self):
        if self.train_result is None:
            self.after(300, self.poll_train)
            return
        kind, res = self.train_result
        self._prev_cache.clear()
        if kind == "ok":
            report = format_report(res)
            built = f"Trained on all {res['n_sessions']} session(s), {res['n_blocks']} blocks, {res['n_clean']} clean seconds"
            before = self.meta_before
            if before:
                built += f": {before['cv_accuracy']*100:.0f}% before, {res['cv_accuracy']*100:.0f}% now"
                report = (f"Before this session: {before['n_sessions']} session(s), {before['n_blocks']} blocks, "
                          f"{before['cv_accuracy']*100:.1f}%\n\n" + report)
            if res.get("usable"):
                self.sub.config(text=f"{built}. The focus app, drone and adapt use it now.",
                                fg=GREEN if res["cv_accuracy"] >= 0.75 else ORANGE)
            else:
                self.sub.config(text=f"{built}. Still too weak to use: see the verdict below, then collect another session.", fg=ORANGE)
            if self.session_sim:
                self.sub.config(text=self.sub.cget("text") + "\nThis session was simulated: it is saved, but not "
                                                             "part of the model.")
        elif ONLY_SIMULATED in res:
            report = (f"No model was trained. This session's signal was made up, and {self.user} has no session recorded "
                      "from the band.\nSimulated sessions are saved, marked as simulated, and never used for a model.")
            self.sub.config(text="Session saved and marked simulated. No model is trained from a made-up signal.",
                            fg=ORANGE)
        elif "need at least" in res:
            report = (f"Not enough blocks to train a model yet ({res.split('have ')[-1]}; need {TRAIN_MIN_BLOCKS}: "
                      "2 focus + 2 relax).\nThis session is saved: the next session for the same name builds on it.")
            self.sub.config(text="Session saved. Collect another session to reach enough blocks for a model.", fg=ORANGE)
        else:
            report = f"Training failed: {res}\n\nIf scikit-learn is missing:  pip install scikit-learn"
            self.sub.config(text="Data saved, but training failed (see below).", fg=ORANGE)
        report += f"\n\n{self.shared_line}"
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", report)
        print(report)
        self.btn.config(text="Close", command=self.close)
        self.btn.pack(side="left", padx=(self.px(220), 10), pady=6)
        self.btn2.config(text="Collect another session", command=self.start)
        self.btn2.pack(side="left", pady=6)
        if AUTO:
            self.after(2500, self.close)

    def close(self):
        try:
            self.withdraw()                      # gone from the screen at once; letting go of the band can take
            self.update_idletasks()              # a few seconds
        except tk.TclError:
            pass
        self.stream.stop()
        self.destroy()


def main():
    if TASK not in FOCUS_TASKS:
        sys.exit(f"--task must be one of: {', '.join(FOCUS_TASKS)}")
    app = CollectApp()
    try:
        app.mainloop()
    except KeyboardInterrupt:        # Ctrl+C in the terminal: still disconnect cleanly so the band is free
        app.stream.stop()


if __name__ == "__main__":
    main()
