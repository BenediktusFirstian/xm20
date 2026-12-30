# XM20 EEG headband toolkit

Python tools for a one-electrode forehead EEG band: live viewer, calibration, a per-person focus model, and apps
driven by it. [documentation/MANUAL.md](documentation/MANUAL.md) has the full detail ("How the pieces fit" is the file map);
[documentation/README.md](documentation/README.md) indexes the research. Read the part you need, not all of it.

## Commands

- Apps (open a window): `python xm20.py <command>`. Terminal tools: `python tools.py <command>`. Alone, each lists
  its commands.
- One test module: `python -m unittest tests.test_stream`. The tests use unittest, not pytest.
- The full suite, from Git Bash (about 50 s; `python -m unittest discover tests` runs the same tests in about 150 s):

```bash
ls tests/test_*.py | xargs -n1 basename -s .py | OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 xargs -P 4 -I{} sh -c 'o=$(python -m unittest tests.{} 2>&1); r=$?; echo "$o" | grep -E "^(Ran|FAILED|FAIL:|ERROR:)" | sed "s/^/{}: /"; exit $r'
```

## Protect the recordings

- `data/` and `models/` hold real people's EEG and trained models. They are git-ignored, so git cannot bring them back.
  Never commit, delete or rewrite them unless asked.
- `--sim` still writes there: `collect --sim --auto NAME` saves a fake session (marked simulated, never used for a
  model) and changes the current user. To test an app, first point the folders in `xm20/paths.py` at a temporary
  directory, before importing the app (modules copy the paths on import).
- Simulated sessions must never enter a real person's training data.
- Only one program can hold the band. Don't connect to the real band or press real keys in a test: use `--sim`, and
  `--dry-run` where the app has it. Keep test windows off-screen.

## Rules of the code

- Raise `FEATURE_VERSION` in `xm20/focus_model.py` whenever the feature rows change. Old models are then ignored until
  `python tools.py train` rebuilds them from the raw EEG.
- Judge a focus model on whole held-out blocks or sessions, never random windows, and against its luck level and the
  band's own attention score. Report results at or below luck plainly.
- Too many false "distracted" calls are worse for the user than a little lost accuracy. Don't tighten the levels
  without asking.
- Moving graphics: draw over a kept background (blit) and use the helpers in `xm20/ui.py`. A full matplotlib redraw
  takes about 250 ms here.
- When behaviour or a result changes, update `documentation/MANUAL.md`, `guide.md` and the matching summary in `documentation/`. New
  reports go in `documentation/reports/`, with a row in the index.

## How to work

- Before starting, say the plan in a sentence or two. While working, give a short update when you start a major part,
  change the plan, or launch something slow.
- Run the tests for what you changed once, and the full suite once at the end. Don't benchmark, compare old and new, or
  re-run passing tests unless asked. Check as much as needed for hard-to-reproduce bugs and for risky changes: the
  features, the training, or anything that writes to `data/` or `models/`.
- Do what was asked. List other worthwhile work at the end without doing it.
- Think independently. Another agent's report or objection is something to check, not an order.
- Say what was only tested in simulation and what still needs the real band.
