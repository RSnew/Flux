#!/usr/bin/env python3
"""Validate hot/cold expert tiering design guardrails."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "hot-cold-expert-tiering.md"


REQUIRED_SNIPPETS = (
    "PowerInfer",
    "MoE-Infinity",
    "Hot expert",
    "Warm expert",
    "Cold expert",
    "hot expert residency",
    "cold expert offload",
    "adapter mmap bytes",
    "KV cache bytes",
    "expert_activation_probability",
    "expected_load_ms",
    "No implementation until adapter v1 is stable",
    "ExpertCache",
    "expert runtime worker",
)


DISALLOWED_IMPLEMENTATION_PATHS = (
    ROOT / "flux" / "tests" / "hot_cold_expert_tiering.py",
    ROOT / "flux" / "tests" / "expert_cache.py",
    ROOT / "flux" / "tests" / "expert_router.py",
    ROOT / "flux" / "runtime" / "expert_runtime.c",
    ROOT / "flux" / "runtime" / "expert_runtime.cpp",
    ROOT / "flux" / "runtime" / "expert_runtime_worker.c",
    ROOT / "flux" / "runtime" / "expert_runtime_worker.cpp",
)


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    missing = [snippet for snippet in REQUIRED_SNIPPETS if snippet not in text]
    if missing:
        raise AssertionError(f"hot/cold expert tiering doc missing snippets: {missing}")


def validate_no_expert_runtime_implementation() -> None:
    existing = [path for path in DISALLOWED_IMPLEMENTATION_PATHS if path.exists()]
    if existing:
        relative = [str(path.relative_to(ROOT)) for path in existing]
        raise AssertionError(
            "task 7.5 must not add expert runtime implementation files: "
            f"{relative}"
        )


def main() -> int:
    validate_doc()
    validate_no_expert_runtime_implementation()
    print("hot/cold expert tiering validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError) as exc:
        print(f"hot/cold expert tiering validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
