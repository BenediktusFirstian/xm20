"""
Soundscape player for adapt: looping brown / pink / white noise or a WAV file, with smooth equal-power crossfades.

  player = SoundPlayer(max_volume=0.5).start()      # opens the default output device (sounddevice)
  player.play("brown_noise", 0.20, fade_s=5)        # fade in
  player.play("pink_noise", 0.25, fade_s=20)        # equal-power crossfade to another sound
  player.mute(True)                                 # short fade to silence; mute(False) brings it back
  player.stop()                                     # short fade out, then the device is closed

Sounds
  brown_noise, pink_noise, white_noise   generated here with numpy: random phases shaped in the frequency domain and
                                         turned back with an inverse FFT. An inverse FFT is exactly periodic, so the
                                         60 s buffer loops with no seam and no click. Left and right are independent
                                         (wider, more natural). 20 Hz - 16 kHz.
  rain.wav, or any path to a .wav        PCM WAV via the standard library; mixed to stereo, resampled, and the loop
                                         point is crossfaded over 50 ms so it does not click. Bare names are looked
                                         up in sounds/.

Only this app's own stream is turned up or down; the system volume is never touched. Volume is capped at max_volume.
Every sound is peak-normalised, so a volume means the same thing for every source.

The Mixer does all the sample work and knows nothing about audio devices, so it is tested headless
(tests/test_soundscape.py); SoundPlayer just feeds it to a sounddevice OutputStream callback.
"""
import atexit
import math
import os
import threading
import time
import wave

import numpy as np

from xm20.paths import SOUNDS_DIR

SR = 44100
CHANNELS = 2
LOOP_S = 60.0
NOISES = ("brown_noise", "pink_noise", "white_noise")


# ------------------------------------------------------------------------------------------------ sources
def colored_noise(kind, seconds=LOOP_S, sr=SR, seed=0, channels=CHANNELS):
    """Seamlessly looping noise, shape (n, channels), float32, peak 1."""
    n = int(seconds * sr)
    f = np.fft.rfftfreq(n, 1.0 / sr)
    band = (f >= 20) & (f <= 16000)
    shape = np.zeros_like(f)
    if kind == "brown_noise":
        shape[band] = 1.0 / f[band]                 # power ~ 1/f^2
    elif kind == "pink_noise":
        shape[band] = 1.0 / np.sqrt(f[band])        # power ~ 1/f
    elif kind == "white_noise":
        shape[band] = 1.0
    else:
        raise ValueError(f"unknown noise {kind!r}")
    rng = np.random.default_rng(seed)
    out = np.empty((n, channels), np.float32)
    for c in range(channels):
        spec = (rng.standard_normal(f.size) + 1j * rng.standard_normal(f.size)) * shape
        out[:, c] = np.fft.irfft(spec, n)
    out /= np.max(np.abs(out))
    return out


