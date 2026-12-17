"""Run the command-line interface with `python -m jsonl_diff`."""

import sys

from ._cli import main

if __name__ == "__main__":
    sys.exit(main())
