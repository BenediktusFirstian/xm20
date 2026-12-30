# 3. Research on usage cases

Written 2026-11-16. This summarises what the research says about each thing the band could be used for: what works,
what is unproven, and what to leave alone. The full material is in
[Forehead EEG focus literature](reports/Forehead%20EEG%20focus%20literature.md) (the focus display, the drone and
adapt) and [Entrainment and vehicle sleep](reports/Entrainment%20and%20vehicle%20sleep.md) (sound, light, breathing,
sleep). Every paper is listed in [REFERENCES.md](REFERENCES.md).

**The short answer.** Nothing that works in this literature needs the brain signal in order to work: slow breathing,
a break, a short nap, a calm sound the listener chose. What the literature lacks, in nearly every positive result, is
a clean check against expectation. So the band's best use is as a **measuring instrument that lets one person test a
claim on themselves**, not as a device that steers the brain. The parts of the toolkit that act on the user (`adapt`,
the drone as a trainer) go beyond anything published and are unproven until tested with controls.

## All the use cases at a glance

| Use | In the toolkit | What the research says | Verdict |
|---|---|---|---|
| See a live focus level | `focus`, `viewer` | About 70 to 80% per second within a person at best; the label is "on a task" against "resting" | Works as a rough, relative reading on a good contact |
| Train focus with feedback | `drone` | Blinded trials find real feedback no better than a replay | Keep it as a viewer. Do not promise training |
| A room that adapts to focus | `adapt` | No published system does this. Screen warming points against the lighting evidence | Unproven. Needs a controlled test |
| Hands-free control by jaw clench | `flappy` | A clench is muscle, 10 to 20 times the quiet level | Works. It is the most reliable signal the band has |
| Calm down | `breathe` | Slow breathing: 223 studies | Built. Promise calm, not focus |
| Test a sound or setting on yourself | Not built | The need is well supported | Build next |
| Break and nap prompts by the clock | Not built | Good on the time course; small effects | Worth building. Needs no EEG |
| "Focus" or "sleep" frequencies | None | Binaural beats, flicker, 40 Hz: against | Do not build |
| A quiet sleepiness hint | None | Comparable hardware reaches 66 to 73% | Experiment only |
| Drowsiness alarm for driving | None | Judged insufficient by its own authors | Do not build |
| Monitoring someone else | None | Accuracy is far too low to grade a person | Not a use |

## Seeing a live focus level

Ten published systems overlap this toolkit. The closest use the same kind of sensor.

