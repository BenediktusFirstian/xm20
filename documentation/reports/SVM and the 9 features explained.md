# The SVM, the 9 features and the whole program

Written 2026-11-13 from the code as it stands (features v3, model trained 2026-11-12).
The live model is in [xm20/focus_model.py](../../xm20/focus_model.py) and the signal maths in
[xm20/features.py](../../xm20/features.py). [xm20/svm.py](../../xm20/svm.py) is the old read-only copy; nothing uses it.

For the Fourier transform and the brainwave bands themselves, see
[How XM20 turns EEG into focus.md](How%20XM20%20turns%20EEG%20into%20focus.md).

## Contents

1. [The whole program in one picture](#1-the-whole-program-in-one-picture)
2. [The 9 features](#2-the-9-features)
3. [How the SVM works](#3-how-the-svm-works)
4. [From probability to the level on screen](#4-from-probability-to-the-level-on-screen)
5. [Training and testing](#5-training-and-testing)
6. [Where your model stands](#6-where-your-model-stands)

## 1. The whole program in one picture

```
band → stream.py → extract_row → re-centring → SVM → smoothing → level → apps
       256 Hz raw   9 features    z-score vs.   prob.   EMA      4 levels
       + blinks     per second    this session  0–1
```

| Step | Code | What happens |
|---|---|---|
| Signal | [stream.py](../../xm20/stream.py) | A background thread holds the Bluetooth link, parses the band's packets into raw EEG at 256 samples a second, and detects blinks and jaw clenches. |
| Features | `extract_row` in [focus_model.py](../../xm20/focus_model.py), maths in [features.py](../../xm20/features.py) | Once a second, the last 8 s of signal become 9 numbers. Section 2 covers them. |
| Re-centring | `SessionCentring` | Each feature is z-scored: expressed as its distance from this session's average, in units of this session's spread. |
| SVM | `calibrated_svm` | The 9 re-centred numbers go in, a focus probability from 0 to 1 comes out. Section 3. |
| Smoothing and level | `FocusClassifier` | The probability is smoothed and mapped to four levels. Section 4. |
| Apps | [xm20/apps/](../../xm20/apps/) | `focus` shows and logs the level, `drone` turns it into altitude, `adapt` changes screen warmth and sound on sustained low focus. |

Two apps skip the model. `viewer` uses fixed rules on the bands, and `flappy` uses only jaw clenches.

Training and the live apps call the same `extract_row`, so the model always sees numbers made the same way.

## 2. The 9 features

### Why these nine

One forehead electrode picks up three things besides the brain:

- **Eyes.** Blinks and eye movements dominate the signal below about 3 Hz.
- **Muscle.** Forehead and jaw muscle dominate above about 20–25 Hz.
- **Contact.** How well the electrode sits changes the size of the whole signal.

So the eight EEG features use 3–25 Hz only, and muscle gets one feature of its own, measured on purpose.

### The two windows

| Window | Length | Used by | Lag |
|---|---|---|---|
| Slow | last 8 s | `exponent`, `offset`, `theta`, `alpha`, `beta`, `engage` | about 4 s behind |
| Fast | newest 2 s | `mobility`, `complexity`, `muscle` | about 1 s behind |

The slow window is built like this:

1. Take a 2 s piece of signal every 0.5 s across the 8 s. That gives 13 overlapping pieces.
2. Turn each piece into a power spectrum: how much power the signal has at each frequency, in 0.5 Hz steps.
3. Set aside every piece that touches a blink or a clench, or that swings more than 600 units.
4. Average the remaining spectra in log units. The result is the slow spectrum, called `P` in the code.

A blink therefore does not cost the second. Its samples are cut out and the features come from the signal around it.
In `collect`, the slow window never reaches back past the start of its own block.

### 1 and 2. `exponent` and `offset`: the background

An EEG spectrum falls as frequency rises. Plotted with both axes in log units, that fall is roughly a straight line.
This line is the background activity, the part of the signal that is not a rhythm.

The code fits the line `log10(power) = offset − exponent × log10(frequency)` over 3–25 Hz.
It leaves 7–14 Hz out of the fit, so the alpha peak cannot bend the line.
The fit takes the median of the slopes between every pair of points, so one odd bin cannot tip it.

| Feature | What it is | How to read it |
|---|---|---|
| `exponent` | The steepness of the line. | Steeper means more slow activity relative to fast. A steeper slope goes with lower arousal. |
| `offset` | The height of the line (its value at 1 Hz). | The overall size of the background signal, at all frequencies together. |

The old theta/beta ratio was mostly a stand-in for `exponent`: when the line is steeper, theta is larger relative to beta, with no change in either rhythm.

`offset` also moves with electrode contact, which is one reason the re-centring matters.

### 3, 4 and 5. `theta`, `alpha`, `beta`: the rhythms

Each is how far the slow spectrum rises above the background line inside its band, averaged over the band, in log10 units.

| Feature | Band |
|---|---|
| `theta` | 4–8 Hz |
| `alpha` | 8–13 Hz |
| `beta` | 13–25 Hz |

How to read the number:

- 0 means no rhythm: the band holds only background.
- 0.3 means the band holds about twice the background power (10^0.3 ≈ 2).
- A negative value means the band sits below the line.

Measuring above the line is the point. Plain band power mixes the rhythm with the slope, so a change in the slope alone would look like a change in every band. These three change only when the rhythm itself changes.

### 6. `engage`: the engagement index

`engage` = log10 of beta power ÷ (alpha power + theta power), with beta capped at 25 Hz.
This is the NASA engagement index (Pope 1995).

Unlike features 3 to 5, it uses plain band power, not power above the line. It therefore partly repeats what `exponent` already says: a steeper slope lowers it.

In your data it separates focus from relax least of the nine (see the table below).

### 7 and 8. `mobility` and `complexity`: the shape of the signal

These are the Hjorth parameters. They come from the newest 2 s piece that misses every blink, using only its 3–25 Hz part.

| Feature | What it is | How to read it |
|---|---|---|
| `mobility` | The signal's typical frequency, in Hz. It always lies between 3 and 25. | Higher means the 3–25 Hz signal is dominated by faster activity. |
| `complexity` | How far the signal is from a single pure wave. | 1 is a pure wave at one frequency. Higher means a broader mix of frequencies. |

They overlap with features 1 to 6 but react faster, because they use 2 s instead of 8 s.

### 9. `muscle`: tension

`muscle` = log10 of the roughness of the raw signal over the last 2 s.
Roughness is the typical size of the jump from one sample to the next.

Sample-to-sample jumps are large for fast activity and small for slow activity. At 256 samples a second, a 100 Hz wave produces jumps about 15 times larger than a 5 Hz wave of the same size. At the forehead, fast activity is mostly muscle, so the number tracks forehead and jaw tension.

Blink samples are left out, so a blink's steep sides do not count as muscle.

This is the only feature that is not a brain signal. The training report runs the same test without it, to show how much of the score is EEG.

### When a second is thrown away

A second is flagged as an artifact, and not used for training or for updating the live estimate, when any of these holds:

- a jaw clench fell in the last 2.25 s
- the signal swung more than 600 units within any half second of the last 2 s
- the band reports poor contact (`poorSignal` of 25 or more)
- blinks and clenches left fewer than 2 clean spectra in the 8 s window

### Logged but not features

The band's own `attention` and `meditation` scores are logged and are the last fallback, but are not model inputs.
The blink rate is logged too. It is kept out of the model because the letters task suppresses blinking, so it would separate the blocks by eye behaviour, not by focus.

### What each feature did in your data

From `models/ben_focus.json` (kept on my computer, not in git), 5 sessions. The number is the gap between the focus average and the relax average, measured in units of the feature's spread (Cohen's d), after re-centring. Positive means higher during focus. By convention, 0.2 is a small gap, 0.5 medium, 0.8 large.

| Feature | Gap | During focus |
|---|---|---|
| `muscle` | −0.82 | less muscle roughness |
| `offset` | −0.57 | lower background level |
| `alpha` | +0.51 | more alpha rhythm |
| `theta` | +0.51 | more theta rhythm |
| `exponent` | −0.35 | flatter slope |
| `complexity` | −0.30 | closer to a single wave |
| `mobility` | +0.20 | slightly faster |
| `beta` | −0.11 | almost no difference |
| `engage` | +0.04 | no difference |

Two things to note:

- These are what your sessions showed, not general rules. Alpha rising during a focus task is the opposite of the textbook pattern for eyes-open attention.
- Each number rates one feature alone. The SVM uses all nine together, so a feature with a small gap can still help in combination.

## 3. How the SVM works

### The data it sees

Each clean second is one point made of 9 numbers. Each point from a collect session carries a label: focus or relax.

### Re-centring comes first

The same person's numbers shift from one session to the next with electrode contact, skin and time of day. A model trained on the plain numbers would read that shift as focus or relax.

- **In training,** each session's features are z-scored against that session's own average and spread.
- **Live,** the average is a running one. It starts from the average of your training sessions, then follows the current session slowly (15 min time constant).

The price: a state held for many minutes slowly becomes the new middle. The estimate is partly relative to your own recent level.

### The basic idea

An SVM (support vector machine) draws a boundary between the focus points and the relax points. Of all the boundaries that could separate them, it picks the one with the widest empty gap (the margin) on each side.

Only the points nearest the boundary decide where it goes. Those are the support vectors. The rest could be deleted without changing the model.

### The RBF kernel

Focus and relax cannot be separated by a flat surface, so the model uses an RBF (radial basis function) kernel, which lets the boundary curve.

To classify a new second, each support vector votes for its own class. A vote counts less the further that support vector is from the new point. The sum of the votes is the score:

```
score(x) = Σ  weight_i × label_i × exp(−gamma × distance(x, support_i)²)  +  constant
```

A positive score means focus, a negative one relax.

### The settings

All three are fixed in [focus_model.py](../../xm20/focus_model.py) (`SVM_C`, `SVM_GAMMA`, `make_svm`).

| Setting | Value | What it controls |
|---|---|---|
| `C` | 1 | How hard the model tries to get every training point right. Low values give a smoother boundary that tolerates some mistakes. |
| `gamma` | `"scale"` | How fast a vote fades with distance. High values make a wiggly boundary that hugs single points. With 9 standardised features, `"scale"` works out to about 1/9. |
| `class_weight` | `"balanced"` | Focus and relax count equally even if one has more seconds. |

They are fixed and not searched, because with only a handful of blocks a search would fit noise.

### From score to probability

An SVM gives a signed score, not a percentage. A sigmoid (an S-shaped curve) is fitted to turn the score into a focus probability from 0 to 1.

The sigmoid is fitted on blocks the SVM did not train on, so the percentages are not overconfident.

## 4. From probability to the level on screen

**Smoothing.** Each new second contributes 35% and the running value 65%. Artifact seconds are skipped and the last value holds.

**Levels.**

| Level | Smoothed probability |
|---|---|
| deep focus | 75% and above |
| focused | 50 to 75% |
| distracted | 25 to 50% |
| much distracted | below 25% |

**Leniency.**

- To cross a threshold, the value must clear it by 4 points.
- A higher level shows after 2 s. A lower one shows only after 6 s, so a short dip is not called distraction.
- With fewer than 20 clean seconds in the last minute, the level is "unknown".

**Adapt** adds a slower layer: a 60 s average and a 3 minute rule before the room changes.

## 5. Training and testing

`collect` runs alternating focus and relax blocks, saves the labelled rows and the raw EEG, then trains.

**How the model is tested.** Neighbouring seconds overlap, so testing on random seconds would flatter the score. The test always holds out whole groups:

- With one session: whole blocks are held out.
- With two or more sessions: a whole session is held out. The model trains on the other days and is tested on this one. This is the headline score.

**The extra checks in the report.**

| Line | What it answers |
|---|---|
| luck | What the same test scores when the block labels are shuffled. With few blocks, luck reaches well past 50%. |
| bar | What the band's own attention score reaches alone. The model has to beat it. |
| brain | The score without the `muscle` feature: how much of the result is EEG. |
| task | The score on a focus task the model never saw in training: whether it knows focus or only the tasks. |

**When the model is used.** Only if it scores at least 60% and is not clearly worse than the band's attention score. Otherwise the apps fall back, in this order:

1. your own model
2. the shared "user" model, pooled from everyone
3. the band's attention score

## 6. Where your model stands

From `models/ben_focus.json` (kept on my computer, not in git), trained 2026-11-12 on 5 sessions (828 clean seconds).

| Check | Score |
|---|---|
| New session held out | 69.7% |
| Same day, blocks held out | 73.1% |
| Shuffled labels (luck, 95th percentile) | 60.8% |
| Band's attention score alone | 51.6% |
| Without the muscle feature | 68.4% |
| Letters task never seen in training | 68.7% |
| Typing task never seen in training | 54.3% |

What this says:

- The model beats luck and the band's own score.
- Most of what it learned is EEG. Removing muscle costs only 1.3 points.
- The weak spot is the last row. Trained only on the letters task, the model barely recognises typing as focus, so it partly knows the tasks, not focus itself.
