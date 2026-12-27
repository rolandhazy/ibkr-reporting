"""Entry point wrapper to preserve backward compatibility with existing workflows."""

import sys

from ibkr_reporting.cli import main

if __name__ == "__main__":
    sys.exit(main())
