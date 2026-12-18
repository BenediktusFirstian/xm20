"""
The logic of the clench switch (xm20.py switch): telling a deliberate long jaw clench from the short clenches
of chewing, talking and swallowing, and pressing a key combination when one is seen. The window is in
xm20/apps/switch.py.

What a long clench is, from the stream's clench ratio (muscle roughness of each 125 ms chunk over the clench
threshold; 1.0 is where the stream counts a clench):
  * it starts on a chunk at START or above,
  * it lasts while the ratio stays at HOLD or above (a little lower than START, so an even clench whose muscle
    signal wavers is not cut in two), and one chunk below HOLD is forgiven,
  * it ends at the second chunk in a row below HOLD, and is taken when it lasted MIN_S to MAX_S seconds.
    Shorter is everyday jaw use; longer is more likely a yawn, a long chew or the band being moved.
By default it fires when the clench is let go ("release"), a quarter second after the jaw relaxes; that is
the only way to know it was not too long. "hold" fires as soon as MIN_S is reached instead: quicker, but a
yawn then switches too.
After firing, nothing fires again for REFRACTORY_S seconds and not before the jaw has relaxed once.

Each clench of 0.3 s or more is logged to data/switch_log.csv (fired or not, and why not), so the thresholds
can be tuned on the real band: the aim is at most one unwanted switch in ten minutes of ordinary work.
"""
import csv
import os
import sys
from datetime import datetime

from .paths import DATA_DIR

CHUNK_S = 0.125           # the stream's chunk length (32 samples at 256 Hz)
START = 1.0               # clench ratio that starts a clench
HOLD = 0.7                # ... and keeps it going
DIP_CHUNKS = 1            # chunks below HOLD forgiven inside a clench
MIN_S, MAX_S = 0.5, 2.5   # how long a clench must last to count
REFRACTORY_S = 1.5        # after a switch: this long before the next can fire
LOG_MIN_S = 0.3           # clenches shorter than this are not logged (every blink-sized twitch would be)
LOG = os.path.join(DATA_DIR, "switch_log.csv")
LOG_FIELDS = ["time", "held_s", "peak", "result", "sent", "mode", "keys", "source"]


class LongClench:
    """Fed the clench ratio of every chunk, says when a long clench has happened.

      det = LongClench()
      ev = det.feed(t, ratio, ok)     # ok: the signal can be trusted (connected, on the skin)
      ev is None, or a dict: {"result": "switch" | "too short" | "too long" | "after a switch",
                               "held_s": seconds, "peak": highest ratio, "t": time}
    det.held(t) is how long the clench going on now has lasted (0 if none), for a progress bar."""

    def __init__(self, min_s=MIN_S, max_s=MAX_S, start=START, hold=HOLD, dip_chunks=DIP_CHUNKS,
                 refractory_s=REFRACTORY_S, mode="release", chunk_s=CHUNK_S):
        if mode not in ("release", "hold"):
            raise ValueError("mode is 'release' or 'hold'")
        self.min_s, self.max_s, self.start, self.hold = min_s, max_s, start, hold
        self.dip_chunks, self.refractory_s, self.mode, self.chunk_s = dip_chunks, refractory_s, mode, chunk_s
        self.blocked_until = float("-inf")
        self.need_quiet = False       # after a switch: the jaw must relax once before the next clench counts
        self.n = 0                    # chunks seen: the hold is timed by these, on the band's own clock (the
        self._reset()                 # arrival times bunch up in Bluetooth's bursts)

    def _reset(self):
        self.t0 = self.last = None    # numbers of the first and the latest chunk over HOLD
        self.dips = 0
        self.peak = 0.0
        self.fired = False            # "hold" mode: this clench has already switched
        self.blocked = False          # this clench began inside the refractory time

    def held(self):
        if self.t0 is None:
            return 0.0
        return (self.last - self.t0 + 1) * self.chunk_s

    def _event(self, result, t):
        return {"result": result, "held_s": round(self.held(), 3), "peak": round(self.peak, 2), "t": t}

    def _fire(self, t):
        self.blocked_until = t + self.refractory_s
        self.need_quiet = True
        return self._event("switch", t)

    def feed(self, t, ratio, ok=True):
        self.n += 1
        if not ok:                                    # no trust in the signal: forget any clench under way
            self._reset()
            return None
        if self.t0 is None:
            if ratio < self.hold:
                self.need_quiet = False
            if ratio >= self.start:
                self.t0 = self.last = self.n
                self.peak = ratio
                self.blocked = self.need_quiet or t < self.blocked_until
            return None
        if ratio >= self.hold:
            self.last, self.dips, self.peak = self.n, 0, max(self.peak, ratio)
            if (self.mode == "hold" and not self.fired and not self.blocked
                    and self.min_s <= self.held() <= self.max_s):
                self.fired = True
                return self._fire(t)
            return None
        self.dips += 1
        if self.dips <= self.dip_chunks:
            return None
        # let go: judge the clench that just ended
        held, fired, blocked = self.held(), self.fired, self.blocked
        if fired:
            ev = None                                 # "hold" mode already switched on it
        elif held < self.min_s:
            ev = self._event("too short", t)
        elif held > self.max_s:
            ev = self._event("too long", t)
        elif blocked:
            ev = self._event("after a switch", t)
        elif self.mode == "release":
            ev = self._fire(t)
        else:
            ev = None
        self._reset()
        if ratio < self.hold:
            self.need_quiet = False                   # this chunk is the relaxed jaw
        return ev


# ---------------------------------------------------------------- keys
VK = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "tab": 0x09, "enter": 0x0D,
      "esc": 0x1B, "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25,
      "up": 0x26, "right": 0x27, "down": 0x28, "backspace": 0x08, "delete": 0x2E}
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
VK.update({chr(c): c for c in range(ord("0"), ord("9") + 1)})
VK.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x5B}   # keys Windows wants flagged as extended


def parse_keys(text):
    """'ctrl+tab' -> [0x11, 0x09]. Raises ValueError naming an unknown key."""
    names = [k.strip().lower() for k in text.replace(" ", "").split("+") if k.strip()]
    if not names:
        raise ValueError("no keys given")
    unknown = [k for k in names if k not in VK]
    if unknown:
        raise ValueError(f"unknown key {unknown[0]!r}; known: {', '.join(sorted(set(VK) - set('0123456789')))}")
    return [VK[k] for k in names]


def pretty_keys(text):
    return "+".join(k.strip().capitalize() if len(k.strip()) > 1 else k.strip().upper()
                    for k in text.split("+"))


def send_keys(vks):
    """Press the keys in order and let go in reverse order, as a person does, to the window in front.
    Windows only (SendInput). Returns True if Windows took all the key events. Windows ignores them when the
    window in front runs as administrator and this program does not."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):           # only there to give the union its full size
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    KEYUP, EXT = 0x0002, 0x0001
    seq = [(vk, 0) for vk in vks] + [(vk, KEYUP) for vk in reversed(vks)]
    arr = (INPUT * len(seq))()
    for i, (vk, up) in enumerate(seq):
        arr[i].type = 1                                # INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, 0, up | (EXT if vk in EXTENDED else 0), 0, 0)
    sent = ctypes.windll.user32.SendInput(len(seq), arr, ctypes.sizeof(INPUT))
    return sent == len(seq)


def log_clench(ev, sent, mode, keys, source, path=None):
    path = path or LOG
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"time": datetime.now().isoformat(timespec="seconds"), "held_s": ev["held_s"],
                    "peak": ev["peak"], "result": ev["result"], "sent": int(bool(sent)), "mode": mode,
                    "keys": keys, "source": source})

