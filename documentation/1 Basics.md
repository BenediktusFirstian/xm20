# 1. Basics: what this tool is

Written 2026-11-16 from the code as it stands (features v4). This is the short version. The longer explanations are
[How XM20 turns EEG into focus](reports/How%20XM20%20turns%20EEG%20into%20focus.md) (the signal and the Fourier
transform), [SVM and the 9 features explained](reports/SVM%20and%20the%209%20features%20explained.md) (the model) and
[DEVICE.md](DEVICE.md) (the band's data format). The commands in full are in the [README](../README.md).

**In one paragraph.** The XM20 is a Bluetooth headband with one dry electrode on the forehead. This toolkit connects to
it from a laptop with no pairing and no phone app, reads the raw brain signal 256 times a second, and turns it into
things a person can use: a live graph, a focus level, a drone whose height follows focus, a room that changes when
focus stays low, and a game played with jaw clenches. The focus level comes from a small model trained on about five
minutes of each person's own data. It is a rough, relative estimate of "on a task" against "resting", not a
measurement of attention.

## The band

| | |
|---|---|
| Product | NGTeco x WAGAWAGA XM20 (ZKBrain *XMind20*), launched 29 October 2026 |
| Sensor | One dry EEG channel on the forehead. The band has three forehead pads; which pad does what is not documented |
| Link | Bluetooth Low Energy, no pairing, no encryption, one connection at a time |
| Data format | NeuroSky ThinkGear packets (the same family as the NeuroSky MindWave) |
| Raw signal | 256 samples a second, in uncalibrated units ("counts") |
| Once a second | Contact quality, the chip's own attention and meditation scores (0 to 100), eight band powers |
| Sound | Open-ear speakers on a separate, ordinary Bluetooth audio link |

Nothing about the data format is documented by the maker. It was worked out by connecting to the band, and it is
written down in [DEVICE.md](DEVICE.md). Twelve bytes of the once-a-second packet are still not decoded.

## What the toolkit does

Every command is `python xm20.py <command>`. All of them accept `--sim` for made-up data without the band.

| Group | Command | What it is for |
|---|---|---|
| Set up | `scan` | Checks the band is visible |
| Set up | `collect` | The calibration: about 5 minutes of FOCUS and RELAX blocks, then trains your model |
| Set up | `collect1` | A second, longer way to collect (about 22 minutes): one letter task, labelled steady or unsteady |
| Set up | `train`, `report`, `models`, `relabel` | Retrain, print a model's report, list users, redo collect1's labels |
| Watch | `viewer` | Raw EEG and the frequency bands live, with a predicted state from fixed rules. No model |
| Watch | `focus` | The live focus level, a timeline and a log |
| Watch | `drone` | A drone whose height is the focus number |
| Act | `adapt` | Changes screen warmth and background sound when focus stays low for minutes |
| Act | `flappy` | A game controlled by jaw clenches |
| No band | `breathe` | A paced breathing break at six breaths a minute |

The order for a new person is `scan`, then `collect`, then `focus`. Repeat `collect` on another day or two: the model
usually becomes solid only after two or three sessions.

## From the forehead to a level on screen

```
forehead electrode
   │  Bluetooth, 256 samples a second
   ▼
mains hum filtered out  →  blinks and jaw clenches detected  →  contact judged: good / weak / off skin
   │
   ▼  once a second
9 features from the last 8 s and 2 s of signal
   │
   ▼
re-centred against this session's own average
   │
   ▼
your model  →  a focus probability from 0 to 1
   │
   ▼
smoothing  →  deep focus / focused / distracted / much distracted
```

**1. The signal.** The electrode measures a tiny voltage: the summed activity of millions of neurons under it, mixed
with the eyes, the forehead muscle and electrical hum from the wall supply.

**2. Cleaning.** Three narrow filters remove the mains hum (50 Hz and its multiples). Blinks and clenches are found
from the raw signal itself. A blink is a big, smooth, slow bump. A clench is a burst of fast, jagged activity 10 to 20
times the quiet level.

**3. The Fourier transform.** Any signal can be written as a sum of waves of different frequencies. The Fourier
transform says how much of each frequency is in the last 2 seconds. The result is the spectrum.

**4. The bands.** The spectrum is read in ranges. At a forehead electrode, two of the five classic bands are mostly
not brain at all.

| Band | Range | Usually linked with | At the forehead |
|---|---|---|---|
| Delta | 1 to 4 Hz | Deep sleep | Mostly eye movements and blinks |
| Theta | 4 to 8 Hz | Drowsiness, mind-wandering | Usable, with some eye movement in it |
| Alpha | 8 to 13 Hz | Relaxed, idle, eyes closed | Weak here; some people show almost none |
| Beta | 13 to 30 Hz | Active thinking | The upper part overlaps muscle |
| Gamma | 30 to 45 Hz | Fast processing | Mostly forehead and jaw muscle |

**5. The nine features.** Because of that table, the model uses 3 to 25 Hz only, and measures muscle once, on purpose.

| Feature | What it is |
|---|---|
| `exponent`, `offset` | The slope and the height of the spectrum's background line |
| `theta`, `alpha`, `beta` | How far each rhythm rises above that line |
| `engage` | Beta divided by alpha plus theta, the NASA engagement index |
| `mobility`, `complexity` | The signal's typical frequency, and how far it is from one clean wave |
| `muscle` | The roughness of the raw signal: forehead and jaw tension |

**6. Re-centring.** The same person's numbers shift from one day to the next with contact, skin and time of day. So
every feature is expressed as its distance from this session's own average. This step matters more than the choice of
model ([2. ML in EEG](2%20ML%20in%20EEG.md)).

**7. The model.** A support vector machine, trained on that person's `collect` sessions, turns the nine numbers into a
focus probability. If the person has no usable model, the apps fall back, in this order:

1. your own model
2. the shared `user` model, pooled from everyone who has collected on this band
3. the band's own attention score

**8. The level.** The probability is smoothed and mapped to four levels.

| Level | Smoothed probability |
|---|---|
| Deep focus | 77.5% and above |
| Focused | 52.5 to 77.5% |
| Distracted | 27.5 to 52.5% |
| Much distracted | Below 27.5% |

The display is lenient on purpose. A higher level shows after 2 s, a lower one only after 6 s, and a threshold must be
cleared by 4 points. With fewer than 20 clean seconds in the last minute the level is "unknown" and not a guess. A
false "you are distracted" is the most annoying mistake this kind of system makes.

## The two ways to calibrate

| | `collect` | `collect1` |
|---|---|---|
| Time | About 5 minutes | About 22 minutes |
| What you do | FOCUS blocks (letter counting, typing) and RELAX blocks (paced breathing) | One letter a second: press SPACE for every letter except X |
| The two classes | Focus task against relax task | Steady key presses against unsteady ones, inside the same task |
| What it teaches the model | "On a task" against "resting" | "Steady" against "unsteady" |
| Expected score | Higher, because the question is easier | Lower, because the question is harder |
| Status | In use: 6 real sessions | Built 2026-11-16. No real session recorded yet |

Both kinds train the same model per person. Why `collect1` exists is in [2. ML in EEG](2%20ML%20in%20EEG.md).

## The apps that do not need a model

- **`viewer`** compares you only with yourself earlier in the same session, and walks a fixed list of rules: eyes
  closed, drowsy, tense, focused, relaxed, neutral. Its "focused" means "more beta against alpha and theta than over
  the last few minutes".
- **`focus`** also draws a second, "no calibration" estimate as a blue line: a fixed formula on the same nine
  features, read against this session's running average. It is purely relative: 50% means "your average so far".
- **`flappy`** uses jaw clenches only.
- **`breathe`** uses no band at all.

## Contact: good, weak, off skin

The apps judge the contact from the signal itself, not from the band's own flag.

| State | What it means | What the apps do |
|---|---|---|
| Good | Low hum, normal amplitude | Everything works |
| Weak | Mains hum well above normal | The signal is filtered and used, but the focus reading is close to a coin flip |
| Off skin | Samples at the band's limit, or only large noise | The second is dropped |

From 2026-11-13 the band's middle forehead pad stopped pressing hard enough by itself. Pressing the band turns the
signal good. On the weak contact the focus score fell to 57%, which is the luck level, and no software change recovers
that. The measurements are in [2. ML in EEG](2%20ML%20in%20EEG.md).

## What the number means, and what it does not

- "Distracted" means "this second looks more like my breathing blocks than my focus-task blocks". That is mostly
  mental effort and engagement, partly eye and face muscle activity, and not a direct reading of attention.
- The estimate is relative to your recent level. A state held for many minutes slowly becomes the new middle.
- On a good contact, expect about 70% of seconds right on a new day. The smoothing makes the displayed level steadier
  than that.
- Models are per person and drift from day to day.
- Facial muscle is far stronger than any brainwave. Keep the jaw still while collecting, or the model learns frowning.
- Use it for things the wearer wants to know. It is not good enough to grade or monitor someone else.

## Where things live

```
xm20.py            the entry point
xm20/              the code: stream.py (Bluetooth, blinks, clenches), features.py (signal maths),
                   focus_model.py (features, re-centring, SVM, levels), steady.py (collect1's labels), apps/
launchers/         double-click .bat files for Windows
experiments/       one-off tests: public datasets, short calibration
tests/             unit tests
documentation/     this folder
data/, models/     generated on your machine, never sent anywhere, not in git
```

## Words used

| Word | Meaning here |
|---|---|
| EEG | The voltage the brain's activity leaves on the skin |
| Artifact | Anything in the signal that is not brain: a blink, a clench, movement, hum |
| Spectrum | How much of each frequency the signal holds |
| Feature | One number computed from the signal that the model is given |
| Re-centring (z-score) | Expressing a number as its distance from an average, in units of the usual spread |
| Block | One uninterrupted stretch of a single task in `collect`, 30 s by default |
| Session | One whole run of `collect` or `collect1` |
| Held out | Kept away from training, so the model can be tested on it |
| Luck level | What the same test scores when the labels are shuffled. A real result has to beat it |
