# Closed-loop (biocybernetic / neuroadaptive / passive-BCI) systems driven by EEG engagement: control-loop design and evaluation, mapped onto the XM20 "adapt" app

Scope note: this file covers loop design and evaluation. Whether warm screen colour or pink/brown noise *help* focus is the topic of the neighbouring file `environment_interventions.md`; here they come up only as possible confounds that feed back into the EEG.

XM20 reference point used throughout: one dry forehead electrode; 1 Hz focus probability; 60 s EMA; hysteresis (FOCUSED in >0.65 / out <0.55; LOW in <0.35 / out >0.45); 3 min dwell; 10 min cooldown, max 3 changes per hour, return-to-default skips cooldown; bad signal 30 s -> UNKNOWN (hold), 5 min -> default; LOW_FOCUS action = 6500 K -> 4500 K over 90 s plus brown -> pink noise crossfade over 20 s; Pause/Quit window; per-second SQLite log. Suggestions are labelled **S1, S2 ...** under "Inferences". They are my proposals, not findings.

---

## Q1. Classic biocybernetic adaptive automation (Pope 1995; Freeman 1999/2000; Prinzel 2000/2003): negative vs positive feedback, window lengths, stability, switching frequency

### Takeaway
The NASA Langley / Old Dominion loop recomputed beta/(alpha+theta) every 2 s over a sliding window (about 40 s in the reports I could find). A good index was one that gave stable behaviour under negative feedback and unstable behaviour under positive feedback. **Many switches under negative feedback was the expected sign that the loop worked, not a failure.** Later studies added yoked and random-switching controls, and in those studies adaptive aiding beat both controls on performance and workload. XM20 works on a timescale about two orders of magnitude slower, because its "switches" (environment changes) are costly and noticeable.

