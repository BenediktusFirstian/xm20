"""
xm20.py focus - live focus level from the user's trained SVM.

  python xm20.py focus                  # current user
  python xm20.py focus --user alice
  python xm20.py focus --sim            # fake data: alternates focus / relax every 20 s
  python xm20.py focus --report         # print today's log summary (no window)
  python xm20.py focus --report 2026-11-09

Levels, from the smoothed focus probability (or the band's attention score when no usable model exists):
  DEEP FOCUS  >= 80%      FOCUSED  55-80%      DISTRACTED  30-55%      MUCH DISTRACTED  < 30%
A level must hold for 2 s before it is shown, and crossing a threshold needs a small extra margin,
so the display does not flicker. Seconds with a clench, blink, big movement or poor contact are
shown as artifact and hold the previous estimate.
Log: data/focus_log/<user>/<date>.csv, one row per second.
"""
import collections
import csv
import os
import sys
import time
import tkinter as tk
from datetime import datetime, date

from xm20.stream import XM20Stream
from xm20.profile import current_user
from xm20.focus_model import FocusClassifier, extract_row, slug, LEVELS
from xm20.paths import FOCUS_LOG_DIR as LOG_DIR
from xm20.ui import BG, FG, DIM, PANEL, ORANGE, RED, FONT, LEVEL_COLORS, connection_status, mmss

TIMELINE_W = 840            # one column per second = 14 minutes
LEVEL_NAMES = [name for name, _ in LEVELS]


def arg(flag, default=None):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1 and not sys.argv[sys.argv.index(flag) + 1].startswith("--"):
        return sys.argv[sys.argv.index(flag) + 1]
    return default


SIM = "--sim" in sys.argv
USER = arg("--user") or current_user() or "user"
SECONDS = float(arg("--seconds") or 0) or None


class FocusApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"XM20 focus  -  {USER}" + (" (simulation)" if SIM else ""))
        self.geometry("900x640")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.stream = XM20Stream(sim=SIM).start()
        self.clf = FocusClassifier(USER)
        self.t0 = time.time()
        self.last_row_t = 0
        self.tl = collections.deque(maxlen=TIMELINE_W)
        self.sec_total = self.sec_art = 0
        self.sec_level = collections.Counter()
        self.deep_streak = self.best_deep = 0
        self.log_f = self.log_w = None
        self.log_day = None
        self.closed = False

        if self.clf.model is not None:
            mt = self.clf.meta
            head, hcol = (f"{USER}    model: {mt.get('cv_accuracy', 0)*100:.0f}% leave-blocks-out, "
                          f"trained {mt.get('trained', '')[:10]}, {mt.get('n_sessions', 0)} session(s)"), DIM
        elif self.clf.reason:
            head, hcol = f"{USER}    {self.clf.reason}", ORANGE
        else:
            head, hcol = f"{USER}    NO TRAINED MODEL - using the band's attention score as a stand-in. Run the focus collector.", ORANGE
        tk.Label(self, text=head, bg=BG, fg=hcol, font=(FONT, 11), wraplength=860).pack(pady=(12, 0))
        self.status = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 11))
        self.status.pack(pady=(2, 0))

        self.level_lbl = tk.Label(self, text="waiting for data", bg=BG, fg=DIM, font=(FONT, 44, "bold"))
        self.level_lbl.pack(pady=(22, 0))
        self.since_lbl = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 12))
        self.since_lbl.pack()
        self.gauge = tk.Canvas(self, width=640, height=44, bg=BG, highlightthickness=0)
        self.gauge.pack(pady=(14, 2))
        tk.Label(self, text="much distracted  < 30%     |     distracted  30-55%     |     focused  55-80%     |     deep focus  >= 80%",
                 bg=BG, fg=DIM, font=(FONT, 9)).pack()

        self.timeline = tk.Canvas(self, width=TIMELINE_W, height=56, bg=PANEL, highlightthickness=0)
        self.timeline.pack(pady=(22, 0))
        tk.Label(self, text="last 14 minutes, one column per second.  grey = movement / blink / poor contact",
                 bg=BG, fg=DIM, font=(FONT, 9)).pack()

        self.stats = tk.Label(self, text="", bg=BG, fg=FG, font=("Consolas", 12), justify="left")
        self.stats.pack(pady=(26, 0))
        self.foot = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 9))
        self.foot.pack(side="bottom", pady=8)
        self.draw_gauge(None, False)
        self.after(250, self.tick)
        self.protocol("WM_DELETE_WINDOW", self.close)

    # ------------------------------------------------------------ loop
    def tick(self):
        text, col, connected, _ = connection_status(self.stream)
        self.status.config(text=text, fg=col)
        now = time.time()
        if SIM:
            self.stream.sim_state = "focus" if int((now - self.t0) // 20) % 2 else "relax"
        if connected and now - self.last_row_t >= 1.0:
            self.last_row_t = now
            row = extract_row(self.stream, now)
            if row:
                self.on_row(row)
        elif not connected:
            self.level_lbl.config(text="not connected", fg=RED)
            self.since_lbl.config(text="")
        if SECONDS and now - self.t0 > SECONDS:
            self.close()
            return
        self.after(250, self.tick)

    def on_row(self, row):
        self.clf.update(row)
        level, art = self.clf.level, bool(row["artifact"])
        self.sec_total += 1
        if art:
            self.sec_art += 1
            colour = LEVEL_COLORS["artifact"]
        else:
            self.sec_level[level] += 1
            colour = LEVEL_COLORS.get(level, LEVEL_COLORS["unknown"])
        if level == "deep focus" and not art:
            self.deep_streak += 1
            self.best_deep = max(self.best_deep, self.deep_streak)
        else:
            self.deep_streak = 0
        self.tl.append(colour)
        self.log(row, level, art)
        self.redraw(level, art, row["t"])

    # ------------------------------------------------------------ drawing
    def redraw(self, level, art, t):
        p = self.clf.p
        if art:
            self.level_lbl.config(text="movement / artifact", fg=LEVEL_COLORS["artifact"])
        elif level == "unknown":
            self.level_lbl.config(text="settling...", fg=DIM)
        else:
            self.level_lbl.config(text=level.upper(), fg=LEVEL_COLORS[level])
        if self.clf.level_since and level != "unknown":
            self.since_lbl.config(text=f"for {mmss(t - self.clf.level_since)}")
        self.draw_gauge(p, art)
        c = self.timeline
        c.delete("all")
        x0 = TIMELINE_W - len(self.tl)
        for i, colour in enumerate(self.tl):
            c.create_line(x0 + i, 6, x0 + i, 50, fill=colour)
        for m in range(1, 15):
            x = TIMELINE_W - m * 60
            c.create_line(x, 50, x, 56, fill=DIM)
        tot = max(self.sec_total, 1)
        counted = max(self.sec_total - self.sec_art, 1)

        def cell(name):
            s = self.sec_level.get(name, 0)
            return f"{name:16} {mmss(s)}  {s / counted * 100:3.0f}%"

        self.stats.config(text=(f"{cell('deep focus')}      {cell('focused')}\n"
                                f"{cell('distracted')}      {cell('much distracted')}\n\n"
                                f"session {mmss(self.sec_total)}    longest deep focus {mmss(self.best_deep)}    "
                                f"artifacts {self.sec_art / tot * 100:.0f}%"
                                + ("    [attention stand-in]" if self.clf.fallback else "")))
        self.foot.config(text=f"log: data\\focus_log\\{slug(USER)}\\{date.today().isoformat()}.csv")

    def draw_gauge(self, p, art):
        c = self.gauge
        c.delete("all")
        w, h = 640, 44
        zones = [(0.0, 0.30, "much distracted"), (0.30, 0.55, "distracted"), (0.55, 0.80, "focused"), (0.80, 1.0, "deep focus")]
        for a, b, name in zones:                                   # faint zone tint
            c.create_rectangle(int(w * a), 12, int(w * b), h - 12, fill=self._dim(LEVEL_COLORS[name]), outline="")
        if p is not None:
            name = LEVELS[max(i for i, (_, thr) in enumerate(LEVELS) if p >= thr)][0]
            c.create_rectangle(0, 12, int(w * p), h - 12, fill=LEVEL_COLORS[name], outline="")
        for _, _, name in zones[1:]:
            pass
        for thr in (0.30, 0.55, 0.80):
            x = int(w * thr)
            c.create_line(x, 4, x, h - 4, fill=FG, width=2)
        c.create_text(w // 2, h // 2, text=("artifact" if art else f"{int(100 * p)}%" if p is not None else ""),
                      fill=FG, font=(FONT, 11, "bold"))

    @staticmethod
    def _dim(hex_colour, factor=0.35):
        r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
        bg = (0x1e, 0x27, 0x2e)
        return "#%02x%02x%02x" % tuple(int(bgc + (cc - bgc) * factor) for cc, bgc in zip((r, g, b), bg))

    # ------------------------------------------------------------ log
    def log(self, row, level, art):
        day = date.today().isoformat()
        if self.log_w is None or day != self.log_day:
            if self.log_f:
                self.log_f.close()
            d = os.path.join(LOG_DIR, slug(USER))
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, f"{day}.csv")
            new = not os.path.exists(path)
            self.log_f = open(path, "a", newline="")
            self.log_w = csv.writer(self.log_f)
            self.log_day = day
            if new:
                self.log_w.writerow(["t", "time", "p", "score", "level", "artifact", "attention", "meditation", "model"])
        self.log_w.writerow([f"{row['t']:.1f}", datetime.fromtimestamp(row["t"]).isoformat(timespec="seconds"),
                             f"{self.clf.p:.3f}" if self.clf.p is not None else "", self.clf.score, level, int(art),
                             int(row["attention"]), int(row["meditation"]), "attention" if self.clf.fallback else "svm"])
        if self.sec_total % 10 == 0:
            self.log_f.flush()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stream.stop()
        if self.log_f:
            self.log_f.close()
        counted = max(self.sec_total - self.sec_art, 1)
        parts = ", ".join(f"{n} {self.sec_level.get(n, 0) / counted * 100:.0f}%" for n in LEVEL_NAMES)
        print(f"{USER}: {mmss(self.sec_total)} logged: {parts}; longest deep focus {mmss(self.best_deep)}")
        try:
            self.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------- report mode
