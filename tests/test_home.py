"""The home window (xm20/apps/home.py), against stand-ins for the launcher and the band: no app is started, no
band is looked for, and no window appears on the screen.

Run: python -m unittest tests.test_home
"""
import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import activity  # noqa: E402
from xm20.apps import home  # noqa: E402
from xm20.launcher import AppInfo, BandState, Ended, GROUPS, LauncherError, Running, Variant  # noqa: E402

WORK, SESSIONS, VIEWS = GROUPS
NOT_IN_SIM = "Not available in simulation: a made-up session would end up in a real person's training data."
APPS = (
    AppInfo("focus", "Focus", "How focused you are right now, with a timeline.", WORK,
            sim_note="Its made-up readings are still written to the focus log."),
    AppInfo("adapt", "Adaptive room", "Warms the screen and changes the sound when your focus stays low.", WORK,
            variants=(Variant("Demo", ("--demo",), uses_band=False),)),
    AppInfo("switch", "Clench switch", "Hold your jaw clenched for a second to go to the next tab.", WORK),
    AppInfo("breathe", "Breathing break", "Six slow breaths a minute for a few minutes. No band needed.", WORK,
            uses_band=False),
    AppInfo("collect", "Calibration", "Focus and relax in turns, so the band learns your own signal. 5 minutes.",
            SESSIONS, sim="blocked", sim_note=NOT_IN_SIM, records=True),
    AppInfo("collect1", "Letter calibration", "Another calibration, inside one letter task. 22 minutes.",
            SESSIONS, sim="blocked", sim_note=NOT_IN_SIM, records=True),
    AppInfo("nap", "Nap recorder", "Records a nap, marks when you fell asleep and wakes you.", SESSIONS,
            records=True, variants=(Variant("With live view", ("--live",)),
                                    Variant("Saved naps", ("--show",), uses_band=False))),
    AppInfo("viewer", "Signal viewer", "The live brain signal and its frequencies. Nothing is saved.", VIEWS),
    AppInfo("nap_viewer", "Sleep view", "The live signal with a sleep reading. Nothing is saved.", VIEWS),
    AppInfo("drone", "Focus drone", "Your focus as the height of a flying drone.", VIEWS),
    AppInfo("flappy", "Flappy bird", "A small game: clench your jaw to flap.", VIEWS),
)
GOOD = dict(mode="own", text="signal GOOD", level="good", connected=True, contact="good", band="C0:11:22:33:44:55",
            readers=0)


def week_of(*did):
    """A summary whose week has these recordings per day, Monday first; the third day is today."""
    days = tuple(activity.Day(date(2026, 12, 28) + timedelta(days=i), tuple(d), i == 2)
                 for i, d in enumerate(did + ((),) * (7 - len(did))))
    return activity.Summary(days, (
        activity.Recent("focus", "Focus", "81% focused", "47 min logged", "today"),
        activity.Recent("nap", "Nap", "", activity.WHERE["nap"], "")), "47 min of focus logged.")


class FakeBand:
    def __init__(self, **state):
        self.now, self.switched = BandState(**(state or GOOD)), 0

    def state(self):
        return self.now

    def switch_band(self):
        self.switched += 1


