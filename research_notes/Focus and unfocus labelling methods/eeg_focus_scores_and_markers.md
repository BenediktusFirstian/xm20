# How EEG "focus" scores are calculated, and what EEG reliably separates focused from unfocused moments

Citation markers: **unmarked** = full text (or most of it) read in this session; **[S]** = abstract, search snippet or secondary source only, numbers worth re-checking; **[R]** = classic paper cited from prior knowledge with DOI, not opened this session. "Earlier notes" = `research_notes\Forehead EEG focus literature\models_labels_drift.md` and `features_and_signal.md`; findings already there are referred to briefly, not re-derived. "The headband" = one dry frontal channel, 256 Hz, NeuroSky-type chip.

## Q1. Published indices: formulas, what they were validated against, and whether they track moment-to-moment lapses

### Takeaway
Every classic index was validated on a coarse contrast (closed-loop automation switching, task versus rest, task difficulty, hours of sleep deprivation, time on a monotonous drive), not on second-to-second lapses in a rested person doing one task. Where lapse-level tests exist they are unfavourable: the engagement index did not decline with a 40-minute vigilance decrement (N=92), and the B-Alert drowsiness probability correlated with errors only when people were sleep deprived (r≈.55–.58) and not when rested (r≈.02–.15).

### Cited Findings

