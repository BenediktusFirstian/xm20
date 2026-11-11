# XM20 EEG headband toolkit

Python tools for the **NGTeco x WAGAWAGA XM20** (ZKBrain *XMind20*): a Bluetooth headband with one dry
forehead EEG electrode and open-ear speakers, launched by ZKTeco in October 2026. The band streams raw
EEG over Bluetooth Low Energy with no pairing and no app required, so this repository talks to it directly:
live dashboard, per-user calibration, a focused / unfocused classifier, a live focus-level display, and a
clench-controlled game.

Everything runs on Windows, macOS or Linux with Python 3.11+. Nothing is sent anywhere; all data stays in `data/`.

## Install

```bash
pip install -r requirements.txt
```

On Windows, Smart App Control blocks the unsigned Bluetooth library that `bleak` needs. If `python xm20.py scan`
fails with "Application Control policy has blocked this file", Smart App Control has to be off.

## Quick start, in this order

Switch the band on, put it on bare forehead skin, and close the XNeuro phone app (the band accepts one
connection at a time). Then, from the repository root:

```bash
python xm20.py scan              # optional: confirms the band is visible as XMind20
```

```bash
python xm20.py baseline          # 1. ~1 min per person: name, contact check, eyes open / closed
```

```bash
python xm20.py collect           # 2. ~2.5 min: focus / relax blocks, then the focus model is trained and reported
```

```bash
python xm20.py focus             # 3. live level: DEEP FOCUS / FOCUSED / DISTRACTED / MUCH DISTRACTED
```

Close each window before starting the next app. The `launchers/` folder has double-click `.bat` files for the
same commands, numbered in this order.

Repeat step 2 on another day or two; every run retrains on all of that user's sessions and the model
usually only becomes solid after two or three.

## Commands

| Command | What it does |
|---|---|
| `python xm20.py baseline` | Per-user calibration. Saves `data/profiles/<name>.json` and makes that name the current user. |
| `python xm20.py collect` | Alternating FOCUS / RELAX blocks with labels, then trains `models/<name>_focus.joblib`. The start screen picks 2 to 8 blocks and shows what that name already has; every session adds to the same person's earlier ones and the model retrains on all of them (before / after accuracy shown). A first session needs 4+ blocks to train. FOCUS blocks take turns between letter counting and a typing test (accuracy, net speed and pauses; seconds spent in a pause are left out of training). Options: `--blocks 6` (pre-select, total), `--block-s 45`, `--task letters` / `typing` / `subtract` (one focus task only). |
| `python xm20.py focus` | Live focus level with timeline and per-level time. Asks for your name first (`--user NAME` skips it). Logs to `data/focus_log/<name>/<date>.csv`. `--report [YYYY-MM-DD]` prints an hourly summary. |
| `python xm20.py viewer` | Two live graphs, the raw EEG and the brainwave bands (delta to gamma, share of the signal over the last minute), plus an info panel with a **predicted state** worked out from the raw EEG alone, and the reason for it. No user, profile or model, and nothing saved unless `--log` (raw CSV appends to `data/raw/`). `--seconds N` auto-stops. |
| `python xm20.py flappy` | Flappy Bird controlled by jaw clenches. `+`/`-` sensitivity, `B` blink-flap, `R` restart, `Esc` quit. |
| `python xm20.py drone` | Focus Drone, a viewer: the drone flies on by itself and its height follows your live focus, with the last minute drawn as a trail behind it. `U` change person, `K` keyboard demo, `P` pause. |
| `python xm20.py adapt` | Adaptive focus environment: reacts only to sustained focus changes (60 s smoothing, hysteresis, 3 min dwell, 10 min cooldown, max 3 changes/hour). On sustained low focus the **screen warms** from 6500 K to 4500 K over 90 s (Windows gamma ramp, never below 3400 K) and the **sound** crossfades over 20 s from brown noise at 0.20 to pink noise at 0.25 (or a WAV in `sounds/`); recovery undoes both. Only the app's own volume, capped at 0.5. A small window shows the state with **Pause** (hold the room as it is) and **Quit**. Screen colours and sound are restored on Quit, Ctrl+C, closing the console, or a crash; after a hard kill the next start, or `--reset-screen`, restores them. Warns if Night Light or f.lux is on. Logged to `data/adapt.db`. `--user NAME`, `--sim`, `--seconds N`, `--no-sound`, `--no-screen`, `--no-window`, `--dry-run` (touch nothing), `--demo [FADE_S]` shows both environments in about 35 s, `--simulate-score [scenario]` runs scripted scenarios instantly. Tests: `python -m unittest discover tests`. |
| `python xm20.py scan [ADDRESS]` | BLE scan, or dump a device's services and 30 s of raw bytes. |
| `python xm20.py train [user]` | Retrain the focus model from saved sessions. |
| `python xm20.py report [user]` | Print the saved model's report. |
| `python xm20.py models` | List users with data and models. |

