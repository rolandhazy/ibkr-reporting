"""Data aggregation and payload serialization for the IBKR dashboard."""

import pandas as pd

PRIMARY_SUBCATEGORIES = {"COMMON", "ETF", "ADR"}


def _select_canonical_descriptions(df_slice: pd.DataFrame) -> pd.Series:
    """Prefer equity/ETF/ADR descriptions over option contract names per group."""
    if df_slice.empty:
        return pd.Series(dtype=object)

    descs = df_slice["Description"].fillna("").astype(str).str.strip()
    has_desc = descs.ne("")

    if "SubCategory" in df_slice.columns:
        sub_cats = (
            df_slice["SubCategory"].fillna("").astype(str).str.strip().str.upper()
        )
        is_primary = sub_cats.isin(PRIMARY_SUBCATEGORIES)
    else:
        is_primary = pd.Series(False, index=df_slice.index)

    # Rank: 0 = primary asset with description, 1 = non-primary with description, 2 = missing description
    rank = pd.Series(2, index=df_slice.index, dtype=int)
    rank = rank.mask(has_desc, 1).mask(has_desc & is_primary, 0)

    work = pd.DataFrame(
        {
            "Theme": df_slice["Theme"],
            "UnderlyingSymbol": df_slice["UnderlyingSymbol"],
            "_desc": descs.where(has_desc, df_slice["UnderlyingSymbol"]),
            "_rank": rank,
        }
    )
    return (
        work.sort_values("_rank", kind="mergesort")
        .groupby(["Theme", "UnderlyingSymbol"], sort=True)["_desc"]
        .first()
    )


def build_slices_payload(
    data: pd.DataFrame | dict[str, dict],
    period_str: str = "",
    default_slice: str = "ytd",
) -> tuple[dict[str, dict], str]:
    """Aggregate portfolio DataFrames into JSON-serializable time-slice payloads."""
    if isinstance(data, pd.DataFrame):
        slices_input = {
            "ytd": {
                "label": "YTD",
                "title": "Year-to-Date",
                "period": period_str,
                "df": data,
            }
        }
    else:
        slices_input = data

    if default_slice not in slices_input:
        default_slice = next(iter(slices_input.keys())) if slices_input else "ytd"

    slices_payload: dict[str, dict] = {}
    for key, sinfo in slices_input.items():
        df_slice = sinfo["df"]
        canonical_descs = _select_canonical_descriptions(df_slice)

        ticker_summary = (
            df_slice.groupby(["Theme", "UnderlyingSymbol"], sort=True)
            .agg(
                TotalFifoPnl=("TotalFifoPnl", "sum"),
                RealizedPnl=("TotalRealizedPnl", "sum"),
                UnrealizedPnl=("TotalUnrealizedPnl", "sum"),
                Count=("Symbol", "count"),
            )
            .reset_index()
        )

        if ticker_summary.empty:
            ticker_summary["Description"] = pd.Series(dtype=object)
        else:
            desc_keys = pd.MultiIndex.from_frame(
                ticker_summary[["Theme", "UnderlyingSymbol"]]
            )
            ticker_summary["Description"] = desc_keys.map(canonical_descs).values
            ticker_summary["Description"] = ticker_summary["Description"].fillna(
                ticker_summary["UnderlyingSymbol"]
            )

        ticker_summary["TotalFifoPnl"] = ticker_summary["TotalFifoPnl"].round(2)
        ticker_summary["RealizedPnl"] = ticker_summary["RealizedPnl"].round(2)
        ticker_summary["UnrealizedPnl"] = ticker_summary["UnrealizedPnl"].round(2)
        ticker_summary["IsActive"] = (
            ticker_summary["UnrealizedPnl"].abs() > 0.001
        ).astype(bool)

        slices_payload[key] = {
            "label": sinfo.get("label", key.upper()),
            "title": sinfo.get("title", key.upper()),
            "period": sinfo.get("period", ""),
            "tickers": ticker_summary.to_dict(orient="records"),
        }

    return slices_payload, default_slice
