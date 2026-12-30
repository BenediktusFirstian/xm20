"""The hub: the band's bytes, and two apps reading one simulated band through it. No Bluetooth is touched: the
apps' side is run through _try_hub alone, never the search for a band.

    python -m unittest tests.test_hub
"""
import asyncio
import os
import socket
import sys
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xm20 import stream as st
from xm20.stream import BANDS, ThinkGear, XM20Stream, encode_esense, encode_raw, hub_frame
from xm20.ui import connection_status


def free_port():
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        return sk.getsockname()[1]


def wait_for(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


class Bytes(unittest.TestCase):
    def test_samples_and_values_survive_the_round_trip(self):
        raws, values = [], {}
        tg = ThinkGear(lambda t, v: raws.append(v), lambda t, es: values.update(es))
        es = {"poorSignal": 0, "attention": 61, "meditation": 40, **{b: 1000 * (i + 1) for i, b in enumerate(BANDS)}}
        data = b"".join(encode_raw(v) for v in (0, 17, -17, 2047, -2048)) + encode_esense(es)
        for i in range(0, len(data), 7):                        # in odd pieces, as Bluetooth hands them over
            tg.feed(data[i:i + 7])
        self.assertEqual(raws, [0, 17, -17, 2047, -2048])
        self.assertEqual(values, es)
        self.assertEqual(tg.bad, 0)

    def test_long_payloads_split(self):
        f = hub_frame(b"B", b"x" * 70000)
        self.assertEqual(f[:3], b"B\xff\xff")
        self.assertEqual(len(f), 70000 + 6)
        self.assertEqual(hub_frame(b"C", b"switch"), b"C\x00\x06switch")


class TwoAppsOneBand(unittest.TestCase):
    def setUp(self):
        port = free_port()
        patch = unittest.mock.patch.object(st, "HUB_PORT", port)
        patch.start()
        self.addCleanup(patch.stop)
        from xm20.apps.hub import Hub
        self.hub = Hub(sim=True, port=port, quiet=True)
        self.loop = asyncio.new_event_loop()
        self.hub_thread = threading.Thread(target=self.loop.run_until_complete, args=(self.hub.serve(),),
                                           daemon=True)
        self.hub_thread.start()
        self.assertTrue(self.hub.ready.wait(5))
        self.assertIsNone(self.hub.failed)

    def tearDown(self):
        self.hub.stop(self.loop)
        self.hub_thread.join(8)
        self.loop.close()

    def app(self):
        s = XM20Stream()                                        # no --sim: it is reading the hub
        done = []
        threading.Thread(target=lambda: done.append(asyncio.run(s._try_hub())), daemon=True).start()
        return s, done

    def test_both_apps_get_the_signal_and_can_ask_for_another_band(self):
        a, a_done = self.app()
        b, b_done = self.app()
        self.assertTrue(wait_for(lambda: a.samples > 2 * st.FS and b.samples > 2 * st.FS, 10),
                        (a.samples, b.samples, a.status))
        for s in (a, b):
            self.assertTrue(s.via_hub)
            self.assertEqual(s.status, "streaming")
            self.assertTrue(connection_status(s)[2])
            self.assertEqual(s.band, "simulation")
            self.assertFalse(s.sim)                             # the app was not started with --sim ...
            self.assertTrue(s.simulated)                        # ... but knows its signal is made up
            self.assertIn("attention", s.latest)
        self.assertLess(abs(a.samples - b.samples), st.FS)     # the same signal, give or take one batch
        a.switch_band()
        self.assertTrue(wait_for(lambda: self.hub.switches == 1, 3))
        a.stop()
        self.assertTrue(wait_for(lambda: a_done == [True], 3))
        self.assertFalse(a.via_hub)
        self.hub.stop(self.loop)                                # the hub goes: the other app notices
        self.assertTrue(wait_for(lambda: b_done == [True], 8))
        self.assertFalse(b.via_hub)

    def test_a_second_hub_cannot_start(self):
        from xm20.apps.hub import Hub
        other = Hub(sim=True, port=self.hub.port, quiet=True)
        asyncio.run(other.serve())
        self.assertIn("already running", other.failed)


class NoHub(unittest.TestCase):
    def test_no_hub_answers_at_once(self):
        with unittest.mock.patch.object(st, "HUB_PORT", free_port()):
            t = time.time()
            self.assertFalse(asyncio.run(XM20Stream()._try_hub()))
            self.assertLess(time.time() - t, 2.5)


if __name__ == "__main__":
    unittest.main()
