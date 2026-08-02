#!/usr/bin/env python3
"""Capture the FluxOS ARM64 GOP framebuffer through QEMU QMP."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARM64 = ROOT / "fluxos" / "arm64"
ISO = ARM64 / "build" / "fluxos-arm64.iso"
QEMU = Path("/opt/homebrew/bin/qemu-system-aarch64")
QEMU_EFI = Path("/opt/homebrew/share/qemu/edk2-aarch64-code.fd")
OUTPUT_ROOT = Path("/Volumes/Mac/SystemTemp/rsnew/fluxos-arm64")
PPM_BEFORE = OUTPUT_ROOT / "fluxos-arm64-ui-before.ppm"
PPM = OUTPUT_ROOT / "fluxos-arm64-ui.ppm"
PNG = OUTPUT_ROOT / "fluxos-arm64-ui.png"
PPM_COMMAND = OUTPUT_ROOT / "fluxos-arm64-ui-pwd.ppm"
PNG_COMMAND = OUTPUT_ROOT / "fluxos-arm64-ui-pwd.png"


def receive_message(reader) -> dict:
    line = reader.readline()
    if not line:
        raise RuntimeError("QMP connection closed")
    return json.loads(line)


def execute(reader, writer, command: str, arguments: dict | None = None) -> dict:
    request = {"execute": command}
    if arguments:
        request["arguments"] = arguments
    writer.write(json.dumps(request).encode() + b"\r\n")
    writer.flush()
    while True:
        response = receive_message(reader)
        if "return" in response or "error" in response:
            return response


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    PPM_BEFORE.unlink(missing_ok=True)
    PPM.unlink(missing_ok=True)
    PNG.unlink(missing_ok=True)
    PPM_COMMAND.unlink(missing_ok=True)
    PNG_COMMAND.unlink(missing_ok=True)
    subprocess.run(["make", "-C", str(ARM64)], check=True)

    process = subprocess.Popen(
        [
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
            "-device",
            "qemu-xhci",
            "-device",
            "usb-kbd",
            "-device",
            "virtio-scsi-pci",
            "-drive",
            f"if=none,id=cdrom,media=cdrom,format=raw,file={ISO}",
            "-device",
            "scsi-cd,drive=cdrom",
            "-display",
            "none",
            "-serial",
            "none",
            "-qmp",
            "stdio",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        if process.stdout is None or process.stdin is None:
            raise RuntimeError("QMP stdio pipes are unavailable")
        receive_message(process.stdout)
        execute(process.stdout, process.stdin, "qmp_capabilities")
        time.sleep(7)
        response = execute(
            process.stdout,
            process.stdin,
            "screendump",
            {"filename": str(PPM_BEFORE), "format": "ppm"},
        )
        if "error" in response:
            raise RuntimeError(response["error"])
        for key in ("p", "w", "d", "ret"):
            response = execute(
                process.stdout,
                process.stdin,
                "human-monitor-command",
                {"command-line": f"sendkey {key}"},
            )
            if "error" in response:
                raise RuntimeError(response["error"])
            time.sleep(0.08)
        time.sleep(0.5)
        response = execute(
            process.stdout,
            process.stdin,
            "screendump",
            {"filename": str(PPM_COMMAND), "format": "ppm"},
        )
        if "error" in response:
            raise RuntimeError(response["error"])
        time.sleep(1.2)
        response = execute(
            process.stdout,
            process.stdin,
            "screendump",
            {"filename": str(PPM), "format": "ppm"},
        )
        if "error" in response:
            raise RuntimeError(response["error"])
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)

    if PPM_BEFORE.read_bytes() == PPM.read_bytes():
        raise RuntimeError("framebuffer did not change while the clock was idle")
    if PPM.read_bytes() == PPM_COMMAND.read_bytes():
        raise RuntimeError("framebuffer did not change after entering pwd")

    subprocess.run(
        ["sips", "-s", "format", "png", str(PPM), "--out", str(PNG)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            "sips",
            "-s",
            "format",
            "png",
            str(PPM_COMMAND),
            "--out",
            str(PNG_COMMAND),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    print(PNG_COMMAND)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