### Cited Findings
- Pope, Bogart & Bartolome (1995, *Biological Psychology* 40:187–195), "Biocybernetic system evaluates indices of operator engagement in automated task". Several EEG band-ratio indices were tested as the input to a loop that moved a compensatory tracking task between manual and automatic modes. beta/(alpha+theta) worked best. Indices were judged on whether the loop was stable under negative feedback and unstable under positive feedback. — [NTRS record](https://ntrs.nasa.gov/search.jsp?R=20050000198); summary in [Scerbo, "Adaptive Automation" chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)
- In the Pope paradigm the index was recalculated every 2 s and the task mode changed if needed. Under negative feedback the system was expected to switch modes *more often*, holding engagement steady. Under positive feedback it was expected to drive engagement to an extreme and stay there, with fewer switches. **The difference in switch frequency between the two conditions was itself the measure of how sensitive an index was.** — [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)
- Window and rule in a NASA follow-up: under negative feedback, tracking switched to (or stayed in) manual when the index was *decreasing* (negative slope) over a moving 40 s window updated every epoch (2 s). This NASA report also compared three "determinants" of the switch: slope, absolute level, and baseline-relative. — [NTRS 19970003078, "A Comparison of Three Determinants of an Engagement Index for Use in a Simulated Flight Environment"](https://ntrs.nasa.gov/citations/19970003078). **UNVERIFIED detail:** I saw the 40 s / 2 s wording only in a search-result excerpt. The NTRS PDF is a scanned image and I could not OCR it. A search abstract also said that absolute engagement levels gave better tracking than slope in a second experiment, but I could not confirm which paper that sentence belongs to.
- Freeman, Mikulka, Prinzel & Scerbo (1999, *Biol Psychol* 50:61–76; 2000, *Appl Psychophysiol Biofeedback* 25:103–115). Tasks came from the MAT battery: tracking, resource management, system monitoring. Only tracking was switched. Negative feedback: automatic mode when the index rose above a pre-set baseline (high engagement), manual when it fell below. Positive feedback reversed this. Tracking performance was better under negative feedback, as predicted. — [Freeman et al. 2000, Springer](https://link.springer.com/article/10.1023/A:1009566809021); [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)
- Window size: Prinzel (1997) compared 40 s and 4 s windows, and the shorter window was reportedly more sensitive. — **secondary and UNVERIFIED** (a garbled excerpt of a later Scerbo chapter, seen in [search results](https://www.researchgate.net/publication/2363533_The_Efficacy_of_Psychophysiological_Measures_for_Implementing_Adaptive_Technology)).
- Prinzel, Freeman, Scerbo, Mikulka & Pope (2000, *Int J Aviation Psychology* 10:393–410): a closed loop driven by the EEG engagement index, with one or three MAT tasks, moderated the operator's engagement level. — [PubMed 11762443](https://pubmed.ncbi.nlm.nih.gov/11762443)
- Prinzel et al. (2003, *Human Factors* 45:601–614) had three groups: adaptive (own-EEG switching), **yoked control**, and **random-switching control**. Adaptive automation improved performance and lowered workload, and P300 amplitude tracked task demand in parallel with performance and subjective measures. — [DOI](https://doi.org/10.1518/hfes.45.4.601.27092); abstract via [library record](https://bvbvf1.bib-bvb.de/vufind/PrimoRecord/cdi_proquest_miscellaneous_71576884)
- NASA TM-2001-211016 (Prinzel, Pope, Freeman, Scerbo, Mikulka): under negative feedback, adaptive aiding improved tracking (lower RMSE) and lowered NASA-TLX relative to comparison groups. — [NTRS 20010060403](https://ntrs.nasa.gov/citations/20010060403) (full text is a scanned image; findings taken from the abstract only)
- Bailey et al. (2003), described in Scerbo's chapter: each yoked participant got exactly the switch schedule of a paired adaptive participant, and their own EEG had no effect. There were three 15 min trials. High-complacency participants had much worse situation awareness when yoked, but not when adaptive. — [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)
- Bailey, Scerbo, Freeman, Mikulka & Scott (2006, *Human Factors* 48:693–709): a brain-based *adaptive* system (EEG-switched) gave better perceptual-level situation awareness and lower workload than an *adaptable* system where the user switched automation by hand. — [SWOV record](https://swov.nl/nl/publicatie/comparison-brain-based-adaptive-system-and-manual-adaptable-system-invoking-automation)
- Mikulka, Scerbo & Freeman (2002, *Human Factors* 44:654–664) extended the biocybernetic system to vigilance. — [DOI](https://doi.org/10.1518/0018720024496944) (title and venue only; I did not read the details)
- Scerbo's chapter does not discuss oscillation as a hazard. It names reactive delay (the system can act only after a change has been measured) and mode confusion / reduced predictability as the main problems. It cites Mozer's adaptive house, where error and discomfort costs converged in about 24 days, as evidence that user and system both need time to adapt. — [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)

### Inferences
- The classic loops changed something cheap and task-relevant (who does the tracking) every few seconds, and treated alternation as success. XM20 changes something global and noticeable, at most 3 times an hour. The 60 s EMA, 3 min dwell and 10 min cooldown put its earliest reaction to a real lapse at roughly 4 minutes or more. So XM20 regulates **tonic** (minutes-scale) disengagement, not the phasic lapses the NASA loops or deBettencourt (Q3) targeted. That is a legitimate choice, but it should be stated in the app's documentation.
- **S1 (loop-identification test, after Pope/Freeman):** add an evaluation-only `--contingency reversed` mode that applies the warm/pink environment when the state is FOCUSED instead of LOW (positive feedback). If the index is really in the loop and the intervention really raises focus, then: (a) the normal (negative) mode should show more alternation and more time near the middle, and (b) reversed mode should show longer runs that stay in one state. If both modes look the same, the intervention has no measurable effect on the index.
- **S2 (determinant choice):** XM20 triggers on *level* (EMA crossing 0.35). The NASA work compared slope, absolute and baseline-relative triggers. Log the EMA slope (e.g. the 5 min regression slope of the probability) alongside the level, so a slope-plus-level rule (falling AND low) can be compared offline on the same data. Szafir & Mutlu also used a slope rule (Q3).
- **S3 (fast "bench" mode for tuning):** to collect enough adaptation events to estimate loop gain, run occasional short evaluation sessions with a much faster, low-salience version: e.g. dwell 30 s, cooldown 2 min, noise crossfade only. This mirrors the 2 s / 40 s regime the classic studies used to characterise loop dynamics. Keep the production parameters for normal use.

### Gaps
- I could not verify the exact window and update parameters in Pope et al. 1995 or Freeman et al. 1999, or switch counts per condition. Both NTRS PDFs I retrieved are scanned images with no text layer. The full texts (ScienceDirect for *Biol Psychol*; NTRS with OCR) would settle this.
- The Prinzel (1997) 4 s vs 40 s comparison is known only through a garbled secondary excerpt.
- None of these papers reports an explicit dwell, hysteresis band or minimum inter-switch interval. The classic loops seem to have switched as often as the 2 s update allowed.

---

## Q2. Physiological computing design frameworks (Fairclough 2009; Fairclough & Gilleade 2012; Ewing, Fairclough & Gilleade 2016; Zander & Kothe 2011; Zander et al. 2016): design rules

### Takeaway
Fairclough's rules: (1) validate the psychophysiological inference before closing the loop (diagnosticity, sensitivity, reliability, under operational conditions); (2) deploy *explicit* (noticeable) adaptations conservatively because false alarms damage trust, while *implicit* (unnoticed) adaptations can be used liberally; (3) prefer negative-feedback dynamics; (4) let the user experience the negative state before the system responds; (5) give the user full control and an understanding of what the system can do. Ewing et al. 2016 is the worked example: EEG measures were validated first, small adaptations were deliberately left unannounced, and the authors explicitly call for random or yoked controls instead of manual ones.

### Cited Findings
- Fairclough (2009, *Interacting with Computers* 21:133–145) names six fundamental issues: (1) the psychophysiological inference, (2) validating it, (3) representing the user's state, (4) awareness and interaction design, (5) dynamics of the biocybernetic loop, (6) ethics. — [Fairclough 2009 PDF](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **Measure selection:** choose measures for *diagnosticity* (indexes the target state and is unaffected by related states), *sensitivity* (responds quickly to changes) and *reliability* (consistent across people and environments). Validate against task manipulations and against subjective or behavioural indicators, **under operational conditions and with the target users**. — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **False alarms vs misses:** a false alarm is when the system detects a state change the user does not perceive. A miss is when the system fails to detect one the user does perceive. False alarms are "potentially the most pernicious", especially when they cause unwelcome adaptation. Monitoring is high-frequency, so even a small false-alarm rate adds up to many misdiagnoses. — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **Explicit vs implicit adaptation:** explicit adaptations prompt users to check their own state, which creates false-alarm potential. They "should be deployed conservatively", meaning infrequently or with conservative criteria. Implicit adaptations that go unnoticed "may be utilised liberally", but they are hard to design and their potency is unproven. Under strong distress, users may expect an explicit acknowledgement, and silence counts as a miss. — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **Loop dynamics:** negative feedback reduces the gap between the measured and desired engagement and gives stability ("perfect" for keeping users in a comfort zone). Positive feedback amplifies the gap and leads to performance instability (citing Freeman et al. 1999). — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **Conservative regime and autonomy:** the loop's sensitivity should be engineered to prevent over-corrective activation, and "the user should be allowed to experience a negative emotional state before the system responds", both for face validity and to avoid over-constraining self-regulation. Picard & Klein's "computational soma" warning is cited: a system that always neutralises negative states can disempower the user. — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **Control and transparency:** "who retains control over the process of manipulation" is the key issue. Reciprocal accountability and "granting the individual full control over the system" are described as essential. Users need to understand how the system works and what range of manipulations it can apply, as a way to calibrate trust. Implicit adaptation gives no cues that support self-management. — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- **Monitoring responses:** the loop may usefully watch how the user responds to each intervention, to individualise the dialogue. — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- Fairclough & Gilleade, "Construction of the Biocybernetic Loop: A Case Study" (venue usually given as ACM ICMI 2012, not printed in the PDF text I read). The paper sets out a six-stage design cycle; stages 3–6 are a quantified model of user state, a real-time model, design of the adaptive interface, and evaluation. Construction "must be transparent at every stage". "The time window for data analysis and categorisation sets the minimum response time at the interface." If the trigger window is too short, "it was easily influenced by sudden fluctuations in EEG power that were unrepresentative." — [Fairclough & Gilleade PDF](https://physiologicalcomputing.org/wp-content/uploads/2015/03/biocybernetic-loop_v5.pdf)
- Same paper, on evaluation: comparing against a manual version is asymmetric, because manual control is coarser and there is a large novelty effect. Novelty may be resolved by longitudinal testing. A second level of evaluation compares loop variants (different criteria, different control dynamics, random adaptation). Loop behaviour should be reported directly, for example how often adaptations fire and the counts of each type. In hindsight their three trigger levels were too narrow to produce different experiences, and all three used a 2 s window. — [Fairclough & Gilleade PDF](https://physiologicalcomputing.org/wp-content/uploads/2015/03/biocybernetic-loop_v5.pdf)
- Ewing, Fairclough & Gilleade (2016, *Front Hum Neurosci* 10:223), adaptive Tetris:
  - Study 1 (N=20) validated the measures before any loop was built. Fz theta peaked at high demand (an inverted U). Upper alpha at P4 fell linearly with demand. Theta was chosen as the effort index partly because it did *not* respond to monetary incentive, i.e. for diagnosticity.
  - The loop used a 2 s FFT and assessed changes in 5 s epochs against a resting baseline taken while watching a relaxing video. Three trigger levels: liberal (100% deviation), moderate (150%), conservative (200%).
  - Adjustments were "small" and covert, because pilot testing favoured unannounced changes.
  - Study 2 (N=10, within-subjects, 5 min games): conservative 63.6 increases / 43.2 decreases per game; liberal 28.6 / 62.4; manual 9.4 / 1.7. Immersion (IEQ) was not significantly different, but trended highest for manual (73.9 vs 64.7–66.1).
  - The liberal system's frequent "overload" detections suggested the overload criterion itself was wrong (a false-alarm-prone inference).
  - The authors recommend random or yoked controls instead of a manual condition, and longer exposure than 5 min. They describe the user–adaptation interaction as "an object of study in itself".
  — [Ewing et al. 2016, PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503)
- Ewing et al. report no hysteresis or minimum interval between adaptations. Adaptation frequency depended only on how many epochs met the trigger. — [Ewing et al. 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503)
- Zander & Kothe (2011, *J Neural Eng* 8:025005) define passive BCI as a third category beside active and reactive BCI: it uses brain activity that is not aimed at voluntary control, as implicit input about the user's state. — summarised in [Frontiers 2017 secondary source](https://www.frontiersin.org/journals/human-neuroscience/articles/10.3389/fnhum.2017.00370/pdf) and [Wikipedia: Thorsten O. Zander](https://en.wikipedia.org/wiki/Thorsten_O._Zander). **I did not read the primary text.**
- Zander, Krol, Birbaumer & Gramann (2016, *PNAS* 113:14898–14903) introduced "neuroadaptive technology". Medial-prefrontal responses to cursor moves, graded by how much they violated the user's expectation, were accumulated into a user model that steered the cursor, with no deliberate commands. This is evidence that implicit EEG responses to the *system's own actions* can drive adaptation. — [PMC5206562](https://pmc.ncbi.nlm.nih.gov/articles/PMC5206562); [press summary](https://idw-online.de/en/news666522)

### Inferences
- XM20 already follows several of Fairclough's rules. The 3 min dwell is the "let the user experience the state first" rule. The cooldown and hourly cap are the "explicit adaptations, deploy conservatively" rule. Pause/Quit is the "full control" rule. The return to default with no cooldown is the conservative, safe-by-default direction.
- The open design question is whether XM20's interventions are explicit or implicit. A 2000 K warm shift over 90 s and a 20 s noise crossfade are probably noticeable, which makes them explicit and so false-alarm-prone. That supports the conservative rate. If the aim is implicit adaptation, slower and smaller changes would let the system fire more often at less cost to trust.
- **S4 (validate the inference in the operational setting before trusting the loop):** run the Ewing Study 1 pattern as an open-loop protocol inside the toolkit (the `collect` block picker already exists). Alternate demanding and easy blocks of the user's real work, with **no** environment changes, and confirm that the focus probability separates them at XM20's own timescale (60 s EMA). Then check diagnosticity against nuisance factors: talking, chewing, frowning, screen brightness, time of day. A forehead dry electrode is especially exposed to EMG and EOG.
- **S5 (diagnosticity against the intervention itself):** the intervention must not move the classifier input directly. Test with scheduled, non-contingent warm/noise switches during steady work and check the probability does not step at the onset (see S10 in Q4). This is Fairclough's "unaffected by related states" criterion applied to the actuator.
- **S6 (transparency without prompts):** the user chose no self-report prompts and no tray app. Fairclough's transparency rule can still be met passively. Give the small Pause/Quit window a one-line status, e.g. "Low focus detected 3 min ago → warming screen (2 of 3 this hour)", and a hover or info text explaining the rules. Log every display of that text. This adds no prompt and no interruption.
- **S7 (implicit veto signal):** log Pause/Quit presses together with time since the last environment change. A Pause within, say, 2 minutes of an action is the nearest thing to a "false alarm" label available without self-report (Fairclough's "monitor how users respond to each intervention"; Mozer's override-as-signal idea in the Scerbo chapter). An optional unprompted "Undo this change" button would give a cleaner label. It is a button, not a prompt, so it stays within the user's no-prompt decision.

### Gaps
- I could not get the primary text of Zander & Kothe 2011 in this session, so the definition comes from secondary summaries.
- Fairclough's "full control" and transparency arguments are conceptual. I found no empirical study comparing transparent and covert ambient EEG-driven adaptation for trust or outcomes.
- Hettinger et al. 2003 ("Neuroadaptive technologies", *Theoretical Issues in Ergonomics Science*) was not retrieved.

---

## Q3. Modern closed-loop attention systems (AttentivU, deBettencourt 2015, EEG-adaptive tutoring, adaptive automation in realistic settings): what was adapted, how fast, outcomes

### Takeaway
Modern attention loops react within about 15–30 s, use brief explicit cues (a vibration, a robot gesture) or continuous stimulus modulation, and when well controlled they beat **random or yoked** controls, not just no-feedback. AttentivU uses a single forehead (FPz) electrode, so it is the closest hardware analogue to XM20. Its random-vibration control also raised engagement over no feedback, a clear warning that adaptive vs static comparisons inflate the contingency effect. deBettencourt deliberately made the task *harder* during lapses, arguing that making it easier could reward lapsing.

### Cited Findings
- **AttentivU** (Kosmyna & Maes 2019, *Sensors* 19:5200)
  - Hardware: BrainCo Focus 1 headband, hydrogel electrode at **FPz**, reference/ground at TP9, 160 Hz.
  - Index: Pope's beta/(alpha+theta) from 5 s sliding-window PSD with EWMA smoothing, scaled 0–100 per person from calibration min/max. Low = 0–30, medium 31–70, high 71–100.
  - Timing: a smoothed score every **15 s**. Vibration (1 s, 0.3 g, 40 Hz, two motors below the collarbones) fires only after engagement stays low for **at least 15 s**, and again within 60 s if still low.
  - Random control: vibrations not tied to EEG, intervals of 4–6 min with a 2 min refractory period.
  — [PMC6929136](https://pmc.ncbi.nlm.nih.gov/articles/PMC6929136)
- AttentivU outcomes:
  - Study 1: N=36, within-subjects, three video lectures of 11–26 min, counterbalanced. EEG engagement: biofeedback 51.72, random 35.32, none 28.07. Quiz: 7.35 vs 5.27 vs 4.38. Self-rated engagement: 4.52 vs 2.38 vs 1.02. Only 2 of 36 found the vibration bothersome.
  - Study 2: N=12, between-subjects, live lectures. Same ordering.
  - Limitations the authors list: small samples, momentary learning only, no habituation or long-term data, empirically chosen thresholds, fixed feedback rules, participants aware of monitoring.
  — [PMC6929136](https://pmc.ncbi.nlm.nih.gov/articles/PMC6929136)
- **deBettencourt, Cohen, Lee, Norman & Turk-Browne** (2015, *Nat Neurosci* 18:470–475)
  - Task and decoding: real-time fMRI on a sustained-attention task with blended face/scene images. Whole-brain MVPA (L2 logistic regression, accuracy about 0.78), retrained on recent blocks.
  - Timing: TR = 2 s, output averaged over the 3 preceding volumes, so feedback reflected brain states 2–8 s old.
  - Feedback: a sigmoid with inflection at 0.60 mapped the decoder output to the proportion of task-relevant image content (17–98%). When attention lapsed, the relevant category faded and the task got **harder**.
  — [PMC4503600](https://pmc.ncbi.nlm.nih.gov/articles/PMC4503600)
- deBettencourt yoked design and outcomes:
  - Design: 16 controls were each matched (age, gender, handedness) to a feedback participant and received that participant's feedback stream. 80 adults in total across five groups.
  - Sensitivity (A'): improved pre to post in the feedback group (p = .01) but not in controls (p = .26); group × time interaction p = .04. Improvement correlated with how much feedback improved over training (r = .78).
  - Controls' sham feedback still correlated with what their own brains would have produced (mean r = .29).
  - Awareness: 11/16 feedback participants vs 4/16 controls felt in control of the images.
  - Rationale: lowering task-relevant content during lapses externalises the consequences of inattention as an error signal. Making the task easier during lapses could reward lapsing.
  — [PMC4503600](https://pmc.ncbi.nlm.nih.gov/articles/PMC4503600)
- **Szafir & Mutlu** (CHI 2012, "Pay Attention!")
  - Hardware: NeuroSky MindSet, a dry electrode at **FP1** (a consumer single-forehead-site device, like XM20). Engagement smoothed with an EWMA.
  - Drop detection: polled in **15 s intervals**, chosen in pre-testing as the shortest window that allowed accurate prediction. A drop needed both a derivative threshold (recent 15 s slope more negative than the slope over all data so far) and a least-squares-regression threshold. A new cue was suppressed if one had fired in the preceding 15 s window.
  - Action: the robot storyteller raised its voice and gestured.
  - Conditions: N=30 between-subjects (10 per condition): low immediacy, random cues, adaptive. **The random condition got the same number of cues** the adaptive robot produced in its last trial.
  - Outcome: adaptive improved recall by 43% over the low-immediacy baseline, and the planned contrast of adaptive vs random+low was significant.
  — [CHI'12 PDF](https://pages.cs.wisc.edu/~bilge/pubs/2012/CHI12-Szafir.pdf)
- A later HRI paper notes that other studies with similar setups did not reproduce the Szafir & Mutlu engagement/recall effect. — [Ziadeh et al., AAU](https://vbn.aau.dk/files/513847674/lbr1133_ziadeh.pdf)
- **Aricò et al.** (2016, *Front Hum Neurosci* 10:539), passive-BCI adaptive automation in a realistic air-traffic-control simulator
  - Index: 9 wet channels, frontal theta and parietal alpha with individual alpha frequency, per-subject asSWLDA. 2 s epochs, then a **30 s moving average**, "chosen as a trade-off between measurement resolution and a reasonable rate of automation switching". Threshold set by per-subject ROC from 2 × 3 min calibration runs.
  - Trigger: automation ON whenever the index exceeded the threshold, and deliberately never below it, to avoid underload. No dwell or hysteresis reported.
  - Outcomes (N=12 student controllers): automation fired more in hard than easy segments (p = .04). Reaction-time performance was better with automation on (p = .045). NASA-TLX was not significantly lower (p = .068).
  — [PMC5080530](https://pmc.ncbi.nlm.nih.gov/articles/PMC5080530)

### Inferences
- **Speed:** every modern loop above acts within roughly 15–30 s of a detected drop, using brief and explicit cues. XM20 acts after about 4 minutes or more and changes the environment for a long period. The evidence base for "EEG-triggered ambient environment change improves focus" is therefore much thinner than for "EEG-triggered brief cue redirects attention". XM20's design is extrapolating, not replicating.
- **Non-specific effects are large:** in AttentivU, random vibrations alone raised EEG engagement from 28 to 35 and quiz scores from 4.4 to 5.3. Any XM20 evaluation against a "never change anything" condition will mix the alerting effect of *any* change with the effect of a *well-timed* change.
- **S8 (new "cue" mode, AttentivU/Szafir style):** add an optional second actuator that is brief and explicit, such as a soft 1 s chime or a 2 s screen-edge glow. It fires after the EMA has been LOW for a short time (e.g. 30–60 s), with a refractory period (e.g. 5 min), and does not count against the 3/hour environment budget. This tests the better-supported mechanism with the same hardware class. The environment change stays as the slow, tonic layer.
- **S9 (direction-of-contingency mode, deBettencourt):** XM20 currently makes the environment *more pleasant* when focus is low, and returns it to default when focus recovers. Under an operant reading, that could reinforce low-focus periods. A testable alternative "contrast" mode: the default environment is the pleasant one, and the environment drifts slightly *less* pleasant during sustained LOW, restoring when focus recovers. Compare it with the current "support" mode under the S12 protocol. This is a hypothesis test, not a recommendation to switch.
- **Threshold calibration (AttentivU, Aricò):** both scale or threshold per person from a calibration session (min/max, or ROC). XM20's fixed 0.35/0.65 cut-offs assume the probability is calibrated. Log daily percentiles of the raw probability, so the cut-offs can be re-expressed as per-day quantiles if the distribution drifts (e.g. with electrode contact).

### Gaps
- I did not retrieve later AttentivU work (glasses form factor, 2020+), EEG-adaptive tutoring systems beyond Szafir & Mutlu, or EEG-driven smart-home or office environment control. I found **no primary study of an EEG-closed-loop that changes ambient light colour or background noise to raise focus** and reports controlled outcomes. Treat this as a genuine gap in the literature (or at least in what I could find), not a confirmed absence.
- I did not retrieve deBettencourt et al.'s later work (e.g. real-time triggering of memory encoding on attention state).

---

## Q4. Control-theory issues: hysteresis, dwell, minimum inter-adaptation interval, oscillation, and interventions that alter the EEG

### Takeaway
The literature is surprisingly thin on formal loop stability. Most published loops use a single threshold with no hysteresis or dwell, and stability was judged empirically by contrasting negative and positive feedback. The two explicit trade-off statements are Aricò (a 30 s smoothing window chosen to balance resolution against switching rate) and Fairclough & Gilleade (the analysis window sets the minimum response time, and windows that are too short respond to unrepresentative fluctuations). XM20's specific risk is a slow limit cycle (warm → recover → revert → relapse → warm), and actuator-to-sensor leakage (light/sound/blink changes showing up at a forehead electrode). Both can be detected from data XM20 already logs plus a few additions.

### Cited Findings
#### Loop timing across studies (for calibrating XM20's parameters)
| System | Smoothing / window | Decision cadence | Refractory / hysteresis | Source |
|---|---|---|---|---|
| Pope / Freeman / Prinzel (NASA, ODU) | about 40 s sliding window (unverified), 2 s epochs | every 2 s | none reported; frequent switching expected under negative feedback | [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm); [NTRS 19970003078](https://ntrs.nasa.gov/citations/19970003078) |
| Ewing et al. 2016 Tetris | 2 s FFT, 5 s epochs vs baseline | per epoch | none reported; about 100 adjustments per 5 min game | [PMC4870503](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503) |
| Szafir & Mutlu 2012 | EWMA, 15 s windows, slope + LSR rule | every 15 s | no cue if one fired in the previous 15 s | [CHI'12 PDF](https://pages.cs.wisc.edu/~bilge/pubs/2012/CHI12-Szafir.pdf) |
| AttentivU 2019 | 5 s PSD + EWMA | every 15 s | low ≥15 s to fire; repeat ≤60 s; random control 2 min refractory, 4–6 min intervals | [PMC6929136](https://pmc.ncbi.nlm.nih.gov/articles/PMC6929136) |
| Aricò et al. 2016 ATC | 2 s epochs + 30 s moving average | continuous | single threshold, one-sided (no automation below it) | [PMC5080530](https://pmc.ncbi.nlm.nih.gov/articles/PMC5080530) |
| deBettencourt 2015 rtfMRI | 3-volume average (2–8 s lag) | every 2 s (TR) | continuous sigmoid mapping, no discrete switching | [PMC4503600](https://pmc.ncbi.nlm.nih.gov/articles/PMC4503600) |

- Positive feedback leads to instability, and negative feedback is the stabilising choice (Fairclough citing Freeman et al. 1999). — [Fairclough 2009](https://physiologicalcomputing.org/wp-content/uploads/2015/03/fundamentals1.pdf)
- "The time window for data analysis and categorisation sets the minimum response time at the interface". Short trigger windows are swayed by unrepresentative EEG fluctuations. — [Fairclough & Gilleade](https://physiologicalcomputing.org/wp-content/uploads/2015/03/biocybernetic-loop_v5.pdf)
- Aricò chose 30 s smoothing explicitly to keep automation switching at a "reasonable rate". — [PMC5080530](https://pmc.ncbi.nlm.nih.gov/articles/PMC5080530)
- Brain-based systems are inherently reactive: they must wait for a change to be measured, and even short delays matter. A hybrid operator model was proposed to anticipate instead. — [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)
- In deBettencourt's yoked controls, the externally driven feedback stream still correlated (r = .29) with the controls' own decoded attention. In other words, the stimulus changes moved the measured brain state even without contingency. This is direct evidence that the actuator feeds back into the sensor. — [PMC4503600](https://pmc.ncbi.nlm.nih.gov/articles/PMC4503600)
- Light colour temperature can modulate EEG and ERP measures:
  - An office-lighting study (*Sci Rep* 2021) compared 3000 K and 6500 K using P3b, and reported that 3000 K / 750 lx produced the lowest mental workload. — [DOAJ record](https://doaj.org/article/85e6c9ae7c9a48afb904f02637bd7c65) (abstract-level only)
  - Another study found lower alpha and alpha-theta power at 500 lx / 8000–12000 K than in dim light. Illuminance is confounded with colour temperature there. — [JHSW 2021](https://journals.tums.ac.ir/jhsw/article-1-6581-en.pdf)
  - A thesis reports 5000–8000 K generally positive for alertness. — [Leeds thesis](https://etheses.whiterose.ac.uk/id/eprint/36789/)
  These are room-lighting studies, not monitor white-point shifts.
- Evidence that pink or white background noise changes EEG spectral power is sparse. A 2021 Flanker study found binaural/monaural beats did not reliably change EEG power relative to a pink-noise condition. — [Exp Brain Res 2021](https://link.springer.com/article/10.1007/s00221-021-06155-z). Barry & De Blasio's "pink/white noise in EEG" work concerns *aperiodic EEG components*, not acoustic exposure. — [Western Sydney record](https://researchers.westernsydney.edu.au/en/publications/characterizing-pink-and-white-noise-in-the-human-electroencephalo/). Both are easy to confuse with acoustic-exposure findings in searches.
- Consumer forehead EEG is "highly susceptible to noise" and to EMG from scalp and face muscles. — [Szafir & Mutlu CHI'12](https://pages.cs.wisc.edu/~bilge/pubs/2012/CHI12-Szafir.pdf)

### Inferences
- **XM20's effective latency:** a 60 s EMA, plus the time to cross the hysteresis edge, plus a 180 s dwell, means the earliest action comes about 4+ minutes after a real step change. The 90 s colour ramp then finishes about 5–6 minutes after onset. That is 10–20× slower than any loop above. The triple protection (EMA + hysteresis + dwell) also risks the system **rarely acting at all**, which makes evaluation slow (see Q5).
- **Likely limit cycle:** suppose the intervention does help. Focus rises above 0.45, the state leaves LOW, and the environment reverts immediately with no cooldown. If the help depended on the intervention, focus falls back, LOW re-enters, and after the 3 min dwell plus whatever cooldown remains from the original action, the system warms again. The result is a sawtooth with a period of about 15–20 min, capped by 3 changes per hour. In Pope's framing this alternation is the *signature of a working negative loop*. In a desktop environment it is the annoyance XM20 wants to avoid.
- **Positive-feedback risk specific to XM20:** if warmer, dimmer-looking light lowers alertness (the room-lighting literature leans that way, though screen white-point effects are surely smaller), then warming the screen *because* focus is low could push the measured index lower still. That is a positive-feedback configuration, and the loop would stick in LOW with the environment held warm. Only data can tell; see S10 and S12.
- **S10 (actuator→sensor leakage test):** log a per-second `actuator_phase` column (idle / ramping_in / held / ramping_out, plus the noise crossfade phase). Offline, average the raw focus probability and its inputs (band powers, blink/EOG proxy, signal quality) over −120…+300 s around each action onset, separately for real actions, replayed or sham actions (S12), and shadow decisions (S11). A change that steps exactly at the physical onset (within the 20 s crossfade or 90 s ramp), faster than cognitive change plausibly happens, and is also present for scheduled non-contingent switches, points to an artefact or direct sensory effect, not a focus change.
- **S11 (shadow decisions everywhere):** run the state machine in every mode, including static and sham, and log `would_act` events with the reason they were or were not executed: `executed` / `blocked_dwell` / `blocked_cooldown` / `blocked_hourly_cap` / `blocked_unknown` / `mode_static`. This gives (a) tuning data on how often dwell or cooldown is what stops an action, and (b) the matched control events needed to separate a real effect from regression to the mean. LOW is entered at an extreme, so the probability will tend to recover even if the intervention does nothing.
- **S12 (revert policy):** to damp the sawtooth, make the revert hysteretic too. For example, revert only after NEUTRAL or FOCUSED has held for 5–10 min, and ramp back slowly (e.g. 3–5 min). Alternatively, keep the adapted environment until a natural break (Pause or session end). Compare relapse rates between revert policies with a `relapse_within_15min_of_revert` metric.
- **S13 (oscillation detector at runtime):** if there have been ≥2 LOW→revert→LOW cycles within 60 min, stop reverting and hold the adapted environment for the rest of the session, logging `oscillation_hold`. Alternatively, lower the hourly cap for that session. This is a cheap gain-scheduling guard.
- **UNKNOWN handling:** XM20 holds for 30 s of bad signal and returns to default after 5 min. Bad-signal runs that cluster right after actions would suggest the user touching or adjusting the headband, or a movement response to the change. S10 should include signal quality for this reason.

### Gaps
- I found no paper that formally analyses hysteresis or dwell or minimum inter-adaptation intervals for EEG-driven adaptation (e.g. a describing-function or limit-cycle analysis). The parameters in published systems are empirical.
- Effects of *monitor* white-point shifts (as opposed to room lighting) and of brown-vs-pink background noise on forehead EEG spectral features: no direct primary evidence found. See `environment_interventions.md` for intervention efficacy.

---

## Q5. Evaluation: adaptive vs non-adaptive vs yoked/sham, crossover designs, outcome measures, minimum sessions, and an n-of-1 protocol for one user

### Takeaway
The strongest designs compare the closed loop with a **yoked** control (someone else's, or a previous session's, adaptation schedule; Prinzel 2003, Bailey 2003, deBettencourt 2015) and/or a **count-matched random** control (Szafir & Mutlu 2012; AttentivU 2019). A purely static control is not enough. CRED-nf lists sham feedback, feedback from an unrelated signal, or an **inverted contingency** as acceptable placebo controls, and calls for blinding where possible. A single user can run this as a randomised, concealed, multi-condition n-of-1 trial with event-level and session-level analyses. Single-case standards suggest at least 5 data points per condition and at least 3 demonstrations of effect.

### Cited Findings
- Control conditions used in the core literature:
  - yoked plus random-switching (Prinzel 2003) — [DOI](https://doi.org/10.1518/hfes.45.4.601.27092)
  - yoked schedule from a paired adaptive participant (Bailey 2003) — [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm)
  - yoked from a matched participant's brain (deBettencourt 2015) — [PMC4503600](https://pmc.ncbi.nlm.nih.gov/articles/PMC4503600)
  - random cues matched in count (Szafir & Mutlu) — [CHI'12](https://pages.cs.wisc.edu/~bilge/pubs/2012/CHI12-Szafir.pdf)
  - random vibration with a refractory period, plus no feedback (AttentivU) — [PMC6929136](https://pmc.ncbi.nlm.nih.gov/articles/PMC6929136)
  - loop variants (conservative/moderate/liberal) plus a manual condition, with the authors recommending random or yoked controls next time (Ewing 2016) — [PMC4870503](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503)
- Positive-feedback (reversed) conditions served as the contrast in Pope/Freeman. Tracking was better under negative feedback. — [Scerbo chapter](https://home.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/aachpt05-12-15.htm); [Freeman 2000](https://link.springer.com/article/10.1023/A:1009566809021)
- Outcome measures used:
  - tracking RMSE and NASA-TLX (NASA TM-2001-211016) — [NTRS](https://ntrs.nasa.gov/citations/20010060403)
  - P300 (Prinzel 2003) — [DOI](https://doi.org/10.1518/hfes.45.4.601.27092)
  - situation awareness probes (Bailey) — [SWOV](https://swov.nl/nl/publicatie/comparison-brain-based-adaptive-system-and-manual-adaptable-system-invoking-automation)
  - A' sensitivity and false alarms (deBettencourt) — [PMC4503600](https://pmc.ncbi.nlm.nih.gov/articles/PMC4503600)
  - comprehension quizzes and EEG engagement (AttentivU) — [PMC6929136](https://pmc.ncbi.nlm.nih.gov/articles/PMC6929136)
  - recall (Szafir) — [CHI'12](https://pages.cs.wisc.edu/~bilge/pubs/2012/CHI12-Szafir.pdf)
  - weighted reaction time and NASA-TLX (Aricò) — [PMC5080530](https://pmc.ncbi.nlm.nih.gov/articles/PMC5080530)
  - NASA-TLX and DSSQ motivation in validation (Ewing Study 1), then loop-behaviour counts (number and type of adaptations), mood (energetic arousal, tense arousal, hedonic tone) and immersion (IEQ) in evaluation (Ewing Study 2) — [PMC4870503](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503)
- Sample sizes and exposure in this literature are small: N=10 with 5 min games (Ewing), N=12 (Aricò), N=30 between-subjects (Szafir), N=36 within-subjects (AttentivU), 16 per group (deBettencourt). Ewing et al. say 5 min exposures may be too short. Fairclough & Gilleade flag novelty effects and recommend longitudinal testing. — [PMC4870503](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503); [Fairclough & Gilleade](https://physiologicalcomputing.org/wp-content/uploads/2015/03/biocybernetic-loop_v5.pdf)
- CRED-nf checklist (Ros et al. 2020, *Brain* 143:1674–1685):
  - "Employ control group(s) or control condition(s)" is essential. Within-subject control *conditions* are allowed. Placebo-type controls include sham feedback, feedback from a largely unrelated signal, or **inverting the feedback contingency**.
  - Use double-blinding where the design allows, report who was blinded, and (encouraged) check whether blinding held.
  - Report adverse effects in both arms.
  - Several studies found comparable benefits from real and sham neurofeedback, which motivates these controls.
  — [CRED-nf PDF (eScholarship)](https://escholarship.org/content/qt3d8958jd/qt3d8958jd.pdf)
- N-of-1 trial methodology:
  - Interventions suited to n-of-1 have rapid onset and washout (few carryover effects). — [AHRQ N-of-1 User's Guide, Kravitz & Duan 2014](https://www.aafp.org/content/dam/AAFP/documents/patient_care/nrn/design-implementation-n1-trials.pdf)
  - CENT 2015 defines *blocks* (repeated sets of periods, order optionally randomised) and *washout* periods. — [CENT 2015, BMJ](https://www.bmj.com/content/350/bmj.h1793)
- Single-case design standards:
  - Highest standard: at least 3 attempts to demonstrate the effect, and at least 5 data points per phase (3 for "with reservations"). — [PMC4167892 table](https://pmc.ncbi.nlm.nih.gov/articles/PMC4167892/table/Tab2)
  - The 5-point rule is debated. — [CEC-DR position statement](https://cecdr.org/sites/default/files/2021-01/_DR_Position_Statement_5_data_points_WWC_SCD_final.pdf); [Smith 2012 review, PMC3652808](https://pmc.ncbi.nlm.nih.gov/articles/PMC3652808)
  - Alternating-treatments designs: at least 5 data points per condition is recommended. — [Univ. Barcelona ATD paper](https://diposit.ub.edu/dspace/bitstream/2445/184223/1/711502.pdf)
- Adaptive (system-initiated) aiding beat user-initiated (adaptable) aiding on workload and situation awareness in Bailey 2006, while Ewing's manual condition trended most immersive. Neither result is decisive about including a manual arm. — [SWOV](https://swov.nl/nl/publicatie/comparison-brain-based-adaptive-system-and-manual-adaptable-system-invoking-automation); [PMC4870503](https://pmc.ncbi.nlm.nih.gov/articles/PMC4870503)

### Inferences
- **Circularity:** AttentivU's main EEG-engagement result uses the same index that drove the feedback, and its random condition shows that any vibration moves that index. For XM20, "% time FOCUSED" is a *loop-internal* measure. It is useful for loop diagnostics but weak as proof of benefit. Primary outcomes should be independent of the EEG pipeline.
- **S14 (outcome logging without self-report):** log per-minute, privacy-light behavioural proxies of time on task:
  - keyboard/mouse activity counts (no content);
  - foreground-application switches per minute;
  - fraction of minutes with the "work" app category in front (user-defined list);
  - session length before Pause/Quit.
  These play the role that RMSE, RT and quizzes played in the studies. NASA-TLX is out given the user's no-prompt decision, so the end-of-session Quit time and any voluntary note can serve as optional secondary data.
- **S15 (concealed, randomised condition per session):** at session start, the app draws a condition and does not show it until the session ends. Store it in SQLite as `condition`, plus a hash shown only afterwards. Conditions:
  - **A, adaptive:** current behaviour.
  - **Y, yoked-replay:** replays the action timeline (offsets from session start) of a randomly chosen earlier A session, and still logs shadow decisions.
  - **S, static:** no changes, shadow decisions logged.
  - **R, reversed contingency** (optional, for loop identification): warm on FOCUSED.
  Y is the CRED-nf "sham" and Prinzel/Bailey "yoked" analogue for one person. R is the CRED-nf "inverted contingency". Blinding is single (the user), consistent with CRED-nf's "double-blind where possible". Y must draw from sessions of similar length.
- **S16 (n-of-1 schedule):** use blocks of A/Y/S in randomised order (the CENT block concept), one condition per session, sessions of fixed length (e.g. 60–90 min) at a similar time of day doing similar work. Exclude the first 10 min as EMA warm-up and run-in, which also serves as washout; the app starts from default every session. Target at least 5, preferably 8–10, sessions per condition: about 24–30 sessions for A/Y/S, more if R is added. Collect two weeks of familiarisation sessions first and discard them as novelty (Fairclough & Gilleade).
- **S17 (two analysis levels):**
  - (a) *Session level:* compare primary outcomes A vs Y vs S with a randomisation (permutation) test that respects the block structure.
  - (b) *Event level:* compare the smoothed probability and behavioural proxies over 0–15 min after **real** actions (A) vs **replayed** actions (Y) vs **shadow** actions (S). Use difference-in-differences against the pre-event 5 min. A minus S isolates the effect of the change at the right moment. A minus Y isolates whether *timing* matters (the contingency). Y minus S isolates the non-specific effect of any change, the AttentivU random-vs-none effect.
  Also report the loop-behaviour metrics Fairclough & Gilleade recommend:
  - actions per hour;
  - share of the session in each state, including UNKNOWN;
  - blocked-action reasons (S11);
  - relapses after revert (S12);
  - Pause presses within 2 min of an action (S7).
- **Event-count reality check:** at most 3 actions per hour, and probably 0–2 in practice. A 60–90 min A-session might give 1–3 events, so 8–10 A-sessions give about 10–30 events. That is probably enough to see a large event-locked effect but not a subtle one. This is another reason for S3's occasional fast "bench" sessions, and for logging shadow events in Y and S so each session contributes control events.
- **Pre-register for yourself:** write down the primary outcome, conditions, session count and analysis before starting, and keep them in the repo (CRED-nf: preregistration encouraged). That stops post-hoc tuning of thresholds on the same data that is then used to claim benefit. Tune on the first block, evaluate on the rest.

### Gaps
- I found no published n-of-1 or single-case evaluation of an EEG-driven *ambient* adaptive system, so the protocol above is assembled from n-of-1 methodology plus the neuroadaptive control-condition literature.
- The single-case "≥5 points per phase / ≥3 demonstrations" standard comes from educational and behavioural SCED guidance and is debated. No neuroadaptive-specific minimum session count was found.
- I did not access the full AHRQ guide chapters on block length or washout, or the CRED-nf item numbering beyond the control and blinding items quoted.
