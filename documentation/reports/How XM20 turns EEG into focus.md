# How XM20 turns EEG into focus

From the voltage on your forehead to "FOCUSED" or "DISTRACTED" on screen: how the band's data is collected, what the
Fourier transform does with it, what the brainwave bands mean, and the two different ways the toolkit turns them into
states. Companion to [Forehead EEG focus literature](<Forehead%20EEG%20focus%20literature.md>), which covers what
published research says about each step.

```
forehead electrode
   │  Bluetooth, NeuroSky ThinkGear packets
   ▼
raw EEG, 256 samples/s  ──►  blink and clench detection (125 ms chunks)
   │
   ▼  every 0.25 s (viewer) or 1 s (focus apps)
remove mean → Hann window → FFT of 2 s = 512 samples → power per 0.5 Hz
   │
   ├──►  VIEWER: band shares (delta … gamma) → ratios (engage, relax, drowsy, tension)
   │        → compare with this session's own normal → rule ladder → "focused", "relaxed", "drowsy", ...
   │
   └──►  FOCUS / DRONE / ADAPT: 9 features from 3–25 Hz plus a muscle term (8 s and 2 s windows)
            → z-scored against this session → your SVM (or the shared 'user' one, or the band's attention)
            → probability 0–1 → smoothing → deep focus / focused / distracted / much distracted (lenient)
            → adapt only: 60 s average + 3 min rule → FOCUSED / NEUTRAL / LOW_FOCUS
```

## 1. How the data gets in

Code: [xm20/stream.py](../../xm20/stream.py)

The band has one dry electrode on your forehead. It measures a tiny voltage, the sum of electrical activity from
millions of neurons under it, and sends it over Bluetooth as NeuroSky "ThinkGear" packets (format in
[DEVICE.md](../DEVICE.md)).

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

Code: `spectrum()` in [xm20/features.py](../../xm20/features.py); the viewer has its own band shares,
`rel_bands()` in [xm20/apps/viewer.py](../../xm20/apps/viewer.py).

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
6. **The viewer then adds up the power in each band and divides by the total from 1 to 45 Hz.** These are the relative
   band shares, which it draws. Its predicted state and the focus apps take a different route from the same kind of
   spectrum (sections 3 and 4).

Shares are used instead of absolute power because the units aren't calibrated and contact pressure changes the overall
loudness from minute to minute. A share ("alpha is 30% of the signal") survives that; an absolute number doesn't.

The viewer redoes this every 0.25 s on a sliding 2 s window. The focus models do it once a second.

### A worked example

Take two idealised 2 s signals, each built from four pure waves, and ignore noise and the window's small effect. Since
power goes with amplitude squared:

|                              | Delta (2 Hz) | Theta (6 Hz) | Alpha (10 Hz) | Beta (20 Hz) |
| ---------------------------- | ------------ | ------------ | ------------- | ------------ |
| Relaxed: amplitudes          | 10           | 10           | 25            | 12           |
| Relaxed: power (amplitude²) | 100          | 100          | 625           | 144          |
| Relaxed: share of total 969  | 10%          | 10%          | 65%           | 15%          |
| Focused: amplitudes          | 10           | 10           | 10            | 24           |
| Focused: power               | 100          | 100          | 100           | 576          |
| Focused: share of total 876  | 11%          | 11%          | 11%           | 66%          |

The ratios from section 3 then come out as:

|         | engage β/(α+θ) | relax α/β | drowsy θ/(α+β) |
| ------- | ----------------- | ----------- | ----------------- |
| Relaxed | 0.20              | 4.3         | 0.13              |
| Focused | 2.9               | 0.17        | 0.15              |

Moving power from alpha into beta multiplies `engage` by about 15 and divides `relax` by about 25. The simulated band
(`--sim`) produces exactly this contrast: its "focus" state lowers the 10 Hz wave and raises the 20 Hz one. Real EEG
changes far less than this, which is why the apps compare each person with their own earlier seconds instead of using fixed
values.

## 3. The waves

| Band  | Range     | Usually linked with                          | Caveat at a forehead electrode                                                                 |
| ----- | --------- | -------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| Delta | 1–4 Hz   | Deep sleep                                   | Mostly eye movements and blinks                                                                |
| Theta | 4–8 Hz   | Drowsiness, mind-wandering, some memory work | Also picks up slow eye movements                                                               |
| Alpha | 8–13 Hz  | Relaxed wakefulness, eyes closed, "idling"   | Strongest at the back of the head and weak at the forehead; some people show almost none there |
| Beta  | 13–30 Hz | Active thinking, alertness, concentration    | Its upper part overlaps forehead and jaw muscle                                                |
| Gamma | 30–45 Hz | Fast processing                              | At the forehead this is mostly muscle, not brain                                               |

