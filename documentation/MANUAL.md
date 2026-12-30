# XM20 manual

Every command and option, and how the focus model works. The [README](../README.md) is the short introduction.

Python tools for the **NGTeco x WAGAWAGA XM20** (ZKBrain *XMind20*): a Bluetooth headband with one dry
forehead EEG electrode and open-ear speakers, launched by ZKTeco in October 2026. The band streams raw
EEG over Bluetooth Low Energy with no pairing and no app required, so this repository talks to it directly:
live dashboard, per-user calibration, a focused / unfocused classifier, a live focus-level display, and a
clench-controlled game.

Everything runs on Windows, macOS or Linux with Python 3.11+. Nothing is sent anywhere; all data stays in `data/`.

New here? [guide.md](../guide.md) is the short version: how to run it and what each file is for.

## Install

```bash
pip install -r requirements.txt
```

That is enough to run everything as `python xm20.py <command>` from the repository root, which is how this manual
writes every command. To get an `xm20` command that works from any folder, install the project itself instead
(editable, because the toolkit keeps `data/` and `models/` next to the code):

```bash
pip install -e .
```

After that `xm20 focus` is the same as `python xm20.py focus`, and `xm20-tools train` the same as
`python tools.py train`.

There are two command lines. `xm20.py` holds the apps, which open a window: the viewer, the two ways to collect,
focus, drone, adapt, flappy, breathe, nap and nap_viewer. `tools.py` holds the terminal tools: train, report, models, relabel,
scan, napscore, ezscore-setup, pretrained-setup and pretrained-train.

On Windows, Smart App Control blocks the unsigned Bluetooth library that `bleak` needs. If the viewer shows
"Application Control policy has blocked this file", Smart App Control has to be off.

## Quick start, in this order

The steps below are also tiles in the home window (on its Sessions and Beside your work pages), which holds the band and starts every app:

```bash
python xm20app.py                # one window for everything; see "Commands"
```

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

Close each window before starting the next app, because the band takes one connection at a time. To run several
apps at once (for example `focus` and `switch`), start them from the home window (`python xm20app.py`), which
shares the band by itself, or start the hub first and leave it open:

```bash
python xm20.py hub               # holds the band's connection and shares it; Ctrl+C stops it
```

