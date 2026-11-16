# Behavioural (prompt-free) labels for focused vs unfocused moments: computations, validation, criticisms

Scope and conventions. These notes extend, and in three places correct, Q1 of `documentation/research_notes/Forehead EEG focus literature/models_labels_drift.md`. They do not re-derive what is there (Fortenbaugh 2018 VTC recipe, Zhang 2021 single dry forehead electrode result, O'Connell 2009, SART basics). Marks used: **[full text]** = I read the methods/results this session; **[abstract]** = abstract or search-summary level only; **[secondary]** = taken from a paper citing the original; **[memory]** items appear only under Gaps. N and validation scheme are given wherever the source gave them. Date of research: 2026-11-16.

Three corrections to the earlier notes, established this session:
1. The "roughly 4-minute periods" in Fortenbaugh 2018 is **not** an episode duration. It is simply half of an 8-min run after a median split (and "2 min each" in the 4-min web version). No source reports how long contiguous in-zone or out-of-zone episodes last.
2. The deBettencourt 2019 trigger rule is now confirmed from full text (three-trial trailing mean vs cumulative mean plus or minus 1 SD; details in Q3).
3. The smoothing kernel is described inconsistently across papers from the same lab (9 trials FWHM; 8 s FWHM; 9 s FWHM), all with a 20-trial window. These are near-equivalent (about 7 to 9 s), but they are not one fixed constant.

---

## Q1. gradCPT original: task parameters, RT assignment, VTC, why a median split, what "in the zone" predicts, reliability, run length, variants, and how much out-of-zone time is real lapsing

### Takeaway
The gradCPT recipe is fully specified and has been run in 4-min, 8-min and 9-min forms, with scenes, faces, 800 ms and 1300 ms trials; a 4-min web run (299 trials) already gives split-half reliability of .90 for RT variability and .78 for d′ (N = 10,430). The median split is a convention inherited from the first paper, not an empirically optimised threshold: it forces exactly half of every run to be "out of the zone" regardless of how the person actually performed, and no paper quantifies what fraction of that half is true lapsing.

### Cited Findings

**Task parameters (all versions found)**
- Web version, Fortenbaugh et al. 2015 (*Psychol Sci* 26:1497), N = 10,430 (ages 10 to 70) **[full text]**: 20 round greyscale photographs (10 city, 10 mountain, 200-pixel diameter); each scene morphs into the next over **800 ms by linear pixel-by-pixel interpolation**; 90% city (press) / 10% mountain (withhold); identical scenes never consecutive; **299 trials in 4 min (267 city, 32 mountain)**; the same trial sequence for every participant; three 30-s practice sessions; shortened from the original 8-min lab version to limit dropout — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Data-quality rules in the same study: computers whose average transition time was off by more than 10% (720 ms or less, or 880 ms or more) were excluded; participants with a **"tune-out" (30 s or more with no response)** were excluded (150 of 10,580, 1.4%) — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Lab fMRI replication, Fortenbaugh et al. 2018, N = 140 **[full text]**: 8-min runs, about 600 trials, VTC computed from more than 500 correct city responses per run — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- Face version, Esterman, Rosenberg & Noonan 2014 (*J Neurosci* 34:1724), 16 recruited / 14 analysed **[full text]**: 11 faces (10 male = press, 1 female = withhold, about 9 to 10% targets); **800 ms morph + 200 ms hold at full coherence = 1 trial per second**; three runs of 8.67 min; task-irrelevant background scenes — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)
- Slow version with thought probes, Kucyi et al. 2016 (*PNAS* 113:13899), N = 28 **[full text]**: city/mountain scenes, about **1,300 ms per transition**, about 10% mountains, four runs of about 9 min, blocks of 44/52/60 s each ending in a probe (36 probes total) — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- Original lab sample size as later reported: 16 participants (ages 18 to 24) in the fMRI experiment; 17 age-matched lab participants were used as the comparison set for the web version **[secondary]** — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)

**How RT is assigned to gradually changing images**
- RT is measured **from the start of each image transition**, so RT = 800 ms means the press came when the current image was 100% coherent; shorter RTs mean the image was still fading in; longer RTs mean it was already fading into the next one — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf); [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/)
- Iterative assignment algorithm as written out in Esterman 2014 **[full text]**: (1) presses falling **after 70% coherence of the current image and before the next image reaches 40% coherence** are assigned to the current trial as unambiguous; (2) remaining ambiguous presses (**fewer than 5% of trials**) go to an adjacent trial if one of the two has no response; (3) if both are empty, to the closest trial, except that if that trial is a no-go target the participant gets the benefit of the doubt (counted as a correct withhold); (4) if several presses could belong to one trial, the fastest is kept. Slight variations of the algorithm gave highly similar results — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)
- The web version states the limit differently: a press up to **1,360 ms** after transition onset is assigned to the current trial before it is handed to the next trial (details in that paper's supplement, not read) — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)

**VTC computation (variants beyond the Fortenbaugh 2018 recipe already in the earlier notes)**
- Fortenbaugh 2015: correct-response RTs to absolute z-scores; correct omissions and error trials linearly interpolated from the two neighbouring trials; smoothed with a **Gaussian kernel, 20-trial window, 8-s FWHM**; median split. The paper states explicitly that out-of-zone epochs contain "the most deviant reaction times, including both the fastest and the slowest responses" — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Esterman 2014 uses a **drift-controlled** variant: each trial's value is the absolute deviation of its RT from the mean RT **of the run quartile it falls in** (so slow drift across the run does not count as variability); kernel over the surrounding 20 trials, **9 s FWHM** (1 trial per second); median split per participant — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)
- Kucyi 2016 z-scores each RT against the mean and SD **across all four runs** (not within run), takes the absolute value, and averages over the pre-probe window; RT coefficient of variation gave similar results (within-subject r between the two measures across blocks = 0.85 ± 0.09) — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)

**Why a median split**
- Fortenbaugh 2018 says alternatives exist (splitting relative to group-mean variability, or using contiguous blocks of trials) and that the trial-by-trial within-person median split was kept **to follow the earlier method**; no result favouring it over alternatives is reported — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- The consequence stated in the papers: an 8-min run yields "4-minute periods" of each state, and the 4-min web run limits each state "to 2 min each" — i.e. the split fixes the proportion at 50/50 — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436); [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)