Every app accepts `--sim` for synthetic data without the band, and `--user NAME` where it makes sense.

## How the pieces fit

```
xm20.py                 entry point (python xm20.py <command>)
xm20/
  stream.py             Bluetooth connection in a background thread, auto-reconnect, ThinkGear parser,
                        clench / blink detection with adaptive thresholds, simulation mode
  features.py           2 s window -> relative band powers (delta..gamma) and derived indices
  profile.py            per-user baseline profiles (JSON) and the "current user" pointer
  focus_model.py        the focus model: feature extraction (shared by training and live use),
                        per-session re-centring, L1 logistic regression with leave-blocks-out
                        validation, FocusClassifier with smoothing, hysteresis and the four live levels
  svm.py                read-only copy of the old RBF-SVM focus model, kept for reading; nothing uses it
  ui.py                 colours, beep, connection status for the Tk apps
  soundscape.py         adapt's sound: seamless looping noise / WAV, equal-power crossfades, own volume only
  screen.py             adapt's screen warmth: gamma ramp per display, gradual fades, backup and guaranteed reset
  paths.py              where data/ and models/ live
  apps/                 baseline, focus_collect, focus, viewer, flappy, drone, adapt, scan
launchers/              double-click .bat files (Windows)
sounds/                 optional WAVs for adapt (e.g. rain.wav; set it as the low_focus sound in adapt's CONFIG)
docs/DEVICE.md          what we know about the band: identity, UUIDs, packet format, unknown bytes
data/                   generated, git-ignored: profiles, focus sessions, logs, raw captures
models/                 generated, git-ignored: trained focus models
```

## The focus model, briefly

Every second the last two seconds of raw EEG become about two dozen numbers: relative power in delta,
theta, alpha, beta and gamma; ratios such as alpha/beta and beta/(alpha+theta); spectral flatness;
roughness (muscle energy) and amplitude; the band's own attention, meditation and eight band powers.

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
any second with a clench, blink, big movement or poor contact, and any typing second spent in a pause are
excluded.

First every feature is z-scored against the session it came from, because the same person's numbers shift
from one session to the next (contact, skin, time of day). In training that is each collect session's own
mean and spread; live it is a running average of the current session's clean seconds, which starts from the
training sessions' average and then follows this session slowly (15 min time constant). A state held for a
long time therefore drifts towards the middle: the estimate is partly relative to your recent level. Adapt
freezes that average while it has changed the room.

The classifier is an L1-regularised logistic regression, class-balanced, with a fixed penalty (no search).
It gives probabilities directly, and the L1 penalty switches off features that do not help; the report lists
the weights it kept. It replaced an RBF support vector machine on 2026-11-11 after a comparison of eight
classifiers; the SVM version is kept, unused, in `xm20/svm.py`. A model trained by the old SVM is ignored
until `python xm20.py train` rebuilds it.
It is validated leave-blocks-out: whole blocks are held out, never random windows, because neighbouring
windows overlap. The report also shows what the band's built-in attention score reaches on its own, as
the bar the model has to beat, and which features separated the classes. A model that fails to beat that
bar is saved but not used; the apps fall back and say so.

