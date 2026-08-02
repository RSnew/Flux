#!/usr/bin/env python3
"""Boot the FluxOS ARM64 UEFI image and exercise its console."""

from __future__ import annotations

import argparse
import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARM64 = ROOT / "fluxos" / "arm64"
ISO = ARM64 / "build" / "fluxos-arm64.iso"
PARALLELS_DISK = ARM64 / "build" / "fluxos-arm64.hdd"
QEMU = Path("/opt/homebrew/bin/qemu-system-aarch64")
QEMU_EFI = Path("/opt/homebrew/share/qemu/edk2-aarch64-code.fd")
PROMPT = b"guest@fluxos-arm64:/> "


def read_until(master: int, marker: bytes, timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    output = bytearray()
    while time.monotonic() < deadline:
        ready, _, _ = select.select([master], [], [], 0.2)
        if not ready:
            continue
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        output.extend(chunk)
        if marker in output:
            return bytes(output)
    raise RuntimeError(f"timed out waiting for {marker!r}")


def send_command(master: int, command: str, timeout: float = 3.0) -> bytes:
    os.write(master, command.encode("ascii") + b"\r")
    return read_until(master, PROMPT, timeout)


def normalize(output: bytes) -> str:
    text = output.decode("utf-8", "replace").replace("\r", "")
    return re.sub(r"\x1b\[[0-9;=?]*[A-Za-z]", "", text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--parallels-disk", action="store_true")
    args = parser.parse_args()
    if not QEMU.exists() or not QEMU_EFI.exists():
        print("SKIP: QEMU AArch64 or EDK2 firmware is unavailable", file=sys.stderr)
        return 77

    subprocess.run(["make", "-C", str(ARM64)], check=True)
    master, slave = os.openpty()
    command = [
            str(QEMU),
            "-machine",
            "virt",
            "-cpu",
            "cortex-a72",
            "-m",
            "256M",
            "-bios",
            str(QEMU_EFI),
            "-device",
            "ramfb",
            "-netdev",
            "user,id=net0",
            "-device",
            "virtio-net-pci,netdev=net0",
    ]
    if args.parallels_disk:
        command.extend(["-drive", f"if=virtio,format=parallels,file={PARALLELS_DISK}"])
    else:
        command.extend(
            [
                "-device", "virtio-scsi-pci",
                "-drive", f"if=none,id=cdrom,media=cdrom,format=raw,file={ISO}",
                "-device", "scsi-cd,drive=cdrom",
            ]
        )
    command.append("-nographic")
    process = subprocess.Popen(
        command,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        close_fds=True,
    )
    os.close(slave)

    output = bytearray()
    try:
        output.extend(read_until(master, PROMPT, 15.0))
        for command in (
            "help",
            "arch",
            "info",
            "uname -a",
            "echo Parallels ready",
            "pwd",
            "ls",
            "cd /etc",
            "pwd",
            "cat os-release",
            "date",
            "whoami",
            "hostname",
            "uptime",
            "no-such-command",
            "update status",
            "net status",
            "update check",
            "history",
        ):
            timeout = 12.0 if command == "net status" else 3.0
            output.extend(send_command(master, command, timeout))
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        os.close(master)

    text = normalize(bytes(output))
    if "ConvertPages: failed" in text:
        print("FAIL: UEFI image relocation failed", file=sys.stderr)
        print(text, file=sys.stderr)
        return 1
    required = (
        "FluxOS ARM64 0.1.0",
        "FluxOS ARM64 commands",
        "arm64",
        "ABI: AArch64 UEFI",
        "FluxOS fluxos-arm64 0.1.0 arm64 UEFI",
        "Parallels ready",
        "bin  etc  fluxos  home  tmp",
        "/etc",
        "NAME=FluxOS",
        "guest",
        "fluxos-arm64",
        "Command not found: no-such-command",
        "FluxOS updater 0.1",
        "Integrity: SHA-256 ready",
        "Authenticity: ECDSA P-256 pinned key",
        "UEFI HTTP: not exposed by firmware",
        "UEFI network: SNP available",
        "UEFI TCP4: not exposed by firmware",
        "Network: online",
        "IPv4: 10.0.2.15",
        "Channel: not configured",
        "Update failed: no channel configured",
        "0F ER no-such-command",
        "13 OK history",
    )
    missing = [item for item in required if item not in text]
    if missing:
        print("FAIL: ARM64 UEFI output missing: " + ", ".join(missing), file=sys.stderr)
        print(text, file=sys.stderr)
        return 1

    print("FluxOS ARM64 UEFI smoke ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
