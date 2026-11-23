"""
The command line of the XM20 EEG headband toolkit.  Three ways to run it, all the same:

  python xm20.py <command>            from the repository root, nothing installed
  python -m xm20 <command>            from the repository root, or anywhere after `pip install -e .`
  xm20 <command>                      anywhere after `pip install -e .`

Commands:

  python xm20.py collect              calibration: FOCUS / RELAX blocks, then the user's focus model is trained (~5 min)
  python xm20.py collect1             another calibration: STEADY / UNSTEADY inside one letter task (~22 min), same model
  python xm20.py relabel [user]       work out the collect1 labels again from the saved key presses
  python xm20.py breathe              a paced breathing break: six breaths a minute for a few minutes, no band needed
  python xm20.py focus                live focus level: deep focus / focused / distracted / much distracted
  python xm20.py focus --report       print today's focus log summary
  python xm20.py viewer               live EEG, brainwave bands and predicted state
  python xm20.py flappy               clench-controlled Flappy Bird
  python xm20.py drone                watch your focus as a drone's height, with the last minute as a trail
  python xm20.py adapt                adapt screen warmth and sound to sustained focus changes
  python xm20.py scan [ADDRESS]       Bluetooth LE scan, or dump one device's services and raw bytes
  python xm20.py train [user]         retrain the focus model from saved sessions and print the report
  python xm20.py train [user] --only collect1     ... from one kind of session only (collect, collect1 or all)
  python xm20.py report [user]        print the saved model's report
  python xm20.py models               list users, their focus model, and which source the apps use
  python xm20.py --version            print the toolkit's version

Every app accepts --sim (fake data, no band needed). Only one app can hold the band at a time.
"""
import importlib
import sys

from . import __version__
from .paths import ensure_dirs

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
    if argv[0] in ("-V", "--version"):
        print(f"xm20 {__version__}")
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd not in COMMANDS:
        print(f"unknown command {cmd!r}\n")
        usage()
        return 2
    ensure_dirs()
    module, func, fixed = COMMANDS[cmd]
    sys.argv = [f"xm20 {cmd}"] + rest          # the apps read their own flags from sys.argv when imported
    fn = getattr(importlib.import_module(module), func)
    return fn(fixed + rest) if fixed is not None else fn()


if __name__ == "__main__":
    sys.exit(main())
