"""
Screen warmth for adapt: tints every display towards a lower colour temperature through the gamma ramp, fading
gradually, and always puts the original ramp back.

  screen = ScreenWarmth.open(min_kelvin=3400)       # None on systems without a backend
  screen.set_kelvin(4500, fade_s=90)                # fades in ~1 s steps, evenly in mired (1e6 / K)
  screen.reset()                                    # original ramps back at once, backup file removed

How
  Windows: GetDeviceGammaRamp / SetDeviceGammaRamp on each attached display (ctypes). The new ramp is the
  original ramp times a per-channel factor from the Tanner Helland Kelvin -> RGB approximation, normalised so
  6500 K is exactly the original (any colour calibration is kept). macOS and Linux: not built; adapt runs the
  screen as a dry run there.

  Windows refuses ramps that stray far from identity unless HKLM\\SOFTWARE\\Microsoft\\Windows NT\\
  CurrentVersion\\ICM\\GdiIcmGammaRange (DWORD) is 256. A refusal never crashes anything: the screen stays at the
  last accepted step, and `error` says what happened so adapt can print and log it. This module never edits the
  registry.

Guaranteed reset
  The original ramps are written to data/adapt_gamma_backup.json before the first change, and the file is removed
  after a clean reset. If a session dies without resetting (killed, power cut), the next ScreenWarmth.open() finds
  the file and restores those ramps first; `python xm20.py adapt --reset-screen` does the same on demand.
  adapt itself resets on normal exit, Ctrl+C, SIGTERM, a crash, the Quit button and closing the console window.
"""
import atexit
import json
import math
import os
import platform
import subprocess
import threading
import time

from xm20.paths import DATA_DIR

BACKUP_PATH = os.path.join(DATA_DIR, "adapt_gamma_backup.json")
NEUTRAL_K = 6500


# ------------------------------------------------------------------------------------------------ colour
def kelvin_to_rgb(k):
    """Tanner Helland's approximation of a black body's colour, (r, g, b) in 0..255."""
    t = k / 100.0
    if t <= 66:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
    else:
        r = 329.698727446 * (t - 60) ** -0.1332047592
        g = 288.1221695283 * (t - 60) ** -0.0755148492
    if t >= 66:
        b = 255.0
    elif t <= 19:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10) - 305.0447927307
    return tuple(min(255.0, max(0.0, c)) for c in (r, g, b))


def channel_factors(k):
    """Per-channel gain that turns 6500 K (the screen as it is) into k. Never above 1."""
    ref, rgb = kelvin_to_rgb(NEUTRAL_K), kelvin_to_rgb(k)
    return tuple(min(1.0, c / r) for c, r in zip(rgb, ref))


def mired_mix(k0, k1, p):
    """Kelvin a fraction p of the way from k0 to k1, evenly in mired, which is how the eye sees the change."""
    m0, m1 = 1e6 / k0, 1e6 / k1
    return 1e6 / (m0 + (m1 - m0) * min(1.0, max(0.0, p)))


def scale_ramp(ramp, factors):
    """ramp: [r[256], g[256], b[256]] of 0..65535."""
    return [[min(65535, int(round(v * f))) for v in ch] for ch, f in zip(ramp, factors)]


# ------------------------------------------------------------------------------------------------ backends
class WindowsGamma:
    """Gamma ramps of every attached display. read() -> {display: ramp}; write({display: ramp}) -> refused names."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.user32, self.gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        self.gdi32.CreateDCW.restype = wintypes.HDC
        self.gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
        self.gdi32.GetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
        self.gdi32.SetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
        self.gdi32.DeleteDC.argtypes = [wintypes.HDC]
        self.Ramp = (wintypes.WORD * 256) * 3
        self.dcs = {name: self.gdi32.CreateDCW(name, None, None, None) for name in self._displays()}
        self.dcs = {n: dc for n, dc in self.dcs.items() if dc}
        if not self.dcs:
            raise OSError("no display device context")

    def _displays(self):
        ct, wt = self.ct, self.wt

        class DisplayDevice(ct.Structure):
            _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128),
                        ("StateFlags", wt.DWORD), ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]
        out, i = [], 0
        while True:
            d = DisplayDevice()
            d.cb = ct.sizeof(d)
            if not self.user32.EnumDisplayDevicesW(None, i, ct.byref(d), 0):
                return out
            if d.StateFlags & 0x1:                  # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
                out.append(d.DeviceName)
            i += 1

    def read(self):
        out = {}
        for name, dc in self.dcs.items():
            r = self.Ramp()
            if self.gdi32.GetDeviceGammaRamp(dc, self.ct.byref(r)):
                out[name] = [list(r[c]) for c in range(3)]
        return out

    def write(self, ramps):
        refused = []
        for name, ramp in ramps.items():
            dc = self.dcs.get(name)
            if not dc:
                continue
            r = self.Ramp()
            for c in range(3):
                r[c][:] = ramp[c]
            if not self.gdi32.SetDeviceGammaRamp(dc, self.ct.byref(r)):
                refused.append(name)
        return refused

    def close(self):
        for dc in self.dcs.values():
            self.gdi32.DeleteDC(dc)
        self.dcs = {}


def identity_ramp():
    return [[i * 257 for i in range(256)] for _ in range(3)]


def gamma_range_extended():
    """True if Windows is set to accept strong gamma ramps (GdiIcmGammaRange = 256)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ICM") as k:
            return winreg.QueryValueEx(k, "GdiIcmGammaRange")[0] >= 256
    except (OSError, ImportError):
        return False


