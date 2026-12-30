# Changelog

The version is `__version__` in `xm20/__init__.py`.

## Unreleased

### Added

- Clench switch (`switch`): hold a jaw clench for 0.5 to 2.5 s to press Ctrl+Tab or other keys.
- Band sharing (`hub`): several apps can read one band at the same time.
- One colour scheme for every window, the deep indigo and purple of the band's phone app: it is set in
  `xm20/ui.py`, and the viewer changed from its light look to this dark one. The two games keep their scenery.
- A home window (`python xm20app.py`, or `home`): holds and shares the band, and starts every app from a tile.
  The person is changed at the top, Connect opens the viewer, and the apps are on three pages opened from cards.
  The home page also shows the days of this week with a recording and the latest focus, nap, breathing and
  calibration figures.
- Readings from SingLEM and BrainFlow, two models trained on other people's EEG, in the focus app and the drone.
- A report on how far the focus estimate runs behind a real change, and a test of stricter focus thresholds.
- Automatic tests on GitHub, this changelog and a contributing guide.
- A checked list of the papers and datasets behind the research (`documentation/REFERENCES.md`).
- The MIT licence.

### Changed

- "Focused" now starts at 0.525 instead of 0.50.
- Graphs are smoother, and windows can be resized.
- The README is a short introduction. The full manual moved to `documentation/MANUAL.md`.

### Fixed

- Simulated sessions no longer enter any model: training leaves out sessions marked simulated, and a session read
  through `hub --sim` is now marked simulated as well. `collect --sim` saves its session and trains nothing.
- The focus log marks seconds read from a simulated signal, and `focus --report` leaves them out.
- Switching bands could fail to forget the old band on Windows when another app was reading the saved address.

## 0.4.0 (2026-12-02)

### Added

- Nap recorder (`nap`) and its live view (`nap_viewer`), with the ezscore-f sleep scorer as a side test.
- Connecting and switching bands from the viewer.
- An installable package with `xm20` and `xm20-tools` commands.
- A second calibration inside one letter task (`collect1`), and a paced breathing break (`breathe`).
- A focus estimate that needs no calibration, shown beside the trained model.
- The adaptive environment (`adapt`) and the Focus Drone (`drone`).
- Research reports and summaries in `documentation/`.

### Changed

- The focus model uses nine features from 3 to 25 Hz, cuts blinks out, and is tested on whole held-out sessions.
- Mains hum is filtered out, so the apps keep running on a weak contact.
- Commands are split into apps (`xm20.py`) and terminal tools (`tools.py`).

## 0.3.0 (2026-11-10)

- First version in this repository.
