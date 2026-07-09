#!/usr/bin/env python3
"""Smoke-check that the ADPT v1 spec freezes required header fields."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "docs" / "adpt-v1.md"

REQUIRED_OFFSETS = {
    "0x00": "magic",
    "0x08": "version",
    "0x0a": "header_len",
    "0x0c": "flags",
    "0x10": "adapter_id_len",
    "0x12": "domain_len",
    "0x14": "base_model_id_len",
    "0x16": "dtype",
    "0x18": "rank",
    "0x1c": "tensor_count",
    "0x20": "metadata_len",
    "0x28": "tensor_index_len",
    "0x30": "tensor_data_len",
    "0x38": "metadata_offset",
    "0x40": "tensor_index_offset",
    "0x48": "tensor_data_offset",
    "0x50": "checksum",
    "0x70": "reserved",
}

REQUIRED_ALIGNMENT_TEXT = [
    "header_len` MUST be a multiple of 64",
    "metadata_offset` MUST be 64-byte aligned",
    "tensor_index_offset` MUST be 8-byte aligned",
    "tensor_data_offset` MUST be 64-byte aligned",
    "padding bytes MUST be zero",
]


def main() -> int:
    text = SPEC_PATH.read_text(encoding="utf-8")
    missing = []

    for offset, field in REQUIRED_OFFSETS.items():
        if offset not in text or f"`{field}`" not in text:
            missing.append(f"{offset} {field}")

    for phrase in REQUIRED_ALIGNMENT_TEXT:
        if phrase not in text:
            missing.append(phrase)

    if missing:
        print("missing ADPT v1 spec requirements:", file=sys.stderr)
        for item in missing:
            print(f"- {item}", file=sys.stderr)
        return 1

    print("adpt v1 spec offsets and alignment rules ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
