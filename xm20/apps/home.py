"""
xm20.py home - the toolkit as one desktop app: this window holds the band and starts every other app.

  python xm20app.py                   (or python xm20.py home)
  python xm20app.py --sim             start in simulation mode: no band, every app makes its own fake signal

At the top: who is using the band (a click changes the person) and the simulation switch. Then the band: whether
it is connected, how good the contact is, how many apps are reading it, and Connect, which opens the viewer (the
place where a band is connected, watched and switched). Below it the home page has three cards, one per group of
apps; a card opens that group's page, with one tile per app, and Home leads back. Start opens the app in its own
window; its tile then says how long it has been running and offers Show and Close, and its group's card on the
home page says that it is running. Under the cards the home page shows this week (a mark on every day on which
the person recorded something) and the latest focus log, nap, breathing break and calibration, read by
xm20/activity.py; whatever came from a made-up signal is left out. An app that stops with an error says so on its tile and its card, with the last
lines it printed one click away. Closing this window closes the apps it started, after asking.

Everything can be done from the keyboard: Tab moves, Enter or Space presses, Esc dismisses a message or goes back
to the home page.

This file is the window only. What it does (holding the band, starting and closing apps) is in xm20/launcher.py.
"""
import os
import signal
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

from xm20 import activity
from xm20 import launcher as core
from xm20 import paths
from xm20.profile import current_user, is_shared, set_current, slug
from xm20.ui import BG, FG, PANEL, GREEN, ORANGE, RED, BLUE, GREY, FONT, fit_window, ui_scale

TICK_MS = 500
USER_EVERY_S = 3.0              # how often the current person's name is read again
ACTIVITY_EVERY_S = 30.0         # and how often what they did this week
RADIUS = 10                     # how round a card's corners are
SECTION_INK = ("#1fae8c", "#8b5cf6", "#3b8fe8")     # the round badges of the three groups
DONE = "#1fae8c"                # a day of the week on which something was recorded
RECENT_FILL = {"focus": "#1c7f72", "nap": "#4450b4", "breathe": "#2668a8", "collect": "#7b3fb3"}
RECENT_SOFT = "#e3defa"         # the smaller words on those
SOFT = "#bbb3dc"                # running text: DIM is too faint for small letters on a tile
FAINT = "#877fae"               # a tile that cannot be started
TILE_OFF = "#1d173a"            # its background
TILE_W, GAP, MAX_COLUMNS = 270, 12, 4       # narrowest tile, space between tiles, most tiles side by side
NO_WINDOW = {("adapt", "Demo")}             # these change the room without a window, and end by themselves
VIEWER = "viewer"                           # the app Connect opens: where a band is connected, watched and switched
CARD_HOVER = "#30265e"                      # a card of the home page under the mouse
SECTIONS = {"Beside your work": "Runs quietly while you do something else.",
            "Sessions": "Sit down for a few minutes: a calibration, a nap, a breathing break.",
            "Views and games": "Watch the band's signal, or play with it."}
DOUBLE_CLICK_S = 0.4            # a button this new ignores the mouse: it is the second click of a double one
LEVELS = {"good": GREEN, "weak": ORANGE, "bad": RED, "idle": SOFT}

EXPLAIN = {"own": "This window holds the band. Every app started here reads it, and several can run at once.",
           "other": "Another XM20 hub is already sharing the band, so this window uses that one. "
                    "The apps work as usual.",
           "other-sim": "Another XM20 hub is sharing a simulated band, so everything here is a simulation too.",
           "own-waiting": "Switch the band on and put it on your forehead: it connects by itself. Connect opens the "
                          "viewer, where you can watch it happen or switch to another band (N).",
           "sim": "Every app makes its own fake signal, good for trying things out.",
           "off": "This window is not looking for the band."}


# ---------------------------------------------------------------- small helpers
def elapsed(seconds):
    s = max(0, int(seconds))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def columns_for(width, k=1.0):
    """How many tiles fit side by side in this many real pixels, at scale k."""
    return max(1, min(MAX_COLUMNS, int((width + GAP * k) // ((TILE_W + GAP) * k))))


def and_list(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def put(widget, **options):
    """configure(), but only what is different from last time: a widget that stays the same is not redrawn."""
    shown = widget.__dict__.setdefault("_shown", {})
    new = {name: value for name, value in options.items() if name not in shown or shown[name] != value}
    if new:
        widget.configure(**new)
        shown.update(new)
    return bool(new)


def focus_ring(button, k):
    """A light frame around the button that has the keyboard. Tk's own ring is not drawn on Windows, so this is a
    plain light rectangle behind the button, a little larger; its surroundings leave ring_w(k) free for it."""
    w, ring = ring_w(k), []

    def show(_e):
        if not ring:
            ring.append(tk.Frame(button.master, bg=FG))
            ring[0].place(in_=button, x=-w, y=-w, relwidth=1.0, relheight=1.0, width=2 * w, height=2 * w,
                          bordermode="outside")
            button.lift(ring[0])

    def hide(_e):
        while ring:
            ring.pop().destroy()
    button.bind("<FocusIn>", show)
    button.bind("<FocusOut>", hide)
    button.bind("<Destroy>", hide)


def ring_w(k):
    return max(2, int(2 * k))


class Btn(tk.Button):
    """A flat button with hover and pressed colours, a focus ring, and Enter as well as Space."""
    KINDS = {"main": ("#6d4fe0", "#7f63ee", "#947bf7", FG), "second": ("#372d68", "#453a80", "#544896", FG),
             "danger": ("#372d68", "#6b3035", "#8a383c", "#ff8078")}

    def __init__(self, parent, text, command, kind="second", k=1.0, **more):
        self.normal, self.hover, pressed, ink = self.KINDS[kind]
        super().__init__(parent, text=text, command=command, bg=self.normal, fg=ink, activebackground=pressed,
                         activeforeground=FG, disabledforeground=FAINT, relief="flat", overrelief="flat",
                         borderwidth=0, font=(FONT, 10, "bold" if kind == "main" else "normal"),
                         padx=int(10 * k), pady=int(2 * k), cursor="hand2", takefocus=1, highlightthickness=0, **more)
        focus_ring(self, k)
        self.bind("<Enter>", lambda e: str(self["state"]) != "disabled" and self.configure(bg=self.hover))
        self.bind("<Leave>", lambda e: str(self["state"]) != "disabled" and self.configure(bg=self.normal))
        self.bind("<Return>", lambda e: self.invoke())
        born = time.monotonic()             # Close appears where the pressed button was
        self.bind("<ButtonPress-1>", lambda e: "break" if time.monotonic() - born < DOUBLE_CLICK_S else None)

    def enable(self, on):
        if on != (str(self["state"]) != "disabled"):
            self.configure(state="normal" if on else "disabled", cursor="hand2" if on else "arrow",
                           bg=self.normal if on else self.master.cget("bg"))


def switch_pictures(master, k):
    """The simulation switch's three looks (off, on, locked), drawn large and shrunk so the edges are smooth."""
    from PIL import Image, ImageDraw, ImageTk
    w, h, big = int(38 * k), int(20 * k), 4
    out = {}
    for name, on, track, knob in (("off", False, GREY, FG), ("on", True, BLUE, FG),
                                  ("off-locked", False, PANEL, FAINT), ("on-locked", True, "#16607a", SOFT)):
        im = Image.new("RGB", (w * big, h * big), BG)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w * big - 1, h * big - 1), radius=h * big // 2, fill=track)
        m, size = int(3 * k * big), h * big - 2 * int(3 * k * big)
        x = w * big - m - size if on else m
        d.ellipse((x, m, x + size, m + size), fill=knob)
        out[name] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS), master=master)
    return out


def corner_picture(master, r, outside, inside, strip=None, strip_w=0, where="nw"):
    """A quarter circle that rounds one corner of a card: `outside` beyond it, `inside` within, and on the left
    `strip_w` pixels of `strip`, where a card has its coloured edge. Drawn large and shrunk; kept per window."""
    from PIL import Image, ImageDraw, ImageTk
    kept = master.__dict__.setdefault("_corner_pictures", {})
    key = (r, outside, inside, strip if "w" in where else None, strip_w, where)
    if key not in kept:
        big = 4
        size = r * big
        fill = Image.new("RGB", (size, size), inside)
        if key[3]:
            ImageDraw.Draw(fill).rectangle((0, 0, strip_w * big - 1, size), fill=strip)
        mask = Image.new("L", (size, size), 0)
        x, y = (0 if "w" in where else -size), (0 if "n" in where else -size)
        ImageDraw.Draw(mask).ellipse((x, y, x + 2 * size - 1, y + 2 * size - 1), fill=255)
        im = Image.composite(fill, Image.new("RGB", (size, size), outside), mask)
        kept[key] = ImageTk.PhotoImage(im.resize((r, r), Image.LANCZOS), master=master)
    return kept[key]


class Corners:
    """The four round corners of a card: small pictures laid over its square ones. paint() after the card's own
    parts exist, and again whenever its colour or its edge's colour changes."""

    def __init__(self, card, home, strip_w=0):
        self.home, self.strip_w, self.now = home, strip_w, None
        self.r = max(4, int(RADIUS * home.k))
        self.outside = card.master.cget("bg")
        self.labels = {}
        for where, (x, y) in (("nw", (0, 0)), ("ne", (1, 0)), ("sw", (0, 1)), ("se", (1, 1))):
            self.labels[where] = tk.Label(card, bd=0, padx=0, pady=0, highlightthickness=0, bg=self.outside)
            self.labels[where].place(relx=x, rely=y, anchor=where)

    def paint(self, inside, strip=None):
        if (inside, strip) != self.now:
            self.now = (inside, strip)
            for where, label in self.labels.items():
                label.configure(image=corner_picture(self.home, self.r, self.outside, inside, strip, self.strip_w,
                                                     where))
                label.lift()


def section_pictures(master, k, names):
    """A round badge for each group of apps (a target, a clock, a wave), on a card's two backgrounds."""
    from PIL import Image, ImageDraw, ImageTk
    size, big, out = int(44 * k), 4, {}
    s = size * big
    pen = int(0.065 * s)
    for i, name in enumerate(names):
        for back in (PANEL, CARD_HOVER):
            im = Image.new("RGB", (s, s), back)
            d = ImageDraw.Draw(im)
            d.ellipse((0, 0, s - 1, s - 1), fill=SECTION_INK[i % 3])
            if i % 3 == 0:
                d.ellipse((.26 * s, .26 * s, .74 * s, .74 * s), outline=FG, width=pen)
                d.ellipse((.42 * s, .42 * s, .58 * s, .58 * s), fill=FG)
            elif i % 3 == 1:
                d.ellipse((.24 * s, .24 * s, .76 * s, .76 * s), outline=FG, width=pen)
                d.line((.5 * s, .36 * s, .5 * s, .5 * s, .61 * s, .57 * s), fill=FG, width=pen, joint="curve")
            else:
                d.line([(x * s, y * s) for x, y in ((.2, .54), (.33, .54), (.41, .3), (.52, .72), (.61, .42),
                                                    (.68, .54), (.8, .54))], fill=FG, width=pen, joint="curve")
            out[name, back] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS), master=master)
    return out