class FakeLauncher:
    """Follows the interface of xm20.launcher.Launcher; nothing is started."""

    def __init__(self, apps=APPS, sim=False, **band):
        self.info = {a.key: a for a in apps}
        self.band, self.sim, self.forced = FakeBand(**band), sim, False
        self.now, self.ended, self.calls, self.refuse, self.closed = {}, [], [], None, 0

    def sim_lock(self):
        if self.forced:
            return "Another hub is sharing a simulated band, so simulation stays on."
        return "Close the running apps first to change this." if self.now else None

    def set_sim(self, on):
        if self.sim_lock():
            raise LauncherError(self.sim_lock())
        self.sim = on
        self.band.now = BandState("sim", "Simulation", "idle") if on else BandState(**GOOD)

    def can_start(self, key, variant=None):
        if key in self.now:
            return False, "It is running already."
        info = self.info[key]
        v = next((v for v in info.variants if v.label == variant), None)
        if self.sim and info.sim == "blocked" and not (v and v.uses_band is False):
            return False, info.sim_note
        return True, ""

    def start(self, key, variant=None):
        self.calls.append(("start", key, variant))
        if self.refuse:
            raise LauncherError(self.refuse)
        ok, why = self.can_start(key, variant)
        if not ok:
            raise LauncherError(why)
        self.now[key] = Running(key, variant, self.sim, 1234, time.time())
        return self.now[key]

    def running(self):
        return dict(self.now)

    def show(self, key):
        self.calls.append(("show", key))
        return True

    def stop(self, key):
        self.calls.append(("stop", key))
        self.now[key].closing_since = time.time()

    def kill(self, key):
        self.calls.append(("kill", key))
        self.end(key, 1, asked=True, killed=True)

    def end(self, key, code=0, asked=False, killed=False, tail=()):
        run = self.now.pop(key)
        self.ended.append(Ended(key, run.label, code, 5.0, asked, killed, tail))

    def poll(self):
        out, self.ended = self.ended, []
        return out

    def close(self, wait_s=6.0):
        self.closed += 1
        self.now.clear()


def offscreen(app, w, h):
    """Really laid out, but far off the screen, without a frame, and never given the keyboard."""
    app.overrideredirect(True)
    app.geometry(f"{w}x{h}+-6000+-6000")
    app.state("normal")
    for _ in range(3):
        app.update()


class Case(unittest.TestCase):
    def make(self, **kwargs):
        self.launcher = FakeLauncher(**kwargs)
        self.who, self.people = ["Anna"], ["Anna", "ben", "user"]   # never the real data/profiles/current.txt
        self.did = {"Anna": week_of(["focus"], [], ["focus", "nap"])}      # never the real logs either
        self.app = home.HomeApp(self.launcher, apps=APPS, user=lambda: self.who[0], hidden=True,
                                people=lambda: list(self.people), set_user=lambda name: self.who.__setitem__(0, name),
                                activity=lambda user: self.did.get(user) or activity.summary(None))
        self.addCleanup(self.drop)
        return self.app

    def drop(self):
        if not self.app.closed:
            self.app.finish()

    def tick(self):
        """One turn of the timer, then what it asked Tk to do."""
        self.app.tick()
        self.app.update()

    def until(self, done, seconds=3.0):
        end = time.time() + seconds
        while not done() and time.time() < end:
            self.app.update()
            time.sleep(0.01)
        self.assertTrue(done())

    def tile(self, key):
        return self.app.tiles[key]

    def press(self, key, button):
        self.tile(key).buttons[button].invoke()

    def said(self):
        return self.app.message_lbl["text"] if self.app.message.winfo_manager() else ""


