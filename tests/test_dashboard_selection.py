"""Focused tests for the JavaScript dashboard selector, KPI semantics, and generated UI assets."""

import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess

import pandas as pd
import pytest

from ibkr_reporting.report_generator import generate_html_report


ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "ibkr_reporting" / "assets"
SELECTOR_JS = ASSETS_DIR / "selector.js"
APP_JS = ASSETS_DIR / "app.js"
STYLES_CSS = ASSETS_DIR / "styles.css"
TEMPLATE_HTML = ASSETS_DIR / "template.html"


def _node_executable():
    """Find system Node or the private runtime bundled by Playwright, if installed."""
    node = shutil.which("node")
    if node:
        return node
    spec = importlib.util.find_spec("playwright")
    if spec and spec.origin:
        bundled = Path(spec.origin).parent / "driver" / "node"
        if bundled.is_file():
            return str(bundled)
    pytest.skip("JavaScript selector tests require Node.js (or Playwright's bundled Node)")


def run_selector(tickers, *, scope, active_only=False, search_query="", threshold=None):
    """Execute the pure selector module directly in Node with JSON fixture data."""
    invocation = """
const { selectDashboardData } = require(process.argv[1]);
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const inputBefore = JSON.stringify(input.tickers);
const result = selectDashboardData({
  tickers: input.tickers,
  activeOnly: input.activeOnly,
  scope: input.scope,
  searchQuery: input.searchQuery,
  pnlThreshold: input.threshold
});
console.log(JSON.stringify({
  result,
  inputUnchanged: inputBefore === JSON.stringify(input.tickers)
}));
"""
    completed = subprocess.run(
        [_node_executable(), "-e", invocation, str(SELECTOR_JS)],
        input=json.dumps(
            {
                "tickers": tickers,
                "activeOnly": active_only,
                "scope": scope,
                "searchQuery": search_query,
                "threshold": threshold,
            }
        ),
        text=True,
        capture_output=True,
        check=True,
    )
    output = json.loads(completed.stdout)
    assert output["inputUnchanged"] is True
    return output["result"]


@pytest.fixture
def ticker_summaries():
    return [
        {
            "Theme": "Core Tech", "UnderlyingSymbol": "AAPL", "Description": "Apple",
            "TotalFifoPnl": 8.25, "RealizedPnl": 3.0, "UnrealizedPnl": 5.0, "IsActive": True,
        },
        {
            "Theme": "Core Tech", "UnderlyingSymbol": "MSFT", "Description": "Microsoft",
            "TotalFifoPnl": 3.75, "RealizedPnl": -2.0, "UnrealizedPnl": 5.75, "IsActive": False,
        },
        {
            "Theme": "Semiconductors", "UnderlyingSymbol": "NVDA", "Description": "NVIDIA",
            "TotalFifoPnl": -10.0, "RealizedPnl": -4.0, "UnrealizedPnl": -6.0, "IsActive": True,
        },
        {
            "Theme": "Healthcare", "UnderlyingSymbol": "LLY", "Description": "Eli Lilly",
            "TotalFifoPnl": 9.99, "RealizedPnl": 12.0, "UnrealizedPnl": -2.01, "IsActive": True,
        },
    ]


@pytest.fixture
def generated_html(tmp_path):
    df = pd.DataFrame(
        [
            {
                "Theme": "Core Tech",
                "Symbol": "AAPL",
                "UnderlyingSymbol": "AAPL",
                "Description": "Apple Inc.",
                "TotalFifoPnl": 100.0,
                "TotalRealizedPnl": 40.0,
                "TotalUnrealizedPnl": 60.0,
            }
        ]
    )
    output = tmp_path / "index.html"
    generate_html_report(
        {"7d": {"label": "7D", "title": "Last Week", "period": "7D", "df": df},
         "ytd": {"label": "YTD", "title": "Year-to-Date", "period": "YTD", "df": df}},
        output_path=str(output),
        default_slice="ytd",
    )
    return output.read_text(encoding="utf-8")


def test_overview_threshold_kpis_and_highlights_use_visible_theme_rows(ticker_summaries):
    result = run_selector(
        ticker_summaries,
        scope={"type": "overview"},
        threshold={"mode": "gt", "amountEUR": 10},
    )
    assert [row["Theme"] for row in result["visibleRows"]] == ["Core Tech"]
    assert {row["UnderlyingSymbol"] for row in result["representedTickers"]} == {"AAPL", "MSFT"}
    assert result["kpis"] == {
        "netFifoPnl": 12.0, "realizedPnl": 1.0,
        "unrealizedPnl": 10.75, "holdings": 2,
    }
    assert result["highlights"]["isTheme"] is True
    assert result["highlights"]["best"]["Theme"] == "Core Tech"
    assert result["graphData"][0]["Theme"] == "Core Tech"


