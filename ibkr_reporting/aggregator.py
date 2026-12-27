"""Data aggregation and payload serialization for the IBKR dashboard."""

import pandas as pd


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
        ticker_summary = (
            df_slice.groupby(["Theme", "UnderlyingSymbol"])
            .agg(
                Description=("Description", "first"),
                TotalFifoPnl=("TotalFifoPnl", "sum"),
                RealizedPnl=("TotalRealizedPnl", "sum"),
                UnrealizedPnl=("TotalUnrealizedPnl", "sum"),
                Count=("Symbol", "count"),
            )
            .reset_index()
        )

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
