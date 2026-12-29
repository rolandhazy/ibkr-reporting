"""HTML report generation and standalone template assembly."""

import html
import importlib.resources
import json
import os
import re

import pandas as pd

from .aggregator import build_slices_payload

_TEMPLATE_TOKENS = (
    "/* __INJECT_STYLES__ */",
    "<!-- __SLICE_SWITCHER__ -->",
    "<!-- __PERIOD_BADGE__ -->",
    "<!-- __ACTIVE_ASSETS_COUNT__ -->",
    "/* __INJECT_BOOTSTRAP_DATA__ */",
    "/* __INJECT_SELECTOR_JS__ */",
    "/* __INJECT_APP_JS__ */",
)
_TOKEN_PATTERN = re.compile("|".join(re.escape(tok) for tok in _TEMPLATE_TOKENS))


def _load_asset(filename: str) -> str:
    """Read a UTF-8 asset bundled in ibkr_reporting.assets."""
    return (
        importlib.resources.files("ibkr_reporting.assets")
        .joinpath(filename)
        .read_text(encoding="utf-8")
    )


def _escape_script_json(value: object) -> str:
    """Serialize JSON safely for embedding inside an HTML <script> tag."""
    # Escape '</' so no embedded description can terminate the script block early;
    # the inserted backslash is a valid escape sequence in both JSON and JS strings.
    return json.dumps(value).replace("</", "<\\/")


def _render_slice_switcher(
    slices_payload: dict[str, dict], default_slice: str
) -> str:
    """Build the time-slice segmented switcher HTML when multiple slices exist."""
    if len(slices_payload) <= 1:
        return ""

    buttons = []
    for k, s in slices_payload.items():
        active_cls = " active" if k == default_slice else ""
        safe_key = html.escape(str(k), quote=True)
        safe_title = html.escape(str(s.get("title", "")), quote=True)
        safe_label = html.escape(str(s.get("label", "")))
        buttons.append(
            f'<button class="slice-btn{active_cls}" data-slice="{safe_key}" title="{safe_title}">{safe_label}</button>'
        )

    buttons_html = "\n".join(buttons)
    return (
        '<div class="slice-switcher" role="tablist" id="time-slice-switcher">\n'
        f"{buttons_html}\n</div>"
    )


def generate_html_report(
    data: pd.DataFrame | dict[str, dict],
    output_path: str = "public/index.html",
    period_str: str = "",
    default_slice: str = "ytd",
) -> None:
    """Aggregate portfolio data and output the standalone interactive dashboard HTML with multi-slice support."""
    slices_payload, resolved_default = build_slices_payload(
        data, period_str=period_str, default_slice=default_slice
    )

    default_tickers = slices_payload.get(resolved_default, {}).get("tickers", [])
    active_assets_count = sum(1 for t in default_tickers if t.get("IsActive"))
    initial_period = (
        slices_payload.get(resolved_default, {}).get("period", "") or period_str
    )

    safe_period_text = html.escape(str(initial_period))
    period_style = "display: inline-block;" if initial_period else "display: none;"
    period_badge_html = (
        f'<div class="reporting-period" id="reporting-period-badge" style="{period_style}">'
        f"{safe_period_text}</div>"
    )

    bootstrap_js = (
        f"const TIME_SLICES = {_escape_script_json(slices_payload)};\n"
        f"        let activeTimeSlice = {_escape_script_json(resolved_default)};"
    )

    replacements = {
        "/* __INJECT_STYLES__ */": _load_asset("styles.css"),
        "<!-- __SLICE_SWITCHER__ -->": _render_slice_switcher(
            slices_payload, resolved_default
        ),
        "<!-- __PERIOD_BADGE__ -->": period_badge_html,
        "<!-- __ACTIVE_ASSETS_COUNT__ -->": str(active_assets_count),
        "/* __INJECT_BOOTSTRAP_DATA__ */": bootstrap_js,
        "/* __INJECT_SELECTOR_JS__ */": _load_asset("selector.js"),
        "/* __INJECT_APP_JS__ */": _load_asset("app.js"),
    }

    template = _load_asset("template.html")
    rendered_html = _TOKEN_PATTERN.sub(
        lambda match: replacements[match.group(0)], template
    )

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rendered_html)