class TilesTest(Case):
    def test_groups_and_tiles_come_from_the_registry(self):
        app = self.make()
        self.assertEqual([(n, keys) for n, _f, keys in app.groups],
                         [(g, [a.key for a in APPS if a.group == g]) for g in GROUPS])
        nap = self.tile("nap")
        self.assertEqual((nap.title["text"], nap.blurb["text"]), (APPS[6].title, APPS[6].blurb))
        self.assertEqual([b["text"] for b in nap.buttons.values()], ["Start", "With live view", "Saved naps"])
        self.assertIn("Anna", app.user_btn["text"])

    def test_start_run_and_clean_end(self):
        self.make()
        self.press("focus", "start")
        self.assertEqual(self.launcher.calls, [("start", "focus", None)])
        self.launcher.now["focus"].started -= 3725
        self.tick()
        tile = self.tile("focus")
        self.assertEqual(tile.state["text"], "Running 1:02:05")
        self.assertEqual(list(tile.buttons), ["show", "stop"])
        self.press("focus", "show")
        self.press("focus", "stop")                     # not a session: closes without a question
        self.assertEqual(self.launcher.calls[1:], [("show", "focus"), ("stop", "focus")])
        self.assertEqual(tile.state["text"], "closing…")
        self.launcher.end("focus", 1, asked=True)
        self.tick()
        self.assertEqual((tile.state["text"], list(tile.buttons)), ("", ["start"]))

    def test_variant_is_started_and_named(self):
        self.make()
        self.press("nap", "start Saved naps")
        self.assertEqual(self.launcher.calls, [("start", "nap", "Saved naps")])
        self.assertIn("Saved naps", self.tile("nap").state["text"])
        with mock.patch.object(home, "confirm") as ask:         # it only looks at old naps
            self.press("nap", "stop")
        ask.assert_not_called()

    def test_demo_without_a_window_does_not_alarm(self):
        self.make()
        self.press("adapt", "start Demo")
        tile = self.tile("adapt")
        self.assertEqual(list(tile.buttons), ["stop"])          # nothing to show
        self.assertIn("ends by itself", tile.state["text"])
        self.press("adapt", "stop")
        self.launcher.now["adapt"].closing_since -= 60
        self.tick()
        self.assertIn("ends by itself", tile.state["text"])
        self.assertEqual(list(tile.buttons), ["kill"])

    def test_second_click_of_a_double_click_does_not_close(self):
        self.make()
        offscreen(self.app, 1000, 700)
        self.app.open_page(WORK)
        patch = mock.patch.object(home, "DOUBLE_CLICK_S", 60)       # however slow this computer is
        patch.start()
        self.press("focus", "start")
        close = self.tile("focus").buttons["stop"]
        self.app.update()
        self.assertTrue(close.winfo_ismapped())

        def click():
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                close.event_generate(event, x=5, y=5)
        click()
        self.assertNotIn(("stop", "focus"), self.launcher.calls)
        patch.stop()
        time.sleep(home.DOUBLE_CLICK_S + 0.05)
        click()
        self.assertIn(("stop", "focus"), self.launcher.calls)

    def test_band_not_ready_yet_is_no_error_and_passes(self):
        self.make()
        wait = "Still getting the band ready. Try again in a moment."
        with mock.patch.object(self.launcher, "can_start", return_value=(False, wait)):
            self.tick()
            self.assertEqual((self.tile("focus").note["text"], self.said()), ("", ""))
            self.press("focus", "start")
            self.assertEqual(self.said(), wait)
        self.press("focus", "start")
        self.assertIn("Running", self.tile("focus").state["text"])
        self.assertEqual(self.said(), "")

    def test_closing_a_session_asks(self):
        self.make()
        self.press("collect", "start")
        with mock.patch.object(home, "confirm", return_value=False) as ask:
            self.press("collect", "stop")
        self.assertIn("This ends the session. Close it?", ask.call_args.args)
        self.assertNotIn(("stop", "collect"), self.launcher.calls)
        with mock.patch.object(home, "confirm", return_value=True):
            self.press("collect", "stop")
        self.assertIn(("stop", "collect"), self.launcher.calls)

    def test_app_that_ended_while_the_question_was_open(self):
        self.make()
        self.press("collect", "start")

        def answer(*_a):
            self.launcher.end("collect")
            return True
        with mock.patch.object(home, "confirm", side_effect=answer):
            self.press("collect", "stop")
        self.assertNotIn(("stop", "collect"), self.launcher.calls)
        self.assertEqual(self.said(), "")

    def test_not_responding_offers_force_close(self):
        self.make()
        self.press("drone", "start")
        self.press("drone", "stop")
        self.launcher.now["drone"].closing_since -= 60
        self.tick()
        self.assertIn("Not responding", self.tile("drone").state["text"])
        with mock.patch.object(home, "confirm", return_value=True) as ask:
            self.press("drone", "kill")
        self.assertIn("not saved", ask.call_args.args[2])
        self.assertIn(("kill", "drone"), self.launcher.calls)
        self.assertEqual(self.tile("drone").state["text"], "")

    def test_failure_stays_until_dismissed_or_started_again(self):
        app = self.make()
        self.press("viewer", "start")
        self.launcher.end("viewer", 1, tail=("loading", "ValueError: no signal"))
        self.tick()
        self.tick()
        tile = self.tile("viewer")
        self.assertIn("stopped with an error", tile.state["text"])
        self.press("viewer", "tail")
        view = app.output_view
        self.assertEqual(view.text.get("1.0", "end-1c"), "loading\nValueError: no signal")
        self.assertEqual(str(view.text["state"]), "disabled")
        with mock.patch.object(view, "clipboard_clear"), mock.patch.object(view, "clipboard_append") as copied:
            view.copy_btn.invoke()                      # the user's own clipboard is left alone
        copied.assert_called_once_with("loading\nValueError: no signal")
        view.destroy()
        self.press("viewer", "dismiss")
        self.assertEqual(tile.state["text"], "")
        self.press("viewer", "start")
        self.launcher.end("viewer", 1)
        self.tick()
        self.press("viewer", "start")
        self.assertIn("Running", tile.state["text"])
        self.launcher.end("viewer", 0)
        self.tick()
        self.assertEqual(tile.state["text"], "")

    def test_nothing_is_touched_when_nothing_changed(self):
        self.make()
        self.tick()
        with mock.patch.object(tk.Label, "configure") as labels, mock.patch.object(tk.Button, "configure") as buttons:
            self.app.refresh()
        labels.assert_not_called()
        buttons.assert_not_called()


