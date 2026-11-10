"""
xm20.py drone - fly a drone with your focus.  More focus = higher.

  python xm20.py drone               # asks for the pilot's name first (last user pre-filled)
  python xm20.py drone --user alice  # skip the name screen
  python xm20.py drone --sim         # synthetic EEG: hold SPACE to make the fake brain "focus"
  python xm20.py drone --round 180   # round length in seconds (default 120)

How it plays
  The drone's height follows the pilot's smoothed focus probability (the same number the focus app
  shows), taken from their own data: their focus model if it is usable, otherwise their eyes-open
  baseline, otherwise the band's attention score. The name screen shows which one. Rings drift in at
  different heights, each one centred on a focus level: concentrate to climb to the high rings, let go
  and breathe to sink to the low ones. Fly through as many as you can before time runs out; rings in a
  row build a multiplier. Before a round the drone already follows you, so you can warm up first.
  Seconds with a clench, blink or poor contact hold the last estimate, so keep the face still.
  The round pauses by itself while the band is disconnected.

Controls
  Enter       take off / play again          1 2 3  easy / normal / hard (between rounds)
  P           pause                          K      keyboard mode, between rounds: Up / Down fly (demo, no band)
  U           change pilot (between rounds)  Esc    quit
  Space       --sim only: hold to "focus"
Name screen: type a name, Tab cycles through known users, Enter confirms.
Scores: data/drone_scores.csv
"""
import csv
import math
import os
import random
import sys
import time
from datetime import datetime

import pygame

from xm20.stream import XM20Stream
from xm20.profile import current_user, set_current, SHARED, is_shared
from xm20.focus_model import (FocusClassifier, extract_row, LEVELS, level_index, slug,
                              known_users, user_summary, SOURCE_LABELS)
from xm20.paths import DATA_DIR
from xm20.ui import LEVEL_COLORS, connection_status, beep


def arg(flag, default=None):
    if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1 and not sys.argv[sys.argv.index(flag) + 1].startswith("--"):
        return sys.argv[sys.argv.index(flag) + 1]
    return default


SIM = "--sim" in sys.argv
ARG_USER = arg("--user")           # given: skip the name screen
NAME_MAX = 24
ROUND_S = float(arg("--round") or 120)
SCORES = os.path.join(DATA_DIR, "drone_scores.csv")

W, H = 1000, 640
PANEL_W = 180                      # focus scale on the left
HUD_H = 58
DRONE_X = 360
GROUND_Y = H - 56
ALT_TOP, ALT_BOT = HUD_H + 40, GROUND_Y - 26
SPEED = 120.0                      # px/s the world scrolls
SPRING_K, SPRING_D = 7.0, 4.6      # drone eases toward the focus value: ~1 s to settle, no overshoot to speak of
KB_RATE = 0.55                     # keyboard mode: altitude units per second

# lane heights sit in the middle of the focus levels (see LEVELS); easy only uses "relaxed" and "focused"
LANES = [0.15, 0.42, 0.67, 0.88]
DIFFS = {
    "easy": {"lanes": [0.20, 0.80], "half": 0.17, "every": 10.0},
    "normal": {"lanes": LANES, "half": 0.12, "every": 8.0},
    "hard": {"lanes": LANES, "half": 0.09, "every": 6.5},
}
DIFF_KEYS = {pygame.K_1: "easy", pygame.K_2: "normal", pygame.K_3: "hard",
             pygame.K_KP1: "easy", pygame.K_KP2: "normal", pygame.K_KP3: "hard"}
LEVEL_NAMES = [n for n, _ in LEVELS]
ZONE = [pygame.Color(LEVEL_COLORS[n]) for n in LEVEL_NAMES]

WHITE = pygame.Color(245, 246, 250)
INK = pygame.Color(30, 39, 46)
DIM = pygame.Color(128, 142, 155)
GOLD = pygame.Color(255, 211, 42)
RED = pygame.Color(255, 63, 52)