Every app started while the hub runs reads the band through it, with no flag; without a hub they take the band
themselves, as before. The hub listens on this computer only (`127.0.0.1`, port 47820, or `XM20_HUB_PORT`) and
passes the band's bytes on unchanged, so each app filters and detects as it always did. The viewer's `N`
switches the hub's band, for every app at once. `hub --sim` shares a simulated band instead. The `launchers/` folder has double-click `.bat` files for the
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
| `python xm20app.py` | The toolkit as one desktop app; `python xm20.py home` is the same. The home window holds the band itself and shares it (it runs the hub inside the window), so every app it starts reads the band through it and several can run at once. At the top is the **Person** button: it shows who is using the band and changes it, to one of the people who already have sessions or a model, or to a new name. The apps pick the name up when they start; one that is already running keeps the person it started with. Below it the window shows the band: connected or not, the contact, the band's address and how many apps are reading. **Connect** on that panel opens the viewer, where the band can be watched connecting and switched for another (`N`); once the band is connected the button reads **Open viewer**, and **Show viewer** while the viewer runs. The home window still connects by itself and keeps the band; the viewer reads it from there. The home page then has three cards, one per group of apps: beside your work (focus, adapt, switch), sessions (collect, collect1, nap, breathe) and views and games (viewer, nap viewer, drone, Flappy). A card says which of its apps are running or stopped with an error, and opens its group's page, with one tile per app; **Home** or Esc leads back. Under the cards, **This week** has a tick on every day (Monday first) on which the person recorded something, and **Recent** shows their latest focus log (the share of clean seconds that were focused or deep focus, and the minutes logged), nap, breathing break and calibration (the number of sessions, and whether a focus model is trained). These are read from the saved logs about every 30 s; seconds, naps and sessions from a made-up signal are not counted. A tile starts its app in its own window, exactly as the command does; three tiles have a second way to start (the nap recorder's saved naps, the switch's dry run, adapt's demo, which has no window, changes the real screen and sound for about 40 s and ends by itself). While an app runs its tile says for how long, with **Show** (bring its window to the front) and **Close** (the same as closing its window; a session that is being saved asks first). An app that does not close within 6 s is called not responding and can be forced to close, which loses what it has not saved; if that app is adapt and it had changed the screen, the colours are put back. An app that stops with an error says so on its tile, with the last lines it printed. **Switch band**, under Connect, does what the viewer's `N` does. The **Simulation** switch lets go of the band and starts every app with `--sim`, each making its own made-up signal; it can only be changed while no app is running. In simulation each tile says what it still saves: `collect` and `collect1` save their session under the name typed, marked simulated and never used for a model; `focus --sim` adds its made-up readings to that person's focus log, marked simulated; and `adapt --sim` still changes the real screen and sound. Closing the home window closes the apps it started (it asks first) and lets go of the band. If `python xm20.py hub` is already running, the home window reads the band's state from that hub and takes over when it closes. `--sim` starts in simulation mode. The terminal tools (`tools.py`) are not in it. |
| `python xm20.py collect` | The calibration: your name (it becomes the current user), then alternating FOCUS / RELAX blocks with labels, then trains `models/<name>_focus.joblib`. The session's raw EEG is saved next to its rows, so the features can be recomputed when they change. The start screen picks 2 to 8 blocks (default 8, about 5 min) and shows what that name already has; every session adds to the same person's earlier ones and the model retrains on all of them (before / after accuracy shown). A first session needs 4+ blocks to train. FOCUS blocks take turns between letter counting and a typing test (accuracy, net speed and pauses; seconds spent in a pause are left out of training). Options: `--blocks 6` (pre-select, total), `--block-s 45`, `--task letters` / `typing` / `subtract` (one focus task only). |
| `python xm20.py collect1` | Another way to collect, training the same model on all of a person's sessions of both kinds. One letter a second fades into the next at the dot: press SPACE for every letter except X, hold back on X. 3 runs of 6 minutes (the start screen picks 1 to 3), with a break between runs and a first-time practice. About once a minute a question asks where your attention was just before (one number key). Nothing is scored on screen during a run. At the end each second is labelled steady or unsteady from the key presses, the labels are checked, and the model is retrained. Besides the rows and the raw EEG it saves `<session>.task.json`: every letter, key press and answer. Options: `--runs 2`, `--run-s 360`, `--probe-s 60` (average time between questions), `--practice`. |
| `python xm20.py viewer` | Two live graphs, the raw EEG and the frequency bands (delta to gamma, share of the signal over the last minute; delta is labelled "eyes" and gamma "muscle", because at the forehead that is mostly what they are), plus an info panel with a **predicted state** worked out from the raw EEG alone, and the reason for it. The state uses theta, alpha and beta only, with blinks cut out, and the signal's roughness for "tense". It is also where a band is connected and chosen (see "Connecting a band"; `N` switches to another band). No user, profile or model, and nothing saved unless `--log` (raw CSV appends to `data/raw/`). `--seconds N` auto-stops. |
| `python xm20.py breathe` | A paced breathing break, no band needed: a dot grows for 4 s (in) and shrinks for 6 s (out), six breaths a minute, for 4 minutes. One key press before and after rates how calm you feel; each break adds a line to `data/breathe_log.csv`. Options: `--minutes 3` (1 to 10), `--rate 5.5` (4.5 to 7 breaths a minute). It is the one kind of "frequency matching" that held up in `documentation/reports/Entrainment and vehicle sleep.md`, for calm, not for focus. |
| `python xm20.py nap` | The nap recorder. It saves the raw EEG of a nap, plays a quiet tick every 20 to 30 s that you answer with any key or a click, and wakes you with a plain alarm (25 min after the start; `Left` / `Right` change it). When you fall asleep you stop answering, so the key presses mark the sleep onset without any EEG. Before the nap `T` plays the tick and `Up` / `Down` set its volume. The screen is black during the nap and `Esc` ends it early. Afterwards the viewer shows the recording, laid out like ezscore's own figures: ezscore-f's stages when it has read or scored the nap (the chance of each stage, and the stage it picked), the whole nap as a picture of its frequencies, one dot per tick (filled when you answered), and 30 seconds of the signal itself, moved by clicking the picture or with `Left` / `Right`. `python xm20.py nap --show` opens the saved naps without recording (no band needed); `Up` / `Down` go through them. `V` on the start screen (or `--live`) shows the signal and the ezscore-f sleep scorer's reading live during the nap instead of the black screen. Saved to `data/nap/<name>/`. Options: `--minutes 40` (0 = no alarm), `--user NAME`, `--live`, `--session NAME` (with `--show`), `--window`. See "Nap recorder" below. |
| `python xm20.py nap_viewer` | Just the live view of the nap recorder, with nothing around it: the band's signal as it comes in (its frequencies so far and the newest 30 seconds of the signal itself) and, above it, what the ezscore-f sleep scorer says about the last 30 seconds, asked again every 10 seconds and drawn as in ezscore's own figures (the chance of each stage, stacked, and the stage it picked, on one row per stage). No ticks, no alarm, no start screen, and nothing is saved. The newest 50 minutes are kept on screen. The scorer takes about a minute to load and its reading is unchecked on this band; without it the signal is shown alone. `Esc` closes. See "Nap recorder" below. |
| `python xm20.py focus` | Live focus level with timeline and per-level time. Asks for your name first (`--user NAME` skips it). A second estimate, "no calibration" (`xm20/rawfocus.py`: a fixed formula on the live features, read against this session's own running average, no model), runs beside it as a blue line for comparison, with how often the two agree; `N` hides it. Two more run beside it once `python tools.py pretrained-setup` has been run: SingLEM (a model trained on other people's EEG, with a classifier fitted on your own collect sessions; purple line, `S`) and BrainFlow's ready-made mindfulness score (pink line, `B`), each with its reading, level and agreement (`xm20/pretrained.py`). Logs every estimate to `data/focus_log/<name>/<date>.csv`. `--report [YYYY-MM-DD]` prints an hourly summary. |
| `python xm20.py flappy` | Flappy Bird controlled by jaw clenches. `+`/`-` sensitivity, `B` blink-flap, `R` restart, `Esc` quit. |
| `python xm20.py switch` | Hands-free switching: hold a jaw clench for about a second (0.5 to 2.5 s) and let go, and Ctrl+Tab is pressed in the window you are working in. Shorter clenches (chewing, talking) and longer ones (yawns) do nothing, and nothing fires again for 1.5 s. A small window stays on top in the corner without ever taking the keyboard: the clench strength, how long the clench has been held (green = long enough), the last result, **Pause**, `-` / `+` sensitivity (remembered) and **Quit**. Every clench of 0.3 s or more goes to `data/switch_log.csv`, switched or not and why, for tuning. Options: `--keys alt+tab` (any combination: `ctrl+pagedown`, `win+tab`, `ctrl+shift+tab`, ...), `--at-hold` (switch once the clench is long enough instead of on letting go: quicker, but a yawn switches too), `--min 0.8 --max 2.5`, `--dry-run` (show and log, press nothing), `--sim` (simulated long clenches; keys are never pressed). Run `hub` first to use it beside another app. Windows does not let it press keys in programs running as administrator. |
| `python xm20.py hub` | Shares the band with several apps at once; see "Connecting a band". Prints the band's state and how many apps are reading every 5 s. `--sim` shares a simulated band. |
| `python xm20.py drone` | Focus Drone, a viewer: the drone flies on by itself and its height follows your live focus, with the last minute drawn as a trail behind it. `M` (or Up / Down on the name screen, or `--model svm|nocal|singlem|brainflow`) picks the model that flies it: your focus model, no calibration, SingLEM or BrainFlow. `U` change person, `K` keyboard demo, `P` pause. |
| `python xm20.py adapt` | Adaptive focus environment: reacts only to sustained focus changes (60 s smoothing, hysteresis, 3 min dwell, 10 min cooldown, max 3 changes/hour). On sustained low focus the **screen warms** from 6500 K to 4500 K over 90 s (Windows gamma ramp, never below 3400 K) and the **sound** crossfades over 20 s from brown noise at 0.20 to pink noise at 0.25 (or a WAV in `sounds/`); recovery undoes both. Only the app's own volume, capped at 0.5. A small window shows the state with **Pause** (hold the room as it is) and **Quit**. Screen colours and sound are restored on Quit, Ctrl+C, closing the console, or a crash; after a hard kill the next start, or `--reset-screen`, restores them. Warns if Night Light or f.lux is on. Logged to `data/adapt.db`. `--user NAME`, `--sim`, `--seconds N`, `--no-sound`, `--no-screen`, `--no-window`, `--dry-run` (touch nothing), `--demo [FADE_S]` shows both environments in about 35 s, `--simulate-score [scenario]` runs scripted scenarios instantly. Tests: `python -m unittest discover tests`. |

Every app that uses the band accepts `--sim` for synthetic data without it, and `--user NAME` where it makes sense.

**Simulated sessions stay out of the models.** A `collect` or `collect1` session recorded from a made-up signal is
saved like any other, with an empty `<session>.sim` file beside it and `sim` = 1 in `data/focus/sessions.csv`, and
training leaves it out: of a person's own model, of the shared model, and of their SingLEM classifier. The signal
counts as made up with `--sim` and also when the app read it through `hub --sim`, which the app is not told about
when it starts; a nap recorded that way is marked simulated too. The model's report says how many simulated
sessions were left out. A name that has simulated sessions and nothing else gets no model at all: `collect --sim`
runs to the end, saves the session and then says that no model is trained from a made-up signal. The focus app
marks every second of a made-up signal in its log (`sim` = 1), and `focus --report` leaves those seconds out and
says how many minutes they were.

The tools print to the terminal and open no window:

| Tool | What it does |
|---|---|
| `python tools.py train [user]` | Retrain the focus model from saved sessions. |
| `python tools.py report [user]` | Print the saved model's report. |
| `python tools.py models` | List users with data and models. |
| `python tools.py relabel [user]` | Works out the steady / unsteady labels of every collect1 session again, from the letters, key presses and answers saved in its `.task.json`, with the rules as they are now in `xm20/steady.py`. Nothing has to be recorded again when a rule changes. It prints each session's label counts before and after and its label checks; retrain afterwards. |
| `python tools.py scan [ADDRESS]` | BLE scan, or dump a device's services and 30 s of raw bytes. |
| `python tools.py pretrained-setup` | Builds the separate Python 3.11 environment for the SingLEM and BrainFlow readings, once (about 250 MB to download, kept in `%LOCALAPPDATA%\xm20\pretrained`). `--check` says whether it is there and working. |
| `python tools.py pretrained-train [user]` | Trains the person's SingLEM classifier now and prints its leave-one-session-out score. The apps do this by themselves when the person's sessions have changed. |
| `python tools.py napscore [user]` | Scores that person's newest nap with ezscore-f and prints its stages beside the key presses. `--session NAME` picks another nap, `--list` shows every saved nap, `--keys` prints the key-press result only, `--model ez6rt` uses the scorer's live model. |
| `python tools.py ezscore-setup` | Builds what ezscore-f needs, once: Python 3.11, TensorFlow 2.15 and a copy of ezscore's repository with its models, in `%LOCALAPPDATA%\xm20\ezscore` (about 2 GB, outside this folder). Then scores ezscore's demo night as a self-test. `--check` only reports. |

## How the pieces fit

```
xm20.py                 the apps (python xm20.py <command>), a thin wrapper around xm20/cli.py
xm20app.py              the home window, the same as python xm20.py home
tools.py                the terminal tools (python tools.py <command>), the same wrapper
pyproject.toml          project metadata and the `xm20` and `xm20-tools` commands for `pip install -e .`
requirements.txt        the dependencies (pyproject.toml reads them from here)
xm20/
  cli.py                both command lines: which command starts which app or tool
  stream.py             Bluetooth connection in a background thread (finds the band by name, remembers the
                        last one), auto-reconnect, ThinkGear parser,
                        clench / blink detection with adaptive thresholds, simulation mode
  features.py           signal maths: spectra, 1/f fit, periodic band power, Hjorth, muscle
  nap.py                the nap recorder's logic: which press answers which tick, the sleep onset by the key
                        presses, the awake / asleep label of each half-minute, the samples on an even time grid
  sleepscore.py         the ezscore-f side test: its environment, scoring a nap, the comparison with the key presses
  ezscore_runner.py     the one file that runs inside ezscore-f's own Python 3.11, not the toolkit's
  pretrained.py         live readings from SingLEM and BrainFlow, two models trained on other people's EEG:
                        their environment, the link to it, and the usual smoothing and levels on a reading
  pretrained_runner.py  the one file that runs inside that environment: filtering, SingLEM's numbers, the
                        person's classifier on them, BrainFlow's score
  steady.py             collect1's logic: letter sequence, which press belongs to which letter, the steadiness
                        trace, the steady / unsteady label of each second and the checks on those labels
  profile.py            the name rule and the "current user" pointer
  focus_model.py        the focus model: feature rows (shared by training and live use), raw-EEG replay,
                        per-session re-centring, RBF-SVM with grouped validation, FocusClassifier with
                        smoothing, hysteresis, lenient dwell and the four live levels
  svm.py                read-only copy of the first SVM focus model, kept for reading; it no longer imports
  ui.py                 colours, beep, connection status for the Tk apps
  launcher.py           the home window without its window: the list of tiles, holding and sharing the band,
  activity.py           what a person recorded lately, for the home page: this week's days and the latest
                        focus log, nap, breathing break and calibration (reads the logs, nothing else)
                        starting and closing the apps as their own programs, and what they printed
  soundscape.py         adapt's sound: seamless looping noise / WAV, equal-power crossfades, own volume only
  screen.py             adapt's screen warmth: gamma ramp per display, gradual fades, backup and guaranteed reset
  paths.py              where data/ and models/ live
  apps/                 home, focus_collect, focus_collect1, breathe, nap, nap_viewer, focus, viewer, flappy, drone,
                        adapt, switch, hub, scan
tests/                  unit tests, no band needed (python -m unittest discover tests)
experiments/            one-off studies behind the numbers in documentation/ (public data, short calibration)
launchers/              double-click .bat files (Windows)
sounds/                 optional WAVs for adapt (e.g. rain.wav; set it as the low_focus sound in adapt's CONFIG)
documentation/          everything that is not code: three summaries (basics, ML in EEG, usage cases), the full
                        research reports and their notes, and DEVICE.md (the band's identity, UUIDs, packet format)
data/                   generated, git-ignored: focus sessions with their raw EEG, naps, logs, raw captures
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
in `focus_model.py`, 2.5 points below the original 30 / 55 / 80%), and so is the dwell: a higher level shows
after 2 s, a lower one only after 6 s, so a short dip is not called distraction. A false "you are distracted"
is the most annoying mistake this kind of system makes.

| Level | Smoothed focus probability |
|---|---|
| deep focus | 77.5% and above |
| focused | 52.5 to 77.5% |
| distracted | 27.5 to 52.5% |
| much distracted | below 27.5% |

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
- `M` changes the model that flies the drone (Up / Down on the name screen, or `--model`): your focus model
  (the default), "no calibration", SingLEM, or BrainFlow's mindfulness score. The last two need
  `python tools.py pretrained-setup` once. A change of model starts a fresh trail. On Ben's five sessions the
  focus model called 70% of seconds right, SingLEM 65% and BrainFlow's score no more than a coin would, so the
  other models are there to be compared, not because they read focus better.
  With `--sim`, hold Space to make the simulated brain focus.

## Nap recorder

`python xm20.py nap` (or `launchers/Nap.bat`) records a nap and then shows its signal. The recording is the second of three planned stages, taken from
`documentation/reports/Entrainment and vehicle sleep.md` (items 3 and 6): a plain nap timer, a recorder, and
only then waking timed by sleep, as an experiment against the plain timer. The recorder's alarm is that plain
timer. Nothing here detects sleep or times the alarm by it.

**The label.** A quiet tick plays every 20 to 30 s, never at a fixed pace, and you press any key or click when
you hear it. A sleeping person stops answering. From the saved times (`xm20/nap.py`):

| | Rule |
|---|---|
| answered | a press within 10 s of a tick; each press answers the newest tick, once |
| sleep onset | the first tick of the first 3 missed in a row, about a minute without an answer |
| each half-minute | awake when every tick in it was answered, asleep when none was, mixed otherwise |

Only the times are saved, so a rule can change without recording again. Two limits: people keep answering
through part of the lightest sleep (N1) and stop for good around N2, so this onset is later than the first
drowsiness; and a missed tick can be a tick that was too quiet, which is why the volume is set by ear first
(clear to hear, easy to sleep through) and kept for next time.

**Practical.** The tick goes to the computer's default sound device, which is the band when it is connected
as a Bluetooth headset. The window goes full screen and black, the computer is kept awake, and the recording is
rewritten every minute, so a crash loses a minute at most. Closing the laptop lid still puts it to sleep.
A nap is `data/nap/<name>/<date_time>.raw.npz` (the raw EEG, in a collect session's layout) and
`<date_time>.nap.json` (every tick and key press, the contact every 10 s, the settings).

**The viewer** opens when the nap ends, and for any saved nap with `python xm20.py nap --show`. It is laid
out like the figures ezscore makes of a night, from the top:

| | What it shows |
|---|---|
| chances | the chance ezscore-f gives each stage at each moment, stacked so that they fill the height: N1 at the bottom, then N2, N3, REM, awake and artifact, each in its own colour |
| stages | the stage it picked, on one row per stage (artifact, awake, REM, N1, N2, N3 from the top), with a thin line joining the rows |
| picture | the whole nap as a picture of its frequencies: time runs left to right, 0 to 30 Hz bottom to top, blue for little of a frequency, through yellow, to dark red for much of it. A grey band is a stretch where the band sent nothing |
| ticks | one dot per tick, filled when you answered it and a ring when you did not, with a line where the answers stopped and one where the alarm began |
| bottom | 30 seconds of the signal itself, with drift below 0.5 Hz and everything above 40 Hz (mains hum among it) taken out, at the place marked on the picture. The ticks and key presses in those 30 seconds are marked. The height scale is the same all through the nap |

The two ezscore-f graphs need something from the scorer. Once `python tools.py napscore` has scored a nap, they
show that score, which was made with the whole nap in view. Otherwise they show the readings made while the nap
ran, if it was recorded with the live view. The line above them says which. A nap with neither shows the
picture, the ticks and the signal alone. Both graphs are the scorer's guess and are unchecked on this band.

Click the graphs, or press `Left` / `Right`, to move the 30 seconds; it starts where the answers stopped.
`Up` / `Down` go through the saved naps, and the mouse over the graphs reads out the time and frequency
under it, with the stage ezscore-f gave then and its chance.

**The live view.** Press `V` on the start screen (or start with `--live`) and the nap is recorded with the same
graphs on screen instead of a black one, drawn as the signal comes in: the frequency picture growing to the
right, the ticks, and the newest 30 seconds of signal. Above them is what the ezscore-f sleep scorer (next
section) says about the last 30 seconds: awake, N1, N2, N3, REM or artifact, how sure it is, and the chance it
gives each. It is asked again every 10 seconds, and each answer carries the two ezscore-f graphs at the top a
step further; the answers are saved with the nap and shown in the viewer afterwards. The choice of `V` is kept for next time.

The scorer takes about a minute to load after `V` is pressed (the top line says when it is ready), and its
first reading comes 30 seconds into the nap. Without ezscore-f installed the live view shows the signal alone.
Three things to keep in mind. The reading is unchecked on this band, like everything from this scorer. A live
reading knows only the past: on ezscore's demo night it gave the same stage as the reading made afterwards on
the whole night in 79% of half-minutes, and the same awake-or-asleep call in 92%. And a lit screen is not a good
thing to nap in front of, so the live view is for watching, or for someone else to watch; the black screen
stays the default.

`python xm20.py nap_viewer` (or `launchers/Nap Viewer.bat`) is that live view alone: it opens straight onto the
graphs and the scorer's reading, with no ticks, no alarm and nothing saved.

### ezscore-f, a side test

[ezscore-f](https://github.com/coonwg1/ezscore) (Coon et al. 2025, MIT licence) is a ready-made sleep scorer
for forehead EEG: wake, N1, N2, N3, REM or artifact for every 30 s. It needs Python 3.9 to 3.11 with TensorFlow
2.15, so it cannot run in the toolkit's own Python. `python tools.py ezscore-setup` builds it a separate
environment once; after that `python tools.py napscore` scores a saved nap in the terminal (the result is saved
beside the nap as `<date_time>.ez6.json`), and the nap app's live view shows its reading while a nap runs.

It is a test, not a feature, for three reasons:

- It was trained on the ZMax band's two forehead channels. The XM20 has one, so the scorer gets that channel and
  a copy of it 2 s later as the second. The left-right difference that carries the sideways eye movements of REM
  sleep is gone either way.
- The XM20 seems to pass little below 3 Hz, where the slow waves of deep sleep are. That was seen in awake
  recordings and has not been measured on a sleeping one.
- Only the key presses know whether you slept. So the report prints the scorer's stages above the key presses,
  half-minute by half-minute, counts how often the two agree on awake or asleep, and gives the share that calling
  every half-minute by the commoner label would have reached. A score that does not beat that share shows nothing.

`ezscore-setup` ends with a self-test on ezscore's own demo night (one person, ZMax band, 802 half-minutes): the
toolkit's runner must give exactly the stages ezscore's own code gives, and it prints how much of the two-channel
result survives with one channel. Measured on 2026-12-02:

| Given to the scorer | Same stage | Wake it still finds |
|---|---|---|
| one channel and its copy 2 s later (what the toolkit does) | 82 to 84% | 75 to 90% |
| the same channel twice | 45% | 5% |
| channel and copy, after a gentle cut below 3 Hz | 64% | 65% |
| channel and copy, after a steep cut below 3 Hz | 49% | none: nearly everything becomes N2 |

So how the single channel is handed over matters a great deal, and the delay was chosen on that one night. The
last two rows are the open question for this band: if it cuts low frequencies steeply, the scorer will show
sleep where you were awake, and the key presses printed under its stages will say so. ezscore's own scoring function fails
on recordings under 50 minutes, so the runner has its own prediction loop; the preprocessing is ezscore's,
unchanged.

## Development

```bash
pip install -e .
python -m unittest discover tests
```

The tests need no band and take about a minute. They cover the signal maths, the focus model
and its validation, collect's and collect1's labelling, the nap recorder's rules, and adapt's state machine, screen
and sound. Every app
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

- **Not connected**: band off, XNeuro still connected on the phone, or another XM20 app still open (start
  `python xm20.py hub` first to run two apps at once).
- **The switch does nothing**: watch its lower bar. Blue that never turns green means the clench is let go too
  early; orange means it was held too long. A top bar that never reaches the white line needs a lower
  sensitivity (`-`). Keys are not pressed in `--dry-run`, `--sim`, or into programs running as administrator.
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