The viewer combines the bands into ratios (`Analyzer.step()` in [xm20/apps/viewer.py](../../xm20/apps/viewer.py)),
because a ratio shows which way the balance tips:

- **`engage` = β/(α+θ):** the "engagement index" from NASA's 1990s adaptive-automation work (Pope et al. 1995). It
  rises when fast activity outweighs slow and idle activity. Beta stops at 25 Hz, as in the focus features.
- **`relax` = α/β:** rises when calm, idle alpha outweighs beta.
- **`drowsy` = θ/(α+β):** rises when theta takes over. Delta is no longer in it: at the forehead delta is mostly
  eye movement, so with delta included a single blink multiplied this ratio many times over.
- **`tension`:** the roughness of the raw signal (the focus model's `muscle` feature), no longer (β+γ)/(α+θ).

These ratios come from the last 8 s with blinks and clenches cut out (the focus model's slow spectrum). The band
graph still shows the plain last 2 s, eyes and muscle included, with delta labelled "eyes" and gamma (25–45 Hz)
labelled "muscle".

## 4. From waves to states: two different paths

The viewer and the focus apps both use the waves, but they turn them into states in different ways and their labels
mean different things.

### The viewer: rules, no model

Code: `Analyzer` in [xm20/apps/viewer.py](../../xm20/apps/viewer.py)

The viewer uses no person's data. It compares you only with yourself, earlier in the same session.

1. **Smooth:** every 0.25 s it computes the shares and ratios, then averages the last ~3 s, leaving out clench and
   big-movement moments and moments where blinking left fewer than two clean spectra.
2. **Learn "normal":** from quiet moments (good contact, no clench) over the last 3 minutes. This is why the first 30 s
   say "settling in".
3. **Z-score:** for each ratio, how many standard deviations it sits above this session's normal.
4. **Walk a ladder; the first rule that matches wins:**
   - contact bad → **no skin contact** or **poor contact**
   - clench or big movement → **movement / muscle**
   - alpha far above normal (+1.5 SD) and over 40% of the theta + alpha + beta power → **eyes closed**
   - `drowsy` above +1.0 SD → **drowsy**
   - `tension` above +1.2 SD → **tense** (checked before "focused", because muscle also spills into beta)
   - `engage` above +0.8 SD → **focused**
   - `relax` above +0.8 SD → **relaxed**
   - otherwise → **neutral**
5. **Hold:** a new state must last 2 s before it shows. Contact and artifact states show at once.

So the viewer's "focused" means "more beta relative to alpha and theta than you had over the last few minutes". It is
relative: if you concentrate for the whole session, that becomes "normal" and the viewer settles back to neutral.

### Focus, drone and adapt: the focus classifier

Code: `extract_row()` and `FocusClassifier` in [xm20/focus_model.py](../../xm20/focus_model.py); used by
[focus.py](../../xm20/apps/focus.py), [drone.py](../../xm20/apps/drone.py) and [adapt.py](../../xm20/apps/adapt.py), all with
the default settings.

**Features.** Since 2026-11-11 the focus apps leave the eye band (below 3 Hz) and the muscle band (above 25 Hz) out
of the EEG features, following the caveats in the table above, and measure muscle once, on purpose. Every second,
`extract_row` makes nine numbers (code in [xm20/features.py](../../xm20/features.py)):

- **From the last 8 s,** as the log-average of the 2 s spectra taken every 0.5 s that miss every detected blink and
  clench (a log-average, not a median, because a median's level shifts with how many spectra went into it, and
  that number follows the blink rate):
  - `exponent` and `offset`: an EEG spectrum falls off roughly as 1/f, a straight line on log-log axes. A robust line
    fit over 3–25 Hz, with the alpha range left out, gives its slope and level. A steeper slope goes with lower
    arousal, and the old theta/beta ratio turned out to be mostly a stand-in for this slope.
  - `theta`, `alpha`, `beta`: how far each band rises above that line. This is the rhythm itself, with the slope
    taken out.
  - `engage`: β/(α+θ) as above, with beta capped at 25 Hz.
- **From the last 2 s:**
  - `mobility` and `complexity` (Hjorth parameters) of the 3–25 Hz signal: roughly its typical frequency, and how far
    it is from a single clean wave. When a blink falls in the last 2 s, they come from the newest 2 s that miss it.
  - `muscle`: the roughness of the raw signal, the forehead and jaw tension, with the blink's own samples left out.

The band's own attention and meditation scores are still read, for logs and as the last fallback, but no longer go
into the model. A second is an artifact when a clench, a big swing or poor contact falls anywhere in its 2 s
window, or when blinks leave fewer than two clean spectra in the 8 s. A blink by itself no longer costs the second
(features v3): its samples are cut out instead. The old rule dropped about half the seconds at a resting blink
rate, and more of them when the mind wanders, because people blink more then. The same function produces training rows in `collect` and live rows in the apps, so the model always sees
numbers made the same way, and `collect` also saves the raw EEG, so when the features change again, training replays
the raw signal through the new code instead of needing the sessions collected again.

**From features to a focus probability (0–1).** It uses the best source that person has (`pick_source()`):

1. **Your focus model.** In `collect`, the only calibration step, you did FOCUS blocks, which take turns between
   letter counting and a typing test, and RELAX blocks of paced breathing. Seconds where the typing stopped for 2 s
   or more (or 3x that block's own median key gap) are left out, because a stalled rhythm is the earliest behavioural
   sign of a wandering mind; typing speed itself is recorded but not used. Each session's rows are first z-scored
   against that session's own average, so a day-to-day shift in the signal is not mistaken for focus. A support
   vector machine with a radial (RBF) kernel then learned a curved boundary between the two kinds of seconds, with
   fixed settings rather than a search. Its distance from that boundary becomes a probability through an S-curve
   fitted on held-out blocks. Live z-scoring uses a running average of this session's clean seconds (15 min time
   constant), so a state held for a long time slowly drifts towards the middle. The model is used only if it scored
   at least 60% and did not lose to the band's own attention score in validation; from the second session on, that
   score comes from a whole session held out. The first SVM version, before the rework, is kept for reading in
   [xm20/svm.py](../../xm20/svm.py); on the morning of 2026-11-11 an L1 logistic regression briefly replaced it.
2. **The shared "user" model,** pooled from everyone's `collect` sessions, when you have no usable model of your own.
3. **The band's attention score ÷ 100,** when there is neither.

There is no separate baseline step any more: the session z-scoring does the job the eyes-open baseline used to do.

**Smoothing.** Each new second contributes 35% and the running value 65% (an exponential moving average), so the
display answers in 2–4 s instead of jumping, on top of the 8 s window of the slow features. Seconds flagged as clench,
big movement or poor contact are skipped; the last value holds. When fewer than 20 of the last 60 seconds were
clean, the level becomes "unknown" (the focus app says "Too noisy") rather than a guess from the few seconds left.

**Levels.**

| Level           | Smoothed probability |
| --------------- | -------------------- |
| Deep focus      | 0.75 and above       |
| Focused         | 0.50–0.75           |
| Distracted      | 0.25–0.50           |
| Much distracted | below 0.25           |

The thresholds sit 0.05 below the original 0.30 / 0.55 / 0.80 (`LENIENCY`), so a borderline second counts as the
better level. To cross a threshold the value must clear it by 0.04 (hysteresis). A higher level must hold 2 s before it
shows, a lower one 6 s, so the label does not flicker on a boundary and a short dip is not called distraction.

**Adapt** puts a slower layer on top: a 60 s average, its own thresholds (below 0.35 is LOW_FOCUS, above 0.65 is
FOCUSED), and a 3-minute rule before anything in the room changes.

## What "distracted" really means

With this model, "distracted" literally means "this second looks more like my breathing blocks than my focus-task
blocks". That is mostly a measure of mental effort and engagement, and at the forehead it is partly eye and face muscle
activity too (the typing task adds finger movement and reading ahead), not a direct reading of attention. The
literature report was written before collect gained the typing task, so it describes the focus blocks as letter
counting only. The literature report discusses this and proposes a calibration task
that labels attention within a task instead (roadmap item B1, a gradual-onset continuous performance task).

The 2026-11-11 rework took these items from that report's roadmap: the artifact flags now cover the whole window (A4),
muscle is one explicit feature and gamma and `tension` are gone (A6), the band's eSense values are no longer model
inputs (A7), the 1/f slope and Hjorth parameters are in (B10), and validation lost its self-scoring grid search and
ungrouped calibration and holds out whole sessions once there are two (most of A2; the block-label permutation test
is still to do). Later the same day blinks stopped costing whole seconds (A5, done by cutting
the blink out of the spectra rather than by wavelet correction), and the viewer's states stopped using delta and
gamma. The within-task label (B1) is not done.
