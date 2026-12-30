# XM20 EEG headband toolkit

[![Tests](https://github.com/BenediktusFirstian/xm20/actions/workflows/tests.yml/badge.svg)](https://github.com/BenediktusFirstian/xm20/actions/workflows/tests.yml)

Python tools that read raw EEG from a one-electrode forehead headband, learn what one person's focused and relaxed
states look like, and show their focus level live. The band is the NGTeco x WAGAWAGA XM20 (ZKBrain XMind20). The
toolkit talks to it directly over Bluetooth: no phone app, no pairing, and nothing leaves the computer.

![The viewer on simulated data: raw EEG, frequency bands and a predicted state](documentation/images/viewer.png)

*The viewer, running on simulated data.*

## What it does

- **Reads the band live**: raw EEG at 256 samples a second, with blink, jaw-clench and contact detection.
- **Learns one person's focus**: a 5-minute calibration trains a classifier, tested on whole sessions it has not seen.
- **Uses it**: a live focus display, a drone that flies on focus, and a room that warms its light when focus stays low.
- **Works hands-free**: a held jaw clench switches windows or plays Flappy Bird.
- **Records naps**: a quiet tick you answer until you fall asleep marks the sleep onset without relying on EEG.

## Try it without the band

You need Python 3.11 or newer.

```bash
git clone https://github.com/BenediktusFirstian/xm20.git
cd xm20
pip install -r requirements.txt
python xm20.py viewer --sim
```

`python xm20.py` alone lists every app, and `--sim` runs any app that uses the band on made-up data. `collect --sim`
saves a fake session (marked simulated, and never used for a model) and changes the current user, so start with
the viewer.

## Use it with the band

Close the XNeuro phone app first, because the band accepts one connection at a time. Then:

| Step | Command | What happens |
| --- | --- | --- |
| 1 | `python xm20.py viewer` | Finds the band and shows its signal |
| 2 | `python xm20.py collect` | About 5 minutes of focus and relax blocks, then trains your model |
| 3 | `python xm20.py focus` | Shows your focus level live |

`python xm20app.py` opens a home window that holds the band and starts these and every other app from one place,
several at once.

Repeat step 2 on another day or two: the model usually becomes reliable after two or three sessions. On Windows,
Smart App Control must be off, because it blocks the Bluetooth library.

## How well it works

Measured on one person's five sessions, each scored by a model trained only on the other days:

| | Seconds classified correctly |
| --- | --- |
| This toolkit's model, good contact | about 70% |
| Luck level | 61% |
| The band's own attention score | 52% |

On a weak electrode contact the model falls to luck level. It learns "on a task" against "resting", which is a stand-in
for focus and not a measurement of it. It is not a medical device, and should not be used to grade or monitor anyone.

## How it works

```mermaid
flowchart LR
    band[XM20 band] -->|Bluetooth LE| stream[stream.py<br/>filter, blinks, clenches]
    stream --> features[features.py<br/>nine numbers a second]
    features --> model[focus_model.py<br/>SVM, one per person]
    model --> apps[apps<br/>focus, drone, adapt]
```

Each second of signal becomes nine numbers taken from 3 to 25 Hz, where a forehead electrode sees more brain than eye
or muscle. Every session is re-centred on its own average, which mattered more than the choice of algorithm.

## Documentation

| Read | For |
| --- | --- |
| [Quick guide](guide.md) | Running the apps, and what each file is for |
| [Manual](documentation/MANUAL.md) | Every command and option, the model in detail, troubleshooting |
| [Research](documentation/README.md) | Summaries, reports and notes behind the design |
| [References](documentation/REFERENCES.md) | The papers and datasets, by topic |
| [Device notes](documentation/DEVICE.md) | The band's Bluetooth service and packet format |
| [Changelog](CHANGELOG.md) | What changed in each version |
| [Contributing](CONTRIBUTING.md) | Setting up, testing and committing a change |

## Papers this rests on

The design follows published work, and the [full list](documentation/REFERENCES.md) has 302 entries. The ones that shaped
it most:

| Paper | What it changed here |
| --- | --- |
| [Zhang et al. 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8156270/) | The closest study: one dry forehead electrode and an SVM per person, 73% correct |
| [Whitham et al. 2007](https://pubmed.ncbi.nlm.nih.gov/17574912/) | Above 20 Hz the scalp signal is mostly muscle, so the EEG features stop at 25 Hz |
| [Donoghue et al. 2020](https://doi.org/10.1523/ENEURO.0192-20.2020) | Band ratios mostly follow the spectrum's slope, so the slope is its own feature |
| [Hjorth 1970](<https://doi.org/10.1016/0013-4694(70)90143-4>) | The mobility and complexity features |
| [Pope et al. 1995](<https://doi.org/10.1016/0301-0511(95)05116-3>) | NASA's engagement index, used as one feature |
| [Li et al. 2020](https://doi.org/10.1109/TPAMI.2020.2973153) | Block designs inflate scores, so whole sessions are held out |
| [Jin et al. 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7689771/) | A model trained on task demand does not detect mind-wandering |
| [Westwood et al. 2025](https://pubmed.ncbi.nlm.nih.gov/39661381/) | Neurofeedback did little for ADHD in blinded ratings, so the drone is a display, not a trainer |

It also uses or compares itself with other people's work:
[ezscore-f](https://github.com/coonwg1/ezscore) ([Coon et al. 2025](https://doi.org/10.1101/2025.06.02.657451)),
[SingLEM](https://github.com/ttlabtuat/SingLEM) ([Sukhbaatar et al. 2026](https://doi.org/10.1109/JBHI.2026.3732223)),
[BrainFlow](https://brainflow.org), and two public datasets, [EEGMAT](https://doi.org/10.3390/data4010014) and a
[single-channel workload set](https://doi.org/10.17632/gy4sbnn389).

## Status

Alpha, developed and tested on Windows. The clench switch has only been tried briefly on the band, and
no full nap has been recorded yet.

Recordings and trained models stay in `data/` and `models/` on your computer, and git ignores both.

## Licence

[MIT](LICENSE): use and change it freely, as long as the copyright notice stays with it.
