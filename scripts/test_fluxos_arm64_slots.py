#!/usr/bin/env python3
"""Verify FluxOS ARM64 A/B trial boot, confirmation, and rollback."""

from __future__ import annotations

import os
import select
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARM64 = ROOT / "fluxos" / "arm64"
SOURCE_IMAGE = ARM64 / "build" / "fluxos-arm64.img"
UPDATE_KERNEL = ARM64 / "build" / "update-server" / "FLUXKERN.EFI"
UNCONFIRMED_KERNEL = ARM64 / "build" / "update-server" / "FLUXKERN-UNCONFIRMED.EFI"
TEST_DIR = Path("/Volumes/Mac/SystemTemp/rsnew/fluxos-arm64-slots")
QEMU = Path("/opt/homebrew/bin/qemu-system-aarch64")
QEMU_EFI = Path("/opt/homebrew/share/qemu/edk2-aarch64-code.fd")
PROMPT = b"guest@fluxos-arm64:/> "

SECTOR_SIZE = 512
RESERVED_SECTORS = 1
FAT_COUNT = 2
FAT_SECTORS = 128
ROOT_ENTRIES = 512
ROOT_SECTORS = ROOT_ENTRIES * 32 // SECTOR_SIZE
FIRST_DATA_SECTOR = RESERVED_SECTORS + FAT_COUNT * FAT_SECTORS + ROOT_SECTORS
ROOT_OFFSET = (RESERVED_SECTORS + FAT_COUNT * FAT_SECTORS) * SECTOR_SIZE


def cluster_offset(cluster: int) -> int:
    return (FIRST_DATA_SECTOR + cluster - 2) * SECTOR_SIZE


def directory(image: bytearray, cluster: int | None) -> list[tuple[bytes, int, int, int]]:
    offset = ROOT_OFFSET if cluster is None else cluster_offset(cluster)
    count = ROOT_ENTRIES if cluster is None else SECTOR_SIZE // 32
    entries: list[tuple[bytes, int, int, int]] = []
    for index in range(count):
        entry = image[offset + index * 32 : offset + (index + 1) * 32]
        if not entry or entry[0] == 0:
            break
        if entry[0] == 0xE5:
            continue
        entries.append((bytes(entry[:11]), struct.unpack_from("<H", entry, 26)[0],
                        struct.unpack_from("<I", entry, 28)[0], offset + index * 32))
    return entries


def find_entry(image: bytearray, directory_cluster: int | None, name: bytes) -> tuple[int, int, int]:
    for entry_name, cluster, size, offset in directory(image, directory_cluster):
        if entry_name == name:
            return cluster, size, offset
    raise RuntimeError(f"missing FAT entry {name!r}")


def patch_image(path: Path, kernel_b: bytes | None, corrupt_b: bool) -> None:
    image = bytearray(path.read_bytes())
    fluxos_cluster, _, _ = find_entry(image, None, b"FLUXOS     ")
    slot_b_cluster, slot_b_size, slot_b_entry = find_entry(image, fluxos_cluster, b"SLOTB   EFI")
    state_cluster, _, _ = find_entry(image, fluxos_cluster, b"UPDATE  CFG")
    if kernel_b is not None:
        if len(kernel_b) > slot_b_size:
            raise RuntimeError("test kernel no longer fits the preallocated B slot")
        offset = cluster_offset(slot_b_cluster)
        image[offset : offset + len(kernel_b)] = kernel_b
        struct.pack_into("<I", image, slot_b_entry + 28, len(kernel_b))
    if corrupt_b:
        image[cluster_offset(slot_b_cluster)] = 0
    state = (
        b"FLUXSLOT1\nactive=A\npending=B\nattempts=0\nauto=0\n"
        b"version_a=0.1.0\nversion_b=0.2.0\nchannel=\n"
    )
    state += bytes(SECTOR_SIZE - len(state))
    image[cluster_offset(state_cluster) : cluster_offset(state_cluster) + SECTOR_SIZE] = state
    path.write_bytes(image)


def state_text(path: Path) -> str:
    image = bytearray(path.read_bytes())
    fluxos_cluster, _, _ = find_entry(image, None, b"FLUXOS     ")
    state_cluster, _, _ = find_entry(image, fluxos_cluster, b"UPDATE  CFG")
    raw = image[cluster_offset(state_cluster) : cluster_offset(state_cluster) + SECTOR_SIZE]
    return bytes(raw).split(b"\0", 1)[0].decode("ascii")


