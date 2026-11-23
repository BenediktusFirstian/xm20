"""
xm20.py - run the XM20 EEG headband toolkit from the repository root, with nothing installed.

  python xm20.py <command>            `python xm20.py` alone lists the commands

The command line itself lives in xm20/cli.py. After `pip install -e .` the same commands are `xm20 <command>`.
"""
import sys

from xm20.cli import main

if __name__ == "__main__":
    sys.exit(main())