def display_conflicts():
    """Other things that change the screen's colour and would fight with adapt: a list of short warnings."""
    out = []
    if platform.system() != "Windows":
        return out
    try:
        import winreg
        key = (r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store\DefaultAccount\Current"
               r"\default$windows.data.bluelightreduction.bluelightreductionstate"
               r"\windows.data.bluelightreduction.bluelightreductionstate")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            data = winreg.QueryValueEx(k, "Data")[0]
        if len(data) > 18 and data[18] == 0x15:     # the byte Windows flips when Night Light is on
            out.append("Windows Night Light is on")
    except (OSError, ImportError):
        pass
    try:
        tasks = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
        for exe, name in (("flux.exe", "f.lux"), ("iris.exe", "Iris"), ("lightbulb.exe", "LightBulb")):
            if f'"{exe}"' in tasks:
                out.append(f"{name} is running")
    except (OSError, subprocess.SubprocessError):
        pass
    return out


# ------------------------------------------------------------------------------------------------ fader
class ScreenWarmth:
    """Fades the screen between colour temperatures. tick(now) does one step; start() runs it in a thread every
    step_s. Thread-safe; reset() is idempotent and safe from any thread (console-close handler, atexit)."""

    def __init__(self, backend, min_kelvin=3400, step_s=1.0, backup_path=BACKUP_PATH, clock=time.monotonic):
        self.backend, self.min_kelvin, self.step_s = backend, min_kelvin, step_s
        self.backup_path, self.clock = backup_path, clock
        self.lock = threading.RLock()
        self.recovered = restore_backup(backend, backup_path)      # a previous session left the screen warm
        self.original = backend.read()
        if not self.original:
            raise OSError("could not read the display gamma ramp")
        self.kelvin = float(NEUTRAL_K)          # what the screen shows now
        self.fade = None                        # (k_from, k_to, t_start, seconds)
        self.error = ""                         # set once when Windows refuses a ramp; cleared by take_error()
        self.stuck = False                      # after a refusal: no more changes this session
        self.backed_up = False
        self.closed = False
        self._thread = None

    @classmethod
    def open(cls, min_kelvin=3400):
        """ScreenWarmth for this computer, or raises OSError / NotImplementedError saying why not."""
        if platform.system() != "Windows":
            raise NotImplementedError(f"screen warmth is not built for {platform.system()} yet")
        return cls(WindowsGamma(), min_kelvin)

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        atexit.register(self.reset)
        return self

    def _run(self):
        while not self.closed:
            self.tick(self.clock())
            time.sleep(self.step_s)

    def set_kelvin(self, k, fade_s):
        k = max(float(k), float(self.min_kelvin))
        with self.lock:
            if self.closed or self.stuck:
                return
            self.fade = (self.kelvin, k, self.clock(), max(0.0, float(fade_s)))
        if fade_s <= 0:
            self.tick(self.clock())

    def target(self):
        with self.lock:
            return self.fade[1] if self.fade else self.kelvin

    def tick(self, now):
        """One step of the current fade. Returns the Kelvin shown."""
        with self.lock:
            if self.closed or self.stuck or not self.fade:
                return self.kelvin
            k0, k1, t0, dur = self.fade
            p = 1.0 if dur <= 0 else (now - t0) / dur
            k = mired_mix(k0, k1, p)
            if p >= 1.0:
                self.fade = None
            if abs(k - self.kelvin) < 0.5 and self.fade is not None:
                return self.kelvin
            if not self.backed_up:
                save_backup(self.original, self.backup_path)
                self.backed_up = True
            f = channel_factors(k)
            refused = self.backend.write({n: scale_ramp(r, f) for n, r in self.original.items()})
            if refused:
                self.stuck, self.fade = True, None
                hint = ("" if gamma_range_extended() else
                        " Windows limits how far the gamma ramp may move unless the registry value "
                        r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ICM\GdiIcmGammaRange (DWORD) is 256.")
                self.error = (f"Windows refused the screen at {k:.0f} K on {', '.join(refused)}; the screen stays at "
                              f"{self.kelvin:.0f} K for the rest of this session.{hint}")
                return self.kelvin
            self.kelvin = k
            return k

    def take_error(self):
        with self.lock:
            e, self.error = self.error, ""
            return e

    def reset(self):
        """Original ramps back at once, backup removed, backend closed. Safe to call more than once."""
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.fade = None
            try:
                self.backend.write(self.original)
                self.kelvin = float(NEUTRAL_K)
                if os.path.exists(self.backup_path):
                    os.remove(self.backup_path)
            except OSError:
                pass
            finally:
                close = getattr(self.backend, "close", None)
                if close:
                    close()


def save_backup(ramps, path=BACKUP_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "ramps": ramps}, f)
    os.replace(tmp, path)


def restore_backup(backend, path=BACKUP_PATH):
    """If a backup is lying around, a session ended without resetting: put those ramps back. Returns True if so."""
    if not os.path.exists(path):
        return False
    try:
        with open(path) as f:
            ramps = json.load(f)["ramps"]
        backend.write(ramps)
        os.remove(path)
        return True
    except (OSError, ValueError, KeyError):
        return False


def reset_screen():
    """For `adapt --reset-screen`: undo a session that did not clean up. Returns a message."""
    if platform.system() != "Windows":
        return f"nothing to do: screen warmth is not built for {platform.system()}"
    backend = WindowsGamma()
    try:
        if restore_backup(backend):
            return "screen restored from the backup a previous session left behind"
        backend.write({n: identity_ramp() for n in backend.dcs})
        return "no backup found; every display set to the plain (identity) gamma ramp"
    finally:
        backend.close()
