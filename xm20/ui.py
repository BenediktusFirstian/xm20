"""xm20_ui.py - small shared bits for the apps: colours, beep, connection status line, and what keeps the
windows sharp and their moving parts smooth (sharp_windows, fine_timer, ui_scale, fit_window, GameWindow,
newest_time, SmoothDot)."""
import math
import os
import sys
import warnings
import threading
import time

# The colours of every window: the deep indigo and purple of the band's phone app (XNeuro). BG is behind
# everything, PANEL a card on it, DIM quiet text, GREY a quiet line or an idle state. What the bright colours
# mean is the same everywhere: green good, orange weak, red bad, blue simulation or information.
BG, FG, DIM, PANEL = "#17122e", "#f5f6fa", "#9a93c0", "#251d4a"
GREEN, ORANGE, RED, BLUE, PURPLE, GREY = "#05c46b", "#ffa801", "#ff3f34", "#0fbcf9", "#c084fc", "#4d4480"
ACCENT, RAISED, GRID = "#6d4fe0", "#453a80", "#342b5f"     # the main button; a pressed or chosen one; chart lines
FONT = "Segoe UI"
LEVEL_COLORS = {"deep focus": "#05c46b", "focused": "#7bed9f", "distracted": "#ffa801",
                "much distracted": "#ff3f34", "unknown": "#3a3263", "artifact": "#5d5496"}

try:
    import winsound

    def beep(freq=880, ms=180):
        """Non-blocking beep through the default sound device (the band itself, if paired as a headset)."""
        threading.Thread(target=lambda: winsound.Beep(int(freq), int(ms)), daemon=True).start()
except ImportError:  # not Windows
    def beep(freq=880, ms=180):
        print("\a", end="", flush=True)


def connection_status(stream):
    """(text, colour, connected, contact) for a one-line status label. contact is "good", "weak" or "off",
    judged from the signal itself (stream.contact), not from the band's poorSignal: on a weak contact the band
    says "off skin" although the signal, with the mains hum filtered out, is still usable."""
    connected = stream.status in ("streaming", "sim") and bool(stream.raw) and time.time() - stream.raw[-1][0] < 3
    contact, hum = stream.contact()
    if not connected:
        return f"NOT CONNECTED   {stream.status}", RED, False, contact
    if contact == "off":
        return "OFF SKIN   no usable signal", RED, True, contact
    if contact == "weak":
        return f"WEAK CONTACT   usable, hum {hum:.0f} filtered out", ORANGE, True, contact
    return "signal GOOD", GREEN, True, contact


def mmss(seconds):
    seconds = int(seconds)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


