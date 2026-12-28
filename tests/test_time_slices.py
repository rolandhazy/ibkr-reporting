"""Offline unit tests for supported time slices, CLI defaults, and token redaction."""

import json
import re

import requests

from ibkr_reporting import cli as cli_main
from ibkr_reporting import flex_client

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


def test_cli_returns_error_when_no_slices_resolve(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(
        flex_client,
        "get_flex_report",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("unexpected fallback")),
    )

    output_path = tmp_path / "index.html"
    exit_code = cli_main.main(["--slices", "1d", "--output", str(output_path)])

    assert exit_code == 1
    assert not output_path.exists()
    assert "No requested time slices could be retrieved" in capsys.readouterr().err


def test_cache_freshness_respects_todate_and_holiday_cooldown(monkeypatch, tmp_path):
    stale_xml = SAMPLE_FLEX_XML.replace('toDate="20260115"', 'toDate="20260114"')
    fresh_xml = SAMPLE_FLEX_XML.replace('toDate="20260115"', 'toDate="20260116"')
    cache_path = tmp_path / "ytd_cache.xml"
    cache_path.write_text(stale_xml, encoding="utf-8")

    # 1. File age < 1h cooldown -> uses cache despite older toDate (prevents holiday loops)
    now = 1_700_000_000.0
    monkeypatch.setattr(flex_client.os, "getenv", lambda *a, **kw: None)
    monkeypatch.setattr(flex_client.time, "time", lambda: now)
    monkeypatch.setattr(flex_client.os.path, "getmtime", lambda _: now - 600)
    fetch_calls = []
    monkeypatch.setattr(
        flex_client,
        "fetch_flex_report",
        lambda **kw: fetch_calls.append(kw) or fresh_xml,
    )

    assert (
        flex_client.get_flex_report(
            cache_file=str(cache_path), to_date="20260116"
        )
        == stale_xml
    )
    assert fetch_calls == []

    # 2. Past 1h cooldown and cached toDate < expected to_date -> triggers refresh
    monkeypatch.setattr(flex_client.os.path, "getmtime", lambda _: now - 7200)
    result = flex_client.get_flex_report(
        cache_file=str(cache_path), to_date="20260116"
    )
    assert result == fresh_xml
    assert len(fetch_calls) == 1
    assert 'toDate="20260116"' in cache_path.read_text(encoding="utf-8")


def test_http_errors_redact_flex_token(monkeypatch):
    secret_token = "SUPER_SECRET_TOKEN_12345"

    class FakeResponse:
        status_code = 403
        text = "Forbidden"

        def raise_for_status(self):
            raise requests.exceptions.HTTPError(
                f"403 Client Error: Forbidden for url: https://example.com/SendRequest?t={secret_token}&q=999&v=3",
                response=self,
            )

    monkeypatch.setattr(flex_client.requests, "get", lambda *a, **kw: FakeResponse())

    try:
        flex_client.fetch_flex_report(token=secret_token, query_id="999")
    except requests.exceptions.HTTPError as exc:
        assert secret_token not in str(exc)
        assert "t=***" in str(exc)
    else:
        raise AssertionError("Expected HTTPError to be raised")
