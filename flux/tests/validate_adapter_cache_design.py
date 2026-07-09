#!/usr/bin/env python3
"""Validate the adapter cache tier design note has required policy anchors."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "adapter-cache.md"


REQUIRED_SNIPPETS = (
    "GPU/Metal hot",
    "RAM/page-cache warm",
    "SSD mmap cold",
    "mapped_bytes",
    "logical_adapter_bytes",
    "estimated_resident_bytes",
    "rss_bytes",
    "attach_ms",
    "first_token_ms",
    "eviction_cost",
    "Chameleon",
    "S-LoRA",
    "FASTLIBRA",
    "Explicit Non-Goals For v1",
    "bash scripts/check_resource_budget.sh",
)


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    missing = [snippet for snippet in REQUIRED_SNIPPETS if snippet not in text]
    if missing:
        raise AssertionError(f"adapter cache design missing snippets: {missing}")
    print("adapter cache design validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError) as exc:
        print(f"adapter cache design validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