def day_pictures(master, k):
    """A day of the week: an empty ring, or a filled one with a tick; today has a second ring around it."""
    from PIL import Image, ImageDraw, ImageTk
    size, big, out = int(30 * k), 4, {}
    s = size * big
    m, pen = int(4 * k * big), max(big, int(1.6 * k * big))
    for name in ("none", "done", "none-today", "done-today"):
        im = Image.new("RGB", (s, s), PANEL)
        d = ImageDraw.Draw(im)
        if name.endswith("today"):
            d.ellipse((0, 0, s - 1, s - 1), outline=FG, width=pen)
        if name.startswith("done"):
            d.ellipse((m, m, s - 1 - m, s - 1 - m), fill=DONE)
            d.line((.32 * s, .52 * s, .45 * s, .64 * s, .69 * s, .38 * s), fill=FG, width=int(.075 * s), joint="curve")
        else:
            d.ellipse((m, m, s - 1 - m, s - 1 - m), outline=GREY, width=pen)
        out[name] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS), master=master)
    return out


def over_parent(win, parent):
    """Centre a small window on its parent."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - h) // 3)
    win.geometry(f"+{x}+{y}")


def confirm(parent, title, text, yes, no="Cancel"):
    """Ask before something that cannot be undone. True only when the button that says so was pressed; the other
    one has the keyboard first, and Esc or closing the question means no."""
    k = ui_scale(parent)
    win = tk.Toplevel(parent, bg=BG)
    win.withdraw()
    win.title(title)
    win.resizable(False, False)
    win.transient(parent)
    answer = []

    def done(value):
        answer.append(value)
        win.destroy()
    pad = int(22 * k)
    tk.Label(win, text=title, bg=BG, fg=FG, font=(FONT, 13, "bold"), anchor="w", justify="left",
             wraplength=int(380 * k)).pack(fill="x", padx=pad, pady=(pad, int(6 * k)))
    tk.Label(win, text=text, bg=BG, fg=SOFT, font=(FONT, 10), anchor="w", justify="left",
             wraplength=int(380 * k)).pack(fill="x", padx=pad)
    row = tk.Frame(win, bg=BG, padx=ring_w(k), pady=ring_w(k))
    row.pack(fill="x", padx=pad, pady=pad)
    keep = Btn(row, no, lambda: done(False), "second", k)
    keep.pack(side="right")
    win.yes = Btn(row, yes, lambda: done(True), "main", k)
    win.yes.pack(side="right", padx=(0, int(8 * k)))
    win.bind("<Escape>", lambda e: done(False))
    win.protocol("WM_DELETE_WINDOW", lambda: done(False))
    over_parent(win, parent)
    win.deiconify()
    try:
        win.grab_set()
    except tk.TclError:
        pass                                # the parent is not on the screen
    keep.focus_set()
    parent.wait_window(win)
    return bool(answer and answer[0])


def known_people():
    """Everyone with focus sessions or a focus model, plus the current person. The same list as
    focus_model.known_users(), read from the folders here: bringing in the model's code would stall the window."""
    names = set()
    if os.path.isdir(paths.FOCUS_DATA_DIR):
        names |= {d for d in os.listdir(paths.FOCUS_DATA_DIR)
                  if os.path.isdir(os.path.join(paths.FOCUS_DATA_DIR, d))}
    if os.path.isdir(paths.MODEL_DIR):
        names |= {f[:-len("_focus.json")] for f in os.listdir(paths.MODEL_DIR) if f.endswith("_focus.json")}
    if current_user():
        names.add(current_user())
    return sorted((n for n in names if not is_shared(n)), key=str.lower)


