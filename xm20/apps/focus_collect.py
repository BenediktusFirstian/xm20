"""
xm20.py collect - collect labelled FOCUS / RELAX data and (re)train the user's SVM.

  python xm20.py collect                       # current user (set by the baseline app)
  python xm20.py collect --blocks 6 --block-s 30
  python xm20.py collect --task subtract       # the older silent-arithmetic focus task
  python xm20.py collect --sim --auto simtest --block-s 8    # headless test

Protocol: contact check, then alternating RELAX / FOCUS blocks. The start screen picks 2 to 8 blocks in total
(default 4, 30 s each, about 2.5 min); --blocks N pre-selects it.

Every session adds to the same user's earlier ones: the start screen shows what that name already has, and
training always uses ALL of their sessions, so short top-up sessions (even 2 blocks) keep improving one model.
The first session needs at least 4 blocks (2 focus + 2 relax) before a model can be trained.
  FOCUS  (letters) : letters flash one at a time AT the dot; count how often the target letter
                     appears; type your count afterwards. Forces continuous attention with no eye
                     movement, and the answer shows whether you really were on task.
  RELAX            : the dot slowly grows and shrinks; breathe with it. Eyes stay on the dot.
Which condition comes first alternates from session to session.

One feature row per second (the same extract_row the live apps use) goes to
data/focus/<user>/<timestamp>.csv with its label. The first 3 s of each block and any second
with a clench, blink, big movement or poor contact are flagged so training skips them.
At the end the model is retrained on ALL of this user's sessions and the report is shown.
"""
import math
import random
import string
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
from datetime import datetime

from xm20.stream import XM20Stream
from xm20.profile import current_user, list_profiles, load_profile
from xm20.focus_model import (extract_row, save_session, list_sessions, append_session_index, train, format_report,
                              load_rows, clean_rows, load_meta, slug, rebuild_shared)
from xm20.profile import is_shared
from xm20.ui import BG, FG, DIM, PANEL, GREEN, ORANGE, RED, BLUE, FONT, beep, connection_status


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
BLOCKS = min(MAX_BLOCKS, max(MIN_BLOCKS, arg("--blocks", 4, int)))   # in total, alternating; the start screen can change it
TRAIN_MIN_BLOCKS = 4                      # the trainer needs 2 focus + 2 relax clean blocks across all sessions
BLOCK_S = arg("--block-s", 30.0, float)
TASK = arg("--task", "letters")           # "letters" or "subtract"
DISCARD_S, INTRO_S = 3, 5
CONTACT_GOOD_S, CONTACT_TIMEOUT_S = 3, 60
LETTER_ON, LETTER_GAP = 0.5, 0.25         # letter task timing
TARGET_RATE = 0.22
BREATH_IN, BREATH_OUT = 4.0, 6.0           # relax breathing guide
ANSWER_TIMEOUT_S = 12


class CollectApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("XM20 focus data collector" + (" (simulation)" if SIM else ""))
        self.geometry("880x660")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.stream = XM20Stream(sim=SIM).start()

        self.status = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 11))
        self.status.pack(pady=(14, 0))
        self.instr = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 26, "bold"), wraplength=800, justify="center")
        self.instr.pack(pady=(18, 6))
        self.sub = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 14), wraplength=780, justify="center")
        self.sub.pack()
        # one canvas for the dot, the breathing circle and the letters, so the gaze never has to move
        self.canvas = tk.Canvas(self, width=240, height=200, bg=BG, highlightthickness=0)
        self.canvas.pack(pady=4)
        self.count = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 40, "bold"))
        self.count.pack()
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("x.Horizontal.TProgressbar", troughcolor=PANEL, background=BLUE, thickness=14)
        self.bar = ttk.Progressbar(self, length=640, mode="determinate", style="x.Horizontal.TProgressbar")
        self.bar.pack(pady=(6, 0))
        self.blocks_lbl = tk.Label(self, text="", bg=BG, fg=DIM, font=("Consolas", 12))
        self.blocks_lbl.pack(pady=(8, 0))
        self.answer_var = tk.StringVar()
        self.answer = tk.Entry(self, textvariable=self.answer_var, font=(FONT, 22), width=6, justify="center")
        self.answer.bind("<Return>", lambda e: self.submit_answer())
        self.btn = tk.Button(self, text="", bg="#485460", fg=FG, font=(FONT, 12), relief="flat", padx=16, pady=6)
        self.btn2 = tk.Button(self, text="", bg=BLUE, fg="white", font=(FONT, 12, "bold"), relief="flat", padx=16, pady=6)
        self.summary = tk.Text(self, height=17, width=100, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat")

        # name screen
        self.name_frame = tk.Frame(self, bg=BG)
        tk.Label(self.name_frame, text="User", bg=BG, fg=FG, font=(FONT, 14)).grid(row=0, column=0, sticky="w")
        self.name_var = tk.StringVar(value=current_user() or "")
        self.entry = tk.Entry(self.name_frame, textvariable=self.name_var, font=(FONT, 16), width=22)
        self.entry.grid(row=1, column=0, pady=6, sticky="w")
        tk.Button(self.name_frame, text="Start session", command=self.start, bg=BLUE, fg="white",
                  font=(FONT, 13, "bold"), relief="flat", padx=18, pady=6).grid(row=1, column=1, padx=14)
        self.entry.bind("<Return>", lambda e: self.start())
        picker = tk.Frame(self.name_frame, bg=BG)
        picker.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        tk.Label(picker, text="Blocks", bg=BG, fg=FG, font=(FONT, 12)).pack(side="left", padx=(0, 10))
        self.block_btns = {}
        for n in range(MIN_BLOCKS, MAX_BLOCKS + 1):
            b = tk.Label(picker, text=str(n), bg=PANEL, fg=DIM, font=(FONT, 12, "bold"), width=3, pady=4, cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda e, n=n: self.set_blocks(n))
            self.block_btns[n] = b
        self.user_info = tk.Label(self.name_frame, text="", bg=BG, fg=DIM, font=(FONT, 11), justify="left",
                                  anchor="w", wraplength=720)
        self.user_info.grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        hint = []
        if list_profiles():
            hint.append("baseline profiles: " + ", ".join(list_profiles()))
        if not current_user():
            hint.append("tip: run the baseline app first so every program knows this user")
        tk.Label(self.name_frame, text="\n".join(hint), bg=BG, fg=DIM, font=(FONT, 10), justify="left").grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.n_blocks = BLOCKS
        self._prev_cache = {}
        self.meta_before = None
        self.name_var.trace_add("write", lambda *a: self.update_name_info())

        self.phase = "name"
        self.phase_t0 = time.time()
        self.user = None
        self.rows = []
        self.blocks = []
        self.block_i = 0
        self.num = self.step = 0
        self.target = ""
        self.letters = []
        self.n_targets = 0
        self.answers = []                 # (truth, answered) per focus block
        self.good_since = None
        self.force = False
        self.last_sample_t = 0
        self.train_result = None
        self.show_name()
        self.after(50, self.tick)
        self.protocol("WM_DELETE_WINDOW", self.close)
        if AUTO:
            self.name_var.set(AUTO)
            self.after(500, self.start)

    # ------------------------------------------------------------ drawing helpers
    def draw_dot(self, r=12, text="", colour=BLUE):
        c = self.canvas
        c.delete("all")
        cx, cy = 120, 100
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=colour, outline="")
        if text:
            c.create_text(cx, cy, text=text, fill=FG, font=(FONT, 64, "bold"))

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
            b.config(bg=BLUE if k == n else PANEL, fg="white" if k == n else DIM)
        nf, nr = n // 2, n - n // 2                  # relax or focus gets the odd block; the order alternates per session
        total = (n * (BLOCK_S + INTRO_S) + nf * 6) / 60
        task = "count a target letter at the dot" if TASK == "letters" else "silent subtraction"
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
        previous = len(list_sessions(name))
        self.meta_before = load_meta(name)
        first = "relax" if previous % 2 == 0 else "focus"
        other = "focus" if first == "relax" else "relax"
        self.blocks = ([first, other] * MAX_BLOCKS)[:self.n_blocks]
        self.block_i = 0
        self.rows = []
        self.answers = []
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
            ch = "F" if b == "focus" else "R"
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
            self.sub.config(text="Adjust the band until the signal reads GOOD for 3 seconds.\nA little moisture on the forehead helps.")
            self.draw_dot()
        elif phase == "intro":
            label = self.blocks[self.block_i]
            if label == "focus" and TASK == "letters":
                self.target = random.choice("ABCDEFGHJKLMNPRSTUVXYZ")
                n = int(math.ceil(BLOCK_S / (LETTER_ON + LETTER_GAP)))
                others = [ch for ch in string.ascii_uppercase if ch not in (self.target, "I", "O", "Q", "W")]
                self.letters = [self.target if random.random() < TARGET_RATE else random.choice(others) for _ in range(n)]
                self.n_targets = self.letters.count(self.target)
                self.instr.config(text=f"Next: FOCUS. Count the letter  {self.target}")
                self.sub.config(text=f"Letters will flash at the dot. Count every  {self.target}  silently.\n"
                                     "Eyes on the dot, face and jaw still. You will type your count afterwards.")
            elif label == "focus":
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
            label = self.blocks[self.block_i]
            if label == "focus" and TASK == "letters":
                self.instr.config(text=f"FOCUS    count the  {self.target}")
                self.sub.config(text="eyes on the dot, face still")
                beep(1100, 120)
                self.after(180, lambda: beep(1100, 120))
            elif label == "focus":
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
        text, col, connected, sig = connection_status(s)
        self.status.config(text=f"{text}      samples {s.samples}", fg=col)

        if self.phase == "contact":
            good = connected and sig == 0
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
            label = self.blocks[self.block_i]
            left = BLOCK_S - el
            self.bar["value"] = min(100, el / BLOCK_S * 100)
            if label == "focus" and TASK == "letters":
                i = int(el // (LETTER_ON + LETTER_GAP))
                showing = (el - i * (LETTER_ON + LETTER_GAP)) < LETTER_ON and i < len(self.letters)
                self.draw_dot(r=6, text=self.letters[i] if showing else "")
            elif label == "relax":
                cycle = BREATH_IN + BREATH_OUT
                t = el % cycle
                frac = t / BREATH_IN if t < BREATH_IN else 1 - (t - BREATH_IN) / BREATH_OUT
                self.draw_dot(r=int(14 + 40 * frac))
                self.count.config(text="breathe in" if t < BREATH_IN else "breathe out", fg=DIM)
            else:
                self.draw_dot()
                self.count.config(text=f"{int(max(left, 0)) + (1 if left > 0 else 0)}")
            if now - self.last_sample_t >= 1.0 and connected:
                self.last_sample_t = now
                row = extract_row(s, now)
                if row:
                    row.update(block=self.block_i, label=label, sec_in_block=int(el), warmup=int(el < DISCARD_S))
                    self.rows.append(row)
                    clean = sum(1 for r in self.rows if r["block"] == self.block_i and not r["artifact"] and not r["warmup"])
                    base = {"relax": "in as it grows, out as it shrinks"}.get(label, "eyes on the dot, face still")
                    self.sub.config(text=f"{base}      clean seconds: {clean}      {int(max(left, 0))} s left")
            if left <= 0:
                if label == "focus" and TASK == "letters":
                    beep(880, 150)
                    self.set_phase("answer")
                else:
                    self.next_block()
        elif self.phase == "answer":
            if el > ANSWER_TIMEOUT_S:
                self.submit_answer()
        if self.phase != "done":
            self.after(50, self.tick)

    # ------------------------------------------------------------ results
    def finish(self):
        self.count.config(text="")
        self.bar.pack_forget()
        self.blocks_lbl.config(text="")
        self.draw_dot(colour=PANEL)
        if not self.rows:
            self.instr.config(text="No data recorded")
            self.sub.config(text="The band was not connected during the blocks. Nothing saved.", fg=ORANGE)
            self.btn.config(text="Close", command=self.close)
            self.btn.pack(pady=10)
            return
        path = save_session(self.user, self.rows)
        n = len(self.rows)
        clean = [r for r in self.rows if not r["artifact"] and not r["warmup"]]
        nf = sum(1 for r in clean if r["label"] == "focus")
        nr = sum(1 for r in clean if r["label"] == "relax")
        prof = load_profile(self.user)
        task_line = ""
        if self.answers:
            hits = sum(1 for truth, given in self.answers if given is not None and abs(given - truth) <= 1)
            task_line = "   task check: " + ", ".join(f"{g if g is not None else '-'}/{t}" for t, g in self.answers) \
                        + f"  ({hits}/{len(self.answers)} within 1)"
        append_session_index({
            "session": path.replace("\\", "/").split("/")[-1][:-4], "user": self.user,
            "created": datetime.now().isoformat(timespec="seconds"),
            "blocks": len(self.blocks), "block_s": BLOCK_S, "first": self.blocks[0], "task": TASK,
            "rows": n, "clean_rows": len(clean), "clean_focus": nf, "clean_relax": nr,
            "task_answers": ";".join(f"{g}/{t}" for t, g in self.answers),
            "sim": int(SIM), "baseline_profile": (prof or {}).get("created", ""),
        })
        self.instr.config(text=f"Session saved, {self.user}")
        self.sub.config(text=f"{n} rows, {len(clean)} clean ({nf} focus / {nr} relax).{task_line}\nTraining the model on all your sessions...", fg=DIM)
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
            _, meta, err = rebuild_shared()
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
        self.btn.pack(side="left", padx=(220, 10), pady=6)
        self.btn2.config(text="Collect another session", command=self.start)
        self.btn2.pack(side="left", pady=6)
        if AUTO:
            self.after(2500, self.close)

    def close(self):
        self.stream.stop()
        self.destroy()


def main():
    app = CollectApp()
    try:
        app.mainloop()
    except KeyboardInterrupt:        # Ctrl+C in the terminal: still disconnect cleanly so the band is free
        app.stream.stop()


if __name__ == "__main__":
    main()
