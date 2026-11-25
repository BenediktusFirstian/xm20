# XM20 EEG headband toolkit

Python tools for the **NGTeco x WAGAWAGA XM20** (ZKBrain *XMind20*): a Bluetooth headband with one dry
forehead EEG electrode and open-ear speakers, launched by ZKTeco in October 2026. The band streams raw
EEG over Bluetooth Low Energy with no pairing and no app required, so this repository talks to it directly:
live dashboard, per-user calibration, a focused / unfocused classifier, a live focus-level display, and a
clench-controlled game.

Everything runs on Windows, macOS or Linux with Python 3.11+. Nothing is sent anywhere; all data stays in `data/`.

New here? [guide.md](guide.md) is the short version: how to run it and what each file is for.

## Install

```bash
pip install -r requirements.txt
```

That is enough to run everything as `python xm20.py <command>` from the repository root, which is how this README
writes every command. To get an `xm20` command that works from any folder, install the project itself instead
(editable, because the toolkit keeps `data/` and `models/` next to the code):

```bash
pip install -e .
```

After that `xm20 focus` is the same as `python xm20.py focus`, and `xm20-tools train` the same as
`python tools.py train`.

There are two command lines. `xm20.py` holds the apps, which open a window: the viewer, the two ways to collect,
focus, drone, adapt, flappy and breathe. `tools.py` holds the terminal tools: train, report, models, relabel and
scan.

On Windows, Smart App Control blocks the unsigned Bluetooth library that `bleak` needs. If the viewer shows
"Application Control policy has blocked this file", Smart App Control has to be off.

## Quick start, in this order

Switch the band on, put it on bare forehead skin, and close the XNeuro phone app (the band accepts one
connection at a time). Then, from the repository root:

```bash
python xm20.py viewer            # 1. connects the band and shows its signal; close it when the signal is good
```

```bash
python xm20.py collect           # 2. ~5 min: your name, focus / relax blocks, then your focus model is trained
```

```bash
python xm20.py focus             # 3. live level: DEEP FOCUS / FOCUSED / DISTRACTED / MUCH DISTRACTED
```

### Connecting a band

No address has to be set, and there is nothing to pair. Run the viewer:

- **A band that was used before** is saved in `data/band.txt` and connects by itself whenever it is in range,
  even with a second band switched on beside it.
- **A new band** connects by itself when there is no saved band, or when the saved one has not shown up after
  6 seconds: the nearest band named `XMind20` is taken, and saved in place of the old one once its signal arrives.
- **To switch at once**, press `N` in the viewer: it forgets the saved band and connects to another one in
  range. With no other band in range it comes back to the same one.

While it searches, the viewer's panel lists the saved band and every band it hears, with its signal strength.
Once connected, the panel shows the band's address and whether it is the saved one or a new one. Every other
app connects the same way and to the same saved band; only the viewer has the `N` key.

Close each window before starting the next app. The `launchers/` folder has double-click `.bat` files for the
same commands, numbered in this order.

`collect` is the only calibration step: there is no separate baseline. Repeat it on another day or two; every
run retrains on all of that user's sessions, and the model usually only becomes solid after two or three. From
the second session on, the score it reports is "trained on the other days, tested on this one".

`collect1` is a second way to collect, for the same model. `collect` compares two different things to do (a
task against breathing), so what it teaches is "on a task" against "resting". `collect1` takes both classes
from one letter task and labels each second by how the task was going: steady, or unsteady. It is longer (about
22 minutes) and its scores will look lower, because it asks a harder question. See "collect1" below.

## Commands

