#!/usr/bin/env python3
"""Run ADPT AdapterCache pressure benchmark and print JSON."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import adpt_v1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", nargs="+", type=Path, help="Adapter .adpt lookup sequence")
    parser.add_argument("--prompt", required=True, help="Prompt used for benchmark hash")
    parser.add_argument(
        "--backend",
        default="mock-adapter-runtime",
        help="Backend label to include in nested benchmark JSON",
    )
    parser.add_argument("--max-items", type=int, required=True, help="AdapterCache max_items")
    parser.add_argument(
        "--max-memory-bytes",
        type=int,
        required=True,
        help="AdapterCache max_memory_bytes",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    record = adpt_v1.run_cache_pressure_benchmark(
        args.adapter,
        prompt=args.prompt,
        backend=args.backend,
        max_items=args.max_items,
        max_memory_bytes=args.max_memory_bytes,
    )
    print(adpt_v1.cache_pressure_benchmark_v1_json(record), end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter cache pressure benchmark failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
