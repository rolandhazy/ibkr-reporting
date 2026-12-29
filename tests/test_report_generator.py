"""Deterministic tests for report data serialization and aggregation."""

import json
import re

import pandas as pd
import pytest

from ibkr_reporting.parser import parse_xml_to_df
from ibkr_reporting.report_generator import generate_html_report


@pytest.fixture
def portfolio_df():
    """Synthetic position rows covering aggregation, rounding, and active status."""
    return pd.DataFrame(
        [
            {
                "Theme": "Core Tech",
                "Symbol": "AAPL",
                "UnderlyingSymbol": "AAPL",
                "Description": "Apple Inc.",
                "TotalFifoPnl": 10.126,
                "TotalRealizedPnl": 4.125,
                "TotalUnrealizedPnl": 6.001,
            },
            {
                "Theme": "Core Tech",
                "Symbol": "AAPL 2025 Call",
                "UnderlyingSymbol": "AAPL",
                "Description": "Apple Inc. option",
                "TotalFifoPnl": -2.005,
                "TotalRealizedPnl": 1.005,
                "TotalUnrealizedPnl": -3.010,
            },
            {
                "Theme": "Semiconductors",
                "Symbol": "NVDA",
                "UnderlyingSymbol": "NVDA",
                "Description": "NVIDIA Corporation",
                "TotalFifoPnl": 20.0,
                "TotalRealizedPnl": 20.0,
                "TotalUnrealizedPnl": 0.001,
            },
            {
                "Theme": "Cash",
                "Symbol": "CASH",
                "UnderlyingSymbol": "CASH",
                "Description": "Cash balance",
                "TotalFifoPnl": 0.0,
                "TotalRealizedPnl": 0.0,
                "TotalUnrealizedPnl": 0.0,
            },
        ]
    )


def read_embedded_slices(html):
    """Read the JSON payload embedded in the generated dashboard script."""
    match = re.search(r"const TIME_SLICES = (.*);", html)
    assert match is not None, "generated HTML should include the time-slice payload"
    return json.loads(match.group(1))


def test_report_aggregates_rows_by_theme_and_underlying_ticker(
    tmp_path, portfolio_df
):
    output = tmp_path / "report.html"

    generate_html_report(portfolio_df, output_path=str(output), period_str="YTD")

    payload = read_embedded_slices(output.read_text(encoding="utf-8"))
    tickers = payload["ytd"]["tickers"]
    by_ticker = {ticker["UnderlyingSymbol"]: ticker for ticker in tickers}

    assert set(by_ticker) == {"AAPL", "NVDA", "CASH"}
    assert by_ticker["AAPL"]["Theme"] == "Core Tech"
    assert by_ticker["AAPL"]["Description"] == "Apple Inc."
    assert by_ticker["AAPL"]["TotalFifoPnl"] == 8.12
    assert by_ticker["AAPL"]["RealizedPnl"] == 5.13
    assert by_ticker["AAPL"]["UnrealizedPnl"] == 2.99
    assert by_ticker["AAPL"]["Count"] == 2


def test_report_derives_active_status_from_rounded_unrealized_pnl(
    tmp_path, portfolio_df
):
    output = tmp_path / "report.html"

    generate_html_report(portfolio_df, output_path=str(output))

    tickers = read_embedded_slices(output.read_text(encoding="utf-8"))["ytd"][
        "tickers"
    ]
    by_ticker = {ticker["UnderlyingSymbol"]: ticker for ticker in tickers}

    assert by_ticker["AAPL"]["IsActive"] is True
    # The source heuristic uses the aggregated, rounded unrealized value.
    assert by_ticker["NVDA"]["UnrealizedPnl"] == 0.0
    assert by_ticker["NVDA"]["IsActive"] is False
    assert by_ticker["CASH"]["IsActive"] is False


def test_report_serializes_all_slices_and_uses_requested_default(
    tmp_path, portfolio_df
):
    output = tmp_path / "report.html"
    slices = {
        "7d": {
            "label": "7D",
            "title": "Last week",
            "period": "Week period",
            "df": portfolio_df.iloc[:1],
        },
        "ytd": {
            "label": "YTD",
            "title": "Year-to-date",
            "period": "Year period",
            "df": portfolio_df,
        },
    }

    generate_html_report(
        slices,
        output_path=str(output),
        default_slice="ytd",
    )

    html_text = output.read_text(encoding="utf-8")
    payload = read_embedded_slices(html_text)

    assert set(payload) == {"7d", "ytd"}
    assert payload["7d"]["period"] == "Week period"
    assert payload["ytd"]["period"] == "Year period"
    assert 'let activeTimeSlice = "ytd";' in html_text


def test_invalid_default_slice_falls_back_to_first_slice(tmp_path, portfolio_df):
    output = tmp_path / "report.html"

    generate_html_report(
        {
            "7d": {"df": portfolio_df.iloc[:1]},
            "ytd": {"df": portfolio_df},
        },
        output_path=str(output),
        default_slice="missing",
    )

    html_text = output.read_text(encoding="utf-8")
    assert 'let activeTimeSlice = "7d";' in html_text