def pick_person(parent, names, current):
    """Ask who is using the band: one of the people known already, or a new name. Returns the name in its file-safe
    form, or None when the question was closed without an answer."""
    k = ui_scale(parent)
    win = tk.Toplevel(parent, bg=BG)
    win.withdraw()
    win.title("Change person")
    win.resizable(False, False)
    win.transient(parent)
    answer = []

    def done(value):
        answer.append(value)
        win.destroy()

    def use_new(_e=None):
        name = win.entry.get().strip()
        if is_shared(name):                 # nothing typed, nothing usable in it, or the shared person's name
            put(win.hint, text='Type a name: letters, digits and spaces. ("user" is the shared model, not a person.)')
            return
        done(slug(name))
    pad, w = int(22 * k), ring_w(k)
    tk.Label(win, text="Who is using the band?", bg=BG, fg=FG, font=(FONT, 13, "bold"), anchor="w").pack(
        fill="x", padx=pad, pady=(pad, int(6 * k)))
    tk.Label(win, text="Each person has their own focus model, sessions and logs. Apps that are already running keep "
                       "the person they started with.", bg=BG, fg=SOFT, font=(FONT, 10), anchor="w", justify="left",
             wraplength=int(380 * k)).pack(fill="x", padx=pad)
    box = tk.Frame(win, bg=BG, padx=w, pady=w)
    box.pack(fill="x", padx=pad - w, pady=(int(10 * k), 0))
    win.people = {}
    for name in names:
        now = current is not None and slug(name) == slug(current)
        win.people[name] = Btn(box, name + ("      now" if now else ""), lambda n=name: done(slug(n)),
                               "main" if now else "second", k, anchor="w")
        win.people[name].pack(fill="x", pady=(0, int(5 * k)))
    tk.Label(win, text="Someone new", bg=BG, fg=FG, font=(FONT, 10, "bold"), anchor="w").pack(
        fill="x", padx=pad, pady=(int(8 * k), int(4 * k)))
    row = tk.Frame(win, bg=BG, padx=w, pady=w)
    row.pack(fill="x", padx=pad - w)
    win.use = Btn(row, "Use this name", use_new, "main", k)
    win.use.pack(side="right", padx=(int(8 * k), 0))
    win.entry = tk.Entry(row, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", font=(FONT, 11),
                         highlightthickness=max(1, int(k)), highlightbackground=GREY, highlightcolor=FG)
    win.entry.pack(side="left", fill="x", expand=True, ipady=int(4 * k))
    win.entry.bind("<Return>", use_new)
    win.hint = tk.Label(win, text="", bg=BG, fg=ORANGE, font=(FONT, 9), anchor="w", justify="left",
                        wraplength=int(380 * k))
    win.hint.pack(fill="x", padx=pad, pady=(int(4 * k), 0))
    foot = tk.Frame(win, bg=BG, padx=w, pady=w)
    foot.pack(fill="x", padx=pad - w, pady=(int(6 * k), pad - w))
    cancel = Btn(foot, "Cancel", lambda: done(None), "second", k)
    cancel.pack(side="right")
    win.bind("<Escape>", lambda e: done(None))
    win.protocol("WM_DELETE_WINDOW", lambda: done(None))
    over_parent(win, parent)
    win.deiconify()
    try:
        win.grab_set()
    except tk.TclError:
        pass                                # the parent is not on the screen
    (win.entry if not names else cancel).focus_set()
    parent.wait_window(win)
    return answer[0] if answer else None


class SectionCard(tk.Frame):
    """One of the home page's cards: a group of apps, what is running in it, and the way into its page. The whole
    card can be clicked; Open is there for the keyboard."""

    def __init__(self, parent, home, name, infos):
        super().__init__(parent, bg=PANEL, cursor="hand2")
        self.home, self.name, k = home, name, home.k
        self.back, self.edge_ink = PANEL, None
        self.edge = tk.Frame(self, bg=PANEL, width=max(4, int(4 * k)))
        self.edge.pack(side="left", fill="y")
        w = ring_w(k)
        self.body = body = tk.Frame(self, bg=PANEL)
        body.pack(side="left", fill="both", expand=True, padx=int(16 * k) - w, pady=(int(14 * k), int(14 * k) - w))
        line = dict(bg=PANEL, anchor="w", justify="left", bd=0, padx=0, pady=0)
        head = tk.Frame(body, bg=PANEL)
        self.badge = tk.Label(head, bg=PANEL, bd=0, padx=0, pady=0)
        if (name, PANEL) in home.badges:
            self.badge.configure(image=home.badges[name, PANEL])
            self.badge.pack(side="left", anchor="n", padx=(0, int(12 * k)), pady=(int(2 * k), 0))
        names = tk.Frame(head, bg=PANEL)
        names.pack(side="left", fill="x", expand=True)
        self.title = tk.Label(names, text=name, fg=FG, font=(FONT, 16, "bold"), **line)
        self.blurb = tk.Label(names, text=SECTIONS.get(name, ""), fg=SOFT, font=(FONT, 10), **line)
        self.apps = tk.Label(body, text="\n".join(a.title for a in infos), fg=FG, font=(FONT, 11), **line)
        self.state = tk.Label(body, text="", fg=SOFT, font=(FONT, 10, "bold"), **line)
        self.open_btn = Btn(body, "Open", self.open, "main", k)
        head.pack(fill="x", padx=w)
        self.title.pack(fill="x")
        self.blurb.pack(fill="x", pady=(int(2 * k), 0))
        self.apps.pack(fill="x", padx=w, pady=(int(12 * k), 0))
        self.open_btn.pack(side="bottom", anchor="w", padx=w, pady=(int(10 * k), w))
        self.state.pack(side="bottom", fill="x", padx=w, pady=(int(10 * k), 0))
        self.parts = (self, body, head, names, self.badge, self.title, self.blurb, self.apps, self.state)
        self.corners = Corners(self, home, max(4, int(4 * k)))
        self.corners.paint(PANEL)
        for part in self.parts:
            part.bind("<Button-1>", lambda e: self.open())
            part.bind("<Enter>", lambda e: self.hover(True))
            part.bind("<Leave>", self.left)

    def open(self):
        self.home.open_page(self.name)

    def left(self, e):
        """The mouse left one of the card's parts: only when it left the card itself is it no longer over it."""
        inside = (0 <= e.x_root - self.winfo_rootx() < self.winfo_width()
                  and 0 <= e.y_root - self.winfo_rooty() < self.winfo_height())
        if not inside:
            self.hover(False)

    def hover(self, on):
        back = CARD_HOVER if on else PANEL
        if back != self.back:
            self.back = back
            for part in self.parts:
                part.configure(bg=back)
            if (self.name, back) in self.home.badges:
                self.badge.configure(image=self.home.badges[self.name, back])
            self.edge.configure(bg=self.edge_ink or back)
            self.corners.paint(back, self.edge_ink)

    def wrap(self, width):
        text_w = max(80, width - int(32 * self.home.k) - max(4, int(4 * self.home.k)) - 2)
        beside = self.badge.winfo_reqwidth() + int(12 * self.home.k) if self.badge.winfo_manager() else 0
        for label in (self.title, self.blurb, self.apps, self.state):
            put(label, wraplength=max(60, text_w - (beside if label in (self.title, self.blurb) else 0)))

    def refresh(self, running, failed):
        """running: the titles of this group's apps that run now. failed: of those that stopped with an error."""
        if failed:
            ink, state = RED, f"{and_list(failed)} stopped with an error"
        elif running:
            ink, state = GREEN, f"Running: {and_list(running)}"
        else:
            ink, state = None, ""
        if ink != self.edge_ink:
            self.edge_ink = ink
            self.edge.configure(bg=ink or self.back)
            self.corners.paint(self.back, ink)
        put(self.state, text=state, fg=ink or SOFT)


class WeekCard(tk.Frame):
    """This week, Monday first: a tick on every day on which something was recorded, and one sentence."""

    def __init__(self, parent, home):
        super().__init__(parent, bg=PANEL)
        self.home, k = home, home.k
        row = tk.Frame(self, bg=PANEL)
        row.pack(fill="x", padx=int(10 * k), pady=(int(12 * k), int(4 * k)))
        self.days, self.looks = [], []
        for i, letter in enumerate("MTWTFSS"):
            row.columnconfigure(i, weight=1, uniform="day")
            cell = tk.Frame(row, bg=PANEL)
            cell.grid(row=0, column=i)
            name = tk.Label(cell, text=letter, bg=PANEL, fg=SOFT, font=(FONT, 10, "bold"))
            mark = tk.Label(cell, bg=PANEL, bd=0, image=home.marks["none"])
            name.pack()
            mark.pack(pady=(int(4 * k), 0))
            self.days.append((name, mark))
        self.line = tk.Label(self, text="", bg=PANEL, fg=SOFT, font=(FONT, 10), anchor="w", justify="left")
        self.line.pack(fill="x", padx=int(16 * k), pady=(int(6 * k), int(12 * k)))
        self.corners = Corners(self, home)
        self.corners.paint(PANEL)

    def show(self, summary):
        self.looks = [("done" if day.did else "none") + ("-today" if day.today else "") for day in summary.week]
        for (name, mark), day, look in zip(self.days, summary.week, self.looks):
            put(name, fg=FG if day.today else SOFT)
            put(mark, image=self.home.marks[look])
        put(self.line, text=summary.line)


