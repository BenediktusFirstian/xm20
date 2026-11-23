# XM20 quick guide

A short tour of this repository: what it is, how to run it, and what each file is for. The
[README](README.md) has the full detail on every command and on how the focus model works.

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

Every command has the same shape:

```bash
python xm20.py <command>
```

Run `python xm20.py` alone to list the commands. On Windows you can also double-click a file in `launchers/`.

Only one app can use the band at a time, so close one window before starting the next. Close the XNeuro phone
app too, because it holds the band's connection.

### First time, in this order

| Step | Command | What happens |
|---|---|---|
| 1 | `python xm20.py scan` | Optional. Checks that the band is visible, as `XMind20`. |
| 2 | `python xm20.py collect` | About 5 minutes. You type your name and do focus and relax blocks, then your focus model is trained. |
| 3 | `python xm20.py focus` | Shows your live focus level. |

Repeat step 2 on another day or two. The model usually becomes reliable after two or three sessions.

### All the commands

| Command | What it does | Needs the band |
|---|---|---|
| `scan` | Looks for the band over Bluetooth | yes |
| `viewer` | Live EEG graph and brainwave bands | yes |
| `collect` | Calibration: focus and relax blocks, about 5 minutes | yes |
| `collect1` | A longer calibration inside one letter task, about 22 minutes | yes |
| `focus` | Live focus level | yes |
| `drone` | Your focus drawn as a drone's height | yes |
| `flappy` | Flappy Bird, played by clenching your jaw | yes |
| `adapt` | Warms the screen and changes the sound when focus stays low | yes |
| `breathe` | A 4-minute paced breathing break | no |
| `train` | Retrains your focus model from saved sessions | no |
| `relabel` | Works out the `collect1` labels again after a rule change | no |
| `report` | Prints your model's report | no |
| `models` | Lists users and their models | no |

Try it without the band:

```bash
python xm20.py viewer --sim
```

## The files

```
xm20.py              start here: python xm20.py <command>
guide.md             this guide
README.md            the full manual
requirements.txt     the libraries to install
pyproject.toml       project settings, used by pip install -e .

xm20/                the code
  cli.py             matches each command to its app
  stream.py          talks to the band over Bluetooth; finds blinks and clenches
  features.py        the signal maths: turns raw EEG into numbers
  focus_model.py     the focus model: training, testing, live levels
  rawfocus.py        a focus estimate that needs no calibration
  steady.py          the labelling rules for collect1
  profile.py         user names and the current user
  screen.py          screen warmth, for adapt
  soundscape.py      sound, for adapt
  ui.py              shared colours and beeps
  paths.py           where data/ and models/ live
  svm.py             an old copy of the first model, kept for reading only
  apps/              one file per command: focus_collect.py, focus_collect1.py, focus.py,
                     viewer.py, drone.py, flappy.py, adapt.py, breathe.py, scan.py

launchers/           double-click .bat files for Windows
tests/               automatic checks of the code
experiments/         one-off studies on public data
documentation/       the research: summaries, reports and notes

data/                your recordings and logs (made when you run the apps)
models/              your trained focus models (made when you run the apps)
```

`data/` and `models/` are created by the apps and are not part of the git repository. Nothing is sent anywhere.

## Where your data goes

| What | Where |
|---|---|
| Calibration sessions, with their raw EEG | `data/focus/<your name>/` |
| Live focus logs | `data/focus_log/<your name>/` |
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
| Off skin | Slide the band below the hairline and press it for a few seconds. A damp forehead helps. |
| "Too noisy" | Keep your jaw and forehead still, and check the contact. |
| The model will not be used | Do another `collect` session, with your eyes on the dot and your face still. |

## Read more

- [README.md](README.md): every command and option, and how the focus model works
- [documentation/README.md](documentation/README.md): the research behind it, starting with three short summaries
