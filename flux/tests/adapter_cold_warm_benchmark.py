#!/usr/bin/env python3
"""Run a cold-vs-warm ADPT cache benchmark and print JSON records."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import adpt_v1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", type=Path, help="Path to an .adpt file")
    parser.add_argument("--prompt", required=True, help="Prompt used for the benchmark hash")
    parser.add_argument(
        "--backend",
        default="mock-adapter-runtime",
        help="Backend label to include in benchmark JSON",
    )
    parser.add_argument("--max-items", type=int, default=1, help="AdapterCache max_items")
    parser.add_argument(
        "--max-memory-bytes",
        type=int,
        default=None,
        help="AdapterCache max_memory_bytes; defaults to adapter file size",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    records = adpt_v1.run_cold_warm_adapter_benchmark(
        args.adapter,
        prompt=args.prompt,
        backend=args.backend,
        max_items=args.max_items,
        max_memory_bytes=args.max_memory_bytes,
    )
    print(adpt_v1.benchmark_v1_records_json(records), end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter cold/warm benchmark failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