| Study | What it did | Result |
|---|---|---|
| [Zhang 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/) | NeuroSky dry forehead electrode, per-person SVM, steady against erratic in one task | 73.5% (18 people); carried over to a lecture at 0.74 |
| [Liu 2013](https://pmc.ncbi.nlm.nih.gov/articles/PMC3812603/) | Same sensor family, SVM on band powers | 76.8%, with a test that inflates the number |
| [Ogino 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC6308812/) | Same sensor, drowsiness | 72.7%, falling to 66.1% on unseen people |
| [Szafir and Mutlu 2012](https://doi.org/10.1145/2207676.2207679) | Closed loop: a robot gave cues when engagement fell | Recall up 43%; later studies did not reproduce it |
| [Kosmyna and Maes 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6929136/) (AttentivU) | One forehead electrode, a vibration when engagement stayed low for 15 s | Helped, but **random vibrations alone also raised measured engagement** from 28 to 35 |
| NASA, [1995](<https://doi.org/10.1016/0301-0511(95)05116-3>) to [2003](https://doi.org/10.1518/hfes.45.4.601.27092) | The engagement index switching a task between manual and automatic | Beat yoked and random-switching controls |

What this means for `focus`: the reading is honest as "more like my task blocks than my rest blocks, over the last
several seconds". It should be judged over 5 to 20 seconds, never per second. Ben's model scores about 70% on a new day
on a good contact ([2. ML in EEG](2%20ML%20in%20EEG.md)).

## Training focus with feedback: the drone

The neurofeedback literature shows why "it feels like it works" is not evidence.

- Across 38 randomised trials (2,472 people), the effect on attention symptoms rated by people who probably did not
  know the treatment was **0.04**, which is nothing ([Westwood 2025](https://pubmed.ncbi.nlm.nih.gov/39661381/)).
- In a 2026 blinded trial ([Wang 2026](https://doi.org/10.1111/jcpp.70188)), 81% of children on real feedback learned to shift their EEG, against 36% on sham, and
  symptoms improved equally in both groups.
- In healthy adults, every properly sham-controlled study reviewed was negative.

So the drone is a **viewer**, which is how the toolkit already describes it. What the research would add if it were
ever used as an exercise: freeze the drone on clench seconds instead of holding the last value (otherwise a clench
keeps a high reading on screen), short runs with rests, and a hidden sham mode that replays an earlier trace. None of
these is built.

## A room that adapts: `adapt`

**No published closed loop changes screen colour or background noise from an EEG attention estimate and reports
controlled results.** Adapt is extrapolating from two separately weak literatures.

| Part | What adapt does today | What the evidence says |
|---|---|---|
| Screen | Warms from 6500 K to 4500 K on sustained low focus | **Contradicted in direction.** Every study that found an alerting effect of light colour found it for cooler, bluer light. By day the effect of a screen alone is probably tiny either way |
| Sound | Crossfades from brown noise at 0.20 to pink noise at 0.25 | Noise colour is not the lever. White or pink noise slightly helped people with attention problems (+0.25) and slightly hurt those without (−0.21) ([Nigg 2024](https://pubmed.ncbi.nlm.nih.gov/38428577/)). Loudness matters more than colour |
| Breaks | Not in adapt. `breathe` exists as a separate command | **The best-supported response.** Short breaks raise energy and lower fatigue (about 0.35), with a small effect on performance that was not significant ([Albulescu 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9432722/)) |
| Timing | Acts about 4 minutes after focus drops; the screen ramp finishes at about 5.5 minutes | Published loops act within 15 to 30 seconds through a brief cue. Adapt regulates slow disengagement, not moment-to-moment lapses. That is a fair choice, and the conservative limits match published design rules |

Two risks follow from the table. If low focus is mostly drowsiness, warming the screen pushes the user further the same
way, which is the unstable kind of loop. And screen light itself moves the low-frequency forehead signal, so the
actuator can shift the sensor directly.

The screen direction has **not** been changed: warming on low focus is the owner's own specification. The research
recommendation is to keep the screen at 6500 K on low focus, or take the screen out of it, and to warm by the clock in
the evening instead.

### How to find out whether adapt helps

"Percent of time focused" cannot answer it, because the system under test produces that number. In AttentivU, random
vibrations alone moved both the EEG measure and quiz scores. The design the research points to is a concealed,
randomised comparison for one person:

- At the start of each session adapt secretly draws one arm: **adaptive** (as now), **yoked** (replays the action
  times of an earlier session), or **static** (changes nothing).
- The state machine runs in every arm and logs each "would act" decision, so every session supplies matched control
  moments.
- The outcome must not come from the EEG: keyboard and mouse activity, application switches, session length.
- Two weeks of sessions are discarded as novelty, then at least 5 and ideally 8 to 10 sessions per arm.

None of this is built. The cheapest first step is logging the "would act" decisions, because it turns every session
from that day on into usable data.

## Hands-free control by jaw clench

A jaw clench is a burst of muscle activity 10 to 20 times the quiet level, so it is detected far more reliably than
any brain state. `flappy` uses it, and so does `switch` (built 2026-12-08): a deliberate clench held 0.5 to 2.5
seconds presses Ctrl+Tab, while shorter and longer ones are ignored. Because the band accepts a single connection,
`hub` holds it and shares the stream with every app, so the switch can run beside focus or adapt. Tested in
simulation only; how often ordinary chewing or talking would switch by mistake is still to be measured on the band
(the aim is at most once in ten minutes of work; every clench is logged for that).

## Calm: paced breathing

Breathing at about six breaths a minute is the one kind of "frequency matching" that held up, and it works through
the body, not the brain. At that rate the breath falls in step with the body's blood-pressure reflex and heart rate
swings widely with each breath.

- A meta-analysis of 223 studies ([Laborde 2022](https://doi.org/10.1016/j.neubiorev.2022.104711)) found it raises heart-rate variability during a session, right after one, and after
  weeks of practice.
- The effect on stress and anxiety is small to moderate against control groups ([Lehrer 2020](https://pubmed.ncbi.nlm.nih.gov/32385728/)).
- For sleep the evidence is thin. No study in the notes shows that focus improves afterwards.

Built as `python xm20.py breathe` (4 s in, 6 s out, a calm rating before and after). One trap: the focus score cannot
judge a breathing break, because the model's "unfocused" class was trained on this very exercise.

## "Focus" and "sleep" frequencies

The brain reliably echoes a rhythmic sound or light. An echo at the stimulus frequency is not a changed state of mind.
Seeing the stimulus frequency in the band's signal would show only that the stimulus arrived.

| Method | Finding | Verdict |
|---|---|---|
| Binaural beats | In the one systematic review of EEG studies: 5 for, 8 against ([Ingendoh 2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC10198548/)). None of four beta-rate ("focus") studies produced a beta response. The largest behaviour study found task scores fell ([Klichowski 2023](https://doi.org/10.1038/s41598-023-38313-4)) | Do not build. The band's open-ear speakers also turn a binaural beat into an ordinary one |
| Screen flicker | The strongest echo of any method, with weak and mixed benefit. Every rate a 60 Hz laptop screen can show lies inside the seizure-risk band (3 to 60 Hz) ([Fisher 2022](https://doi.org/10.1111/epi.17175)) | Do not build |
| 40 Hz sound | A medical research line for Alzheimer's. Healthy listeners felt no different ([Orozco Perez 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7082494/)) | Do not build |
| Sound timed to the brain's rhythm | The laptop and Bluetooth loop is 150 to 300 ms, one and a half to three alpha cycles. The sound would land at a random point | Do not build |
| A 16 Hz flutter on music | One study, written by the vendor's staff, at p = 0.048, with no replication ([Woods 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11499863/)) | Experiment only. The 16 Hz echo falls inside the range the focus features use, so the score could move with no change in focus |

## Sleepiness, naps and vehicles

**Why people fall asleep in cars and planes.** Mostly because sitting with nothing to do exposes sleepiness they
already carry. Sleepiness shows within 15 to 35 minutes of a monotonous, undemanding setting, and 17 to 57% of healthy
young adults test in the sleepy range to begin with.

| Mechanism | Evidence | Can headphones or a screen copy it? |
|---|---|---|
| No task, monotony | Good | Yes, but it only reveals sleepiness already there |
| Sleep debt, time of day | Strong | No. An app can only choose its timing |
| Rocking at about 0.25 Hz | Mixed; works through the balance organs | No |
| Seat vibration at 1 to 8 Hz | Weak; one lab | No. It is below the range of hearing |
| Steady noise | Very low quality ([Riedy 2021](https://pubmed.ncbi.nlm.nih.gov/33007706/)) | Only as masking of sudden sounds |

The lesson for a focus tool: when focus sags in the afternoon, the supported response is a break or a short nap, not a
cleverer soundscape. A nap of about 10 minutes of actual sleep gave the largest immediate gain in alertness in the one
study on nap length; 30 minutes left people groggy first
([Brooks and Lack 2006](https://pubmed.ncbi.nlm.nih.gov/16796222/)).

**Noticing sleepiness with the band.** The signs that suit a forehead channel are rising theta, a steepening spectrum
slope and thinning blinks, all of which the toolkit already computes. But comparable hardware reached only 66 to 73%
([Ogino 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC6308812/)),
with more than half of alert moments wrongly called drowsy. So a sleepiness hint would have to be rare, mild and easy
to ignore, and it is an experiment, not a feature. A drowsiness alarm for driving is ruled out.

## The band as a measuring instrument

The most useful thing still to build is a **blind on/off trial mode**: alternate two sound conditions in random
5-minute blocks without announcing which is which, log the focus score, a rating and optionally a typing test, and
report the difference beside a luck level. The first check is to run the same sound in both arms: the report must then
show no difference. The first real question would be adapt's own switch from brown to pink noise, for which there is
no evidence either way.

Two conditions apply. The focus model re-centres against each session's running average, so it measures change within
a session far better than differences between days; trials should alternate inside one session. And on the weak
contact the EEG outcome is at luck level, so ratings and typing scores would have to carry the trial alone.

## What is built and what is not

| From the research | Status |
|---|---|
| Breathing break | Built (`breathe`) |
| Labels inside one task | Built (`collect1`), no real session yet |
| Honest validation, muscle and blink handling | Built ([2. ML in EEG](2%20ML%20in%20EEG.md)) |
| Blind on/off sound trials | Not built |
| Break and nap prompts by the clock, plain nap timer | Prompts not built. The nap recorder's alarm is a plain timer |
| Nap recorder: raw EEG with a tick every 20 to 30 s answered by a key press | Built (`nap`), no real nap yet |
| Nap viewer: the recorded signal as a frequency picture, the ticks, and 30 s of the signal itself | Built (`nap`, `nap --show`) |
| Live view during a nap: the same graphs as the signal comes in, with ezscore-f's reading every 10 s | Built (`nap`, key `V`, and alone as `nap_viewer`), reading unchecked on this band |
| ezscore-f, a ready-made sleep scorer, checked against those key presses | Built as a terminal side test (`napscore`), no real nap yet. A stage chart was built and removed on 2026-12-02 |
| Waking timed by sleep, against the plain timer | Not built |
| Screen direction in adapt | Unchanged, by the owner's specification |
| Sound controlled by level, with silence as a condition | Not built |
| "Would act" logging, concealed arms, outcomes outside the EEG | Not built |
| Undo button and a one-line reason in adapt's window | Not built |
| Thought probes during real work | Not built |
| Drone: freeze on artifacts, sham mode | Not built |
| Long-clench tab switch and the local hub | Built 2026-12-08 (`switch`, `hub`), tested in simulation; real-band tuning to do |
| One home window that holds the band and starts every app | Built 2026-12-30 (`python xm20app.py`), tested with stand-in apps and a simulated hub; not yet tried with the real band or the real apps |

## What would be new

If adapt were run through the concealed comparison, it would fill a real gap: no published study pairs an EEG attention
estimate with ambient light or sound and reports controlled outcomes. If `collect1`'s model later agreed with the
owner's own answers during real work, the toolkit would hold something no cited study reports: a single dry forehead
electrode checked against its wearer's own reports in everyday work. Both depend first on a good electrode contact.
