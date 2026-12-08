"""
xm20.py hub - hold the band's one Bluetooth connection and share it with every app on this computer.

  python xm20.py hub              # connect the band (the saved one, as the viewer does) and share it
  python xm20.py hub --sim        # share a simulated band: the apps then read fake data without --sim
                                  # (about a third of its clenches are long ones, to try the switch)

The band takes one connection only, so without the hub one app at a time can read it. Start the hub first and
leave its terminal open: every app started after it (viewer, focus, switch, ...) reads the band through the hub
by itself, with no flag, and several can run at once. Close the hub with Ctrl+C; apps still running then look
for the band themselves, and the first to find it takes it.

The hub listens on 127.0.0.1 only (port 47820, or XM20_HUB_PORT), so nothing outside this computer can reach
it. It passes the band's bytes on unchanged; each app filters and detects for itself. The viewer's N still
switches bands: through the hub it switches the hub's band, for every app at once.
"""
import asyncio
import json
import sys
import threading
import time

from xm20 import stream as st
from xm20.stream import XM20Stream, encode_esense, encode_raw, hub_frame

SIM = "--sim" in sys.argv
FLUSH_S = 0.02            # bytes are passed on in batches this often (Bluetooth itself delivers them in bursts)
INFO_S = 1.0              # the hub's status goes to every app this often
PRINT_S = 5.0             # a status line in the terminal this often
MAX_BEHIND = 1 << 20      # an app that has this many bytes waiting unread is dropped (it has hung)


def hub_info(stream):
    """What the apps show about the band, as the hub's stream knows it."""
    return {"status": stream.status, "band": stream.band if not stream.sim else "simulation",
            "seeking": stream.seeking, "band_new": stream.band_new,
            "in_range": [[a, rssi, named] for a, (rssi, named) in stream.in_range.items()],
            "device_info": stream.device_info}


class Hub:
    """The shared connection. serve() runs until stop() (or Ctrl+C in main)."""

    def __init__(self, sim=False, port=None, quiet=False):
        self.port = port or st.HUB_PORT
        self.quiet = quiet
        self.stream = XM20Stream(sim=sim, use_hub=False)
        self.clients = set()
        self.pending = bytearray()
        self.lock = threading.Lock()
        self.ready = threading.Event()        # set once the socket listens (tests wait on it)
        self.failed = None                    # why serving could not start
        self._stop = None
        self.switches = 0
        if sim:                               # the simulation gives samples, not bytes: turn them into the band's bytes
            self.stream.sim_long_share = 0.3  # some clenches held over a second, for trying the switch
            self.stream.on_raw_cb = lambda t, v: self._add(encode_raw(v))
            self.stream.on_esense_cb = lambda t, es: self._add(encode_esense(es))
        else:
            self.stream.on_bytes_cb = self._add

    def _add(self, data):
        """From the stream's thread: bytes to pass on."""
        if self.clients:                      # with no app listening there is nothing to keep
            with self.lock:
                self.pending += data

    def _send_all(self, frame):
        for w in list(self.clients):
            if w.transport.is_closing() or w.transport.get_write_buffer_size() > MAX_BEHIND:
                self.clients.discard(w)
                w.close()
                continue
            w.write(frame)

    async def _client(self, reader, writer):
        self.clients.add(writer)
        writer.write(hub_frame(b"I", json.dumps(hub_info(self.stream)).encode("utf-8")))
        self._say(f"an app connected ({len(self.clients)} now)")
        try:
            while True:
                head = await reader.readexactly(3)
                n = int.from_bytes(head[1:3], "big")
                payload = await reader.readexactly(n) if n else b""
                if head[:1] == b"C" and payload == b"switch":
                    self.switches += 1
                    self._say("an app asked for another band: switching")
                    self.stream.switch_band()
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()
            self._say(f"an app left ({len(self.clients)} now)")

    def _say(self, text):
        if not self.quiet:
            print(f"{time.strftime('%H:%M:%S')}  {text}", flush=True)

    def status_line(self):
        s = self.stream
        if s.status in ("streaming", "sim") and s.raw:
            contact, hum = s.contact()
            what = f"{s.status}  band {hub_info(s)['band']}  contact {contact} (hum {hum:.0f})"
        elif s.status == "scanning":
            what = f"searching for {s.seeking or 'any XMind20'}"
        else:
            what = s.status
        return f"{what}  |  {len(self.clients)} app(s) reading"

    async def serve(self):
        self._stop = asyncio.Event()
        try:
            server = await asyncio.start_server(self._client, st.HUB_HOST, self.port)
        except OSError as e:
            self.failed = f"cannot listen on {st.HUB_HOST}:{self.port} ({e.strerror or e}). Is a hub already running?"
            self.ready.set()
            return
        self.stream.start()
        self.ready.set()
        self._say(f"hub listening on {st.HUB_HOST}:{self.port}" + ("  (simulated band)" if self.stream.sim else ""))
        next_info = next_print = 0.0
        try:
            while not self._stop.is_set():
                with self.lock:
                    data, self.pending = bytes(self.pending), bytearray()
                if data:
                    self._send_all(hub_frame(b"B", data))
                now = time.monotonic()
                if now >= next_info:
                    next_info = now + INFO_S
                    self._send_all(hub_frame(b"I", json.dumps(hub_info(self.stream)).encode("utf-8")))
                if now >= next_print:
                    next_print = now + PRINT_S
                    self._say(self.status_line())
                try:
                    await asyncio.wait_for(self._stop.wait(), FLUSH_S)
                except asyncio.TimeoutError:
                    pass
        finally:
            server.close()
            for w in list(self.clients):
                w.close()
            self.clients.clear()
            await asyncio.to_thread(self.stream.stop)          # lets go of the band within a few seconds

    def stop(self, loop):
        """From another thread: end serve()."""
        if self._stop is not None:
            loop.call_soon_threadsafe(self._stop.set)


def main():
    hub = Hub(sim=SIM)
    print("XM20 hub: leave this open while the apps run. Ctrl+C to stop.", flush=True)
    try:
        asyncio.run(hub.serve())
    except KeyboardInterrupt:
        hub.stream.stop()
    if hub.failed:
        print(hub.failed)
        return 1
    print("hub stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