class SimulationTest(Case):
    def test_blocked_tile_says_why_and_does_not_start(self):
        self.make(sim=True, mode="sim", text="Simulation", level="idle")
        tile = self.tile("collect")
        self.assertEqual(tile.note["text"], NOT_IN_SIM)
        self.assertTrue(tile.note.winfo_manager())
        self.press("collect", "start")
        self.assertEqual(self.launcher.calls, [])
        self.assertEqual(self.tile("focus").note["text"], APPS[0].sim_note)
        self.press("focus", "start")
        self.assertIn("simulation", self.tile("focus").state["text"])

    def test_switch_on_and_off(self):
        app = self.make()
        self.assertFalse(app.banner.winfo_manager())
        app.sim_btn.invoke()
        self.until(lambda: app.sim)
        self.assertTrue(app.banner.winfo_manager())
        self.assertEqual(app.title(), "XM20 (simulation)")
        app.sim_btn.invoke()
        self.until(lambda: not app.sim)
        self.assertFalse(app.banner.winfo_manager())
        self.assertEqual(app.title(), "XM20")
        self.assertEqual(self.tile("collect").note["text"], "")

    def test_locked_switch_shows_the_sentence(self):
        app = self.make()
        self.press("focus", "start")
        self.assertEqual(app.lock_lbl["text"], "Close the running apps first to change this.")
        app.sim_btn.invoke()
        self.assertFalse(self.launcher.sim or app.busy)
        self.assertEqual(self.said(), "Close the running apps first to change this.")

    def test_simulation_forced_by_another_hub(self):
        app = self.make()
        self.launcher.sim = self.launcher.forced = True
        self.launcher.band.now = BandState("other", "signal GOOD", "good", True, simulated=True)
        self.tick()
        self.assertTrue(app.banner.winfo_manager())
        self.assertIn("simulated band", app.band_detail["text"])
        self.assertIn("simulation stays on", app.lock_lbl["text"])


class BandTest(Case):
    def test_each_mode_has_its_sentence(self):
        app = self.make()
        for mode, words in (("own", "This window holds the band"), ("other", "Another XM20 hub"),
                            ("sim", "its own fake signal"), ("off", "not looking")):
            self.launcher.band.now = BandState(mode, f"text of {mode}", "idle", connected=True)
            self.tick()
            self.assertEqual(app.band_text["text"], f"text of {mode}")
            self.assertIn(words, app.band_detail["text"])
            self.assertEqual(bool(app.switch_btn.winfo_manager()), mode == "own")

    def test_colour_address_and_readers(self):
        app = self.make()
        self.assertEqual(app.band_text["fg"], home.GREEN)
        self.launcher.band.now = BandState(**{**GOOD, "level": "weak", "readers": 2, "detail": "Move it a little."})
        self.tick()
        self.assertEqual(app.band_text["fg"], home.ORANGE)
        self.assertEqual(app.band_meta["text"], "Band C0:11:22:33:44:55  ·  2 apps are reading it")
        self.assertEqual(app.band_detail["text"], "Move it a little.")
        self.launcher.band.now = BandState("own", "NOT CONNECTED", "bad", seeking="C0:11", in_range=(("A", -60, True),))
        self.tick()
        self.assertEqual(app.band_meta["text"], "Looking for band C0:11  ·  1 band in range")
        self.assertIn("Switch the band on", app.band_detail["text"])

    def test_switch_band_asks_first(self):
        self.make()
        for yes in (False, True):
            with mock.patch.object(home, "confirm", return_value=yes):
                self.app.switch_btn.invoke()
            self.assertEqual(self.launcher.band.switched, int(yes))


