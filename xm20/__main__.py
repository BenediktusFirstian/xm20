"""`python -m xm20 <command>`: the same command line as `python xm20.py <command>`."""
import sys

from .cli import main

sys.exit(main())