class RecentCard(tk.Frame):
    """The latest of one kind of recording: a large figure, a line under it and the day. Grey until there is one."""

    def __init__(self, parent, home, kind):
        super().__init__(parent, bg=PANEL)
        self.home, self.kind, self.back, k = home, kind, None, home.k
        self.body = tk.Frame(self, bg=PANEL)
        self.body.pack(fill="both", expand=True, padx=int(16 * k), pady=int(12 * k))
        self.top = tk.Frame(self.body, bg=PANEL)
        self.top.pack(fill="x")
        self.title = tk.Label(self.top, font=(FONT, 10, "bold"), anchor="w")
        self.when = tk.Label(self.top, font=(FONT, 9), anchor="e")
        self.title.pack(side="left")
        self.when.pack(side="right")
        self.value = tk.Label(self.body, font=(FONT, 18, "bold"), anchor="w", justify="left")
        self.detail = tk.Label(self.body, font=(FONT, 10), anchor="w", justify="left")
        self.value.pack(fill="x", pady=(int(6 * k), 0))
        self.detail.pack(fill="x")
        self.corners = Corners(self, home)
        self.show(activity.Recent(kind, activity.TITLES[kind], "", activity.WHERE[kind], ""))

    def wrap(self, width):
        for label in (self.value, self.detail):
            put(label, wraplength=max(80, width - int(32 * self.home.k)))

    def show(self, recent):
        back = RECENT_FILL.get(self.kind, PANEL) if recent.value else PANEL
        if back != self.back:
            self.back = back
            for part in (self, self.body, self.top, self.title, self.when, self.value, self.detail):
                part.configure(bg=back)
            self.corners.paint(back)
        put(self.title, text=recent.title, fg=FG if recent.value else SOFT)
        put(self.when, text=recent.when, fg=RECENT_SOFT)
        put(self.value, text=recent.value or "Nothing yet", fg=FG if recent.value else FAINT)
        put(self.detail, text=recent.detail, fg=RECENT_SOFT if recent.value else FAINT)


class OutputView(tk.Toplevel):
    """The last lines an app printed, to read or copy."""

    def __init__(self, parent, title, lines):
        super().__init__(parent, bg=BG)
        self.withdraw()
        k = ui_scale(parent)
        self.lines = "\n".join(lines) or "(it printed nothing)"
        self.title(f"XM20 - {title}")
        self.transient(parent)
        pad = int(16 * k)
        tk.Label(self, text=f"The last lines {title} printed before it stopped", bg=BG, fg=FG,
                 font=(FONT, 12, "bold"), anchor="w").pack(fill="x", padx=pad, pady=(pad, int(8 * k)))
        row = tk.Frame(self, bg=BG, padx=ring_w(k), pady=ring_w(k))
        row.pack(side="bottom", fill="x", padx=pad, pady=pad)
        close = Btn(row, "Close", self.destroy, "second", k)
        close.pack(side="right")
        self.copy_btn = Btn(row, "Copy", self.copy, "main", k)
        self.copy_btn.pack(side="right", padx=(0, int(8 * k)))
        box = tk.Frame(self, bg=PANEL)
        box.pack(fill="both", expand=True, padx=pad)
        bar = ttk.Scrollbar(box, orient="vertical", style="Home.Vertical.TScrollbar")
        self.text = tk.Text(box, bg=PANEL, fg=FG, font=("Consolas", 10), relief="flat", wrap="word", width=80,
                            height=16, padx=int(10 * k), pady=int(8 * k), highlightthickness=0,
                            yscrollcommand=bar.set)
        bar.configure(command=self.text.yview)
        bar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", self.lines)
        self.text.configure(state="disabled")
        self.text.see("end")
        self.bind("<Escape>", lambda e: self.destroy())
        over_parent(self, parent)
        self.minsize(int(360 * k), int(240 * k))
        self.deiconify()
        self.copy_btn.focus_set()

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.lines)
        put(self.copy_btn, text="Copied")


# ---------------------------------------------------------------- one app
class Tile(tk.Frame):
    """One app: a coloured edge for its state, title, blurb, a note in simulation, a state line, its buttons."""

    def __init__(self, parent, home, info):
        super().__init__(parent, bg=PANEL)
        self.home, self.info, k = home, info, home.k
        self.failure = None                 # the Ended to tell about, until it is dismissed or started again
        self.buttons, self.actions_shown, self.rows = {}, None, []
        self.edge = tk.Frame(self, bg=PANEL, width=max(4, int(4 * k)))
        self.edge.pack(side="left", fill="y")
        self.body = body = tk.Frame(self, bg=PANEL)
        w = self.ring = ring_w(k)                    # room for the focus ring around the buttons
        body.pack(side="left", fill="both", expand=True, padx=(int(12 * k) - w, int(14 * k) - w),
                  pady=(int(8 * k), int(10 * k) - w))
        line = dict(bg=PANEL, anchor="w", justify="left", bd=0, padx=0, pady=0)
        self.title = tk.Label(body, text=info.title, fg=FG, font=(FONT, 13, "bold"), **line)
        self.blurb = tk.Label(body, text=info.blurb, fg=SOFT, font=(FONT, 10), **line)
        self.note = tk.Label(body, text="", fg=BLUE, font=(FONT, 9), **line)
        self.state = tk.Label(body, text="", fg=SOFT, font=(FONT, 10, "bold"), **line)
        self.actions = tk.Frame(body, bg=PANEL)
        self.title.pack(fill="x", padx=w)
        self.blurb.pack(fill="x", padx=w, pady=(int(2 * k), 0))
        self.actions.pack(side="bottom", fill="x", pady=(int(6 * k) - w, 0))
        self.text_w = 0
        self.corners = Corners(self, home, max(4, int(4 * k)))
        self.corners.paint(PANEL)

    def wrap(self, width):
        """Fit the texts and the buttons into a tile this wide."""
        k = self.home.k
        self.text_w = max(80, width - int(26 * k) - max(4, int(4 * k)) - 2)
        for label in (self.title, self.blurb, self.note, self.state):
            put(label, wraplength=self.text_w)
        self.flow()

    def flow(self):
        """Buttons side by side, on a second row when they do not fit."""
        for old in self.rows:
            old.destroy()
        self.rows, used, gap = [], 0, int(4 * self.home.k)
        for b in self.buttons.values():
            w = b.winfo_reqwidth()
            if not self.rows or (used + gap + w > self.text_w > 0):
                self.rows.append(tk.Frame(self.actions, bg=self.actions.cget("bg")))
                self.rows[-1].pack(fill="x", padx=self.ring, pady=self.ring)
                used = -gap
            b.pack(in_=self.rows[-1], side="left", padx=(gap if used > 0 else 0, 0))
            b.lift()
            used += gap + w

    def set_actions(self, actions):
        """actions: [(name, text, kind, command, enabled)]. Built again only when they are not the same as now."""
        shown = [(name, text, kind) for name, text, kind, _c, _e in actions]
        if shown != self.actions_shown:
            focused = self.home.focus_widget() in self.buttons.values()
            for b in self.buttons.values():
                b.destroy()
            self.buttons = {name: Btn(self.actions, text, command, kind, self.home.k)
                            for name, text, kind, command, _e in actions}
            for b in self.buttons.values():
                b.bind("<FocusIn>", lambda e: self.home.into_view(self), add="+")
            self.actions_shown = shown
            self.flow()
            if focused and self.buttons:
                next(iter(self.buttons.values())).focus_set()
        for name, _t, _k, _c, enabled in actions:
            self.buttons[name].enable(enabled)

    def refresh(self, run, sim, can_start):
        """run: the Running or None. can_start(variant label or None) -> (yes, why not)."""
        home, info, key = self.home, self.info, self.info.key
        edge, state, ink, off, actions = PANEL, "", SOFT, False, []
        note, note_ink = info.sim_note if sim else "", BLUE
        if run:
            self.failure = None
            words = [run.label] if run.label else []
            words += ["simulation"] if run.sim else []
            show = ("show", "Show", "main", lambda: home.show(key), True)
            if (key, run.label) in NO_WINDOW:       # cannot be shown, nor asked to close: it can only be cut short
                edge = ink = GREEN if run.closing_since is None else ORANGE
                state = f"{run.label} running, ends by itself soon"
                actions = [("stop", "Close", "second", lambda: home.stop(key), True)]
                if run.not_responding:
                    actions = [("kill", "Force close", "danger", lambda: home.kill(key), True)]
                elif run.closing_since is not None:
                    state, actions = "closing…  or it ends by itself soon", []
            elif run.not_responding:
                edge = ink = RED
                state = "Not responding: it has not closed yet"
                actions = [show, ("kill", "Force close", "danger", lambda: home.kill(key), True)]
            elif run.closing_since is not None:
                edge = ink = ORANGE
                state = "closing…"
                actions = [("show", "Show", "main", lambda: home.show(key), False)]
            else:
                edge = BLUE if run.sim else GREEN
                ink = edge
                state = " · ".join([f"Running {elapsed(time.time() - run.started)}"] + words)
                actions = [show, ("stop", "Close", "second", lambda: home.stop(key), True)]
        else:
            # Blocked by the simulation: seen at once. Any other refusal passes by itself (the band is still
            # being let go of, say), so the button stays as it is and pressing it says why.
            blocked = sim and info.sim == "blocked"
            ok, why = can_start(None) if blocked else (True, "")
            lit = ok                            # something on this tile can be started
            starts = [("start", "Start", "main", lambda: home.start(key), ok)]
            for v in info.variants:
                v_ok = not blocked or can_start(v.label)[0]
                lit = lit or v_ok
                starts.append((f"start {v.label}", v.label, "second", lambda v=v: home.start(key, v.label), v_ok))
            if self.failure:
                edge = ink = RED
                state = "It stopped with an error"
                actions = starts[:1] + [("tail", "What it said", "second", self.show_tail, True),
                                        ("dismiss", "Dismiss", "second", self.dismiss, True)]
            else:
                actions = starts
            if not ok:
                off = not lit
                note = why or note
        back = TILE_OFF if off else PANEL
        if put(self, bg=back):
            for w in (self.body, self.title, self.blurb, self.note, self.state, self.actions, *self.rows):
                w.configure(bg=back)
            self.actions_shown = None       # the buttons' rings take the new background too
        put(self.edge, bg=back if edge == PANEL else edge)
        self.corners.paint(back, None if edge == PANEL else edge)
        put(self.title, fg=FAINT if off else FG)
        put(self.blurb, fg=FAINT if off else SOFT)
        if put(self.note, text=note, fg=note_ink):
            if note:
                self.note.pack(fill="x", padx=self.ring, pady=(int(5 * home.k), 0), after=self.blurb)
            else:
                self.note.pack_forget()
        if put(self.state, text=state, fg=ink):
            if state:
                self.state.pack(side="bottom", fill="x", padx=self.ring, pady=(int(3 * home.k), 0), after=self.actions)
            else:
                self.state.pack_forget()
        self.set_actions(actions)

    def dismiss(self):
        self.failure = None
        self.home.refresh()

    def show_tail(self):
        if self.failure:
            self.home.output_view = OutputView(self.home, self.info.title, self.failure.tail)


