#!/usr/bin/env python3
"""Build a minimal ISO9660 image with an ARM64 EFI El Torito boot image."""

from __future__ import annotations

import argparse
import math
import struct
from pathlib import Path


SECTOR_SIZE = 2048
PVD_LBA = 16
BOOT_RECORD_LBA = 17
TERMINATOR_LBA = 18
LE_PATH_TABLE_LBA = 19
BE_PATH_TABLE_LBA = 20
ROOT_DIRECTORY_LBA = 21
BOOT_CATALOG_LBA = 22
BOOT_IMAGE_LBA = 32


def both_endian_16(value: int) -> bytes:
    return struct.pack("<H", value) + struct.pack(">H", value)


def both_endian_32(value: int) -> bytes:
    return struct.pack("<I", value) + struct.pack(">I", value)


def directory_record(name: bytes, extent: int, size: int, directory: bool) -> bytes:
    name_length = len(name)
    record_length = 33 + name_length + (name_length % 2 == 0)
    record = bytearray(record_length)
    record[0] = record_length
    record[2:10] = both_endian_32(extent)
    record[10:18] = both_endian_32(size)
    record[18:25] = bytes((126, 7, 30, 15, 50, 0, 0))
    record[25] = 0x02 if directory else 0
    record[28:32] = both_endian_16(1)
    record[32] = name_length
    record[33 : 33 + name_length] = name
    return bytes(record)


def volume_descriptor(descriptor_type: int) -> bytearray:
    descriptor = bytearray(SECTOR_SIZE)
    descriptor[0] = descriptor_type
    descriptor[1:6] = b"CD001"
    descriptor[6] = 1
    return descriptor


def build_iso(boot_image: bytes) -> bytearray:
    boot_sectors = math.ceil(len(boot_image) / SECTOR_SIZE)
    total_sectors = BOOT_IMAGE_LBA + boot_sectors
    iso = bytearray(total_sectors * SECTOR_SIZE)

    root_record = directory_record(
        b"\x00", ROOT_DIRECTORY_LBA, SECTOR_SIZE, directory=True
    )
    path_table = bytearray(10)
    path_table[0] = 1
    struct.pack_into("<I", path_table, 2, ROOT_DIRECTORY_LBA)
    struct.pack_into("<H", path_table, 6, 1)
    path_table[8] = 0

    pvd = volume_descriptor(1)
    pvd[8:40] = b"FLUXOS ARM64".ljust(32)
    pvd[40:72] = b"FLUXOS_ARM64".ljust(32)
    pvd[80:88] = both_endian_32(total_sectors)
    pvd[120:124] = both_endian_16(1)
    pvd[124:128] = both_endian_16(1)
    pvd[128:132] = both_endian_16(SECTOR_SIZE)
    pvd[132:140] = both_endian_32(len(path_table))
    struct.pack_into("<I", pvd, 140, LE_PATH_TABLE_LBA)
    struct.pack_into(">I", pvd, 148, BE_PATH_TABLE_LBA)
    pvd[156 : 156 + len(root_record)] = root_record
    pvd[190:318] = b"FLUXOS".ljust(128)
    pvd[318:446] = b"FLUXOS ARM64 UEFI".ljust(128)
    pvd[446:574] = b"FLUXOS PROJECT".ljust(128)
    pvd[574:702] = b"FLUXOS ARM64".ljust(128)
    timestamp = b"2026073015500000\x00"
    pvd[813:830] = timestamp
    pvd[830:847] = timestamp
    pvd[847:864] = b"0" * 16 + b"\x00"
    pvd[864:881] = b"0" * 16 + b"\x00"
    pvd[881] = 1
    iso[PVD_LBA * SECTOR_SIZE : (PVD_LBA + 1) * SECTOR_SIZE] = pvd

    boot_record = volume_descriptor(0)
    boot_record[7:39] = b"EL TORITO SPECIFICATION".ljust(32)
    struct.pack_into("<I", boot_record, 71, BOOT_CATALOG_LBA)
    start = BOOT_RECORD_LBA * SECTOR_SIZE
    iso[start : start + SECTOR_SIZE] = boot_record

    terminator = volume_descriptor(255)
    start = TERMINATOR_LBA * SECTOR_SIZE
    iso[start : start + SECTOR_SIZE] = terminator

    start = LE_PATH_TABLE_LBA * SECTOR_SIZE
    iso[start : start + len(path_table)] = path_table
    be_path_table = bytearray(path_table)
    struct.pack_into(">I", be_path_table, 2, ROOT_DIRECTORY_LBA)
    struct.pack_into(">H", be_path_table, 6, 1)
    start = BE_PATH_TABLE_LBA * SECTOR_SIZE
    iso[start : start + len(be_path_table)] = be_path_table

    root_directory = bytearray(SECTOR_SIZE)
    current = directory_record(
        b"\x00", ROOT_DIRECTORY_LBA, SECTOR_SIZE, directory=True
    )
    parent = directory_record(
        b"\x01", ROOT_DIRECTORY_LBA, SECTOR_SIZE, directory=True
    )
    root_directory[: len(current)] = current
    root_directory[len(current) : len(current) + len(parent)] = parent
    start = ROOT_DIRECTORY_LBA * SECTOR_SIZE
    iso[start : start + SECTOR_SIZE] = root_directory

    catalog = bytearray(SECTOR_SIZE)
    catalog[0] = 1
    catalog[1] = 0xEF
    catalog[4:28] = b"FluxOS ARM64 UEFI".ljust(24)
    catalog[30] = 0x55
    catalog[31] = 0xAA
    checksum = -sum(struct.unpack("<16H", catalog[:32])) & 0xFFFF
    struct.pack_into("<H", catalog, 28, checksum)
    catalog[32] = 0x88
    catalog[33] = 0
    struct.pack_into("<H", catalog, 38, math.ceil(len(boot_image) / 512))
    struct.pack_into("<I", catalog, 40, BOOT_IMAGE_LBA)
    start = BOOT_CATALOG_LBA * SECTOR_SIZE
    iso[start : start + SECTOR_SIZE] = catalog

    start = BOOT_IMAGE_LBA * SECTOR_SIZE
    iso[start : start + len(boot_image)] = boot_image
    return iso


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("boot_image", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    iso = build_iso(args.boot_image.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(iso)
    print(f"Built {args.output} ({len(iso) // (1024 * 1024)} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
