#!/usr/bin/env python3
"""Validate auto-continue objective guardrails for the 2T adapter runtime."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT = Path("/Users/rsnew/scripts/codex-auto-continue.sh")


def validate_script_text() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    required_terms = (
        "docs/2t-ai-runtime-goal.md",
        "docs/2t-ai-runtime-task-breakdown.md",
        "docs/2t-ai-runtime-progress.md",
        "Ready Queue",
        "2T 参数规模",
        "参数主要驻留磁盘",
        "mmap/加载/组合局部 adapter/expert/小模型",
        "Flux/OS/app runtime 只是基础设施，不是主目标",
        "AUTO_CONTINUE_DONE",
        "2T adapter runtime builder round",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"auto-continue guardrail missing terms: {missing}")
    if "Flux app builder round" in text or "Flux app round" in text:
        raise AssertionError("Telegram summary must not identify the main objective as Flux app")


def validate_shell_syntax() -> None:
    subprocess.check_call(["bash", "-n", str(SCRIPT)])


def main() -> int:
    validate_script_text()
    validate_shell_syntax()
    print("objective guardrail validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(f"objective guardrail validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
