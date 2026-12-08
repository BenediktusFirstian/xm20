"""
xm20.py flappy - Flappy Bird controlled by jaw clenches from the XM20 headband.

  python xm20.py flappy          # live from the band
  python xm20.py flappy --sim    # synthetic data (auto-clenches every few seconds)

Controls
  clench jaw  : flap            space : flap (backup)
  + / -       : sensitivity     (more = needs a harder clench)
  B           : toggle blink-to-flap as well
  R           : restart         Esc : quit
The meter at the bottom shows live clench strength; the white line is the
trigger level. Calm bonus: higher meditation widens the pipe gap a little.
"""
import queue
import random
import sys
import time

import pygame

from xm20.stream import XM20Stream
from xm20.profile import current_user
from xm20.ui import GameWindow

SIM = "--sim" in sys.argv
W, H = 480, 700
GROUND_H = 90
SKY_H = H - GROUND_H - 60          # 60 px meter strip at the very bottom
GRAVITY = 1500.0
FLAP_V = -430.0
PIPE_SPEED = 170.0
PIPE_W = 72
PIPE_SPACING = 270
BIRD_X = 120
SENSITIVITY = 0.6                  # lower = easier to trigger a flap (was 1.0); +/- in game adjusts

BG = (112, 197, 206)
GROUND = (222, 216, 149)
GROUND_DARK = (115, 191, 46)
PIPE = (96, 176, 72)
PIPE_DARK = (70, 130, 50)
BIRD = (255, 214, 0)
WHITE = (255, 255, 255)
BLACK = (30, 30, 30)
RED = (214, 48, 49)
BLUE = (9, 132, 227)


class Game:
    def __init__(self, stream):
        self.s = stream
        self.best = 0
        self.blink_too = False
        self.reset()

    def reset(self):
        self.y = SKY_H / 2
        self.vy = 0.0
        self.pipes = []
        self.score = 0
        self.state = "ready"
        self.t_dead = 0
        self.spawn_x = W + 100
        self.flash = 0.0

    def gap(self):
        med = self.s.latest.get("meditation", 50)
        return 165 + max(0, med - 50) * 0.7           # 165 .. 200 px

    def flap(self):
        if self.state == "ready":
            self.state = "play"
        if self.state == "play":
            self.vy = FLAP_V
            self.flash = 0.12
        elif self.state == "dead" and time.time() - self.t_dead > 0.8:
            self.reset()

    def update(self, dt):
        self.flash = max(0.0, self.flash - dt)
        if self.state != "play":
            return
        self.vy += GRAVITY * dt
        self.y += self.vy * dt
        for p in self.pipes:
            p["x"] -= PIPE_SPEED * dt
            if not p["passed"] and p["x"] + PIPE_W < BIRD_X:
                p["passed"] = True
                self.score += 1
                self.best = max(self.best, self.score)
        self.pipes = [p for p in self.pipes if p["x"] > -PIPE_W]
        if not self.pipes or self.pipes[-1]["x"] < W - PIPE_SPACING:
            g = self.gap()
            self.pipes.append({"x": W + 20, "gap_y": random.uniform(120, SKY_H - 120 - g), "gap": g, "passed": False})
        bird = pygame.Rect(BIRD_X - 15, int(self.y) - 11, 30, 22)
        if self.y < 0 or self.y + 11 > SKY_H:
            self.die()
        for p in self.pipes:
            top = pygame.Rect(int(p["x"]), 0, PIPE_W, int(p["gap_y"]))
            bot = pygame.Rect(int(p["x"]), int(p["gap_y"] + p["gap"]), PIPE_W, SKY_H)
            if bird.colliderect(top) or bird.colliderect(bot):
                self.die()

    def die(self):
        if self.state == "play":
            self.state = "dead"
            self.t_dead = time.time()


