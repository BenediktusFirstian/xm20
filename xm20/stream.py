"""
xm20_stream.py - shared live connection to the XM20 (XMind20) EEG headband.

    from xm20.stream import XM20Stream
    s = XM20Stream()            # or XM20Stream(sim=True) for fake data
    s.start()                   # runs Bluetooth in a background thread
    ...
    s.latest                    # dict: poorSignal, attention, meditation, 8 bands
    s.raw                       # deque of (time, value) EEG samples, 256 Hz, mains hum filtered out
    s.raw_in                    # the same samples exactly as the band sent them (what collect saves)
    s.contact()                 # ("good" | "weak" | "off", hum level): electrode contact judged from the signal
    s.events                    # queue of ("clench"|"blink", time, strength)
    s.clench_level              # 0..1.5 live meter (1.0 = trigger threshold)
    s.status                    # "connecting" / "streaming" / "reconnecting" / "sim"
    s.simulated                 # True once any of the signal was made up (sim=True, or read through `hub --sim`)
    s.via_hub                   # True while the signal comes from the hub (xm20.py hub), not straight from the band
    s.on_chunk_cb               # optional f(t, clench_ratio, blink_ratio) for every 125 ms chunk (the clench switch)
    s.stop()

Detection (single forehead channel, heuristic):
  clench = burst of high-frequency muscle (EMG) energy
  blink  = large slow deflection with little high-frequency content
Thresholds adapt to the quiet baseline of the last ~10 s; `sensitivity`
scales them (higher = needs a harder clench).

Weak contact (2026-11-16)
  With a weak electrode contact the band picks up mains hum: 50 Hz at about 15 times its usual size, plus
  100 Hz and 150 Hz (which 256 Hz sampling folds down to 106 Hz). The band then reports poorSignal 200 and
  attention 0 every second, although the EEG underneath is still there at about half the usual
  signal-to-noise. So:
    * every sample goes through three narrow notch filters before anything else sees it (s.raw, the blink and
      clench detector, every feature). On a good contact they remove about 2% of the signal.
    * contact is judged from the signal itself (contact(), below) and the band's poorSignal is only logged.

The hub (2026-12-08)
  The band takes one Bluetooth connection, so two apps cannot both read it. `python xm20.py hub` holds that
  connection and passes the band's bytes on to every app on this computer over a local socket (127.0.0.1 only).
  Every stream looks for a hub first and takes the band itself only when none is running, so the apps need no
  change and no flag. Through the hub each app still filters and detects for itself; the hub only copies bytes.
  Frames on the socket: one kind byte, two length bytes (big-endian), the payload.
    B  hub -> app   the band's ThinkGear bytes, unchanged
    I  hub -> app   JSON: the hub's status, band, saved band sought, bands in range, device info (every second)
    C  app -> hub   a command: "switch" (the viewer's N)
"""
import asyncio
import collections
import json
import math
import os
import queue
import random
import threading
import time

from .paths import DATA_DIR

NAME = "XMind20"
NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
# Which band: no address is written in the code. The band that streamed last is remembered in BAND_FILE and
# taken again when it is in range; otherwise the nearest band in range is taken and remembered instead. Delete
# the file to forget it.
BAND_FILE = os.path.join(DATA_DIR, "band.txt")
KNOWN_WAIT_S = 6.0          # how long to look for the remembered band before taking another one in range
SCAN_S = 8.0                # with no remembered band: how long one search lasts
GATHER_S = 1.5              # ... and how long to keep listening after the first band shows, to take the nearest
FS = 256
BANDS = ["delta", "theta", "lowAlpha", "highAlpha", "lowBeta", "highBeta", "lowGamma", "midGamma"]
BLINK_SPAN = 0.3            # a blink spoils about this much signal on each side of its detection
MAINS_HZ = 50.0             # the wall supply here; 60 in the Americas
NOTCH_Q = 12.0              # each notch is about f/Q wide (4 Hz at 50 Hz) and settles in under 0.1 s
CLIP = 2040                 # the band's samples stop at -2048 / 2047: at the limit the electrode is floating
# contact(), from the last CONTACT_S seconds. Measured on Ben's recordings: quiet amplitude about 20 on a good
# contact, 45-50 on the weak one, 220-600 off the skin; hum 6-8 good, 50-150 weak, 140-210 off the skin.
CONTACT_S = 3.0
OFF_AMP = 150.0             # median 125 ms amplitude above this for CONTACT_S: no skin contact, only noise
FLAT_AMP = 0.5              # ... below this: a dead line
WEAK_HUM = 30.0             # hum above this: the contact is weak (the signal is used, but it is noisier)
HUB_HOST = "127.0.0.1"      # the hub listens on this computer only
HUB_PORT = int(os.environ.get("XM20_HUB_PORT", "47820"))
HUB_SILENT_S = 5.0          # an app leaves a hub that has sent nothing at all (not even its status) for this long


