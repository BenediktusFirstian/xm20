"""
xm20.py drone - watch your focus as a drone's height.  More focus = higher.

  python xm20.py drone               # asks whose data to use first (last user pre-filled)
  python xm20.py drone --user alice  # skip the name screen
  python xm20.py drone --sim         # synthetic EEG: hold SPACE to make the fake brain "focus"
  python xm20.py drone --model singlem     # start on another model: svm (default), nocal, singlem or brainflow

What you see
  A viewer, not a game: the drone flies on by itself and its height follows the person's smoothed focus
  probability (the same number the focus app shows), from their own data: their focus model if it is usable,
  otherwise the shared 'user' model, or the band's attention score.
  The name screen shows which. The coloured trail behind the drone is the last minute of focus, with a mark
  every 15 s. The left scale names the four focus levels; the top bar shows the current level, how long it has
  held, and the share of time in each level since the session started.
  The estimate updates once a second and is smoothed, so the drone answers in two to four seconds.

Which model flies it (M, or Up / Down on the name screen)
  your focus model   the default, as above
  no calibration     a fixed formula against this session's own average (xm20/rawfocus.py); silent for 30 s
  SingLEM            a model trained on other people's EEG, plus a classifier fitted on your own sessions
  BrainFlow          BrainFlow's ready-made mindfulness score, as shipped
  The last two need  python tools.py pretrained-setup  once (xm20/pretrained.py); on Ben's sessions they read
  focus worse than the focus model (SingLEM 65%, BrainFlow's score no better than a coin, focus model 70%).
  Changing the model starts a fresh view: the trail and the time shares belong to one model.
  Seconds with a clench or poor contact hold the last estimate. The view stops while the band is
  disconnected or still waiting for its first estimate.

Controls
  U  change person      M  next model      K  keyboard demo (Up / Down fly, no band)      P  pause      Esc  quit
  Space  --sim only: hold to "focus"
Name screen: type a name, Tab cycles through known users, Up / Down pick the model, Enter confirms
(empty = the shared 'user').
"""
import math
import random
import sys
import threading
import time

import pygame

from xm20.stream import XM20Stream
from xm20.profile import current_user, set_current, SHARED, is_shared
from xm20.focus_model import (FocusClassifier, extract_row, LEVELS, level_index, slug,
                              known_users, user_summary, SOURCE_LABELS)
from xm20.rawfocus import RawFocus, WARMUP_S
from xm20 import pretrained
from xm20.ui import LEVEL_COLORS, connection_status, GameWindow


def arg(flag, default=None):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1 and not sys.argv[sys.argv.index(flag) + 1].startswith("--"):
        return sys.argv[sys.argv.index(flag) + 1]
    return default


SIM = "--sim" in sys.argv
ARG_USER = arg("--user")           # given: skip the name screen
MODELS = ("svm", "nocal", "singlem", "brainflow")
MODEL_NAMES = {"svm": "your focus model", "nocal": "no calibration", "singlem": "SingLEM", "brainflow": "BrainFlow"}
ARG_MODEL = arg("--model", "svm")
if ARG_MODEL not in MODELS:
    sys.exit(f"--model must be one of: {', '.join(MODELS)}")
NAME_MAX = 24

W, H = 1000, 640
PANEL_W = 180                      # focus scale on the left
HUD_H = 58
DRONE_X = 780                      # the drone flies near the right edge so the trail behind it can show a minute
GROUND_Y = H - 56
ALT_TOP, ALT_BOT = HUD_H + 40, GROUND_Y - 26
SPEED = 120.0                      # px/s the scenery scrolls (parallax, for the feeling of flight)
TRAIL_S = 60.0                     # seconds of focus history drawn behind the drone
TRAIL_PX = (DRONE_X - PANEL_W - 20) / TRAIL_S      # px per second of history
TRAIL_DT = 0.1                     # trail sample spacing
MARK_S = 15                        # a time mark every 15 s along the trail
TRAIL_W = 4                        # the trail's thickness
SPRING_K, SPRING_D = 7.0, 4.6      # drone eases toward the focus value: ~1 s to settle, no overshoot to speak of
KB_RATE = 0.55                     # keyboard mode: altitude units per second

