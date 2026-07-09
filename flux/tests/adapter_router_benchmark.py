#!/usr/bin/env python3
"""Run router + registry + cache benchmark prompts and print JSON records."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import adpt_v1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry_root", type=Path, help="Directory with stable/candidate/archive adapters")
    parser.add_argument(
        "--prompt-file",
        required=True,
        type=Path,
        help="JSON array of {case, prompt} records",
    )
    parser.add_argument("--base-model-id", default="qwen2.5-1.5b")
    parser.add_argument("--top-k", type=int, default=1)
    parser.add_argument(
        "--router",
        choices=("embedding", "keyword"),
        default="embedding",
        help="Router implementation to benchmark",
    )
    parser.add_argument(
        "--backend",
        default="mock-adapter-runtime",
        help="Runtime backend label for adapter benchmark records",
    )
    parser.add_argument("--max-items", type=int, default=8, help="AdapterCache max_items")
    parser.add_argument(
        "--max-memory-bytes",
        type=int,
        default=None,
        help="AdapterCache max_memory_bytes; defaults to total registry adapter bytes",
    )
    parser.add_argument(
        "--as-of",
        default=None,
        help="Inclusive adapter valid_from date used by registry/router selection",
    )
    parser.add_argument(
        "--created-at",
        default="2026-07-08T00:00:00Z",
        help="Timestamp recorded in telemetry events",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    prompt_cases = adpt_v1.load_router_benchmark_prompt_cases(args.prompt_file)
    records = adpt_v1.run_router_benchmark(
        args.registry_root,
        prompt_cases,
        base_model_id=args.base_model_id,
        top_k=args.top_k,
        router_kind=args.router,
        backend=args.backend,
        max_items=args.max_items,
        max_memory_bytes=args.max_memory_bytes,
        as_of=args.as_of,
        created_at=args.created_at,
    )
    print(adpt_v1.router_benchmark_v1_records_json(records), end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter router benchmark failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
