#!/usr/bin/env python3
"""Inspect ADPT tensor_data locality and print an SSD layout report."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import adpt_v1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", nargs="+", type=Path, help="Adapter .adpt path")
    parser.add_argument(
        "--max-gap-bytes",
        type=int,
        default=adpt_v1.DEFAULT_LAYOUT_MAX_GAP_BYTES,
        help="Forward gap that still counts as one sequential read window",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    records = tuple(
        adpt_v1.inspect_adpt_ssd_layout(path, max_gap_bytes=args.max_gap_bytes)
        for path in args.adapter
    )
    if len(records) == 1:
        print(adpt_v1.ssd_layout_report_v1_json(records[0]), end="")
    else:
        print(adpt_v1.ssd_layout_report_v1_records_json(records), end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter SSD layout inspect failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
