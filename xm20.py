"""
xm20.py - entry point for the XM20 EEG headband toolkit.  Run from the repository root.

  python xm20.py collect              calibration: FOCUS / RELAX blocks, then the user's focus model is trained (~5 min)
  python xm20.py collect1             another calibration: STEADY / UNSTEADY inside one letter task (~22 min), same model
  python xm20.py relabel [user]       work out the collect1 labels again from the saved key presses
  python xm20.py breathe              a paced breathing break: six breaths a minute for a few minutes, no band needed
  python xm20.py focus                live focus level: deep focus / focused / distracted / much distracted
  python xm20.py focus --report       print today's focus log summary
  python xm20.py viewer               live EEG, brainwave bands and predicted state
  python xm20.py flappy               clench-controlled Flappy Bird
  python xm20.py drone                fly a drone through rings with your focus level
  python xm20.py adapt                adapt screen warmth and sound to sustained focus changes
  python xm20.py scan [ADDRESS]       Bluetooth LE scan, or dump one device's services and raw bytes
  python xm20.py train [user]         retrain the focus model from saved sessions and print the report
  python xm20.py train [user] --only collect1     ... from one kind of session only (collect, collect1 or all)
  python xm20.py report [user]        print the saved model's report
  python xm20.py models               list users, their focus model, and which source the apps use

Every app accepts --sim (fake data, no band needed). Only one app can hold the band at a time.
"""
import importlib
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

# command -> (module, function, fixed leading arguments or None)
COMMANDS = {
    "collect": ("xm20.apps.focus_collect", "main", None),
    "collect1": ("xm20.apps.focus_collect1", "main", None),
    "relabel": ("xm20.steady", "cli", []),
    "breathe": ("xm20.apps.breathe", "main", None),
    "focus": ("xm20.apps.focus", "main", None),
    "viewer": ("xm20.apps.viewer", "main", None),
    "flappy": ("xm20.apps.flappy", "main", None),
    "drone": ("xm20.apps.drone", "main", None),
    "adapt": ("xm20.apps.adapt", "main", None),
    "scan": ("xm20.apps.scan", "main", None),
    "train": ("xm20.focus_model", "cli", ["train"]),
    "report": ("xm20.focus_model", "cli", ["report"]),
    "models": ("xm20.focus_model", "cli", ["list"]),
}


def usage():
    print(__doc__.strip())


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        usage()
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd not in COMMANDS:
        print(f"unknown command {cmd!r}\n")
        usage()
        return 2
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from xm20.paths import ensure_dirs
    ensure_dirs()
    module, func, fixed = COMMANDS[cmd]
    sys.argv = [f"xm20 {cmd}"] + rest          # the apps read their own flags from sys.argv when imported
    fn = getattr(importlib.import_module(module), func)
    return fn(fixed + rest) if fixed is not None else fn()


if __name__ == "__main__":
    sys.exit(main())
