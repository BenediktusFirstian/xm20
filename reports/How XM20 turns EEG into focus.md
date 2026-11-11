# How XM20 turns EEG into focus

From the voltage on your forehead to "FOCUSED" or "DISTRACTED" on screen: how the band's data is collected, what the
Fourier transform does with it, what the brainwave bands mean, and the two different ways the toolkit turns them into
states. Companion to [Forehead EEG focus literature](Forehead%20EEG%20focus%20literature.md), which covers what
published research says about each step.

```
forehead electrode
   │  Bluetooth, NeuroSky ThinkGear packets
   ▼
raw EEG, 256 samples/s  ──►  blink and clench detection (125 ms chunks)
   │
   ▼  every 0.25 s (viewer) or 1 s (focus apps): the last 2 s = 512 samples
remove mean → Hann window → FFT → power per 0.5 Hz
   │
   ▼
band shares (delta, theta, alpha, beta, gamma)  →  ratios (engage, relax, drowsy, tension)
   │
   ├──►  VIEWER: compare with this session's own normal → rule ladder → "focused", "relaxed", "drowsy", ...
   │
   └──►  FOCUS / DRONE / ADAPT: ~25 features → z-scored against this session → your model (or baseline rule, or band attention)
            → probability 0–1 → smoothing → deep focus / focused / distracted / much distracted
            → adapt only: 60 s average + 3 min rule → FOCUSED / NEUTRAL / LOW_FOCUS
```

## 1. How the data gets in

Code: [xm20/stream.py](../xm20/stream.py)

The band has one dry electrode on your forehead. It measures a tiny voltage, the sum of electrical activity from
millions of neurons under it, and sends it over Bluetooth as NeuroSky "ThinkGear" packets (format in
[docs/DEVICE.md](../docs/DEVICE.md)).

- **Raw EEG: 256 numbers per second.** Each is a voltage reading in uncalibrated ADC units ("counts"). The stream keeps
  the last 60 s with timestamps in `stream.raw`.
- **Once a second, a summary computed by the band's own chip:** contact quality (0 is good, 200 is off the skin),
  NeuroSky's attention and meditation scores (0–100), and eight band powers. These land in `stream.latest`.

Blinks and jaw clenches are detected straight from the raw samples, in 125 ms chunks of 32 samples. Each chunk gets two
numbers:

- **Amplitude** (`lf`): how far the line swings, the standard deviation of the chunk.
- **Roughness** (`hf`): how jagged it is, the size of the jumps from one sample to the next.

Both are compared with their median over the last ~10 s of quiet chunks, so the thresholds follow the person and the
contact:

- **Clench:** roughness reaches 3.5× its quiet level. Muscle firing is fast and jagged.
- **Blink:** amplitude reaches 4× its quiet level while roughness stays low. A blink is a big, smooth, slow bump,
  because the eye acts like a small battery that moves under the electrode when the lid closes.

## 2. The Fourier transform

Code: `spectrum()` and `rel_bands()` in [xm20/features.py](../xm20/features.py); the viewer has its own copy,
`rel_bands()` in [xm20/apps/viewer.py](../xm20/apps/viewer.py).

The raw line looks like noise, but any signal can be written as a sum of sine waves of different frequencies. The
Fourier transform answers one question: how much of each frequency is in this stretch of signal?

1. **Take the last 2 s:** 512 samples.
2. **Subtract the mean,** so a constant offset doesn't count as a frequency.
3. **Multiply by a Hann window,** a bell shape that fades the window's edges to zero. Without it, the hard cut at each
   end of the 2 s looks like a sudden jump, and that fake jump smears power into every frequency ("spectral leakage").
4. **Run the FFT** (fast Fourier transform). For 512 samples it returns 257 values, one every 0.5 Hz from 0 to 128 Hz.
   - The 0.5 Hz spacing is 1 ÷ window length: a 2 s window cannot tell 10.0 Hz from 10.2 Hz. A longer window would
     resolve finer frequencies but react more slowly.
   - 128 Hz is the top, half the sampling rate (the Nyquist limit): you need at least two samples per wave cycle to see
     a wave.