| Command | What it does |
|---|---|
| `python xm20.py collect` | The calibration: your name (it becomes the current user), then alternating FOCUS / RELAX blocks with labels, then trains `models/<name>_focus.joblib`. The session's raw EEG is saved next to its rows, so the features can be recomputed when they change. The start screen picks 2 to 8 blocks (default 8, about 5 min) and shows what that name already has; every session adds to the same person's earlier ones and the model retrains on all of them (before / after accuracy shown). A first session needs 4+ blocks to train. FOCUS blocks take turns between letter counting and a typing test (accuracy, net speed and pauses; seconds spent in a pause are left out of training). Options: `--blocks 6` (pre-select, total), `--block-s 45`, `--task letters` / `typing` / `subtract` (one focus task only). |
| `python xm20.py collect1` | Another way to collect, training the same model on all of a person's sessions of both kinds. One letter a second fades into the next at the dot: press SPACE for every letter except X, hold back on X. 3 runs of 6 minutes (the start screen picks 1 to 3), with a break between runs and a first-time practice. About once a minute a question asks where your attention was just before (one number key). Nothing is scored on screen during a run. At the end each second is labelled steady or unsteady from the key presses, the labels are checked, and the model is retrained. Besides the rows and the raw EEG it saves `<session>.task.json`: every letter, key press and answer. Options: `--runs 2`, `--run-s 360`, `--probe-s 60` (average time between questions), `--practice`. |
| `python xm20.py viewer` | Two live graphs, the raw EEG and the frequency bands (delta to gamma, share of the signal over the last minute; delta is labelled "eyes" and gamma "muscle", because at the forehead that is mostly what they are), plus an info panel with a **predicted state** worked out from the raw EEG alone, and the reason for it. The state uses theta, alpha and beta only, with blinks cut out, and the signal's roughness for "tense". It is also where a band is connected and chosen (see "Connecting a band"; `N` switches to another band). No user, profile or model, and nothing saved unless `--log` (raw CSV appends to `data/raw/`). `--seconds N` auto-stops. |
| `python xm20.py breathe` | A paced breathing break, no band needed: a dot grows for 4 s (in) and shrinks for 6 s (out), six breaths a minute, for 4 minutes. One key press before and after rates how calm you feel; each break adds a line to `data/breathe_log.csv`. Options: `--minutes 3` (1 to 10), `--rate 5.5` (4.5 to 7 breaths a minute). It is the one kind of "frequency matching" that held up in `documentation/reports/Entrainment and vehicle sleep.md`, for calm, not for focus. |
| `python xm20.py focus` | Live focus level with timeline and per-level time. Asks for your name first (`--user NAME` skips it). A second estimate, "no calibration" (`xm20/rawfocus.py`: a fixed formula on the live features, read against this session's own running average, no model), runs beside it as a blue line for comparison, with how often the two agree; `N` hides it. Logs both to `data/focus_log/<name>/<date>.csv`. `--report [YYYY-MM-DD]` prints an hourly summary. |
| `python xm20.py flappy` | Flappy Bird controlled by jaw clenches. `+`/`-` sensitivity, `B` blink-flap, `R` restart, `Esc` quit. |
| `python xm20.py drone` | Focus Drone, a viewer: the drone flies on by itself and its height follows your live focus, with the last minute drawn as a trail behind it. `U` change person, `K` keyboard demo, `P` pause. |
| `python xm20.py adapt` | Adaptive focus environment: reacts only to sustained focus changes (60 s smoothing, hysteresis, 3 min dwell, 10 min cooldown, max 3 changes/hour). On sustained low focus the **screen warms** from 6500 K to 4500 K over 90 s (Windows gamma ramp, never below 3400 K) and the **sound** crossfades over 20 s from brown noise at 0.20 to pink noise at 0.25 (or a WAV in `sounds/`); recovery undoes both. Only the app's own volume, capped at 0.5. A small window shows the state with **Pause** (hold the room as it is) and **Quit**. Screen colours and sound are restored on Quit, Ctrl+C, closing the console, or a crash; after a hard kill the next start, or `--reset-screen`, restores them. Warns if Night Light or f.lux is on. Logged to `data/adapt.db`. `--user NAME`, `--sim`, `--seconds N`, `--no-sound`, `--no-screen`, `--no-window`, `--dry-run` (touch nothing), `--demo [FADE_S]` shows both environments in about 35 s, `--simulate-score [scenario]` runs scripted scenarios instantly. Tests: `python -m unittest discover tests`. |

Every app that uses the band accepts `--sim` for synthetic data without it, and `--user NAME` where it makes sense.

The tools print to the terminal and open no window:

| Tool | What it does |
|---|---|
| `python tools.py train [user]` | Retrain the focus model from saved sessions. |
| `python tools.py report [user]` | Print the saved model's report. |
| `python tools.py models` | List users with data and models. |
| `python tools.py relabel [user]` | Works out the steady / unsteady labels of every collect1 session again, from the letters, key presses and answers saved in its `.task.json`, with the rules as they are now in `xm20/steady.py`. Nothing has to be recorded again when a rule changes. It prints each session's label counts before and after and its label checks; retrain afterwards. |
| `python tools.py scan [ADDRESS]` | BLE scan, or dump a device's services and 30 s of raw bytes. |

## How the pieces fit

```
xm20.py                 the apps (python xm20.py <command>), a thin wrapper around xm20/cli.py
tools.py                the terminal tools (python tools.py <command>), the same wrapper
pyproject.toml          project metadata and the `xm20` and `xm20-tools` commands for `pip install -e .`
requirements.txt        the dependencies (pyproject.toml reads them from here)
xm20/
  cli.py                both command lines: which command starts which app or tool
  stream.py             Bluetooth connection in a background thread (finds the band by name, remembers the
                        last one), auto-reconnect, ThinkGear parser,
                        clench / blink detection with adaptive thresholds, simulation mode
  features.py           signal maths: spectra, 1/f fit, periodic band power, Hjorth, muscle
  steady.py             collect1's logic: letter sequence, which press belongs to which letter, the steadiness
                        trace, the steady / unsteady label of each second and the checks on those labels
  profile.py            the name rule and the "current user" pointer
  focus_model.py        the focus model: feature rows (shared by training and live use), raw-EEG replay,
                        per-session re-centring, RBF-SVM with grouped validation, FocusClassifier with
                        smoothing, hysteresis, lenient dwell and the four live levels
  svm.py                read-only copy of the first SVM focus model, kept for reading; it no longer imports
  ui.py                 colours, beep, connection status for the Tk apps
  soundscape.py         adapt's sound: seamless looping noise / WAV, equal-power crossfades, own volume only
  screen.py             adapt's screen warmth: gamma ramp per display, gradual fades, backup and guaranteed reset
  paths.py              where data/ and models/ live
  apps/                 focus_collect, focus_collect1, breathe, focus, viewer, flappy, drone, adapt, scan
tests/                  unit tests, no band needed (python -m unittest discover tests)
experiments/            one-off studies behind the numbers in documentation/ (public data, short calibration)
launchers/              double-click .bat files (Windows)
sounds/                 optional WAVs for adapt (e.g. rain.wav; set it as the low_focus sound in adapt's CONFIG)
documentation/          everything that is not code: three summaries (basics, ML in EEG, usage cases), the full
                        research reports and their notes, and DEVICE.md (the band's identity, UUIDs, packet format)
data/                   generated, git-ignored: focus sessions with their raw EEG, logs, raw captures
models/                 generated, git-ignored: trained focus models
```

## The focus model, briefly

Every second the last seconds of raw EEG become nine numbers. At the forehead the signal below about 3 Hz is
mostly the eyes and above 20-25 Hz mostly forehead and jaw muscle, so the EEG features come from 3-25 Hz only,
and muscle gets one explicit feature instead of hiding in "beta" and "gamma":

| Feature | What it is | Window |
|---|---|---|
| `exponent`, `offset` | slope and level of the spectrum's 1/f background, fitted over 3-25 Hz without the alpha range. The old theta/beta ratio was mostly a stand-in for this slope | 8 s |
| `theta`, `alpha`, `beta` | how far each band's power rises above that 1/f line: the rhythm, with the slope taken out | 8 s |
| `engage` | beta / (alpha + theta), the NASA engagement index, beta capped at 25 Hz | 8 s |
| `mobility`, `complexity` | Hjorth parameters of the 3-25 Hz signal: its typical frequency and how far it is from a pure wave | newest blink-free 2 s |
| `muscle` | roughness of the raw signal: forehead and jaw tension | 2 s, blink samples left out |

The 8 s numbers are the log-average of the 2 s spectra taken every 0.5 s that miss every detected blink and
clench. Blinks are cut out rather than waited out: a second near a blink still gets its features, from the
signal around the blink. (Until features v3 every second within 2 s of a blink was dropped, which lost about
half the data at a resting blink rate, and more of it when the mind wanders, because people blink more then.)
A second counts as an artifact when a clench, a big swing or samples at the band's limit fall in its 2 s
window, or when blinks leave fewer than two clean spectra in the whole 8 s.

**Weak contact (features v4, 2026-11-16).** On a weak electrode contact the band picks up mains hum (50 Hz at
about 15 times its usual size, plus 100 Hz and 150 Hz) and reports "off skin" (`poorSignal` 200, attention 0)
every second, although the EEG underneath is still there. So every sample is passed through three narrow
notch filters (50, 100 and 106 Hz, the last being 150 Hz as 256 Hz sampling shows it) before anything else
sees it, and the apps judge the contact from the signal itself: **good**, **weak** (hum well above normal;
the signal is used, but it is noisier) or **off skin** (samples at the band's limit, or nothing but large
noise). The band's `poorSignal` is logged and no longer drops a second. `MAINS_HZ` in `xm20/stream.py` is 50;
set it to 60 where the wall supply is 60 Hz. Collect still saves the samples unfiltered.
On the weak contact measured on 2026-11-16 the EEG range (3-25 Hz) carried about twice its usual amplitude,
that is, noise about as large as the EEG. Adding noise of that size to Ben's good sessions took the score on
a new session from 70% to 56-61%, at the luck level, so on such a contact the focus reading is a weak one.
The band's own attention and meditation scores are still logged and still the last fallback, but they are no
longer model inputs. The blink rate over the last minute is logged too, but kept out of the model: the
letter task suppresses blinking, so it would separate the blocks by eye behaviour rather than by focus.

`collect` records those rows during alternating blocks. FOCUS blocks take turns between two tasks, so
every two focus blocks hold one of each. In the letters task, letters flash at a fixation dot and the user
counts a target letter, then types the count, so the session knows whether they really were on task. In
the typing task, one short passage slides along a line through the dot and the user types the letter
above it, accurately and at their own steady pace. It is scored on accuracy, net speed (correct letters a
minute, shown as words a minute) and pauses. Speed is shown but never pushed: raw speed mostly measures
typing skill, the same passage gets faster with practice, and rushing tenses muscles the forehead
electrode picks up. A wandering mind shows first as the rhythm slowing and stopping, so a stop of 2 s or
more (or 3x that block's own median key gap, for slow typists) marks the seconds inside it as off task, and
a block under 80% accuracy is off task as a whole. Only the scores and the keys pressed each second are
saved, never the text. RELAX blocks are breathing with a slowly pulsing dot. All of them keep the eyes on
the dot, so the model mostly learns the mental difference, not eye movement. Typing does add finger
movement and a little reading-ahead, which a forehead electrode can pick up. The first 3 s of each block,
any second with a clench, big movement or no skin contact, and any typing second spent in a pause are
excluded. A row's 8 s numbers never reach back past the start of its own block.

First every feature is z-scored against the session it came from, because the same person's numbers shift
from one session to the next (contact, skin, time of day). In training that is each collect session's own
mean and spread; live it is a running average of the current session's clean seconds, which starts from the
training sessions' average and then follows this session slowly (15 min time constant). A state held for a
long time therefore drifts towards the middle: the estimate is partly relative to your recent level. Adapt
freezes that average while it has changed the room.

The classifier is an RBF support vector machine, class-balanced, with fixed settings (C=1, gamma="scale"; no
search, which with a handful of blocks only fits noise). Its scores become probabilities through a sigmoid
fitted on out-of-fold scores, with the folds grouped by block. With the per-session re-centring, every model
tried on the first real data scored within a few points of the others on a new session, so the algorithm
matters less than the re-centring.
It is validated with whole blocks held out, never random windows, because neighbouring windows overlap. Once
a person has two or more sessions, the headline score holds out a whole session instead: trained on the other
days, tested on this one. The report also shows what the band's built-in attention score reaches on its own
(its threshold picked inside each fold), as the bar the model has to beat, and which features separated the
classes. A model that fails to beat that bar, or scores under 60%, is saved but not used; the apps fall back
and say so.
Each session's raw EEG is kept (`<session>.raw.npz`). When the features change, `train` replays it through the
same code the live apps use and rebuilds the rows, so nothing has to be collected again. A model trained on
older features is ignored until `python tools.py train` rebuilds it.

### collect1: steady against unsteady, inside one task

`collect` labels a whole block by what the person was asked to do. Its two conditions differ in what is on the
screen, in breathing and in blinking, and a model can use any of that. `collect1` follows the gradual-onset
continuous performance task from attention research instead (Esterman 2014; Fortenbaugh 2015, 2018), which has
been run on this kind of single forehead sensor (Zhang 2021: 73.5% in 18 people, with a validation that
probably flatters it). The reasoning and the sources are in `documentation/reports/Focus and unfocus labelling methods.md`.

A letter starts every second, fading in over 0.8 s while the one before fades out. The person presses SPACE
for every letter except X. A press from 0.56 s to 1.32 s after a letter's start belongs to that letter; a press
in the gap between two letters goes to the one that has none yet. Each correct press is then compared with the
average reaction time of its own quarter of the run, so slowing down over a run is not read as unsteadiness.
Those deviations, smoothed over about 9 letters, are the steadiness trace. Per run:

| Label | Which seconds |
|---|---|
| steady (class 1, with focus) | the third of the run where the trace is lowest |
| unsteady (class 0, with relax) | the third where it is highest; the seconds before a wrong press (on X) or a missed press; 3 or more missed presses in a row |
| not used | the third in between; the first 10 s of a run; the 5 s after a question; the second of a mistake and the seconds after it; 30 s or more without any press; artifacts |

The window before a mistake is 10 s when mistakes are rare and shrinks to a quarter of the average gap between
mistakes when they come often (the window after it: 3 s, or an eighth of that gap). That shrinking is this
project's own rule: at the error rates in the published studies a fixed 10 s before every mistake would cover
most of a run.

"Steady" is not the same as focused. In the studies, steadiness and what people say about their own attention
agree only loosely, and a steady hand with the mind elsewhere exists. That is what the questions are for: their
answers are saved beside the rows and never used as labels, so the labels and the model can be checked
against them.

Before training, the labels are checked from the key presses alone, with no EEG:

- **real**: the trace's ups and downs must be larger than those of the same presses in a random order (500
  reshuffles). If they are not (p of 0.05 or more), the session is saved but its labels are left out of training.
- **mistakes**: wrong and missed presses in the most erratic third against the steadiest third.
- **repeats**: the trace built from the odd letters against the one built from the even letters.
- **probes**: how uneven the presses were before "unrelated thoughts" / "blank" answers and before "on the
  letters" answers.

Training treats a run as one block. Because a run holds both classes, the luck test slides each run's labels
along the run instead of swapping whole blocks. When a person has collect1 sessions the report adds three
lines: **steady**, a model trained and tested on the collect1 seconds alone with its own luck level, which is
the honest answer to "can the signal tell steady from unsteady"; **clock**, what the time within the run alone
predicts (near 50% means the labels do not just follow the clock); and **probes**, how often the model said
focused in the seconds before each kind of answer. One collect1 session needs 2 runs or more to be tested.

By default a person's model is trained on their sessions of both kinds. `python tools.py train <name> --only
collect1` (or `--only collect`) trains it on one kind alone, and the choice stays with the model: the retraining
at the end of every later session keeps to it, and the report says which sessions were left out.
`--only all` goes back to every session.

Not built: probes during real work in `adapt`, the fast / slow kinds of lapse as separate labels, and the
key-press checks on the raw EEG (averaging the signal around each press, a decoy run of deliberately uneven
pressing).

### One person, one name

A person's focus sessions (`data/focus/<name>/`) and focus model (`models/<name>_focus.*`) are stored under
the same name. The focus app and the Focus Drone open with a name screen (last user pre-filled, known users
listed) that shows what exists for that name, then use the best source available:

1. **Focus model**, when it is usable (it beats the band's attention score in validation).
2. **Shared 'user' model**, when the person has no usable model of their own (see below).
3. **Band attention score**, when there is neither.

`python tools.py models` lists every known user, what data they have and which source the apps will use.

### No name: the shared "user"

`user` is everyone on this band at once. Leave the name empty in focus, drone or adapt (or pick `user`) and the
apps use it; a new name without data of its own falls back to it too.

- **Shared model** (`models/user_focus.*`): every person's `collect` sessions pooled into one model, rebuilt after
  every `collect` (or `python tools.py train user`). It is validated **leave-one-person-out**: each person is held
  out in turn and scored by a model trained on everyone else, because the question is how it does on someone it has
  never seen. It is used only with 2+ people and when it beats the band's attention score.
- With no data from anyone, `user` is the band's own attention score, which is NeuroSky's algorithm tuned on
  their population data.
- `user` is reserved: collect refuses it, and choosing it never changes the "current user".

A shared model is weaker than a personal one, because heads and electrode positions differ; it is the best
guess for someone the toolkit has never met.
The viewer has no user: it only shows the band's live data, and its predicted state compares the bands with the same session's quiet seconds. Flappy only uses jaw clenches.

Live, the probability is smoothed and mapped to four levels. The thresholds are set leniently (`LENIENCY`
in `focus_model.py`, 5 points below the original 30 / 55 / 80%), and so is the dwell: a higher level shows
after 2 s, a lower one only after 6 s, so a short dip is not called distraction. A false "you are distracted"
is the most annoying mistake this kind of system makes.

| Level | Smoothed focus probability |
|---|---|
| deep focus | 75% and above |
| focused | 50 to 75% |
| distracted | 25 to 50% |
| much distracted | below 25% |

When fewer than 20 of the last 60 seconds were clean, the level is "unknown" (the focus app says "Too noisy")
instead of a guess built from the few seconds left.

## Focus Drone

`python xm20.py drone` (or `launchers/Drone.bat`) is a viewer, not a game: it turns the live focus number into
altitude. It is the same smoothed probability the focus app shows, from that person's data (see "One person, one
name"). The drone flies on by itself; concentrating raises it and relaxing lowers it.

- The coloured trail behind the drone is the last minute of focus, with a mark every 15 s. The left scale names the
  four levels; the top bar shows the current level, how long it has held, and the share of time in each level.
- The estimate updates once a second and is smoothed, so the drone answers in two to four seconds, not instantly.
- Clench and off-skin seconds hold the last value. The view stops while the band is disconnected or
  still waiting for its first estimate.
- `U` changes person, `P` pauses, `K` switches to keyboard control with the arrow keys for demos without the band.
  With `--sim`, hold Space to make the simulated brain focus.

## Development

```bash
pip install -e .
python -m unittest discover tests
```

The tests need no band and take about a minute. They cover the signal maths, the focus model
and its validation, collect's and collect1's labelling, and adapt's state machine, screen and sound. Every app
also runs without the band with `--sim`, which is the quickest way to see a change working.

- The version is `__version__` in `xm20/__init__.py`; `xm20 --version` prints it.
- Raise `FEATURE_VERSION` in `xm20/focus_model.py` whenever the feature rows change. Saved models built on older
  features are then ignored until `train` replays the raw EEG and rebuilds them.
- `data/` and `models/` hold people's recordings and are git-ignored. Keep them out of commits.
- The scripts in `experiments/` download nothing by themselves; each one's docstring says which public file
  to put where under `data/public/`.

## Honest limits

- One forehead electrode sees a narrow slice of the brain. The model separates "counting letters" from
  "breathing calmly" for one person; that is a proxy for focus, not a measurement of it.
- Models are per person and drift day to day. Collect again when results look off.
- Facial muscle is far stronger than any brainwave. Keep the jaw still during collection, or the model
  learns frowning instead of focus. Artifact rejection is the guard, not a cure.
- Expect 70-90% per-second accuracy on good data; the smoothing makes the displayed level steadier than that.
- Use it for things the wearer wants to know. Do not use it to grade or monitor someone else.

## Troubleshooting

- **Not connected**: band off, XNeuro still connected on the phone, or another XM20 app still open.
- **Bluetooth error**: the computer's Bluetooth is switched off. Switch it on; the apps retry by themselves.
- **The wrong band connects**: the saved band is in range. Open the viewer and press `N` to switch to the other one.
- **Off skin**: slide the band below the hairline, press for a few seconds, a damp forehead helps.
- **Weak contact**: the apps keep working (the mains hum is filtered out), but the focus reading is noisier.
  A better contact is still worth having: the lower the hum number in the status line, the better.
- **Focus app says "Too noisy"**: fewer than 20 clean seconds in the last minute. Check the contact, keep the jaw
  and forehead still. Ordinary blinking no longer counts; blinking more than about once every 2 s still does.
- **Report says the model will not be used**: the conditions did not differ enough. Do another `collect`
  session, keep the gaze on the dot, and keep the face still.
- **Windows Bluetooth settings never show the band**: expected. The apps open a temporary BLE link instead of pairing.