def report(day):
    path = os.path.join(LOG_DIR, slug(USER), f"{day}.csv")
    if not os.path.exists(path):
        print(f"no focus log for {USER} on {day}\n  ({path})")
        return
    hours = collections.defaultdict(collections.Counter)
    streak = best = 0
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            h = hours[r["time"][11:13]]
            h["total"] += 1
            if r["artifact"] == "1":
                h["artifact"] += 1
            else:
                h[r.get("level", "unknown")] += 1
            if r.get("level") == "deep focus" and r["artifact"] == "0":
                streak += 1
                best = max(best, streak)
            else:
                streak = 0
    print(f"Focus log   {USER}   {day}")
    print(f"{'hour':>5} {'minutes':>8} {'deep':>6} {'focused':>8} {'distr.':>7} {'much':>6} {'artif.':>7}")
    tot = collections.Counter()
    for hh in sorted(hours):
        h = hours[hh]
        tot.update(h)
        n = max(h["total"] - h["artifact"], 1)
        print(f"{hh:>4}h {h['total'] / 60:8.1f} {h['deep focus'] / n * 100:5.0f}% {h['focused'] / n * 100:7.0f}% "
              f"{h['distracted'] / n * 100:6.0f}% {h['much distracted'] / n * 100:5.0f}% {h['artifact'] / max(h['total'], 1) * 100:6.0f}%")
    n = max(tot["total"] - tot["artifact"], 1)
    print(f"total {tot['total'] / 60:.1f} min: deep {tot['deep focus'] / n * 100:.0f}%, focused {tot['focused'] / n * 100:.0f}%, "
          f"distracted {tot['distracted'] / n * 100:.0f}%, much distracted {tot['much distracted'] / n * 100:.0f}%, "
          f"longest deep focus {mmss(best)}")


def main():
    if "--report" in sys.argv:
        report(arg("--report") or date.today().isoformat())
    else:
        app = FocusApp()
        try:
            app.mainloop()
        except KeyboardInterrupt:
            app.close()


if __name__ == "__main__":
    main()
