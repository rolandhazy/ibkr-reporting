"""Tests for underlying-level portfolio sampling and deterministic PnL jitter."""

import json
import re

import pandas as pd
import pytest

from ibkr_reporting import cli as cli_main
from ibkr_reporting import flex_client
from ibkr_reporting.parser import (
    apply_pnl_jitter,
    build_jitter_factors,
    parse_xml_to_df,
    sample_portfolio,
    select_sampled_underlyings,
)


def _sample_multi_contract_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Theme": "Big Tech",
                "Symbol": "AAPL",
                "UnderlyingSymbol": "AAPL",
                "SubCategory": "COMMON",
                "Description": "Apple Inc.",
                "TotalFifoPnl": 100.0,
                "TotalRealizedPnl": 40.0,
                "TotalUnrealizedPnl": 60.0,
            },
            {
                "Theme": "Big Tech",
                "Symbol": "AAPL  260320C00250000",
                "UnderlyingSymbol": "AAPL",
                "SubCategory": "C",
                "Description": "AAPL 20MAR26 250 C",
                "TotalFifoPnl": -25.0,
                "TotalRealizedPnl": -10.0,
                "TotalUnrealizedPnl": -15.0,
            },
            {
                "Theme": "Big Tech",
                "Symbol": "NVDA",
                "UnderlyingSymbol": "NVDA",
                "SubCategory": "COMMON",
                "Description": "NVIDIA Corp",
                "TotalFifoPnl": 200.0,
                "TotalRealizedPnl": 200.0,
                "TotalUnrealizedPnl": 0.0,
            },
            {
                "Theme": "Software",
                "Symbol": "MSFT",
                "UnderlyingSymbol": "MSFT",
                "SubCategory": "COMMON",
                "Description": "Microsoft Corp",
                "TotalFifoPnl": -50.0,
                "TotalRealizedPnl": 0.0,
                "TotalUnrealizedPnl": -50.0,
            },
            {
                "Theme": "Health",
                "Symbol": "NVO",
                "UnderlyingSymbol": "NVO",
                "SubCategory": "ADR",
                "Description": "Novo Nordisk",
                "TotalFifoPnl": 80.0,
                "TotalRealizedPnl": 20.0,
                "TotalUnrealizedPnl": 60.0,
            },
        ]
    )


def test_sample_portfolio_retains_all_contracts_for_selected_underlyings():
    df = _sample_multi_contract_df()
    sampled = sample_portfolio(df, sample_rate=0.5, random_state=42)

    kept_underlyings = set(sampled["UnderlyingSymbol"])
    assert len(kept_underlyings) == 2
    # Every selected underlying retains 100% of its contract rows from df.
    expected_rows = df[df["UnderlyingSymbol"].isin(kept_underlyings)].reset_index(
        drop=True
    )
    pd.testing.assert_frame_equal(sampled, expected_rows)


def test_sample_portfolio_uses_shared_allowed_underlyings():
    df = _sample_multi_contract_df()
    allowed = select_sampled_underlyings(["AAPL", "NVDA", "MSFT", "NVO"], 0.5, 7)

    sampled = sample_portfolio(df, sample_rate=0.5, allowed_underlyings=allowed)
    assert set(sampled["UnderlyingSymbol"]).issubset(allowed)
    assert len(sampled) == len(df[df["UnderlyingSymbol"].isin(allowed)])


def test_jitter_is_deterministic_bounded_and_preserves_accounting_identities():
    df = _sample_multi_contract_df()
    factors = build_jitter_factors(df["UnderlyingSymbol"], jitter=0.35, random_state=42)
    factors_repeat = build_jitter_factors(
        df["UnderlyingSymbol"], jitter=0.35, random_state=42
    )

    assert factors == factors_repeat
    assert all(0.65 <= scale <= 1.35 for scale in factors.values())

    jittered = apply_pnl_jitter(df, jitter_factors=factors)

    # All contracts of an underlying share the same scale and preserve sums + signs.
    for _, row in jittered.iterrows():
        assert row["TotalFifoPnl"] == pytest.approx(
            row["TotalRealizedPnl"] + row["TotalUnrealizedPnl"]
        )
    aapl_rows = jittered[jittered["UnderlyingSymbol"] == "AAPL"]
    assert aapl_rows["TotalFifoPnl"].iloc[0] / 100.0 == pytest.approx(
        aapl_rows["TotalFifoPnl"].iloc[1] / -25.0
    )