def alt_y(a):
    return ALT_BOT - a * (ALT_BOT - ALT_TOP)


def mmss(s):
    s = max(0, int(math.ceil(s)))
    return f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- scores
def best_score(user, diff):
    try:
        with open(SCORES, newline="") as fh:
            return max((int(r["score"]) for r in csv.DictReader(fh)
                        if r["user"] == user and r["difficulty"] == diff and r["control"] != "keyboard"), default=0)
    except (OSError, KeyError, ValueError):
        return 0


def save_score(row):
    os.makedirs(os.path.dirname(SCORES), exist_ok=True)
    new = not os.path.exists(SCORES)
    with open(SCORES, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


# ---------------------------------------------------------------- game state
class Ring:
    def __init__(self, wx, alt, half):
        self.wx, self.alt, self.half = wx, alt, half
        self.state = "ahead"          # ahead / hit / miss
        self.age = 0.0                # seconds since hit or miss


class Game:
    def __init__(self, stream, user, ask_name):
        self.s = stream
        self.diff = "normal"
        self.keyboard = False
        self.kb_target = 0.0
        self.alt = self.vel = 0.0
        self.dist = 0.0
        self.trail = []               # (world x, altitude)
        self.particles = []           # [x, y, vx, vy, life, colour]
        self.popups = []              # [x, y, text, colour, age]
        self.last_row_t = 0.0
        self.artifact = False
        self.paused = False
        self.connected = False
        self.hold = False
        self.set_user(user)
        if ask_name:
            self.ask_name()

    # ------------------------------------------------------------ pilot
    def set_user(self, name):
        """Load this person's data (focus model, else baseline, else attention) and their best score."""
        self.user = slug(name)
        self.clf = FocusClassifier(self.user)
        self.best = best_score(self.user, self.diff)
        self.last_row_t = 0.0
        self.artifact = False
        self.reset()

    def ask_name(self):
        self.state = "name"
        self.name_buf = "" if self.user == "user" else self.user
        self.name_info = user_summary(self.name_buf)
        self.name_pick = -1

    def name_key(self, ev):
        """Keys on the name screen. Returns True once a name is confirmed."""
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.set_user(self.name_buf.strip() or SHARED)      # no name: fly on the shared "user"
            if not is_shared(self.user):
                set_current(self.user)                 # the other apps pre-fill this name next time
            return True
        if ev.key == pygame.K_BACKSPACE:
            self.name_buf = self.name_buf[:-1]
        elif ev.key == pygame.K_TAB:
            users = known_users()
            if users:
                self.name_pick = (self.name_pick + 1) % len(users)
                self.name_buf = users[self.name_pick]
        elif ev.unicode and ev.unicode.isprintable() and len(self.name_buf) < NAME_MAX:
            self.name_buf += ev.unicode
        self.name_info = user_summary(self.name_buf)
        return False

    def reset(self):
        self.state = "ready"          # ready / play / over
        self.rings = []
        self.score = self.caught = self.missed = 0
        self.streak = self.best_streak = 0
        self.t_left = ROUND_S
        self.next_wx = 0.0
        self.last_lane = None
        self.zone_t = [0.0] * 4
        self.p_sum = self.p_t = 0.0
        self.new_best = False

    @property
    def control(self):
        if self.keyboard:
            return "keyboard"
        return self.clf.source                 # "svm" / "baseline" / "attention"

    @property
    def target(self):
        if self.keyboard:
            return self.kb_target
        return self.clf.p if self.clf.p is not None else 0.0     # sit on the pad until the first estimate

    def set_diff(self, d):
        if self.state != "play":
            self.diff = d
            self.best = best_score(self.user, d)

    def start(self):
        self.reset()
        self.state = "play"
        self.next_wx = self.dist + (W - DRONE_X) + 1.5 * SPEED    # first ring crosses in ~7 s

    # ------------------------------------------------------------ per frame
    def update(self, dt, now, keys):
        _, _, self.connected, _ = connection_status(self.s)
        if self.keyboard:
            if keys[pygame.K_UP]:
                self.kb_target = min(1.0, self.kb_target + KB_RATE * dt)
            if keys[pygame.K_DOWN]:
                self.kb_target = max(0.0, self.kb_target - KB_RATE * dt)
        elif self.connected and now - self.last_row_t >= 1.0:          # the classifier runs once a second
            self.last_row_t = now
            row = extract_row(self.s, now)
            if row:
                self.clf.update(row)
                self.artifact = bool(row["artifact"])

        no_signal = not self.keyboard and (not self.connected or self.clf.p is None)
        self.hold = self.paused or (self.state == "play" and no_signal)

        # drone: damped spring toward the focus value
        acc = SPRING_K * (self.target - self.alt) - SPRING_D * self.vel
        self.vel += acc * dt
        self.alt += self.vel * dt
        if self.alt < 0 or self.alt > 1:
            self.alt = min(1.0, max(0.0, self.alt))
            self.vel = 0.0

        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 260 * dt
            p[4] -= dt
        self.particles = [p for p in self.particles if p[4] > 0]
        for pu in self.popups:
            pu[1] -= 40 * dt
            pu[4] += dt
        self.popups = [pu for pu in self.popups if pu[4] < 1.2]
        for r in self.rings:
            if r.state != "ahead":
                r.age += dt

        if self.hold:
            return
        prev = self.dist
        self.dist += SPEED * dt
        self.trail.append((self.dist, self.alt))
        self.trail = [t for t in self.trail if self.dist - t[0] < DRONE_X - PANEL_W + 40]

        if self.state != "play":
            return
        self.t_left -= dt
        self.zone_t[level_index(self.target)] += dt
        self.p_sum += self.target * dt
        self.p_t += dt

        cfg = DIFFS[self.diff]
        # keep rings queued up to 3 s beyond the right edge, but none that would arrive after the round ends
        while self.next_wx - self.dist < (W - DRONE_X) + 3 * SPEED and (self.next_wx - self.dist) / SPEED < self.t_left:
            lanes = [l for l in cfg["lanes"] if l != self.last_lane] or cfg["lanes"]
            lane = random.choice(lanes)
            self.last_lane = lane
            self.rings.append(Ring(self.next_wx, lane, cfg["half"]))
            self.next_wx += cfg["every"] * SPEED

        for r in self.rings:
            if r.state == "ahead" and prev < r.wx <= self.dist:
                self.pass_ring(r)
        self.rings = [r for r in self.rings if r.wx - self.dist > -(DRONE_X - PANEL_W + 80)]

        if self.t_left <= 0:
            self.finish()

    def pass_ring(self, r):
        y = alt_y(r.alt)
        if abs(self.alt - r.alt) <= r.half:
            r.state = "hit"
            self.caught += 1
            self.streak += 1
            self.best_streak = max(self.best_streak, self.streak)
            mult = min(self.streak, 5)
            pts = 100 * mult
            self.score += pts
            self.popups.append([DRONE_X, y - 40, f"+{pts}" + (f"  x{mult}" if mult > 1 else ""), GOLD, 0.0])
            col = ZONE[level_index(r.alt)]
            for _ in range(26):
                a = random.uniform(0, 2 * math.pi)
                v = random.uniform(80, 260)
                self.particles.append([DRONE_X, y, math.cos(a) * v, math.sin(a) * v - 60, random.uniform(0.5, 0.9),
                                       random.choice([col, GOLD, WHITE])])
            beep(660 + 110 * min(mult, 5), 90)
        else:
            r.state = "miss"
            self.missed += 1
            self.streak = 0
            hint = "focus more" if self.alt < r.alt else "relax more"
            self.popups.append([DRONE_X, y - 40, f"missed - {hint}", RED, 0.0])
            beep(220, 160)

    def finish(self):
        self.state = "over"
        self.t_left = 0
        total = self.caught + self.missed
        if self.control != "keyboard" and self.score > self.best:
            self.best, self.new_best = self.score, True
        save_score({
            "time": datetime.now().isoformat(timespec="seconds"), "user": self.user, "difficulty": self.diff,
            "round_s": int(ROUND_S), "rings": total, "caught": self.caught, "score": self.score,
            "best_streak": self.best_streak, "mean_focus": f"{self.p_sum / max(self.p_t, 1e-6):.3f}",
            "control": self.control, "sim": int(SIM),
        })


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
        surf = pygame.Surface((span, height), pygame.SRCALPHA)
        pts = [(0, height)]
        for x in range(0, span + 1, 6):
            h = sum(a * math.sin(2 * math.pi * k * x / span + ph) for k, a, ph in waves)
            pts.append((x, height * (0.45 - 0.13 * h)))
        pts.append((span, height))
        pygame.draw.polygon(surf, colour, pts)
        return surf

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


def draw_trail(screen, g):
    pts = [(DRONE_X - (g.dist - wx), alt_y(a), a) for wx, a in g.trail]
    for (x0, y0, a0), (x1, y1, _) in zip(pts, pts[1:]):
        if x0 > PANEL_W:
            pygame.draw.line(screen, ZONE[level_index(a0)], (x0, y0), (x1, y1), 3)


def ring_geom(g, r):
    x = DRONE_X + (r.wx - g.dist)
    hpx = r.half * (ALT_BOT - ALT_TOP)
    return x, alt_y(r.alt), hpx


def ring_colour(r):
    if r.state == "hit":
        return GOLD
    if r.state == "miss":
        return pygame.Color(150, 150, 150)
    return ZONE[level_index(r.alt)]


def draw_ring_half(screen, art, g, r, front):
    x, y, hpx = ring_geom(g, r)
    if x < PANEL_W - 40 or x > W + 40:
        return
    rect = pygame.Rect(0, 0, 30, int(2 * hpx))
    rect.center = (int(x), int(y))
    col = ring_colour(r)
    if r.state == "hit":
        rect.inflate_ip(int(r.age * 50), int(r.age * 50))
    if front:
        pygame.draw.arc(screen, col, rect, -math.pi / 2, math.pi / 2, 7)
        if r.state == "ahead":
            art.text(screen, LEVEL_NAMES[level_index(r.alt)].upper(), art.f_small, WHITE, center=(int(x), int(y - hpx - 12)))
    else:
        dark = pygame.Color(col).lerp(INK, 0.35)
        pygame.draw.arc(screen, dark, rect, math.pi / 2, 3 * math.pi / 2, 7)


def draw_previews(screen, art, g):
    """Chevrons at the right edge for rings that are still off screen."""
    for r in g.rings:
        x, y, _ = ring_geom(g, r)
        if r.state == "ahead" and x > W - 6:
            col = ring_colour(r)
            pygame.draw.polygon(screen, col, [(W - 8, y), (W - 22, y - 10), (W - 22, y + 10)])
            art.text(screen, f"{(r.wx - g.dist) / SPEED:.0f}s", art.f_small, WHITE, midright=(W - 26, int(y)))


def draw_drone(screen, g, now):
    y = alt_y(g.alt)
    led = ZONE[level_index(g.target)]
    # shadow on the ground, smaller and fainter the higher the drone flies
    sh_w = int(70 - 40 * g.alt)
    shadow = pygame.Surface((sh_w, 12), pygame.SRCALPHA)
    pygame.draw.ellipse(shadow, (0, 0, 0, int(110 - 70 * g.alt)), shadow.get_rect())
    screen.blit(shadow, shadow.get_rect(center=(DRONE_X, GROUND_Y + 3)))
    on_ground = g.alt < 0.01 and g.target < 0.01
    spin = 0 if on_ground and g.state == "ready" and not g.keyboard and g.clf.p is None else now * 38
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
    img = pygame.transform.rotate(surf, tilt)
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
    src = "" if g.state == "name" else "keyboard demo" if g.control == "keyboard" else SOURCE_LABELS[g.control]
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
        text, col = "keyboard mode (K to switch back)", "#0fbcf9"
    art.text(screen, "pilot?" if g.state == "name" else g.user, art.f_mid, WHITE, topleft=(16, 6))
    art.text(screen, text + ("   [simulation: hold SPACE to focus]" if SIM and not g.keyboard else ""),
             art.f_small, pygame.Color(col), topleft=(16, 33))
    art.text(screen, mmss(g.t_left), art.f_big, GOLD if g.state == "play" and g.t_left < 10 else WHITE, center=(W // 2, 22))
    art.text(screen, g.diff, art.f_small, DIM, center=(W // 2, 46))
    art.text(screen, f"{g.score}", art.f_big, WHITE, midright=(W - 16, 20))
    if g.state != "name":                            # the previous pilot's best is meaningless here
        info = f"rings {g.caught}/{g.caught + g.missed}   streak {g.streak}   best {g.best}"
        art.text(screen, info, art.f_small, DIM, midright=(W - 16, 46))


def card(screen, art, lines, h):
    rect = pygame.Rect(0, 0, 500, h)
    rect.center = (DRONE_X + 120 + (W - DRONE_X - 120) // 2, (HUD_H + GROUND_Y) // 2)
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
    diffs = "   ".join(f"[{i}] {d.upper()}" if d == g.diff else f"{i} {d}" for i, d in enumerate(DIFFS, 1))
    if g.state == "name":
        cursor = "_" if int(time.time() * 2) % 2 else " "
        lines = [
            ("WHO IS FLYING?", art.f_big, WHITE),
            ("Your name picks your own baseline and focus model.", art.f_txt, DIM),
            ("", art.f_small, WHITE),
            (g.name_buf + cursor, art.f_big, GOLD),
            ("", art.f_small, WHITE),
        ]
        info = g.name_info
        if info:
            for text, ok in info["lines"]:
                lines.append((text, art.f_txt, ZONE[3] if ok else DIM))
            use = SOURCE_LABELS[info["source"]]
            lead = "no name: " if not g.name_buf.strip() else "new pilot: " if info["new"] else ""
            lines.append((f"{lead}flying on {use}", art.f_mid, WHITE if info["source"] != "attention" else ZONE[1]))
        else:
            lines += [("", art.f_txt, DIM)] * 3
        users = known_users()
        lines.append(("", art.f_small, WHITE))
        lines.append((("known: " + "  ".join(users[:6]) + "   (Tab)") if users else "no saved users yet", art.f_small, DIM))
        lines.append(("type your name, then ENTER  (empty = 'user', everyone's shared data)", art.f_small, DIM))
        card(screen, art, lines, 360)
    elif g.state == "ready":
        waiting = not g.keyboard and g.clf.p is None
        src = "keyboard demo" if g.keyboard else SOURCE_LABELS[g.clf.source]
        card(screen, art, [
            ("FOCUS DRONE", art.f_huge, WHITE),
            ("Concentrate to climb.  Relax to sink.", art.f_mid, GOLD),
            ("Fly through the rings at each focus level.", art.f_txt, WHITE),
            (f"{g.user} is flying on {src}", art.f_txt, DIM),
            ("", art.f_small, WHITE),
            (diffs, art.f_txt, WHITE),
            ("reading your signal..." if waiting else "press ENTER to take off", art.f_mid,
             DIM if waiting else ZONE[3]),
            ("K = keyboard demo    U = change pilot    P = pause    Esc = quit", art.f_small, DIM),
        ], 330)
    elif g.state == "over":
        tot = max(sum(g.zone_t), 1e-6)
        zones = "   ".join(f"{n} {g.zone_t[i] / tot * 100:.0f}%" for i, n in enumerate(LEVEL_NAMES))
        total = g.caught + g.missed
        card(screen, art, [
            ("NEW BEST!" if g.new_best else "ROUND OVER", art.f_big, GOLD if g.new_best else WHITE),
            (f"{g.score} points", art.f_huge, WHITE),
            (f"rings {g.caught} / {total}   ({g.caught / max(total, 1) * 100:.0f}%)    best streak {g.best_streak}",
             art.f_mid, WHITE),
            (f"average focus {g.p_sum / max(g.p_t, 1e-6) * 100:.0f}%", art.f_txt, WHITE),
            (zones, art.f_small, DIM),
            ("", art.f_small, WHITE),
            (diffs, art.f_txt, WHITE),
            ("press ENTER to fly again", art.f_mid, ZONE[3]),
        ], 330)
    if g.paused:
        banner(screen, art, "PAUSED   (P to continue)", WHITE)
    elif g.state == "play" and g.hold:
        banner(screen, art, "band disconnected - paused" if not g.connected else "reading your signal...", RED)


def banner(screen, art, s, col):
    rect = pygame.Rect(0, 0, 420, 44)
    rect.center = (DRONE_X + 120 + (W - DRONE_X - 120) // 2, HUD_H + 40)
    pygame.draw.rect(screen, INK, rect, border_radius=6)
    art.text(screen, s, art.f_mid, col, center=rect.center)


def draw(screen, art, g, now):
    draw_backdrop(screen, art, g)
    draw_trail(screen, g)
    for r in g.rings:
        draw_ring_half(screen, art, g, r, front=False)
    draw_drone(screen, g, now)
    for r in g.rings:
        draw_ring_half(screen, art, g, r, front=True)
    draw_previews(screen, art, g)
    for x, y, _, _, life, col in g.particles:
        pygame.draw.circle(screen, col, (int(x), int(y)), max(1, int(4 * life)))
    for x, y, s, col, age in g.popups:
        img = art.f_mid.render(s, True, col)
        img.set_alpha(int(255 * max(0.0, 1 - age / 1.2)))
        screen.blit(img, img.get_rect(center=(int(x), int(y))))
    draw_panel(screen, art, g)
    draw_hud(screen, art, g)
    draw_overlay(screen, art, g)


# ---------------------------------------------------------------- main
def main():
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    caption = "XM20 focus drone" + ("  (simulation)" if SIM else "")
    pygame.display.set_caption(caption)
    clock = pygame.time.Clock()
    art = Art()
    stream = XM20Stream(sim=SIM).start()            # connects while the pilot types their name
    g = Game(stream, ARG_USER or current_user() or "user", ask_name=not ARG_USER)

    def announce():
        pygame.display.set_caption(f"{caption}  -  {g.user}")
        print(g.clf.describe()[0])

    if ARG_USER:
        announce()
    running = True
    while running:
        dt = min(clock.tick(60) / 1000.0, 0.05)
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
                elif ev.key == pygame.K_u and g.state != "play":
                    g.keyboard = False
                    g.ask_name()
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and g.state != "play":
                    g.paused = False
                    g.start()
                elif ev.key == pygame.K_p and g.state == "play":
                    g.paused = not g.paused
                elif ev.key == pygame.K_k and g.state != "play":
                    g.keyboard = not g.keyboard
                    g.kb_target = g.alt
                elif ev.key in DIFF_KEYS:
                    g.set_diff(DIFF_KEYS[ev.key])
        keys = pygame.key.get_pressed()
        if SIM:
            stream.sim_state = "focus" if keys[pygame.K_SPACE] else "relax"
        g.update(dt, now, keys)
        draw(screen, art, g, now)
        pygame.display.flip()
    stream.stop()
    pygame.quit()
    if g.state == "play" and g.caught + g.missed:
        print(f"{g.user}: quit mid-round with {g.score} points, rings {g.caught}/{g.caught + g.missed}")
    if g.state != "name":
        print(f"best {g.diff} score for {g.user}: {g.best}")


if __name__ == "__main__":
    main()
