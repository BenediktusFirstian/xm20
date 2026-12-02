"""
tools.py - the XM20 toolkit's terminal tools, run from the repository root with nothing installed.

  python tools.py <command>           `python tools.py` alone lists them: train, report, models, relabel, scan,
                                      napscore, ezscore-setup

The apps (viewer, collect, focus, ...) are `python xm20.py <command>`. Both command lines live in xm20/cli.py.
After `pip install -e .` the tools are `xm20-tools <command>`.
"""
import sys

from xm20.cli import tools

if __name__ == "__main__":
    sys.exit(tools())
