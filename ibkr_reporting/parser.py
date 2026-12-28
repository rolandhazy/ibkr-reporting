"""Parsers to convert IBKR Flex XML into normalized DataFrames and extract statement metadata."""

import random
import xml.etree.ElementTree as ET
from collections.abc import Iterable

import pandas as pd

from .theme_map import get_theme_for_symbol

EMPTY_PORTFOLIO_COLUMNS = [
    "Symbol",
    "UnderlyingSymbol",
    "SubCategory",
    "Description",
    "TotalFifoPnl",
    "TotalRealizedPnl",
    "TotalUnrealizedPnl",
    "Theme",
]
PNL_COLUMNS = ["TotalFifoPnl", "TotalRealizedPnl", "TotalUnrealizedPnl"]


def extract_statement_metadata(xml_data: str) -> dict:
    """Extract statement metadata including fromDate and toDate from Flex XML."""
    meta = {"fromDate": "", "toDate": "", "period": "", "whenGenerated": ""}
    try:
        root = ET.fromstring(xml_data)
        stmt = root.find(".//FlexStatement")
        if stmt is not None:
            raw_from = (stmt.get("fromDate") or "").strip()
            raw_to = (stmt.get("toDate") or "").strip()

            # Format YYYYMMDD to YYYY-MM-DD
            if len(raw_from) == 8 and raw_from.isdigit():
                meta["fromDate"] = f"{raw_from[:4]}-{raw_from[4:6]}-{raw_from[6:]}"
            else:
                meta["fromDate"] = raw_from

            if len(raw_to) == 8 and raw_to.isdigit():
                meta["toDate"] = f"{raw_to[:4]}-{raw_to[4:6]}-{raw_to[6:]}"
            else:
                meta["toDate"] = raw_to

            meta["period"] = (stmt.get("period") or "").strip()
            meta["whenGenerated"] = (stmt.get("whenGenerated") or "").strip()
    except (ET.ParseError, AttributeError, ValueError) as e:
        print(f"Warning: Failed to extract statement metadata: {e}")

    return meta


def select_sampled_underlyings(
    underlyings: Iterable[str],
    sample_rate: float = 0.3,
    random_state: int | None = None,
) -> set[str]:
    """Select a deterministic or random subset of unique underlying symbols."""
    if not 0.0 <= sample_rate <= 1.0:
        raise ValueError(f"sample_rate must be between 0.0 and 1.0, got {sample_rate}")

    unique_symbols = sorted(
        {str(u).strip() for u in underlyings if pd.notna(u) and str(u).strip()}
    )
    if not unique_symbols or sample_rate <= 0.0:
        return set()
    if sample_rate >= 1.0:
        return set(unique_symbols)

    rng = random.Random(random_state)
    count = min(len(unique_symbols), max(1, round(len(unique_symbols) * sample_rate)))
    return set(rng.sample(unique_symbols, count))


def build_jitter_factors(
    underlyings: Iterable[str],
    jitter: float = 0.35,
    random_state: int | None = None,
) -> dict[str, float]:
    """Build per-underlying multiplicative scale factors within [1 - jitter, 1 + jitter]."""
    if not 0.0 <= jitter <= 0.9:
        raise ValueError(f"jitter must be between 0.0 and 0.9, got {jitter}")

    unique_symbols = sorted(
        {str(u).strip() for u in underlyings if pd.notna(u) and str(u).strip()}
    )
    if not unique_symbols:
        return {}
    if jitter == 0.0:
        return {sym: 1.0 for sym in unique_symbols}

    rng = random.Random(random_state)
    return {
        sym: rng.uniform(1.0 - jitter, 1.0 + jitter) for sym in unique_symbols
    }


def apply_pnl_jitter(
    df: pd.DataFrame,
    jitter_factors: dict[str, float] | None = None,
    jitter: float | None = None,
    random_state: int | None = None,
) -> pd.DataFrame:
    """Scale Total, Realized, and Unrealized PnL uniformly per underlying symbol."""
    if df.empty or (jitter_factors is None and jitter is None):
        return df

    factors = (
        jitter_factors
        if jitter_factors is not None
        else build_jitter_factors(
            df["UnderlyingSymbol"], jitter=jitter, random_state=random_state
        )
    )
    out = df.copy()
    scales = out["UnderlyingSymbol"].map(factors).fillna(1.0)
    for col in PNL_COLUMNS:
        out[col] = out[col] * scales
    return out


def sample_portfolio(
    df: pd.DataFrame,
    sample_rate: float = 0.3,
    random_state: int | None = None,
    allowed_underlyings: set[str] | None = None,
) -> pd.DataFrame:
    """Sample portfolio by whole UnderlyingSymbol, keeping all contracts per selected symbol."""
    if not 0.0 <= sample_rate <= 1.0:
        raise ValueError(f"sample_rate must be between 0.0 and 1.0, got {sample_rate}")
    if df.empty or (allowed_underlyings is None and sample_rate >= 1.0):
        return df
    if sample_rate <= 0.0:
        return df.iloc[0:0].copy()

    keep_symbols = (
        allowed_underlyings
        if allowed_underlyings is not None
        else select_sampled_underlyings(
            df["UnderlyingSymbol"],
            sample_rate=sample_rate,
            random_state=random_state,
        )
    )
    total_underlyings = int(df["UnderlyingSymbol"].nunique())
    sampled = df[df["UnderlyingSymbol"].isin(keep_symbols)].reset_index(drop=True)
    kept_underlyings = int(sampled["UnderlyingSymbol"].nunique())
    print(
        f"Sampled {kept_underlyings}/{total_underlyings} underlyings "
        f"({len(sampled)}/{len(df)} records, {sample_rate * 100:.0f}%)"
    )
    return sampled


