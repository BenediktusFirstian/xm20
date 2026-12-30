"""Which band the stream connects to, and the two command lines: no Bluetooth needed, bleak is a stand-in."""
import asyncio
import os
import tempfile
import threading
import time
import types
import unittest
import unittest.mock

from xm20 import stream as st
from xm20.stream import XM20Stream, looks_like_band, pick_band

OLD, NEW, OTHER = "D0:11:22:33:44:55", "C1:22:33:44:55:66", "AA:BB:CC:DD:EE:FF"


def advert(address, rssi, name=None, uuids=()):
    return (types.SimpleNamespace(address=address, name=name),
            types.SimpleNamespace(local_name=name, rssi=rssi, service_uuids=list(uuids)))


def fake_scanner(adverts, gap=0.02):
    """A scanner class that delivers the given adverts one after another once it is started."""
    class Scanner:
        def __init__(self, detection_callback):
            self.cb, self.task = detection_callback, None

        async def __aenter__(self):
            async def feed():
                for dev, adv in adverts:
                    await asyncio.sleep(gap)
                    self.cb(dev, adv)
            self.task = asyncio.ensure_future(feed())
            return self

        async def __aexit__(self, *exc):
            self.task.cancel()
    return Scanner


class PickBand(unittest.TestCase):
    def test_name_and_service(self):
        self.assertEqual(looks_like_band("XMind20", []), (True, True))
        self.assertEqual(looks_like_band("xmind20-2", None), (True, True))
        self.assertEqual(looks_like_band(None, [st.NUS_SERVICE.upper()]), (True, False))
        self.assertEqual(looks_like_band("Mi Band", ["180f"]), (False, False))

    def test_known_band_wins_even_when_weaker(self):
        seen = {OLD: (-80, True), NEW: (-40, True)}
        self.assertEqual(pick_band(seen, known=OLD.lower()), OLD)

    def test_known_band_away_takes_the_strongest(self):
        seen = {NEW: (-70, True), OTHER: (-50, True)}
        self.assertEqual(pick_band(seen, known=OLD), OTHER)
        self.assertIsNone(pick_band(seen, known=OLD, only=True))

    def test_named_band_beats_a_nameless_candidate(self):
        seen = {OTHER: (-30, False), NEW: (-75, True)}
        self.assertEqual(pick_band(seen), NEW)
        self.assertEqual(pick_band({OTHER: (-30, False)}), OTHER)

    def test_nothing_in_range(self):
        self.assertIsNone(pick_band({}))
        self.assertIsNone(pick_band({}, known=OLD))


