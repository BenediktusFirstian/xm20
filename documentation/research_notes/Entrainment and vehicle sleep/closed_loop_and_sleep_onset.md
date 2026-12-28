# EEG-guided (closed-loop) sound stimulation for sleep and relaxation, and single-channel forehead detection of sleep onset and drowsiness

Notes compiled 2026-11-16. "Vendor" marks company-funded or company-authored sources. "Search summary" marks a number I took from a search-result summary without opening the paper itself; treat those as needing a check before they are quoted. Arithmetic I did myself is under Inferences, never under Cited Findings.

## 1. Closed-loop auditory stimulation of slow oscillations in deep sleep: effect on slow waves and memory, replication, phase and latency needs, and whether it helps falling asleep

### Takeaway
Timing short pink-noise bursts to the up-phase of slow oscillations reliably makes the EEG slow waves larger, but the memory benefit first reported in 2013 has shrunk to about zero in pooled analyses, and no study shows it helps people fall asleep: every protocol only starts stimulating after stable deep sleep has been detected.

### Cited Findings

**Original result**
- Ngo, Martinetz, Born and Mölle 2013 (Neuron 78(3):545-553) is the founding study; tones were delivered when a slow-oscillation up state was upcoming. — [University of Lübeck record](https://research.uni-luebeck.de/en/publications/auditory-closed-loop-stimulation-of-the-sleep-slow-oscillation-en/)
- The sample was 11 people, each tested on stimulation and sham nights (figure from the press release, not the methods section). — [EurekAlert release](https://www.eurekalert.org/news-releases/488308)
- In-phase stimulation gave about 22 versus 13 more word pairs recalled than sham, and raised slow-oscillation power about 9%; tones aligned to down states did not help memory (search summary of a Neuron commentary). — [ScienceDaily summary](https://sciencedaily.com/releases/2013/04/130411123850.htm)
- Papalambros et al. 2017 (Frontiers in Human Neuroscience): 13 healthy adults aged 60-84, one stimulation night and one sham night, pink-noise pulses timed to the up state by a phase-locked loop; overnight word-pair recall improved more after stimulation and the improvement tracked the slow-wave-activity change. — [PubMed 28337134](https://pubmed.ncbi.nlm.nih.gov/28337134/)

**Changes the EEG (well replicated)**
- Up-state stimulation is described as "the most widely-replicated method" for boosting slow-wave activity; indiscriminate stimulation in NREM has no memory effect (Weigenand 2016). — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- Across the memory studies, stimulation consistently increased slow-oscillation power (effect sizes d about 0.48 to 2.91), but the size of the slow-oscillation change did not explain the variation in memory effects. — [Harlow et al. 2023, Frontiers in Sleep](https://www.frontiersin.org/journals/sleep/articles/10.3389/frsle.2023.1082253/full)
- The effect is self-limiting: the largest slow-wave gains come from the first 1-3 stimuli (Bellesi 2014) and continuous stimulation adds nothing over one or two (Fehér 2021). — [2025/2026 design-notes review, PMC12914948](https://pmc.ncbi.nlm.nih.gov/articles/PMC12914948/)
- Dry-electrode headband at home (vendor study, Debellemanière et al. 2018, Dreem): delta power in the 4 s after the first stimulus rose 43.88% over sham, 11.79% after the second; no loss of the evoked response after 10 nights (28 subjects); 90 home users, 20 lab subjects. The authors could not tell whether the responses were true slow oscillations or just auditory evoked potentials, and measured no memory, sleepiness or sleep-quality outcome. — [Debellemanière et al. 2018, PMC5853451](https://pmc.ncbi.nlm.nih.gov/articles/PMC5853451)
- Older adults at home (Lustenberger et al. 2022, Communications Medicine): 16 analysed of 33 enrolled, age 62-78, double-blind crossover, two weeks stimulation versus two weeks sham; low-frequency slow-wave activity (0.75-1.25 Hz) increased on all seven nights, but responses split into strong and weak responders (strong responders younger, 65.5 versus 73.5 years). — [Lustenberger et al. 2022, PMC9053232](https://pmc.ncbi.nlm.nih.gov/articles/PMC9053232)

**Improves memory or daytime function (weak and declining)**
- Harlow et al. 2023 meta-analysis: 12 studies, 14 effect sizes, 206 subjects; pooled effect on overnight word-pair retention d = 0.14 (95% CI -0.14 to 0.42), not significant; phase-locked studies in non-elderly adults d = 0.23 (95% CI -0.12 to 0.58), not significant. — [Harlow et al. 2023](https://www.frontiersin.org/journals/sleep/articles/10.3389/frsle.2023.1082253/full)
- The effect declines about 0.17 d per year of publication: predicted d = 0.99 in 2013 and d = -0.39 (95% CI -0.73 to -0.05, favouring no stimulation) by 2021; publication year explains 91.8% of between-study heterogeneity. — [Harlow et al. 2023](https://www.frontiersin.org/journals/sleep/articles/10.3389/frsle.2023.1082253/full)
- About 34% of participants (27 of 80 across five studies) reported hearing the sounds, so blinding is doubtful; the word-pair retention difference score has near-zero test-retest reliability (about 0.01). — [Harlow et al. 2023](https://www.frontiersin.org/journals/sleep/articles/10.3389/frsle.2023.1082253/full)
- Wunderlin et al. 2021 meta-analysis: 10 studies, 11 experiments, 177 participants, Hedges g = 0.25, p = 0.07; "effects remain small and ... at trend levels". — [Wunderlin et al. 2021, BORIS](https://boris.unibe.ch/151205)
- Stanyer et al. 2022 meta-analysis reported g = 0.68 for memory in adults under 35 and no effect over 35, but a published error report says effect sizes were mis-extracted and the memory results are therefore incorrect. **The journal retracted this paper in June 2025** ([notice](https://doi.org/10.1111/jsr.70111)). — [Stanyer et al. 2022](https://doi.org/10.1111/jsr.13385); contradicted by [Jané error report](https://matthewbjane.quarto.pub/meta-analysis-error-reports/reports/report-2/report-2.pdf)
- Named non-replications: Henin 2019 (no difference from sham, nap or overnight), Schneider 2020 (adults 49-63), Harrington 2021 (all-male sample), Koo-Poeggel 2022 (nap; word pairs, figure pairs, verbal tasks). — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- Diep et al. 2020 (Sleep 43(1):zsz197): 24 men aged 35-48, double-blind crossover with an automated headband; no group difference on any cognitive outcome; only the higher slow-wave responders showed better verbal fluency and working memory. — [Diep et al. 2020, Austin Health record](https://ahro.austin.org.au/austinjspui/handle/1/22072)
- Lustenberger 2022: sleep quality, sleepiness (KSS) and vigilance (PVT) were not consistently changed; the only consistent subjective change was more negative morning mood under real stimulation (p = 0.021 and 0.011 for the two protocols); REM tended to decrease. — [Lustenberger et al. 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9053232)
- A Capezuti et al. 2022 systematic review of white, pink and multi-audio sound for sleep (34 studies, 1,103 people) found "no strong evidence to support use of auditory stimulation" (search summary). — [Search listing for Capezuti 2022 via Sleep Foundation pink-noise page](https://www.sleepfoundation.org/pink-noise)

**Phase accuracy and latency used**
- Fixed-delay method: tone about 300-500 ms after a detected down-state negative peak; alternatives are a subject-specific delay from the average down-to-up interval (Ngo 2013), online Hilbert phase (Ong 2016) or a phase-locked loop. — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- End-to-end latency (acquisition, processing, audio out) is "typically under 100-150 ms on research systems"; phase-targeting error is "on the order of a few tens of degrees"; whether finer precision improves outcomes is called an open question; no head-to-head human study compares fixed-delay with adaptive phase methods. — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- Dreem dry-electrode headband: target 45° on the rising phase, achieved 45 ± 52° over 7,059 stimulations, all processing on the headband with no radio link during the night. — [Debellemanière et al. 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5853451)
- Most memory studies never reported phase-locking accuracy; only Ong 2016, Leminen 2017 and Papalambros 2017 did. — [Harlow et al. 2023](https://www.frontiersin.org/journals/sleep/articles/10.3389/frsle.2023.1082253/full)

**Does it help falling asleep?**
- Protocols wait for deep sleep before any sound: the Dreem system waits 15 min of stable N3 before the first stimulus and stops 4 h after the first N3; the ETH SleepLoop band needs 10 min of stable NREM (3 min on later periods). — [Debellemanière et al. 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5853451); [Lustenberger et al. 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9053232)
- The 2025 review's sleep-onset section does not list slow-oscillation sound stimulation at all; it lists 0.75 Hz transcranial stimulation (Simons 2024) and personalised tACS (Ayanampudi 2023, n = 25, sleep onset latency down 28%, about 6 min). — [PMC12914948](https://pmc.ncbi.nlm.nih.gov/articles/PMC12914948/)

### Inferences
- "Changes the EEG" is established (many labs, including dry-electrode headbands at home). "Improves memory" is not: the best current pooled estimate is indistinguishable from zero, and "improves how you feel or perform the next day" has essentially no support (one trial even found worse morning mood).
- Slow-oscillation stimulation is a deep-sleep modifier, not a sleep aid. It cannot shorten sleep onset because it is switched off until N3 is established.
- For a feasibility judgement, the realistic claim a slow-oscillation feature could make is "we increased your slow-wave power on the nights it ran", not "you slept or remembered better".

### Gaps
- I did not open the Ngo 2013 full text, so the exact delays, tone level and statistics come from secondary summaries. The n = 11 comes from a press release.
- I found no 2024-2026 meta-analysis that supersedes Harlow 2023; the two 2025 reviews are narrative and cite older positive meta-analytic ranges (g about 0.3-1.1) without re-pooling.
- The Papalambros 2017 phase-accuracy figure and exact recall numbers were not retrieved.
- Whether Diep 2020 used the Philips headband prototype was not confirmed in what I read.

## 2. Alpha-phase-locked sound for falling asleep faster (Elemind / MIT-related work)

### Takeaway
One small, company-funded, unblinded crossover trial (21 analysed of 100 given a headband) found sleep onset about 10 minutes faster with alpha-phase-locked pink noise than with silence; it had no sound-only control, subjective sleep onset did not change, and I found no independent replication.

### Cited Findings

**Bressler et al. 2024, Scientific Reports (vendor: funded by Elemind, four authors are employees)**
- Design: randomised crossover at home, registered NCT05743114; 2-night sham run-in, then 4 nights sham and 4 nights stimulation with a washout; stimulation for 30 min at bedtime. Participants knew their condition because sham was silent recording. — [Bressler et al. 2024, PMC11156862](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Flow: 450 assessed, 100 enrolled and sent a headband, 54 completed, 30 of those excluded for EEG data quality (mainly signal loss) and 3 as good sleepers, leaving 21 analysed (13 women, mean age 34). — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Hardware: a Muse-S Gen-2 fabric band with a custom detachable processor (about 44 g); dry electrodes approximating Fp1, Fpz, Fp2 with over-ear references; 250 Hz, 24-bit, band-pass 2.5-35 Hz; phase estimated on the device itself with an endpoint-corrected Hilbert transform over 7.5-12.5 Hz; phone app over Bluetooth LE only for control. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Stimulus: pink-noise pulses by forehead bone conduction over a rain background 18 dB quieter; one pulse per alpha cycle, each starting at a set phase and ending 90° later (mean pulse 28 ms, about 15,342 pulses per 30 min); onset phase chosen so the auditory P1 (assumed 62.4 ms delay) lands on the alpha trough, individualised to each person's alpha peak frequency. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Reported phase accuracy: onset error 0.5 ± 6.9°, offset error 0.6 ± 14.1°; median phase-locking value 0.59 for onsets and 0.33 for offsets. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Primary outcome (EEG-scored time to first sleep spindle, scorers blind): weekly mean 35.8 ± 17.0 min sham versus 25.3 ± 15.6 min stimulation, a drop of 10.5 ± 15.9 min (about 29%); mixed model p = 0.0019; share asleep within 30 min rose from 50% to 81%; nights with onset over 30 min fell from 50.8% to 26.5%. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Secondary: actigraphy onset about 6 min shorter (p about 0.02) with an order effect (later onset in week 2 regardless of condition); sleep efficiency 82.1% to 85.1%; no change in total sleep time or wake after sleep onset; subjective sleep onset, duration and quality showed no condition effect. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Limitations stated by the authors: small sample after heavy exclusions, no blinding, only 2-hour EEG recordings, a 2.5 Hz high-pass that prevents slow-wave detection, spindle-based onset scoring, and some participants disliked the pink noise. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- A September 2024 author correction fixed misaligned y-axis labels in Figure 5b only. — [Author Correction, PMC11413223](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11413223/)

**Earlier preprint and company claims**
- The 2022 arXiv preprint from the same group says closed-loop phase-locked sound had "not been tested on faster frequency alpha oscillations" because of technical limits, that their on-device endpoint-corrected Hilbert method removes that limit, that alpha responded differently to stimuli at opposite phases, and that sleep onset shortened "for a subset of subjects". — [arXiv 2212.11273](https://arxiv.org/abs/2212.11273)
- A related eNeuro paper found opposing alpha-phase-dependent effects on the auditory evoked response and on alpha oscillations (changes the EEG; search summary). — [eNeuro article](https://www.eneuro.org/node/3806700)
- Company marketing states the product is "clinically shown to work for 76% of study participants"; the paper's own Discussion gives 76.2% of the 21 analysed benefiting relative to sham. — [Elemind blog (vendor)](https://elemindtech.com/blogs/news/why-doesn-t-elemind-work-for-everyone); [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- Trade press notes the headband is sold as a wellness product, not FDA-cleared to diagnose or treat any sleep disorder, at $349 plus an optional app membership, and that the company cites an unpublished internal cross-validation study. — [Sleep Review](https://sleepreviewmag.com/sleep-diagnostics/consumer-sleep-tracking/wearable-sleep-trackers/elemind-headband-promises-sleep-on-demand/)
- The endpoint-corrected Hilbert transform itself has a known bias at the last sample; a January 2026 preprint proposes a calibrated version and design rules linking window length, filter bandwidth and centre-frequency mismatch to residual phase bias. — [Osmers and Kolossa 2026, arXiv 2601.13962](https://arxiv.org/abs/2601.13962)

### Inferences
- The control was silence, so the trial cannot separate "sound timed to alpha phase" from "30 minutes of pink noise over rain at bedtime" or from expectation. The Harlow recommendation of a random-phase sound placebo applies here just as much. A random-phase sound arm is the missing experiment.
- The tiny onset error (0.5 ± 6.9°) is almost certainly measured against the device's own real-time phase estimate; the phase-locking value of 0.59 against offline phase corresponds to a circular spread of roughly 59° (using SD = sqrt(-2 ln R)), and 0.33 to roughly 85°. So even purpose-built on-device hardware achieves only moderate true alpha phase locking at the forehead.
- 30 of 54 completers were dropped for forehead dry-electrode signal loss. That is the same class of hardware as the requester's band and is a direct warning about usable-night rates.
- The effect is "objective onset by spindle timing"; people did not report falling asleep faster. That weakens any user-facing claim.

### Gaps
- No independent replication, and no published critique in a journal, was found. Absence in my searches is not proof none exists.
- The paper does not state the device's processing latency in milliseconds.
- I could not confirm company funding status, current sales status, or the content of later independent hands-on reviews (2025-2026) beyond headlines.
- The company's "five clinical studies" claim (press material) was not traced to papers.

## 3. Consumer and research headbands: validation, what they stimulate and when, and commercial fate

### Takeaway
Every headband that showed phase-locked stimulation works does the timing on the device, not over a radio link; the peer-reviewed evidence is mostly "EEG changes" from vendor-funded studies, and the two best-known consumer products (Dreem, Philips) left or shrank from the consumer market.

### Cited Findings
- **Dreem (Rythm)**: five dry fabric sensors (Fp1, Fp2 referenced to mastoids), 250 Hz, bone-conduction pink noise (two 50 ms pulses at 40 dB per train) on the rising slow-oscillation phase in N3; automatic N3 detection sensitivity 0.70, specificity 0.90, accuracy 0.84 against lab scoring; vendor-funded, seven authors employees. — [Debellemanière et al. 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5853451)
- Dreem sleep staging against polysomnography (Arnal et al. 2020, Sleep): overall accuracy 83.5 ± 6.4% versus 86.4 ± 8.0% for five human scorers. — [PubMed 32433768](https://pubmed.ncbi.nlm.nih.gov/32433768/)
- Dreem commercial fate: Beacon Biosignals bought Dreem's R&D business in July 2023; the successor Dreem 3S got FDA 510(k) clearance in 2023 and is positioned for clinical research, not consumer sale. — [MassDevice](https://www.massdevice.com/beacon-biosignals-fda-wearable-sleep-monitor/); [MedTech Dive](https://www.medtechdive.com/news/beacon-biosignals-fda-clearance-sleep-tracking-headband/693901/)
- Some former owners report the consumer app was shut down and their headbands stopped working (user reviews, low reliability). — [Trustpilot](https://ca.trustpilot.com/review/www.dreem.com)
- Dreem 2 is still used as a research stimulator: a 2-week open-label home study of closed-loop sound in 15 older adults with Alzheimer's disease was published in 2025 (search summary). — [Maastricht University record](https://cris.maastrichtuniversity.nl/en/publications/acoustic-stimulation-to-improve-slow-wave-sleep-in-alzheimers-dis/)
- **Philips SmartSleep Deep Sleep Headband**: closed-loop tones during detected deep sleep; the Philips white paper reports a significant slow-wave-activity increase versus sham and a brochure gives an average 6.8% increase (vendor). — [Philips white paper (vendor)](https://images.philips.com/is/content/PhilipsConsumer/Campaigns/HC20140401_DG/Documents/smartsleep-whitepaper.pdf)
- Independent-site trials using SmartSleep are registered as completed (NCT04611828, adults 30-49, three stimulation protocols versus sham; NCT05146427, two weeks at home with sham). — [ClinicalTrials.gov NCT04611828](https://clinicaltrials.gov/study/NCT04611828)
- Philips status: some SmartSleep models and accessories are listed "no longer available" on Philips pages (US charger HH1602, German large Headband 2), while other headband documents dated 2025 still circulate; I found no formal discontinuation announcement. — [Philips US product page](https://www.usa.philips.com/c-p/HH1602_00/.html); [Philips DE product page](https://www.philips.de/c-p/HH1607_03/-)
- **ETH Zurich SleepLoop (MHSL-SleepBand v2)**: research device, single channel Fpz-A2 with self-applied adhesive (wet) electrodes, 250 Hz, on-device phase-locked loop targeting 45°, 50 ms pink noise at 46-60 dB through earphones. — [Lustenberger et al. 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9053232)
- A further SleepLoop trial in older adults at home (NCT06669546) is registered with planned completion December 2028, so no results yet (search summary). — [Trial listing](https://www.syfrah.com/trial/NCT06669546)
- **Muse S (InteraXon)**: Lanthier et al. 2026 (SLEEP Advances): 56 adults, one lab night with simultaneous polysomnography, usable data in 47; automated staging kappa 0.76, per-stage accuracy 88-96%. InteraXon supplied devices but did not fund it (per company page). — [Lanthier et al. 2026, ÉTS repository](https://espace2.etsmtl.ca/id/eprint/33349/)
- Muse S per-stage agreement from the 2024 conference abstract: wake kappa 0.84 but N1 only kappa 0.41 (0.33 in sleep apnoea). — [SLEEP 2024 abstract 1119](https://www.citedrive.com/en/discovery/1119-validation-of-a-portable-sleep-electroencephalography-device-in-good-sleepers-and-people-with-sleep-apnea/)
- Muse's sleep features are staging, audio and a "Smart Wakeup" alarm backed only by the company's internal data (about 6,200 nights from about 1,150 users); I found no peer-reviewed phase-locked stimulation result for Muse hardware running its own firmware. — [Muse blog (vendor)](https://choosemuse.com/blogs/news/smart-wakeup-how-muse-wakes-you-when-your-brain-is-ready)
- **Elemind**: see section 2; one vendor-funded trial of alpha-phase sound for sleep onset; sold at $349 as a wellness device. — [Sleep Review](https://sleepreviewmag.com/sleep-diagnostics/consumer-sleep-tracking/wearable-sleep-trackers/elemind-headband-promises-sleep-on-demand/)
- **Earable**: a 2022 arXiv preprint (883 studies, 377 subjects) claims closed-loop audio cut sleep-onset latency by 24.1 ± 0.1 min and staging agreement of 87.8%; the abstract does not describe the control condition or what the audio is locked to, and I found no journal version. — [arXiv 2211.02592](https://arxiv.org/abs/2211.02592)
- **ZMax (Hypnodyne)** headband: a preprint in 26 healthy adults used a model that predicts slow-oscillation phase 24-34 ms ahead; a late-2026 preprint reports phase-targeted sound in a three-week unsupervised home protocol in maintenance insomnia as feasible (both search summaries, preprints). — [Preprint review page](https://www.themoonlight.io/review/biorxiv/deepening-sleep-using-an-eeg-wearable-featuring-modeling-based-closed-loop-neurostimulation); [Preprints.org 202610.1130](https://www.preprints.org/manuscript/202610.1130)

### Inferences
- The pattern across Dreem, SleepLoop and Elemind is the same architecture: EEG sampled, phase estimated and sound triggered inside the headband, with the phone only for control. None relied on streaming raw EEG to a computer and sending audio back over Bluetooth.
- Commercially, slow-oscillation stimulation has not sustained a consumer product: Dreem moved to clinical research, Philips appears to be winding the line down. Sleep-onset help (Elemind) and plain staging plus audio (Muse) are what remain on sale.
- Even on these purpose-built bands, light sleep (N1) is the weakest stage, which is exactly the stage a sleep-onset feature depends on.

### Gaps
- No authoritative statement of Philips discontinuation or of Dreem's consumer shutdown date was found (one blog says 2021, the acquisition was 2023).
- Outcome data for the completed SmartSleep trials (NCT04611828, NCT05146427) were not located.
- I could not open the ZMax preprints, so their phase accuracy and data-loss numbers are missing.

## 4. Is phase-locked stimulation feasible with 150-300 ms of jittery total delay?

### Takeaway
Published systems keep the whole loop under about 100-150 ms and run it on the device; a 150-300 ms loop with tens of milliseconds of jitter is plausibly workable for 1 Hz slow oscillations using phase prediction, but not for 10 Hz alpha, where the same delay spans several cycles and the jitter alone is about a third of a cycle.

### Cited Findings
- Research systems: end-to-end latency "typically under 100-150 ms"; a recommended turnaround target for EEG-driven sound is under a fifth of a second; phase error for slow oscillations is "a few tens of degrees". — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full); [PMC12914948](https://pmc.ncbi.nlm.nih.gov/articles/PMC12914948/)
- Slow-oscillation timing is forgiving: down states last about 50-100 ms and up states usually exceed about 400 ms; the classic rule fires 300-500 ms after the detected negative peak. — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- A dry-electrode on-device system achieved 45 ± 52° around its target on slow oscillations. — [Debellemanière et al. 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5853451)
- A home pilot compensated for hardware delay by triggering each tone about 45° early, "equivalent to about 150 ms during a 0.85-Hz slow oscillation" (preprint, search summary). — [Xi et al. 2023, medRxiv](https://medrxiv.org/content/10.1101/2023.07.02.23292083.full.pdf)
- Benchmark of real-time slow-wave phase trackers on 324 recordings (older adults and Parkinson's patients): an amplitude threshold, a phase-locked loop and a phase vocoder all put more than 70% of triggers in the up-phase; accuracy drops at low amplitude (20-60 µV range tested) and when slow-wave frequency drifts; the phase vocoder coped best. — [Ferster et al. 2022, arXiv 2203.02354](https://arxiv.org/abs/2203.02354)
- Re-streamed human EEG tests favoured a simple fixed-step rule over a phase-locked loop for reliability (Piorecky 2021). — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- Alpha-band phase is much harder. With a laboratory system and 132 people, causal (real-time) phase error for the 8-14 Hz sensorimotor rhythm had a median circular deviation of about 20-50° in the highest-amplitude quartile and about 70-100° in the lowest; error depends strongly on signal-to-noise ratio and instantaneous amplitude, and the authors say phase is only meaningfully estimable when the oscillation stands clear of noise (about 9 dB or more in synthetic tests). — [Zrenner et al. 2020, NeuroImage, PMC7284312](https://pmc.ncbi.nlm.nih.gov/articles/PMC7284312/)
- The one headband that did alpha phase-locking ran the estimator on-device at 250 Hz and still reported phase-locking values of 0.59 (onset) and 0.33 (offset). — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)
- A student prototype that streamed EEG over Bluetooth LE reported audio latency "near 120 ms" against a 200 ms requirement and ±50 ms accuracy target; this is a course project, not a validated measurement. — [University of Illinois ECE445 project report](https://courses.physics.illinois.edu/ece445/getfile.asp?id=25272)

### Inferences
- Arithmetic for the requester's hardware. One packet of about 20 samples at 256 Hz is about 78 ms of signal, so the oldest sample in each packet is already about 78 ms old on arrival before any radio or audio delay. At 10 Hz, 1 ms is 3.6° of phase; at 1 Hz, 1 ms is 0.36°.
  - Alpha (10 Hz, 100 ms period): a 150-300 ms loop is 1.5-3 full cycles. Uncontrolled jitter of ±30 ms is ±108°. Forward-predicting 250 ms with a 0.5 Hz error in the assumed alpha frequency adds 45°. Frontal alpha is weak, so the low-amplitude regime of Zrenner 2020 (70-100° error even with zero delay) applies. Net: effectively random phase. Not feasible.
  - Slow oscillation (0.85-1 Hz, about 1,000-1,180 ms period): 250 ms is about 76-90° and can be compensated by triggering early or by the fixed-delay rule (a 150-300 ms system delay fits inside the 300-500 ms wait after the negative peak). Jitter of ±30 ms is about ±11°, small beside the ±52° that a shipping on-device system achieved. Plausibly feasible if the mean audio latency is measured and stable within a session.
- The practical blockers for slow-oscillation targeting are elsewhere: it needs reliable N3 detection from one dry forehead channel, a signal chain that passes 0.5-1 Hz cleanly (the Elemind prototype's 2.5 Hz high-pass ruled this out), sound that does not wake the wearer, all-night electrode contact, and Bluetooth audio whose latency does not change when the headphones re-buffer. Eye movements are less of a concern in N3 because they are largely absent then, and slow oscillations are largest frontally, which favours a forehead site.
- Even if the timing works, section 1 says the pay-off is larger slow waves, not a demonstrated benefit to sleep or memory.
- For alpha, the only delay-tolerant options are those that do not need phase: state-triggered or open-loop audio (section 5).

### Gaps
- I found no peer-reviewed system that streams EEG to a computer or phone and returns phase-locked audio over Bluetooth headphones, and no paper reporting loop latency and jitter together for a consumer Bluetooth chain. The feasibility statement for slow oscillations is therefore an inference, not a demonstrated result.
- No published "phase error versus loop delay" curve for alpha or slow oscillations was found.
- Bluetooth headphone latency drift within a session (re-buffering, codec changes) is not covered by any source I found; it would have to be measured on the actual device.
- The 2026 Journal of Neural Engineering CLAS-hdEEG platform reportedly gives a mean detection-to-stimulation latency, but the number was cut off in my results.

## 5. Open-loop and state-triggered alternatives that need no timing

### Takeaway
Plain audio at bedtime has modest, mostly subjective support (music improves self-rated sleep quality; objective sleep-onset effects are absent or uncertain, and continuous noise is rated very low quality evidence); I found no controlled evidence for audio that adapts to detected state or switches off at detected sleep onset, so those are reasonable design choices without proof.

### Cited Findings
- Music for insomnia, Cochrane review (Jespersen et al. 2022): 13 studies, 1,007 participants; moderate-certainty evidence of a large improvement in self-rated sleep quality versus no treatment; low-certainty evidence that it may reduce sleep-onset problems; in the three trials with polysomnography (136 participants) music had no effect on sleep-onset latency, total sleep time, interruptions or efficiency; no adverse effects reported; participants were not blind. — [Cochrane CD010459](https://www.cochrane.org/CD010459/SLEEP_music-for-insomnia-adults); [PubMed 36000763](https://pubmed.ncbi.nlm.nih.gov/36000763/)
- Continuous white or broadband noise (Riedy, Smith, Rocha and Basner 2021, Sleep Medicine Reviews; 38 studies): quality of evidence that continuous noise improves sleep is very low by GRADE; some evidence of shorter time to fall asleep, at least one study showing more disrupted sleep, and a caution about hearing. — [PubMed 33007706](https://www.pubmed.gov/33007706/); [Sleep Review coverage](https://sleepreviewmag.com/sleep-health/white-noise-sleep-aid-scientists/)
- White, pink and multi-audio stimulation (Capezuti et al. 2022, 34 studies, 1,103 people): no strong evidence to support use (search summary). — [Sleep Foundation pink-noise page citing the review](https://www.sleepfoundation.org/pink-noise)
- Sound during sleep is audible to many sleepers: about 34% of participants in closed-loop studies reported hearing the bursts. — [Harlow et al. 2023](https://www.frontiersin.org/journals/sleep/articles/10.3389/frsle.2023.1082253/full)
- Closed-loop systems build in state-triggered silence: pause 30 s if movement or alpha appears within 6 s of a stimulus, withhold sound for 3 min after a large movement, adapt volume between 46 and 60 dB. — [Debellemanière et al. 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5853451); [Lustenberger et al. 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9053232)
- Design heuristics from the 2025 review: titrate volume per person starting about 10-20 dB above threshold, duty-cycle stimulation 3-5 min on and off. — [Frontiers in Neuroscience 2025 review](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2025.1682450/full)
- Feedback approaches for sleep onset are mixed: breath-based biofeedback "suggested to hold promise" (de Zambotti 2019); neurofeedback showed no or negative effect on sleep-quality scores (Recio-Rodriguez 2024); skin-temperature biofeedback improved insomnia severity in 40 people (Ypsilanti 2025). — [PMC12914948](https://pmc.ncbi.nlm.nih.gov/articles/PMC12914948/)
- In the alpha-phase trial the comparison was sound versus silence, so its roughly 10-minute objective gain is an upper bound on what phase-locking adds over un-timed pink noise plus rain. — [Bressler et al. 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11156862/)

### Inferences
- The defensible no-timing design is: pleasant audio the user chooses, fade it as drowsiness markers accumulate, and stop it once sleep is detected, because audio continuing into sleep has no shown benefit and some risk of disturbing sleep (noise review; a third of sleepers hear bursts). This is argued from indirect evidence, not from a trial of that design.
- Any benefit is likely to be on how the user feels about falling asleep (music evidence is subjective), not on measured sleep-onset latency.
- State-triggered logic only needs seconds-scale accuracy, so 150-300 ms delay and packet jitter are irrelevant to it.

### Gaps
- No randomised trial was found of (a) audio that fades or slows with detected drowsiness, (b) audio that turns off at EEG-detected sleep onset versus a fixed timer versus all-night play, or (c) tempo-slowing audio. My one targeted search returned only app how-to pages.
- Binaural beats and slow-paced breathing audio were not searched in this pass.
- I did not open the Capezuti 2022 or Riedy 2021 full texts; their numbers come from abstracts and coverage.

## 6. Sleep-onset and drowsiness markers on one frontal channel

### Takeaway
On a forehead channel the usable sleep-onset signs are rising theta/delta and a steepening spectral slope rather than alpha dropout, which is unreliable even at the back of the head; published single-channel frontal results are about 87% for sleep-onset detection in one small headband study, wake-versus-sleep kappa about 0.84 for a dry forehead band, but only fair agreement for N1 (kappa about 0.4) and about 66-73% for dry Fp1 drowsiness classification.

### Cited Findings

**Alpha dropout versus theta/delta rise**
- Prerau et al. 2014 (PLOS Computational Biology): 9 subjects, 16 nights, behavioural squeeze task plus EEG (power taken from 8 occipital channels; bands delta 0.5-5, theta 5-8, alpha 8-12 Hz). In 2 of 9 subjects alpha fell up to about 5 minutes before theta/delta rose, and correct responses continued through that gap: "loss of alpha power, while necessary, is not sufficient for the loss of behavioral responses"; correct responses never coincided with strong delta/theta. — [Prerau et al. 2014](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003866)
- The continuous "wake probability" model fit behaviour far better than any instantaneous definition (first N1 epoch, first N2 epoch, first 3 or 10 NREM epochs), at 99.99% confidence or better. — [Prerau et al. 2014](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003866)
- Topography: during the transition, sites near the midline show theta increases and alpha decreases, with posterior alpha continuing to decline later (1995 study); theta spreads mainly in frontocentral areas while alpha activity actually grows at anterior sites as sleep deepens. — [Wright, Badia and Wauquier 1995 (typeset copy)](https://typeset.io/pdf/topographical-and-temporal-patterns-of-brain-activity-during-5dwvmh8ob8.pdf); [Gorgoni et al. 2021 (Sapienza repository)](https://iris.uniroma1.it/retrieve/e383532c-f84c-15e8-e053-a505fe0a3de9/Gorgoni_Regional-EEG-pattern_2021.pdf)
- In sleep-deprived participants alpha predominated before sleep onset and theta after. — [Frontiers in Neuroscience 2019](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2019.00312/pdf)
- The Hori nine-stage scheme describes the transition as progressing through the emergence of theta and vertex sharp waves; reaction times lengthen as Hori stage advances. — [Ogilvie, "The process of falling asleep", PubMed 12530990](https://pubmed.ncbi.nlm.nih.gov/12530990/); [Korean stage-1 detection paper](https://koreascience.kr/article/JAKO200315750718633.pdf)
- Hori-based automatic stage-1 scoring agreed 79.3% with manual scoring in a 7-subject study. — [Korean stage-1 detection paper](https://koreascience.kr/article/JAKO200315750718633.pdf)

**Spectral slope (aperiodic exponent)**
- Lendner et al. 2020 (eLife): the 30-45 Hz slope in scalp EEG was -1.87 ± 0.18 at rest, -3.67 ± 0.10 in N2, -3.46 ± 0.16 in N3 and -4.73 ± 0.23 in REM (n = 14 with a rest baseline; 20 full-night scalp recordings). The effect was present at all electrodes and peaked at frontal sites F3, Fz, F4. — [Lendner et al. 2020, PMC7394547](https://pmc.ncbi.nlm.nih.gov/articles/PMC7394547)
- Classification with the slope alone: wake versus REM 76.3%, wake versus N3 73.1% (slow-wave power 82.1%), three-way 58.1%; absolute slope values overlap between people though within-person decreases are consistent; forehead and scalp muscle activity overlaps 30-45 Hz and was not fully excluded as a confound. — [Lendner et al. 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7394547)
- Aperiodic activity distinguishes wake from sleep regardless of age (developmental study); a study of the quiet-wake to light-sleep transition found fronto-central theta increase and steepening of aperiodic slope and offset, preserved even where alpha rhythms were disrupted (search summaries; I could not confirm which returned link is the second study). — [Favaro et al. 2023, Padua repository](https://www.research.unipd.it/bitstream/11577/3495876/2/Favaro_2023.pdf); [Sleep Medicine 2024 article, L'Aquila repository](https://ricerca.univaq.it/bitstream/11697/243359/2/1-s2.0-S1389945724002521-main.pdf)

**Slow eye movements and blinks**
- Slow eye movements are described as a reliable physiological marker of sleep onset, usually accompanied by alpha attenuation; they have been detected automatically from the electro-oculogram with spectral and shape features. — [Cona et al., automatic slow-eye-movement detection](https://www.scitepress.org/Papers/2013/45513); [PubMed 39877998](https://pubmed.ncbi.nlm.nih.gov/39877998/)
- An eye-channel-only method flags sleep onset when a blink index drops below a threshold while a slow-eye-movement index rises above another, and agreed well with a maintenance-of-wakefulness test (search summary). — [Chung Shan Medical Journal paper](https://ir.csmu.edu.tw:8080/bitstream/310902500/19173/2/(2%E6%A0%A1)%E4%B8%AD%E5%B1%B1%E9%9B%9C%E8%AA%8C28-2%E5%85%A7%E9%A0%81%2027-32%20(1).pdf)
- Blink number and blink duration increase before driving errors, and slow eyelid closure is called a reliable estimate of drowsiness level (search summary of a review). — [Czech Technical University review](https://ojs.cvut.cz/ojs/index.php/APP/article/download/4011/4582/11274)

**Reported accuracies, frontal single channel**
- Single frontal electrode in a wireless headband, theta/alpha power ratio with a rule-based engine on slow waves: 87.5% accuracy for sleep-onset detection (IEEE EMBC 2014; sample size and electrode type not verified). — [Zhang et al. 2014, IEEE Xplore](https://ieeexplore.ieee.org/document/6944071); [Singapore Institute of Technology record](https://irr.singaporetech.edu.sg/articles/conference_contribution/Automatic_sleep_onset_detection_using_single_EEG_sensor/24305101)
- Dry forehead band (Muse S) against polysomnography: wake kappa 0.84, N1 kappa 0.41, overall kappa 0.76; 9 of 56 recordings lacked good-quality data. — [SLEEP 2024 abstract](https://www.citedrive.com/en/discovery/1119-validation-of-a-portable-sleep-electroencephalography-device-in-good-sleepers-and-people-with-sleep-apnea/); [Lanthier et al. 2026](https://espace2.etsmtl.ca/id/eprint/33349/)
- Dry frontal Dreem band: overall staging accuracy 83.5%; N1 is the weakest stage (per-stage N1 figure of about 48-56% appears only in secondary sources). — [PubMed 32433768](https://pubmed.ncbi.nlm.nih.gov/32433768/)
- Automatic scoring from a single Fp1-Fp2 derivation in 29 healthy adults was judged useful for sleep architecture (Popovic et al.; search summary). — [PMC4156826](https://pmc.ncbi.nlm.nih.gov/articles/PMC4156826)
- Dry single-channel in-ear electrode, awake versus asleep: 90.5% with leave-one-subject-out testing, 11 participants (2025 preprint; not forehead). — [arXiv 2509.07896](https://arxiv.org/html/2509.07896v2)
- Dry textile forehead electrodes show typical sleep-stage EEG features but are susceptible to movement artefacts; flat dry electrodes show more sweat artefacts than gel ones (search summaries). — [Frontiers in Neuroscience 2020](https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2020.00586/pdf)
- Drowsiness (not sleep) from a consumer dry Fp1-earlobe headset over Bluetooth, 512 Hz (Ogino and Mitsukura 2018, Sensors): 29 adults, labels from self-rated sleepiness, SVM on selected spectral bands: 72.7% accuracy in 10-fold cross-validation (sensitivity 88.7%, specificity 45.2%) and 66.1% leave-one-subject-out (specificity 32.2%). The authors judge about 70% insufficient for safety uses and note the prefrontal site reflects sleepiness weakly. — [Ogino and Mitsukura 2018, PMC6308812](https://pmc.ncbi.nlm.nih.gov/articles/PMC6308812/)
- A 2025 Frontiers paper notes limited research on few-channel forehead fatigue detection; a six-electrode set including Fp1 reached 90% for drowsy and 80% for attentive states (search summary). — [Frontiers in Neuroscience 2025](https://www.frontiersin.org/articles/10.3389/fnins.2025.1567146/full)
- Microsleep episodes (1-15 s of theta dominance with eyes mostly closed) were detected with feature-based machine learning in which theta/(alpha+beta) was among the most relevant features, but scoring and features used occipital derivations. — [Skorucak et al. 2019, Bern repository](https://boris.unibe.ch/134859/1/Skorucak%2C%202019%2C%20Automatic%20detection%20of%20microsleep%20episodes.pdf)

### Inferences
- For a forehead channel with weak alpha, "alpha dropout" should not be the trigger: it is the earliest and least specific sign even occipitally (2 of 9 people kept responding for minutes after it), and anterior alpha can rise rather than fall. A graded score built on theta/delta rise, slope steepening, loss of blinks and appearance of slow drifts fits the evidence better than a single threshold, and matches the finding that sleep onset is a continuous process.
- Eye-movement contamination is a feature here, not only a nuisance: blink disappearance and slow 0.1-1 Hz drifts are themselves onset markers. The catch is that delta/theta power on a forehead channel will be inflated by the same slow eye movements, so "delta rose" at the forehead partly means "slow eye movements started". Both point the same way at sleep onset, but the band powers should not be read as cortical.
- Slow eye movements are mainly horizontal; a single forehead channel referenced near the midline or to an ear will see them less strongly than a left-right pair would. Whether the requester's montage shows them is something to test on real recordings, not assume.
- The spectral slope is attractive (peaks frontally, needs no alpha) but its 30-45 Hz band is where forehead muscle and contact noise live, so it needs the muscle and contact checks before it is trusted, and it should be used as a within-person change, not an absolute value.
- Realistic expectations: clear wake versus established sleep is achievable on a dry forehead channel (kappa about 0.8); the first minutes of drowsiness and N1 are not (kappa about 0.4, and about 66% across people for drowsiness with half the alert samples misclassified). A sleep-onset feature should therefore act on sustained evidence over tens of seconds to minutes and tolerate being late.
- Spindles and K-complexes (N2) are probably the most trustworthy "definitely asleep" confirmation on a frontal channel, since the alpha-phase trial itself scored onset by the first spindle on Fp electrodes.

### Gaps
- No study was found that quantifies slow eye movements as slow drifts specifically at Fp sites on a single dry channel, or reports detection accuracy for them there.
- No source retrieved gives the visibility or detection rate of vertex waves, spindles or K-complexes at Fp sites with dry electrodes; the claim that spindles are scoreable on Fp dry electrodes rests on the alpha-phase trial using them as its outcome.
- Accuracy for theta/alpha and (theta+alpha)/beta ratios specifically on a forehead channel was not found beyond the one 87.5% conference result; the (theta+alpha)/beta ratio literature (driver fatigue) was not opened.
- The Zhang 2014 paper's sample size, ground-truth definition and detection delay could not be read (PDF text not extractable here).
- Blink-rate and blink-duration thresholds (numbers) for drowsiness were not retrieved from a primary source.

## 7. Drowsiness and microsleep during work: which countermeasures work, and timing a nap with EEG

### Takeaway
The best-supported response to detected drowsiness is a short nap of about 10 minutes of actual sleep (benefit within minutes, lasting up to about 2.5 hours, no measurable grogginess) and caffeine; alerting sounds, brighter or bluer light and micro-breaks have small or low-certainty effects, and no controlled trial was found showing that an EEG-timed nap alarm beats a plain timer.

### Cited Findings
- Brooks and Lack 2006 (Sleep): after about 5 h of night sleep, afternoon naps of 5, 10, 20 and 30 minutes of sleep versus no nap, tested for 3 h afterwards. The 10-minute nap gave the greatest immediate improvement in alertness and cognitive performance, lasting up to 155 min; 20-minute nap benefits emerged 35 min after waking and lasted up to 125 min; the 30-minute nap produced sleep inertia (impaired alertness right after waking) before recovering. — [PubMed 16796222](https://pubmed.ncbi.nlm.nih.gov/16796222/)
- At night the picture is weaker: a 10-minute (but not 30-minute) night-time nap had minimal sleep inertia, but was less effective than a daytime 10-minute nap. — [Hilditch et al. 2016, PMC4763354](https://pmc.ncbi.nlm.nih.gov/articles/PMC4763354)
- NHTSA/NCSDR expert panel: a short nap (about 15-20 minutes) and caffeine equivalent to two cups of coffee each make a short-term difference to alertness; caffeine is not a substitute for sleep. — [NCSDR/NHTSA Expert Panel on Driver Fatigue and Sleepiness](https://webarchive.library.unt.edu/eot2008/20090118093134/http:/www.nhtsa.dot.gov/people/injury/drowsy_driving1/drowsy.html)
- Common tricks such as opening a window or turning up the radio are reported as not effective against drowsiness (search summary of driver-fatigue reviews). — [NORC countermeasures review](https://norc.org/research/projects/countermeasures-to-reduce-drowsy-driving.html)
- NORC's 2023 review concludes countermeasures need further research to establish effectiveness against drowsy driving. — [NORC countermeasures review](https://norc.org/research/projects/countermeasures-to-reduce-drowsy-driving.html)
- Alerting sounds: in a 2000 vigilance-task study, performance improved after alerting sounds while it kept declining under comparison sounds or silence (single older study, search summary). — [Auditory Countermeasures to Drowsiness in Applied Settings](https://www.sciencegate.app/document/10.1177/154193120004402263)
- Light: the Cochrane review of workplace lighting for daytime workers found high colour-temperature light may improve alertness versus standard lighting, and individually applied blue-enriched light improved alertness and mood in one trial; evidence rated very low quality. — [Cochrane CD012243](https://www.cochrane.org/evidence/CD012243_workplace-lighting-improving-alertness-and-mood-daytime-workers)
- Micro-breaks: a 2022 meta-analysis of 22 studies found small effects on vigour (d = 0.36) and fatigue (d = 0.35); the effect on performance was not significant overall, with longer breaks giving more performance benefit. — [Albulescu et al. 2022, PLOS ONE, PMC9432722](https://pmc.ncbi.nlm.nih.gov/articles/PMC9432722/)
- Waking from deep sleep is what causes grogginess: in a 45-minute afternoon nap study with awakenings from N2 (14 people) or N3 (20 people), raised delta power 5 minutes after waking was proposed as a signature of sleep inertia, which persisted for several minutes. — [Physics World report of the Lyon EEG-fMRI study](https://physicsworld.com/a/simultaneous-eeg-and-fmri-measure-sleep-inertia/)
- Self-awakening from stage 2: spindle-band power fell gradually before awakening under self-awakening conditions (Ikeda and Hayashi 2008). — [Sleep and Biological Rhythms 2008](https://link.springer.com/article/10.1111/j.1479-8425.2008.00366.x)
- EEG-timed wake-up exists commercially (Muse "Smart Wakeup" with nap windows), supported only by the company's internal data from about 6,200 nights and about 1,150 users. — [Muse blog (vendor)](https://choosemuse.com/blogs/news/smart-wakeup-how-muse-wakes-you-when-your-brain-is-ready)
- Detection side: dry Fp1 drowsiness classification is about 66-73% accurate with poor specificity (many alert periods flagged as drowsy), judged insufficient for safety-critical use. — [Ogino and Mitsukura 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC6308812/)

### Inferences
- A defensible EEG nap timer: start the clock at detected sleep onset rather than at lying down (the 10-minute result is 10 minutes of sleep, not 10 minutes in bed), wake at about 10 minutes of sleep, and wake earlier if sustained high-amplitude slow waves appear, with a hard cap near 20 minutes. This follows from the nap-length and inertia findings; it has not itself been tested against a simple timer.
- Because detecting sleep onset is the hard part (section 6), a practical fallback is to allow a fixed settling time and cap total time in bed at about 20-25 minutes, using EEG only to shorten the nap when sleep clearly came early or slow waves appear.
- Slow waves in N3 are large (tens to over 75 µV) and frontal, so "wake before deep sleep" is one of the easier detections for a forehead channel, easier than detecting N1.
- With drowsiness detection specificity as low as 32-45% across people, any alerting response should be mild and cheap to ignore (a prompt to take a break or nap), not an alarm; frequent false alarms would train the user to dismiss it.
- Alerting sound and bright or blue light have, at best, short-lived and low-certainty benefit; they are stopgaps, and the evidence ranks nap and caffeine above them.

### Gaps
- No controlled trial was found comparing an EEG-triggered nap alarm with a fixed timer on sleep inertia or performance.
- No source was found on what to do specifically after detected microsleeps at a desk (as opposed to driving), or on the effectiveness of break prompts triggered by EEG.
- Caffeine dose and timing studies (including caffeine followed by a nap) were not opened; the combined approach is described in sources as a suggestion, not a settled finding.
- The alerting-sound evidence is a single 2000 study retrieved only as an abstract; no meta-analysis of auditory alerting on the vigilance decrement was found.
- Brooks and Lack's sample size was not retrieved.
