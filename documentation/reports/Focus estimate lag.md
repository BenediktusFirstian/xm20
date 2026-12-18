# How far behind the focus estimate runs

Measured 2026-12-16 on Ben's six recorded `collect` sessions (2026-11-11 to 2026-12-11), without the band.
Script and raw numbers: [research_notes/Focus lag](../research_notes/Focus%20lag/).

## The question

The focus app does not predict the future. Every second it looks at the last 8 seconds of signal, asks the SVM how much
that looks like the person's "focus" class, smooths the answer, and moves the level only after it has held for 2 s
(up) or 6 s (down). How far behind real time does that leave the number and the level on screen?

## How it was measured

- **A fresh day for every session.** For each of the six sessions, the SVM was trained the normal way on the other
  five, so the replayed session is as new to it as tomorrow's would be.
- **The live path, not the training path.** Each session's raw EEG was replayed second by second through the same code
  the apps run: `extract_row` with no block reset, session re-centring that starts from nothing, the smoothing, the
  levels with their leniency.
- **32 switches.** Every point where a relax block was followed by a focus block or the other way round. The curves
  below average all of them. "Toward the new state" means the focus probability for a switch to focus, and one minus
  it for a switch to relax.
- Time 0 is when the new task starts. Before it there is a 5 to 7 second "Next: FOCUS" / "Next: RELAX" screen, so the
  cue appears at about **-6 s**.

Nothing in `data/` or `models/` was written.

## Results

### Going to relax: the person switches at the cue

| Stage | Half-way to the new state | Time after the cue |
|---|---|---|
| SVM probability, each second | -4 s | about 2 s |
| Smoothed number | -3 s | about 3 s |
| Level (focused / distracted) | +3 s | about 9 s |

The probability starts moving before the relax task begins: Ben stops working when the "Next: RELAX" screen appears.
Typing stops, the jaw and forehead loosen, and the muscle feature (which looks at only the last 2 s) catches it fast.

Switch by switch, the level had been on "focused" before 15 of the 16 switches to relax. In 10 of those it dropped
and stayed down: a median of **6.5 s** after the relax task began (0 to 25 s). In the other **5 it never dropped**
during the 30-second block.

### Going to focus: the person switches when the task starts

| Stage | Half-way to the new state | Time after the task starts |
|---|---|---|
| SVM probability, each second | +6 s | 6 s |
| Smoothed number | +8 s | 8 s |
| Level | +16 s | 16 s |

Here nothing can change before time 0, because there is no task to start yet. The probability needs about 6 s, which
fits the 8 s window filling up with on-task signal. Smoothing adds about 2 s, and the level a lot more.

### The level barely leaves "focused"

This is the biggest finding, and it explains the slow level on switches to focus. Over the last 10 s of the blocks:

| Block | Level showed "focused" or "deep focus" | Average smoothed probability |
|---|---|---|
| Focus blocks | 91 to 92% of the time | about 0.64 |
| Relax blocks | 62 to 76% of the time | about 0.50 |

The "focused" line sits at 0.50 after the leniency (0.55 minus 0.05). On a new day, relax hovers right on that line, so
the level calls a lot of relaxing "focused". Only 5 of the 16 switches to focus started from a level that was not
already "focused", so the level's "lag" going up is measured on very few cases, where the relax reading was
unusually clear.

## What this means

1. **Behind, not ahead, by about 5 to 10 seconds.** The probability follows a switch about 2 to 6 s after it happens.
   The number on screen follows about 3 to 8 s after it. The level follows about 9 to 16 s after it, if it moves at
   all. Most of that time is the 8-second window and the 6-second wait before a drop; the smoothing adds only about 2 s.
2. **This is the design working as asked.** Leniency was chosen so that a false "distracted" is rare. The cost shows
   here: a real relax spell is often missed or reported late.
3. **The signal is small.** On average the probability moves only from about 0.43 to 0.57 across a switch. Single
   seconds are noisy, so any prediction of "the next few seconds" would start from a weak signal.
4. **For prediction work** (the LLM idea, or a forecasting model), the useful horizon is about 10 s. Below that the
   estimate has not caught up with the present yet.

## Things that would change the lag

These are options, none of them built:

- A shorter slow window (8 s to 4 s) would roughly halve the probability's delay, at the price of a noisier number.
- A smaller down-dwell (6 s to 3 s) would let the level drop sooner, at the price of more false "distracted" calls.
- Recalibrating the thresholds against held-out sessions would put relax below the "focused" line, so the level could
  tell the two apart at all. This matters more than speed.

## Limits

- One person (Ben), six sessions, 32 switches. The middle 80% of re-samples put the level's half-way point anywhere
  from 3 to 13 s after the task start (both directions together), so treat each number as about ±5 s.
- The real moment the brain switches is not known. The cue and the task start are stand-ins for it.
- A second person's single session was left out, because a personal held-out model needs at least two sessions.