def notch_frequencies(mains=MAINS_HZ, fs=None):
    """Mains and its 2nd and 3rd harmonic as the sampled signal shows them: a tone above half the sample rate
    folds back (150 Hz appears at 256 - 150 = 106 Hz)."""
    fs = fs or FS
    out = []
    for k in (1, 2, 3):
        f = (mains * k) % fs
        f = fs - f if f > fs / 2 else f
        if 25.0 < f < fs / 2 - 2:          # never notch inside the 3-25 Hz EEG range
            out.append(f)
    return out


def remembered_band():
    """Address of the band that streamed last, or None."""
    try:
        with open(BAND_FILE, encoding="utf-8") as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def remember_band(address):
    try:
        os.makedirs(os.path.dirname(BAND_FILE), exist_ok=True)
        with open(BAND_FILE, "w", encoding="utf-8") as fh:
            fh.write(address)
    except OSError:
        pass                               # not being able to remember it only costs a search next time


def forget_band():
    for _ in range(10):
        try:
            os.remove(BAND_FILE)
            return
        except PermissionError:            # Windows will not delete a file another app is just reading
            time.sleep(0.02)
        except OSError:
            return


def looks_like_band(name, service_uuids):
    """(is it a candidate, does it carry the band's name). The name is the sure sign; the Nordic UART service
    alone is shared with other gadgets, so a nameless device with it is only taken when no named one is in range."""
    named = (name or "").lower().startswith(NAME.lower())
    return named or NUS_SERVICE in [u.lower() for u in service_uuids or ()], named


def pick_band(seen, known=None, only=False):
    """Which of the devices in range to connect to. seen: {address: (rssi, named)}.
    The known one when it is there; otherwise (unless only=True) the strongest named band, and only without
    any named band the strongest nameless candidate. None when there is nothing to take."""
    if known:
        for a in seen:
            if a.upper() == known.upper():
                return a
        if only:
            return None
    for want_named in (True, False):
        pool = [a for a, (_, named) in seen.items() if named == want_named]
        if pool:
            return max(pool, key=lambda a: seen[a][0])
    return None


def hub_frame(kind: bytes, payload: bytes = b"") -> bytes:
    """One frame on the hub's socket (see the module notes). Payloads over 65535 bytes go as several frames."""
    out = bytearray()
    for i in range(0, max(len(payload), 1), 0xFFFF):
        part = payload[i:i + 0xFFFF]
        out += kind + len(part).to_bytes(2, "big") + part
    return bytes(out)


def thinkgear_packet(payload: bytes) -> bytes:
    """AA AA LEN payload CHK, as the band sends it."""
    return b"\xaa\xaa" + bytes([len(payload)]) + payload + bytes([(~sum(payload)) & 0xFF])


def encode_raw(v: int) -> bytes:
    """One raw sample as the band sends it (the hub's simulation speaks the band's own bytes)."""
    v = max(-32768, min(32767, int(v)))
    return thinkgear_packet(b"\x80\x02" + v.to_bytes(2, "big", signed=True))


