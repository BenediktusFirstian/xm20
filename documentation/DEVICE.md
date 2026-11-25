# The XM20 headband, as seen from the outside

Everything below was found by connecting to the band from a laptop. None of it is documented by the maker.

## Identity

| Field | Value |
|---|---|
| Product | XM20, "NGTeco x WAGAWAGA Bluetooth Headband Headphones" |
| Launched | ZKTeco Global Partner Conference, Dongguan, 29 October 2026 |
| Advertised BLE name | `XMind20` |
| Manufacturer string | `ZKBrain` |
| Model string | `NRF52832` (Nordic nRF52832 radio SoC) |
| Hardware revision | `XM30-V1.0-251215` |
| Firmware revision | `1.1.9` |
| Companion app | XNeuro |
| Audio | separate Classic Bluetooth headset profile, independent of the data link |

## Transport

- Bluetooth Low Energy, Nordic UART Service (NUS).
- Service `6e400001-b5a3-f393-e0a9-e50e24dcca9e`
- `6e400003-...` TX, notify: band to host. Everything below arrives here.
- `6e400002-...` RX, write: host to band. Not needed; the band streams as soon as anything subscribes.
- No pairing, no bonding, no encryption, no start command. One BLE connection at a time; while connected the band stops advertising.
- Device Information service (`180a`) exposes the four strings above.
- Every band has its own address, so the toolkit holds none: it finds a band by the name `XMind20` and remembers
  the last one that streamed in `data/band.txt`.

## Data format

NeuroSky ThinkGear packets, back to back, separated by the two bytes `23 23` (`##`).

```
AA AA <len> <payload...> <checksum>      checksum = (~sum(payload)) & 0xFF
```

Payload codes seen:

| Code | Size | Meaning | Rate |
|---|---|---|---|
| `0x80` | 2 | raw EEG sample, signed 16-bit big-endian | 256 per second |
| `0x02` | 1 | poor-signal quality, 0 = good, 200 = off skin. Also 200 on a weak contact that still carries a usable signal (heavy mains hum), with attention and meditation then 0; the toolkit judges contact from the raw samples instead | 1 per second |
| `0x04` | 1 | attention 0-100 (NeuroSky eSense) | 1 per second |
| `0x05` | 1 | meditation 0-100 (NeuroSky eSense) | 1 per second |
| `0x83` | 24 | eight band powers, 3 bytes each, unsigned: delta, theta, low alpha, high alpha, low beta, high beta, low gamma, mid gamma | 1 per second |

The once-per-second summary packet carries 12 extra bytes after the standard fields, for example
`06 00 07 44 08 54 00 11 00 00 00 00`. They are not in NeuroSky's public specification and have not been
decoded yet. Battery level and electrode state are the likely candidates. They are preserved in
`data/raw/scan_log.txt` captures for later work.

Each notification is up to 244 bytes and holds roughly 20 raw-sample packets. Over a ten-minute capture of
156,000 samples not a single checksum failed.

## Units

Raw values are ADC counts. NeuroSky's conversion for TGAM boards is `volts = raw * (1.8 / 4096) / 2000`.
Whether ZKBrain's front end uses the same scale is unverified, so the toolkit works in relative terms.

## Practical notes

- Resting raw amplitude on a clean contact is roughly plus or minus 50 counts. A blink is a slow deflection
  of several hundred counts. A jaw clench is a burst of high-frequency energy ten to twenty times the quiet level.
- A forehead electrode sees eye movement as slow waves that land in the delta and theta bands. Fixating a
  dot reduces this considerably.
- Eyes-closed alpha is weaker at the forehead than at the back of the head. Some people show almost none.
