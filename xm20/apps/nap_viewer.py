"""
xm20.py nap_viewer - just the live view: the band's signal as it comes in, and what the ezscore-f sleep scorer
says about it. No ticks, no alarm, no start screen, and nothing is saved.

  python xm20.py nap_viewer
  python xm20.py nap_viewer --sim          # fake signal, no band needed

It opens straight onto the graphs of the nap recorder's live view (xm20/apps/nap.py):
  top     the frequencies so far: time runs left to right, 0 to 30 Hz bottom to top, brighter = more of that
          frequency then
  strip   what ezscore-f said, every 10 seconds: one colour for awake, one for REM, one for the other sleep
          stages, grey for artifact
  bottom  the newest 30 seconds of the signal itself, with drift and mains hum taken out
and above them the scorer's reading in words (awake, N1, N2, N3, REM or artifact), how sure it is, and the
chance it gives each stage. The mouse over the top picture reads out the time, the frequency and what the
scorer said then.

The scorer needs its own environment (python tools.py ezscore-setup), takes about a minute to load, and gives
its first reading after 30 seconds of signal. Without it the signal is shown alone. Its reading is a guess from
this band's one channel and is unchecked on this band (xm20/sleepscore.py says why).

The newest KEEP_S seconds (50 minutes) are kept, which is as far back as the scorer looks; older signal drops
off the left. To record a nap, with the ticks that say when you fell asleep, use python xm20.py nap.
"""
import array
import bisect
import sys
import threading
import time
import tkinter as tk

from xm20 import nap, sleepscore
from xm20.apps.nap import LIVE_DRAW_S, LIVE_SCORE_S, SignalView, reading_text
from xm20.stream import XM20Stream
from xm20.ui import BG, DIM, FONT, connection_status

SIM = "--sim" in sys.argv
KEEP_S = sleepscore.LIVE_EPOCHS * nap.EPOCH_S      # the scorer never looks further back than this
TRIM_S = 60.0                                      # older signal is dropped a minute at a time


def newest(raw_t, raw_v, keep_s=KEEP_S, slack_s=TRIM_S):
    """(raw_t, raw_v) cut down to the newest keep_s seconds, once they hold more than keep_s + slack_s; otherwise
    the same two objects. raw_t: arrival times, rising."""
    if not len(raw_t) or raw_t[-1] - raw_t[0] <= keep_s + slack_s:
        return raw_t, raw_v
    first = bisect.bisect_left(raw_t, raw_t[-1] - keep_s)
    return raw_t[first:], raw_v[first:]


class NapViewer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("XM20 nap viewer" + (" (simulation)" if SIM else ""))
        self.geometry("900x660")
        self.configure(bg=BG)
        self.lock = threading.Lock()              # the Bluetooth thread adds samples while the window trims them
        self.raw_t, self.raw_v = array.array("d"), array.array("h")
        self.readings = []                        # ezscore-f's readings: [time, stage, six chances]
        self.next_draw = self.next_score = 0.0
        self.scorer = sleepscore.LiveScorer()
        self.stream = XM20Stream(sim=SIM)
        self.stream.on_raw_cb = self.on_raw
        self.stream.start()

        self.status = tk.Label(self, text="", bg=BG, fg=DIM, font=(FONT, 11))
        self.status.pack(pady=(12, 6))
        self.view = SignalView(self)
        self.view.ticks_row, self.view.since = False, "shown (the newest 50 are kept)"
        self.view.HELP = "Top: brighter = more of that frequency at that time.      Strip: what ezscore-f said then."
        self.view.readout.config(text=self.view.HELP)
        self.view.set_live(True)
        self.view.pack()
        tk.Label(self, text="Nothing is saved.  To record a nap:  python xm20.py nap        Esc closes", bg=BG, fg=DIM,
                 font=(FONT, 11)).pack(side="bottom", pady=(0, 12))
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.loop()

    def on_raw(self, t, v):                       # runs on the Bluetooth thread
        with self.lock:
            self.raw_t.append(t)
            self.raw_v.append(max(-32768, min(32767, v)))

    def draw(self, now):
        """Redraw the graphs from the signal kept so far, and ask ezscore-f again when it is time."""
        with self.lock:
            self.raw_t, self.raw_v = newest(self.raw_t, self.raw_v)
            n = min(len(self.raw_t), len(self.raw_v))
            raw_t, raw_v = self.raw_t[:n], self.raw_v[:n]
        if n < 2:
            return
        self.readings = [r for r in self.readings if r[0] >= raw_t[0]]
        info = {"t_start": raw_t[0], "t_end": raw_t[-1], "ticks": [], "presses": [], "live": self.readings}
        self.view.show(info, raw_t, raw_v)
        if now >= self.next_score and self.scorer.submit(*self.view.samples, raw_t[-1]):
            self.next_score = now + LIVE_SCORE_S

    def loop(self):
        now = time.time()
        text, colour, _, _ = connection_status(self.stream)
        self.status.config(text=text, fg=colour)
        self.readings += [[round(t, 1), stage, *chances] for t, stage, chances in self.scorer.take()]
        started = self.raw_t[0] if len(self.raw_t) else now
        self.view.set_reading(*reading_text(self.scorer, self.readings, now, started))
        if now >= self.next_draw:
            self.draw(now)
            self.next_draw = time.time() + LIVE_DRAW_S           # counted from the end of the drawing
        self.after(40, self.loop)

    def close(self):
        self.scorer.close()
        self.stream.stop()
        self.destroy()


def main():
    app = NapViewer()
    try:
        app.mainloop()
    finally:
        app.scorer.close()
        app.stream.stop()


if __name__ == "__main__":
    main()