5. **Square the size of each value** to get power, the strength of that frequency. Power goes with amplitude squared,
   so a wave twice as tall counts four times as much.
6. **Add up the power in each band and divide by the total from 1 to 45 Hz.** These are the relative band shares.

Shares are used instead of absolute power because the units aren't calibrated and contact pressure changes the overall
loudness from minute to minute. A share ("alpha is 30% of the signal") survives that; an absolute number doesn't.

The viewer redoes this every 0.25 s on a sliding 2 s window. The focus models do it once a second.

### A worked example

Take two idealised 2 s signals, each built from four pure waves, and ignore noise and the window's small effect. Since
power goes with amplitude squared:

| | Delta (2 Hz) | Theta (6 Hz) | Alpha (10 Hz) | Beta (20 Hz) |
|---|---|---|---|---|
| Relaxed: amplitudes | 10 | 10 | 25 | 12 |
| Relaxed: power (amplitude²) | 100 | 100 | 625 | 144 |
| Relaxed: share of total 969 | 10% | 10% | 65% | 15% |
| Focused: amplitudes | 10 | 10 | 10 | 24 |
| Focused: power | 100 | 100 | 100 | 576 |
| Focused: share of total 876 | 11% | 11% | 11% | 66% |

The ratios from section 3 then come out as:

| | engage β/(α+θ) | relax α/β | drowsy (θ+δ)/(α+β) |
|---|---|---|---|
| Relaxed | 0.20 | 4.3 | 0.26 |
| Focused | 2.9 | 0.17 | 0.30 |

Moving power from alpha into beta multiplies `engage` by about 15 and divides `relax` by about 25. The simulated band
(`--sim`) produces exactly this contrast: its "focus" state lowers the 10 Hz wave and raises the 20 Hz one. Real EEG
changes far less than this, which is why the apps compare each person with their own baseline instead of using fixed
values.

## 3. The waves

| Band | Range | Usually linked with | Caveat at a forehead electrode |
|---|---|---|---|
| Delta | 1–4 Hz | Deep sleep | Mostly eye movements and blinks |
| Theta | 4–8 Hz | Drowsiness, mind-wandering, some memory work | Also picks up slow eye movements |
| Alpha | 8–13 Hz | Relaxed wakefulness, eyes closed, "idling" | Strongest at the back of the head and weak at the forehead; some people show almost none there |
| Beta | 13–30 Hz | Active thinking, alertness, concentration | Its upper part overlaps forehead and jaw muscle |
| Gamma | 30–45 Hz | Fast processing | At the forehead this is mostly muscle, not brain |

The bands are combined into ratios (`indices()` in [xm20/features.py](../xm20/features.py)), because a ratio shows
which way the balance tips:

- **`engage` = β/(α+θ):** the "engagement index" from NASA's 1990s adaptive-automation work (Pope et al. 1995). It
  rises when fast activity outweighs slow and idle activity.
- **`relax` = α/β:** rises when calm, idle alpha outweighs beta.
- **`drowsy` = (θ+δ)/(α+β):** rises when slow waves take over.
- **`tension` = (β+γ)/(α+θ):** at the forehead, mostly a muscle meter.

## 4. From waves to states: two different paths

The viewer and the focus apps both use the waves, but they turn them into states in different ways and their labels
mean different things.

### The viewer: rules, no model

Code: `Analyzer` in [xm20/apps/viewer.py](../xm20/apps/viewer.py)

The viewer uses no person's data. It compares you only with yourself, earlier in the same session.

1. **Smooth:** every 0.25 s it computes the shares and ratios, then averages the last ~3 s, leaving out clench and
   big-movement moments.
2. **Learn "normal":** from quiet moments (good contact, no clench) over the last 3 minutes. This is why the first 30 s
   say "settling in".
3. **Z-score:** for each ratio, how many standard deviations it sits above this session's normal.
4. **Walk a ladder; the first rule that matches wins:**
   - contact bad → **no skin contact** or **poor contact**
   - clench or big movement → **movement / muscle**
   - alpha far above normal (+1.5 SD) and over 25% of the signal → **eyes closed**
   - `drowsy` above +1.0 SD → **drowsy**
   - `engage` above +0.8 SD → **focused**
   - `tension` above +1.2 SD → **tense**
   - `relax` above +0.8 SD → **relaxed**
   - otherwise → **neutral**
