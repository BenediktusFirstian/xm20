"""
xm20.py breathe - a paced breathing break. No band needed.

  python xm20.py breathe                     # 4 minutes at six breaths a minute
  python xm20.py breathe --minutes 3         # 1 to 10 minutes
  python xm20.py breathe --rate 5.5          # breaths a minute, 4.5 to 7
  python xm20.py breathe --auto --minutes 0.1    # headless test

A dot grows while you breathe in (4 s) and shrinks while you breathe out (6 s): six breaths a minute. Before
and after, one key press rates how calm you feel (1 to 5). Esc ends early.

Why six a minute (documentation/reports/Entrainment and vehicle sleep.md): at about that rate the breath falls in step with
the body's own blood-pressure rhythm, and heart rate swings widely with each breath. It is the one kind of
"frequency matching" in that report that holds up: strong evidence for the body's response, moderate for
feeling less stressed, thin for sleep, and none found for focus afterwards. So this promises calm, not focus.
The band is not used: it has no heart sensor, and the focus model cannot judge this exercise, because collect's
relax blocks, its "unfocused" examples, are this same breathing.

Each break adds a line to data/breathe_log.csv: when, who, minutes done, rate, calm before, calm after.
"""
import csv
import math
import os
import sys
import time
import tkinter as tk
from datetime import datetime

from xm20.paths import DATA_DIR
from xm20.profile import current_user
from xm20.ui import BG, FG, DIM, PANEL, BLUE, GREEN, FONT, SmoothDot, fine_timer, sharp_windows, ui_scale

IN_SHARE = 0.4                    # of each breath: 4 s in, 6 s out at six a minute
RATE_MIN, RATE_MAX = 4.5, 7.0     # the range resonance breathing is practised in
LOG = os.path.join(DATA_DIR, "breathe_log.csv")
LOG_FIELDS = ["time", "user", "minutes", "rate", "calm_before", "calm_after"]
SIZE = 520                        # layout pixels: multiplied by the screen's scaling (ui_scale)
R_MIN, R_MAX = 30, 190
FRAME_MS = 16                     # the dot is drawn again this often: about 60 times a second


def arg(flag, default, cast=float):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1:
        try:
            return cast(sys.argv[sys.argv.index(flag) + 1])
        except ValueError:
            return default
    return default


AUTO = "--auto" in sys.argv
RATE = min(RATE_MAX, max(RATE_MIN, arg("--rate", 6.0)))
MINUTES = min(10.0, max(0.05 if AUTO else 1.0, arg("--minutes", 4.0)))


def breath(t, rate=6.0):
    """Where a breath is t seconds into the exercise: (how full, 0 to 1, and "in" or "out"). The in-breath takes
    IN_SHARE of each cycle; both halves ease in and out so the dot never jerks."""
    cycle = 60.0 / rate
    x = (t % cycle) / cycle
    if x < IN_SHARE:
        return 0.5 - 0.5 * math.cos(math.pi * x / IN_SHARE), "in"
    return 0.5 + 0.5 * math.cos(math.pi * (x - IN_SHARE) / (1 - IN_SHARE)), "out"


def log_break(minutes, rate, before, after, user=None, path=None):
    path = path or LOG
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"time": datetime.now().isoformat(timespec="seconds"), "user": user or current_user() or "",
                    "minutes": round(minutes, 2), "rate": rate, "calm_before": before or "", "calm_after": after or ""})


