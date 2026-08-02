#!/usr/bin/env python3
"""Build a deterministic FAT16 UEFI removable-media image."""

from __future__ import annotations

import argparse
import math
import struct
from pathlib import Path


SECTOR_SIZE = 512
TOTAL_SECTORS = 32768
RESERVED_SECTORS = 1
FAT_COUNT = 2
FAT_SECTORS = 128
ROOT_ENTRIES = 512
ROOT_SECTORS = ROOT_ENTRIES * 32 // SECTOR_SIZE
FIRST_DATA_SECTOR = RESERVED_SECTORS + FAT_COUNT * FAT_SECTORS + ROOT_SECTORS


def directory_entry(name: bytes, attributes: int, cluster: int, size: int = 0) -> bytes:
    if len(name) != 11:
        raise ValueError(f"FAT 8.3 name must be 11 bytes: {name!r}")
    entry = bytearray(32)
    entry[0:11] = name
    entry[11] = attributes
    struct.pack_into("<H", entry, 26, cluster)
    struct.pack_into("<I", entry, 28, size)
    return bytes(entry)


def cluster_offset(cluster: int) -> int:
    sector = FIRST_DATA_SECTOR + (cluster - 2)
    return sector * SECTOR_SIZE


def write_directory(image: bytearray, cluster: int, entries: list[bytes]) -> None:
    offset = cluster_offset(cluster)
    for index, entry in enumerate(entries):
        image[offset + index * 32 : offset + (index + 1) * 32] = entry


def build_image(boot_manager: bytes, kernel: bytes) -> bytearray:
    image = bytearray(TOTAL_SECTORS * SECTOR_SIZE)

    boot = memoryview(image)[:SECTOR_SIZE]
    boot[0:3] = b"\xEB\x3C\x90"
    boot[3:11] = b"FLUXOS  "
    struct.pack_into("<H", boot, 11, SECTOR_SIZE)
    boot[13] = 1
    struct.pack_into("<H", boot, 14, RESERVED_SECTORS)
    boot[16] = FAT_COUNT
    struct.pack_into("<H", boot, 17, ROOT_ENTRIES)
    struct.pack_into("<H", boot, 19, TOTAL_SECTORS)
    boot[21] = 0xF8
    struct.pack_into("<H", boot, 22, FAT_SECTORS)
    struct.pack_into("<H", boot, 24, 32)
    struct.pack_into("<H", boot, 26, 64)
    struct.pack_into("<I", boot, 28, 0)
    struct.pack_into("<I", boot, 32, 0)
    boot[36] = 0x80
    boot[38] = 0x29
    struct.pack_into("<I", boot, 39, 0x46584F53)
    boot[43:54] = b"FLUXOSARM64"
    boot[54:62] = b"FAT16   "
    boot[510:512] = b"\x55\xAA"

    fat = bytearray(FAT_SECTORS * SECTOR_SIZE)
    struct.pack_into("<H", fat, 0, 0xFFF8)
    struct.pack_into("<H", fat, 2, 0xFFFF)
    struct.pack_into("<H", fat, 2 * 2, 0xFFFF)
    struct.pack_into("<H", fat, 3 * 2, 0xFFFF)
    struct.pack_into("<H", fat, 4 * 2, 0xFFFF)

    next_cluster = 5
    files: list[tuple[int, bytes]] = []

    def allocate_file(contents: bytes) -> int:
        nonlocal next_cluster
        first = next_cluster
        count = max(1, math.ceil(len(contents) / SECTOR_SIZE))
        last = first + count - 1
        if last >= 0xFFF0:
            raise ValueError("UEFI image contents are too large for FAT16")
        for cluster in range(first, last + 1):
            following = 0xFFFF if cluster == last else cluster + 1
            struct.pack_into("<H", fat, cluster * 2, following)
        next_cluster = last + 1
        files.append((first, contents))
        return first

    boot_cluster = allocate_file(boot_manager)
    slot_a_cluster = allocate_file(kernel)
    slot_b_cluster = allocate_file(kernel)
    state_text = (
        b"FLUXSLOT1\n"
        b"active=A\n"
        b"pending=-\n"
        b"attempts=0\n"
        b"auto=0\n"
        b"version_a=0.1.0\n"
        b"version_b=0.1.0\n"
        b"channel=\n"
    )
    state = state_text + bytes(512 - len(state_text))
    state_cluster = allocate_file(state)

    for index in range(FAT_COUNT):
        offset = (RESERVED_SECTORS + index * FAT_SECTORS) * SECTOR_SIZE
        image[offset : offset + len(fat)] = fat

    root_offset = (RESERVED_SECTORS + FAT_COUNT * FAT_SECTORS) * SECTOR_SIZE
    image[root_offset : root_offset + 32] = directory_entry(
        b"EFI        ", 0x10, 2
    )
    image[root_offset + 32 : root_offset + 64] = directory_entry(
        b"FLUXOS     ", 0x10, 4
    )

    write_directory(
        image,
        2,
        [
            directory_entry(b".          ", 0x10, 2),
            directory_entry(b"..         ", 0x10, 0),
            directory_entry(b"BOOT       ", 0x10, 3),
        ],
    )
    write_directory(
        image,
        3,
        [
            directory_entry(b".          ", 0x10, 3),
            directory_entry(b"..         ", 0x10, 2),
            directory_entry(b"BOOTAA64EFI", 0x20, boot_cluster, len(boot_manager)),
        ],
    )
    write_directory(
        image,
        4,
        [
            directory_entry(b".          ", 0x10, 4),
            directory_entry(b"..         ", 0x10, 0),
            directory_entry(b"SLOTA   EFI", 0x20, slot_a_cluster, len(kernel)),
            directory_entry(b"SLOTB   EFI", 0x20, slot_b_cluster, len(kernel)),
            directory_entry(b"UPDATE  CFG", 0x20, state_cluster, len(state)),
        ],
    )
    for first_cluster, contents in files:
        offset = cluster_offset(first_cluster)
        image[offset : offset + len(contents)] = contents
    return image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("boot_manager", type=Path)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    boot_manager = args.boot_manager.read_bytes()
    kernel = args.kernel.read_bytes()
    image = build_image(boot_manager, kernel)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    print(f"Built {args.output} ({len(image) // (1024 * 1024)} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
