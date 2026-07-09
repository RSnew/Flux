#!/usr/bin/env python3
"""Validate strict ADPT v1 parser success and negative error handling."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
POSITIVE_FIXTURES = (
    FIXTURE_ROOT / "stable" / "security_stable_v1.adpt",
    FIXTURE_ROOT / "candidate" / "code_candidate_v1.adpt",
    FIXTURE_ROOT / "archive" / "flux_archive_v1.adpt",
)


def pack_header(header: adpt_v1.ADPTHeader, *, checksum: bytes | None = None) -> bytes:
    return adpt_v1.HEADER_STRUCT.pack(
        header.magic,
        header.version,
        header.header_len,
        header.flags,
        header.adapter_id_len,
        header.domain_len,
        header.base_model_id_len,
        header.dtype_code,
        header.rank,
        header.tensor_count,
        header.metadata_len,
        header.tensor_index_len,
        header.tensor_data_len,
        header.metadata_offset,
        header.tensor_index_offset,
        header.tensor_data_offset,
        checksum if checksum is not None else header.checksum,
        header.reserved,
    )


def write_checksum(data: bytearray) -> None:
    data[
        adpt_v1.CHECKSUM_OFFSET : adpt_v1.CHECKSUM_OFFSET + adpt_v1.CHECKSUM_LEN
    ] = b"\x00" * adpt_v1.CHECKSUM_LEN
    digest = hashlib.sha256(data).digest()
    data[
        adpt_v1.CHECKSUM_OFFSET : adpt_v1.CHECKSUM_OFFSET + adpt_v1.CHECKSUM_LEN
    ] = digest


def mutate_header(
    source: Path,
    destination: Path,
    transform: Callable[[adpt_v1.ADPTHeader], adpt_v1.ADPTHeader],
    *,
    recompute_checksum: bool,
) -> None:
    data = bytearray(source.read_bytes())
    header = transform(adpt_v1._parse_header(data))
    data[: adpt_v1.HEADER_LEN] = pack_header(
        header,
        checksum=b"\x00" * adpt_v1.CHECKSUM_LEN if recompute_checksum else header.checksum,
    )
    if recompute_checksum:
        write_checksum(data)
    destination.write_bytes(data)


def mutate_json_section(
    source: Path,
    destination: Path,
    section_name: str,
    transform: Callable[[Any], Any],
) -> None:
    data = bytearray(source.read_bytes())
    header = adpt_v1._parse_header(data)
    if section_name == "metadata":
        offset = header.metadata_offset
        length = header.metadata_len
    elif section_name == "tensor_index":
        offset = header.tensor_index_offset
        length = header.tensor_index_len
    else:
        raise AssertionError(f"unknown section: {section_name}")

    value = json.loads(bytes(data[offset : offset + length]).decode("utf-8"))
    updated = json.dumps(transform(value), sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(updated) != length:
        raise AssertionError(
            f"{section_name} mutation must preserve byte length: {len(updated)} != {length}"
        )
    data[offset : offset + length] = updated
    write_checksum(data)
    destination.write_bytes(data)


def positive_fixture_checks() -> None:
    for path in POSITIVE_FIXTURES:
        package = adpt_v1.parse_adpt(path)
        expected_id = path.stem
        if package.metadata["adapter_id"] != expected_id:
            raise AssertionError(f"{path}: adapter_id mismatch")
        if package.header.tensor_count != len(package.tensor_index):
            raise AssertionError(f"{path}: tensor count mismatch")
        if not package.checksum_ok:
            raise AssertionError(f"{path}: checksum_ok must be true")
        print(
            "ok valid",
            path.relative_to(ROOT),
            package.metadata["domain"],
            package.metadata["status"],
            f"{package.file_size} bytes",
        )


def expect_parse_error(path: Path, expected_message: str) -> None:
    try:
        adpt_v1.parse_adpt(path)
    except adpt_v1.ADPTParseError as exc:
        message = str(exc)
        if expected_message not in message:
            raise AssertionError(
                f"{path.name}: expected {expected_message!r}, got {message!r}"
            ) from exc
        print(f"ok invalid {path.name}: {message}")
    else:
        raise AssertionError(f"{path.name}: expected parse failure")


def build_negative_fixtures(temp_dir: Path) -> list[tuple[Path, str]]:
    source = POSITIVE_FIXTURES[0]
    negative_root = temp_dir / "negative"
    negative_root.mkdir(parents=True)

    bad_magic = negative_root / "bad_magic.adpt"
    data = bytearray(source.read_bytes())
    data[:8] = b"BADPTv1!"
    bad_magic.write_bytes(data)

    unsupported_version = negative_root / "unsupported_version.adpt"
    mutate_header(
        source,
        unsupported_version,
        lambda h: adpt_v1.ADPTHeader(
            h.magic,
            2,
            h.header_len,
            h.flags,
            h.adapter_id_len,
            h.domain_len,
            h.base_model_id_len,
            h.dtype_code,
            h.rank,
            h.tensor_count,
            h.metadata_len,
            h.tensor_index_len,
            h.tensor_data_len,
            h.metadata_offset,
            h.tensor_index_offset,
            h.tensor_data_offset,
            h.checksum,
            h.reserved,
        ),
        recompute_checksum=True,
    )

    truncated = negative_root / "truncated.adpt"
    truncated.write_bytes(source.read_bytes()[:32])

    bad_checksum = negative_root / "bad_checksum.adpt"
    data = bytearray(source.read_bytes())
    data[-1] ^= 0x01
    bad_checksum.write_bytes(data)

    invalid_metadata_len = negative_root / "invalid_metadata_len.adpt"
    mutate_header(
        source,
        invalid_metadata_len,
        lambda h: adpt_v1.ADPTHeader(
            h.magic,
            h.version,
            h.header_len,
            h.flags,
            h.adapter_id_len,
            h.domain_len,
            h.base_model_id_len,
            h.dtype_code,
            h.rank,
            h.tensor_count,
            0,
            h.tensor_index_len,
            h.tensor_data_len,
            h.metadata_offset,
            h.tensor_index_offset,
            h.tensor_data_offset,
            h.checksum,
            h.reserved,
        ),
        recompute_checksum=True,
    )

    invalid_tensor_range = negative_root / "invalid_tensor_range.adpt"

    def make_bad_range(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        records[1] = dict(records[1])
        records[1]["data_offset"] = 99
        return records

    mutate_json_section(source, invalid_tensor_range, "tensor_index", make_bad_range)

    return [
        (bad_magic, "bad magic"),
        (unsupported_version, "unsupported version: 2"),
        (truncated, "truncated file"),
        (bad_checksum, "bad checksum"),
        (invalid_metadata_len, "invalid metadata length"),
        (invalid_tensor_range, "invalid tensor range"),
    ]


def main() -> int:
    positive_fixture_checks()

    with tempfile.TemporaryDirectory(prefix="adpt-parser-") as temp_dir:
        for path, expected_message in build_negative_fixtures(Path(temp_dir)):
            expect_parse_error(path, expected_message)

    print("adpt parser positive and negative fixtures ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, struct.error) as exc:
        print(f"adpt parser validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