def boot(path: Path) -> str:
    master, slave = os.openpty()
    process = subprocess.Popen(
        [
            str(QEMU), "-machine", "virt", "-cpu", "cortex-a72", "-m", "256M",
            "-bios", str(QEMU_EFI), "-device", "ramfb",
            "-drive", f"if=virtio,format=raw,file={path}", "-nographic",
        ],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        close_fds=True,
    )
    os.close(slave)
    output = bytearray()
    deadline = time.monotonic() + 15
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                continue
            chunk = os.read(master, 4096)
            if not chunk:
                break
            output.extend(chunk)
            if PROMPT in output:
                break
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        os.close(master)
    if PROMPT not in output:
        raise RuntimeError(output.decode("utf-8", "replace"))
    return output.decode("utf-8", "replace").replace("\r", "")


def main() -> int:
    if not QEMU.exists() or not QEMU_EFI.exists():
        print("SKIP: QEMU AArch64 or EDK2 firmware is unavailable", file=sys.stderr)
        return 77
    subprocess.run(["make", "-C", str(ARM64), "ota-test-payload", "all"], check=True)
    TEST_DIR.mkdir(parents=True, exist_ok=True)

    trial = TEST_DIR / "trial.img"
    shutil.copyfile(SOURCE_IMAGE, trial)
    patch_image(trial, UPDATE_KERNEL.read_bytes(), False)
    trial_output = boot(trial)
    trial_state = state_text(trial)
    if "FluxOS boot manager: slot B" not in trial_output or "FluxOS ARM64 0.2.0" not in trial_output:
        print("FAIL: valid trial slot B did not boot", file=sys.stderr)
        print(trial_output, file=sys.stderr)
        return 1
    if "active=B" not in trial_state or "pending=-" not in trial_state:
        print("FAIL: slot B did not confirm itself", file=sys.stderr)
        print(trial_state, file=sys.stderr)
        return 1

    rollback = TEST_DIR / "rollback.img"
    shutil.copyfile(SOURCE_IMAGE, rollback)
    patch_image(rollback, None, True)
    rollback_output = boot(rollback)
    rollback_state = state_text(rollback)
    if "FluxOS boot: pending slot failed, rolling back" not in rollback_output:
        print("FAIL: corrupt slot did not trigger rollback", file=sys.stderr)
        print(rollback_output, file=sys.stderr)
        return 1
    if "FluxOS ARM64 0.1.0" not in rollback_output or "pending=-" not in rollback_state:
        print("FAIL: active slot A was not restored", file=sys.stderr)
        print(rollback_output, file=sys.stderr)
        print(rollback_state, file=sys.stderr)
        return 1

    unconfirmed = TEST_DIR / "unconfirmed.img"
    shutil.copyfile(SOURCE_IMAGE, unconfirmed)
    patch_image(unconfirmed, UNCONFIRMED_KERNEL.read_bytes(), False)
    for attempt in range(3):
        output = boot(unconfirmed)
        if "FluxOS boot manager: slot B" not in output:
            print(f"FAIL: unconfirmed trial attempt {attempt + 1} did not boot B", file=sys.stderr)
            print(output, file=sys.stderr)
            return 1
    pending_state = state_text(unconfirmed)
    if "pending=B" not in pending_state or "attempts=3" not in pending_state:
        print("FAIL: unconfirmed trial counter was not retained", file=sys.stderr)
        print(pending_state, file=sys.stderr)
        return 1
    exhausted_output = boot(unconfirmed)
    exhausted_state = state_text(unconfirmed)
    if "FluxOS boot manager: slot A" not in exhausted_output or "FluxOS ARM64 0.1.0" not in exhausted_output:
        print("FAIL: exhausted trial did not return to A", file=sys.stderr)
        print(exhausted_output, file=sys.stderr)
        return 1
    if "pending=-" not in exhausted_state or "attempts=0" not in exhausted_state:
        print("FAIL: exhausted trial state was not cleared", file=sys.stderr)
        print(exhausted_state, file=sys.stderr)
        return 1
    print("FluxOS ARM64 A/B trial and rollback ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
