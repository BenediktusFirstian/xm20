"""
The command lines of the XM20 EEG headband toolkit. There are two: the apps, which open a window, and the tools,
which print to the terminal.

The apps (xm20.py). Three ways to run them, all the same:

  python xm20.py <command>            from the repository root, nothing installed
  python -m xm20 <command>            from the repository root, or anywhere after `pip install -e .`
  xm20 <command>                      anywhere after `pip install -e .`

  python xm20.py home                 the toolkit as one desktop app: holds the band and starts every app below
                                      (also `python xm20app.py`)
  python xm20.py viewer               live EEG, brainwave bands and predicted state; also where a band is connected
  python xm20.py collect              calibration: FOCUS / RELAX blocks, then the user's focus model is trained (~5 min)
  python xm20.py collect1             another calibration: STEADY / UNSTEADY inside one letter task (~22 min), same model
  python xm20.py focus                live focus level: deep focus / focused / distracted / much distracted
  python xm20.py focus --report       print today's focus log summary
  python xm20.py drone                watch your focus as a drone's height, with the last minute as a trail
  python xm20.py adapt                adapt screen warmth and sound to sustained focus changes
  python xm20.py flappy               clench-controlled Flappy Bird
  python xm20.py breathe              a paced breathing break: six breaths a minute for a few minutes, no band needed
  python xm20.py nap                  nap recorder: saves the raw EEG, marks when you fell asleep by key presses,
                                      and shows the recorded signal afterwards
  python xm20.py nap --live           ... with the signal and the ezscore-f sleep scorer's reading shown live
  python xm20.py nap --show           look at the saved naps without recording (no band needed)
  python xm20.py nap_viewer           just the live view: the signal and the ezscore-f sleep scorer's reading,
                                      with no ticks and no alarm; nothing is saved
  python xm20.py switch               hands-free: hold a jaw clench about a second to press Ctrl+Tab (--keys alt+tab ...)
  python xm20.py hub                  share the band with several apps at once: start it first, leave it open
  python xm20.py --version            print the toolkit's version

Every app that uses the band accepts --sim (fake data, no band needed). Only one app can hold the band at a time,
unless the home window or the hub is running: then every app reads the band through it.
No address is needed: the band that streamed last is saved and connects by itself; run the viewer to connect a
new one or to switch (N).

The tools (tools.py, or `xm20-tools` after `pip install -e .`):

  python tools.py train [user]        retrain the focus model from saved sessions and print the report
  python tools.py train [user] --only collect1     ... from one kind of session only (collect, collect1 or all)
  python tools.py report [user]       print the saved model's report
  python tools.py models              list users, their focus model, and which source the apps use
  python tools.py relabel [user]      work out the collect1 labels again from the saved key presses
  python tools.py scan [ADDRESS]      Bluetooth LE scan, or dump one device's services and raw bytes
  python tools.py napscore [user]     a side test: score the newest nap with the ezscore-f sleep scorer and print
                                      its stages beside the key presses
  python tools.py ezscore-setup       build the separate Python 3.11 environment ezscore-f needs, once
  python tools.py pretrained-setup    build the separate environment for the SingLEM and BrainFlow readings, once
  python tools.py pretrained-train [user]   train the person's SingLEM classifier now and print its score
"""
import importlib
import sys

from . import __version__
from .paths import ensure_dirs

# command -> (module, function, fixed leading arguments or None)
APPS = {
    "home": ("xm20.apps.home", "main", None),
    "viewer": ("xm20.apps.viewer", "main", None),
    "collect": ("xm20.apps.focus_collect", "main", None),
    "collect1": ("xm20.apps.focus_collect1", "main", None),
    "focus": ("xm20.apps.focus", "main", None),
    "drone": ("xm20.apps.drone", "main", None),
    "adapt": ("xm20.apps.adapt", "main", None),
    "flappy": ("xm20.apps.flappy", "main", None),
    "breathe": ("xm20.apps.breathe", "main", None),
    "nap": ("xm20.apps.nap", "main", None),
    "nap_viewer": ("xm20.apps.nap_viewer", "main", None),
    "switch": ("xm20.apps.switch", "main", None),
    "hub": ("xm20.apps.hub", "main", None),
}
TOOLS = {
    "train": ("xm20.focus_model", "cli", ["train"]),
    "report": ("xm20.focus_model", "cli", ["report"]),
    "models": ("xm20.focus_model", "cli", ["list"]),
    "relabel": ("xm20.steady", "cli", []),
    "scan": ("xm20.apps.scan", "main", None),
    "napscore": ("xm20.sleepscore", "cli", ["score"]),
    "ezscore-setup": ("xm20.sleepscore", "cli", ["setup"]),
    "pretrained-setup": ("xm20.pretrained", "cli", ["setup"]),
    "pretrained-train": ("xm20.pretrained", "cli", ["train"]),
}
SCRIPT = {id(APPS): "xm20.py", id(TOOLS): "tools.py"}


def usage(commands):
    """The part of this module's help that belongs to one of the two command lines."""
    apps, tools = __doc__.strip().split("\nThe tools (")
    print(apps.strip() if commands is APPS else "The tools (" + tools)


def run(argv, commands):
    other = TOOLS if commands is APPS else APPS
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        usage(commands)
        return 0
    if argv[0] in ("-V", "--version"):
        print(f"xm20 {__version__}")
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in other and cmd not in commands:
        print(f"{cmd} is {'a tool' if other is TOOLS else 'an app'}:  python {SCRIPT[id(other)]} {' '.join(argv)}")
        return 2
    if cmd not in commands:
        print(f"unknown command {cmd!r}\n")
        usage(commands)
        return 2
    ensure_dirs()
    module, func, fixed = commands[cmd]
    sys.argv = [f"xm20 {cmd}"] + rest          # the apps read their own flags from sys.argv when imported
    if commands is APPS:
        from .ui import sharp_windows
        sharp_windows()                        # before any window opens: no blur on a screen scaled to 125%
    fn = getattr(importlib.import_module(module), func)
    return fn(fixed + rest) if fixed is not None else fn()


def main(argv=None):
    """python xm20.py <command>: the apps."""
    return run(argv, APPS)


def tools(argv=None):
    """python tools.py <command>: the tools."""
    return run(argv, TOOLS)


if __name__ == "__main__":
    sys.exit(main())