# ---------------------------------------------------------------- the window
class HomeApp(tk.Tk):
    """launcher: an xm20.launcher.Launcher (or a stand-in in the tests). apps: its AppInfo list. user: a function
    returning the current person's name; people: one returning everyone known; set_user: one that makes a name the
    current person; activity: one returning what a person did lately (an xm20.activity.Summary). hidden: never
    shown on the screen (tests)."""

    def __init__(self, launcher, apps=None, user=current_user, hidden=False, people=known_people,
                 set_user=set_current, activity=activity.summary):
        super().__init__()
        self.withdraw()                                 # shown once it is laid out, not while it is being built
        self.launcher, self.apps, self.read_user = launcher, list(core.APPS if apps is None else apps), user
        self.list_people, self.set_user, self.read_activity = people, set_user, activity
        self.page, self.card_cols = None, 0             # the page shown: a group's name, or None for the home page
        self.person, self.activity_read, self.recent_cols, self.summary = None, 0.0, 0, None
        self.busy = None                                # what a worker thread is doing: the launcher is left alone
        self.closing = self.closed = self.interrupted = self.quit_after = self.asking_quit = False
        self.sim = False
        self.lock = None
        self.columns, self.tile_h, self.laid_w = 0, 0, 0
        self.user_read = 0.0
        self.wheel = 0.0
        self.output_view = None
        self.timer = self.layout_job = None
        self.report_callback_exception = self.unexpected
        self._build()
        self.refresh()
        self.k = fit_window(self, 1200, 800, 430, 400)
        self.update_idletasks()
        if not hidden:
            self.deiconify()
        self.timer = self.after(TICK_MS, self.tick)

    # ------------------------------------------------------------ building
    def _build(self):
        k = self.k = ui_scale(self)
        self.title("XM20")
        self.configure(bg=BG)
        style = ttk.Style(self)
        style.theme_use("clam")                         # the one ttk look whose scroll bar can be dark
        style.layout("Home.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Home.Vertical.TScrollbar", troughcolor=BG, background="#473c7c", bordercolor=BG,
                        lightcolor="#473c7c", darkcolor="#473c7c", relief="flat", width=int(10 * k),
                        arrowsize=int(10 * k), gripcount=0, gripsize=0)
        style.map("Home.Vertical.TScrollbar", background=[("disabled", BG), ("active", "#5c50a0")],
                  lightcolor=[("disabled", BG)], darkcolor=[("disabled", BG)])
        self.pad = pad = int(20 * k)

        head = self.head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=pad, pady=(int(12 * k), int(8 * k)))
        right = tk.Frame(head, bg=BG)
        right.pack(side="right", anchor="n")
        left = tk.Frame(head, bg=BG)
        left.pack(side="left", anchor="n")
        right.lift(left)                                # Tab reaches the person before the simulation switch
        tk.Label(left, text="XM20", bg=BG, fg=FG, font=(FONT, 20, "bold"), anchor="w").pack(anchor="w")
        who = tk.Frame(left, bg=BG, padx=ring_w(k), pady=ring_w(k))
        who.pack(anchor="w")
        tk.Label(who, text="Person", bg=BG, fg=SOFT, font=(FONT, 10)).pack(side="left", padx=(0, int(8 * k)))
        self.user_btn = Btn(who, "", self.change_person, "second", k)
        self.user_btn.pack(side="left")
        self.pictures = switch_pictures(self, k)
        self.sim_btn = tk.Button(right, text="Simulation  ", image=self.pictures["off"], compound="right", bg=BG,
                                 fg=FG, activebackground=PANEL, activeforeground=FG, relief="flat", borderwidth=0,
                                 font=(FONT, 11), padx=int(8 * k), pady=int(4 * k), cursor="hand2",
                                 command=self.toggle_sim, takefocus=1, highlightthickness=0)
        focus_ring(self.sim_btn, k)
        self.sim_btn.bind("<Return>", lambda e: self.toggle_sim())
        self.sim_btn.bind("<Enter>", lambda e: self.lock is None and self.sim_btn.configure(bg=PANEL))
        self.sim_btn.bind("<Leave>", lambda e: self.sim_btn.configure(bg=BG))
        self.sim_btn.pack(anchor="e", padx=ring_w(k), pady=ring_w(k))
        self.lock_lbl = tk.Label(right, text="", bg=BG, fg=SOFT, font=(FONT, 9), anchor="e", justify="right")
        self.lock_lbl.pack(anchor="e", padx=(0, int(8 * k)))

        self.banner = tk.Label(self, text="SIMULATION  —  no band, fake signal", bg=BLUE, fg="#10202a",
                               font=(FONT, 12, "bold"), pady=int(6 * k))

        card = self.band_card = tk.Frame(self, bg=PANEL)
        card.pack(fill="x", padx=pad, pady=(0, int(4 * k)))
        self.band_edge = tk.Frame(card, bg=SOFT, width=max(4, int(4 * k)))
        self.band_edge.pack(side="left", fill="y")
        side = self.band_btns = tk.Frame(card, bg=PANEL, padx=ring_w(k), pady=ring_w(k))
        side.pack(side="right", padx=int(12 * k) - ring_w(k), pady=int(8 * k) - ring_w(k))
        self.connect_btn = Btn(side, "Connect", self.connect, "main", k)
        if any(a.key == VIEWER for a in self.apps):
            self.connect_btn.pack(fill="x")
        self.switch_btn = Btn(side, "Switch band…", self.switch_band, "second", k)
        words = self.band_words = tk.Frame(card, bg=PANEL)
        words.pack(side="left", fill="both", expand=True, padx=int(14 * k), pady=int(10 * k))
        self.band_corners = Corners(card, self, max(4, int(4 * k)))
        line = dict(bg=PANEL, anchor="w", justify="left", bd=0, padx=0, pady=0)
        self.band_text = tk.Label(words, text="", fg=SOFT, font=(FONT, 15, "bold"), **line)
        self.band_meta = tk.Label(words, text="", fg=FG, font=(FONT, 10), **line)
        self.band_detail = tk.Label(words, text="", fg=SOFT, font=(FONT, 10), **line)
        self.band_text.pack(fill="x")
        self.band_detail.pack(fill="x", pady=(int(2 * k), 0))

        self.message = tk.Frame(self, bg=PANEL)         # packed only while there is something to say
        self.message_edge = tk.Frame(self.message, bg=ORANGE, width=max(4, int(4 * k)))
        self.message_edge.pack(side="left", fill="y")
        self.message_btn = Btn(self.message, "Dismiss", self.clear_message, "second", k)
        self.message_btn.pack(side="right", padx=int(10 * k), pady=int(6 * k))
        self.message_lbl = tk.Label(self.message, text="", bg=PANEL, fg=FG, font=(FONT, 10), anchor="w",
                                    justify="left", pady=int(8 * k))
        self.message_lbl.pack(side="left", fill="x", expand=True, padx=int(12 * k))
        self.message_corners = Corners(self.message, self, max(4, int(4 * k)))

        self.area = area = tk.Frame(self, bg=BG)
        area.pack(fill="both", expand=True, padx=(pad, 0), pady=(0, int(8 * k)))
        self.scrollbar = ttk.Scrollbar(area, orient="vertical", style="Home.Vertical.TScrollbar", takefocus=0)
        self.scrollbar.pack(side="right", fill="y", padx=(int(6 * k), int(4 * k)))
        self.canvas = tk.Canvas(area, bg=BG, highlightthickness=0, yscrollcommand=self.scrollbar.set,
                                yscrollincrement=1, takefocus=0)
        self.scrollbar.configure(command=self.canvas.yview)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.grid_frame = tk.Frame(self.canvas, bg=BG)
        self.grid_item = self.canvas.create_window(0, 0, window=self.grid_frame, anchor="nw")
        self.tiles, self.groups, self.cards, self.pages, self.backs = {}, [], {}, {}, {}
        self.badges, self.marks = section_pictures(self, k, core.GROUPS), day_pictures(self, k)
        self.home_page = tk.Frame(self.grid_frame, bg=BG)       # one card per group; a card opens the group's page
        self.cards_frame = tk.Frame(self.home_page, bg=BG)
        self.cards_frame.pack(fill="x", pady=(int(6 * k), 0))
        for name in core.GROUPS:
            infos = [a for a in self.apps if a.group == name]
            if not infos:
                continue
            page = self.pages[name] = tk.Frame(self.grid_frame, bg=BG)
            top = tk.Frame(page, bg=BG, padx=ring_w(k), pady=ring_w(k))
            top.pack(fill="x", pady=(int(4 * k) - ring_w(k), int(8 * k) - ring_w(k)))
            self.backs[name] = Btn(top, "‹  Home", self.open_page, "second", k)
            self.backs[name].pack(side="left")
            tk.Label(top, text=name, bg=BG, fg=FG, font=(FONT, 15, "bold"), anchor="w").pack(
                side="left", padx=(int(14 * k), 0))
            frame = tk.Frame(page, bg=BG)
            frame.pack(fill="x")
            for info in infos:
                self.tiles[info.key] = Tile(frame, self, info)
            self.groups.append((name, frame, [a.key for a in infos]))
            self.cards[name] = SectionCard(self.cards_frame, self, name, infos)
        heading = dict(bg=BG, fg=FG, font=(FONT, 11, "bold"), anchor="w")
        tk.Label(self.home_page, text="This week", **heading).pack(fill="x", pady=(int(8 * k), int(5 * k)))
        self.week_card = WeekCard(self.home_page, self)
        self.week_card.pack(fill="x")
        tk.Label(self.home_page, text="Recent", **heading).pack(fill="x", pady=(int(14 * k), int(5 * k)))
        self.recent_frame = tk.Frame(self.home_page, bg=BG)
        self.recent_frame.pack(fill="x")
        self.recents = {kind: RecentCard(self.recent_frame, self, kind) for kind in activity.KINDS}
        self.home_page.pack(fill="x")

        self.canvas.bind("<Configure>", lambda e: self.layout_soon())
        self.grid_frame.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=(0, 0, e.width, e.height)))
        self.bind("<MouseWheel>", self.on_wheel)
        try:
            self.bind("<TouchpadScroll>", self.on_touchpad)         # Tk 9: finer steps than a wheel's
        except tk.TclError:
            pass
        page = lambda d: lambda e: self.scroll(d * max(1, int(self.canvas.winfo_height() * 0.85)))  # noqa: E731
        for key, d in (("<Prior>", -1), ("<Next>", 1), ("<Home>", -99), ("<End>", 99)):
            self.bind(key, page(d))
        self.bind("<Escape>", self.on_escape)
        self.bind("<Alt-Left>", lambda e: self.open_page())
        self.protocol("WM_DELETE_WINDOW", self.ask_quit)

    # ------------------------------------------------------------ pages
    def open_page(self, name=None):
        """Show a group's page, or the home page with the three cards (no name)."""
        name = name if name in self.pages else None
        if name == self.page or self.closing:
            return
        was = self.page
        (self.pages[was] if was else self.home_page).pack_forget()
        self.page = name
        (self.pages[name] if name else self.home_page).pack(fill="x")
        self.canvas.yview_moveto(0)
        if name:
            self.cards[name].hover(False)               # it is hidden now, and never hears the mouse leave
            self.backs[name].focus_set()
        else:
            self.cards[was].open_btn.focus_set()
        self.layout_soon()

    def on_escape(self, _e=None):
        """Esc: away with the message, or else back to the home page."""
        if self.message.winfo_manager():
            self.clear_message()
        else:
            self.open_page()

    # ------------------------------------------------------------ layout and scrolling
    def layout_soon(self):
        if self.layout_job is None:
            self.layout_job = self.after_idle(self._layout_now)

    def _layout_now(self):
        self.layout_job = None
        self.layout(self.canvas.winfo_width())

    def layout(self, width):
        """Put the tiles into as many columns as fit into `width` real pixels, all of them equally large."""
        k, gap = self.k, int(GAP * self.k)
        new_width = width != self.laid_w
        n = columns_for(width, k)
        tile_w = (width - gap * (n - 1)) // n
        if new_width:
            self.laid_w, self.tile_h = width, 0
            self.canvas.itemconfigure(self.grid_item, width=width)
            for tile in self.tiles.values():
                tile.wrap(tile_w)
            full = max(200, width)                      # the panels above are as wide as the tiles
            self.wrap_band()
            put(self.message_lbl, wraplength=full - self.message_btn.winfo_reqwidth() - int(60 * k))
            put(self.lock_lbl, wraplength=min(int(420 * k), int(full * 0.55)))
        cards = list(self.cards.values())
        cn = len(cards) if n >= len(cards) else 1       # the cards side by side, or one below the other
        if cards and (new_width or cn != self.card_cols):
            for card in cards:
                card.wrap((width - gap * (cn - 1)) // cn)
        if cards and cn != self.card_cols:
            for c in range(len(cards)):
                self.cards_frame.columnconfigure(c, weight=1 if c < cn else 0, uniform="card" if c < cn else "")
            for i, card in enumerate(cards):
                c = i % cn
                card.grid(row=i // cn, column=c, sticky="nsew", pady=(0, gap),
                          padx=(gap * c // cn, gap - gap * (c + 1) // cn))
                card.lift()
            self.card_cols = cn
        recents = list(self.recents.values())
        rn = 4 if n >= 4 else 2 if n >= 2 else 1        # the recent figures: in a row, two by two, or stacked
        if new_width or rn != self.recent_cols:
            put(self.week_card.line, wraplength=max(80, width - int(32 * k)))
            for card in recents:
                card.wrap((width - gap * (rn - 1)) // rn)
        if rn != self.recent_cols:
            for c in range(len(recents)):
                self.recent_frame.columnconfigure(c, weight=1 if c < rn else 0, uniform="recent" if c < rn else "")
            for i, card in enumerate(recents):
                c = i % rn
                card.grid(row=i // rn, column=c, sticky="nsew", pady=(0, gap),
                          padx=(gap * c // rn, gap - gap * (c + 1) // rn))
            self.recent_cols = rn
        if n != self.columns:
            for _name, frame, keys in self.groups:
                for c in range(MAX_COLUMNS):
                    frame.columnconfigure(c, weight=1 if c < n else 0, uniform="tile" if c < n else "")
                for i, key in enumerate(keys):
                    c = i % n
                    self.tiles[key].grid(row=i // n, column=c, sticky="nsew", pady=(0, gap),
                                         padx=(gap * c // n, gap - gap * (c + 1) // n))
                    self.tiles[key].lift()              # so that Tab follows the order on the screen
            self.columns = n
        self.update_idletasks()
        need = max((t.winfo_reqheight() for t in self.tiles.values()), default=0)
        if need > self.tile_h:                          # never lower while the width stays: no jumping about
            self.tile_h = need
            for _name, frame, keys in self.groups:
                for row in range(len(keys)):
                    frame.rowconfigure(row, minsize=need + gap if row <= (len(keys) - 1) // n else 0)

    def wrap_band(self):
        buttons = [b.winfo_reqwidth() for b in (self.connect_btn, self.switch_btn) if b.winfo_manager()]
        beside = max(buttons) + 2 * ring_w(self.k) + int(24 * self.k) if buttons else 0
        for label in (self.band_text, self.band_meta, self.band_detail):
            put(label, wraplength=max(200, self.laid_w - beside - int(36 * self.k)))

    def scroll(self, pixels):
        if self.grid_frame.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(pixels), "units")

    def on_wheel(self, e):
        self.wheel -= e.delta / 120 * 70 * self.k
        self.scroll(self.wheel)
        self.wheel -= int(self.wheel)                   # what is left of a pixel counts next time

    def on_touchpad(self, e):
        dy = e.delta & 0xFFFF                           # both directions in one number, the lower half is up-down
        self.scroll(-(dy - 0x10000 if dy >= 0x8000 else dy))

    def into_view(self, tile):
        """Scroll so that a tile reached with Tab can be seen."""
        self.update_idletasks()
        top = tile.winfo_rooty() - self.grid_frame.winfo_rooty()
        seen, h = self.canvas.canvasy(0), self.canvas.winfo_height()
        gap = int(GAP * self.k)
        if top < seen:
            self.scroll(top - seen - 3 * gap)           # with the group's name above it
        elif top + tile.winfo_height() > seen + h:
            self.scroll(top + tile.winfo_height() - seen - h + gap)

    def focus_widget(self):
        try:
            return self.focus_get()
        except (KeyError, tk.TclError):                 # a window Tk made itself has the keyboard
            return None

    # ------------------------------------------------------------ messages
    def say(self, text, colour=ORANGE):
        put(self.message_lbl, text=text)
        put(self.message_edge, bg=colour)
        self.message_corners.paint(PANEL, colour)
        if not self.message.winfo_manager():
            self.message.pack(side="bottom", fill="x", padx=self.pad, pady=(0, int(12 * self.k)), before=self.area)

    def clear_message(self):
        if not self.closing:
            self.message.pack_forget()
            put(self.message_lbl, text="")

    def unexpected(self, kind, error, _trace=None):
        """Anything that went wrong without being expected: one line here and in the terminal, and carry on."""
        print(f"xm20 home: {kind.__name__}: {error}", file=sys.stderr)
        try:
            self.say("Something went wrong in this window. If it keeps happening, close it and start it again.", RED)
        except tk.TclError:
            pass

    def attempt(self, what, *args):
        """Call the launcher. What it refuses is shown in the window. (worked, result)"""
        if self.busy or self.closing:
            return False, None
        self.clear_message()
        try:
            result = what(*args)
        except core.LauncherError as e:
            self.say(str(e))
            ok, result = False, None
        except Exception as e:  # noqa: BLE001 - the window must outlive it
            self.unexpected(type(e), e)
            ok, result = False, None
        else:
            ok = True
        self.refresh()
        return ok, result

    def in_background(self, words, work, then):
        """Run work() on a thread, leaving the launcher alone meanwhile, then then(error or None) in the window."""
        self.busy, box = words, []

        def body():
            try:
                work()
            except Exception as e:  # noqa: BLE001 - handed to the window
                box.append(e)
        thread = threading.Thread(target=body, daemon=True)
        thread.start()

        def wait():
            if thread.is_alive():
                self.after(40, wait)
            else:
                self.busy = None
                then(box[0] if box else None)
        self.after(10, wait)

    # ------------------------------------------------------------ what the user can do
    def title_of(self, key):
        return self.tiles[key].info.title if key in self.tiles else key

    def start(self, key, variant=None):
        if self.attempt(self.launcher.start, key, variant)[0]:
            self.tiles[key].failure = None

    def show(self, key):
        ok, shown = self.attempt(self.launcher.show, key)
        if ok and not shown:
            self.say(f"{self.title_of(key)} has no window to show yet. Give it a few seconds.")

    @staticmethod
    def is_session(info, run):
        """A session that is being saved. The variants of such an app (Saved naps) only look at old ones."""
        return info.records and run.label is None

    def stop(self, key):
        run = None if self.busy else self.launcher.running().get(key)
        if run is None:
            return self.refresh()
        if self.is_session(self.tiles[key].info, run) and not confirm(
                self, f"Close {self.title_of(key)}?", "This ends the session. Close it?", "Close it",
                "Keep it open"):
            return None
        return self.if_still(key, self.launcher.stop)

    def kill(self, key):
        if confirm(self, f"Force {self.title_of(key)} to close?",
                   "It is not responding. Forcing it to close loses anything it has not saved yet.",
                   "Force close", "Wait"):
            self.if_still(key, self.launcher.kill)

    def if_still(self, key, what):
        """The app may have closed by itself while the question was open."""
        if self.busy or self.closing:
            return
        if key in self.launcher.running():
            self.attempt(what, key)
        else:
            self.refresh()

    def change_person(self):
        """The button at the top: choose who is using the band from now on."""
        if self.busy or self.closing:
            return
        try:
            names = [n for n in self.list_people() if not is_shared(n)]
        except Exception as e:  # noqa: BLE001 - a new name can still be typed
            print(f"xm20 home: listing the people: {e}", file=sys.stderr)
            names = []
        name = pick_person(self, names, self.read_user())
        if not name or self.closing:
            return
        try:
            self.set_user(name)
        except OSError as e:
            self.say(f"The name could not be saved: {e}")
            return
        self.clear_message()
        self.user_read = 0.0
        self.refresh()

    def show_activity(self):
        """The week and the recent figures of the current person, read again."""
        try:
            self.summary = self.read_activity(self.person)
        except Exception as e:  # noqa: BLE001 - the window is of use without them
            print(f"xm20 home: reading what {self.person} did lately: {e}", file=sys.stderr)
            return
        self.week_card.show(self.summary)
        for recent in self.summary.recent:
            if recent.kind in self.recents:
                self.recents[recent.kind].show(recent)

    def connect(self):
        """Connect: open the viewer, where the band is seen connecting and can be switched for another one. This
        window goes on holding the band; the viewer reads it from here. Running already: bring it to the front."""
        if VIEWER not in self.tiles or self.busy or self.closing:
            return
        if VIEWER in self.launcher.running():
            self.show(VIEWER)
        else:
            self.start(VIEWER)

    def switch_band(self):
        if not self.busy and confirm(
                self, "Switch to another band?",
                "The band used so far is forgotten, and the nearest other band is connected instead. Running apps "
                "get no signal until it is.", "Switch band"):
            self.attempt(self.launcher.band.switch_band)

    def toggle_sim(self):
        if self.busy or self.closing:
            return
        if self.lock:
            self.say(self.lock)
            return
        self.clear_message()
        on = not self.sim

        def then(error):
            if isinstance(error, core.LauncherError):
                self.say(str(error))
            elif error:
                self.unexpected(type(error), error)
            self.refresh()
            if self.quit_after:
                self.quit_after = False
                self.ask_quit()
        self.in_background("changing…", lambda: self.launcher.set_sim(on), then)
        put(self.lock_lbl, text="changing…")

    # ------------------------------------------------------------ every tick
    def tick(self):
        if self.timer:
            self.after_cancel(self.timer)               # called by hand (tests): never two timers
        self.timer = None
        try:
            if self.interrupted and not self.closing and not self.busy:
                self.shut_down()
            else:
                self.refresh()
        except Exception as e:  # noqa: BLE001 - the timer must go on
            self.unexpected(type(e), e)
        finally:
            if not self.closed:
                self.timer = self.after(TICK_MS, self.tick)

    def refresh(self):
        """Bring the window up to date. Touches only what has changed."""
        if self.busy or self.closing or self.closed:
            return
        now = time.time()
        if now - self.user_read >= USER_EVERY_S:
            self.user_read = now
            name = self.read_user()
            put(self.user_btn, text=f"{name if len(name) <= 24 else name[:23] + '…'}   ▾" if name
                else "Choose a person   ▾")
            if name != self.person:
                self.person, self.activity_read = name, 0.0
        if now - self.activity_read >= ACTIVITY_EVERY_S:
            self.activity_read = now
            self.show_activity()
        try:
            state = self.launcher.band.state()
            for ended in self.launcher.poll():
                if ended.failed and ended.key in self.tiles:
                    self.tiles[ended.key].failure = ended
            running, sim, lock = self.launcher.running(), self.launcher.sim, self.launcher.sim_lock()
            self.show_sim(sim, lock)
            self.show_band(state)
            for key, tile in self.tiles.items():
                tile.refresh(running.get(key), sim, lambda v, key=key: self.launcher.can_start(key, v))
            for name, _frame, keys in self.groups:
                self.cards[name].refresh([self.title_of(key) for key in keys if key in running],
                                         [self.title_of(key) for key in keys
                                          if key not in running and self.tiles[key].failure])
            words = ("Show viewer" if VIEWER in running else
                     "Open viewer" if state.connected or state.mode == "sim" else "Connect")
            if put(self.connect_btn, text=words) and self.laid_w:
                self.wrap_band()
        except core.LauncherError as e:
            self.say(str(e))
        if self.laid_w:
            if any(t.winfo_reqheight() > self.tile_h for t in self.tiles.values()):
                self.layout_soon()

    def show_sim(self, sim, lock):
        if sim != self.sim:
            self.sim = sim
            self.title("XM20 (simulation)" if sim else "XM20")
            if sim:
                self.banner.pack(fill="x", pady=(0, int(10 * self.k)), before=self.band_card)
            else:
                self.banner.pack_forget()
            self.tile_h = 0                             # the notes come or go: measure the tiles again
            self.layout_soon()
        self.lock = lock
        put(self.sim_btn, image=self.pictures[("on" if sim else "off") + ("-locked" if lock else "")],
            fg=FAINT if lock else FG, cursor="arrow" if lock else "hand2", takefocus=0 if lock else 1)
        put(self.lock_lbl, text=lock or ("Switch it off to use the band" if sim else "Try the apps without the band"))

    def show_band(self, s):
        colour = BLUE if s.mode == "sim" else LEVELS.get(s.level, SOFT)
        put(self.band_text, text=s.text, fg=colour)
        put(self.band_edge, bg=colour)
        self.band_corners.paint(PANEL, colour)
        meta = [f"Band {s.band}"] if s.band else [f"Looking for band {s.seeking}"] if s.seeking else []
        if s.in_range and not s.connected:
            meta.append("1 band in range" if len(s.in_range) == 1 else f"{len(s.in_range)} bands in range")
        if s.readers is not None:
            meta.append("no app is reading it" if not s.readers else "1 app is reading it" if s.readers == 1
                        else f"{s.readers} apps are reading it")
        meta = "  ·  ".join(meta)
        if put(self.band_meta, text=meta):
            if meta:
                self.band_meta.pack(fill="x", pady=(int(2 * self.k), 0), after=self.band_text)
            else:
                self.band_meta.pack_forget()
        case = ("other-sim" if s.mode == "other" and s.simulated else
                "own-waiting" if s.mode == "own" and not s.connected else s.mode)
        put(self.band_detail, text=s.detail or EXPLAIN.get(case, ""))
        own = s.mode == "own"
        if own != bool(self.switch_btn.winfo_manager()):
            if own:
                self.switch_btn.pack(fill="x", pady=(int(6 * self.k), 0))
            else:
                self.switch_btn.pack_forget()
            if self.laid_w:
                self.wrap_band()

    # ------------------------------------------------------------ leaving
    def ask_quit(self):
        """The window's X: ask when apps are still running."""
        if self.closing or self.asking_quit:
            return
        if self.busy:
            self.quit_after = True                      # as soon as the simulation switch is done
            return
        try:
            running = dict(self.launcher.running())
        except Exception:  # noqa: BLE001 - closing must always work
            running = {}
        if running:
            n = len(running)
            sessions = [self.title_of(key) for key, run in running.items()
                        if key in self.tiles and self.is_session(self.tiles[key].info, run)]
            text = f"Still running: {and_list([self.title_of(key) for key in running])}."
            if sessions:
                text += f"\n\n{and_list(sessions)} {'is' if len(sessions) == 1 else 'are'} in a session. " \
                        f"Closing now ends {'it' if len(sessions) == 1 else 'them'}."
            self.asking_quit = True
            try:
                yes = confirm(self, f"Close {n} running app{'s' if n > 1 else ''} and quit?", text,
                              "Close and quit", "Stay")
            finally:
                self.asking_quit = False
            if not yes or self.closing:
                return
        self.shut_down(quiet=not running)

    def shut_down(self, quiet=False):
        """Close the apps and let go of the band on a thread, then this window. quiet: nothing to wait for that
        the user needs to see, so the window goes at once."""
        if self.closing:
            return
        for w in list(self.winfo_children()):
            if isinstance(w, tk.Toplevel):
                w.destroy()
        self.say("closing…  the apps are being closed and the band is let go", BLUE)
        self.message_btn.pack_forget()
        self.closing = True
        for tile in self.tiles.values():
            for b in tile.buttons.values():
                b.enable(False)
        for b in (self.switch_btn, self.connect_btn, self.user_btn, *self.backs.values(),
                  *(card.open_btn for card in self.cards.values())):
            b.enable(False)
        if quiet:
            self.withdraw()

        def then(error):
            if error:
                print(f"xm20 home: while closing: {error}", file=sys.stderr)
            self.finish()
        self.in_background("closing…", self.launcher.close, then)

    def finish(self):
        self.closed = True
        for job in (self.timer, self.layout_job):
            if job:
                self.after_cancel(job)
        self.timer = self.layout_job = None
        self.destroy()


def main():
    launcher = core.Launcher(core.BandLink())
    problem = None
    try:
        if "--sim" in sys.argv:
            launcher.set_sim(True)
        else:
            launcher.band.start()
    except core.LauncherError as e:
        problem = str(e)
    app = HomeApp(launcher)
    if problem:
        app.say(problem)

    def interrupted(_signal, _frame):                   # Ctrl+C: the next tick closes everything, without asking
        app.interrupted = True
    signal.signal(signal.SIGINT, interrupted)
    try:
        app.mainloop()
    finally:
        if not app.closed:                              # the window went some other way: still close the apps
            launcher.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