def test_threshold_is_strict_and_applies_to_ticker_rows(ticker_summaries):
    records = [*ticker_summaries, {
        "Theme": "Other", "UnderlyingSymbol": "ABNB", "Description": "Airbnb",
        "TotalFifoPnl": 10.01, "RealizedPnl": 10.01, "UnrealizedPnl": 0.0, "IsActive": False,
    }]
    gt_result = run_selector(
        records, scope={"type": "portfolio"},
        threshold={"mode": "gt", "amountEUR": 10},
    )
    lt_result = run_selector(
        records, scope={"type": "portfolio"},
        threshold={"mode": "lt", "amountEUR": 10},
    )
    assert {row["UnderlyingSymbol"] for row in gt_result["visibleRows"]} == {"ABNB"}
    assert {row["UnderlyingSymbol"] for row in lt_result["visibleRows"]} == {"AAPL", "MSFT", "LLY"}
    # NVDA's absolute PnL is exactly €10, so strict comparisons exclude it in both modes.
    assert "NVDA" not in {row["UnderlyingSymbol"] for row in gt_result["visibleRows"]}
    assert "NVDA" not in {row["UnderlyingSymbol"] for row in lt_result["visibleRows"]}
    assert gt_result["kpis"]["holdings"] == 1
    assert lt_result["kpis"]["holdings"] == 3


def test_theme_scope_active_filter_search_and_independent_pnl_kpis(ticker_summaries):
    result = run_selector(
        ticker_summaries, scope={"type": "theme", "theme": "Core Tech"},
        active_only=True, search_query="Apple",
    )
    assert [row["UnderlyingSymbol"] for row in result["visibleRows"]] == ["AAPL"]
    assert result["kpis"] == {
        "netFifoPnl": 8.25, "realizedPnl": 3.0,
        "unrealizedPnl": 5.0, "holdings": 1,
    }
    assert result["highlights"]["isTheme"] is False
    assert result["highlights"]["best"]["UnderlyingSymbol"] == "AAPL"


def test_search_uses_comma_and_whitespace_tokens_as_or_matches_across_fields(ticker_summaries):
    result = run_selector(
        ticker_summaries,
        scope={"type": "portfolio"},
        search_query="MSFT, Apple Semiconductors",
    )
    assert {row["UnderlyingSymbol"] for row in result["visibleRows"]} == {
        "AAPL", "MSFT", "NVDA",
    }


def test_search_exclusions_take_precedence_and_bare_minus_is_ignored(ticker_summaries):
    excluded = run_selector(
        ticker_summaries,
        scope={"type": "portfolio"},
        search_query="Apple, NVIDIA -Core",
    )
    assert {row["UnderlyingSymbol"] for row in excluded["visibleRows"]} == {"NVDA"}

    bare_minus = run_selector(
        ticker_summaries,
        scope={"type": "portfolio"},
        search_query="-",
    )
    assert {row["UnderlyingSymbol"] for row in bare_minus["visibleRows"]} == {
        "AAPL", "MSFT", "NVDA", "LLY",
    }


def test_overview_threshold_is_applied_to_aggregated_theme_rows(ticker_summaries):
    result = run_selector(
        ticker_summaries,
        scope={"type": "overview"},
        threshold={"mode": "lt", "amountEUR": 10},
    )
    # Core Tech aggregates to €12 and Semiconductors is exactly -€10, so only Healthcare remains.
    assert {row["Theme"] for row in result["visibleRows"]} == {"Healthcare"}
    assert result["kpis"] == {
        "netFifoPnl": 9.99, "realizedPnl": 12.0,
        "unrealizedPnl": -2.01, "holdings": 1,
    }


def test_portfolio_scope_keeps_all_ticker_rows_and_kpis_deduplicate_holdings(ticker_summaries):
    duplicate_symbol = {
        "Theme": "Other", "UnderlyingSymbol": "AAPL", "Description": "Apple class B",
        "TotalFifoPnl": 1.0, "RealizedPnl": 2.0, "UnrealizedPnl": -1.0,
        "IsActive": True,
    }
    records = [*ticker_summaries, duplicate_symbol]
    result = run_selector(records, scope={"type": "portfolio"})

    assert len(result["displayRows"]) == len(records)
    assert len(result["visibleRows"]) == len(records)
    assert result["kpis"] == {
        "netFifoPnl": 12.99, "realizedPnl": 11.0,
        "unrealizedPnl": 1.74, "holdings": 4,
    }
    visible_symbols = {row["UnderlyingSymbol"] for row in result["visibleRows"]}
    assert {row["UnderlyingSymbol"] for row in result["graphData"]} == visible_symbols
    assert result["highlights"]["best"]["UnderlyingSymbol"] == "LLY"
    assert result["highlights"]["worst"]["UnderlyingSymbol"] == "NVDA"


