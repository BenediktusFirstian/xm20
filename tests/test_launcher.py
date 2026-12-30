"""The home window's engine: the list of apps, the shared band, and starting and closing programs. No Bluetooth is
touched (every hub here shares a simulated band on a free port) and no real app is started: small dummy programs
stand in for them, with their windows off-screen.

    python -m unittest tests.test_launcher
"""
import asyncio
import dataclasses
import importlib.util
import os
import sys
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_hub import free_port, wait_for
from xm20 import cli, launcher
from xm20 import stream as st
from xm20.apps.hub import Hub
from xm20.launcher import APPS, BandLink, BandState, Launcher, LauncherError, Running

PRINTS = "print('one → two'); print('done')"
FAILS = "import sys; print('about to fail'); sys.exit('no such → thing')"
WAITS = "import time; print('ready'); time.sleep(60)"
WINDOW = """
import tkinter as tk
root = tk.Tk()
root.geometry("200x100+-4000+-4000")
def close():
    print("closing")
    {on_close}
root.protocol("WM_DELETE_WINDOW", close)
root.update()
print("ready")
root.after(60000, root.destroy)
root.mainloop()
print("cleaned up")
"""
CLOSES = WINDOW.format(on_close="root.destroy()")
REFUSES = WINDOW.format(on_close="pass")
WINDOWS = sys.platform == "win32"


def sim_hub(port):
    return Hub(sim=True, port=port, quiet=True)


class FakeBand:
    """A BandLink that holds nothing, for the tests that are about the programs."""
    port = 47999

    def __init__(self):
        self.now = BandState("own", "", "good")
        self.calls = []

    def state(self):
        return self.now

    def start(self):
        self.calls.append("start")

    def stop(self, wait=True):
        self.calls.append("stop")


class TheList(unittest.TestCase):
    def test_every_app_has_a_tile(self):
        self.assertEqual({a.key for a in APPS}, set(cli.APPS) - {"hub", "home"})
        self.assertEqual(len(APPS), len({a.key for a in APPS}))
        for a in APPS:
            self.assertIn(a.group, launcher.GROUPS)
            self.assertTrue(a.title and a.blurb)
            self.assertIs(launcher.app(a.key), a)
        with self.assertRaises(KeyError):
            launcher.app("hub")

    def test_the_flags_exist(self):
        for a in APPS:
            with open(importlib.util.find_spec(cli.APPS[a.key][0]).origin, encoding="utf-8") as fh:
                source = fh.read()
            flags = [f for v in a.variants for f in v.args] + (["--sim"] if a.uses_band and a.sim == "ok" else [])
            for flag in flags:
                self.assertTrue(f'"{flag}" in sys.argv' in source or f'add_argument("{flag}"' in source
                                # collect1 is built on collect and takes its --sim from there
                                or (flag == "--sim" and "from xm20.apps.focus_collect import CollectApp, SIM" in source),
                                (a.key, flag))

    def test_what_is_saved_in_simulation_is_said_on_the_tile(self):
        self.assertEqual({a.key for a in APPS if a.sim == "blocked"}, set())    # training leaves simulated sessions out
        self.assertEqual({a.key for a in APPS if a.records}, {"collect", "collect1", "nap"})
        self.assertTrue(all(a.sim_note for a in APPS if a.sim == "blocked" or a.records))