class BreatheApp(tk.Tk):
    def __init__(self):
        sharp_windows()
        fine_timer()
        super().__init__()
        self.k = k = ui_scale(self)
        self.title("XM20 breathing break")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.head = tk.Label(self, text="", bg=BG, fg=FG, font=(FONT, 22, "bold"))
        self.head.pack(pady=(22, 4))
        self.sub = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 13), justify="center")
        self.sub.pack()
        self.canvas = tk.Canvas(self, width=int(SIZE * k), height=int((SIZE - 80) * k), bg=BG, highlightthickness=0)
        self.canvas.pack(padx=int(30 * k), pady=(6, 6))
        # a soft-edged dot that can be any size, not only whole pixels: it grows evenly (Tk's own oval steps)
        self.dot = SmoothDot(self.canvas, SIZE * k / 2, (SIZE - 80) * k / 2, R_MAX * k)
        self.foot = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 12))
        self.foot.pack(pady=(0, 18))
        self.before = self.after_rating = None
        self.said = None                          # the words on screen while breathing
        self.t0 = self.done_s = 0.0
        self.bind("<Key>", self.on_key)
        self.protocol("WM_DELETE_WINDOW", self.finish)
        self.after(100, self.focus_force)         # started from a console, the keys would otherwise stay there
        self.ask("before")
        self.tick()

    def draw(self, frac, colour=BLUE):
        self.dot.draw((R_MIN + (R_MAX - R_MIN) * frac) * self.k, colour)

    def ask(self, phase):
        self.phase, self.phase_t0, self.said = phase, time.time(), None
        self.head.config(text="How calm do you feel right now?")
        self.sub.config(text="1  not at all      2      3      4      5  very calm\npress a number key")
        self.foot.config(text=f"{MINUTES:g} min at {RATE:g} breaths a minute.  Esc ends early." if phase == "before"
                         else "Enter skips this.")
        self.draw(0.15, PANEL)

    def start(self):
        self.phase, self.t0 = "breathe", time.time()
        self.sub.config(text="through the nose if you can; let the belly move, shoulders loose")

    def on_key(self, e):
        if e.keysym == "Escape":
            self.finish()
        elif self.phase in ("before", "after") and (e.char in tuple("12345") or e.keysym in ("Return", "KP_Enter")):
            self.rate(int(e.char) if e.char in tuple("12345") else None)
        elif self.phase == "done":
            self.destroy()

    def rate(self, rating):
        """The answer to "how calm": before the exercise it starts it, after it ends the break."""
        if self.phase == "before":
            self.before = rating
            self.start()
        elif self.phase == "after":
            self.after_rating = rating
            self.finish()

    def finish(self):
        """Log the break (if any breathing was done) and say goodbye; called at the end, on Esc and on close."""
        if self.phase == "done":
            self.destroy()
            return
        if self.phase == "breathe":
            self.done_s = time.time() - self.t0
        was, self.phase = self.phase, "done"
        if self.done_s >= 20:
            log_break(self.done_s / 60, RATE, self.before, self.after_rating)
        if was == "before" or AUTO:
            self.destroy()
            return
        change = ""
        if self.before and self.after_rating:
            change = f"calm {self.before} before, {self.after_rating} after.  "
        self.head.config(text="Done")
        self.sub.config(text=f"{self.done_s / 60:.1f} min of paced breathing.  {change}\nAny key closes.")
        self.foot.config(text="")
        self.draw(0.15, GREEN)
        self.after(8000, lambda: self.winfo_exists() and self.destroy())

    def tick(self):
        now = time.time()
        if self.phase in ("before", "after") and AUTO and now - self.phase_t0 > 0.3:
            self.rate(3)
        if self.phase == "breathe":
            el = now - self.t0
            left = MINUTES * 60 - el
            if left <= 0:
                self.done_s = el
                self.ask("after")
            else:
                frac, way = breath(el, RATE)
                self.draw(frac)
                said = ("breathe in" if way == "in" else "breathe out", f"{int(left) // 60}:{int(left) % 60:02d} left")
                if said != self.said:                    # the words change once a second at most: leave them alone
                    self.said = said                     # between, so each frame is only the dot
                    self.head.config(text=said[0])
                    self.foot.config(text=said[1])
        if self.phase != "done":
            self.after(FRAME_MS if self.phase == "breathe" else 50, self.tick)


def main():
    BreatheApp().mainloop()


if __name__ == "__main__":
    main()
