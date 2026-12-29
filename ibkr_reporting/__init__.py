"""IBKR portfolio reporting and theme attribution package."""

from .cli import main
from .report_generator import generate_html_report

__all__ = ["generate_html_report", "main"]