**Engagement index, beta/(alpha+theta)**
- Formula and original test: Pope, Bogart & Bartolome (1995) compared beta/(alpha+theta), beta/alpha and 1/alpha as the control signal of a closed-loop ("biocybernetic") system that switched a tracking task between manual and automatic. The validation criterion was the number of mode switches: negative feedback should produce more oscillation than positive feedback, and this was strongest for beta/(alpha+theta). The original study had only six subjects (as stated by the replication authors) — [Freeman et al., NASA CR-199249, 1995](https://ntrs.nasa.gov/api/citations/19960003237/downloads/19960003237.pdf)
- Replication (Freeman and colleagues, N=36, 12 per index): bands alpha 8–13 Hz, beta 13–22 Hz, theta 4–8 Hz; power summed over Cz, Pz, P3, P4 (parietal/central, not frontal); the index was first computed over a **40 s baseline, then updated every 2 s**, and the **sign of the slope** decided the mode (negative feedback: index rising → automate; index falling → manual). Task: compensatory tracking in the MAT battery, 3 × 16 min. Result: Index main effect on task allocations F(2,33)=9.98, p<.01; only beta/(alpha+theta) gave consistently more switches under negative feedback; tracking was better under negative feedback, F(1,15)=25.02 — [NASA CR-199249](https://ntrs.nasa.gov/api/citations/19960003237/downloads/19960003237.pdf)
- A later variant scales it, EI = 20 × beta/(alpha+theta) (Freeman et al. 2004) **[S]** — [NASA NTRS 20040084079](https://ntrs.nasa.gov/api/citations/20040084079/downloads/20040084079.pdf)
- Vigilance test: Kamzanova, Kustubayeva & Matthews (2014, *Human Factors* 56:1136–1149), N=92, 40-min visual vigilance task, cued (lower workload) versus uncued. Performance showed a vigilance decrement. Lower-frequency alpha (8–10.9 Hz) and the Task Load Index were most sensitive, and lower alpha changed most over time. **Frontal theta and the engagement index were affected by workload only in the final period** and showed no systematic decline. Higher Task Load Index went with *better* performance. The indices behaved as distinct measures **[S]** — [PubMed 25277022](https://pubmed.ncbi.nlm.nih.gov/25277022/)
- A 2024 preprint/paper states that few studies have directly tested the validity of beta/alpha or the engagement index as attention measures, and reads beta/alpha as responding to dynamic attention changes and the engagement index as overall effort **[S]** — [Preprints 202409.0106](https://www.preprints.org/manuscript/202409.0106/v1)
- Earlier notes: Berka 2007 (N=80) showed B-Alert engagement fell over a 20-min vigilance task while workload did not; Jin 2020 showed classifiers trained on vigilance or task demand do not predict self-reported mind-wandering — [PMC7689771](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7689771/)

**B-Alert engagement / drowsiness classifier (Johnson et al. 2011, *Biol Psychol* 87:241–250; authors are the vendor's staff)**
- Classes are defined by **which task the person was doing**, not by behaviour within a task: Osler maintenance-of-wakefulness task while sleep deprived → sleep onset (SO); eyes-closed passive vigilance → distraction/relaxed wakefulness (DIS); eyes-open passive vigilance → low engagement (LE); 3-choice active vigilance task (3CVT, PVT-like, 70% primary target) → high engagement (HE) — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf)
- Features: per 1 s epoch, three 50%-overlapping Kaiser-windowed 256-point FFTs averaged; absolute and relative power in 1 Hz bins 1–40 Hz from two bipolar channels Fz–POz and Cz–POz (160 candidates); stepwise selection kept 24 (for example Fz–POz absolute 14, 25, 27, 30, 36, 38, 40 Hz; Cz–POz absolute 4, 5, 6, 10, 28, 32, 33, 35 Hz). Many selected bins are above 25 Hz — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf)
- Classifier: discriminant function analysis giving class centroids and covariances from population data (model development n=135, of whom 65 sleep deprived; second study n=25), then **individualised** by recomputing the DIS/LE/HE centroids from that person's own three baseline tasks; the sleep-onset centroid is predicted by regression from the other three. Output is the posterior probability of each class per second (Mahalanobis distance plus priors); the epoch is labelled with the highest posterior; "drowsiness" = P(SO)+P(DIS) — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf)
- Validation: drowsiness probability versus error rate. Sleep-deprived: pooled r=.58 (study 1) and r=.55 (study 2); 3CVT r=.48 and .55. **Rested: r=.02 and .15 pooled, not significant.** Authors' own words: the algorithm "does not predict performance decrements", is less effective when rested "leading to a great potential for false alarms", and 16% of people (4 of 25) were unaffected by 40+ h without sleep while 24% were impaired after 12–18 h — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf)
- Vendor description of the shipped metric: four-class quadratic DFA on 1 Hz PSD bins from FzPO and CzPO per one-second epoch, normalised to the person with five minutes of baseline data from each of three tasks **[S, vendor]** — [BIOPAC B-Alert page](https://biopac.com/product-category/research/b-alert-wireless-eeg/cognitive-state-analysis-software)

**Theta/beta ratio (TBR)**
- van Son et al. (2019, *Biol Psychol* 140:19–27): N=26, 40-min breath counting with self-caught button presses; frontal TBR was significantly higher during mind-wandering than on-task; no relation to trait attentional control. The same 26 people in a second paper: TBR higher during mind-wandering, only marginally related to resting TBR **[S]** — [Wollongong record](https://ro.uow.edu.au/sspapers/4242); [PMC6852238](https://pmc.ncbi.nlm.nih.gov/articles/PMC6852238/)
- Earlier notes: TBR correlates r=0.77 with the aperiodic exponent and only r=0.34 with theta power (Donoghue 2020, N=111), so a TBR change may be a slope change — [eNeuro](https://www.eneuro.org/content/7/6/ENEURO.0192-20.2020)

**(theta+alpha)/beta and related fatigue ratios**
- Jap et al. (2009): 52 subjects, monotonous driving session. Delta and theta stayed stable, alpha fell slightly, beta fell significantly. Four slow/fast ratios all rose over time; (θ+α)/β rose most **[S]** — [UTS record](https://opus.cloud1.lib.uts.edu.au/handle/10453/8938)
- Eoh et al. (2005) are cited as proposing (θ+α)/β as a fatigue indicator in simulated driving **[S, secondary]** — [train-driver study record](https://unpaywall.org/10.1016%2Fj.eswa.2010.07.109)

**Alpha power**
- Rises before lapses in eyes-open visual tasks: from ~20 s before a missed target (O'Connell 2009, N=21; earlier notes) — [PMC6665670](https://pmc.ncbi.nlm.nih.gov/articles/PMC6665670). See Q3 for mind-wandering.
- The eyes-closed alpha increase is detectable on a NeuroSky MindWave at Fp1 but weakly: t(17)=2.11, p=.049, versus t(17)=3.49, p=.002 on a medical-grade device at the same site — [Rieiro 2019, PMC6630628](https://pmc.ncbi.nlm.nih.gov/articles/PMC6630628/)

**Frontal midline theta and theta/alpha (Task Load Index)**
- Frontal midline theta rising and alpha falling with working-memory load is the basis of the Task Load Index (theta at Fz over alpha at Pz), Gevins et al. 1997 **[R]** — [doi:10.1093/cercor/7.4.374](https://doi.org/10.1093/cercor/7.4.374). In Kamzanova 2014 a higher Task Load Index went with better vigilance performance **[S]** — [PubMed 25277022](https://pubmed.ncbi.nlm.nih.gov/25277022/)
- Direction around lapses is not consistent: one study frames increased pre-stimulus frontal midline theta during spontaneous lapses as compensatory control **[S]** — [HSE working paper](https://wp.hse.ru/data/2014/12/23/1104069645/27PSY2014.pdf); expert meditators showed higher frontal midline theta during meditation than during mind-wandering **[S]** — [Brandmeyer & Delorme 2016](https://sccn.ucsd.edu/~arno/mypapers/brandmeyer2016_author.pdf); Braboszcz & Delorme 2011 found theta higher during mind-wandering (Q3).

### Inferences
- "Validated" for these indices means "separates task modes, difficulty levels or sleep-deprived hours". None was validated as a lapse detector, and the two lapse-level tests found (Kamzanova 2014; Johnson 2011 rested condition) failed.
- B-Alert's engagement classes are literally "active task" versus "eyes-open passive" versus "eyes-closed passive". A headband model trained on task-versus-rest is the same kind of object and should be named the same way: an engagement (task-versus-idle) estimate.
- All classic indices were built on central/parietal or bipolar fronto-parietal channels. None was designed for a single forehead site, where beta is EMG-prone and theta/delta are ocular (Q7).
- beta/(alpha+theta), 1/TBR and 1/[(θ+α)/β] all move the same way for a low-arousal lapse (more slow activity, less beta). They are near-duplicates and all inherit the aperiodic-slope confound.

### Gaps
- Pope 1995 original paper not opened; details come from the Freeman NASA replication report.
- Eoh 2005 and Jap 2009 full texts not read. Gevins task-load work cited from memory.
- No study found that tests any of these ratios against thought probes or reaction-time variability on a single forehead electrode.

## Q2. Consumer scores: what vendors document and how the scores fared independently

### Takeaway
No consumer vendor publishes its focus formula. The documented facts are: NeuroSky Attention is a proprietary, slowly self-adapting 1–100 value at 1 Hz; Neurosity's focus is a 0–1 probability derived from 30–44 Hz (a band that at the scalp is heavily muscle); Emotiv gives 0–1 values every 10 s with no method; Muse discloses nothing beyond a one-minute calibration. Independent tests are few, small and mixed, and none shows a consumer score tracking within-task lapses in a rested adult except one Muse study during meditation (d=0.56).

### Cited Findings

**NeuroSky eSense Attention / Meditation**
- Vendor: "relative eSense scale of 1 to 100"; 40–60 neutral, 60–80 slightly elevated, 80–100 elevated, 20–40 reduced, 1–20 strongly lowered; the baseline method "is proprietary and may differ from conventional EEG"; "some parts of the eSense algorithm are dynamically learning" and use "slow-adaptive" algorithms to follow each user's fluctuations and trends; output about once a second; 0 means it could not be computed (noise). Attention is said to rise with intense concentration and to fall with "distractions, wandering thoughts, lack of focus, or anxiety". No frequency bands are named — [NeuroSky developer docs](https://developer.neurosky.com/docs/doku.php?id=esenses_tm)
- Vendor: the reported band powers are relative, unitless values **[S]** — [NeuroSky support](https://support.neurosky.com/kb/development-2/what-kind-of-data-can-i-read-from-the-mindset)
- Independent, raw signal only: Rieiro et al. (2019, *Sensors* 19:2808), N=21, MindWave versus a medical-grade recorder at Fp1, 12 min rest + 60 min simulated driving. Signals significantly correlated (similarity versus surrogate F(1,20)=589.35); MindWave ~2 dB lower SNR (F(1,20)=44.35); spectra parallel above ~4 Hz; **a ~3 Hz high-pass in the MindWave (confirmed by the manufacturer) attenuates low frequencies and produces a peak near 3 Hz and a biphasic blink shape**; output scale varies between individual devices; no degradation over 60 min. **The eSense meters were not evaluated at all** — [PMC6630628](https://pmc.ncbi.nlm.nih.gov/articles/PMC6630628/)
- Independent, the meters: Maskeliūnas 2016 (N=10): attention+meditation states recognised 22.2% of the time, strongly skewed values (earlier notes) — [PMC4806709](https://pmc.ncbi.nlm.nih.gov/articles/PMC4806709/)
- Rebolledo-Mendez 2009: positive correlation between Attention and self-reported attention in a Second Life exercise **[S]** — [doi:10.1007/978-3-642-02574-7_17](https://doi.org/10.1007/978-3-642-02574-7_17)
- Crowley 2010 as cited second-hand: 78% accuracy in a stress-inducing test and **no link between cognitive errors and changes in Attention**; the citing 2021 study (same group as a 2020 study of 23 people learning Java) calls its own performance-versus-Attention results inconclusive and says the algorithm "has not yet been examined extensively" **[S]** — [J Inf Telecommun 2021](https://www.tandfonline.com/doi/full/10.1080/24751839.2021.1950319)
- LSTM/GRU models on raw NeuroSky EEG outperformed the eSense value (RMSE) **[S]** — [Electronics 14(4):707](https://www.mdpi.com/2079-9292/14/4/707)

**Muse (calm / neutral / active)**
- Vendor: "Active" = distracted mind with wandering attention; "Calm" = deep restful focus on the breath; a one-minute calibration at the start of each session is required so feedback reflects "your current state" **[S, vendor]** — [Muse starter guide](https://choosemuse.com/pages/starter-guide-muse-2)
- Journalist report: the company declined to say what is measured beyond that it uses all five bands; scoring gives 1 point per second in neutral and 3 per second in calm **[S]** — [Outside](https://www.outsideonline.com/health/wellness/can-headbands-help-you-get-better-meditation/?scope=anon)
- Independent: Hunkin, King & Zajac (2021, *J Clin Psychol* 77:2559–2575), N=68 adults doing focused-attention meditation with thought probes and a task-based state-mindfulness measure. Device measures were sensitive to attention lapses within participants (d=0.56) and correlated r=−0.50 between participants with the task measure; in 29 people with 14 days of home practice, mean device metrics explained ~30% of variance in self-reported trait mindfulness and attentional control **[S]** — [doi:10.1002/jclp.23189](https://doi.org/10.1002/jclp.23189)
- Raw-signal validation only (spectra and frontal alpha asymmetry versus research EEG): Cannard, Wahbeh & Delorme 2021 **[S]** — [IONS record](https://noetic.org/publication/validating-the-wearable-muse-headset-for-eeg-spectral-analysis-and-frontal-alpha-asymmetry/)

**Emotiv performance metrics**
- Vendor definitions: Attention/Focus = "depth of attention as well as the frequency that attention switches between tasks"; Engagement "is characterized by increased physiological arousal and beta waves along with attenuated alpha waves" — [Emotiv definitions](https://emotiv.gitbook.io/emotivbci/performance-metrics/definitions)
- Vendor output: each metric "is a decimal number between 0 and 1", null with an isActive=false flag when signal quality is poor — [Cortex API docs](https://emotiv.gitbook.io/cortex-api/data-subscription/data-sample-object). Shown on a 0–100 scaled axis; export contains scaled and unscaled versions; "supplied at 0.1Hz" (one value per 10 s) — [EmotivPRO docs](https://emotiv.gitbook.io/emotivpro-v3/data-streams/performance-metrics). How the scaling is done is not stated on these pages.
- Vendor forum staff: raw metrics are hard to interpret and should be scaled to an eyes-open baseline **[S]** — [Emotiv forum](https://forum.emotiv.com/?p=651). The engagement detector was built from people watching highly engaging video clips **[S, vendor]** — [EmotivLABS docs](https://emotiv.gitbook.io/emotivlabs-1/emotiv-games/performance-metrics/engagement)
- Independent: a master's dissertation (EPOC X, n-back, neuropsychological measures) found a group difference only for "excitement", a negative correlation of "engagement" with a symptom questionnaire, and inconclusive results for the other metrics **[S]** — [UFPB dissertation](https://repositorio.ufpb.br/jspui/bitstream/123456789/32594/1/SteffanyRochaDaSilva_Dissert.pdf). A three-subject comparison with self-ratings is preliminary **[S]** — [arXiv 2207.06914](https://arxiv.org/pdf/2207.06914). Earlier notes: Emotiv states recognised 60.5% (N=10, Maskeliūnas 2016).

**Neurosity Crown**
- Vendor: focus is predicted "from passive cognitive state based on the gamma brainwave between 30Hz and 44Hz"; "a probability from 0.0 to 1.0"; "To get focus over 0.3 is significant" (the demo code uses >0.5); up to 16 s to initialise; no validation claims on the page — [Neurosity docs](https://docs.neurosity.co/docs/api/focus)
- No peer-reviewed validation of the focus or calm score was found; the company's own blog says stress and focus look almost identical on EEG **[S, vendor]** — [Neurosity guide](https://neurosity.co/guides/eeg-stress-detection-vs-focus-detection)

**Other**
- NeuroPilot (arXiv 2025) used a FocusCalm headband with its own SVM, not the vendor score (see Q5) — [arXiv 2510.20958](https://arxiv.org/abs/2510.20958)

### Inferences
- The proprietary Attention value on the headband is a personal, slowly re-centring, unitless score. Its "slow-adaptive" behaviour means a long stretch of low focus is gradually re-centred toward neutral, so absolute thresholds on it drift by design. This is a property the vendor states, with its time constant undisclosed.
- A 30–44 Hz "focus" probability (Neurosity) on a dry forehead or scalp sensor is the band most exposed to facial and scalp muscle; effortful concentration raises frontalis tone (Q7), so such a score can be valid as "effortful engagement" for non-neural reasons.
- The one positive within-person result for a consumer metric (Hunkin 2021, d=0.56) is in eyes-closed breath-focus meditation, the context where the lapse signature is clearest and ocular confounds are smallest.
- The MindWave's ~3 Hz high-pass means "delta" from this chip is mostly filter skirt plus blink residue, and blink-duration features will be distorted.

### Gaps
- No vendor document found that names the bands, weights, window length or adaptation time constant of eSense Attention.
- Crowley 2010 and Rebolledo-Mendez 2009 full texts not read. Johnstone et al. (NeuroSky raw-signal validation and attention-training work) not retrieved. Acabchuk et al. 2021 (Muse in a meditation trial) not retrieved.
- How Emotiv trains and scales its metrics is not in the pages read; no independent test of its focus metric against behaviour was found.
- Muse's Hunkin 2021 result is abstract-only; which device metric gave d=0.56 is not confirmed.

## Q3. Mind-wandering EEG markers: what reviews and recent studies conclude

### Takeaway
The systematic review (42 studies) concludes that reduced evoked responses (P1, N1, P3) are the most reliable marker; spectral findings are weaker but point to more delta, theta and alpha and less beta during mind-wandering, with variability driven by task context. In eyes-open tasks with external stimuli, alpha is consistently *higher* off-task (Hedges g≈0.5–0.9 in one study); in eyes-closed breath counting, occipital alpha was *lower* and theta/delta higher.

### Cited Findings
- Kam, Rahnuma, Park & Hart (2022, *NeuroImage* 258:119372): 42 eligible EEG studies. Reduced amplitude of canonical ERPs (P1, N1, P3) is the most reliable marker. Spectral findings are less robust: greater delta, theta and alpha and reduced beta during mind-wandering; variability appears modulated by task context **[S, abstract]** — [PubMed 35700946](https://pubmed.ncbi.nlm.nih.gov/35700946). Secondary summaries describe the pattern as increased frontal delta/theta and posterior alpha **[S]** — [ResearchGate record](https://www.researchgate.net/publication/361314710_Electrophysiological_markers_of_mind_wandering_A_systematic_review)
- Braboszcz & Delorme (2011, *NeuroImage*): 12 analysed of 16, **eyes closed**, breath counting, button press on noticing a drift; mind-wandering = 10 s before the press, breath focus = 10 s after; 358 events, 13–52 per person. Theta (4–7 Hz) higher in mind-wandering, largest over occipital and parieto-central sites; delta (2–3.5 Hz) higher fronto-centrally; **occipital alpha (9–11 Hz) and fronto-lateral beta (15–30 Hz) lower**; alpha peak frequency also shifted. ICA removed blink, lateral eye and temporal-muscle components. 6 of 12 reported some drowsiness. Authors interpret the pattern as lower alertness — [author PDF](https://sccn.ucsd.edu/~arno/mypapers/BraboszczDelorme2010.pdf)
- van Son 2019 (N=26, breath counting): frontal theta/beta ratio higher in mind-wandering **[S]** — [record](https://ro.uow.edu.au/sspapers/4242)
- Polychroni, Herrojo Ruiz & Terhune (2022, *Hum Brain Mapp* 43:2311–2327), N=39, audiobook listening with probes: alpha higher before mind-wandering reports (g=0.56 and 0.50), **strongest over bilateral fronto-central and right posterior sites**; delta (p=.24) and theta (p=.40) did not differ for mind-wandering overall. For "zoning out" (unaware) versus on-task: alpha g=0.75–0.86, theta g=0.83, midline delta g=1.16–1.43. The authors attribute lower-alpha findings in breath-counting studies to the internally focused task and note that self-caught and probe-caught methods capture different processes. Mind-wandering reports carried lower confidence than on-task reports (53.2 versus 64.4, t(38)=4.78) — [PMC8996352](https://pmc.ncbi.nlm.nih.gov/articles/PMC8996352)
- Compton et al. (2023, *CABN* 24:72–86), N=37 in key analyses, SART (easy) and six-colour Stroop (hard), sites F3/Fz/F4/C3/Cz/C4/P3/Pz/P4, alpha 8–12 Hz in the 5 s before probes: alpha higher in mind-wandering, F(1,35)=13.59, p<.001 (0.591 versus 0.368 µV²), **no interaction with task** (F<1). P2 showed a task × state interaction (F(1,35)=5.46, p=.025); P3 could not be quantified — [PMC10827903](https://pmc.ncbi.nlm.nih.gov/articles/PMC10827903/)
- Compton, Gearinger & Wild (2019, *CABN* 19:1184–1191): >800-trial speeded task, mind-wandering on about half of probes, alpha 8–12 Hz higher before mind-wandering probes **[S]** — [doi:10.3758/s13415-019-00745-9](https://doi.org/10.3758/s13415-019-00745-9)
- Arnau et al. (2020, *Psychophysiology* 57:e13581): switching task with probes; inter-trial alpha higher on mind-wandering trials, widely distributed over the scalp; accuracy lower **[S]** — [doi:10.1111/psyp.13581](https://doi.org/10.1111/psyp.13581)
- Earlier notes: frontal alpha (≈Fz) alone was statistically equivalent to a 25-feature model for mind-wandering (Jin 2019, N=18) — [PMC6711882](https://pmc.ncbi.nlm.nih.gov/articles/PMC6711882)
- P3 reduction before off-task reports in the SART: Smallwood et al. 2008 **[R]** — [doi:10.1162/jocn.2008.20037](https://doi.org/10.1162/jocn.2008.20037)
- A 2026 preprint is titled "Opposite Effects of Alpha Oscillations on Mind-wandering With Eyes Open and Closed" (title only; page returned 403) **[S]** — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.01.20.700111v2.full). A 2023 preprint reports distinct low-frequency signatures for intentional versus unintentional mind-wandering (title/abstract level) **[S]** — [bioRxiv 2023.03.21.533634](https://www.biorxiv.org/content/10.1101/2023.03.21.533634.full.pdf)

### Inferences
- For eyes-open screen work the best-supported spectral expectation at a frontal site is: **alpha up, slow activity (delta/theta) up, beta down** when off-task. Effect sizes are moderate (g≈0.5–0.9 for alpha at group level), which translates to weak single-epoch separation (Q5: 55–70%).
- The alpha direction flips or vanishes when eyes are closed or the task itself is internal. A focus definition tied to "low alpha" is only defensible for eyes-open, externally directed work.
- The most reliable marker class (reduced P1/N1/P3) needs time-locked stimuli. A free-running focus app cannot use it unless it presents its own probe stimuli.
- Self-caught designs compare "before I noticed" with "just after I pressed and refocused", so they also contain meta-awareness, motor and re-orienting effects; probe-caught designs compare states under the same task and are the cleaner evidence.

### Gaps
- Kam 2022 full text not accessible (403): per-band study counts, frontal-specific tallies and any pooled effect sizes are unverified. No 2023–2026 quantitative meta-analysis of spectral markers was found.
- The 2026 eyes-open/eyes-closed preprint and the 2023 intentional/unintentional preprint were not read.
- No study found reporting these contrasts at Fp1/Fpz specifically; the frontal evidence is F3/Fz/F4 or fronto-central clusters.

## Q4. Low arousal versus mind-wandering versus external distraction: one direction or several?

### Takeaway
Mind-wandering and mind-blanking during a boring external task share a low-arousal signature (frontal sleep-like slow waves, smaller pupils, lower self-rated vigilance), so a "more slow activity = less focused" direction fits them. External distraction is the opposite on arousal (larger pupils), and mind-wandering under internally focused conditions shows no arousal drop, so one classifier direction does not fit every kind of unfocus.

### Cited Findings
- Andrillon et al. (2021, *Nat Commun* 12:3657): N=26, two SARTs (faces, digits), probes every 30–70 s, 60 per person. Reports: on-task 47–49%, mind-wandering (MW) 38–41%, mind-blanking (MB) 12–13%. Slow waves: 1–4 Hz, detected per electrode after 1–10 Hz filtering, top 10% by peak-to-peak amplitude (mean threshold 30.7 µV), counted in the 20 s before each probe. **MW versus on-task: more and larger slow waves over frontal electrodes. MB versus on-task: more frontal slow waves plus steeper centro-parietal slopes.** Frontal slow waves went with faster responses and more false alarms (impulsive); posterior slow waves with slower responses and more misses (sluggish). Self-rated vigilance: on-task > MW > MB. Pupil smaller for MW and MB than on-task, no MW–MB difference. Prediction strongest in the last 5 s before the probe. Authors: lapses share "the emergence of local sleep-like activity within the awake brain"; they call the sleep interpretation tentative and the evidence correlational — [PMC8241869](https://pmc.ncbi.nlm.nih.gov/articles/PMC8241869/)
- Unsworth & Robison (2016, *CABN* 16:601–615): pre-trial pupil diameter separated lapse types. **Inattentive and mind-wandering states: smaller baseline pupil; externally distracted states: larger baseline pupil** than focused states; interpreted as different locus coeruleus modes **[S]** — [PubMed 27038165](https://pubmed.ncbi.nlm.nih.gov/27038165/)
- Unsworth & Robison (2018, *CABN* 18:638–664), four experiments: when conditions promoted external attention, mind-wandering went with lower arousal (smaller tonic pupil, smaller phasic responses); **when conditions promoted internal attention, tonic pupil did not differ between on-task and mind-wandering**. Mind-blanking and mind-wandering dissociated by context. Conclusion: mind-wandering is heterogeneous, with different forms tied to different arousal states **[S]** — [PubMed 29654476](https://pubmed.ncbi.nlm.nih.gov/29654476/)
- A review of pupil studies found no consistent relation between tonic pupil size and mind-wandering across studies **[S]** — [Pelagatti et al. 2018/2020 context](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6634319/)
- Braboszcz & Delorme 2011 titled the mind-wandering pattern "neural markers of low alertness" — [author PDF](https://sccn.ucsd.edu/~arno/mypapers/BraboszczDelorme2010.pdf)
- Polychroni 2022: unaware "zoning out" had the large slow-wave and alpha effects (g up to 1.43); aware "tuning out" differed from on-task only in alpha (g=0.66) — [PMC8996352](https://pmc.ncbi.nlm.nih.gov/articles/PMC8996352)
- Jin 2020 (earlier notes): vigilance and task-demand classifiers could not predict mind-wandering reports; the three states localised to different sources — [PMC7689771](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7689771/)
- Johnson 2011: a drowsiness classifier tracked errors only in sleep-deprived people, not rested ones — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf)

### Inferences
- A workable taxonomy of "unfocused" with expected single-channel direction: (1) drowsy / low-arousal lapse and mind-blanking: slow activity up, alpha up (eyes open), beta down, longer blinks; (2) low-arousal mind-wandering on a dull task: same direction, smaller; (3) absorbed or deliberate mind-wandering (planning, worrying): arousal not reduced, likely EEG-indistinguishable from focus on one channel; (4) external distraction or task-switching: arousal up, more eye and head movement, probably *more* beta/EMG. A detector built on direction (1) will catch (1) and part of (2), miss (3), and may score (4) as high focus.
- Frontal slow waves are the common element of MW and MB in Andrillon 2021, which favours a frontal sensor in principle. On this chip the ~3 Hz high-pass and blink contamination make 1–4 Hz the least trustworthy band, so the practical proxy is theta (4–7 Hz) and the aperiodic slope.
- Because the lapse signature is an arousal signature, a "focus" score from one forehead channel is most honestly described as an alertness/engagement score.

### Gaps
- No EEG study found that contrasts external distraction against mind-wandering in the same people; the "arousal up" claim for distraction rests on pupil data only.
- No sample sizes in the Unsworth & Robison abstracts; full texts not read.
- No replication of the Andrillon slow-wave finding with few or dry electrodes was found.

## Q5. Two-class definitions in classifier studies, ordered from easiest label to real attention

### Takeaway
Accuracy falls as the label approaches real attention: about 75–90% for task-versus-rest, scenario or difficulty labels (often with leaky validation), about 73% for behavioural in-zone versus out-of-zone on one forehead channel, and about 55–70% (AUC 0.61–0.72) for probe-reported on-task versus mind-wandering under honest validation, with large individual differences and many people at chance.

### Cited Findings

| Label definition | Study | Channels / device | n | Validation | Result |
|---|---|---|---|---|---|
| Attentive versus relaxed (task versus rest) | HHT single frontal channel (earlier notes) **[S]** | 1 frontal | not seen | not seen | 84.8% — [JMBE](https://link.springer.com/article/10.1007/s40846-019-00500-y) |
| Concentration versus relaxation via vendor score | Maskeliūnas 2016 (earlier notes) | NeuroSky eSense | 10 | per-user thresholds | 22.2% commands recognised — [PMC4806709](https://pmc.ncbi.nlm.nih.gov/articles/PMC4806709/) |
| Scenario: quiet versus nearby conversation | Liu 2013 (earlier notes) | 1 dry Fp1 (NeuroSky) | 24 | random 5-fold | 76.8% — [PMC3812603](https://pmc.ncbi.nlm.nih.gov/articles/PMC3812603) |
| Scenario: undisturbed session versus session with deliberate disturbance (touching ears, talking), seven everyday activities | Sensors 2023, SSA features | NeuroSky TGAM, 1 channel at TP10, 512 Hz, 1 s windows | 12 children | not seen | accuracy not retrieved — [PMC9867040](https://pmc.ncbi.nlm.nih.gov/articles/PMC9867040/) |
| Instructed focused / unfocused / drowsy | arXiv 2303.11371 **[S]** | single channel selected | not seen | same-subject versus leave-one-out | 92.6% same-subject (random forest) versus 71.1% leave-one-out (DNN) — [arXiv](https://arxiv.org/pdf/2303.11371) |
| Difficulty: easy versus harder tracking | Gaume 2019 (earlier notes) | 16 | 14 | leave-one-subject-out | 75.6–76.2% (5 s), 85–89% (30 s) — [PMC6520431](https://pmc.ncbi.nlm.nih.gov/articles/PMC6520431) |
| Workload, 3 levels, new day | Passive-BCI competition 2022 (earlier notes) | 62 | 15 | train days 1–2, test day 3 | 54% best (chance 33%) — [Frontiers](https://www.frontiersin.org/journals/neuroergonomics/articles/10.3389/fnrgo.2022.838342/full) |
| Sleepiness rating (KSS) | Ogino 2018 (earlier notes) | 1 dry Fp1 (NeuroSky) | 29 | random 10-fold / leave-one-subject-out | 72.7% / 66.1% — [PMC6308812](https://pmc.ncbi.nlm.nih.gov/articles/PMC6308812/) |
| In-video questionnaire (attentive versus not while watching a 20-min lecture) | NeuroPilot 2025 | FocusCalm headband (channel count not stated in abstract) | 20 | leave-one-subject-out | 88.77% (abstract; method details not verified) — [arXiv 2510.20958](https://arxiv.org/abs/2510.20958) |
| Behavioural: gradCPT in-zone versus out-of-zone (RT variability, median split) | Zhang 2021 (earlier notes) | 1 dry Fp1 (NeuroSky) | 18 | per-user 10-fold, not time-blocked | 73.5% balanced accuracy — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/) |
| Behavioural: go/no-go attentional state, RT controlled | 2025 conference abstract / preprint **[S]** | multichannel | 20 | not seen | ~80% — [CNS poster](https://www.cogneurosociety.org/poster/?id=6853) |
| Probe: on-task versus mind-wandering, lecture video | Zhang 2021 transfer test (earlier notes) | 1 dry Fp1 | 24 | model from gradCPT, 4 s pre-probe mean | accuracy 0.74, F1 0.77 — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/) |
| Probe: on-task versus mind-wandering, SART / visual search | Jin 2019 (earlier notes) | 128 | 18 | per-person leave-one-out | 0.64 / 0.69; cross-task 0.59–0.60 — [PMC6711882](https://pmc.ncbi.nlm.nih.gov/articles/PMC6711882) |
| Probe: on-task versus mind-wandering, oddball | Dong 2021 (earlier notes) | 64 | 13 | within-subject 5-fold / leave-one-subject-out | AUC 0.715 / 0.613 — [PMC8115801](https://pmc.ncbi.nlm.nih.gov/articles/PMC8115801/) |
| Probe: on-task versus mind-wandering, live lectures | Dhindsa 2019 (earlier notes) | 16 | 15 | probe-grouped 5-fold / leave-one-subject-out | 84–85% / F1 0.56 (chance) — [PMC6742406](https://pmc.ncbi.nlm.nih.gov/articles/PMC6742406) |
| Probe: on-task versus mind-wandering, audiobook | Polychroni 2022 | multichannel | 39 | linear SVM, threefold | ~54.7% (multi-band), ~55.1% (alpha); zoning-out versus on-task ~58.4%; significant in only ~14–28% of participants — [PMC8996352](https://pmc.ncbi.nlm.nih.gov/articles/PMC8996352) |
| Probe: on-task versus mind-wandering, video learning | Tang & Li 2024 (*Sci Rep* 14:8209) | 30 (Fp1, Fp2 and occipital most important) | 25 | within-person, leave-probes-out 10-fold | mean AUC 0.646 (band power), ~0.66 (60 pooled features); about one-third of people >0.7; entropy/fractal features did not beat band power; cross-person not tested — [PMC11001605](https://pmc.ncbi.nlm.nih.gov/articles/PMC11001605/) |
| Probe-based lapse sensitivity, vendor metric | Hunkin 2021 **[S]** | Muse (4 ch) | 68 | within-person contrast | d=0.56 — [doi:10.1002/jclp.23189](https://doi.org/10.1002/jclp.23189) |

- Jin 2019: sensitivity 0.42, specificity 0.64, with sensitivity tracking each person's mind-wandering base rate (r≈.8) (earlier notes) — [PMC6711882](https://pmc.ncbi.nlm.nih.gov/articles/PMC6711882)
- Tang & Li 2024: 10 s pre-probe windows; probes at random 40–120 s or triggered by an experimenter watching the face; 28% of reports were mind-wandering; ICA removal of eye components made no significant difference to AUC — [PMC11001605](https://pmc.ncbi.nlm.nih.gov/articles/PMC11001605/)
- Single-channel recognition is "significantly lower" than multichannel across 17 methods and sensitive to electrode site (Wen 2026; earlier notes) — [BIT record](https://pure.bit.edu.cn/en/publications/systematic-benchmarking-of-single-channel-eeg-for-cognitive-state/)

### Inferences
- Realistic expectation for one dry forehead channel: ~75–85% for task-versus-rest (partly ocular/muscular), ~65–75% for behaviourally defined within-task state, ~55–65% per epoch for self-reported mind-wandering, rising somewhat with 10–30 s averaging.
- The NeuroPilot 88.8% leave-one-subject-out figure is an outlier against every other probe- or questionnaire-labelled result and should not be used as a benchmark until its label and split procedure are read.
- Within-person models beat cross-person ones by 5–25 points for mind-wandering, and a sizeable minority of people show no decodable signal at all (Polychroni: 72–86% of participants not significant; Tang & Li: two-thirds below AUC 0.7). A product should expect "does not work for this person" as a normal outcome and say so.
- Probe-labelled studies have class imbalance (28–50% off-task) and labels of limited reliability (lower confidence for mind-wandering reports), which caps achievable accuracy regardless of sensor.

### Gaps
- Results/validation of the Sensors 2023 TGAM study and class definitions of arXiv 2303.11371 were not retrieved.
- NeuroPilot full methods not read (channel count, dry/wet, window length, how the questionnaire defined labels).
- The ~80% go/no-go decoding result is from a search summary; channel count and method unverified. Karimi-Rouzbahani et al. 2021 (*eLife* 60563, decoding vigilance decrements before errors) and Lowe et al. (lapses with moving stimuli, 66 channels) were found but not read.
- No 2022–2026 study found with a single dry frontal electrode and probe-caught labels other than the Zhang 2021 transfer test.

## Q6. Aperiodic (1/f) slope and attention or arousal

### Takeaway
The aperiodic exponent reliably tracks gross arousal (wake versus sleep versus anaesthesia; "vigilance state") and changes with task demands, but the direction during task engagement is not uniform across studies, and no study was found testing it against mind-wandering probes or lapses.

### Cited Findings
- Earlier notes: steeper slope at lower arousal across wake, NREM, REM and propofol (Lendner 2020 **[S]**) — [eLife 55092](https://elifesciences.org/articles/55092); exponent tracks selective attention in a modality-specific way (Waschke 2021 **[S]**) — [eLife 70068](https://elifesciences.org/articles/70068v1); theta/beta ratio is largely an exponent proxy (r=0.77) — [eNeuro](https://www.eneuro.org/content/7/6/ENEURO.0192-20.2020)
- Østergaard et al. (2024, *PLoS ONE*): the aperiodic exponent varies with vigilance state "in mice and men"; authors argue vigilance state must be considered when analysing EEG **[S]** — [UMC Utrecht record](https://researchinformation.umcutrecht.nl/en/publications/the-aperiodic-exponent-of-neural-activity-varies-with-vigilance-s/)
- Frelih et al. (eLife, n-back): the aperiodic slope shifts with cognitive state during a working-memory task, and a substantial part of what is usually reported as task-related theta change may be slope change; a steeper slope is read there as possibly indicating stronger engagement **[S]** — [eLife 101071](https://elifesciences.org/articles/101071)
- Go/NoGo: higher exponent (steeper) on NoGo than Go trials and during controlled inhibition; stimulus-induced slope change scaled with attentional demands **[S]** — [Leiden repository](https://scholarlypublications.universiteitleiden.nl/access/item%3A3594370/view)
- Hemmerich et al. (2025, *Front Cogn*): parietal stimulation lowered the 30–45 Hz exponent; baseline aperiodic markers predicted overall vigilance-task performance; effect on the vigilance decrement depended on task demand **[S]** — [Frontiers](https://www.frontiersin.org/journals/cognition/articles/10.3389/fcogn.2025.1677285/full)

### Inferences
- Two opposite readings coexist: "steeper = lower arousal" (sleep/anaesthesia work) and "steeper = more controlled engagement" (n-back, NoGo). The exponent is therefore not a signed focus score by itself; its direction has to be learned per person and per task, like any other feature.
- Its main practical value for the headband is as a de-confounder: express band powers relative to the aperiodic fit so that a slope change is not counted three times (as theta, as beta and as their ratio).
- A fit range of roughly 3–25 Hz avoids the chip's high-pass region and most EMG; the 30–45 Hz range used in arousal papers would measure forehead muscle on this device (earlier notes).

### Gaps
- No study found relating the exponent to probe-caught mind-wandering, reaction-time variability or time-on-task in a vigilance task; a 2026 sleep-deprivation conference paper was seen only as a snippet.
- No single-channel or dry-electrode validation of exponent estimates for attention.

## Q7. Muscle and eye confounds at the forehead

### Takeaway
Forehead muscle tone rises with mental effort and time on task, and blink behaviour differs sharply between task types and between on-task and off-task moments. Both reach a forehead electrode, so a forehead "focus" classifier can be right for non-neural reasons, especially when its classes are different tasks.

### Cited Findings
- Frontalis, corrugator and orbicularis oris EMG rose gradually during a 20-min serial reaction task while performance was stable, read as compensatory effort; in people whose performance declined the rise turned into a fall near the end (Waterink & van Boxtel 1994) **[S]** — [Tilburg record](https://research.tilburguniversity.edu/en/publications/facial-and-jaw-elevator-emg-activity-in-relation-to-changes-in-pe/)
- The same three muscles rose with stepped increases in task load (van Boxtel & Jessurun 1993) **[S]** — [Tilburg record](https://research.tilburguniversity.edu/en/publications/amplitude-and-bilateral-coherency-of-facial-and-jawelevator-emg-a/)
- Corrugator and lateral frontalis EMG were sensitive to workload manipulations in a remotely piloted aircraft task (Mead et al. 2017) **[S]** — [Wright State](https://corescholar.libraries.wright.edu/isap_2017/36)
- Even weak (15% of maximum) frontalis or temporalis contraction produces EMG detectable in scalp EEG; EMG spectra often have peaks in the beta range that mimic EEG beta, and can obscure alpha (Goncharova et al. 2003) **[S]** — [paper PDF](https://www.neurotechcenter.org/sites/default/files/misc/EMG%20contamination%20of%20EEG%20spectral%20and%20topographical%20characteristics.pdf)
- B-Alert's selected features include many bins at 25–40 Hz on a fronto-parietal bipolar channel, and its classes are active task versus passive rest — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf). Neurosity's focus uses 30–44 Hz — [Neurosity docs](https://docs.neurosity.co/docs/api/focus)
- Blink rate depends on task: on a NeuroSky at Fp1 the detected blink measure was 0.15 eyes closed, 0.53 eyes open at rest and 0.87 during simulated driving (units not stated), task effect F(2,40)=36.60, p<.001 — [PMC6630628](https://pmc.ncbi.nlm.nih.gov/articles/PMC6630628/)
- Earlier notes: more blinks during mind-wandering while reading (Smilek 2010, N=15) and during breath counting (Grandchamp 2014, 2 people, also longer blinks and smaller pupil); blink suppression during engaging video (Maffei & Angrilli 2019, N=38); ~17/min at rest versus ~4.5/min reading; blink duration and reopening time rise with sleepiness (Schleicher 2008, N=129) — [Frontiers 2014](https://www.frontiersin.org/articles/10.3389/fpsyg.2014.00031/full)
- Removing ocular components did not change mind-wandering decoding in two within-task, probe-labelled studies: Dhindsa 2019 (84% versus 85%) — [PMC6742406](https://pmc.ncbi.nlm.nih.gov/articles/PMC6742406); Tang & Li 2024 (no significant preprocessing effect), although Fp1/Fp2 were among the most important channels — [PMC11001605](https://pmc.ncbi.nlm.nih.gov/articles/PMC11001605/)
- Authors of a 16-channel difficulty classifier and of the NeuroSky gradCPT study both state that blink and frontalis EMG effects were not ruled out or could themselves index attention (earlier notes) — [PMC6520431](https://pmc.ncbi.nlm.nih.gov/articles/PMC6520431); [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/)

### Inferences
- Expected direction of the confounds: concentrated visual work = fewer blinks + higher frontalis tone → less low-frequency ocular power and more 20–45 Hz power → higher beta/(alpha+theta). This mimics the "engaged" EEG pattern exactly, so task-versus-rest accuracy on a forehead channel cannot be attributed to brain activity without a muscle-free and blink-free test.
- The confound is largest between tasks and smallest within one task: within-task studies lost nothing when eye components were removed. Labelling both classes inside the same task is the main protection.
- Muscle and blink signals are not useless: they are genuine correlates of effort and of low-arousal lapses. The honest design is to report them as separate, named inputs (effort/tension, blink rate and duration) and to state the EEG-only accuracy alongside.
- Frontalis tone can *fall* when performance is collapsing (Waterink & van Boxtel), so "less muscle" is ambiguous between relaxed focus and giving up.

### Gaps
- No study found that quantifies how much frontalis EMG or blinks inflate a forehead EEG focus classifier (accuracy with versus without, same data).
- Veldhuizen et al. 2003 (EMG effort over a simulated workday) seen only in a search summary without a pinned link.
- No data found on blink rate/duration during mind-wandering in screen-based desk work specifically; the reading result (Smilek 2010) is N=15.

## Q8. Output conventions: turning a continuous score into states

### Takeaway
Three conventions dominate: fixed bands on a self-normalising scale (NeuroSky 40–60 neutral; Neurosity >0.3), class posteriors anchored to a personal baseline recorded on a few reference tasks (B-Alert, Muse's one-minute calibration, Emotiv's eyes-open scaling), and within-person relative rules (slope sign, median split, percentile). Decision windows cluster at 5–20 s before a probe for research and 8–40 s for products.

### Cited Findings
- NeuroSky: 1–100 at 1 Hz; fixed guideline bands (1–20, 20–40, 40–60 neutral, 60–80, 80–100) applied to a value the chip itself slowly adapts to the user; 0 when noisy; developers "encouraged to further interpret and adapt these guideline ranges" — [NeuroSky docs](https://developer.neurosky.com/docs/doku.php?id=esenses_tm)
- Neurosity: probability 0–1; "over 0.3 is significant"; demo triggers at >0.5; up to 16 s to initialise — [Neurosity docs](https://docs.neurosity.co/docs/api/focus)
- Emotiv: 0–1 (API) or 0–100 scaled display, one value per 10 s, null when signal is poor; staff advise scaling to an eyes-open baseline — [EmotivPRO docs](https://emotiv.gitbook.io/emotivpro-v3/data-streams/performance-metrics); [forum](https://forum.emotiv.com/?p=651) **[S]**
- Muse: one-minute calibration every session; three states; 1 point per second neutral, 3 per second calm **[S]** — [Muse guide](https://choosemuse.com/pages/starter-guide-muse-2); [Outside](https://www.outsideonline.com/health/wellness/can-headbands-help-you-get-better-meditation/?scope=anon)
- B-Alert: per-second posterior probability for each of four classes; state = highest posterior; class centroids individualised from the person's own baseline tasks; drowsiness = sum of two class probabilities — [Johnson 2011 PDF](https://perso.ensta.fr/~jing-rebecca.li/ecole_dete_france_excellence_files_2017/b-alert_validation_algo.pdf)
- Pope/Freeman closed loop: 40 s baseline, index updated every 2 s, **decision on the sign of the slope**, not on an absolute level — [NASA CR-199249](https://ntrs.nasa.gov/api/citations/19960003237/downloads/19960003237.pdf)
- gradCPT: Gaussian smoothing of |z-scored RT| over 9 trials FWHM (~20 trials ≈ 16 s), within-person median split (earlier notes) — [PMC5857436](https://pmc.ncbi.nlm.nih.gov/articles/PMC5857436)
- Evidence windows used before a probe or event: 20 s with the last 5 s most predictive (Andrillon 2021) — [PMC8241869](https://pmc.ncbi.nlm.nih.gov/articles/PMC8241869/); 5 s (Compton 2023) — [PMC10827903](https://pmc.ncbi.nlm.nih.gov/articles/PMC10827903/); 10 s (Tang & Li 2024; Braboszcz & Delorme 2011) — [PMC11001605](https://pmc.ncbi.nlm.nih.gov/articles/PMC11001605/); 4 s mean of model output (Zhang 2021) — [PMC8156270](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/); alpha rising from ~20 s before a miss (O'Connell 2009) — [PMC6665670](https://pmc.ncbi.nlm.nih.gov/articles/PMC6665670)
- Alert rules: NeuroPilot fires after about 8 consecutive seconds classified inattentive; a 5-person pilot showed higher concentration with feedback (t=5.73, p=.007) — [arXiv 2510.20958](https://arxiv.org/abs/2510.20958). Maskeliūnas 2016 needed 10 consecutive readings and per-user mean ± SD thresholds (earlier notes) — [PMC4806709](https://pmc.ncbi.nlm.nih.gov/articles/PMC4806709/)
- Base rates to calibrate against: on-task about 47–49% of probes in a SART (Andrillon 2021) — [PMC8241869](https://pmc.ncbi.nlm.nih.gov/articles/PMC8241869/); mind-wandering 28% of probes in video learning (Tang & Li 2024) — [PMC11001605](https://pmc.ncbi.nlm.nih.gov/articles/PMC11001605/); about half of probes in a speeded task (Compton 2019) **[S]** — [doi](https://doi.org/10.3758/s13415-019-00745-9)

### Inferences
- No product or study found uses a fixed absolute threshold on an un-normalised EEG quantity. Every scheme normalises to the person first (adaptive scale, personal baseline tasks, or within-session rank), then thresholds.
- Research evidence supports a decision window of roughly 5–20 s; shorter than ~5 s has no support for lapse detection, and the low-arousal signature builds over ~20 s.
- A three-level output (for example calm/neutral/active, or HE/LE/DIS) with a wide neutral band is the norm, and suits a classifier whose per-epoch accuracy is 60–75%: only the tails are called.
- Reported off-task rates of 28–50% under probes give a sanity check: a focus display that shows "unfocused" 5% or 80% of a normal work session is mis-calibrated for most people.
- Slope/relative rules (Pope/Freeman, median split) guarantee state changes even on a uniformly good or bad day; baseline-anchored rules (B-Alert, Muse) do not. A lenient design combines both: relative tails within the session, gated by an absolute floor from a personal baseline.

### Gaps
- Muse's and Emotiv's actual thresholding and scaling rules are undocumented in the sources read.
- No study found comparing fixed, baseline-anchored and percentile thresholds head-to-head for an EEG focus display.
- The adaptation time constant of the NeuroSky Attention value is not published.