def draw(screen, g, fonts, stream, scroll):
    big, mid, small = fonts
    screen.fill(BG)
    # pipes
    for p in g.pipes:
        x = int(p["x"])
        top_h = int(p["gap_y"])
        bot_y = int(p["gap_y"] + p["gap"])
        pygame.draw.rect(screen, PIPE, (x, 0, PIPE_W, top_h))
        pygame.draw.rect(screen, PIPE_DARK, (x - 4, top_h - 26, PIPE_W + 8, 26))
        pygame.draw.rect(screen, PIPE, (x, bot_y, PIPE_W, SKY_H - bot_y))
        pygame.draw.rect(screen, PIPE_DARK, (x - 4, bot_y, PIPE_W + 8, 26))
    # ground
    pygame.draw.rect(screen, GROUND_DARK, (0, SKY_H, W, 14))
    pygame.draw.rect(screen, GROUND, (0, SKY_H + 14, W, GROUND_H - 14))
    for i in range(-1, W // 40 + 2):
        pygame.draw.rect(screen, (200, 190, 120), (i * 40 - int(scroll) % 40, SKY_H + 14, 20, 6))
    # bird
    angle = max(-30, min(60, g.vy / 10))
    body = pygame.Surface((34, 24), pygame.SRCALPHA)
    pygame.draw.ellipse(body, BIRD if g.flash == 0 else WHITE, (0, 0, 34, 24))
    pygame.draw.circle(body, WHITE, (24, 9), 6)
    pygame.draw.circle(body, BLACK, (26, 9), 3)
    pygame.draw.polygon(body, (255, 120, 0), [(30, 12), (40, 15), (30, 18)])
    rot = pygame.transform.rotozoom(body, -angle, 1.0)     # turned with soft edges (rotate() leaves steps)
    screen.blit(rot, rot.get_rect(center=(BIRD_X, int(g.y))))
    # score
    sc = big.render(str(g.score), True, WHITE)
    screen.blit(sc, sc.get_rect(center=(W // 2, 60)))
    if g.state == "ready":
        t = mid.render("CLENCH YOUR JAW TO START", True, WHITE)
        screen.blit(t, t.get_rect(center=(W // 2, SKY_H // 2 - 80)))
        t2 = small.render("(space also works)", True, WHITE)
        screen.blit(t2, t2.get_rect(center=(W // 2, SKY_H // 2 - 50)))
    elif g.state == "dead":
        t = mid.render("GAME OVER", True, RED)
        screen.blit(t, t.get_rect(center=(W // 2, SKY_H // 2 - 60)))
        t2 = small.render(f"score {g.score}   best {g.best}   clench to retry", True, WHITE)
        screen.blit(t2, t2.get_rect(center=(W // 2, SKY_H // 2 - 25)))
    # HUD on ground
    hud = small.render(f"best {g.best}   att {stream.latest.get('attention','-')}   "
                       f"med {stream.latest.get('meditation','-')}   gap {int(g.gap())}", True, BLACK)
    screen.blit(hud, (10, SKY_H + 28))
    hud2 = small.render(f"{getattr(stream, 'user', '')}   {stream.status}   sens {stream.sensitivity:.2f} (+/-)   "
                        f"blink-flap {'ON' if g.blink_too else 'off'} (B)", True, BLACK)
    screen.blit(hud2, (10, SKY_H + 52))
    # clench meter
    my = H - 60
    pygame.draw.rect(screen, BLACK, (0, my, W, 60))
    label = small.render("clench", True, WHITE)
    screen.blit(label, (10, my + 22))
    bar_x, bar_w = 80, W - 100
    lvl = min(stream.clench_level, 1.5) / 1.5
    color = RED if stream.clench_level >= 1.0 else (255, 180, 0) if stream.clench_level >= 0.6 else (80, 200, 120)
    pygame.draw.rect(screen, (60, 60, 60), (bar_x, my + 18, bar_w, 24))
    pygame.draw.rect(screen, color, (bar_x, my + 18, int(bar_w * lvl), 24))
    thr = bar_x + int(bar_w / 1.5)
    pygame.draw.rect(screen, WHITE, (thr - 1, my + 12, 3, 36))
    b_lvl = min(stream.blink_level, 1.5) / 1.5
    pygame.draw.rect(screen, BLUE, (bar_x, my + 46, int(bar_w * b_lvl), 6))


def main():
    pygame.init()
    win = GameWindow(pygame, W, H, "XM20 Flappy - clench to flap" + (" (simulation)" if SIM else ""))
    screen = win.surface                                # resizable; the picture itself stays W x H
    clock = pygame.time.Clock()
    fonts = (pygame.font.SysFont("arial", 56, bold=True),
             pygame.font.SysFont("arial", 26, bold=True),
             pygame.font.SysFont("arial", 16))
    stream = XM20Stream(sim=SIM, sensitivity=SENSITIVITY)
    stream.sim_clench_every = (4.0, 9.0)        # --sim: a fake clench (a flap) every few seconds
    stream.start()
    stream.user = current_user() or "no user"
    g = Game(stream)
    scroll = 0.0
    running = True
    while running:
        dt = min(clock.tick(win.fps) / 1000.0, 0.05)
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif ev.key == pygame.K_SPACE:
                    g.flap()
                elif ev.key == pygame.K_r:
                    g.reset()
                elif ev.key == pygame.K_b:
                    g.blink_too = not g.blink_too
                elif ev.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    stream.sensitivity = min(4.0, stream.sensitivity + 0.1)
                elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    stream.sensitivity = max(0.3, stream.sensitivity - 0.1)
        try:
            while True:
                kind, _, _ = stream.events.get_nowait()
                if kind == "clench" or (kind == "blink" and g.blink_too):
                    g.flap()
        except queue.Empty:
            pass
        g.update(dt)
        if g.state == "play":
            scroll += PIPE_SPEED * dt
        draw(screen, g, fonts, stream, scroll)
        win.flip()
    win.close()                           # the window goes at once: letting go of the band can take a few seconds
    stream.stop()
    pygame.quit()
    print(f"best score {g.best}, clenches seen {stream.clench_count}")


if __name__ == "__main__":
    main()