LEVEL_NAMES = [n for n, _ in LEVELS]
# The model was trained with the eyes open on a mental task. Closed eyes raise alpha, which it reads as relaxing.
HOW_TO = "Keep your eyes open and on the drone."
NAME_NOTES = {
    "svm": "the person's own focus model, else the shared one, else the band's attention score",
    "nocal": "a fixed formula against this session's own average; no model, silent for the first 30 s",
    "singlem": "trained on other people's EEG, then fitted to this person's collect sessions",
    "brainflow": "BrainFlow's ready-made score, as shipped; no better than a coin on Ben's sessions",
}
ZONE = [pygame.Color(LEVEL_COLORS[n]) for n in LEVEL_NAMES]

WHITE = pygame.Color(245, 246, 250)
INK = pygame.Color(23, 18, 46)               # the windows' dark indigo (xm20/ui.py BG)
DIM = pygame.Color(128, 142, 155)
GOLD = pygame.Color(255, 211, 42)
RED = pygame.Color(255, 63, 52)


def alt_y(a):
    return ALT_BOT - a * (ALT_BOT - ALT_TOP)


def mmss(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- state
class Viewer:
    def __init__(self, stream, user, ask_name):
        self.s = stream
        self.keyboard = False
        self.kb_target = 0.0
        self.alt = self.vel = 0.0
        self.dist = 0.0               # scenery scroll
        self.vt = 0.0                 # view time: only runs while the view is live
        self.trail = []               # (view time, altitude)
        self.last_row_t = 0.0
        self.artifact = False
        self.paused = False
        self.connected = False
        self.hold = False
        self.model_key = self.name_model = ARG_MODEL    # name_model: the pick on the name screen, loaded on Enter
        self.link = None              # the SingLEM / BrainFlow process: started when one of them is first chosen
        self.users = []               # the saved names, read when the name screen opens (not on every frame)
        self.busy = False             # a step of the models is running on its own thread (classify)
        self.lock = threading.RLock()     # ... and holds this, as does a change of person or model
        self.set_user(user)
        self.state = "view"
        if ask_name:
            self.ask_name()

    # ------------------------------------------------------------ person
    def set_user(self, name):
        """Load this person's data (see focus_model.pick_source) and start a fresh view."""
        with self.lock:
            self.user = slug(name)
            if self.link is not None:                   # SingLEM's classifier belongs to one person
                self.link.close()
                self.link = None
            self.models = {"svm": FocusClassifier(self.user), "nocal": RawFocus()}
            self.set_model(self.model_key)

    def set_model(self, key):
        """Fly on this model from now on, with a fresh trail and fresh time shares."""
        with self.lock:
            self.model_key = key
            if key in pretrained.KEYS and self.link is None:
                link = pretrained.LiveModels(self.user)
                for k in pretrained.KEYS:
                    self.models[k] = pretrained.ModelFocus(link, k)
                self.link = link
            self.fresh_view()

    def next_model(self, step=1):
        self.set_model(MODELS[(MODELS.index(self.model_key) + step) % len(MODELS)])

    @property
    def clf(self):
        return self.models[self.model_key]

    def model_label(self):
        """What the reading comes from, short enough for the left panel."""
        if self.model_key == "svm":
            return SOURCE_LABELS[self.clf.source]
        return MODEL_NAMES[self.model_key] + (" score" if self.model_key == "brainflow" else "")

    def model_line(self):
        """One line on the chosen model, for the name screen and the terminal."""
        if self.model_key == "nocal":
            return "a fixed formula against this session's own average; no model"
        return self.clf.describe()[0] if self.model_key in pretrained.KEYS else ""

    def wait_text(self):
        """What the view is waiting for when the model has no estimate yet."""
        if self.model_key == "nocal" and self.clf.warming:
            return f"no calibration: learning your average, {max(WARMUP_S - self.clf.stats.seen, 0)} s to go"
        if self.model_key in pretrained.KEYS:
            return self.clf.waiting or "reading your signal..."
        return "reading your signal..."

    def fresh_view(self):
        self.last_row_t = 0.0
        self.artifact = False
        self.trail = []
        self.vt = 0.0
        self.zone_t = [0.0] * len(LEVEL_NAMES)
        self.level, self.level_t0 = None, 0.0

    def ask_name(self):
        self.state = "name"
        self.name_model = self.model_key
        self.name_buf = "" if is_shared(self.user) else self.user
        self.name_info = user_summary(self.name_buf)
        self.name_pick = -1
        self.users = known_users()

    def name_key(self, ev):
        """Keys on the name screen. Returns True once a name is confirmed."""
        if ev.key in (pygame.K_UP, pygame.K_DOWN):
            step = 1 if ev.key == pygame.K_DOWN else -1
            self.name_model = MODELS[(MODELS.index(self.name_model) + step) % len(MODELS)]
            return False
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.model_key = self.name_model
            self.set_user(self.name_buf.strip() or SHARED)      # no name: the shared "user"
            if not is_shared(self.user):
                set_current(self.user)                 # the other apps pre-fill this name next time
            self.state = "view"
            return True
        if ev.key == pygame.K_BACKSPACE:
            self.name_buf = self.name_buf[:-1]
        elif ev.key == pygame.K_TAB:
            users = self.users
            if users:
                self.name_pick = (self.name_pick + 1) % len(users)
                self.name_buf = users[self.name_pick]
        elif ev.unicode and ev.unicode.isprintable() and len(self.name_buf) < NAME_MAX:
            self.name_buf += ev.unicode
        self.name_info = user_summary(self.name_buf)
        return False

    @property
    def control(self):
        return "keyboard" if self.keyboard else self.clf.source

    @property
    def target(self):
        if self.keyboard:
            return self.kb_target
        return self.clf.p if self.clf.p is not None else 0.0     # sit on the pad until the first estimate

    @property
    def waiting(self):
        if self.keyboard:
            return False
        stale = self.model_key in pretrained.KEYS and bool(self.clf.waiting)     # its process stopped answering
        return not self.connected or self.clf.p is None or stale

    def shown_level(self):
        """Index of the level to show: the classifier's (with its hysteresis and dwell), or the keyboard's."""
        if self.keyboard:
            return level_index(self.kb_target)
        return LEVEL_NAMES.index(self.clf.level) if self.clf.level in LEVEL_NAMES else None

    # ------------------------------------------------------------ per frame
    def update(self, dt, now, keys):
        _, _, self.connected, _ = connection_status(self.s)
        if self.keyboard:
            if keys[pygame.K_UP]:
                self.kb_target = min(1.0, self.kb_target + KB_RATE * dt)
            if keys[pygame.K_DOWN]:
                self.kb_target = max(0.0, self.kb_target - KB_RATE * dt)
        elif self.connected and now - self.last_row_t >= 1.0 and not self.busy:     # the models run once a second
            self.last_row_t = now
            self.busy = True
            threading.Thread(target=self.classify, args=(now,), daemon=True).start()

        # drone: damped spring toward the focus value
        acc = SPRING_K * (self.target - self.alt) - SPRING_D * self.vel
        self.vel += acc * dt
        self.alt += self.vel * dt
        if self.alt < 0 or self.alt > 1:
            self.alt = min(1.0, max(0.0, self.alt))
            self.vel = 0.0

        self.hold = self.state == "name" or self.paused or self.waiting
        if self.hold:
            return
        self.vt += dt
        self.dist += SPEED * dt
        if not self.trail or self.vt - self.trail[-1][0] >= TRAIL_DT:
            self.trail.append((self.vt, self.alt))
            while self.trail and self.vt - self.trail[0][0] > TRAIL_S + 1:
                self.trail.pop(0)
        lvl = self.shown_level()
        if lvl is not None:
            self.zone_t[lvl] += dt
            if lvl != self.level:
                self.level, self.level_t0 = lvl, self.vt

    def classify(self, now):
        """One step of every model. On its own thread: it takes 10 to 30 ms, which on the drawing thread was a
        frame dropped every second. The drawing only reads what this leaves behind (clf.p, clf.level, artifact)."""
        try:
            with self.lock:
                row = extract_row(self.s, now)
                if row:
                    self.artifact = bool(row["artifact"])
                    self.models["svm"].update(row)      # every model keeps running, so a switch is instant
                    self.models["nocal"].update(row)
                    if self.link is not None:
                        self.link.submit(self.s, now, self.artifact)
                        for k in pretrained.KEYS:
                            self.models[k].poll()
        finally:
            self.busy = False

    def summary(self):
        tot = sum(self.zone_t)
        if tot <= 0:
            return ""
        return "   ".join(f"{n} {self.zone_t[i] / tot * 100:.0f}%" for i, n in enumerate(LEVEL_NAMES))


# ---------------------------------------------------------------- drawing
class Art:
    """Pre-rendered backdrop pieces and fonts."""

    def __init__(self):
        f = lambda size, bold=False: pygame.font.SysFont("segoeui,arial", size, bold=bold)
        self.f_huge, self.f_big, self.f_mid = f(54, True), f(30, True), f(19, True)
        self.f_txt, self.f_small = f(16), f(13, True)
        self.sky = pygame.Surface((W, H))
        top, bot = pygame.Color(38, 70, 120), pygame.Color(150, 205, 230)
        for y in range(H):
            self.sky.fill(top.lerp(bot, min(1.0, y / GROUND_Y)), (0, y, W, 1))
        self.far = self._ridge(1400, 190, (98, 128, 165), seed=3)
        self.near = self._ridge(1100, 130, (70, 104, 120), seed=8)
        rnd = random.Random(5)
        self.clouds = [(rnd.uniform(0, 2000), rnd.uniform(ALT_TOP, ALT_TOP + 220), rnd.uniform(0.6, 1.3)) for _ in range(7)]

    @staticmethod
    def _ridge(span, height, colour, seed):
        rnd = random.Random(seed)
        waves = [(k, rnd.uniform(0.3, 1.0), rnd.uniform(0, 6.3)) for k in (2, 3, 5, 9, 14)]
        # drawn at twice the size and reduced, so the skyline has soft edges; the empty part carries the ridge's
        # own colour (fully see-through), or the reduction would mix black into the edge
        surf = pygame.Surface((span * 2, height * 2), pygame.SRCALPHA)
        surf.fill((*colour, 0))
        pts = [(0, height * 2)]
        for x in range(0, span + 1, 6):
            h = sum(a * math.sin(2 * math.pi * k * x / span + ph) for k, a, ph in waves)
            pts.append((x * 2, height * 2 * (0.45 - 0.13 * h)))
        pts.append((span * 2, height * 2))
        pygame.draw.polygon(surf, colour, pts)
        return pygame.transform.smoothscale(surf, (span, height))

    def text(self, surf, s, font, colour, center=None, topleft=None, midright=None, midleft=None):
        img = font.render(s, True, colour)
        rect = img.get_rect(**{k: v for k, v in (("center", center), ("topleft", topleft),
                                                   ("midright", midright), ("midleft", midleft)) if v is not None})
        surf.blit(img, rect)
        return rect


def blit_tiled(screen, img, offset, y):
    span = img.get_width()
    x = -(offset % span)
    while x < W:
        screen.blit(img, (x, y))
        x += span


def draw_backdrop(screen, art, g):
    screen.blit(art.sky, (0, 0))
    for wx, y, sc in art.clouds:
        x = (wx - g.dist * 0.08) % 2000 - 300
        for dx, dy, r in ((0, 0, 26), (26, -10, 32), (56, 0, 24), (28, 8, 26)):
            pygame.draw.circle(screen, (232, 240, 247), (int(x + dx * sc), int(y + dy * sc)), int(r * sc))
    blit_tiled(screen, art.far, g.dist * 0.15, GROUND_Y - art.far.get_height())
    blit_tiled(screen, art.near, g.dist * 0.35, GROUND_Y - art.near.get_height())
    # ground with a scrolling stripe, and the launch pad that slides away once the drone is moving
    pygame.draw.rect(screen, (63, 94, 64), (0, GROUND_Y, W, H - GROUND_Y))
    pygame.draw.rect(screen, (88, 130, 84), (0, GROUND_Y, W, 6))
    for i in range(-1, W // 48 + 2):
        x = i * 48 - int(g.dist) % 48
        pygame.draw.rect(screen, (76, 112, 74), (x, GROUND_Y + 18, 24, 5))
    pad_x = DRONE_X - g.dist % 4000
    if -120 < pad_x < W + 120:
        pygame.draw.rect(screen, (60, 64, 70), (pad_x - 60, GROUND_Y - 4, 120, 10), border_radius=3)
        pygame.draw.rect(screen, GOLD, (pad_x - 48, GROUND_Y - 3, 96, 3))
    # level boundaries across the sky
    guide = pygame.Surface((W - PANEL_W, 1), pygame.SRCALPHA)
    for x in range(0, W - PANEL_W, 14):
        guide.fill((255, 255, 255, 70), (x, 0, 7, 1))
    for _, thr in LEVELS[1:]:
        screen.blit(guide, (PANEL_W, int(alt_y(thr))))


def draw_trail(screen, art, g):
    """The last minute of focus behind the drone, coloured by level, with a mark every MARK_S seconds."""
    mark = pygame.Surface((1, ALT_BOT - ALT_TOP), pygame.SRCALPHA)
    mark.fill((255, 255, 255, 45))
    for k in range(1, int(TRAIL_S // MARK_S) + 1):
        x = int(DRONE_X - k * MARK_S * TRAIL_PX)
        screen.blit(mark, (x, ALT_TOP))
        img = art.f_small.render(f"-{k * MARK_S}s", True, WHITE)
        pill = img.get_rect(center=(x, ALT_TOP - 14)).inflate(10, 4)
        shade = pygame.Surface(pill.size, pygame.SRCALPHA)
        shade.fill((30, 39, 46, 150))                   # readable over a passing cloud
        screen.blit(shade, pill)
        screen.blit(img, img.get_rect(center=pill.center))
    # The line is a ribbon: its two edges run TRAIL_W / 2 to either side of the path, the room between them is
    # filled, and the edges are then drawn soft. Drawn as separate thick segments (as it was) the line has
    # stepped edges and a notch at every bend, and it moves in whole pixels; the ribbon follows the exact path.
    pts = [(DRONE_X - (g.vt - t) * TRAIL_PX, alt_y(a), level_index(a)) for t, a in g.trail]
    pts = [p for p in pts if p[0] > PANEL_W - 8]
    if len(pts) < 2:
        return
    left, right = [], []
    for i, (x, y, _) in enumerate(pts):
        (xa, ya, _), (xb, yb, _) = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
        dx, dy = xb - xa, yb - ya                       # the path's direction here, from its two neighbours
        n = math.hypot(dx, dy) * 2 / TRAIL_W or 1.0
        left.append((x - dy / n, y + dx / n))
        right.append((x + dy / n, y - dx / n))
    i = 0
    while i < len(pts) - 1:                             # one piece for each stretch at the same level
        j = i + 1
        while j < len(pts) - 1 and pts[j][2] == pts[i][2]:
            j += 1
        outline = left[i:j + 1] + right[i:j + 1][::-1]
        pygame.draw.polygon(screen, ZONE[pts[i][2]], outline)
        pygame.draw.aalines(screen, ZONE[pts[i][2]], True, outline)
        i = j


def draw_drone(screen, g, now):
    y = alt_y(g.alt)
    led = ZONE[level_index(g.target)]
    # shadow on the ground, smaller and fainter the higher the drone flies
    sh_w = int(70 - 40 * g.alt)
    shadow = pygame.Surface((sh_w, 12), pygame.SRCALPHA)
    pygame.draw.ellipse(shadow, (0, 0, 0, int(110 - 70 * g.alt)), shadow.get_rect())
    screen.blit(shadow, shadow.get_rect(center=(DRONE_X, GROUND_Y + 3)))
    on_ground = g.alt < 0.01 and g.target < 0.01
    spin = 0 if on_ground and g.waiting else now * 38
    surf = pygame.Surface((130, 70), pygame.SRCALPHA)
    cx, cy = 65, 35
    body = (52, 58, 66)
    for side in (-1, 1):
        hub = (cx + side * 42, cy - 9)
        pygame.draw.line(surf, body, (cx + side * 12, cy - 2), hub, 5)
        pygame.draw.line(surf, body, (cx + side * 18, cy + 8), (cx + side * 24, cy + 18), 3)       # skid legs
        pygame.draw.circle(surf, (35, 38, 44), hub, 5)
        blade_w = max(6, int(46 * abs(math.cos(spin + side))))
        pygame.draw.ellipse(surf, (220, 225, 232, 170), (hub[0] - blade_w // 2, hub[1] - 6, blade_w, 5))
    pygame.draw.line(surf, body, (cx - 30, cy + 18), (cx + 30, cy + 18), 3)
    pygame.draw.rect(surf, body, (cx - 26, cy - 10, 52, 20), border_radius=8)
    pygame.draw.rect(surf, (82, 90, 102), (cx - 22, cy - 9, 44, 5), border_radius=3)
    pygame.draw.circle(surf, (25, 28, 32), (cx + 16, cy + 9), 6)                                    # camera
    pygame.draw.circle(surf, (90, 160, 220), (cx + 17, cy + 9), 2)
    pygame.draw.rect(surf, led, (cx - 16, cy + 1, 22, 4), border_radius=2)                         # status LED
    tilt = -7 - max(-6, min(6, g.vel * 18)) + math.sin(now * 2.1) * 1.2
    if on_ground:
        tilt = 0
    img = pygame.transform.rotozoom(surf, tilt, 1.0)       # turned with soft edges (rotate() leaves steps)
    bob = 0 if on_ground else math.sin(now * 3.0) * 2
    screen.blit(img, img.get_rect(center=(DRONE_X, int(y + bob))))
    if g.vel > 0.08:                                                    # downwash while climbing
        for i in range(3):
            phase = (now * 4 + i / 3) % 1
            for side in (-1, 1):
                x = DRONE_X + side * 40
                pygame.draw.line(screen, (255, 255, 255), (x, y + 6 + phase * 30), (x, y + 14 + phase * 30), 1)


def draw_panel(screen, art, g):
    panel = pygame.Surface((PANEL_W, H - HUD_H), pygame.SRCALPHA)
    panel.fill((30, 39, 46, 215))
    screen.blit(panel, (0, HUD_H))
    src = "" if g.state == "name" else "keyboard demo" if g.control == "keyboard" else g.model_label()
    art.text(screen, "FOCUS", art.f_mid, WHITE, topleft=(16, ALT_BOT + 8))
    art.text(screen, src, art.f_small, DIM, topleft=(16, ALT_BOT + 32))
    bounds = [0.0] + [thr for _, thr in LEVELS[1:]] + [1.0]
    for i, name in enumerate(LEVEL_NAMES):
        y0, y1 = alt_y(bounds[i + 1]), alt_y(bounds[i])
        pygame.draw.rect(screen, ZONE[i], (16, int(y0) + 1, 12, int(y1 - y0) - 2), border_radius=3)
        words = name.upper().split()
        if len(words) == 2 and art.f_small.size(name.upper())[0] > PANEL_W - 50:
            art.text(screen, words[0], art.f_small, ZONE[i], midleft=(42, int((y0 + y1) / 2) - 8))
            art.text(screen, words[1], art.f_small, ZONE[i], midleft=(42, int((y0 + y1) / 2) + 8))
        else:
            art.text(screen, name.upper(), art.f_small, ZONE[i], midleft=(42, int((y0 + y1) / 2)))
    # marker for the current focus value
    if g.keyboard or g.clf.p is not None:
        y = alt_y(g.target)
        pygame.draw.polygon(screen, WHITE, [(30, y), (37, y - 6), (37, y + 6)])
        tag = pygame.Rect(0, 0, 44, 20)
        tag.midright = (PANEL_W - 6, int(y))
        pygame.draw.rect(screen, WHITE, tag, border_radius=4)
        art.text(screen, f"{int(round(100 * g.target))}%", art.f_small, INK, center=tag.center)
    if g.artifact and not g.keyboard:
        art.text(screen, "artifact - holding", art.f_small, LEVEL_COLORS["artifact"], topleft=(16, ALT_BOT + 52))


def draw_hud(screen, art, g):
    bar = pygame.Surface((W, HUD_H), pygame.SRCALPHA)
    bar.fill((30, 39, 46, 235))
    screen.blit(bar, (0, 0))
    text, col, _, _ = connection_status(g.s)
    if g.keyboard:
        text, col = "keyboard demo (K to switch back)", "#0fbcf9"
    art.text(screen, "who?" if g.state == "name" else g.user, art.f_mid, WHITE, topleft=(16, 6))
    art.text(screen, text + ("   [simulation: hold SPACE to focus]" if SIM and not g.keyboard else ""),
             art.f_small, pygame.Color(col), topleft=(16, 33))
    if g.state == "name":
        return
    art.text(screen, mmss(g.vt), art.f_big, WHITE, center=(W // 2, 22))
    art.text(screen, "watching", art.f_small, DIM, center=(W // 2, 46))
    lvl = g.shown_level()
    if lvl is not None:
        art.text(screen, f"{LEVEL_NAMES[lvl].upper()}  {mmss(g.vt - g.level_t0)}", art.f_mid, ZONE[lvl],
                 midright=(W - 16, 19))
    art.text(screen, g.summary(), art.f_small, DIM, midright=(W - 16, 45))


def card(screen, art, lines, h, w=560):
    rect = pygame.Rect(0, 0, w, h)
    rect.center = (PANEL_W + (W - PANEL_W) // 2, (HUD_H + GROUND_Y) // 2)
    shade = pygame.Surface(rect.size, pygame.SRCALPHA)
    shade.fill((30, 39, 46, 225))
    screen.blit(shade, rect)
    pygame.draw.rect(screen, (85, 96, 108), rect, 1, border_radius=6)
    y = rect.top + 16
    for s, font, col in lines:
        if s:
            art.text(screen, s, font, col, center=(rect.centerx, y + font.get_linesize() // 2))
        y += font.get_linesize() + 4


def draw_overlay(screen, art, g):
    if g.state == "name":
        cursor = "_" if int(time.time() * 2) % 2 else " "
        lines = [
            ("WHOSE FOCUS?", art.f_big, WHITE),
            ("A name picks that person's own focus model.", art.f_txt, DIM),
            ("", art.f_small, WHITE),
            (g.name_buf + cursor, art.f_big, GOLD),
            ("", art.f_small, WHITE),
        ]
        info = g.name_info
        for text, ok in info["lines"]:
            lines.append((text, art.f_txt, ZONE[3] if ok else DIM))
        use = SOURCE_LABELS[info["source"]]
        lead = "no name: " if not g.name_buf.strip() else "new: " if info["new"] else ""
        if g.name_model == "svm":
            lines.append((f"{lead}using {use}", art.f_mid, WHITE if info["source"] != "attention" else ZONE[1]))
        else:
            lines.append((f"{lead}flying on {MODEL_NAMES[g.name_model]}", art.f_mid, WHITE))
        lines.append(("", art.f_small, WHITE))
        lines.append(("model:   " + "   ".join(f"[ {MODEL_NAMES[k]} ]" if k == g.name_model else MODEL_NAMES[k]
                                                 for k in MODELS), art.f_small, WHITE))
        lines.append((NAME_NOTES[g.name_model], art.f_small, DIM))
        users = g.users
        lines.append(("", art.f_small, WHITE))
        lines.append((("known: " + "  ".join(users[:6]) + "   (Tab)") if users else "no saved users yet", art.f_small, DIM))
        lines.append(("type a name, then ENTER  (empty = 'user', everyone's shared data)", art.f_small, DIM))
        lines.append(("Up / Down: pick the model", art.f_small, DIM))
        card(screen, art, lines, 440, 640)
        return
    if g.paused:
        banner(screen, art, "PAUSED   (P to continue)", WHITE)
    elif not g.keyboard and not g.connected:
        banner(screen, art, "band disconnected - waiting", RED)
    elif g.waiting:
        banner(screen, art, g.wait_text(), WHITE)
    if not g.keyboard:
        art.text(screen, HOW_TO, art.f_small, WHITE, midleft=(PANEL_W + 16, H - 14))
    art.text(screen, "U change person    M model    K keyboard demo    P pause    Esc quit", art.f_small, WHITE,
             midright=(W - 16, H - 14))


def banner(screen, art, s, col):
    font = art.f_mid if art.f_mid.size(s)[0] <= W - PANEL_W - 80 else art.f_small
    rect = pygame.Rect(0, 0, max(420, font.size(s)[0] + 40), 44)
    rect.center = (PANEL_W + (W - PANEL_W) // 2, HUD_H + 40)
    pygame.draw.rect(screen, INK, rect, border_radius=6)
    art.text(screen, s, font, col, center=rect.center)


def draw(screen, art, g, now):
    draw_backdrop(screen, art, g)
    draw_trail(screen, art, g)
    draw_drone(screen, g, now)
    draw_panel(screen, art, g)
    draw_hud(screen, art, g)
    draw_overlay(screen, art, g)


# ---------------------------------------------------------------- main
def main():
    pygame.init()
    caption = "XM20 focus drone" + ("  (simulation)" if SIM else "")
    win = GameWindow(pygame, W, H, caption)             # resizable; the picture itself stays W x H
    screen = win.surface
    clock = pygame.time.Clock()
    art = Art()
    stream = XM20Stream(sim=SIM).start()            # connects while the name is typed
    g = Viewer(stream, ARG_USER or current_user() or SHARED, ask_name=not ARG_USER)

    def announce():
        win.set_caption(f"{caption}  -  {g.user}  -  {MODEL_NAMES[g.model_key]}")
        print(g.model_line() or g.clf.describe()[0])

    if ARG_USER:
        announce()
    running = True
    while running:
        dt = min(clock.tick(win.fps) / 1000.0, 0.05)
        now = time.time()
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif g.state == "name":
                    if g.name_key(ev):
                        announce()
                elif ev.key == pygame.K_m:
                    g.keyboard = False
                    g.next_model()
                    announce()
                elif ev.key == pygame.K_u:
                    g.keyboard = False
                    g.paused = False
                    g.ask_name()
                elif ev.key == pygame.K_p:
                    g.paused = not g.paused
                elif ev.key == pygame.K_k:
                    g.keyboard = not g.keyboard
                    g.kb_target = g.alt
        keys = pygame.key.get_pressed()
        if SIM:
            stream.sim_state = "focus" if keys[pygame.K_SPACE] else "relax"
        g.update(dt, now, keys)
        draw(screen, art, g, now)
        win.flip()
    win.close()                           # the window goes at once: letting go of the band can take a few seconds
    stream.stop()
    if g.link is not None:
        g.link.close()
    pygame.quit()
    if g.state != "name" and g.vt > 0:
        print(f"{g.user} ({MODEL_NAMES[g.model_key]}): watched {mmss(g.vt)}   {g.summary()}")


if __name__ == "__main__":
    main()