def test_empty_selection_has_zero_kpis_and_no_highlights_or_graph_data(ticker_summaries):
    result = run_selector(
        ticker_summaries, scope={"type": "overview"}, search_query="not-a-ticker",
    )
    assert result["eligibleTickers"] == []
    assert result["displayRows"] == []
    assert result["visibleRows"] == []
    assert result["representedTickers"] == []
    assert result["kpis"] == {
        "netFifoPnl": 0, "realizedPnl": 0,
        "unrealizedPnl": 0, "holdings": 0,
    }
    assert result["highlights"]["best"] is None
    assert result["highlights"]["worst"] is None
    assert result["graphData"] == []


def test_empty_and_invalid_threshold_values_leave_rows_unfiltered(ticker_summaries):
    unfiltered = run_selector(ticker_summaries, scope={"type": "portfolio"})
    for threshold in (
        {"mode": "gt", "amountEUR": ""},
        {"mode": "lt", "amountEUR": -1},
        {"mode": "gt", "amountEUR": "not-a-number"},
        {"mode": "lt", "amountEUR": 10, "inputValid": False},
    ):
        result = run_selector(
            ticker_summaries, scope={"type": "portfolio"}, threshold=threshold,
        )
        assert result["visibleRows"] == unfiltered["visibleRows"]
        assert result["kpis"] == unfiltered["kpis"]


def test_zero_threshold_keeps_strict_comparison_semantics(ticker_summaries):
    gt_result = run_selector(
        ticker_summaries, scope={"type": "portfolio"},
        threshold={"mode": "gt", "amountEUR": 0},
    )
    lt_result = run_selector(
        ticker_summaries, scope={"type": "portfolio"},
        threshold={"mode": "lt", "amountEUR": 0},
    )
    assert len(gt_result["visibleRows"]) == len(ticker_summaries)
    assert lt_result["visibleRows"] == []
    assert lt_result["kpis"]["holdings"] == 0


def test_generated_dashboard_js_syntax_is_valid(generated_html, tmp_path):
    node = _node_executable()
    for asset in (SELECTOR_JS, APP_JS):
        subprocess.run([node, "--check", str(asset)], check=True)

    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", generated_html, re.S)
    assert len(scripts) == 1
    inline_script = tmp_path / "inline_dashboard.js"
    inline_script.write_text(scripts[0], encoding="utf-8")
    subprocess.run([node, "--check", str(inline_script)], check=True)


def test_threshold_mode_control_starts_unselected_without_reset_button(generated_html):
    less_button = generated_html.index('id="pnl-threshold-mode-lt"')
    greater_button = generated_html.index('id="pnl-threshold-mode-gt"')
    assert less_button < greater_button
    assert generated_html.count('aria-pressed="false"') >= 2
    assert 'value="1000"' in generated_html
    assert "let pnlThresholdMode = null;" in generated_html
    assert "let pnlThresholdActive = false;" in generated_html
    assert "pnl-threshold-control:not(.enabled) .toolbar-number-input" in generated_html
    assert 'id="pnl-threshold-clear"' not in generated_html
    assert "clearPnlThreshold" not in generated_html
    assert '<select id="pnl-threshold-mode"' not in generated_html


def test_show_all_toggle_uses_portfolio_scope_and_removes_total_row(generated_html):
    assert "let showAllTickers = false;" in generated_html
    assert "function toggleShowAllTickers()" in generated_html
    assert "{ type: 'portfolio' }" in generated_html
    assert 'id="show-all-tickers-btn"' in generated_html
    assert "drillDownToTotalPortfolio" not in generated_html
    assert "<span>Total Portfolio</span>" not in generated_html
    assert "Total Portfolio Drilldown" not in generated_html
    assert 'id="table-foot"' not in generated_html