class Remember(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = st.BAND_FILE
        st.BAND_FILE = os.path.join(self.tmp.name, "sub", "band.txt")

    def tearDown(self):
        st.BAND_FILE = self.saved
        self.tmp.cleanup()

    def test_round_trip(self):
        self.assertIsNone(st.remembered_band())
        st.remember_band(NEW)
        self.assertEqual(st.remembered_band(), NEW)
        st.remember_band(OLD)
        self.assertEqual(st.remembered_band(), OLD)

    def test_empty_file_is_no_band(self):
        os.makedirs(os.path.dirname(st.BAND_FILE))
        open(st.BAND_FILE, "w").close()
        self.assertIsNone(st.remembered_band())


class FindBand(unittest.TestCase):
    def setUp(self):
        self.saved = (st.KNOWN_WAIT_S, st.SCAN_S, st.GATHER_S)
        st.KNOWN_WAIT_S, st.SCAN_S, st.GATHER_S = 0.6, 0.6, 0.3

    def tearDown(self):
        st.KNOWN_WAIT_S, st.SCAN_S, st.GATHER_S = self.saved

    def find(self, adverts, **kw):
        s = XM20Stream(sim=True)                   # never started: only the search is used
        dev = asyncio.run(s._find_band(scanner=fake_scanner(adverts), **kw))
        return dev.address if dev else None

    def test_no_remembered_band_takes_the_nearest(self):
        got = self.find([advert(OTHER, -80, "XMind20"), advert(NEW, -45, "XMind20")])
        self.assertEqual(got, NEW)

    def test_remembered_band_is_taken(self):
        got = self.find([advert(NEW, -40, "XMind20"), advert(OLD, -85, "XMind20")], known=OLD)
        self.assertEqual(got, OLD)

    def test_remembered_band_away_falls_back(self):
        self.assertEqual(self.find([advert(NEW, -60, "XMind20")], known=OLD), NEW)
        self.assertIsNone(self.find([advert(NEW, -60, "XMind20")], known=OLD, only=True))

    def test_other_devices_are_ignored(self):
        self.assertIsNone(self.find([advert(OTHER, -30, "Headphones", ["180f"])]))

    def test_name_arriving_in_a_later_packet_counts(self):
        nus = [st.NUS_SERVICE]
        got = self.find([advert(NEW, -70, None, nus), advert(NEW, -70, "XMind20"), advert(NEW, -70, None, nus),
                         advert(OTHER, -30, None, nus)])
        self.assertEqual(got, NEW)

    def test_stop_ends_the_search(self):
        st.SCAN_S = 30
        s = XM20Stream(sim=True)
        s._stop.set()
        self.assertIsNone(asyncio.run(asyncio.wait_for(s._find_band(scanner=fake_scanner([])), 2)))

    def test_excluded_band_is_not_heard(self):
        adverts = [advert(OLD, -40, "XMind20"), advert(NEW, -80, "XMind20")]
        self.assertEqual(self.find(adverts, exclude=[OLD.lower()]), NEW)
        self.assertIsNone(self.find([advert(OLD, -40, "XMind20")], exclude=[OLD]))

    def test_bands_in_range_are_listed(self):
        s = XM20Stream(sim=True)
        asyncio.run(s._find_band(scanner=fake_scanner([advert(OLD, -70, "XMind20"), advert(NEW, -50, "XMind20"),
                                                       advert(OTHER, -30, "Headphones")])))
        self.assertEqual(s.in_range, {OLD: (-70, True), NEW: (-50, True)})


def raw_packet(value):
    payload = bytes([0x80, 0x02]) + int(value).to_bytes(2, "big", signed=True)
    return b"\xaa\xaa" + bytes([len(payload)]) + payload + bytes([(~sum(payload)) & 0xFF])


def fake_bleak(in_range, log):
    """A stand-in for the bleak module: the bands in `in_range` (address -> rssi) advertise, and a connected
    one streams raw samples until it is disconnected. Connections are appended to `log`."""
    class Client:
        def __init__(self, dev, timeout=None):
            self.dev, self.is_connected, self.task = dev, False, None

        async def connect(self):
            self.is_connected = True
            log.append(self.dev.address)

        async def read_gatt_char(self, uuid):
            raise OSError("not in this stand-in")

        async def start_notify(self, uuid, callback):
            async def feed():
                while True:
                    callback(None, bytearray(raw_packet(12) * 8))
                    await asyncio.sleep(0.05)
            self.task = asyncio.ensure_future(feed())

        async def disconnect(self):
            self.is_connected = False
            if self.task:
                self.task.cancel()

    def scanner(detection_callback):
        return fake_scanner([advert(a, rssi, "XMind20") for a, rssi in in_range.items()])(detection_callback)

    return types.SimpleNamespace(BleakClient=Client, BleakScanner=scanner)


class WholeConnection(unittest.TestCase):
    """The connect loop itself against a stand-in for Bluetooth: which band, what is saved, switching."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (st.BAND_FILE, st.KNOWN_WAIT_S, st.SCAN_S, st.GATHER_S)
        st.BAND_FILE = os.path.join(self.tmp.name, "band.txt")
        st.KNOWN_WAIT_S, st.SCAN_S, st.GATHER_S = 0.6, 0.6, 0.3
        self.log, self.in_range = [], {}
        self.patch = unittest.mock.patch.dict("sys.modules", {"bleak": fake_bleak(self.in_range, self.log)})
        self.patch.start()
        self.s = None

    def tearDown(self):
        if self.s:
            self.s.stop()
        self.patch.stop()
        st.BAND_FILE, st.KNOWN_WAIT_S, st.SCAN_S, st.GATHER_S = self.saved
        self.tmp.cleanup()

    def wait(self, what, seconds=12):
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return True
            time.sleep(0.05)
        return False

    def test_new_band_connects_and_is_saved(self):
        self.in_range[NEW] = -50
        self.s = XM20Stream().start()
        self.assertTrue(self.wait(lambda: st.remembered_band() == NEW))
        self.assertEqual((self.s.status, self.s.band, self.s.band_new), ("streaming", NEW, True))
        self.assertGreater(self.s.samples, 0)
        self.assertEqual(self.s.device_info["address"], NEW)

    def test_saved_band_wins_over_a_nearer_one(self):
        st.remember_band(OLD)
        self.in_range.update({NEW: -40, OLD: -85})
        self.s = XM20Stream().start()
        self.assertTrue(self.wait(lambda: self.s.status == "streaming" and self.s.samples > 0))
        self.assertEqual((self.s.band, self.s.band_new, st.remembered_band()), (OLD, False, OLD))

    def test_saved_band_away_the_new_one_takes_its_place(self):
        st.remember_band(OLD)
        self.in_range[NEW] = -60
        self.s = XM20Stream().start()
        self.assertTrue(self.wait(lambda: st.remembered_band() == NEW))
        self.assertEqual((self.s.band, self.s.band_new), (NEW, True))

    def test_switch_goes_to_the_other_band_and_saves_it(self):
        st.remember_band(OLD)
        self.in_range.update({NEW: -60, OLD: -50})
        self.s = XM20Stream().start()
        self.assertTrue(self.wait(lambda: self.s.status == "streaming" and self.s.samples > 0))
        self.s.switch_band()
        self.assertTrue(self.wait(lambda: st.remembered_band() == NEW))
        self.assertEqual(self.log, [OLD, NEW])
        self.assertEqual(self.s.band, NEW)

    def test_switch_with_no_other_band_comes_back(self):
        self.in_range[NEW] = -60
        self.s = XM20Stream().start()
        self.assertTrue(self.wait(lambda: st.remembered_band() == NEW))
        self.s.switch_band()
        self.assertTrue(self.wait(lambda: st.remembered_band() is None))          # forgotten at once
        self.assertTrue(self.wait(lambda: st.remembered_band() == NEW, 20))      # and taken again
        self.assertEqual(self.log, [NEW, NEW])

    def test_forgetting_waits_for_a_reader(self):
        st.remember_band(OLD)
        reader = open(st.BAND_FILE, encoding="utf-8")
        closer = threading.Timer(0.05, reader.close)
        closer.start()
        st.forget_band()
        closer.join()
        self.assertIsNone(st.remembered_band())

    def test_an_address_given_means_that_band_only(self):
        self.in_range[NEW] = -40
        self.s = XM20Stream(address=OLD).start()
        self.assertTrue(self.wait(lambda: self.s.status == "band not found, retrying"))
        self.assertEqual(self.log, [])
        self.assertIsNone(st.remembered_band())


class MadeUpSignal(unittest.TestCase):
    def test_a_stream_knows_when_its_signal_is_made_up(self):
        self.assertTrue(XM20Stream(sim=True).simulated)
        s = XM20Stream()                                        # never started
        self.assertFalse(s.simulated)
        s._hub_info({"status": "streaming", "band": "C0:11:22:33:44:55"})
        self.assertFalse(s.simulated)                           # a hub that shares the real band
        s._hub_info({"status": "sim", "band": "simulation"})
        self.assertTrue(s.simulated)
        s._hub_info({"status": "streaming", "band": "C0:11:22:33:44:55"})
        self.assertTrue(s.simulated)                            # it stays: part of what was recorded was made up


class CommandLines(unittest.TestCase):
    def test_apps_and_tools_are_separate(self):
        from xm20 import cli
        self.assertEqual(set(cli.APPS), {"viewer", "collect", "collect1", "focus", "drone", "adapt", "flappy",
                                         "breathe", "nap", "nap_viewer", "switch", "hub", "home"})
        self.assertEqual(set(cli.TOOLS), {"train", "report", "models", "relabel", "scan", "napscore",
                                          "ezscore-setup", "pretrained-setup", "pretrained-train"})

    def test_a_command_on_the_wrong_line_says_where_it_is(self):
        import contextlib
        import io
        from xm20 import cli
        for fn, argv, want in ((cli.main, ["train", "ben"], "python tools.py train ben"),
                               (cli.tools, ["viewer"], "python xm20.py viewer")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(fn(argv), 2)
            self.assertIn(want, out.getvalue())


if __name__ == "__main__":
    unittest.main()