**What in-the-zone predicts**
- Errors, face version (N = 14): out-of-zone commission errors **33.2% vs 23.5%** in-zone; omission errors **8.1% vs 4.2%**; correct-trial RT 852 vs 846 ms (no difference) — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)
- Errors, scene version (N = 140): commission t(139) = 12.01, omission t(139) = 9.14 (both p < .0001), mean RT t(139) = 1.10, p = .27. **19 of 140 participants made no commission error at all while in the zone** — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- Response criterion shifts by about −0.095 between zone states at all ages (N = 10,430) — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Brain networks: higher VTC (out of zone) goes with more activity in task-positive / dorsal attention regions; more stable responding (in zone) with more default mode network (DMN) activity (Esterman 2014). Kucyi 2016 adds salience network (P = .0004) and dorsal attention (P = .01) rising with RT variance, sensorimotor (P = .24) and frontoparietal (P = .73) not; DMN is high both with stable behaviour and, independently and additively, with more self-reported mind-wandering — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583); [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- The lab's own 2019 review summarises in-zone as "low variability, high accuracy, and small error-related adjustments", notes the state may be "more effortless, potentially related to the idea of flow", and that out-of-zone periods show higher activation of attention regions, read as inefficient processing — [Esterman & Rothlein 2019](https://www.bu.edu/ballab/pubs/Esterman2019.pdf)

**Reliability**
- Spearman-Brown split-half (minutes 1+3 vs 2+4) in the 4-min web run, N = 10,430: **mean RT .94, RT variability (CV) .90, d′ .78, criterion .80** — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Ex-Gaussian parameters in a 4-min web run, N = 21,406 (Yamashita et al. 2021 *Sci Rep* 11:14883): split-half **mu .78, sigma .76, tau .50** (tau "far lower") — [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/)
- Web vs lab: no difference in d′, criterion, commission or omission rates (all p ≥ .29) between 6,290 web participants aged 18 to 34 and the first 4 min of 17 lab participants; web RTs were 81 ms slower (hardware timing) — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Fortenbaugh 2018 and Esterman 2014 report **no** reliability figure for the VTC time course or for zone labels — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436); [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)

**Two factors: ability vs strategy**
- Exploratory factor analysis (N = 10,430): RT variability and d′ load on one factor ("ability"); mean RT and criterion on a second ("strategy"); together 85.21% of variance. Mean RT slows by 2.7 ms per year from age 15 to 58 as a strategic shift, while variability stays flat from 16 to 44 — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)

### Inferences
- For a letter or digit version: the published RT rule transfers directly. With an 800 ms morph, "unambiguous" presses are those from 560 ms after onset of letter n (70% coherent) to 1,120 ms (letter n+1 at 40%); the web version's 1,360 ms cut-off is the looser alternative. Implement the four-step assignment exactly as in Esterman 2014; expect under 5% of presses to need steps 2 to 4.
- A 1 trial per second version (800 ms morph + 200 ms hold) has been published and lines up neatly with 1-s EEG feature rows.
- The Esterman 2014 quartile-detrended deviation is the better default for EEG labelling than a whole-run z-score: it stops the slow time-on-task drift (which also drifts EEG band power) from being labelled as "unfocused".
- Because 19 of 140 people had zero in-zone commission errors while out-of-zone error rates were only about 1.4 to 1.9 times higher on average, the VTC label is a *probabilistic risk state*, not a detector of individual lapses. Out-of-zone time is mostly correct responding with irregular timing.
- A tune-out rule (no response for 30 s) is worth copying as an automatic "invalid segment" flag.
- Reliability of .90 for CV in 4 min is reliability of a *person-level summary*, not of the moment-by-moment label; the two should not be confused.

### Gaps
- Full text of Esterman et al. 2013 (*Cereb Cortex* 23:2712) and Rosenberg et al. 2013 (*Atten Percept Psychophys* 75:426) could not be opened (publisher log-in walls; one PDF mirror returned empty). Their parameters are reported here through the lab's later papers. Exact scene counts, the pre-error RT analysis, and any vigilance-decrement figures in the 2013 papers remain unverified.
- No test-retest (different-day) reliability of the gradCPT VTC or zone labels was found. A targeted search returned nothing gradCPT-specific.
- **No source quantifies the fraction of out-of-zone time that is real lapsing versus measurement noise.** By construction it is 50% of trials whatever the person did.
- No published gradual-onset version using letters or digits was found. (Digits and shapes are used with abrupt onsets in the SART and in the real-time-triggering tasks.)
- Rosenberg et al. 2016 (*Nat Neurosci*, connectome-based prediction of gradCPT d′) was not fetched; relevant only in that it uses d′, not the VTC, as the individual-differences target **[memory]**.

---

## Q2. Alternatives to the median split: tertiles / extreme groups, continuous VTC, personal-baseline thresholds, combining variability with errors

### Takeaway
Three alternatives are actually in use: the continuous VTC as a regression target, an extreme-group rule relative to a running personal baseline (mean of last 3 RTs beyond ±1 SD of the cumulative mean), and drift-corrected deviations; none has been compared head-to-head with the median split for label cleanliness. The most important difference is conceptual: the VTC treats very fast and very slow responding alike as "out of the zone", whereas the triggering literature treats fast as lapsing and slow as attentive, and the error data support the directional reading for commission errors.

