#!/usr/bin/env python3
"""Run the mock llama.cpp LoRA attach lifecycle and print prototype JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import adpt_v1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", type=Path, help="Path to an .adpt file")
    parser.add_argument("--prompt", required=True, help="Prompt used for generation")
    parser.add_argument(
        "--base-path",
        type=Path,
        default=Path("/models/qwen2.5-1.5b.gguf"),
        help="Base GGUF path used by the runtime contract",
    )
    parser.add_argument(
        "--base-model-id",
        default="qwen2.5-1.5b",
        help="Base model id expected by adapter metadata",
    )
    parser.add_argument(
        "--backend",
        default="mock-adapter-runtime",
        help="Backend label; llama.cpp remains unavailable unless explicitly wired",
    )
    parser.add_argument("--scale", type=float, default=0.75, help="LoRA adapter scale")
    parser.add_argument("--max-tokens", type=int, default=8, help="Generation token cap")
    parser.add_argument(
        "--max-memory-bytes",
        type=int,
        default=None,
        help="AdapterCache max_memory_bytes; defaults to adapter file size",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    record = adpt_v1.run_llamacpp_lora_attach_prototype(
        args.adapter,
        prompt=args.prompt,
        base_path=args.base_path,
        base_model_id=args.base_model_id,
        backend=args.backend,
        scale=args.scale,
        max_tokens=args.max_tokens,
        max_memory_bytes=args.max_memory_bytes,
    )
    print(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, adpt_v1.ADPTParseError, adpt_v1.RuntimeAPIError) as exc:
        print(f"llama.cpp LoRA attach prototype failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
