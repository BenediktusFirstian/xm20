# 2. Machine learning in EEG

Written 2026-11-16. This summarises what the project learned about turning one forehead EEG channel into a focus
estimate: from published research, and from tests on the band's own data. The full material is in
[Forehead EEG focus literature](reports/Forehead%20EEG%20focus%20literature.md),
[Focus and unfocus labelling methods](reports/Focus%20and%20unfocus%20labelling%20methods.md) and
[SVM and the 9 features explained](reports/SVM%20and%20the%209%20features%20explained.md). Every paper is listed in
[REFERENCES.md](REFERENCES.md).

**The six lessons.**

1. **The algorithm matters least.** With each session re-centred against its own average, every classifier tried
   scored within a few points of the others.
2. **The signal is mostly not brain.** Below 3 Hz it is the eyes, above 20 to 25 Hz it is muscle. Features have to be
   built around that.
3. **Scores are easy to inflate.** Honest testing (whole blocks and whole days held out, plus a luck level) lowered the
   project's numbers and made them mean something.
4. **The label decides what the model knows.** A model trained on "task against rest" learns task against rest. It
   cannot see a lapse inside a task.
5. **Public data does not replace personal calibration.** Models trained on two public datasets scored at or below
   chance on the band.
6. **The contact is the ceiling.** On a weak electrode contact the score falls to the luck level, and no smoothing
   recovers it.

## The problem in one picture

```
raw EEG  →  9 features a second  →  re-centre per session  →  RBF-SVM  →  probability  →  level
                                                                 ▲
                              labelled seconds from collect / collect1
```

Each clean second is one training example: nine numbers and a label. Ben's model, the only personal model so far, has
1,049 clean seconds from 6 sessions. That sounds like a lot and is not, because neighbouring seconds overlap. The
number of independent pieces is the number of blocks: 40.

## Why EEG is hard for machine learning

| Problem | What it does | What the toolkit does about it |
|---|---|---|
| Artifacts | A blink or a clench is far larger than any brain rhythm | Cuts blink samples out of the spectra; drops seconds with a clench or a big swing |
| Drift | The same person's numbers shift between days, by 1 to 1.7 times their spread in the first sessions measured | Re-centres every session against its own average |
| Few independent examples | Overlapping seconds make a small dataset look large | Tests with whole blocks or whole sessions held out |
| Labels | Nobody can measure "focused" directly | Two label sources (`collect`, `collect1`) and checks on what the model really learned |
| Contact | A dry electrode's quality changes from minute to minute | Filters mains hum, judges contact from the signal, says "unknown" when too little is clean |

## Features: why these nine

The published evidence behind the feature choice:

