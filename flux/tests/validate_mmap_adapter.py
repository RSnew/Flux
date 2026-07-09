#!/usr/bin/env python3
"""Validate MMapAdapter open/inspect/close lifecycle."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "adapters" / "stable" / "security_stable_v1.adpt"


def assert_fd_closed(fd: int) -> None:
    try:
        os.fstat(fd)
    except OSError:
        return
    raise AssertionError(f"file descriptor {fd} is still open")


def validate_single_open_close() -> None:
    adapter = adpt_v1.MMapAdapter.open(FIXTURE)
    fd = adapter.file_descriptor
    if fd is None:
        raise AssertionError("MMapAdapter did not expose an open file descriptor")
    if not adapter.is_open:
        raise AssertionError("MMapAdapter should be open after open()")
    if adapter.file_size != FIXTURE.stat().st_size:
        raise AssertionError("MMapAdapter file_size mismatch")
    if adapter.mapped_size != adapter.file_size:
        raise AssertionError("MMapAdapter mapped_size must match fixture size")
    if adapter.mapping[:8] != adpt_v1.MAGIC:
        raise AssertionError("MMapAdapter mapping does not expose ADPT magic")
    if adapter.metadata["adapter_id"] != "security_stable_v1":
        raise AssertionError("MMapAdapter metadata adapter_id mismatch")
    if adapter.package.header.tensor_count != 2:
        raise AssertionError("MMapAdapter package tensor_count mismatch")

    adapter.close()
    if adapter.is_open:
        raise AssertionError("MMapAdapter should report closed after close()")
    if adapter.file_descriptor is not None:
        raise AssertionError("MMapAdapter file descriptor should be cleared after close()")
    assert_fd_closed(fd)

    try:
        _ = adapter.mapping
    except RuntimeError as exc:
        if "closed" not in str(exc):
            raise
    else:
        raise AssertionError("MMapAdapter.mapping should fail after close()")

    adapter.close()


def validate_context_manager() -> None:
    with adpt_v1.MMapAdapter.open(FIXTURE) as adapter:
        if not adapter.is_open:
            raise AssertionError("context-managed adapter did not open")
        if adapter.metadata["domain"] != "security":
            raise AssertionError("context-managed metadata mismatch")
    if adapter.is_open:
        raise AssertionError("context-managed adapter did not close")


def validate_repeated_open_close() -> None:
    for _ in range(16):
        with adpt_v1.MMapAdapter.open(FIXTURE) as adapter:
            if adapter.mapping[:8] != adpt_v1.MAGIC:
                raise AssertionError("repeated mmap open exposed bad magic")


def validate_zero_byte_error() -> None:
    with tempfile.TemporaryDirectory(prefix="adpt-mmap-") as temp_dir:
        zero = Path(temp_dir) / "zero.adpt"
        zero.write_bytes(b"")
        try:
            adpt_v1.MMapAdapter.open(zero)
        except adpt_v1.ADPTParseError as exc:
            if "zero-byte adapter" not in str(exc):
                raise AssertionError(f"unexpected zero-byte error: {exc}") from exc
        else:
            raise AssertionError("zero-byte adapter should fail before mmap")


def main() -> int:
    validate_single_open_close()
    validate_context_manager()
    validate_repeated_open_close()
    validate_zero_byte_error()
    print(f"ok mmap adapter lifecycle {FIXTURE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, adpt_v1.ADPTParseError) as exc:
        print(f"mmap adapter validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