5. **Hold:** a new state must last 2 s before it shows. Contact and artifact states show at once.

So the viewer's "focused" means "more beta relative to alpha and theta than you had over the last few minutes". It is
relative: if you concentrate for the whole session, that becomes "normal" and the viewer settles back to neutral.

### Focus, drone and adapt: the focus classifier

Code: `extract_row()` and `FocusClassifier` in [xm20/focus_model.py](../xm20/focus_model.py); used by
[focus.py](../xm20/apps/focus.py), [drone.py](../xm20/apps/drone.py) and [adapt.py](../xm20/apps/adapt.py), all with
the default settings.

**Features.** Every second, `extract_row` takes the same 2 s FFT and adds a few extras, about 25 numbers in all:

- the five band shares and four ratios above
- the theta/beta ratio
- spectral entropy: how flat the spectrum is, from 0 (one sharp peak) to 1 (all frequencies equal)
- roughness and amplitude of the last second
- the band's own attention and meditation, and the logarithm of its eight band powers

The same function produces training rows in `collect` and live rows in the apps, so the model always sees numbers made
the same way.

**From features to a focus probability (0–1).** It uses the best source that person has (`pick_source()`):

1. **Your focus model.** In `collect` you did FOCUS blocks, which take turns between letter counting and a
   typing test, and RELAX blocks of paced breathing. Seconds where the typing stopped for 2 s or more (or 3x that
   block's own median key gap) are left out, because a stalled rhythm is the earliest behavioural sign of a
   wandering mind; typing speed itself is recorded but not used. Each session's rows are first z-scored against that
   session's own average, so a day-to-day shift in the signal is not mistaken for focus. An L1 logistic regression
   then learned one weight per feature (most end up at zero); live, the weighted sum of a second's z-scored features
   goes through an S-curve and comes out as a probability. Live z-scoring uses a running average of this session's
   clean seconds (15 min time constant), so a state held for a long time slowly drifts towards the middle. It is
   used only if it beat the band's own attention score in validation. Until 2026-11-11 this was an RBF support
   vector machine; that version is kept for reading in [xm20/svm.py](../xm20/svm.py).
2. **The shared "user" model,** pooled from everyone's `collect` sessions, when you have no usable model of your own.
3. **Your baseline,** from `baseline`: this second compared with your eyes-open rest. More `engage` pushes the score up
   (weight 0.4), less `relax` pushes it up (weight 0.3), higher band attention pushes it up (weight 0.3); the weighted
   sum goes through an S-curve, and plain rest reads about 45%.
4. **The shared baseline,** everyone's resting baselines averaged.
5. **The band's attention score ÷ 100,** when there is no data at all.

**Smoothing.** Each new second contributes 35% and the running value 65% (an exponential moving average), so the
display answers in 2–4 s instead of jumping. Seconds flagged as clench, blink, big movement or poor contact are
skipped; the last value holds.

**Levels.**

| Level | Smoothed probability |
|---|---|
| Deep focus | 0.80 and above |
| Focused | 0.55–0.80 |
| Distracted | 0.30–0.55 |
| Much distracted | below 0.30 |

To cross a threshold the value must clear it by 0.04 (hysteresis), and the new level must hold 2 s, so the label does
not flicker on a boundary.

**Adapt** puts a slower layer on top: a 60 s average, its own thresholds (below 0.35 is LOW_FOCUS, above 0.65 is
FOCUSED), and a 3-minute rule before anything in the room changes.

## What "distracted" really means

With this model, "distracted" literally means "this second looks more like my breathing blocks than my focus-task
blocks". That is mostly a measure of mental effort and engagement, and at the forehead it is partly eye and face muscle
activity too (the typing task adds finger movement and reading ahead), not a direct reading of attention. The
literature report was written before collect gained the typing task, so it describes the focus blocks as letter
counting only. The literature report discusses this and proposes a calibration task
that labels attention within a task instead (roadmap item B1, a gradual-onset continuous performance task).
