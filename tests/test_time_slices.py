"""Offline unit tests for supported time slices and CLI defaults."""

import json
import re

import flex_client
import main as cli_main

SAMPLE_FLEX_XML = """<FlexQueryResponse>
  <FlexStatements>
    <FlexStatement fromDate="20260101" toDate="20260115" period="Custom" whenGenerated="20260116">
      <FIFOPerformanceSummaryUnderlying
        symbol="AAPL"
        underlyingSymbol="AAPL"
        description="Apple Inc."
        totalFifoPnl="100.0"
        totalRealizedPnl="40.0"
        totalUnrealizedPnl="60.0"
      />
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""


def test_time_slice_config_excludes_1d():
    assert set(flex_client.TIME_SLICE_CONFIG) == {"7d", "30d", "ytd"}
    assert "1d" not in flex_client.TIME_SLICE_CONFIG


def test_get_time_slice_reports_defaults_and_skips_1d(monkeypatch, capsys):
    calls = []

    def fake_get_flex_report(**kwargs):
        calls.append(kwargs)
        return SAMPLE_FLEX_XML

    monkeypatch.setattr(flex_client, "get_flex_report", fake_get_flex_report)
    monkeypatch.setattr(flex_client.time, "sleep", lambda _: None)

    default_results = flex_client.get_time_slice_reports()
    assert list(default_results.keys()) == ["7d", "30d", "ytd"]
    assert [c["period_days"] for c in calls] == [7, 30, None]
    assert calls[2]["from_date"] is not None
    assert calls[2]["to_date"] is not None

    calls.clear()
    explicit_results = flex_client.get_time_slice_reports(["1d", "7d"])
    captured = capsys.readouterr().out
    assert list(explicit_results.keys()) == ["7d"]
    assert "Unknown time slice '1d'" in captured


def test_cli_default_slices_exclude_1d(monkeypatch, tmp_path):
    monkeypatch.setattr(flex_client, "get_flex_report", lambda **kwargs: SAMPLE_FLEX_XML)
    monkeypatch.setattr(flex_client.time, "sleep", lambda _: None)

    output_path = tmp_path / "index.html"
    exit_code = cli_main.main(["--output", str(output_path)])

    assert exit_code == 0
    html = output_path.read_text(encoding="utf-8")
    match = re.search(r"const TIME_SLICES = (.*);", html)
    assert match is not None
    payload = json.loads(match.group(1))
    assert list(payload.keys()) == ["7d", "30d", "ytd"]
    assert "1d" not in payload