class ErrorsTest(Case):
    def test_refused_start_is_shown_and_the_timer_goes_on(self):
        self.make()
        self.launcher.refuse = "The app could not be started."
        self.press("focus", "start")
        self.assertEqual(self.said(), "The app could not be started.")
        self.launcher.refuse = None
        self.launcher.now["drone"] = Running("drone", None, False, 1, time.time())
        self.tick()
        self.assertIn("Running", self.tile("drone").state["text"])
        self.assertIsNotNone(self.app.timer)
        self.app.clear_message()
        self.assertEqual(self.said(), "")

    def test_unexpected_error_does_not_stop_the_timer(self):
        self.make()
        with mock.patch.object(self.launcher, "poll", side_effect=ValueError("odd")), mock.patch("sys.stderr"):
            self.tick()
        self.assertIn("Something went wrong", self.said())
        self.assertNotIn("ValueError", self.said())
        self.assertIsNotNone(self.app.timer)


class QuitTest(Case):
    def test_quit_with_running_apps_asks_and_names_them(self):
        app = self.make()
        self.press("focus", "start")
        self.press("collect", "start")
        with mock.patch.object(home, "confirm", return_value=False) as ask:
            app.ask_quit()
        self.assertEqual(ask.call_args.args[1], "Close 2 running apps and quit?")
        self.assertIn("Focus and Calibration", ask.call_args.args[2])
        self.assertIn("Calibration is in a session", ask.call_args.args[2])
        self.assertFalse(self.launcher.closed or app.closing)
        with mock.patch.object(home, "confirm", return_value=True):
            app.ask_quit()
        self.assertIn("closing…", self.said())
        self.until(lambda: app.closed)
        self.assertEqual(self.launcher.closed, 1)

    def test_quit_with_nothing_running_does_not_ask(self):
        app = self.make()
        with mock.patch.object(home, "confirm") as ask:
            app.ask_quit()
            self.until(lambda: app.closed)
        ask.assert_not_called()
        self.assertEqual(self.launcher.closed, 1)

    def test_ctrl_c_closes_without_a_question(self):
        app = self.make()
        self.press("focus", "start")
        app.interrupted = True
        with mock.patch.object(home, "confirm") as ask:
            app.tick()
            self.until(lambda: app.closed)
        ask.assert_not_called()
        self.assertEqual(self.launcher.closed, 1)


