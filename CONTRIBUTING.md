# Contributing

## Set up

```bash
pip install -e .
```

Install it editable: the toolkit keeps `data/` and `models/` next to the code.

## Test

One module, while working:

```bash
python -m unittest tests.test_stream
```

Everything, before a commit:

```bash
python -m unittest discover tests
```

The tests need no band. GitHub runs all of them on every push, on Windows with Python 3.11 and 3.13.

## Rules

- **Never commit recordings.** `data/` and `models/` hold real people's EEG. Git ignores them, so it cannot restore them
  either: don't delete or rewrite them.
- **Keep simulated sessions out of real training data.** `collect --sim` saves a session and retrains a model. Point the
  folders in `xm20/paths.py` at a temporary directory first. Training leaves out sessions marked simulated, so no model
  comes from them, but the session still lands in that person's folder and the current user changes.
- **Raise `FEATURE_VERSION`** in `xm20/focus_model.py` when the feature rows change, so older models are rebuilt.
- **Test the model on whole held-out blocks or sessions**, never on random windows, and report the luck level beside it.
- **Say what was only simulated** and what was tried on the real band.

## Commit

- Work on a branch and open a pull request into `main`.
- Start the message with what the change does, as in "Add the nap recorder".
- Update [the manual](documentation/MANUAL.md) and [guide.md](guide.md) when behaviour changes, and add a line under
  "Unreleased" in [CHANGELOG.md](CHANGELOG.md).
