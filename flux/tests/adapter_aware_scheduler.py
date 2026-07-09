#!/usr/bin/env python3
"""Simulate FIFO vs adapter-aware scheduling for selected adapter sets."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import adpt_v1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workload-file",
        type=Path,
        default=None,
        help="Optional JSON workload of request_id/arrival_ms/adapter_ids/service_ms records",
    )
    parser.add_argument("--cache-capacity", type=int, default=1)
    parser.add_argument("--batch-window-ms", type=float, default=0.0)
    parser.add_argument("--max-deferral-ms", type=float, default=20.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    workload = None
    if args.workload_file is not None:
        workload = adpt_v1.load_adapter_scheduler_workload(args.workload_file)
    report = adpt_v1.run_adapter_scheduler_simulation(
        workload,
        cache_capacity=args.cache_capacity,
        batch_window_ms=args.batch_window_ms,
        max_deferral_ms=args.max_deferral_ms,
    )
    print(adpt_v1.adapter_scheduler_report_v1_json(report), end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        print(f"adapter-aware scheduler simulation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
