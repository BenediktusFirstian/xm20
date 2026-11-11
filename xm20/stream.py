"""
xm20_stream.py - shared live connection to the XM20 (XMind20) EEG headband.

    from xm20.stream import XM20Stream
    s = XM20Stream()            # or XM20Stream(sim=True) for fake data
    s.start()                   # runs Bluetooth in a background thread
    ...
    s.latest                    # dict: poorSignal, attention, meditation, 8 bands
    s.raw                       # deque of (time, value) raw EEG samples, 256 Hz
    s.events                    # queue of ("clench"|"blink", time, strength)
    s.clench_level              # 0..1.5 live meter (1.0 = trigger threshold)
    s.status                    # "connecting" / "streaming" / "reconnecting" / "sim"
    s.stop()

Detection (single forehead channel, heuristic):
  clench = burst of high-frequency muscle (EMG) energy
  blink  = large slow deflection with little high-frequency content
Thresholds adapt to the quiet baseline of the last ~10 s; `sensitivity`
scales them (higher = needs a harder clench).
"""
import asyncio
import collections
import math
import queue
import random
import threading
import time

ADDRESS = "D0:11:22:33:44:55"
NAME = "XMind20"
NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
FS = 256
BANDS = ["delta", "theta", "lowAlpha", "highAlpha", "lowBeta", "highBeta", "lowGamma", "midGamma"]
BLINK_SPAN = 0.3            # a blink spoils about this much signal on each side of its detection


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
    def __init__(self, sim: bool = False, address: str = ADDRESS, sensitivity: float = 1.0):
        self.sim = sim
        self.sim_state = "relax"    # simulation only: "relax" or "focus" changes the fake signal
        self.sim_clench_every = (10.0, 20.0)   # simulation only: seconds between fake clenches (Flappy wants more)
        self.address = address
        self.sensitivity = sensitivity
        self.raw = collections.deque(maxlen=FS * 60)
        self.esense = collections.deque(maxlen=1800)
        self.latest: dict = {}
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.status = "sim" if sim else "connecting"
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
        self.device_info: dict = {}  # manufacturer / model / hardware / firmware once connected
        self.connected_at = None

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

    def seconds_since_clench(self):
        return time.time() - self.last_clench

    def bad_intervals(self, now, back):
        """(start, end) of every blink and clench detected in the last `back` seconds: the stretches of signal
        that no EEG spectrum should include. The focus features and the viewer both cut around these."""
        return ([(b - BLINK_SPAN, b + BLINK_SPAN) for b in list(self.blink_times) if now - back < b <= now]
                + [(c - 0.15, c + 0.1) for c in list(self.clench_times) if now - back < c <= now])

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
        self.samples += 1
        self.raw.append((t, v))
        self._detect(t, v)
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

    async def _run_ble(self):
        from bleak import BleakClient, BleakScanner
        tg = ThinkGear(self._on_raw, self._on_esense)
        addr = self.address
        while not self._stop.is_set():
            try:
                self.status = "connecting"
                try:
                    client = BleakClient(addr, timeout=15)
                    await client.connect()
                except Exception:
                    self.status = "scanning"
                    found = await BleakScanner.discover(timeout=8, return_adv=True)
                    addr = None
                    for a, (dev, adv) in found.items():
                        if (dev.name or "").lower().startswith("xmind") or NUS_SERVICE in [u.lower() for u in adv.service_uuids]:
                            addr = a
                            break
                    if not addr:
                        addr = self.address
                        self.status = "band not found, retrying"
                        await asyncio.sleep(3)
                        continue
                    client = BleakClient(addr, timeout=15)
                    await client.connect()
                for uuid, label in (("2a29", "manufacturer"), ("2a24", "model"),
                                    ("2a27", "hardware"), ("2a26", "firmware")):
                    try:
                        val = await client.read_gatt_char(f"0000{uuid}-0000-1000-8000-00805f9b34fb")
                        self.device_info[label] = val.decode(errors="replace").strip("\x00 ")
                    except Exception:
                        pass
                await client.start_notify(NUS_TX, lambda _, d: tg.feed(bytes(d)))
                self.status = "streaming"
                self.connected_at = time.time()
                last = self.samples
                while not self._stop.is_set() and client.is_connected:
                    for _ in range(8):                      # 2 s stall check, but react to stop() within 0.25 s
                        await asyncio.sleep(0.25)
                        if self._stop.is_set():
                            break
                    if self._stop.is_set():
                        break
                    if self.samples == last:
                        break               # stalled
                    last = self.samples
                try:
                    await client.disconnect()
                except Exception:
                    pass
                self.status = "reconnecting"
            except Exception as e:  # noqa: BLE001
                self.status = f"error: {e}"
                await asyncio.sleep(3)

    def _run_sim(self):
        """Synthetic EEG with alpha/beta content, a blink every ~5.5 s, a clench every sim_clench_every s."""
        self.status = "sim"
        self.device_info = {"manufacturer": "simulation", "model": "fake XMind20", "hardware": "-", "firmware": "-"}
        self.connected_at = time.time()
        t0 = time.time()
        n = 0
        next_blink, next_clench = 3.0, 6.0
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
                if next_clench <= x < next_clench + 0.5:
                    v += random.gauss(0, 350)
                elif x >= next_clench + 0.5:
                    next_clench = x + random.uniform(*self.sim_clench_every)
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
