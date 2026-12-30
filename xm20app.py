"""
xm20app.py - the XM20 toolkit as one desktop app: a home window that holds the band and starts every app.

  python xm20app.py                   the same as `python xm20.py home`
  python xm20app.py --sim             start in simulation mode (no band needed)

The window itself is xm20/apps/home.py; what it does is in xm20/launcher.py.
"""
import sys

from xm20.cli import main

if __name__ == "__main__":
    sys.exit(main(["home"] + sys.argv[1:]))