def test_header_uses_compact_navigation_and_places_view_switcher_with_global_controls(generated_html):
    assert "← Themes" in generated_html
    assert "<span>Themes</span>" in generated_html
    assert ">All tickers</button>" in generated_html
    assert 'id="view-pnl-pill"' not in generated_html
    assert 'id="view-count-pill"' not in generated_html
    theme_toggle = generated_html.index('id="theme-toggle-btn"')
    view_switcher = generated_html.index('class="view-switcher"')
    card_header = generated_html.index('class="card-header"')
    assert theme_toggle < view_switcher < card_header
    assert 'class="view-btn-label">Table</span>' in generated_html
    assert 'class="view-btn-label">Graph</span>' in generated_html
    assert 'aria-label="Switch to Table View"' in generated_html
    assert 'aria-label="Switch to Graph View"' in generated_html


def test_uses_delegated_event_handlers_without_inline_onclick(generated_html):
    assert "onclick=" not in generated_html
    assert "oninput=" not in generated_html
    assert "onchange=" not in generated_html
    assert "function bindDashboardEvents()" in generated_html
    assert 'data-drill-theme="' in generated_html


def test_mobile_toolbar_and_responsive_controls_present_in_generated_html(generated_html):
    card_header_start = generated_html.index("<!-- Card Header: Breadcrumbs / Title -->")
    card_header_end = generated_html.index("<!-- Toolbar: PnL threshold, sorting & performer highlights -->")
    card_header = generated_html[card_header_start:card_header_end]
    assert 'class="ticker-search-box card-search-box"' in card_header
    assert 'id="ticker-search"' in card_header
    assert 'id="pnl-threshold-label">|Net|</span>' in generated_html
    assert 'id="sort-mobile-select"' in generated_html
    assert 'id="sort-direction-btn"' in generated_html
    assert '<span class="sort-label">Metric:</span>' in generated_html
    assert 'id="graph-split-btn"' in generated_html
    assert 'id="graph-measure-group"' not in generated_html
    assert 'class="performer-highlights"' in generated_html
    assert "Best:" in generated_html
    assert "Worst:" in generated_html
    assert STYLES_CSS.read_text(encoding="utf-8").count("@media (max-width: 640px)") == 1


def test_monetary_display_rounds_to_whole_euros_across_dashboard_views(generated_html):
    assert "Math.round(Math.abs(numericValue))" in generated_html
    assert "function roundEuroValue(val)" in generated_html
    assert "dataToChart.map(t => roundEuroValue(t.TotalFifoPnl))" in generated_html
    assert "function formatCurrency(val)" in generated_html
    assert "formatEuroAmount(row.RealizedPnl)" in generated_html
    assert "formatEuroAmount(row.UnrealizedPnl)" in generated_html
    assert "%{x:,.0f}" in generated_html
    assert "%{x:,.2f}" not in generated_html


def test_euro_formatting_avoids_negative_zero_and_normalizes_minus_sign():
    node = _node_executable()
    script = """
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const ctx = {
    TIME_SLICES: {},
    activeTimeSlice: 'ytd',
    window: { addEventListener: () => {} },
    document: { addEventListener: () => {}, querySelector: () => null },
    requestAnimationFrame: () => {},
    console,
    Math,
    Number,
    String,
    Boolean,
    Array,
    Object,
    Set,
    Map,
};
vm.createContext(ctx);
vm.runInContext(code, ctx);
console.log(JSON.stringify({
    negTinyUnsigned: ctx.formatEuroAmount(-0.4, false),
    negTinySigned: ctx.formatCurrency(-0.4),
    negUnsigned: ctx.formatEuroAmount(-1234.4, false),
    negSigned: ctx.formatCurrency(-1234.4),
    posUnsigned: ctx.formatEuroAmount(1234.4, false),
    posSigned: ctx.formatCurrency(1234.4),
    negTinyRounded: ctx.roundEuroValue(-0.4),
    ratioHtmlNegTiny: ctx.renderRatioBar(-0.2, -0.2, -0.4),
    ratioHtmlNegLarge: ctx.renderRatioBar(-1000, -234, -1234),
}));
"""
    proc = subprocess.run(
        [node, "-e", script, str(APP_JS)],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out["negTinyUnsigned"] == "€0"
    assert out["negTinySigned"] == "+€0"
    assert out["negUnsigned"] == "-€1,234"
    assert out["negSigned"] == "-€1,234"
    assert out["posUnsigned"] == "€1,234"
    assert out["posSigned"] == "+€1,234"
    assert out["negTinyRounded"] == 0
    assert "-€0" not in out["ratioHtmlNegTiny"]
    assert "€-0" not in out["ratioHtmlNegTiny"]
    assert "€0" in out["ratioHtmlNegTiny"]
    assert "-€1,234" in out["ratioHtmlNegLarge"]