def test_empty_dataframe_produces_empty_ticker_payload(tmp_path):
    empty_df = pd.DataFrame(
        columns=[
            "Theme",
            "Symbol",
            "UnderlyingSymbol",
            "Description",
            "TotalFifoPnl",
            "TotalRealizedPnl",
            "TotalUnrealizedPnl",
        ]
    )
    output = tmp_path / "report.html"

    generate_html_report(empty_df, output_path=str(output))

    payload = read_embedded_slices(output.read_text(encoding="utf-8"))
    assert payload["ytd"]["tickers"] == []


def test_embedded_json_escapes_script_closing_sequences(tmp_path, portfolio_df):
    unsafe_df = portfolio_df.iloc[:1].copy()
    unsafe_df.loc[unsafe_df.index[0], "Description"] = "</script><script>alert(1)</script>"
    output = tmp_path / "report.html"

    generate_html_report(unsafe_df, output_path=str(output))

    html_text = output.read_text(encoding="utf-8")
    assert "<\\/script><script>alert(1)<\\/script>" in html_text
    payload = read_embedded_slices(html_text)
    assert payload["ytd"]["tickers"][0]["Description"] == (
        "</script><script>alert(1)</script>"
    )


def test_slice_metadata_and_placeholder_tokens_are_safely_handled(
    tmp_path, portfolio_df
):
    unsafe_df = portfolio_df.iloc[:1].copy()
    unsafe_df.loc[unsafe_df.index[0], "Description"] = "/* __INJECT_APP_JS__ */"
    output = tmp_path / "report.html"

    generate_html_report(
        {
            "7d": {
                "label": "<7D>",
                "title": 'Last "7" days',
                "period": "2026 <script>",
                "df": unsafe_df,
            },
            "ytd": {
                "label": "YTD",
                "title": "Year's PnL",
                "period": "Period & More",
                "df": portfolio_df,
            },
        },
        output_path=str(output),
        default_slice="7d",
    )

    html_text = output.read_text(encoding="utf-8")
    assert html_text.count("function bindDashboardEvents()") == 1
    assert "__INJECT_STYLES__" not in html_text
    assert "__INJECT_BOOTSTRAP_DATA__" not in html_text
    assert "__INJECT_SELECTOR_JS__" not in html_text
    assert "__SLICE_SWITCHER__" not in html_text
    assert "__PERIOD_BADGE__" not in html_text
    assert "__ACTIVE_ASSETS_COUNT__" not in html_text
    assert "&lt;7D&gt;" in html_text
    assert "Last &quot;7&quot; days" in html_text
    assert "2026 &lt;script&gt;" in html_text
    payload = read_embedded_slices(html_text)
    assert payload["7d"]["tickers"][0]["Description"] == "/* __INJECT_APP_JS__ */"


def test_aggregator_prefers_equity_description_over_earlier_option_rows(tmp_path):
    xml = """<FlexQueryResponse><FlexStatements>
      <FlexStatement fromDate="20260101" toDate="20261124">
        <FIFOPerformanceSummaryUnderlying symbol="AAPL  260320C00250000" underlyingSymbol="AAPL" subCategory="C" description="AAPL 20MAR26 250 C" totalFifoPnl="-50" totalRealizedPnl="-50" totalUnrealizedPnl="0" />
        <FIFOPerformanceSummaryUnderlying symbol="AAPL" underlyingSymbol="AAPL" subCategory="COMMON" description="Apple Inc." totalFifoPnl="150" totalRealizedPnl="0" totalUnrealizedPnl="150" />
        <FIFOPerformanceSummaryUnderlying symbol="CAD" underlyingSymbol="" subCategory="" description="CAD" totalFifoPnl="25" totalRealizedPnl="25" totalUnrealizedPnl="0" />
        <FIFOPerformanceSummaryUnderlying symbol="USD" underlyingSymbol="" subCategory="" description="USD" totalFifoPnl="100" totalRealizedPnl="100" totalUnrealizedPnl="0" />
      </FlexStatement>
    </FlexStatements></FlexQueryResponse>"""
    df = parse_xml_to_df(xml)
    output = tmp_path / "canonical.html"
    generate_html_report(df, output_path=str(output))

    tickers = read_embedded_slices(output.read_text(encoding="utf-8"))["ytd"]["tickers"]
    by_sym = {t["UnderlyingSymbol"]: t for t in tickers}

    assert by_sym["AAPL"]["Description"] == "Apple Inc."
    assert by_sym["AAPL"]["TotalFifoPnl"] == 100.0
    assert by_sym["CAD"]["Theme"] == "FX & Cash"
    assert by_sym["USD"]["Theme"] == "FX & FI"


def test_fallback_trade_and_open_position_apply_fx_rate_to_base():
    xml = """<FlexQueryResponse><FlexStatements>
      <FlexStatement fromDate="20260101" toDate="20261124">
        <Trade symbol="AAPL" underlyingSymbol="AAPL" assetCategory="STK" description="Apple Inc." fxRateToBase="0.9" fifoPnlRealized="100" />
        <OpenPosition symbol="AAPL  260320C00250000" underlyingSymbol="AAPL" assetCategory="OPT" putCall="C" description="AAPL Call" fxRateToBase="0.9" fifoPnlUnrealized="50" />
      </FlexStatement>
    </FlexStatements></FlexQueryResponse>"""
    df = parse_xml_to_df(xml)
    assert len(df) == 2
    assert df["TotalRealizedPnl"].tolist() == [90.0, 0.0]
    assert df["TotalUnrealizedPnl"].tolist() == [0.0, 45.0]
    assert df["SubCategory"].tolist() == ["COMMON", "C"]