def read_wav(path):
    """PCM WAV -> (float32 array (n, channels) in [-1, 1], sample rate)."""
    with wave.open(path, "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        x = ((b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)) << 8 >> 8).astype(np.float32) / 8388608
    elif width == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    else:
        raise ValueError(f"{path}: unsupported sample width {width}")
    return x.reshape(-1, ch), sr


def seamless(x, sr, overlap_s=0.05):
    """Crossfade the end of a clip into its start so it loops without a click."""
    k = min(int(overlap_s * sr), len(x) // 4)
    if k < 2:
        return x
    p = np.linspace(0, 1, k, dtype=np.float32)[:, None]
    y = x[:-k].copy()
    y[:k] = x[-k:] * np.cos(p * math.pi / 2) + x[:k] * np.sin(p * math.pi / 2)
    return y


def wav_source(path, sr=SR, channels=CHANNELS):
    x, rate = read_wav(path)
    if x.shape[1] == 1:
        x = np.repeat(x, channels, axis=1)
    elif x.shape[1] > channels:
        x = x[:, :channels]
    if rate != sr:
        n = int(round(len(x) * sr / rate))
        src, dst = np.arange(len(x)), np.linspace(0, len(x) - 1, n)
        x = np.stack([np.interp(dst, src, x[:, c]) for c in range(x.shape[1])], axis=1).astype(np.float32)
    x = seamless(x, sr)
    peak = float(np.max(np.abs(x))) or 1.0
    return (x / peak).astype(np.float32)


def resolve(name):
    """Where a sound name points: 'noise' for the built-in noises, else the WAV path (sounds/ for bare names)."""
    if name in NOISES:
        return "noise"
    path = name if os.path.isabs(name) or os.path.dirname(name) else os.path.join(SOUNDS_DIR, name)
    if not os.path.splitext(path)[1]:
        path += ".wav"
    return path


def load_source(name, sr=SR):
    where = resolve(name)
    if where == "noise":
        return colored_noise(name, sr=sr, seed=NOISES.index(name))
    if not os.path.exists(where):
        raise FileNotFoundError(f"sound {name!r}: no file at {where}")
    return wav_source(where, sr)


def label(name):
    """Short name for logs: rain.wav for sounds/rain.wav."""
    return name if name in NOISES else os.path.basename(resolve(name))


# ------------------------------------------------------------------------------------------------ mixing
class Ramp:
    """Gain going from g0 to g1 over `length` frames from frame `start`, equal-power:
    gain = sqrt((g0 cos(p pi/2))^2 + (g1 sin(p pi/2))^2). From 0 it is a sine fade-in, to 0 a cosine fade-out, so
    two sounds crossfading keep the total power constant; between two levels it is a smooth monotonic ramp."""

    def __init__(self, g0, g1, start, length):
        self.g0, self.g1, self.start, self.length = float(g0), float(g1), start, max(0, int(length))

    def at(self, frames):
        frames = np.asarray(frames, np.float64)
        if self.length == 0:                        # no fade: already there
            p = np.ones_like(frames)
        else:
            p = np.clip((frames - self.start) / self.length, 0.0, 1.0)
        a, b = self.g0 * np.cos(p * math.pi / 2), self.g1 * np.sin(p * math.pi / 2)
        return np.where(p >= 1.0, self.g1, np.sqrt(a * a + b * b))     # land exactly: muted is really 0

    def now(self, frame):
        return float(self.at(frame))

    def done(self, frame):
        return frame >= self.start + self.length


class Voice:
    def __init__(self, name, buf, ramp):
        self.name, self.buf, self.ramp, self.pos = name, buf, ramp, 0


class Mixer:
    """Thread-safe: play()/mute() come from the main thread, render() from the audio callback."""

    def __init__(self, sr=SR, max_volume=0.5, channels=CHANNELS, loader=load_source):
        self.sr, self.max_volume, self.channels, self.loader = sr, max_volume, channels, loader
        self.cache = {}
        self.voices = []
        self.frame = 0
        self.master = Ramp(1, 1, 0, 1)
        self.muted = False
        self.current = None                 # (name, volume) the mixer is heading to
        self.lock = threading.Lock()

    def preload(self, name):
        if name not in self.cache:
            self.cache[name] = self.loader(name, self.sr)
        return self.cache[name]

    def play(self, name, volume, fade_s):
        """Make `name` the only sound, at `volume` (capped), reached `fade_s` from now. Anything else fades out
        over the same time; a fade already under way continues from wherever it is, so nothing jumps."""
        volume = max(0.0, min(float(volume), self.max_volume))
        buf = self.preload(name)            # outside the lock: generating noise takes a moment
        n = int(fade_s * self.sr)
        with self.lock:
            f = self.frame
            target = next((v for v in self.voices if v.name == name), None)
            for v in self.voices:
                v.ramp = Ramp(v.ramp.now(f), volume if v is target else 0.0, f, n)
            if target is None:
                self.voices.append(Voice(name, buf, Ramp(0.0, volume, f, n)))
            self.current = (name, volume)

    def mute(self, on, fade_s=0.5):
        with self.lock:
            self.muted = bool(on)
            self.master = Ramp(self.master.now(self.frame), 0.0 if on else 1.0, self.frame, fade_s * self.sr)

    def fade_out(self, fade_s):
        with self.lock:
            self.master = Ramp(self.master.now(self.frame), 0.0, self.frame, fade_s * self.sr)

    def render(self, n):
        """Next n frames, shape (n, channels), float32."""
        out = np.zeros((n, self.channels), np.float32)
        with self.lock:
            frames = self.frame + np.arange(n)
            for v in self.voices:
                idx = (v.pos + np.arange(n)) % len(v.buf)
                out += v.buf[idx] * v.ramp.at(frames)[:, None].astype(np.float32)
                v.pos = (v.pos + n) % len(v.buf)
            out *= self.master.at(frames)[:, None].astype(np.float32)
            self.frame += n
            self.voices = [v for v in self.voices if not (v.ramp.done(self.frame) and v.ramp.g1 == 0.0)]
        np.clip(out, -1.0, 1.0, out=out)
        return out

    def level(self):
        """Gain each sound is at right now: {name: gain}."""
        with self.lock:
            return {v.name: v.ramp.now(self.frame) * self.master.now(self.frame) for v in self.voices}


class SoundPlayer:
    """Mixer -> default output device. start() raises if there is no sounddevice or no device; callers can then
    fall back to a dry run."""

    def __init__(self, max_volume=0.5, sr=SR):
        self.mixer = Mixer(sr=sr, max_volume=max_volume)
        self.stream = None
        self.underruns = 0

    def start(self):
        import sounddevice as sd
        self.stream = sd.OutputStream(samplerate=self.mixer.sr, channels=CHANNELS, dtype="float32",
                                      latency="high", callback=self._callback)
        self.stream.start()
        atexit.register(self.stop, 0.0)
        return self

    def _callback(self, outdata, frames, _time, status):
        if status.output_underflow:
            self.underruns += 1
        outdata[:] = self.mixer.render(frames)

    def device(self):
        try:
            import sounddevice as sd
            return sd.query_devices(kind="output")["name"]
        except Exception:
            return "?"

    def preload(self, name):
        self.mixer.preload(name)

    def play(self, name, volume, fade_s):
        self.mixer.play(name, volume, fade_s)

    def mute(self, on, fade_s=0.5):
        self.mixer.mute(on, fade_s)

    def stop(self, fade_s=0.5):
        """Fade out and close the device. Safe to call more than once (it is also registered with atexit)."""
        stream, self.stream = self.stream, None
        if stream is None:
            return
        try:
            if fade_s > 0:
                self.mixer.fade_out(fade_s)
                time.sleep(fade_s + 0.15)
            stream.stop()
            stream.close()
        except Exception:
            pass