class LayoutTest(Case):
    def test_column_count(self):
        w = home.TILE_W + home.GAP
        self.assertEqual([home.columns_for(x * w) for x in (0.5, 1, 1.9, 2, 3, 4, 9)], [1, 1, 1, 2, 3, 4, 4])
        self.assertEqual(home.columns_for(3 * w, 1.5), 2)

    def test_reflow_equal_tiles_and_nothing_cut_off(self):
        app = self.make()
        k = app.k
        for width, columns in ((1000, 3), (700, 2), (430, 1)):
            app.open_page()
            offscreen(app, int(width * k), int(560 * k))
            self.assertEqual(app.columns, columns, width)
            cards = list(app.cards.values())            # side by side while three tiles would fit, else stacked
            self.assertEqual(len({c.winfo_rooty() for c in cards}), 1 if columns >= 3 else 3, width)
            self.assertLessEqual(max(c.winfo_width() for c in cards) - min(c.winfo_width() for c in cards), 2)
            for c in cards:
                self.assertGreaterEqual(c.winfo_height(), c.winfo_reqheight())
                self.assertLessEqual(c.winfo_rootx() + c.winfo_width(),
                                     app.canvas.winfo_rootx() + app.canvas.winfo_width())
            heights = set()
            for name, _frame, keys in app.groups:
                app.open_page(name)
                app.update()
                tiles = [app.tiles[key] for key in keys]
                heights |= {t.winfo_height() for t in tiles}
                self.assertLessEqual(max(t.winfo_width() for t in tiles) - min(t.winfo_width() for t in tiles), 2)
                for t in tiles:
                    self.assertGreaterEqual(t.winfo_height(), t.winfo_reqheight())
                    for b in t.buttons.values():
                        self.assertLessEqual(b.winfo_rootx() + b.winfo_width(), t.winfo_rootx() + t.winfo_width())
            self.assertEqual(len(heights), 1)           # the same on every page
            if columns == 1:                            # the last page is longer than the window
                self.assertGreater(app.grid_frame.winfo_height(), app.canvas.winfo_height())
            app.into_view(app.tiles["flappy"])          # what Tab does on its way there
            app.update()
            low = app.tiles["flappy"]
            self.assertLessEqual(low.winfo_rooty() + low.winfo_height(),
                                 app.canvas.winfo_rooty() + app.canvas.winfo_height())

    def test_tab_order_follows_the_screen(self):
        app = self.make()
        offscreen(app, int(1000 * app.k), int(700 * app.k))
        order, w = [], app.sim_btn
        for _ in range(30):
            w = w.tk_focusNext()
            if w is app.sim_btn:
                break
            order.append(w)
        opens = [card.open_btn for card in app.cards.values()]
        self.assertEqual(order, [app.connect_btn, app.switch_btn, *opens, app.user_btn])
        app.open_page(SESSIONS)                         # on a page: Home first, then the tiles as they lie
        app.update()
        order, w = [], app.switch_btn
        for _ in range(30):
            w = w.tk_focusNext()
            if w is app.user_btn:
                break
            order.append(w)
        starts = [app.tiles[a.key].buttons["start"] for a in APPS if a.group == SESSIONS]
        self.assertIs(order[0], app.backs[SESSIONS])
        self.assertEqual([w for w in order if w in starts], starts)
        self.assertFalse([w for w in order if w in opens])


class PagesTest(Case):
    def test_a_card_opens_its_page_and_home_leads_back(self):
        app = self.make()
        offscreen(app, 1000, 700)
        self.assertIsNone(app.page)
        self.assertEqual(list(app.cards), list(GROUPS))
        self.assertTrue(app.home_page.winfo_ismapped())
        self.assertFalse(self.tile("nap").winfo_ismapped())
        self.assertEqual(app.cards[SESSIONS].apps["text"].split("\n"), [a.title for a in APPS if a.group == SESSIONS])
        app.cards[SESSIONS].open_btn.invoke()
        app.update()
        self.assertEqual(app.page, SESSIONS)
        self.assertFalse(app.home_page.winfo_ismapped())
        self.assertTrue(self.tile("nap").winfo_ismapped())
        self.assertFalse(self.tile("focus").winfo_ismapped())
        app.backs[SESSIONS].invoke()
        app.update()
        self.assertIsNone(app.page)
        self.assertTrue(app.home_page.winfo_ismapped())
        app.cards[VIEWS].event_generate("<Button-1>", x=5, y=5)     # the whole card can be clicked
        app.update()
        self.assertEqual(app.page, VIEWS)
        app.open_page("no such page")
        self.assertIsNone(app.page)

    def test_escape_first_dismisses_the_message_then_goes_home(self):
        app = self.make()
        offscreen(app, 1000, 700)
        app.open_page(WORK)
        app.say("Something to read.")
        app.on_escape()
        self.assertEqual((self.said(), app.page), ("", WORK))
        app.on_escape()
        self.assertIsNone(app.page)

    def test_a_card_says_what_runs_and_what_failed(self):
        app = self.make()
        card = app.cards[SESSIONS]
        self.assertEqual(card.state["text"], "")
        self.launcher.start("nap")
        self.launcher.start("collect")
        self.tick()
        self.assertEqual((card.state["text"], card.state["fg"]), ("Running: Calibration and Nap recorder", home.GREEN))
        self.assertEqual(app.cards[WORK].state["text"], "")
        self.launcher.end("nap", 1, tail=("RuntimeError: no sound",))
        self.tick()
        self.assertEqual((card.state["text"], card.state["fg"]), ("Nap recorder stopped with an error", home.RED))
        self.tile("nap").dismiss()
        self.assertEqual(card.state["text"], "Running: Calibration")
        self.launcher.end("collect")
        self.tick()
        self.assertEqual(card.state["text"], "")