# ---------------------------------------------------------------- sharp windows, smooth shapes
def sharp_windows():
    """Windows: say that this program draws at the screen's real resolution. Without it, on a screen set to
    125% or 150%, Windows draws every window small and stretches the picture, which blurs each line and letter.
    Call it before the first window opens; calling it again does nothing. Sizes given in pixels are then real
    pixels, so a layout multiplies them by ui_scale() (fonts, given in points, need nothing)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)     # 1 = the main screen's scaling
    except (AttributeError, OSError):
        pass                                                # an old Windows: the windows stay as they were


_fine_timer = False


def fine_timer():
    """Windows: let short waits be as short as asked. By default a wait of 33 ms lasts 47 (the system clock
    ticks every 15.6 ms), which holds an animation at about 20 frames a second. Lasts until the program ends."""
    global _fine_timer
    if sys.platform != "win32" or _fine_timer:
        return
    try:
        import atexit
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
        atexit.register(ctypes.windll.winmm.timeEndPeriod, 1)
        _fine_timer = True
    except (AttributeError, OSError):
        pass


def ui_scale(widget=None):
    """How many real pixels one layout pixel is worth on this screen: 1.25 at 125% scaling, never under 1.
    widget: any Tk widget; without one the answer comes from Windows itself (the pygame apps)."""
    try:
        if widget is not None:
            return max(1.0, widget.winfo_fpixels("1i") / 96.0)
        import ctypes
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96.0)
    except Exception:  # noqa: BLE001 - not Windows, or a Tk without a screen
        return 1.0


def fit_window(win, w, h, min_w=None, min_h=None):
    """Size a Tk window whose layout was drawn for w x h pixels: scaled to the screen's setting, never larger
    than the screen, centred. min_w, min_h: the smallest it may be dragged to. Returns the scale (ui_scale)."""
    k = ui_scale(win)
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    w, h = min(int(w * k), int(sw * 0.96)), min(int(h * k), int(sh * 0.88))     # room for the title and task bars
    win.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - int(20 * k))}")
    if min_w and min_h:
        win.minsize(min(int(min_w * k), w), min(int(min_h * k), h))
    return k


class GameWindow:
    """The window of a pygame app whose picture is w x h pixels.

      win = GameWindow(pygame, W, H, "title")     # after pygame.init()
      win.surface                                 # draw on this: it stays W x H whatever the window does
      win.flip()                                  # show it
      clock.tick(win.fps)                         # the rate to hold the loop to
      win.close()

    The window can be dragged to any size or maximised: the graphics card stretches the picture to fit, smoothly,
    keeping its shape (pygame's own SCALED mode only grows in whole steps, 1x, 2x, with black around it). It
    opens larger on a screen scaled to 125% or 150%, as it looked before. Where this way of drawing is missing
    (an old pygame, no graphics driver) it is the plain fixed window.

    The loop keeps its own beat of 60 frames a second. Waiting for the screen instead (VSYNC = True) is the
    usual way to even motion out, but measured here (2026-12-07, with the screen locked) it made it worse for a
    window the drone's size: frames 17 and 26 ms apart, against a steady 16.5 without. Worth trying again on
    the live screen; fps then follows by itself."""
    VSYNC = False

    def __init__(self, pygame, w, h, caption=""):
        sharp_windows()
        self.pygame, self.renderer, self.fps = pygame, None, 60
        os.environ.setdefault("SDL_RENDER_SCALE_QUALITY", "linear")     # stretched smoothly, not in blocks
        try:
            from pygame._sdl2 import video
            dw, dh = pygame.display.get_desktop_sizes()[0]
            k = max(1.0, min(ui_scale(), dw * 0.96 / w, dh * 0.88 / h))
            self.window = video.Window(caption, size=(int(w * k), int(h * k)), resizable=True)
            self.renderer = video.Renderer(self.window, accelerated=1, vsync=self.VSYNC)
            self.renderer.logical_size = (w, h)
            self.texture = video.Texture(self.renderer, (w, h), streaming=True)
            self.surface = pygame.Surface((w, h))
            self.fps = 0 if self.VSYNC else 60                          # 0: flip() does the waiting
            try:
                self.window.minimum_size = (w // 2, h // 2)
            except Exception:  # noqa: BLE001 - not in every version; only a nicety
                pass
        except Exception:  # noqa: BLE001
            if getattr(self, "window", None) is not None:
                self.window.destroy()
            self.renderer = None
            self.surface = pygame.display.set_mode((w, h))
            pygame.display.set_caption(caption)

    def flip(self):
        if self.renderer is None:
            return self.pygame.display.flip()
        self.texture.update(self.surface)
        self.renderer.clear()
        self.texture.draw()
        self.renderer.present()

    def set_caption(self, text):
        if self.renderer is None:
            self.pygame.display.set_caption(text)
        else:
            self.window.title = text

    def close(self):
        """Take the window off the screen now (the program may still need a few seconds to let go of the band)."""
        if self.renderer is None:
            self.pygame.display.quit()
        else:
            self.window.destroy()


def newest_time(ts, fs=256, clock_s=2.0):
    """When the newest of these samples was taken, on the band's own even clock. ts: arrival times, rising.

    Bluetooth hands the samples over in bursts, each a little late by a different amount, so the arrival time
    of the newest sample jumps about, and a line drawn against it jerks. Every sample k places before the newest
    says "the newest was taken at my arrival + k / fs"; the earliest of those answers comes from the burst that
    was held up least, and it moves on by exactly 1 / fs a sample. It is read from the last clock_s seconds; a
    break in the stream (over half a second) starts the count again."""
    import numpy as np
    tail = np.asarray(ts[-int(clock_s * fs):], dtype=float)
    gaps = np.flatnonzero(np.diff(tail) > 0.5)
    if len(gaps):
        tail = tail[gaps[-1] + 1:]
    return float((tail + np.arange(len(tail))[::-1] / fs).min())


def _rgb(colour):
    return [int(colour[i:i + 2], 16) for i in (1, 3, 5)]


class SmoothDot:
    """A filled circle on a Tk canvas with soft edges, at any radius, also between two whole pixels. Tk's own
    oval has hard, stepped edges and only whole-pixel sizes, so a circle that grows slowly visibly jumps; this
    one is a small picture worked out again for each radius (about 2 ms), and it grows evenly.

      dot = SmoothDot(canvas, cx, cy, r_max)      # r_max: the largest radius it will be asked for
      dot.draw(r, "#0fbcf9")                      # r of 0 or less hides it
    Other canvas items can lie over it (it is one image item, dot.item)."""

    def __init__(self, canvas, cx, cy, r_max, bg=BG):
        import numpy as np
        from PIL import Image, ImageTk
        self.np, self.Image = np, Image
        n = int(math.ceil(r_max)) * 2 + 4
        y, x = np.mgrid[0:n, 0:n]
        self.dist = np.hypot(x - (n - 1) / 2, y - (n - 1) / 2)
        self.bg = np.array(_rgb(bg), float)
        self.photo = ImageTk.PhotoImage(Image.new("RGB", (n, n), bg))
        self.canvas = canvas
        self.item = canvas.create_image(int(cx), int(cy), image=self.photo)
        self.shown = None

    def draw(self, r, colour):
        key = (round(max(float(r), 0.0), 2), colour)
        if key == self.shown:
            return
        if not key[0] or not (self.shown and self.shown[0]):
            self.canvas.itemconfigure(self.item, state="normal" if key[0] else "hidden")
        self.shown = key
        if not key[0]:
            return
        np = self.np
        cover = np.clip(key[0] - self.dist + 0.5, 0.0, 1.0)[..., None]       # how much of each pixel the dot covers
        img = self.bg + (np.array(_rgb(colour), float) - self.bg) * cover
        self.photo.paste(self.Image.fromarray(img.astype(np.uint8)))
