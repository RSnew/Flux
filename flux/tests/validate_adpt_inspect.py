#!/usr/bin/env python3
"""Validate ADPT inspect CLI normalized JSON output."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
INSPECT = ROOT / "flux" / "tests" / "adpt_inspect.py"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "adapters" / "stable" / "security_stable_v1.adpt"
GOLDEN = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "expected_security_stable_v1.inspect.json"
)


def main() -> int:
    result = subprocess.run(
        [sys.executable, str(INSPECT), str(FIXTURE)],
        cwd=ROOT,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return result.returncode

    expected = GOLDEN.read_text(encoding="utf-8").strip() + "\n"
    if result.stdout != expected:
        print("adpt inspect golden diff failed", file=sys.stderr)
        print("expected:", file=sys.stderr)
        print(expected, file=sys.stderr)
        print("actual:", file=sys.stderr)
        print(result.stdout, file=sys.stderr)
        return 1

    payload = json.loads(result.stdout)
    required_fields = {
        "adapter_id",
        "domain",
        "base_model_id",
        "status",
        "rank",
        "dtype",
        "tensor_count",
        "size_mib",
        "checksum_ok",
    }
    missing = sorted(required_fields - set(payload))
    if missing:
        print(f"inspect output missing field: {missing[0]}", file=sys.stderr)
        return 1

    print(f"ok inspect {FIXTURE.relative_to(ROOT)} matches golden JSON")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