def test_cli_cross_slice_sampling_and_jitter_consistency(monkeypatch, tmp_path):
    xml_7d = """<FlexQueryResponse><FlexStatements>
      <FlexStatement fromDate="20261117" toDate="20261124">
        <FIFOPerformanceSummaryUnderlying symbol="AAPL" underlyingSymbol="AAPL" subCategory="COMMON" description="Apple Inc." totalFifoPnl="100" totalRealizedPnl="40" totalUnrealizedPnl="60" />
        <FIFOPerformanceSummaryUnderlying symbol="NVDA" underlyingSymbol="NVDA" subCategory="COMMON" description="NVIDIA Corp" totalFifoPnl="200" totalRealizedPnl="200" totalUnrealizedPnl="0" />
      </FlexStatement>
    </FlexStatements></FlexQueryResponse>"""
    xml_ytd = """<FlexQueryResponse><FlexStatements>
      <FlexStatement fromDate="20260101" toDate="20261124">
        <FIFOPerformanceSummaryUnderlying symbol="AAPL" underlyingSymbol="AAPL" subCategory="COMMON" description="Apple Inc." totalFifoPnl="100" totalRealizedPnl="40" totalUnrealizedPnl="60" />
        <FIFOPerformanceSummaryUnderlying symbol="NVDA" underlyingSymbol="NVDA" subCategory="COMMON" description="NVIDIA Corp" totalFifoPnl="200" totalRealizedPnl="200" totalUnrealizedPnl="0" />
        <FIFOPerformanceSummaryUnderlying symbol="MSFT" underlyingSymbol="MSFT" subCategory="COMMON" description="Microsoft Corp" totalFifoPnl="-50" totalRealizedPnl="0" totalUnrealizedPnl="-50" />
        <FIFOPerformanceSummaryUnderlying symbol="NVO" underlyingSymbol="NVO" subCategory="ADR" description="Novo Nordisk" totalFifoPnl="80" totalRealizedPnl="20" totalUnrealizedPnl="60" />
      </FlexStatement>
    </FlexStatements></FlexQueryResponse>"""

    monkeypatch.setattr(
        cli_main,
        "get_time_slice_reports",
        lambda requested_slices=None: {"7d": xml_7d, "ytd": xml_ytd},
    )

    output_path = tmp_path / "sampled.html"
    exit_code = cli_main.main(
        [
            "--slices",
            "7d,ytd",
            "--sample-rate",
            "0.5",
            "--jitter",
            "--seed",
            "42",
            "--output",
            str(output_path),
        ]
    )
    assert exit_code == 0

    match = re.search(
        r"const TIME_SLICES = (.*);", output_path.read_text(encoding="utf-8")
    )
    assert match is not None
    payload = json.loads(match.group(1))

    tickers_7d = {t["UnderlyingSymbol"]: t for t in payload["7d"]["tickers"]}
    tickers_ytd = {t["UnderlyingSymbol"]: t for t in payload["ytd"]["tickers"]}

    # Every 7d ticker must remain present and identically scaled in ytd.
    assert len(tickers_ytd) == 2
    assert set(tickers_7d).issubset(set(tickers_ytd))
    for sym, row_7d in tickers_7d.items():
        row_ytd = tickers_ytd[sym]
        assert row_7d["TotalFifoPnl"] == pytest.approx(row_ytd["TotalFifoPnl"])
        raw_total = 100.0 if sym == "AAPL" else 200.0
        scale = row_ytd["TotalFifoPnl"] / raw_total
        assert 0.65 <= scale <= 1.35
        assert row_ytd["TotalFifoPnl"] == pytest.approx(
            row_ytd["RealizedPnl"] + row_ytd["UnrealizedPnl"], abs=0.02
        )


def test_cli_rejects_out_of_range_sample_rate_and_jitter(capsys, tmp_path):
    output = tmp_path / "out.html"

    assert (
        cli_main.main(["--sample-rate", "1.5", "--output", str(output)]) == 1
    )
    assert "--sample-rate must be between" in capsys.readouterr().err

    assert cli_main.main(["--jitter", "0.95", "--output", str(output)]) == 1
    assert "--jitter must be between" in capsys.readouterr().err

    assert parse_xml_to_df("<FlexQueryResponse><FlexStatements /></FlexQueryResponse>").empty