def _resolve_sub_category(el: ET.Element) -> str:
    """Resolve instrument subcategory from Flex XML attributes."""
    sub_cat = (el.get("subCategory") or "").strip().upper()
    if sub_cat:
        return sub_cat
    put_call = (el.get("putCall") or "").strip().upper()
    if put_call in {"C", "P"}:
        return put_call
    asset_cat = (el.get("assetCategory") or "").strip().upper()
    if asset_cat == "STK":
        return "COMMON"
    return ""


def _build_record(
    el: ET.Element,
    *,
    total_pnl: float,
    realized_pnl: float,
    unrealized_pnl: float,
) -> dict | None:
    """Normalize a single XML performance, trade, or open-position element."""
    symbol = (el.get("symbol") or "").strip()
    raw_underlying = (el.get("underlyingSymbol") or "").strip()
    underlying = raw_underlying or symbol
    desc = (el.get("description") or "").strip()

    # Filter out IBKR's portfolio summary row ('Total (All Assets)')
    if desc.lower().startswith("total") or (not symbol and not underlying):
        return None

    sub_cat = _resolve_sub_category(el)
    is_fx_or_cash = (not raw_underlying and not sub_cat) or (
        (el.get("assetCategory") or "").strip().upper() == "CASH"
    )
    return {
        "Symbol": symbol,
        "UnderlyingSymbol": underlying,
        "SubCategory": sub_cat,
        "Description": desc,
        "TotalFifoPnl": total_pnl,
        "TotalRealizedPnl": realized_pnl,
        "TotalUnrealizedPnl": unrealized_pnl,
        "_is_fx_or_cash": is_fx_or_cash,
    }


def _float_attr(el: ET.Element, name: str, default: float = 0.0) -> float:
    return float(el.get(name, default) or default)


def parse_xml_to_df(
    xml_data: str,
    sample_rate: float | None = None,
    random_state: int | None = None,
    allowed_underlyings: set[str] | None = None,
    jitter_factors: dict[str, float] | None = None,
    jitter: float | None = None,
) -> pd.DataFrame:
    """Parse IBKR Flex statement XML into a pandas DataFrame.

    Prioritizes FIFOPerformanceSummaryUnderlying to prevent double counting.
    Falls back to individual Trade and OpenPosition tags if summary is missing.
    """
    root = ET.fromstring(xml_data)
    records = []

    # Primary source: FIFO Performance Summary Underlying
    for item in root.iter("FIFOPerformanceSummaryUnderlying"):
        rec = _build_record(
            item,
            total_pnl=_float_attr(item, "totalFifoPnl"),
            realized_pnl=_float_attr(item, "totalRealizedPnl"),
            unrealized_pnl=_float_attr(item, "totalUnrealizedPnl"),
        )
        if rec is not None:
            records.append(rec)

    # Fallback only: parse Trade and OpenPosition if no FIFOPerformanceSummaryUnderlying records exist
    if not records:
        for trade in root.iter("Trade"):
            fx_rate = _float_attr(trade, "fxRateToBase", 1.0)
            realized = _float_attr(trade, "fifoPnlRealized") * fx_rate
            rec = _build_record(
                trade,
                total_pnl=realized,
                realized_pnl=realized,
                unrealized_pnl=0.0,
            )
            if rec is not None:
                records.append(rec)

        for pos in root.iter("OpenPosition"):
            fx_rate = _float_attr(pos, "fxRateToBase", 1.0)
            unrealized = _float_attr(pos, "fifoPnlUnrealized") * fx_rate
            rec = _build_record(
                pos,
                total_pnl=unrealized,
                realized_pnl=0.0,
                unrealized_pnl=unrealized,
            )
            if rec is not None:
                records.append(rec)

    df = pd.DataFrame(records)
    if df.empty:
        print("Warning: No records found in Flex report XML.")
        df = pd.DataFrame(columns=EMPTY_PORTFOLIO_COLUMNS)
    else:
        df["Theme"] = [
            get_theme_for_symbol(sym, is_fx_or_cash=bool(is_fx))
            for sym, is_fx in zip(df["UnderlyingSymbol"], df["_is_fx_or_cash"])
        ]
        df = df.drop(columns=["_is_fx_or_cash"])

    if sample_rate is not None:
        df = sample_portfolio(
            df,
            sample_rate=sample_rate,
            random_state=random_state,
            allowed_underlyings=allowed_underlyings,
        )

    if jitter_factors is not None or jitter is not None:
        df = apply_pnl_jitter(
            df,
            jitter_factors=jitter_factors,
            jitter=jitter,
            random_state=random_state,
        )

    return df