class Commands(unittest.TestCase):
    def setUp(self):
        self.band = FakeBand()
        self.launcher = Launcher(self.band, python="py")

    def test_argv(self):
        base = ["py", "-u", "-m", "xm20"]
        argv = self.launcher.argv
        self.assertEqual(argv("focus"), base + ["focus"])
        self.assertEqual(argv("nap", "Saved naps"), base + ["nap", "--show"])
        self.launcher.set_sim(True)
        self.assertEqual(self.band.calls, ["stop"])
        self.assertEqual(argv("focus"), base + ["focus", "--sim"])
        self.assertEqual(argv("switch", "Dry run"), base + ["switch", "--dry-run", "--sim"])
        self.assertEqual(argv("breathe"), base + ["breathe"])
        self.assertEqual(argv("nap", "Saved naps"), base + ["nap", "--show"])
        self.assertEqual(argv("adapt", "Demo"), base + ["adapt", "--demo"])
        self.launcher.set_sim(False)
        self.assertEqual(self.band.calls, ["stop", "start"])
        self.assertEqual(argv("focus"), base + ["focus"])
        with self.assertRaises(KeyError):
            argv("nap", "no such button")

    def test_collecting_in_simulation_is_started_with_sim(self):
        self.launcher.set_sim(True)
        for key in ("collect", "collect1"):
            self.assertEqual(self.launcher.can_start(key), (True, ""))
            self.assertEqual(self.launcher.argv(key)[-2:], [key, "--sim"])

    def test_an_app_marked_blocked_is_refused_in_simulation(self):
        blocked = dataclasses.replace(launcher.app("drone"), sim="blocked", sim_note="Not in simulation.")
        with unittest.mock.patch.dict(launcher._BY_KEY, {"drone": blocked}):
            self.assertEqual(self.launcher.can_start("drone"), (True, ""))
            self.launcher.set_sim(True)
            self.assertEqual(self.launcher.can_start("drone"), (False, "Not in simulation."))
            with self.assertRaises(LauncherError) as e:
                self.launcher.start("drone")
            self.assertEqual(str(e.exception), "Not in simulation.")

    def test_nothing_reads_the_band_before_it_is_known_whose_it_is(self):
        self.band.settled = False
        self.assertFalse(self.launcher.can_start("collect")[0])
        self.assertTrue(self.launcher.can_start("breathe")[0])

    def test_a_simulated_band_elsewhere_forces_simulation(self):
        self.band.now = BandState("other", "", "idle", simulated=True)
        self.assertTrue(self.launcher.sim)
        self.assertIn("simulated", self.launcher.sim_lock())
        self.assertIn("--sim", self.launcher.argv("focus"))
        self.assertIn("--sim", self.launcher.argv("collect"))   # never that band taken for a real one
        with self.assertRaises(LauncherError):
            self.launcher.set_sim(False)