### Cited Findings
- **Continuous VTC**: used as an amplitude-modulated (parametric) fMRI regressor in Esterman 2014 and in whole-brain Spearman correlations in Fortenbaugh 2018 (N = 140), i.e. the lab itself treats the split as optional — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583); [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- **Window-averaged continuous variability against graded self-report**: Kucyi 2016 averaged |z| RT over the 30 s (about 23 trials), 20 s (15 trials) or 10 s (8 trials) before a 0-to-100 off-task rating; within-subject correlations were positive at all three lengths (20 s: mean r = 0.14 ± 0.24, P = .004; 10 s: mean r = 0.12 ± 0.23, P = .007; 30 s with CoV: mean r = 0.18 ± 0.23, P = .001) — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- **Extreme-group rule relative to a personal running baseline** (deBettencourt et al. 2019, see Q3 for the full rule): only moments where the 3-trial mean RT is more than 1 SD from the cumulative mean are labelled; everything in between is unlabelled — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- **Direction matters for commission errors**: the three RTs before an error on a rare trial were faster than before a correct rare trial by 54 ms (309 vs 363 ms, d = 1.68, n = 26) and 74 ms (304 vs 378 ms, d = 2.02, n = 24) — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425). Replicated online with a much smaller effect: 17.4 ms, d = 0.34, t(149) = 8.15 — [Zhang & Rosenberg manuscript](https://par.nsf.gov/servlets/purl/10508030)
- **Between-person decomposition** (Yamashita 2021, N = 21,406): ex-Gaussian sigma correlates with both omission (Spearman 0.56) and commission errors (0.39); tau with omissions (0.55) far more than commissions (0.17); mu positively with omissions (0.43) and **negatively** with commissions (−0.23) — fast responders make more commission errors, slow ones more omissions. Only sigma differed between the optimal and suboptimal fMRI brain states (g = 0.31, n = 13; g = 0.45, n = 25); mu and tau did not. Authors' conclusion: "suboptimal" is different from "slow" — [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/)
- **Opposite modelling result in the SART**: in a two-state hidden Markov model of SART RTs (N = 47), a model in which the mind-wandering state differs in the exponential tail (tau) beat one in which it differs in Gaussian variance (mean DIC difference −90.2, p < .001) — [Bastian & Sackur 2013](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00573/full)
- **Group-relative or block-wise splits** are named as possibilities but not tested — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- **Errors alone are too sparse**: 19 of 140 participants had no in-zone commission errors in an 8-min run, which is why the authors could not split pre-lapse analyses by zone — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- In the SART, omissions related to same-task mind-wandering reports more strongly (r = .26) than RT standard deviation (.11) or tau (.17) (N up to 346) — [PMC10805875](https://pmc.ncbi.nlm.nih.gov/articles/PMC10805875/)

### Inferences
- Candidate labelling schemes for a within-task calibration, in increasing strictness:
  1. Median split of the smoothed VTC (most labels, noisiest; 50/50 by construction).
  2. **Tertile or ±1 SD extreme groups** of the smoothed VTC, discarding the middle. This is the direct analogue of deBettencourt's rule and removes the trials closest to the threshold, where the label is essentially a coin flip. Cost: about one third of the data for tertiles; with ±1 SD on a 3-trial mean, roughly 15 to 20% of moments on each side if RTs were normal and independent (my estimate, not from a source).
  3. Continuous target: train a regressor on smoothed VTC (or its rank) and threshold later. Avoids committing to a cut-point; matches how the fMRI studies used it.
  4. Error-anchored: label the 10 to 20 s before commission errors and omissions as "unfocused", and long error-free stable stretches as "focused". Cleanest meaning, fewest examples.
- A combined rule is defensible from the data above: "unfocused" = high smoothed variability **or** within N seconds before an error or omission; "focused" = low variability **and** no error nearby. Omissions should be included, since they carry more of the mind-wandering signal than variability does in the SART.
- Keep signed information as a separate label channel: (a) fast-and-erratic (short 3-trial mean RT, precedes commission errors) versus (b) slow-with-omissions (long RTs, misses). The VTC folds them together; the EEG signatures are unlikely to be the same (see Q4).
- Use a personal baseline that excludes slow drift (run-quartile mean as in Esterman 2014, or a cumulative mean as in deBettencourt 2019). A whole-session z-score will label the end of the session "unfocused" purely through time-on-task drift.

### Gaps
- No study was found that compares median split, tertile split, extreme groups and continuous targets on any external criterion (errors on held-out trials, probe reports, or EEG decodability). Which gives "cleaner" labels is therefore unproven; the ranking above is reasoning, not evidence.
- No tertile-split gradCPT paper was located this session.
- The gradCPT's own pre-error RT analysis (Esterman 2013) was not read, so whether gradual-onset pre-error speeding matches the abrupt-onset figures above is unverified.

---

## Q3. Other behavioural lapse measures and their formulas

### Takeaway
There is a small toolbox of formulas, each tied to a task rhythm: 3-trial trailing mean RT against a cumulative mean ± 1 SD (real-time triggering, about 0.8 s trials), variance or CV over the last 5 to 8 responses (metronome task and SART, 1.3 to 2 s trials), RT ≥ 500 ms (PVT, one stimulus every 2 to 10 s), and distribution-shape summaries (ex-Gaussian tau, slowest 20%) that need a whole block. Only the first three give a moment-by-moment label.

### Cited Findings

**Real-time triggering (deBettencourt, Keene, Awh & Vogel 2019, *Nat Hum Behav* 3:808) [full text]**
- Task: six coloured shapes per display, all circles (90%, press one key) or all squares (10%, press another key), **800 ms per display with no gap** (one experiment used 500 ms + 300 ms blank); 800 trials per block, four blocks (six in one experiment); working-memory probes on 5% of trials — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- Rule: on trial i compute the **cumulative mean (mu) and SD (sigma) of RTs over all trials so far**, and the **mean RT of the three most recent trials**. Fire a "fast" (lapse) probe when the 3-trial mean < mu − sigma; fire a "slow" (attentive) probe when it is > mu + sigma. **First 80 trials of each block only establish mu and sigma** (four RT-independent probes placed there). Probes at least three trials apart. In Exp. 2b the trigger acts on trial i+1, all three trailing trials must be frequent and correct, and up to 36 probes per block (18 fast, 18 slow) are inserted — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- Source inconsistency: the Methods text for Exp. 2a writes the fast threshold as mu + sigma, while Results and Fig. 3 use mu − sigma (a typo in Methods) — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- Effect: items held in working memory at fast vs slow triggers 2.12 vs 2.23 (n = 26, d = 0.49, one-tailed P = .007) and 2.10 vs 2.26 (n = 23, d = 0.71, P < .001). No effect on colour-memory precision (BF for null 7.78). Across people, rare-trial accuracy vs working-memory performance Spearman r = 0.56 (n = 50); RT variability vs working memory r = −0.51 — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- Web replication of the same rule (Zhang & Rosenberg, three experiments, N = 450 total, 150 each): running mean and SD of correct frequent-trial RTs; mean of the three preceding frequent trials; > 1 SD above = attentive, > 1 SD below = inattentive; nothing triggered in the first 80 trials. Five added constraints: no trigger within three trials after an omission, after a rare trial, or after another trigger; no fourth consecutive trigger of the same state; counts of the two states kept within three of each other. Mean sensitivity A′ = 0.89; 2.96% of frequent trials missed. Learning differed between states only when all three experiments were pooled. The authors report an implementation bug in which non-responses were averaged into the trailing mean as zeros — [Zhang & Rosenberg manuscript](https://par.nsf.gov/servlets/purl/10508030)
- Pupil-size-based triggering was later tried as a second trigger signal by the same group (Keene et al., *Atten Percept Psychophys* 2022) **[abstract]** — [bioRxiv](https://www.biorxiv.org/content/10.1101/2021.01.18.426969v1.full)

**Metronome Response Task (MRT)**
- Task as run online by Seli, Carriere, Levene & Smilek 2013 (*Front Psychol* 4:430), N = 101 **[full text]**: press the space bar in time with a tone; 1,300 ms tone interval (stated for the practice trials); 600 trials, about 15 min; 5 to 25 thought probes at least 8 trials apart — [Frontiers](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00430/full)
- Formula: rhythmic response time RRT = key-press time − tone onset. **Variability = variance of RRT over a moving window of the current and four preceding trials**, natural-log transformed (skew); first five trials and five trials after each probe dropped — [Frontiers](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00430/full)
- Original report (Seli, Cheyne & Smilek 2013, *JEP:HPP* 39:1): variability over the 5 trials before probe-caught mind-wandering exceeded that before on-task reports, in two samples **[abstract]** — [Duke record](https://scholars.duke.edu/publication/1330891)
- Preregistered multisite replication (Anderson, Petranker, Lin & Farb 2021, *Atten Percept Psychophys* 83:315), N = 300: the primary variability-predicts-mind-wandering finding replicated; previously reported mediator (motivation) and moderator (confidence) did not **[abstract]** — [Springer](https://link.springer.com/10.3758/s13414-020-02131-x)

**SART variants and formulas**
- Seli, Jonker, Cheyne & Smilek 2013 (*Front Psychol* 4:265), N = 108 **[full text]**: 630 trials, 70 no-go (11%, digit 3); digit 250 ms then mask 900 ms (1,150 ms per trial); five font sizes — [PMC3651996](https://pmc.ncbi.nlm.nih.gov/articles/PMC3651996)
- Bastian & Sackur 2013, N = 106 over three experiments **[full text]**: digit shown 500 ms every 2,000 ms; no-go under 12%. **RT coefficient of variation (SD/mean) over the eight trials before each probe**; a continuous index from running eight-trial windows, LOESS-smoothed (kernel about 1 min 30 s) — [Frontiers](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00573/full)
- "Anticipations" (very fast go responses) are listed as a standard SART inattention index — [PMC3651996](https://pmc.ncbi.nlm.nih.gov/articles/PMC3651996)

**Psychomotor Vigilance Task (Basner & Dinges 2011, *Sleep* 34:581), N = 74 [full text]**
- 10 min; inter-stimulus interval 2 to 10 s (from last response); **lapse = RT ≥ 500 ms** (timeout at 30 s counts as a lapse); **false start = response with no stimulus or RT < 100 ms** — [PMC3079937](https://pmc.ncbi.nlm.nih.gov/articles/PMC3079937)
- Ten metrics compared; recommended primaries are **mean 1/RT (response speed = mean of 1000/RT)** and **number of lapses**; mean and median RT are advised against. Effect sizes for total sleep deprivation (N = 31): lapses + false starts 1.94, mean 1/RT 1.93, lapses 1.86, slowest-10% 1/RT 1.86, mean RT 0.64, median RT 0.38 — [PMC3079937](https://pmc.ncbi.nlm.nih.gov/articles/PMC3079937)
- Brief version (PVT-B): 3 min, inter-stimulus interval 1 to 4 s, lapse threshold lowered to **355 ms** **[abstract]** — [PMC3197786](https://pmc.ncbi.nlm.nih.gov/articles/PMC3197786)

**Distribution-shape and block-level summaries**
- Coefficient of variation = SD of correct RTs / mean RT — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Ex-Gaussian (mu, sigma, tau) fitted by maximum likelihood to correct go RTs; tau (the slow tail) has the lowest reliability of the three (.50 in 4 min) — [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/)
- Slowest-quintile measure: mean RT of the slowest 20% of PVT trials ("Bin 5"), used as the a-priori lapse indicator in the Unsworth et al. 2021 latent-variable study (N = 358), alongside SART RT SD, SART tau, SART omissions, choice-RT tau and tracking variability. Other candidates (median absolute deviation, RMSSD of successive differences, CoV) were screened and many were redundant (r ≥ .70) — [PMC10805875](https://pmc.ncbi.nlm.nih.gov/articles/PMC10805875/)
- Post-error slowing rises by 3.5 ms per year of age after about 15 (N = 10,430) and loads on the strategy factor, i.e. it indexes error monitoring rather than lapsing — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)

### Inferences
- For a roughly 1 Hz letter stream, the two usable moment-by-moment formulas are the smoothed |z| VTC (about 9-trial FWHM) and the 3-trial-mean ± 1 SD trigger. They work on different time scales (about 8 s vs about 2.4 s) and can be computed side by side from the same key-press log.
- PVT-style lapses (≥ 500 ms to a sparse stimulus) target drowsiness and need a slow, sparse task; they give few events per minute and a low-motor "focused" baseline, so they are a poor fit for training a classifier on balanced within-task examples, but a useful add-on for the drowsy class.
- The MRT has a property the go/no-go tasks lack: the same motor act on every trial at a fixed pace, with no rare-target inhibition. Variability is then the only behavioural signal, and response rate is identical in both classes by design (relevant to Q6).
- The zeros-for-non-responses bug in a published implementation is a concrete pitfall: skip or interpolate missing trials before computing any trailing mean.
- A warm-up of about 80 trials (about 64 s at 800 ms) before any labelling is the published norm for the cumulative-baseline rule.

### Gaps
- Robertson et al. 1997 ("Oops!", *Neuropsychologia* 35:747) was not opened. From memory only: 225 digits, 25 targets (digit 3), 250 ms digit + 900 ms mask, about 4.3 min; commission errors as the main score; RT speeding in the trials before errors **[memory, unverified]**.
- The exact ex-Gaussian density and the Vincentile (quintile-binning) procedure were not sourced this session; the definitions above are descriptive.
- The 100 ms false-start threshold is confirmed for the standard PVT but only at abstract level for the PVT-B.
- Publication details of Zhang & Rosenberg (believed *Atten Percept Psychophys*, 2024) were not verified; the cited text is the accepted manuscript on the NSF repository.
- A May 2025 Vision Sciences Society poster ("Catching the wandering mind with real-time triggers") reportedly tests whether RT triggers predict self-reported mind-wandering and notes self-reports may be biased; the abstract page returned an error, so nothing from it is used here.

---

## Q4. Validation against self-report; are fast-erratic and slow-drowsy lapses different kinds?

### Takeaway
RT variability agrees with thought-probe reports reliably but weakly: within a person, r is about 0.12 to 0.18 per probe window, and d is about 0.2 to 0.4 for "variability before off-task vs on-task reports"; at the latent between-person level the objective and subjective factors correlate about .3 to .4 and the authors of the largest reanalysis say they "cannot be used interchangeably". Fast-impulsive and slow-sluggish lapses do look like different states (different errors, different arousal direction, different scalp location of slow waves), which the symmetric VTC hides.

### Cited Findings

**Strength of agreement with probes**
- gradCPT, within person (Kucyi 2016, N = 28, 36 probes each, 0-to-100 rating): mean within-subject r between off-task rating and preceding RT variance 0.14 ± 0.24 (20 s) and 0.12 ± 0.23 (10 s); 0.18 ± 0.23 with CoV over 30 s. Off-task rating was **not** related to mean RT within person (P = .19). Between people: mean off-task rating vs RT variability r = 0.58 (P = .001), vs commission-error rate r = 0.37 (P = .049); RT variability vs commission errors r = 0.67 — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- MRT online (N = 101): log variance over the 5 pre-probe trials, mind-wandering 8.34 vs on-task 8.09, t(88) = 2.09, **d = 0.23**, p = .039; overall variability vs proportion of mind-wandering reports r = 0.26 — [Frontiers](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00430/full)
- SART (N = 106; 562 on-task and 384 probe-caught mind-wandering reports after trimming): RT CV over the 8 pre-probe trials **0.204 (SD 0.108) before mind-wandering vs 0.171 (SD 0.082) before on-task**, z = 4.20, p < .001. The HMM-inferred state differed only slightly between report types (median 1.44 vs 1.38 on a 1-to-2 scale, p < .05). No classification accuracy was reported — [Bastian & Sackur 2013](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00573/full)
- Latent-variable reanalysis (Welhaf & Kane, *Psychol Res* 88, 2024; Unsworth 2021 data, N = 358): objective "attention consistency" factor vs probe-reported mind-wandering factor **r = .32** (original study .44). Same-task bivariate correlations: PVT slowest 20% vs PVT mind-wandering rate **.38**; SART RT SD vs SART mind-wandering **.11**; SART tau **.17**; SART omissions **.26**. Objective measures reliable (> .85); probe-rate reliabilities .60 to .89. Authors: the two "are not redundant and cannot be used interchangeably"; objective measures are "not process-pure" — [PMC10805875](https://pmc.ncbi.nlm.nih.gov/articles/PMC10805875/)
- A companion experimental study by the same authors found that task-demand manipulations lowered both objective and subjective failure rates but did not change their covariation **[abstract]** — [NCAT record](https://profiles.ncat.edu/en/publications/a-combined-experimentalcorrelational-approach-to-the-construct-va/)
- Single dry forehead electrode, model trained on VTC labels then tested against probes in a lecture (already in earlier notes; repeated as the only transfer result): accuracy 0.74, F1 0.77, N = 24 — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/)

**Behaviour and self-report index partly separate things**
- DMN activity was best explained by mind-wandering and behavioural stability **additively** (interaction P = .15): the highest DMN signal came with intense mind-wandering *and* stable responding. So stable responding does not guarantee an on-task mind — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)

**Fast vs slow lapses**
- Fast: RTs speed up before commission errors (54 to 74 ms in the lab, 17 ms online); fast triggers go with fewer items in working memory — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425); [Zhang & Rosenberg manuscript](https://par.nsf.gov/servlets/purl/10508030)
- Slow: ex-Gaussian tau and mu relate to omissions, not commissions (N = 21,406) — [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/)
- Andrillon et al. 2021 (*Nat Commun* 12:3657), go/no-go tasks with probes distinguishing on-task, mind-wandering and mind-blanking, high-density EEG: sleep-like slow waves over **frontal** sites went with faster, impulsive responding, more false alarms and mind-wandering; over **posterior** sites with sluggish responding, more misses and mind-blanking **[abstract and authors' own summary]** — [HAL record](https://hal.sorbonne-universite.fr/hal-03275974v1); [authors' summary](https://communities.springernature.com/posts/attentional-lapses-are-linked-to-local-sleep-like-activity-in-the-awake-brain)
- Arousal runs in opposite directions for two off-task states: mind-wandering with smaller pre-trial pupil (low arousal), external distraction with larger pupil (high arousal), yet both show slower RTs and smaller phasic pupil responses (Unsworth & Robison 2016, 2018) **[secondary, via review]** — [Esterman & Rothlein 2019](https://www.bu.edu/ballab/pubs/Esterman2019.pdf)
- Fortenbaugh 2018 itself proposes "heterogeneous neural, and perhaps psychological causes of attentional lapses (e.g., motor, mind wandering, effort)" — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)

### Inferences
- Squaring the within-person correlations: RT variability in a 10 to 30 s window shares roughly 1.5 to 3% of variance with a graded self-report in the same window. At the level of single windows, a VTC label and "what the person would have said" agree only slightly better than chance; agreement emerges in aggregate.
- Practical reading for labels: a behavioural label should be described to the user as "steady vs unsteady performance", not as "mind on task vs mind elsewhere". Kucyi's additive result means a person can be mind-wandering while pressing steadily (the task is easy enough to automate), and such moments will be labelled "focused".
- Two unfocused sub-classes are worth logging separately from the key-press record at no extra cost: **fast-erratic** (3-trial mean RT below personal mean − 1 SD; commission errors) and **slow-drowsy** (RT above mean + 1 SD; omissions; no response for several trials). On a forehead electrode the second should resemble drowsiness (theta/alpha rise, slow eye movements) and the first should not; pooling them into one "unfocused" class probably blurs the decision boundary.
- Adding a few probes (for example one every 45 to 60 s, as in Kucyi's 44/52/60 s blocks) would allow a per-person check that the behavioural label tracks self-report at all, without making probes the label source.

### Gaps
- McVay & Kane (2009, 2012), Unsworth & Robison 2016 and Unsworth et al. 2021 were not opened; their figures appear here only through Welhaf & Kane and the Esterman & Rothlein review. The Kane et al. 2016 half of the Welhaf & Kane reanalysis was beyond the portion of the page retrieved.
- Cheyne et al. 2009 (three-state engagement model: occurrent, generic, response disengagement) was not fetched **[memory]**.
- Andrillon 2021 numbers (N, effect sizes, RT differences) were not retrievable (publisher log-in and bot wall); only direction of effects is reported.
- Effect size of the 2021 MRT replication was not retrieved.
- No study validating VTC zone labels against probes at the single-trial classification level (sensitivity/specificity) was found.

---

## Q5. Time course: duration of focused and unfocused periods, vigilance decrement, session length needed

### Takeaway
Published episode-length estimates are short (about 18 s on-task and 11 s mind-wandering from one SART hidden Markov model), the smoothing used for the VTC only passes fluctuations slower than roughly 7 to 9 s, and performance measurably declines within 8 minutes. Four minutes is the shortest run with demonstrated reliable summary scores; no study establishes the minimum for reliable moment-by-moment labels.

### Cited Findings
- **Episode durations (model-based, SART, N = 47)**: transition probabilities per 2-s step P(on-task → mind-wandering) = 0.11 and P(mind-wandering → on-task) = 0.18, giving expected on-task episodes of about **18.2 s** and mind-wandering episodes of about **11.1 s** — [Bastian & Sackur 2013](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00573/full)
- **Informative window before a self-report**: RT variability is related to probe ratings using 10, 20 or 30 s windows, with the correlation slightly larger for longer windows (0.12, 0.14, 0.18 with CoV) — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- **Vigilance decrement within 8 min (N = 140)**: d′ falls (slope −0.0898 ± 0.0237, t(139) = −7.43, p < .0001), CV rises (slope 0.0046 ± 0.0013, t(139) = 6.94, p < .0001), mean RT gets slightly *faster* (t(139) = −2.02, p = .046), criterion does not change (p = .42) — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- The lab's review states that VTC fluctuations "are largely independent of vigilance decrements" and illustrates a linear rise in variability over 10 min with fast fluctuations superimposed — [Esterman & Rothlein 2019](https://www.bu.edu/ballab/pubs/Esterman2019.pdf)
- **Motivation removes the decrement**: a looming reward eliminated the vigilance decrement and reduced lapses (Esterman et al. 2016) **[secondary]**; threat of shock reduced fluctuations **[secondary]** — [Esterman & Rothlein 2019](https://www.bu.edu/ballab/pubs/Esterman2019.pdf)
- **Shortest validated run**: 4 min / 299 trials gives split-half reliabilities of .78 to .94 for summary scores; the VTC was still computed but each state is then only 2 min — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- **PVT**: lapse-based metrics gain sensitivity as the test lengthens toward 10 min; under partial sleep restriction most metrics plateau after about the third minute — [PMC3079937](https://pmc.ncbi.nlm.nih.gov/articles/PMC3079937)
- **Warm-up**: 80 trials before any RT-based trigger is used — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- **Typing over hours**: inter-key interval rose 11.6 ms over two hours of continuous afternoon work and backspace use rose about 1.6 percentage points over two hours (N = 22 office workers, 6 weeks) — [PMC7537853](https://pmc.ncbi.nlm.nih.gov/articles/PMC7537853)
- Lengths used when training EEG models on VTC labels: 3 × 10 min (already in earlier notes) — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/)

### Inferences
- The "4-minute periods" phrase must not be used as a state duration (see corrections at top). With a 20-trial Gaussian window of about 9-trial FWHM, the VTC cannot show episodes shorter than several seconds, and the SART model suggests typical episodes of 10 to 20 s. A reasonable working assumption is that label runs last on the order of 10 to 30 s, giving perhaps 2 to 4 state changes per minute. This is my estimate from the kernel width and the Bastian & Sackur figures, not a reported statistic.
- Effective sample size for cross-validation should therefore be counted in contiguous label runs (tens per 8-min run), not seconds.
- A median split guarantees equal amounts of both labels in any session length. The real constraint is having enough *independent runs* of each state and enough errors to check the label: at 10% targets and 1 trial per second, 8 min gives about 48 targets; with typical commission rates of 25 to 35% that is roughly 12 to 17 errors, which is thin for a per-person validity check, and 4 min gives half that.
- Suggested design reading: two runs of 6 to 8 min (or three of 4 to 5 min) per calibration session, each with its own within-run baseline, is the smallest design that both matches a validated run length and yields more than about 25 errors. The decrement within 8 min means later minutes will be over-represented in the "unfocused" class unless a drift-corrected baseline is used (Q1).
- Because reward and threat flatten both decrement and fluctuations, a highly motivated or gamified calibration will yield fewer and weaker "unfocused" examples. A deliberately plain task is better for producing both states.

### Gaps
- No paper reports the empirical distribution of in-zone / out-of-zone run lengths, or how often the VTC crosses its median, in the gradCPT.
- The unit of the d′ and CV slopes in Fortenbaugh 2018 (per minute or per bin) was not captured.
- No learning-curve evidence was found for "minutes of task versus quality of moment-by-moment labels".
- The claim that VTC fluctuation is independent of the decrement rests on the review's citation of two of the lab's own studies, which were not read.

---

## Q6. Motor and speed confounds between in-zone and out-of-zone periods

### Takeaway
Mean RT is equal between the two states in every dataset checked, but the states are not motor-matched: out-of-zone has about twice the omissions (fewer presses), more false presses on targets, and by definition more irregular press timing. The net difference in press count is small (about 3% in one dataset by my arithmetic), yet timing irregularity itself is the label, so any muscle or movement trace locked to the key-press will differ in rhythm between classes.

### Cited Findings
- Mean RT does not differ between zone states: t(139) = 1.10, p = .27 (N = 140); 852 vs 846 ms (N = 14) — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436); [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)
- Within a person, neither RT variance (P = .42) nor off-task rating (P = .19) was related to mean RT (N = 28) — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- Omissions (no press on a go trial) are 8.1% out-of-zone vs 4.2% in-zone; commission errors (press on a no-go trial) 33.2% vs 23.5% — [PMC6827583](https://pmc.ncbi.nlm.nih.gov/articles/PMC6827583)
- Out-of-zone epochs contain "both the fastest and the slowest responses" — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- Sensorimotor-network fMRI activity was not related to RT variance (P = .24) — [PMC5137714](https://pmc.ncbi.nlm.nih.gov/articles/PMC5137714)
- Authors' own caveats: lapses and response preparation/inhibition are confounded in a go/no-go design, the meaning of ipsilateral motor signals is unclear, and a two-alternative forced-choice response format is suggested to separate them — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- In the triggering design the two labelled states differ in speed on purpose (3-trial mean RT below vs above the personal mean by more than 1 SD) — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- A two-key design exists: one key for the frequent category, another for the rare one, so every trial has a press — [PMC7304425](https://pmc.ncbi.nlm.nih.gov/articles/PMC7304425)
- On a single dry forehead electrode, eye-blink rate and frontalis muscle activity are acknowledged as signals that could index attention (already in earlier notes) — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/)

### Inferences
- Press-count arithmetic from the Esterman 2014 rates, assuming 90 go and 10 no-go trials per 100: in-zone 90 × (1 − 0.042) + 10 × 0.235 = 88.6 presses; out-of-zone 90 × (1 − 0.081) + 10 × 0.332 = 86.0 presses. Difference about 2.5 presses per 100 trials (about 3% fewer when out of zone). Small, but systematic.
- The larger confound is timing: an "unfocused" window contains presses at irregular phases relative to the stimulus, a "focused" window contains metronomic presses. Any press-locked artefact (hand/arm movement spreading to the forehead, blink-on-press habits, jaw tension) will have different spectral content in the two classes even with equal counts. This cannot be removed by design, only measured.
- Checks worth building in: (a) train the classifier on key-press-derived features alone (presses per window, inter-press SD) and confirm the EEG model beats it or is not explained by it; (b) compare EEG features in windows matched for press count; (c) exclude windows containing omissions and commission errors and see whether separation survives; (d) epoch EEG on stimulus onsets rather than responses.
- A two-key (press for every item) variant equalises press count across states and removes the withhold/inhibit asymmetry, at the cost of losing the prepotent-response trap that produces commission errors. The metronome task equalises press rate completely but has no errors to validate against.
- The triggering label (fast vs slow) is confounded with speed by construction and should not be the only label source on a muscle-sensitive electrode; the symmetric VTC is safer in this one respect.

### Gaps
- No study was found that measures EMG, movement or blink rate separately for in-zone and out-of-zone periods.
- Press counts per state are not reported directly anywhere; the 3% figure is derived, and uses rates from a 14-person face-version study.
- Whether blink rate differs between zone states is unknown (not searched in depth).

---

## Q7. Typing or other natural work behaviour as the lapse signal

### Takeaway
Keystroke timing carries a real but weak attention signal: typing slows and corrections rise over hours of work, and a keystroke-only classifier of task-unrelated thought reached kappa 0.36. Published work operates on windows of 15 s to 15 min and on fatigue or thought-probe labels, so typing is plausible as a slow, secondary lapse signal during real work rather than as a replacement for a calibration task.

### Cited Findings
- Field study (de Jong, Bonvanie, Jolij & Lorist 2020, *PLoS One*), 45 office workers recruited, **22 analysed**, 6 weeks **[full text]**: keylogger stored key times and marked only the backspace key (text not recorded). Each minute it computed the **mean inter-key interval and the percentage of backspaces over the preceding 15 min**; **inter-key intervals longer than 5 s were excluded**; only stretches of more than 45 successive values analysed — [PMC7537853](https://pmc.ncbi.nlm.nih.gov/articles/PMC7537853)
- Results: time-on-task effects on inter-key interval F(2, 94707) = 17.75 and on backspace use F(2, 91637) = 284.28 (both p < .001). Inter-key interval **+11.6 ms over two hours** in the afternoon (stable in the morning); backspace use **about +1.6 percentage points over two hours**. Typical values 291 to 301 ms and 7.8 to 8.6% backspaces. In the afternoon speed and accuracy declined together (r = 0.622) — [PMC7537853](https://pmc.ncbi.nlm.nih.gov/articles/PMC7537853)
- The same group's earlier lab work tied declining typing speed and accuracy during a 2-hour typing task to a shrinking P3 potential **[secondary]** — [PMC7537853](https://pmc.ncbi.nlm.nih.gov/articles/PMC7537853)
- Stated limits: uncorrected errors invisible; more backspacing may mean more errors or later detection; interruptions uncontrolled; **short lapses were not analysed, only removed** via the 5-s rule — [PMC7537853](https://pmc.ncbi.nlm.nih.gov/articles/PMC7537853)
- Keystroke-only detection of task-unrelated thought during chat conversations (Kuvar, Blanchard, Colby, Allen & Mills, *User Model User-Adap Inter*, 2023): best model **kappa 0.363** using features from a **15-s window** before the probe **[abstract]** — [Mountain Scholar record](https://mountainscholar.org/items/e0f46693-9916-4c6d-8a18-8efafc8fbc52)
- A follow-up (33 dyads) found a person's task-unrelated thought was predictable from their conversation partner's keystrokes **[abstract]** — [EDM 2023](https://educationaldatamining.org/EDM2023/proceedings/2023.EDM-short-papers.19/index.html)
- Writing research notes that inter-keystroke intervals are skewed and bimodal, so log transformation is advised before analysis **[abstract]** — [Springer](https://link.springer.com/article/10.1007/s11145-021-10203-z)

### Inferences
- A VTC-style index can be computed from typing: log inter-key intervals, drop pauses over 5 s (or treat them as a separate "pause" event), z-score against a running personal baseline, take the absolute value, smooth. Unlike a paced task, typing rhythm depends heavily on content (word boundaries, thinking pauses, copy vs compose), so the noise floor will be much higher than in a 1 Hz task.
- The two published signals are slow (minutes to hours) or weak (kappa 0.36 with probes). Typing variability is best used as a coarse cross-check on the EEG model during work sessions ("did typing slow and backspacing rise when the model said unfocused?") and to accumulate weak labels over many sessions.
- Long pauses are ambiguous (thinking, reading, away from keyboard, or lapse). They should be flagged as "no behavioural evidence", not as unfocused.
- Privacy fits: the field study logged only timing plus a backspace marker, which is enough for both markers.

### Gaps
- Kuvar et al. full text was behind a log-in wall: N, features, validation scheme and which features pointed toward task-unrelated thought are unverified.
- No study was found that applies a variance-time-course or lapse-trigger analysis to typing, or that relates typing variability to EEG.
- No typing-based single-person, single-session reliability figures were found.
- Mouse dynamics and other work-behaviour signals were not searched.

---

## Q8. Criticisms: does RT variability measure attention? Reliability at the single-person, single-session level

### Takeaway
RT variability is a well-replicated correlate of errors and a weak correlate of self-reported mind-wandering, but it is not process-pure: it also reflects arousal in both directions, response strategy (speed-accuracy setting), motivation and time-on-task, and the person-level reliabilities that look good (.76 to .90) do not show that a single person's moment-by-moment label in a single session is trustworthy. No test-retest figure for the label itself exists.

### Cited Findings
- **Speed-accuracy strategy contaminates go/no-go errors** (Seli, Jonker, Cheyne & Smilek 2013, N = 108): SART commission errors and go RT correlated at magnitude 0.77; raw errors did not predict an independent inattention measure (metronome variability, r = 0.13), but after controlling for RT, residual errors and RT each did (semi-partial 0.31 and 0.29). Instruction or modality effects on errors vanished once RT was a covariate. The paper cites Helton (2009) and Helton, Kern & Walker (2009) for the view that SART errors reflect response strategy rather than attention failure — [PMC3651996](https://pmc.ncbi.nlm.nih.gov/articles/PMC3651996)
- A later Helton-group study (Wilson et al. 2018, *Acta Psychol*) reports results favouring a response-strategy account over a perceptual-decoupling account of the SART **[abstract]** — [White Rose record](https://eprints.whiterose.ac.uk/id/eprint/131919/1/S0001691817302822_via%3Dihub)
- **Strategy and ability separate statistically**: mean RT and criterion form one factor, RT variability and d′ another (85.21% of variance, N = 10,430) — the reason variability, not speed, is used as the ability index — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf)
- **Arousal**: both too-low and too-high arousal give suboptimal performance (inverted U); pupil work shows low-arousal mind-wandering and high-arousal distraction produce similar behaviour — [Esterman & Rothlein 2019](https://www.bu.edu/ballab/pubs/Esterman2019.pdf)
- **Motivation / opportunity cost**: reward removes the decrement and reduces fluctuation, i.e. variability partly reflects how much the task is worth to the person at that moment — [Esterman & Rothlein 2019](https://www.bu.edu/ballab/pubs/Esterman2019.pdf)
- **Not interchangeable with self-report**: latent r = .32; "not process-pure" — [PMC10805875](https://pmc.ncbi.nlm.nih.gov/articles/PMC10805875/)
- **Variability vs slow tail disagreement**: brain states differ in sigma, not tau (gradCPT) versus mind-wandering better modelled by tau than sigma (SART) — [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/); [Bastian & Sackur 2013](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00573/full)
- **Heterogeneous lapses** acknowledged by the method's authors (motor, mind-wandering, effort) — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- **Reliability of summaries**: split-half .90 (CV), .78 (d′) in 4 min; sigma .76, tau .50 — [Fortenbaugh 2015 PDF](https://www.bu.edu/ballab/pubs/Psychological%20Science-2015-Fortenbaugh-0956797615594896.pdf); [PMC8295386](https://pmc.ncbi.nlm.nih.gov/articles/PMC8295386/)
- **Reliability across sessions for a different CPT**: in an open-source attention battery, RT scores had adequate test-retest reliability whereas accuracy, variability and decline-over-time scores did not (Langner et al. 2023, *PLoS One*) **[abstract]** — [DOAJ record](https://doaj.org/article/93212518af834fceade63a39c31b6a9a)
- **Near-future data needed for the label**: in the SART continuous index, upcoming variability peaks were also predictive of a report, so the authors warn that on-line detection "would not be perfect" — [Bastian & Sackur 2013](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2013.00573/full)
- **Sample limits**: the N = 140 replication was 94% male, with clinical subgroups — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- **EEG models trained on such labels**: about 0.64 to 0.74 within person (earlier notes), with possible temporal leakage in the single-electrode study — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/)

### Inferences
- The Gaussian smoothing is acausal (it uses the following 10 trials as well as the preceding 10). That is fine for offline calibration labels, but a live behavioural comparison must use a trailing window, which will lag and be noisier.
- A VTC computed on pure noise still fluctuates and still median-splits 50/50. A per-person, per-session validity check is therefore needed before trusting the labels: (1) error rate out-of-zone must exceed in-zone for that person; (2) compare the smoothed VTC's variance with that from the same RTs shuffled in time (if real fluctuations exist, the unshuffled series has more slow variance); (3) odd/even-trial VTCs should correlate. Sessions failing these checks should not be used for training. This procedure is my proposal; I found no paper doing it.
- Given strategy contamination, instructions should fix the speed-accuracy setting (the gradual-onset pacing already limits strategic slowing) and the label should come from variability rather than from speed or raw error counts.
- Honest expectation for a consumer device: within-task labels are noisy targets (shared variance with self-report of a few percent per window), so a classifier ceiling near 0.65 to 0.75 balanced accuracy reflects label noise as much as sensor limits. Leniency in how the output is presented is consistent with the evidence.
- The label is best named after what it measures: steady versus unsteady task performance.

### Gaps
- Dang, Figueroa & Helton 2018 (*Exp Brain Res*, "You are measuring the decision to be fast, not inattention...") could not be located by search; only a related thesis and the Wilson et al. abstract were found, so that specific paper is not cited **[memory that it exists]**.
- Sign of the SART error-RT correlation in Seli, Jonker et al. was returned without a sign; the direction (faster responders make more errors) is from the paper's argument.
- No single-person, single-session reliability estimate for zone labels (for example agreement between labels from odd and even trials, or between two response hands) exists in the sources found.
- No study tests whether VTC-labelled states are stable in meaning across days for the same person.
- The Hedge, Powell & Sumner (2018) "reliability paradox" argument (robust within-person task effects make poor individual-difference measures) is relevant but was not fetched **[memory]**.