- **Above 20 Hz is mostly muscle.** Under complete muscle paralysis, scalp power above 20 Hz fell 10 to 200 times
  ([Whitham 2007](https://pubmed.ncbi.nlm.nih.gov/17574912/)). In one beta-training study, half the trainees raised muscle tension instead of beta, and everyone
  believed the training worked ([Paluch 2017](https://pmc.ncbi.nlm.nih.gov/articles/PMC5357644/)).
- **Below 3 Hz is mostly the eyes** at a forehead electrode.
- **The classic ratios mostly measure the slope.** In 111 people the theta/beta ratio correlated 0.77 with the slope of
  the spectrum's background and only 0.34 with theta itself ([Donoghue 2020](https://doi.org/10.1523/ENEURO.0192-20.2020)). So the slope is measured directly
  (`exponent`), and the rhythms are measured above the background line.
- **Dropping blink seconds biases the data.** With every second near a blink thrown away, only about 52% of windows
  survive at a resting blink rate, and fewer when the mind wanders, because people blink more then. So blinks are cut
  out and the second is kept.

The result is eight EEG features from 3 to 25 Hz plus one explicit muscle feature. The band's own attention and
meditation scores were dropped as inputs: removing them cost nothing. The feature list is in
[1. Basics](1%20Basics.md).

**What each feature does in Ben's data** (gap between focus and relax, in units of spread; 0.5 is medium, 0.8 large):

| Feature | Gap | During the focus task |
|---|---|---|
| `muscle` | −0.65 | Less muscle roughness |
| `offset` | −0.59 | Lower background level |
| `alpha` | +0.52 | More alpha rhythm |
| `theta` | +0.47 | More theta rhythm |
| `exponent` | −0.38 | Flatter slope |
| `complexity` | −0.35 | Closer to one clean wave |
| `mobility` | +0.23 | Slightly faster |
| `beta` | −0.07 | No real difference |
| `engage` | +0.06 | No real difference |

Two things stand out. Alpha rising during a focus task is the opposite of the textbook pattern. And the textbook
engagement index, `engage`, separates nothing here. Rules from the literature do not transfer to one person's forehead
without checking.

## The model: an RBF support vector machine

An SVM ([Cortes and Vapnik 1995](https://doi.org/10.1007/BF00994018)) draws the boundary between the focus points and the relax points that leaves the widest empty gap on each
side. The RBF kernel lets that boundary curve. A sigmoid then turns the distance from the boundary into a probability.

The settings are fixed (`C=1`, `gamma="scale"`, classes balanced). They are not searched, because with a handful of
blocks a search only fits noise.

**Why an SVM, when it was not the best in the comparison?** On 2026-11-11 eight classifiers were compared on Ben's
first two sessions (16 blocks, 421 clean seconds, the old feature set).

| Model | Same session, blocks held out | New session |
|---|---|---|
| L1 logistic regression | 77.1% | 73.0% |
| RBF-SVM with a settings search, as shipped then | 72.4% (the app reported 75.3%) | 63.7% |
| The band's attention score alone | | 54.9% |
| **Any of the models, with each session re-centred** | | **76 to 79%** |

Re-centring lifted the new-session score by 5 to 13 points for every model, and the gap between algorithms nearly
vanished. Mixing several models together never beat the best single one. The uncertainty on each number was about
±13 points, so the top four were within noise of each other. The SVM was kept because the owner prefers a lenient
estimate. That data was deleted in the rework the same day, so these numbers are history, not the current state.

## Testing without fooling yourself

The literature review found five shortcuts in the first training code. All five made the reported score too high.

| Shortcut | Why it flatters | Fix, now in the code |
|---|---|---|
| Settings picked and scored on the same predictions | The best of 20 noisy tries looks better than it is | Settings fixed, no search |
| Probabilities fitted without respecting blocks | Fitted on near-copies of the seconds they are scored on | Fitted on held-out blocks |
| No test on a new day | Other blocks of the same day were always in training | A whole session held out is the headline score |
| The band's attention bar set on the data it was scored on | The bar looks higher than it is | Threshold picked inside each fold |
| A within-block route could mark a 45% model usable | Neighbouring seconds are near-copies | Removed; replaced by a shuffle test |

The reason this matters: when a published block-design experiment was rerun with the conditions interleaved, its
accuracy fell to chance ([Li et al.](https://doi.org/10.1109/TPAMI.2020.2973153)). The classifier had learned which block a second came from, not the condition.

**The lines in the training report today.**

| Line | What it answers |
|---|---|
| Headline | Trained on the other days, tested on this one |
| luck | What the same test scores with the block labels shuffled 200 times |
| bar | What the band's own attention score reaches alone |
| brain | The score without the `muscle` feature: how much of the result is EEG |
| task | The score on a focus task never seen in training: does it know focus, or only the tasks |
| steady, clock, probes | For `collect1` only: the score on those seconds alone, what the time within a run predicts by itself, and how the model's output compares with what the person said |

A model is used only when it scores at least 60% and does not lose to the band's attention score.

## Labels: what "focus" is being taught

No method has a ground truth for focus. Research has three ways to say when a person was focused, and they agree only
loosely.

| Way of labelling | What it really measures | Weakness | Role here |
|---|---|---|---|
| Task behaviour (steady or erratic key presses, errors) | A period of higher error risk | Shares only 1.5 to 3% of its variation with what people say about their own attention | The label in `collect1` |
| Asking the person (thought probes) | What the person noticed and will say | Sparse; about a third of lapses go unnoticed; rates swing with the answer options | The check that would license the word "focus" |
| The EEG itself (indices, vendor "focus" scores) | Arousal, effort, eyes and muscle | Never validated on moment-to-moment lapses in a rested person | The thing under test |

Accuracy falls as the label gets closer to real attention.

| What the two classes are | Sensor | Published result |
|---|---|---|
| Different tasks or scenarios | One dry forehead electrode | 76.8% ([Liu 2013](https://pmc.ncbi.nlm.nih.gov/articles/PMC3812603/), random folds) |
| Steady against erratic inside one task | One dry forehead electrode | 73.5% ([Zhang 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/), probably flattering) |
| On-task against mind-wandering answers | 30 to 128 electrodes | 0.64 to 0.69 |
| The same, on a person the model never saw | Various | 54 to 64% |

**`collect` teaches the first rung.** Its two classes differ in what is on the screen, in breathing and in blinking,
and a model can use any of that. A classifier trained on task demand could not predict mind-wandering at all, while
one trained on the reports could ([Jin 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7689771/)). The honest name for the current model is "engaged against resting".

**`collect1` moves to the second rung.** Both classes come from one letter task, labelled each second by how steadily
the keys were pressed. Its labels are checked from the key presses alone before any EEG is trained on them: a session
whose steadiness trace is no bigger than a reshuffle of the same presses is saved but kept out of training. The
classes are called steady and unsteady, not focused and unfocused, because a steady hand with the mind elsewhere is
real. Expect a lower score than `collect` gives, and treat the luck level as a normal outcome: in the published
studies, the signal decodes for one person and is absent in the next.

## What accuracy to expect

**From published work.**

- One forehead channel, two classes, per second: about **70 to 80% within a person**, and most of those numbers are
  upper bounds from optimistic tests.
- On a new day, 5 to 15 points less.
- On a person the model never saw, lower again: 72.7% fell to 66.1% in one forehead study (Ogino 2018).
- The band's built-in attention score is a low bar. In the most cited independent test, NeuroSky's attention and
  meditation states were recognised 22% of the time.
- A score far above 80% is more likely a leak or an artifact than an unusually good model.

**Ben's model**, RBF-SVM on features v4.

| Check | 5 good-contact sessions (2026-11-12) | With the weak-contact session added (2026-11-16) |
|---|---|---|
| New session held out | 69.7% | 66.3% |
| Same day, blocks held out | 73.1% | 70.2% |
| Luck level (95th percentile of shuffles) | 60.8% | 58.1% |
| Band's attention score alone | 51.6% | 51.5% |
| Without the muscle feature | 68.4% | 67.4% |
| Letters task never seen in training | 68.7% | 66.6% |
| Typing task never seen in training | 54.3% | 54.6% |

The model beats luck and the band's own score, and almost all of what it learned is EEG, not muscle. The weak row is
the last one: trained only on the letters task, it barely recognises typing as focus. It partly knows the tasks, not
focus itself. Per session, the held-out score runs from 78% (first session) down to 57% (the weak-contact session).

## What we tested ourselves

| Date | Question | Result | Conclusion |
|---|---|---|---|
| 2026-11-11 | Which classifier is best? | Table above | Re-centring matters more than the algorithm |
| 2026-11-12 | Does blink rate help as an input? | New session 80.6% to 79.4%; same day 77.5% to 69.6% | No. It stays out. Retest if blocks get longer than 30 s |
| 2026-11-12 | Can a model trained on public EEG ([EEGMAT](https://doi.org/10.3390/data4010014), 36 people, rest against mental arithmetic) replace calibration? | 69% on unseen public people. **30% on the band**, below chance | No. 6 of the 9 features move the opposite way in the public data |
| 2026-11-12 | Same question on the band's own kind of sensor ([Mendeley workload set](https://doi.org/10.17632/gy4sbnn389), NeuroSky Fp1, 50 students) | Eyes-closed rest against maths: 88% on unseen people. Medium against hard maths: 48%. **On the band: 48 to 52%** | No. The device was not the problem. Public "rest" is eyes-closed rest, which is not the band's relax-against-focus contrast |
| 2026-11-12 | Does a formula with no calibration work? | 72% on the 4 sessions its signs were chosen on. The textbook engagement index: 52% | Shown beside the model in `focus` for comparison. Expect less on a new day |
| 2026-11-12, rerun 2026-11-16 | Is a 2-minute calibration enough? | First try, two sessions 7 minutes apart: 81%, equal to the full model. Rerun across 6 sessions: **2 minutes 59%, one whole session 65%, all other sessions 66%** | Not across days. The first result was a same-day effect. Two minutes lands at the luck level; more sessions are what help |
| 2026-11-16 | How much does the weak contact cost? | Noise about as large as the EEG. Projected 70% to 56–61%. **Measured: 57.2% against a luck level of 58.1%** | The reading is a coin flip on that contact. The lever left is the contact itself |

The scripts for the public-data and short-calibration tests are in `experiments/`.

## What changed in the code because of the research

From the roadmap in the literature report (A = fix now, B = new capability):

| Item | Status |
|---|---|
| A2 honest validation | Done, including the luck line |
| A3 more blocks per session | Default raised from 4 to 8 blocks |
| A4 artifact flags cover the whole window | Done |
| A5 correct blinks instead of dropping seconds | Done, by cutting blink samples out of the spectra |
| A6 check whether the model reads muscle | Done: one explicit `muscle` feature, and the "brain" line in every report |
| A7 drop the band's own scores as inputs | Done |
| B1 labels inside one task | Built as `collect1`. No real session recorded yet |
| B2 handling drift without a calibration phase | Mostly done: session re-centring, a slow running average live, frozen while adapt has changed the room |
| B10 slope and Hjorth features | Done. A personal alpha band is not |
| A9 personal percentile thresholds; B3 per-person normalising in the shared model; B9 blink features as a slow second stream | Not done |

The items about `adapt` and the drone are in [3. Usage cases](3%20Usage%20cases.md).

## Open questions

- **Does `collect1` work on this head?** It has only run in simulation. Record three sessions on a good contact before
  reading any score, and decide at four or five. If the held-out score does not clear its luck line, or clears it only
  with `muscle` or the clock, the finding is that this band cannot read steadiness for this person.
- **Does the model mean anything during real work?** Only thought probes during real work can show that. They are not
  built.
- **The shared `user` model** needs a second person's data before it can be tested at all.
- **The contact.** Every EEG result waits on the middle pad.