class Programs(unittest.TestCase):
    def setUp(self):
        self.band = FakeBand()
        self.code = {}                      # key -> what the dummy runs
        self.asked = []
        self.launcher = Launcher(self.band, command=self.command)
        self.addCleanup(self.end_all)

    def command(self, info, variant, sim):
        self.asked.append((info.key, variant.args if variant else (), sim))
        code = "" if variant and "--reset-screen" in variant.args else self.code.get(info.key, WAITS)
        return [sys.executable, "-u", "-c", code]

    def end_all(self):
        for child in self.launcher._apps.values():
            child.proc.kill()
            child.proc.wait(5)
            child.reader.join(5)

    def begin(self, key, code, variant=None):
        """Start a dummy and wait until it says it is ready."""
        self.code[key] = code
        running = self.launcher.start(key, variant)
        self.assertTrue(wait_for(lambda: "ready" in running.output, 15), list(running.output))
        return running

    def ended(self, seconds=15):
        out = []
        wait_for(lambda: out.extend(self.launcher.poll()) or out, seconds)
        self.assertEqual(len(out), 1)
        return out[0]

    def test_output_is_kept_and_handed_over(self):
        self.code["viewer"] = PRINTS
        running = self.launcher.start("viewer")
        self.assertEqual((running.key, running.label, running.sim), ("viewer", None, False))
        e = self.ended()
        self.assertEqual(e.tail, ("one → two", "done"))
        self.assertEqual((e.key, e.returncode, e.asked, e.killed, e.failed), ("viewer", 0, False, False, False))
        self.assertEqual(self.launcher.running(), {})
        self.assertEqual(self.launcher.poll(), [])

    def test_a_crash_is_a_failure_with_its_last_words(self):
        self.code["flappy"] = FAILS
        self.launcher.start("flappy")
        e = self.ended()
        self.assertTrue(e.failed)
        self.assertEqual(e.returncode, 1)
        self.assertEqual(sorted(e.tail), ["about to fail", "no such → thing"])

    def test_children_get_the_hub_port_and_the_repository(self):
        self.code["viewer"] = "import os; print(os.environ['XM20_HUB_PORT']); print(os.path.isdir('xm20'))"
        self.launcher.start("viewer")
        self.assertEqual(self.ended().tail, ("47999", "True"))

    def test_a_program_that_cannot_start(self):
        with unittest.mock.patch.object(self.launcher, "command", lambda *a: ["no-such-program-xm20"]):
            with self.assertRaises(LauncherError):
                self.launcher.start("viewer")
        self.assertEqual(self.launcher.running(), {})

    def test_one_of_each_and_simulation_waits(self):
        running = self.begin("nap", WAITS, "Saved naps")
        self.assertEqual(running.label, "Saved naps")
        self.assertIs(self.launcher.running()["nap"], running)
        with self.assertRaises(LauncherError) as e:
            self.launcher.start("nap")
        self.assertIn("already running", str(e.exception))
        self.assertTrue(self.launcher.can_start("viewer")[0])
        self.assertIn("lose the running apps", self.launcher.sim_lock())
        with self.assertRaises(LauncherError):
            self.launcher.set_sim(True)
        self.assertFalse(self.launcher.sim)
        self.launcher.kill("nap")
        e = self.ended()
        self.assertEqual((e.label, e.asked, e.killed, e.failed), ("Saved naps", True, True, False))
        self.assertIsNone(self.launcher.sim_lock())
        self.launcher.set_sim(True)
        self.assertTrue(self.begin("nap", WAITS).sim)

    @unittest.skipUnless(WINDOWS, "window messages")
    def test_stop_is_a_click_on_the_x(self):
        running = self.begin("focus", CLOSES)
        self.assertIsNone(running.closing_since)
        with unittest.mock.patch.object(launcher._win().user32, "SetForegroundWindow") as front:
            self.assertTrue(self.launcher.show("focus"))
            front.assert_called_once()
        self.launcher.stop("focus")
        self.assertIsNotNone(running.closing_since)
        e = self.ended()
        self.assertEqual(e.tail, ("ready", "closing", "cleaned up"))
        self.assertEqual((e.returncode, e.asked, e.killed), (0, True, False))
        self.assertFalse(self.launcher.show("focus"))

    @unittest.skipUnless(WINDOWS, "window messages")
    def test_stop_before_the_window_is_there(self):
        self.code["focus"] = CLOSES
        self.launcher.start("focus")
        self.launcher.stop("focus")
        self.assertFalse(self.launcher.show("focus"))
        e = self.ended()
        self.assertIn("cleaned up", e.tail)
        self.assertFalse(e.killed)

    @unittest.skipUnless(WINDOWS, "window messages")
    def test_an_app_that_ignores_it_can_be_killed(self):
        running = self.begin("adapt", REFUSES)
        self.launcher.stop("adapt")
        self.assertTrue(wait_for(lambda: "closing" in running.output, 10))
        self.assertEqual(self.launcher.poll(), [])
        self.assertFalse(running.not_responding)
        running.closing_since -= launcher.CLOSE_WAIT_S + 1
        self.assertTrue(running.not_responding)
        with unittest.mock.patch.object(launcher, "_screen_left_changed", return_value=True):
            self.launcher.kill("adapt")
            e = self.ended()
            self.assertEqual((e.asked, e.killed, e.failed), (True, True, False))
            self.assertNotIn("cleaned up", e.tail)
            self.launcher.close()                               # waits for the reset of the screen's colours
        self.assertEqual(self.asked[-1], ("adapt", ("--reset-screen",), False))

    @unittest.skipUnless(WINDOWS, "window messages")
    def test_a_killed_adapt_that_never_changed_the_screen_gets_no_reset(self):
        self.begin("adapt", REFUSES)
        with unittest.mock.patch.object(launcher, "_screen_left_changed", return_value=False):
            self.launcher.kill("adapt")
            self.ended()
            self.launcher.close()
        self.assertNotIn(("adapt", ("--reset-screen",), False), self.asked)

    @unittest.skipUnless(WINDOWS, "window messages")
    def test_windows_of_a_child_process_count(self):
        """In a virtual environment python.exe only starts the real Python, which then owns the window."""
        running = self.begin("viewer", f"import subprocess, sys; "
                                       f"subprocess.run([sys.executable, '-u', '-c', {CLOSES!r}])")
        self.assertTrue(launcher._descendants(running))
        # a program older than the app is not its child, whatever Windows says: process ids are reused
        later = Running("viewer", None, False, running.pid, time.time() + 60)
        self.assertEqual(launcher._descendants(later), [])
        self.launcher.stop("viewer")
        self.assertIn("cleaned up", self.ended().tail)

    def test_close_ends_everything_and_lets_go_of_the_band(self):
        self.begin("focus", CLOSES)
        self.begin("viewer", WAITS)
        self.launcher.close(wait_s=3)
        ended = {e.key: e for e in self.launcher.poll()}
        self.assertEqual(set(ended), {"focus", "viewer"})
        self.assertEqual(ended["viewer"].killed, WINDOWS)       # it has no window to ask
        self.assertFalse(ended["focus"].killed)
        self.assertEqual(self.launcher.running(), {})
        self.assertEqual(self.band.calls, ["stop"])


