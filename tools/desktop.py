"""Entry point for the optional standalone Windows binary."""

import sys
from pathlib import Path

from packready.cli import main

if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 1 and Path(args[0]).is_absolute():
        args.insert(0, "ui")
    raise SystemExit(main(args))
