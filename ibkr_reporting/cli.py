"""Main application entry point for IBKR report generation."""

import argparse
import sys

from .flex_client import TIME_SLICE_CONFIG, get_time_slice_reports
from .parser import (
    apply_pnl_jitter,
    build_jitter_factors,
    extract_statement_metadata,
    parse_xml_to_df,
    sample_portfolio,
    select_sampled_underlyings,
)
from .report_generator import generate_html_report


def main(
    argv: list[str] | None = None,
    sample_rate: float | None = None,
    jitter: float | None = None,
) -> int:
    """Run full IBKR report generation pipeline with multi-time-slice support."""
    arg_parser = argparse.ArgumentParser(description="IBKR report generation pipeline.")
    arg_parser.add_argument(
        "--slices",
        type=str,
        default="7d,30d,ytd",
        help="Comma-separated time slices to generate (default: '7d,30d,ytd').",
    )
    arg_parser.add_argument(
        "--sample-rate",
        type=float,
        nargs="?",
        const=0.3,
        default=None,
        metavar="RATE",
        help="Fraction of underlying symbols to sample (0.0 to 1.0, default: 0.3 if flag passed without value).",
    )
    arg_parser.add_argument(
        "--jitter",
        type=float,
        nargs="?",
        const=0.35,
        default=None,
        metavar="AMP",
        help="Scale per-underlying PnL randomly within [1-AMP, 1+AMP] (0.0 to 0.9, default: 0.35 if flag passed without value).",
    )
    arg_parser.add_argument(
        "--output",
        type=str,
        default="public/index.html",
        help="Destination path for HTML dashboard (default: public/index.html).",
    )
    arg_parser.add_argument(
        "--seed",
        type=int,
        default=None,
        metavar="INT",
        help="Random seed for reproducible sampling and jitter (default: None for fresh randomness each run).",
    )
    args = arg_parser.parse_args(argv)

    effective_sample_rate = sample_rate if sample_rate is not None else args.sample_rate
    effective_jitter = jitter if jitter is not None else args.jitter

    if effective_sample_rate is not None and not 0.0 <= effective_sample_rate <= 1.0:
        print(
            f"Error: --sample-rate must be between 0.0 and 1.0 (got {effective_sample_rate}).",
            file=sys.stderr,
        )
        return 1

    if effective_jitter is not None and not 0.0 <= effective_jitter <= 0.9:
        print(
            f"Error: --jitter must be between 0.0 and 0.9 (got {effective_jitter}).",
            file=sys.stderr,
        )
        return 1

    try:
        requested_slices = [
            s.strip().lower() for s in args.slices.split(",") if s.strip()
        ]
        if not requested_slices:
            raise ValueError("No time slices requested.")

        print(
            f"1. Fetching / resolving Flex reports for slices: {', '.join(requested_slices)}..."
        )
        slice_xmls = get_time_slice_reports(requested_slices=requested_slices)

        if not slice_xmls:
            raise RuntimeError(
                f"No requested time slices could be retrieved ({', '.join(requested_slices)})."
            )

        print("2. Parsing Flex reports and extracting metadata...")
        parsed_slices = {}
        union_underlyings: set[str] = set()
        for slice_key, xml_data in slice_xmls.items():
            meta = extract_statement_metadata(xml_data)
            df_raw = parse_xml_to_df(xml_data)
            if not df_raw.empty:
                union_underlyings.update(
                    df_raw["UnderlyingSymbol"].dropna().astype(str).tolist()
                )
            cfg = TIME_SLICE_CONFIG.get(slice_key, {})
            period_str = ""
            if meta.get("fromDate") and meta.get("toDate"):
                period_str = f"Reporting Period: {meta['fromDate']} to {meta['toDate']}"
            parsed_slices[slice_key] = {
                "label": cfg.get("label", slice_key.upper()),
                "title": cfg.get("title", slice_key.upper()),
                "period": period_str,
                "df": df_raw,
            }

        allowed_underlyings = (
            select_sampled_underlyings(
                union_underlyings,
                sample_rate=effective_sample_rate,
                random_state=args.seed,
            )
            if effective_sample_rate is not None
            else None
        )
        jitter_factors = (
            build_jitter_factors(
                union_underlyings,
                jitter=effective_jitter,
                random_state=args.seed,
            )
            if effective_jitter is not None
            else None
        )

        slices_data = {}
        for slice_key, sinfo in parsed_slices.items():
            df_slice = sinfo["df"]
            if effective_sample_rate is not None:
                df_slice = sample_portfolio(
                    df_slice,
                    sample_rate=effective_sample_rate,
                    allowed_underlyings=allowed_underlyings,
                )
            if jitter_factors is not None:
                df_slice = apply_pnl_jitter(df_slice, jitter_factors=jitter_factors)

            slices_data[slice_key] = {
                "label": sinfo["label"],
                "title": sinfo["title"],
                "period": sinfo["period"],
                "df": df_slice,
            }
            print(
                f"   [{sinfo['label']}] {len(df_slice)} records | {sinfo['period']}"
            )

        print("3. Generating dashboard HTML...")
        default_slice = (
            "ytd" if "ytd" in slices_data else next(iter(slices_data.keys()))
        )
        generate_html_report(
            slices_data, output_path=args.output, default_slice=default_slice
        )

        print(f"Successfully built {args.output}")
        return 0
    except (RuntimeError, ValueError, TimeoutError, OSError, KeyError) as e:
        print(f"Error during report generation: {e}", file=sys.stderr)
        return 1