def encode_esense(es: dict) -> bytes:
    """The once-a-second values (poorSignal, attention, meditation, the 8 bands) as one ThinkGear packet."""
    p = bytearray()
    for code, name in ((0x02, "poorSignal"), (0x04, "attention"), (0x05, "meditation")):
        if name in es:
            p += bytes([code, max(0, min(255, int(es[name])))])
    if all(nm in es for nm in BANDS):
        p += b"\x83\x18" + b"".join(max(0, min(0xFFFFFF, int(es[nm]))).to_bytes(3, "big") for nm in BANDS)
    return thinkgear_packet(bytes(p))


class Notch:
    """One narrow band-stop filter (a biquad), fed a sample at a time."""

    def __init__(self, f0, q=NOTCH_Q, fs=None):
        w = 2 * math.pi * f0 / (fs or FS)
        alpha = math.sin(w) / (2 * q)
        a0 = 1 + alpha
        self.b0, self.b1, self.b2 = 1 / a0, -2 * math.cos(w) / a0, 1 / a0
        self.a1, self.a2 = -2 * math.cos(w) / a0, (1 - alpha) / a0
        self.x1 = self.x2 = self.y1 = self.y2 = None

    def step(self, x):
        if self.x1 is None:                # start settled at the first sample's level: no switch-on swing
            self.x1 = self.x2 = self.y1 = self.y2 = x
        y = self.b0 * x + self.b1 * self.x1 + self.b2 * self.x2 - self.a1 * self.y1 - self.a2 * self.y2
        self.x2, self.x1, self.y2, self.y1 = self.x1, x, self.y1, y
        return y


class ThinkGear:
    """Incremental NeuroSky ThinkGear parser: AA AA LEN payload CHK."""

    def __init__(self, on_raw, on_esense):
        self.buf = bytearray()
        self.on_raw, self.on_esense = on_raw, on_esense
        self.packets = self.bad = 0

    def feed(self, data: bytes):
        self.buf += data
        while True:
            i = self.buf.find(b"\xaa\xaa")
            if i < 0:
                self.buf.clear()
                return
            if len(self.buf) < i + 3:
                return
            length = self.buf[i + 2]
            if length > 169:
                del self.buf[: i + 1]
                continue
            end = i + 3 + length + 1
            if len(self.buf) < end:
                return
            payload = bytes(self.buf[i + 3 : i + 3 + length])
            chk = self.buf[end - 1]
            del self.buf[:end]
            if ((~sum(payload)) & 0xFF) != chk:
                self.bad += 1
                continue
            self.packets += 1
            self._payload(payload)

    def _payload(self, p: bytes):
        k, es, t = 0, {}, time.time()
        while k < len(p):
            while k < len(p) and p[k] == 0x55:
                k += 1
            if k >= len(p):
                break
            code = p[k]
            k += 1
            if code >= 0x80:
                n = p[k]
                k += 1
                v = p[k : k + n]
                k += n
                if code == 0x80 and n == 2:
                    self.on_raw(t, int.from_bytes(v, "big", signed=True))
                elif code == 0x83 and n == 24:
                    for j, nm in enumerate(BANDS):
                        es[nm] = int.from_bytes(v[3 * j : 3 * j + 3], "big")
            else:
                v = p[k]
                k += 1
                es[{0x02: "poorSignal", 0x04: "attention", 0x05: "meditation",
                    0x16: "blink"}.get(code, f"code{code:02x}")] = v
        if es:
            self.on_esense(t, es)


