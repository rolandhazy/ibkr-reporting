"""CLI entry point for IBKR report generation."""

import sys

from ibkr_reporting.cli import main

if __name__ == "__main__":
    sys.exit(main())
