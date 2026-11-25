"""
XM20 headband Bluetooth LE explorer.

Usage:
  python tools.py scan              # scan 10 s, list nearby BLE devices
  python tools.py scan <ADDRESS>    # connect, dump services, listen to every
                                   # notify characteristic for 30 s and log
                                   # raw bytes to xm20_log.txt

Turn the headband on (pairing mode if it has one) before running.
Nothing is written to the device; this only reads and listens.
"""
import asyncio
import os
import sys
import time
from datetime import datetime

from bleak import BleakClient, BleakScanner

from xm20.paths import RAW_DIR

SCAN_SECONDS = 10
LISTEN_SECONDS = 30
LOG_FILE = os.path.join(RAW_DIR, "scan_log.txt")
KEYWORDS = ("xm20", "waga", "ngt", "neuro", "eeg", "tgam", "think")


async def scan():
    print(f"Scanning for {SCAN_SECONDS} s ...")
    found = await BleakScanner.discover(timeout=SCAN_SECONDS, return_adv=True)
    rows = []
    for addr, (dev, adv) in found.items():
        name = dev.name or adv.local_name or ""
        hit = any(k in name.lower() for k in KEYWORDS)
        rows.append((hit, adv.rssi, addr, name, list(adv.service_uuids)))
    rows.sort(key=lambda r: (not r[0], -r[1]))
    for hit, rssi, addr, name, uuids in rows:
        flag = "<== likely" if hit else ""
        print(f"{rssi:5d} dBm  {addr}  {name!r:32}  {uuids} {flag}")
    if not rows:
        print("No BLE devices seen. Is Bluetooth on and the headband powered?")
    print("\nRe-run with the address to connect:  python tools.py scan <ADDRESS>")


async def explore(address: str):
    os.makedirs(RAW_DIR, exist_ok=True)
    log = open(LOG_FILE, "a", encoding="utf-8")
    log.write(f"\n=== session {datetime.now().isoformat()} {address}\n")
    count = {"pkts": 0, "bytes": 0}

    def make_handler(uuid):
        def handler(_, data: bytearray):
            count["pkts"] += 1
            count["bytes"] += len(data)
            hexs = data.hex(" ")
            mark = "  <-- ThinkGear sync" if data[:2] == b"\xaa\xaa" else ""
            line = f"{time.time():.3f} {uuid} [{len(data)}] {hexs}{mark}"
            if count["pkts"] <= 40:
                print(line)
            log.write(line + "\n")
        return handler

    print(f"Connecting to {address} ...")
    async with BleakClient(address, timeout=20) as client:
        print("Connected. Services:\n")
        notify = []
        for svc in client.services:
            print(f"Service {svc.uuid}  {svc.description}")
            for ch in svc.characteristics:
                props = ",".join(ch.properties)
                print(f"   Char {ch.uuid}  [{props}]  {ch.description}")
                if "read" in ch.properties:
                    try:
                        val = await client.read_gatt_char(ch.uuid)
                        shown = val.decode("utf-8") if val.isascii() and val.isprintable() else val.hex(" ")
                        print(f"        value: {shown}")
                    except Exception as e:  # noqa: BLE001
                        print(f"        read failed: {e}")
                if "notify" in ch.properties or "indicate" in ch.properties:
                    notify.append(ch)
        if not notify:
            print("\nNo notify characteristics: no live data stream over BLE GATT.")
            return
        print(f"\nSubscribing to {len(notify)} characteristic(s) for {LISTEN_SECONDS} s ...")
        for ch in notify:
            try:
                await client.start_notify(ch.uuid, make_handler(ch.uuid))
            except Exception as e:  # noqa: BLE001
                print(f"   could not subscribe {ch.uuid}: {e}")
        await asyncio.sleep(LISTEN_SECONDS)
        for ch in notify:
            try:
                await client.stop_notify(ch.uuid)
            except Exception:  # noqa: BLE001
                pass
    log.close()
    print(f"\nDone. {count['pkts']} packets, {count['bytes']} bytes. Full log: {LOG_FILE}")
    if count["pkts"] == 0:
        print("Nothing streamed. The device may need a start command from the app first.")


def main():
    if len(sys.argv) > 1:
        asyncio.run(explore(sys.argv[1]))
    else:
        asyncio.run(scan())


if __name__ == "__main__":
    main()
