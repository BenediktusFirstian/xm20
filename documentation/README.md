# XM20 documentation

Everything written about the XM20 headband toolkit that is not code: what the tool is, how its machine learning
works, and what research says the band can and cannot be used for. Gathered into this folder on 2026-11-16. How to
install and run the toolkit is in the [README](../README.md) one level up, and every command and option is in the
[manual](MANUAL.md).

## Start here: three summaries

| | File | What it answers |
|---|---|---|
| 1 | [Basics](1%20Basics.md) | What the band is, what each command does, and how a forehead voltage becomes a level on screen |
| 2 | [ML in EEG](2%20ML%20in%20EEG.md) | Why EEG is hard for machine learning, the features and the model, how to test honestly, what "focus" is being taught, and what our own tests showed |
| 3 | [Usage cases](3%20Usage%20cases.md) | What research says about each use: a focus display, feedback training, an adapting room, clench control, breathing, "focus frequencies", sleepiness |

For learning the field itself, [BCI-ML Study Book.pdf](BCI-ML%20Study%20Book.pdf) (2026-11-19, 77 pages) expands an
earlier study guide (`BCI-ML-Guide.md`, not in this repository) into chapters with worked examples, figures, exercises
with answers, and a chapter mapping it all onto the XM20 code.

## The research in ten lines

1. The band is one dry forehead electrode that streams raw EEG at 256 samples a second, with no pairing.
2. At the forehead, the signal below 3 Hz is mostly the eyes and above 20 to 25 Hz mostly muscle. The model uses 3 to
   25 Hz and measures muscle once, on purpose.
3. A person's signal shifts from day to day. Re-centring each session against its own average matters more than which
   algorithm is used.
4. Honest testing lowered the scores and made them mean something. Ben's model scores about 70% on a new day on a good
   contact, against a luck level of 61% and 52% for the band's own attention score.
5. Public datasets cannot replace personal calibration: models trained on them scored 30% and about 50% on the band. A
   2-minute calibration is not enough across days either.
6. The model learns "on a task" against "resting", not "focused" against "distracted". No method has a ground truth
   for focus. `collect1` was built to label inside one task; it has no real session yet.
7. Since 2026-11-13 the band's contact is weak. On it the score is at luck level (57%), and software cannot recover it.
8. No published system adapts light or sound to an EEG focus estimate. Adapt's screen warming points against the
   lighting evidence; breaks are the best-supported response. Only a concealed, randomised comparison can show a benefit.
9. Blinded trials find neurofeedback no better than a replay, so the drone is a viewer, not a trainer.
10. "Frequency matching" (binaural beats, flicker, 40 Hz) fails. Breathing at six breaths a minute holds up, for calm.
    The band is most useful as an instrument for one person's own blind trials.

## The full material

### Reports

| File | Written | What it is | Summarised in |
|---|---|---|---|
| [How XM20 turns EEG into focus](reports/How%20XM20%20turns%20EEG%20into%20focus.md) | 2026-11-11 | The signal path step by step: packets, the Fourier transform with a worked example, the bands, the viewer's rules, the focus classifier | 1 |
| [SVM and the 9 features explained](reports/SVM%20and%20the%209%20features%20explained.md) | 2026-11-13 | Each feature, how the SVM works, how it is tested, where Ben's model stood | 1, 2 |
| [Forehead EEG focus literature](reports/Forehead%20EEG%20focus%20literature.md) | 2026-11-10 | The literature review: the ten closest published systems, validation leaks, artifacts, adapt's actuators, how to evaluate, and a roadmap (A, B, C) | 2, 3 |
| [Focus and unfocus labelling methods](reports/Focus%20and%20unfocus%20labelling%20methods.md) | 2026-11-16 | How research decides when a person was focused: behaviour, asking, the EEG itself. The design behind `collect1` | 2 |
| [Entrainment and vehicle sleep](reports/Entrainment%20and%20vehicle%20sleep.md) | 2026-11-16 | "Frequency matching", why people sleep in cars and planes, and fourteen candidate features ranked | 3 |
| [Focus estimate lag](reports/Focus%20estimate%20lag.md) | 2026-12-16 | How many seconds the focus number and level run behind a real switch, measured by replaying Ben's sessions; the lenient level calls most relaxing "focused"; a threshold test that moved the "focused" line to 0.525 (2026-12-21) | – |

### References

[REFERENCES.md](REFERENCES.md): every paper and dataset, by topic, with a link to its record.

### Research notes

The raw notes behind the three literature reports, with every source and how closely it was read (full text,
abstract only, or second hand). Go here to check a claim.

| Folder | Files |
|---|---|
| [Forehead EEG focus literature](research_notes/Forehead%20EEG%20focus%20literature/) | `features_and_signal`, `models_labels_drift`, `closed_loop_adaptive`, `environment_interventions`, `neurofeedback_display` |
| [Focus and unfocus labelling methods](research_notes/Focus%20and%20unfocus%20labelling%20methods/) | `behavioural_labels`, `self_report_and_real_work_labels`, `eeg_focus_scores_and_markers` |
| [Entrainment and vehicle sleep](research_notes/Entrainment%20and%20vehicle%20sleep/) | `entrainment_evidence`, `vehicle_sleepiness`, `closed_loop_and_sleep_onset` |
| [Focus lag](research_notes/Focus%20lag/) | `measure_lag.py` (the replay, rerun with `python measure_lag.py <repo folder>`), `lag.json` (its output), `threshold_sweep.py` and `thresholds.json` (the threshold test) |

### Device

[DEVICE.md](DEVICE.md): the band's identity, Bluetooth service, packet format and the bytes not yet decoded, all
found by connecting to it.

## Reading the older reports

Each report describes the code as it was on its date. Two things to keep in mind:

- **Forehead EEG focus literature** was written before the rework of 2026-11-11. It describes about 25 features, a
  settings search, a separate baseline step and 4-block sessions. Most of its "likely wrong now" items have since been
  fixed. The status of each roadmap item is in [2. ML in EEG](2%20ML%20in%20EEG.md) and
  [3. Usage cases](3%20Usage%20cases.md).
- **SVM and the 9 features explained** gives Ben's numbers from 5 sessions on features v3. The current numbers, with a
  sixth session on the weak contact, are in [2. ML in EEG](2%20ML%20in%20EEG.md).
