#!/usr/bin/env python3
"""Validate the local resource budget preflight script."""

from __future__ import annotations

import subprocess
import sys
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_resource_budget.sh"


REQUIRED_SNIPPETS = (
    "resource_budget_check_v1",
    "/Volumes/Mac",
    "/System/Volumes/Data",
    "[disk]",
    "[rss]",
    "rss_mib=",
    "[memory pressure]",
    "[swap usage]",
    "[page cache]",
)


def main() -> int:
    if not SCRIPT.exists():
        raise AssertionError(f"missing script: {SCRIPT}")

    result = subprocess.run(
        ["bash", str(SCRIPT), str(os.getpid())],
        cwd=ROOT,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        raise AssertionError(
            "resource budget script failed: "
            f"exit={result.returncode} stderr={result.stderr.strip()}"
        )

    missing = [snippet for snippet in REQUIRED_SNIPPETS if snippet not in result.stdout]
    if missing:
        raise AssertionError(f"resource budget output missing snippets: {missing}")

    if "swap usage" not in result.stdout.lower():
        raise AssertionError("resource budget output must name swap usage")
    if "memory pressure" not in result.stdout.lower():
        raise AssertionError("resource budget output must name memory pressure")

    print("resource budget check validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(f"resource budget check validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