class TheBand(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        for patch in (unittest.mock.patch.object(st, "HUB_PORT", self.port),
                      unittest.mock.patch.object(launcher, "RETRY_S", 0.2)):
            patch.start()
            self.addCleanup(patch.stop)
        self.band = BandLink(hub_factory=sim_hub)
        self.addCleanup(self.band.stop)

    def mode(self, mode, seconds=10):
        self.assertTrue(wait_for(lambda: self.band.settled and self.band.state().mode == mode, seconds),
                        self.band.state())
        return self.band.state()

    def other_hub(self):
        """A hub started elsewhere on the same port. Returns the hub and a function that closes it."""
        hub, loop = sim_hub(self.port), asyncio.new_event_loop()
        thread = threading.Thread(target=loop.run_until_complete, args=(hub.serve(),), daemon=True)
        thread.start()
        self.assertTrue(hub.ready.wait(5))
        self.assertIsNone(hub.failed)

        def close():
            if not loop.is_closed():
                hub.stop(loop)
                thread.join(8)
                loop.close()
        self.addCleanup(close)
        return hub, close

    def test_it_holds_the_band_and_lets_it_go(self):
        self.assertEqual(self.band.port, self.port)
        self.assertEqual(self.band.state().mode, "off")
        for _ in range(2):                                      # start() after stop() works again
            self.band.start()
            self.assertTrue(wait_for(lambda: self.band.state().connected, 10), self.band.state())
            state = self.mode("own")
            self.assertEqual((state.readers, state.simulated), (0, False))
            self.assertTrue(wait_for(lambda: self.band.state().level == "good", 15), self.band.state())
            self.assertEqual(self.band.state().contact, "good")
            hub = self.band._session.hub
            self.assertEqual(launcher._ask_hub(self.port)["band"], "simulation")
            self.band.stop()
            self.assertEqual(self.band.state().mode, "off")
            self.assertFalse(hub.stream._thread.is_alive())
            self.assertIsNone(launcher._ask_hub(self.port))

    def test_start_again_without_waiting(self):
        self.band.start()
        self.mode("own")
        first = self.band._session
        self.band.stop(wait=False)
        self.band.start()
        self.mode("own")
        self.assertFalse(first.thread.is_alive())
        self.assertIsNone(self.band._session.other)

    def test_another_hub_has_the_band(self):
        other, close = self.other_hub()
        self.band.start()
        state = self.mode("other")
        self.assertTrue(state.simulated and state.connected and state.detail)
        self.assertIsNone(state.readers)
        starter = Launcher(self.band, command=lambda *a: self.fail("nothing is started here"))
        self.assertTrue(starter.sim)
        self.assertIsNotNone(starter.sim_lock())
        self.band.switch_band()
        self.assertTrue(wait_for(lambda: other.switches == 1, 5))
        close()
        self.assertFalse(self.mode("own").simulated)            # taken over once the other hub is gone
        self.assertFalse(starter.sim)

    def test_another_hub_with_a_real_band(self):
        info = {"status": "scanning", "band": None, "seeking": "AA", "in_range": [["BB", -70, True], ["CC", -50, True]]}
        _, close = self.other_hub()
        with unittest.mock.patch("xm20.apps.hub.hub_info", lambda stream: info):
            self.band.start()
            state = self.mode("other")
            self.assertEqual((state.simulated, state.connected, state.level, state.seeking),
                             (False, False, "bad", "AA"))
            self.assertEqual(state.in_range[0], ("CC", -50, True))
            info.update(status="streaming", band="CC")
            self.assertTrue(wait_for(lambda: self.band.state().connected, 5))
            self.assertEqual((self.band.state().level, self.band.state().band), ("good", "CC"))
            self.band.stop()
            close()

    def test_simulation_mode_holds_no_band(self):
        starter = Launcher(self.band)
        self.band.start()
        self.mode("own")
        starter.set_sim(True)
        self.assertEqual(self.band.state().mode, "sim")
        self.assertTrue(starter.sim)
        self.band.stop()                                        # waits until the band is let go
        self.assertIsNone(launcher._ask_hub(self.port))
        starter.set_sim(False)
        self.mode("own")
        starter.close()
        self.assertEqual(self.band.state().mode, "off")


if __name__ == "__main__":
    unittest.main()
