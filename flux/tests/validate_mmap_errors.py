#!/usr/bin/env python3
"""Validate deterministic MMapAdapter error handling."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]


def expect_open_error(path: Path, expected_message: str) -> None:
    try:
        adpt_v1.MMapAdapter.open(path)
    except adpt_v1.ADPTParseError as exc:
        message = str(exc)
        if expected_message not in message:
            raise AssertionError(
                f"{path.name}: expected {expected_message!r}, got {message!r}"
            ) from exc
        print(f"ok mmap error {path.name}: {message}")
    else:
        raise AssertionError(f"{path.name}: expected mmap open failure")


def validate_missing_file(temp_root: Path) -> None:
    expect_open_error(temp_root / "missing.adpt", "adapter file not found")


def validate_zero_byte(temp_root: Path) -> None:
    zero = temp_root / "zero.adpt"
    zero.write_bytes(b"")
    expect_open_error(zero, "zero-byte adapter")


def validate_permission_denied(temp_root: Path) -> None:
    denied = temp_root / "permission_denied.adpt"
    denied.write_bytes(b"not-a-real-adapter")

    original_access = adpt_v1.os.access

    def deny_adapter(path: object, mode: int) -> bool:
        if Path(path) == denied:
            return False
        return original_access(path, mode)

    adpt_v1.os.access = deny_adapter
    try:
        expect_open_error(denied, "adapter file permission denied")
    finally:
        adpt_v1.os.access = original_access


def validate_short_mapping(temp_root: Path) -> None:
    short = temp_root / "short.adpt"
    short.write_bytes(adpt_v1.MAGIC)
    expect_open_error(short, "truncated file")


def validate_bad_adapter_format(temp_root: Path) -> None:
    bad = temp_root / "bad_format.adpt"
    bad.write_bytes(b"bad-adpt" + (b"\x00" * (adpt_v1.HEADER_LEN - 8)))
    expect_open_error(bad, "bad magic")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="adpt-mmap-errors-") as temp_dir:
        temp_root = Path(temp_dir)
        validate_missing_file(temp_root)
        validate_zero_byte(temp_root)
        validate_permission_denied(temp_root)
        validate_short_mapping(temp_root)
        validate_bad_adapter_format(temp_root)

    print("mmap adapter deterministic error handling ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, adpt_v1.ADPTParseError) as exc:
        print(f"mmap error validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