class WeekTest(Case):
    def test_the_week_and_the_recent_figures_of_the_person(self):
        app = self.make()
        self.assertEqual(app.week_card.looks, ["done", "none", "done-today", "none", "none", "none", "none"])
        self.assertEqual(app.week_card.line["text"], "47 min of focus logged.")
        focus, nap = app.recents["focus"], app.recents["nap"]
        self.assertEqual((focus.value["text"], focus.detail["text"], focus.when["text"]),
                         ("81% focused", "47 min logged", "today"))
        self.assertEqual(focus["bg"], home.RECENT_FILL["focus"])
        self.assertEqual((nap.value["text"], nap["bg"]), ("Nothing yet", home.PANEL))
        self.assertIn("Sessions", nap.detail["text"])
        self.assertEqual(app.recents["collect"].value["text"], "Nothing yet")      # not in the summary: as built

    def test_another_person_and_a_log_that_grew(self):
        app = self.make()
        with mock.patch.object(home, "pick_person", return_value="ben"):
            app.user_btn.invoke()
        self.assertEqual(app.week_card.looks, ["none", "none", "none-today", "none", "none", "none", "none"])
        self.assertEqual(app.recents["focus"].value["text"], "Nothing yet")
        self.did["ben"] = week_of([], ["nap"])
        self.tick()
        self.assertEqual(app.week_card.looks[1], "none")            # read again only now and then
        app.activity_read = 0.0
        self.tick()
        self.assertEqual(app.week_card.looks[1], "done")

    def test_what_cannot_be_read_leaves_the_window_as_it_was(self):
        app = self.make()
        app.read_activity = mock.Mock(side_effect=ValueError("a broken file"))
        app.activity_read = 0.0
        with mock.patch("sys.stderr"):
            self.tick()
        self.assertEqual(app.week_card.looks[0], "done")
        self.assertEqual(self.said(), "")

    def test_the_cards_are_round_and_follow_their_colour(self):
        app = self.make()
        self.assertEqual(app.tiles["focus"].corners.now, (home.PANEL, None))
        self.launcher.start("focus")
        self.tick()
        self.assertEqual(app.tiles["focus"].corners.now, (home.PANEL, home.GREEN))
        self.assertEqual(app.cards[WORK].corners.now, (home.PANEL, home.GREEN))
        app.cards[WORK].hover(True)
        self.assertEqual(app.cards[WORK].corners.now, (home.CARD_HOVER, home.GREEN))
        self.assertEqual(app.band_corners.now, (home.PANEL, home.GREEN))


