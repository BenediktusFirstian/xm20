# XM20 quick guide

A short tour of this repository: what it is, how to run it, and what each file is for. The
[manual](documentation/MANUAL.md) has the full detail on every command and on how the focus model works.

## What this is

Python tools for the XM20 headband, which has one EEG electrode on the forehead and sends its signal over
Bluetooth. The tools show the live signal, learn what your focused and relaxed states look like, and then show
your focus level live.

## What you need

- Python 3.11 or newer
- The XM20 band, switched on and sitting on bare forehead skin. Without the band, add `--sim` to any command to
  run it on fake data.
- On Windows, Smart App Control must be off, or the Bluetooth library is blocked.

## Install

Open a terminal in this folder and run:

```bash
pip install -r requirements.txt
```

## Run it

The apps open a window and all have the same shape:

```bash
python xm20.py <command>
```

Run `python xm20.py` alone to list them. On Windows you can also double-click a file in `launchers/`.

Or open everything from one window:

```bash
python xm20app.py
```

The home window holds the band and shows whether it is connected. The **Person** button at the top changes who
is using the band, and **Connect** opens the viewer to watch the band connect. Three cards (beside your work,
sessions, views and games) each open a page with a tile for every app below. Under them, **This week** ticks
the days you recorded something and **Recent** shows your latest focus, nap, breathing break and calibration. Each app still opens in its own
window, and several can run at once.

Without the home window, only one app can use the band at a time, so close one window before starting the
next, or start `python xm20.py hub` first: while it runs, every app reads the band through it. Close the XNeuro phone
app too, because it holds the band's connection.

### First time, in this order

| Step | Command | What happens |
|---|---|---|
| 1 | `python xm20.py viewer` | Connects the band and shows its signal. Close it when the signal reads good. |
| 2 | `python xm20.py collect` | About 5 minutes. You type your name and do focus and relax blocks, then your focus model is trained. |
| 3 | `python xm20.py focus` | Shows your live focus level. |

Repeat step 2 on another day or two. The model usually becomes reliable after two or three sessions.

### Connecting a band

There is no address to type and nothing to pair. Run the viewer and it connects by itself:

- The band you used last is saved and connects whenever it is in range.
- With no saved band, or when the saved one does not show up within 6 seconds, the nearest band connects and
  is saved instead. This is how a new band is added.
- Press `N` in the viewer to switch to another band in range at once.

The other apps connect to the same saved band.

### The apps: `python xm20.py <command>`

| Command | What it does | Needs the band |
|---|---|---|
| `home` | The home window: holds the band and starts every app from a tile (also `python xm20app.py`) | yes (it has a simulation switch) |
| `viewer` | Live EEG graph and brainwave bands; connects and switches bands | yes |
| `collect` | Calibration: focus and relax blocks, about 5 minutes | yes |
| `collect1` | A longer calibration inside one letter task, about 22 minutes | yes |
| `focus` | Live focus level | yes |
| `drone` | Your focus drawn as a drone's height | yes |
| `adapt` | Warms the screen and changes the sound when focus stays low | yes |
| `flappy` | Flappy Bird, played by clenching your jaw | yes |
| `breathe` | A 4-minute paced breathing break | no |
| `switch` | Hold a jaw clench for about a second to press Ctrl+Tab (or other keys) in the window you work in | yes |
| `hub` | Shares the band so several apps can run at once: start it first and leave it open | yes |
| `nap_viewer` | Just the live view: the signal as it comes in and the ezscore-f sleep scorer's reading. No ticks, no alarm, nothing saved | yes |
| `nap` | Nap recorder: records a nap with a quiet tick every 20 to 30 s that you answer with a key, wakes you, then shows the recorded signal. `V` before the nap shows the signal and the ezscore-f sleep scorer's reading live instead of a black screen | yes (`nap --show` opens saved naps without it) |

### The tools: `python tools.py <command>`

These print to the terminal and need no band, except `scan`.

