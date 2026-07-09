#!/usr/bin/env python3
"""Inspect an ADPT package and print normalized JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import adpt_v1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Path to a .adpt package")
    args = parser.parse_args(argv)

    try:
        payload = adpt_v1.inspect_adpt(args.path)
    except (OSError, adpt_v1.ADPTParseError) as exc:
        print(f"adpt inspect failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