class PersonTest(Case):
    def test_the_button_changes_the_person(self):
        app = self.make()
        self.assertIn("Anna", app.user_btn["text"])
        with mock.patch.object(home, "pick_person", return_value=None) as ask:
            app.user_btn.invoke()
        self.assertEqual(ask.call_args.args[1:], (["Anna", "ben"], "Anna"))     # never the shared "user"
        self.assertEqual(self.who, ["Anna"])
        with mock.patch.object(home, "pick_person", return_value="ben"):
            app.user_btn.invoke()
        self.assertEqual(self.who, ["ben"])
        self.assertIn("ben", app.user_btn["text"])
        self.assertNotIn("Anna", app.user_btn["text"])

    def test_nobody_yet_and_a_name_that_cannot_be_saved(self):
        app = self.make()
        self.who[0] = None
        app.user_read = 0.0
        self.tick()
        self.assertIn("Choose a person", app.user_btn["text"])
        app.set_user = mock.Mock(side_effect=OSError("the disk is full"))
        with mock.patch.object(home, "pick_person", return_value="ben"):
            app.change_person()
        self.assertIn("could not be saved", self.said())
        self.assertIsNone(self.who[0])

    def test_the_question(self):
        app = self.make()
        offscreen(app, 800, 600)

        def answer(press):
            def go():
                win = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
                press(win)
            app.after(30, go)
            return home.pick_person(app, ["Anna", "ben"], "Anna")

        def typed(text):
            def press(win):
                win.entry.insert(0, text)
                win.use.invoke()
                if win.winfo_exists():                  # refused: it says why and stays open
                    self.assertIn("Type a name", win.hint["text"])
                    win.destroy()
            return press
        self.assertEqual(answer(lambda w: w.people["ben"].invoke()), "ben")
        self.assertIsNone(answer(lambda w: w.destroy()))
        self.assertEqual(answer(typed("  Carla B ")), "Carla_B")
        for refused in ("", "   ", "user", "!!!"):
            self.assertIsNone(answer(typed(refused)), refused)

    def test_the_known_people_are_read_from_the_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            focus, models = os.path.join(tmp, "focus"), os.path.join(tmp, "models")
            for folder in (os.path.join(focus, "ben"), os.path.join(focus, "user"), models):
                os.makedirs(folder)
            for name in ("sessions.csv", ):
                open(os.path.join(focus, name), "w").close()
            for name in ("Anna_focus.json", "Anna_focus.joblib", "user_focus.json"):
                open(os.path.join(models, name), "w").close()
            with mock.patch.object(home.paths, "FOCUS_DATA_DIR", focus), \
                    mock.patch.object(home.paths, "MODEL_DIR", models), \
                    mock.patch.object(home, "current_user", return_value="Zed"):
                self.assertEqual(home.known_people(), ["Anna", "ben", "Zed"])
            with mock.patch.object(home.paths, "FOCUS_DATA_DIR", os.path.join(tmp, "none")), \
                    mock.patch.object(home.paths, "MODEL_DIR", os.path.join(tmp, "none")), \
                    mock.patch.object(home, "current_user", return_value=None):
                self.assertEqual(home.known_people(), [])


class ConnectTest(Case):
    def test_connect_opens_the_viewer(self):
        app = self.make(mode="own", text="NOT CONNECTED", level="bad", seeking="C0:11")
        self.assertEqual(app.connect_btn["text"], "Connect")
        self.assertIn("Connect opens the viewer", app.band_detail["text"])
        app.connect_btn.invoke()
        self.assertEqual(self.launcher.calls, [("start", "viewer", None)])
        self.assertEqual(app.connect_btn["text"], "Show viewer")
        self.assertIn("Running", self.tile("viewer").state["text"])
        app.connect_btn.invoke()                        # running already: brought to the front, not started twice
        self.assertEqual(self.launcher.calls[-1], ("show", "viewer"))
        self.launcher.end("viewer")
        self.launcher.band.now = BandState(**GOOD)
        self.tick()
        self.assertEqual(app.connect_btn["text"], "Open viewer")

    def test_in_simulation_and_when_it_is_refused(self):
        app = self.make(sim=True, mode="sim", text="SIMULATION", level="idle")
        self.assertEqual(app.connect_btn["text"], "Open viewer")
        self.launcher.refuse = "Still getting the band ready. Try again in a moment."
        app.connect_btn.invoke()
        self.assertIn("Still getting the band ready", self.said())
        self.assertEqual(app.connect_btn["text"], "Open viewer")

    def test_no_viewer_no_button(self):
        self.launcher = FakeLauncher(apps=APPS[:3])
        self.app = home.HomeApp(self.launcher, apps=APPS[:3], user=lambda: "Anna", hidden=True, people=list,
                                set_user=lambda name: None, activity=lambda user: activity.summary(None))
        self.addCleanup(self.drop)
        self.assertFalse(self.app.connect_btn.winfo_manager())
        self.app.connect()
        self.assertEqual(self.launcher.calls, [])


class ConfirmTest(Case):
    def test_only_the_named_button_means_yes(self):
        app = self.make()
        offscreen(app, 800, 600)

        def answer(press):
            def go():
                win = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
                press(win)
            app.after(30, go)
            return home.confirm(app, "Close it?", "Sure?", "Close it")
        self.assertTrue(answer(lambda w: w.yes.invoke()))
        self.assertFalse(answer(lambda w: w.destroy()))


if __name__ == "__main__":
    unittest.main()