class XM20Stream:
    def __init__(self, sim: bool = False, address: str | None = None, sensitivity: float = 1.0,
                 use_hub: bool = True):
        self.sim = sim
        self.simulated = sim        # True once any of this stream's signal was made up: sim itself, or a hub that
        #                             shares a simulated band (hub --sim). It never goes back to False: what is
        #                             saved from this stream is marked simulated and kept out of training
        self.sim_state = "relax"    # simulation only: "relax" or "focus" changes the fake signal
        self.sim_clench_every = (10.0, 20.0)   # simulation only: seconds between fake clenches (Flappy wants more)
        self.sim_long_share = 0.0   # simulation only: share of fake clenches held 1.0-1.8 s instead of 0.5 s
        self.use_hub = use_hub      # look for a running hub before taking the band (the hub itself says False)
        self.via_hub = False
        self._hub_band = None
        self.address = address      # None: the remembered band, else the nearest one. An address: that band only
        self.sensitivity = sensitivity
        self.raw = collections.deque(maxlen=FS * 60)       # hum filtered out
        self.raw_in = collections.deque(maxlen=FS * 60)    # as the band sent it
        self._notches = [Notch(f) for f in notch_frequencies()]
        self._hum_sq = 0.0
        self._hum = collections.deque(maxlen=int(CONTACT_S * 8))    # hum size of each 125 ms chunk
        self._amp = collections.deque(maxlen=int(CONTACT_S * 8))    # amplitude of each 125 ms chunk
        self.clip_times = collections.deque(maxlen=200)             # samples at the band's limit
        self.esense = collections.deque(maxlen=1800)
        self.latest: dict = {}
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.status = "sim" if sim else "scanning"
        self.samples = 0
        self.clench_level = 0.0
        self.blink_level = 0.0
        self.last_hf = 0.0          # roughness of the last 125 ms chunk (muscle energy)
        self.last_lf = 0.0          # amplitude of the last 125 ms chunk (slow deflection)
        self.last_clench = 0.0
        self.last_blink = 0.0
        self.clench_count = 0
        self.blink_count = 0
        self.blink_times = collections.deque(maxlen=200)
        self.clench_times = collections.deque(maxlen=200)   # every chunk that counted as clench (the focus features skip them)
        self._chunk = []
        self._hf_base = collections.deque(maxlen=80)   # ~10 s of quiet chunks
        self._lf_base = collections.deque(maxlen=80)
        self._stop = threading.Event()
        self._thread = None
        self.on_raw_cb = None       # optional extra callbacks
        self.on_esense_cb = None
        self.on_bytes_cb = None     # the band's bytes as they arrive over Bluetooth (the hub passes them on)
        self.on_chunk_cb = None     # f(t, clench_ratio, blink_ratio) for every 125 ms chunk once thresholds exist
        self.device_info: dict = {}  # address / manufacturer / model / hardware / firmware once connected
        self.connected_at = None
        # which band (see BAND_FILE): what the apps can show while the search runs and once it is connected
        self.seeking = None         # the remembered address being looked for; None while any band will do
        self.in_range: dict = {}    # bands heard in the current or last search: {address: (rssi, named)}
        self.band = None            # address of the band being connected to, or connected
        self.band_new = False       # this band was not the remembered one: it has just been saved in its place
        self._switch = threading.Event()
        self._exclude = set()       # after switch_band(): the band that was left, skipped in the next search

    # ------------------------------------------------------------ public
    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        """Ask the Bluetooth thread to disconnect and wait briefly so the band is free for the next program."""
        self._stop.set()
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=4)

    def switch_band(self):
        """Forget the remembered band and connect to another band in range instead. With no other band in
        range it comes back to this one. Nothing happens in simulation or when an address was given.
        Through the hub, the hub is asked to switch (for every app reading it)."""
        if not self.sim and (not self.address or self.via_hub):
            self._switch.set()

    def seconds_since_clench(self):
        return time.time() - self.last_clench

    def bad_intervals(self, now, back):
        """(start, end) of every blink and clench detected in the last `back` seconds: the stretches of signal
        that no EEG spectrum should include. The focus features and the viewer both cut around these."""
        return ([(b - BLINK_SPAN, b + BLINK_SPAN) for b in list(self.blink_times) if now - back < b <= now]
                + [(c - 0.15, c + 0.1) for c in list(self.clench_times) if now - back < c <= now])

    def hum(self):
        """Size of the mains hum the filters are taking out (median over the last CONTACT_S seconds), in counts."""
        return _median(self._hum) if self._hum else 0.0

    def clipped(self, now, back):
        """True if a sample hit the band's limit in the last `back` seconds."""
        return any(now - back < c <= now for c in list(self.clip_times))

    def contact(self, now=None):
        """("good" | "weak" | "off", hum): electrode contact judged from the signal, not from the band's
        poorSignal (which reads 200 = off skin on a contact that still carries a usable signal).
          off  : samples at the band's limit, or nothing but large noise, or a dead line
          weak : mains hum well above normal; the hum is filtered out and the signal is used, but it is noisier
          good : otherwise"""
        hum = self.hum()
        if len(self._amp) < 8:
            return "off", hum
        now = now or (self.raw[-1][0] if self.raw else time.time())
        amp = _median(self._amp)
        if self.clipped(now, CONTACT_S) or amp >= OFF_AMP or amp < FLAT_AMP:
            return "off", hum
        return ("weak" if hum >= WEAK_HUM else "good"), hum

    def quiet_levels(self):
        """(median quiet roughness, median quiet amplitude) learned so far, or (None, None)."""
        if len(self._hf_base) < 8:
            return None, None
        return _median(self._hf_base), _median(self._lf_base)

    # thresholds actually used by _detect, for display / calibration
    def clench_threshold(self):
        hf_base, _ = self.quiet_levels()
        k = self.sensitivity
        return max((hf_base or 0) * 3.5 * k, 25 * k)

    def blink_threshold(self):
        _, lf_base = self.quiet_levels()
        k = self.sensitivity
        return max((lf_base or 0) * 4.0 * k, 80 * k)

    def blink_rate(self, window=60.0):
        now = time.time()
        return sum(1 for t in self.blink_times if now - t < window) * (60.0 / window)

    # ------------------------------------------------------------ data in
    def _on_raw(self, t, v):
        """v: the sample as the band sent it. on_raw_cb gets it unchanged; everything else gets it filtered."""
        self.samples += 1
        self.raw_in.append((t, v))
        if abs(v) >= CLIP:
            self.clip_times.append(t)
        x = v
        for n in self._notches:
            x = n.step(x)
        self._hum_sq += (v - x) ** 2
        self.raw.append((t, x))
        self._detect(t, x)
        if self.on_raw_cb:
            self.on_raw_cb(t, v)

    def _on_esense(self, t, es):
        self.latest.update(es)
        self.latest["time"] = t
        self.esense.append((t, dict(self.latest)))
        if self.on_esense_cb:
            self.on_esense_cb(t, es)

    def _detect(self, t, v):
        self._chunk.append(v)
        if len(self._chunk) < 32:          # 125 ms chunks
            return
        c = self._chunk
        self._chunk = []
        mean = sum(c) / len(c)
        lf = math.sqrt(sum((x - mean) ** 2 for x in c) / len(c))             # amplitude
        hf = math.sqrt(sum((c[i] - c[i - 1]) ** 2 for i in range(1, len(c))) / (len(c) - 1))  # roughness
        self.last_hf, self.last_lf = hf, lf
        self._hum.append(math.sqrt(self._hum_sq / len(c)))
        self._hum_sq = 0.0
        self._amp.append(lf)
        hf_base = _median(self._hf_base) if len(self._hf_base) >= 8 else None
        lf_base = _median(self._lf_base) if len(self._lf_base) >= 8 else None
        if hf_base is None:
            self._hf_base.append(hf)
            self._lf_base.append(lf)
            return
        k = self.sensitivity
        hf_ratio = hf / max(hf_base * 3.5 * k, 25 * k)
        lf_ratio = lf / max(lf_base * 4.0 * k, 80 * k)
        self.clench_level = min(hf_ratio, 1.5)
        self.blink_level = min(lf_ratio, 1.5)
        if self.on_chunk_cb:
            self.on_chunk_cb(t, hf_ratio, lf_ratio)
        if hf_ratio >= 1.0:
            if not self.clench_times or t - self.clench_times[-1] > 0.1:
                self.clench_times.append(t)
            if t - self.last_clench > 0.4:
                self.last_clench = t
                self.clench_count += 1
                self.events.put(("clench", t, hf_ratio))
        elif lf_ratio >= 1.0 and hf_ratio < 0.6:
            if t - self.last_blink > 0.3 and t - self.last_clench > 0.5:
                self.last_blink = t
                self.blink_count += 1
                self.blink_times.append(t)
                self.events.put(("blink", t, lf_ratio))
        if hf_ratio < 0.7 and lf_ratio < 0.7:   # only quiet chunks feed the baseline
            self._hf_base.append(hf)
            self._lf_base.append(lf)

    # ------------------------------------------------------------ threads
    def _run(self):
        if self.sim:
            self._run_sim()
        else:
            asyncio.run(self._run_ble())

    async def _wait(self, event, seconds):
        """Wait for the event, at most `seconds`, giving up within 0.25 s of stop() or switch_band().
        True if it was set."""
        end = time.monotonic() + seconds
        while not (event.is_set() or self._stop.is_set() or self._switch.is_set()) and time.monotonic() < end:
            await asyncio.sleep(0.25)
        return event.is_set()

    async def _find_band(self, known=None, only=False, exclude=(), scanner=None):
        """Listen for bands in range and return the one to connect to (a bleak device), or None.
        With a known address the search ends the moment that band shows; when it has not shown after
        KNOWN_WAIT_S, another band in range is taken instead (never with only=True). Without one, the search
        ends GATHER_S after the first band shows and takes the strongest, so the nearest of two wins.
        Addresses in `exclude` are not heard at all. self.in_range follows the search as it runs."""
        if scanner is None:
            from bleak import BleakScanner as scanner
        skip = {a.upper() for a in exclude}
        seen = {}                                  # address -> (device, rssi, named)
        first, hit = asyncio.Event(), asyncio.Event()
        self.in_range = {}

        def on_adv(dev, adv):
            if dev.address.upper() in skip:
                return
            ok, named = looks_like_band(dev.name or adv.local_name, adv.service_uuids)
            old = seen.get(dev.address)
            if not ok and not old:
                return
            named = named or bool(old and old[2])              # the name comes in some packets only
            seen[dev.address] = (dev, adv.rssi, named)
            self.in_range = {**self.in_range, dev.address: (adv.rssi, named)}   # a new dict: other threads read it
            first.set()
            if known and dev.address.upper() == known.upper():
                hit.set()

        async with scanner(detection_callback=on_adv):
            if known:
                await self._wait(hit, KNOWN_WAIT_S)
            elif await self._wait(first, SCAN_S):
                await self._wait(asyncio.Event(), GATHER_S)
        addr = pick_band({a: (rssi, named) for a, (_, rssi, named) in seen.items()}, known, only)
        return seen[addr][0] if addr else None

    def _clear_signal(self):
        """Drop everything heard from the band that was left, so the next band starts from its own signal."""
        for d in (self.raw, self.raw_in, self._hum, self._amp, self.esense, self.clip_times, self.blink_times,
                  self.clench_times, self._hf_base, self._lf_base):
            d.clear()
        self._chunk = []
        self._hum_sq = 0.0
        self._notches = [Notch(f) for f in notch_frequencies()]
        self.latest = {}

    async def _try_hub(self):
        """Read the band through a running hub instead of over Bluetooth. False at once when no hub is listening;
        otherwise runs until the hub goes away (or stop()) and returns True."""
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(HUB_HOST, HUB_PORT), 1.0)
        except (OSError, asyncio.TimeoutError):
            return False
        tg = ThinkGear(self._on_raw, self._on_esense)
        self.via_hub, self.status, self._hub_band = True, "connecting", None
        heard = time.monotonic()
        try:
            while not self._stop.is_set():
                if self._switch.is_set():                   # the viewer's N: the hub switches, for every app
                    self._switch.clear()
                    writer.write(hub_frame(b"C", b"switch"))
                    await writer.drain()
                try:
                    head = await asyncio.wait_for(reader.readexactly(3), 0.25)
                except asyncio.TimeoutError:
                    if time.monotonic() - heard > HUB_SILENT_S:
                        break
                    continue
                n = int.from_bytes(head[1:3], "big")
                payload = await asyncio.wait_for(reader.readexactly(n), HUB_SILENT_S) if n else b""
                heard = time.monotonic()
                if head[:1] == b"B":
                    tg.feed(payload)
                elif head[:1] == b"I":
                    self._hub_info(json.loads(payload.decode("utf-8")))
        except (OSError, EOFError, ValueError, asyncio.IncompleteReadError, asyncio.TimeoutError):
            pass                                            # the hub went away: look again, then the band itself
        finally:
            self.via_hub = False
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001 - closing a socket the hub already closed
                pass
        if not self._stop.is_set():
            self.status = "reconnecting"
        return True

    def _hub_info(self, info):
        """The hub's own state, shown by the apps as if this stream held the band."""
        st = info.get("status", "")
        band = info.get("band")
        if st == "sim" or band == "simulation":
            self.simulated = True                           # the hub's band is made up, though this app was not told
        if self._hub_band and band and band != self._hub_band:
            self._clear_signal()                            # the hub switched bands: start from the new one's signal
        self._hub_band = band or self._hub_band
        self.status = "streaming" if st == "sim" else st
        self.band, self.band_new, self.seeking = band, bool(info.get("band_new")), info.get("seeking")
        self.in_range = {a: (int(r), bool(nm)) for a, r, nm in info.get("in_range", [])}
        self.device_info = dict(info.get("device_info") or {})
        if self.status == "streaming" and self.connected_at is None:
            self.connected_at = time.time()

    async def _run_ble(self):
        from bleak import BleakClient
        tg = ThinkGear(self._on_raw, self._on_esense)
        while not self._stop.is_set():
            if self.use_hub and await self._try_hub():
                continue
            try:
                if self._switch.is_set():                   # asked for another band while none was connected
                    self._switch.clear()
                    forget_band()
                self.status = "scanning"
                known = self.address or remembered_band()
                self.seeking = known
                dev = await self._find_band(known, only=bool(self.address), exclude=self._exclude)
                if self._stop.is_set():
                    break
                if self._switch.is_set():
                    continue
                if dev is None:
                    self.status = "no other band found" if self._exclude else "band not found, retrying"
                    self._exclude = set()                   # so the band that was left is taken again
                    await self._wait(asyncio.Event(), 3)
                    continue
                self.status = "connecting"
                self.band, self.band_new = dev.address, False
                client = BleakClient(dev, timeout=15)
                await client.connect()
                self.device_info = {"address": dev.address}
                for uuid, label in (("2a29", "manufacturer"), ("2a24", "model"),
                                    ("2a27", "hardware"), ("2a26", "firmware")):
                    try:
                        val = await client.read_gatt_char(f"0000{uuid}-0000-1000-8000-00805f9b34fb")
                        self.device_info[label] = val.decode(errors="replace").strip("\x00 ")
                    except Exception:
                        pass
                def on_notify(_, d):
                    d = bytes(d)
                    if self.on_bytes_cb:
                        self.on_bytes_cb(d)
                    tg.feed(d)
                await client.start_notify(NUS_TX, on_notify)
                self.status = "streaming"
                self.connected_at = time.time()
                last = self.samples
                while not (self._stop.is_set() or self._switch.is_set()) and client.is_connected:
                    for _ in range(8):                      # 2 s stall check, but react to stop() within 0.25 s
                        await asyncio.sleep(0.25)
                        if self._stop.is_set() or self._switch.is_set():
                            break
                    if self._stop.is_set() or self._switch.is_set():
                        break
                    if self.samples == last:
                        break               # stalled
                    last = self.samples
                    self._exclude = set()
                    if not self.address and (known or "").upper() != dev.address.upper():
                        known = dev.address                 # remembered only once its samples really arrive
                        remember_band(known)
                        self.band_new = True
                try:
                    await client.disconnect()
                except Exception:
                    pass
                if self._switch.is_set():                   # leave this band and look for another
                    self._switch.clear()
                    forget_band()
                    self._exclude = {dev.address}
                    self._clear_signal()
                else:
                    self.status = "reconnecting"
            except Exception as e:  # noqa: BLE001
                self.status = f"error: {e}"
                await asyncio.sleep(3)

    def _run_sim(self):
        """Synthetic EEG with alpha/beta content, a blink every ~5.5 s, a clench every sim_clench_every s."""
        self.status = "sim"
        self.device_info = {"manufacturer": "simulation", "model": "fake XMind20", "hardware": "-", "firmware": "-",
                            "address": "-"}
        self.connected_at = time.time()
        t0 = time.time()
        n = 0
        next_blink, next_clench, clench_len = 3.0, 6.0, 0.5
        att, med = 50.0, 50.0
        last_es = 0
        while not self._stop.is_set():
            now = time.time()
            target = int((now - t0) * FS)
            while n < target:
                ts = t0 + n / FS
                x = ts - t0
                focus = self.sim_state == "focus"
                a_amp, b_amp = (10, 24) if focus else (25, 12)      # focus: less alpha, more beta
                v = a_amp * math.sin(2 * math.pi * 10 * x) + b_amp * math.sin(2 * math.pi * 20 * x) \
                    + 8 * math.sin(2 * math.pi * 3 * x) + random.gauss(0, 12)
                if next_blink <= x < next_blink + 0.3:
                    v += 450 * math.sin(math.pi * (x - next_blink) / 0.3)
                elif x >= next_blink + 0.3:
                    next_blink = x + random.uniform(3, 8)
                if next_clench <= x < next_clench + clench_len:
                    v += random.gauss(0, 350)
                elif x >= next_clench + clench_len:
                    next_clench = x + random.uniform(*self.sim_clench_every)
                    clench_len = random.uniform(1.0, 1.8) if random.random() < self.sim_long_share else 0.5
                self._on_raw(ts, int(v))
                n += 1
            if now - last_es >= 1.0:
                last_es = now
                focus = self.sim_state == "focus"
                att += ((72 if focus else 35) - att) * 0.2 + random.gauss(0, 4)
                med += ((35 if focus else 65) - med) * 0.2 + random.gauss(0, 4)
                att, med = min(100, max(0, att)), min(100, max(0, med))
                es = {"poorSignal": 0, "attention": int(att), "meditation": int(med)}
                base = [400000, 120000, 60000, 50000, 30000, 20000, 8000, 5000]
                scale = [1, 1, 0.5, 0.5, 2, 2, 1.3, 1.3] if focus else [1] * 8
                for nm, b, sc in zip(BANDS, base, scale):
                    es[nm] = int(b * sc * random.uniform(0.5, 1.6))
                self._on_esense(now, es)
            time.sleep(0.01)


def _median(seq):
    s = sorted(seq)
    m = len(s) // 2
    return s[m] if len(s) % 2 else 0.5 * (s[m - 1] + s[m])


if __name__ == "__main__":       # quick self-test:  python xm20_stream.py [--sim]
    import sys
    s = XM20Stream(sim="--sim" in sys.argv).start()
    try:
        while True:
            time.sleep(1)
            try:
                while True:
                    ev = s.events.get_nowait()
                    print(f"   EVENT {ev[0]} strength {ev[2]:.2f}")
            except queue.Empty:
                pass
            print(f"{s.status:12} samples={s.samples:7d} att={s.latest.get('attention','-'):>3} "
                  f"med={s.latest.get('meditation','-'):>3} clench={s.clench_level:.2f} blink={s.blink_level:.2f}")
    except KeyboardInterrupt:
        s.stop()