| Command | What it does |
|---|---|
| `train` | Retrains your focus model from saved sessions |
| `report` | Prints your model's report |
| `models` | Lists users and their models |
| `relabel` | Works out the `collect1` labels again after a rule change |
| `scan` | Lists every Bluetooth device in range, for troubleshooting |
| `napscore` | A side test: scores a saved nap with the ezscore-f sleep scorer and prints its stages beside your key presses |
| `ezscore-setup` | Builds the separate Python 3.11 environment ezscore-f needs, once (about 2 GB) |
| `pretrained-setup` | Builds the separate environment for the SingLEM and BrainFlow readings in the focus app and the drone, once (about 1 GB) |
| `pretrained-train` | Trains your SingLEM classifier now and prints its score (the apps do it by themselves) |

Try it without the band:

```bash
python xm20.py viewer --sim
```

## The files

```
xm20.py              start here, the apps: python xm20.py <command>
xm20app.py           the home window: every app from one place
tools.py             the terminal tools: python tools.py <command>
guide.md             this guide
README.md            the introduction
CHANGELOG.md         what changed in each version
CONTRIBUTING.md      how to set up, test and commit a change
requirements.txt     the libraries to install
pyproject.toml       project settings, used by pip install -e .

xm20/                the code
  cli.py             matches each command to its app or tool
  stream.py          talks to the band over Bluetooth (or through the hub); finds blinks and clenches
  clench_switch.py   the clench switch's rules: what counts as a long clench, and pressing the keys
  features.py        the signal maths: turns raw EEG into numbers
  focus_model.py     the focus model: training, testing, live levels
  rawfocus.py        a focus estimate that needs no calibration
  steady.py          the labelling rules for collect1
  nap.py             the nap recorder's rules: which key press answers which tick, when the answers stopped
  sleepscore.py      runs the ezscore-f sleep scorer on a nap and compares it with the key presses
  ezscore_runner.py  the part of that which runs inside ezscore-f's own Python 3.11
  profile.py         user names and the current user
  screen.py          screen warmth, for adapt
  soundscape.py      sound, for adapt
  ui.py              shared colours and beeps
  launcher.py        what the home window does: shares the band, starts and closes the apps
  activity.py        what the home page shows of your week and your latest recordings
  paths.py           where data/ and models/ live
  svm.py             an old copy of the first model, kept for reading only
  apps/              one file per command: focus_collect.py, focus_collect1.py, focus.py,
                     viewer.py, drone.py, flappy.py, adapt.py, breathe.py, nap.py, nap_viewer.py, scan.py,
                     switch.py, hub.py, home.py

launchers/           double-click .bat files for Windows
tests/               automatic checks of the code
experiments/         one-off studies on public data
documentation/       the full manual (MANUAL.md) and the research: summaries, reports and notes

data/                your recordings and logs (made when you run the apps)
models/              your trained focus models (made when you run the apps)
```

`data/` and `models/` are created by the apps and are not part of the git repository. Nothing is sent anywhere.

## Where your data goes

| What | Where |
|---|---|
| Calibration sessions, with their raw EEG | `data/focus/<your name>/` |
| Live focus logs | `data/focus_log/<your name>/` |
| Recorded naps: raw EEG, ticks and key presses | `data/nap/<your name>/` |
| Your trained model | `models/<your name>_focus.joblib` |

## Check that the code works

```bash
python -m unittest discover tests
```

This needs no band and takes about a minute.

## If something goes wrong

| Problem | What to do |
|---|---|
| Not connected | Switch the band on, close the XNeuro phone app, and close any other XM20 window. |
| Bluetooth error | Switch the computer's Bluetooth on. |
| The wrong band connects | Open the viewer and press `N` to switch to the other band. |
| Off skin | Slide the band below the hairline and press it for a few seconds. A damp forehead helps. |
| "Too noisy" | Keep your jaw and forehead still, and check the contact. |
| The model will not be used | Do another `collect` session, with your eyes on the dot and your face still. |

## Read more

- [documentation/MANUAL.md](documentation/MANUAL.md): every command and option, and how the focus model works
- [documentation/README.md](documentation/README.md): the research behind it, starting with three short summaries