### One person, one name

A person's baseline (`data/profiles/<name>.json`) and focus model (`models/<name>_focus.*`) are stored
under the same name. The focus app and the Focus Drone open with a name screen (last user pre-filled,
known users listed) that shows what exists for that name, then use the best source available:

1. **Focus model**, when it is usable (it beats the band's attention score in validation).
2. **Shared 'user' model**, when the person has no usable model of their own (see below).
3. **Baseline**, otherwise: each second is compared with that person's resting eyes-open baseline.
   More engagement (beta / (alpha + theta)), less alpha/beta and higher attention than at rest push the
   estimate up; resting reads about 45%.
4. **Shared 'user' baseline**, when the person has no baseline either.
5. **Band attention score**, when there is no data at all.

`python xm20.py models` lists every known user, what data they have and which source the apps will use.

### No name: the shared "user"

`user` is everyone on this band at once. Leave the name empty in focus, drone or adapt (or pick `user`) and the
apps use it; a new name without data of its own falls back to it too.

- **Shared baseline** (`data/profiles/user.json`): everyone's resting baselines averaged. Baselines with
  "no alpha response" are left out once a better one exists. Rebuilt after every `baseline`.
- **Shared model** (`models/user_focus.*`): every person's `collect` sessions pooled into one model, rebuilt after
  every `collect` (or `python xm20.py train user`). It is validated **leave-one-person-out**: each person is held
  out in turn and scored by a model trained on everyone else, because the question is how it does on someone it has
  never seen. It is used only with 2+ people and when it beats the band's attention score.
- With no data from anyone, `user` is the band's own attention score, which is NeuroSky's algorithm tuned on
  their population data.
- `user` is reserved: baseline and collect refuse it, and choosing it never changes the "current user".

A shared model is weaker than a personal one, because heads and electrode positions differ; it is the best
guess for someone the toolkit has never met.
The viewer has no user: it only shows the band's live data, and its predicted state compares the bands with the same session's quiet seconds. Flappy only uses jaw clenches.

Live, the probability is smoothed and mapped to four levels with hysteresis and a 2 s dwell:

| Level | Smoothed focus probability |
|---|---|
| deep focus | 80% and above |
| focused | 55 to 80% |
| distracted | 30 to 55% |
| much distracted | below 30% |

## Focus Drone

`python xm20.py drone` (or `launchers/Drone.bat`) is a viewer, not a game: it turns the live focus number into
altitude. It is the same smoothed probability the focus app shows, from that person's data (see "One person, one
name"). The drone flies on by itself; concentrating raises it and relaxing lowers it.

- The coloured trail behind the drone is the last minute of focus, with a mark every 15 s. The left scale names the
  four levels; the top bar shows the current level, how long it has held, and the share of time in each level.
- The estimate updates once a second and is smoothed, so the drone answers in two to four seconds, not instantly.
- Clench, blink and poor-contact seconds hold the last value. The view stops while the band is disconnected or
  still waiting for its first estimate.
- `U` changes person, `P` pauses, `K` switches to keyboard control with the arrow keys for demos without the band.
  With `--sim`, hold Space to make the simulated brain focus.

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
- **Off skin / poor contact**: slide the band below the hairline, press for a few seconds, a damp forehead helps.
- **Baseline says "no alpha response"**: eyes drifted or weak frontal alpha. Redo once with a fixed gaze.
- **Report says the model will not be used**: the conditions did not differ enough. Do another `collect`
  session, keep the gaze on the dot, and keep the face still.
- **Windows Bluetooth settings never show the band**: expected. The apps open a temporary BLE link instead of pairing.
