#!/usr/bin/env python3
"""Exercise FluxOS HTTP OTA, A/B switch, reboot, and boot confirmation."""

from __future__ import annotations

import os
import re
import select
import shutil
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARM64 = ROOT / "fluxos" / "arm64"
SOURCE_IMAGE = ARM64 / "build" / "fluxos-arm64.img"
PAYLOAD = ARM64 / "build" / "update-server" / "FLUXKERN.EFI"
MANIFEST = ARM64 / "build" / "update-server" / "manifest.fluxup"
PRIVATE_KEY = ARM64 / ".keys" / "ota-p256-private.pem"
PUBLIC_HEADER = ARM64 / "update_public_key.h"
CHANNEL_BUILDER = ROOT / "scripts" / "build_fluxos_update_channel.py"
TEST_DIR = Path("/Volumes/Mac/SystemTemp/rsnew/fluxos-arm64-ota")
TEST_IMAGE = TEST_DIR / "fluxos-ota-test.img"
AUTO_TEST_IMAGE = TEST_DIR / "fluxos-ota-auto-test.img"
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


class UpdateHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    manifest_requests = 0
    payload_requests = 0

    def do_GET(self) -> None:
        payload = PAYLOAD.read_bytes()
        if self.path == "/manifest.fluxup":
            type(self).manifest_requests += 1
            body = MANIFEST.read_bytes()
            content_type = "application/vnd.fluxos.update"
            status = 200
        elif self.path == "/FLUXKERN.EFI":
            type(self).payload_requests += 1
            body = payload
            content_type = "application/octet-stream"
            status = 200
        else:
            body = b"not found\n"
            content_type = "text/plain"
            status = 404
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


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
    raise RuntimeError(f"timed out waiting for {marker!r}\n{normalize(bytes(output))}")


def normalize(output: bytes) -> str:
    text = output.decode("utf-8", "replace").replace("\r", "")
    return re.sub(r"\x1b\[[0-9;=?]*[A-Za-z]", "", text)


def send(master: int, command: str, timeout: float = 5.0) -> bytes:
    os.write(master, command.encode("ascii") + b"\r")
    return read_until(master, PROMPT, timeout)


def start_guest(image: Path) -> tuple[subprocess.Popen[bytes], int]:
    master, slave = os.openpty()
    process = subprocess.Popen(
        [
            str(QEMU),
            "-machine", "virt",
            "-cpu", "cortex-a72",
            "-m", "256M",
            "-bios", str(QEMU_EFI),
            "-device", "ramfb",
            "-netdev", "user,id=net0",
            "-device", "virtio-net-pci,netdev=net0",
            "-drive", f"if=virtio,format=raw,file={image}",
            "-nographic",
        ],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        close_fds=True,
    )
    os.close(slave)
    return process, master


def stop_guest(process: subprocess.Popen[bytes], master: int) -> None:
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=3)
    os.close(master)


def cluster_offset(cluster: int) -> int:
    return (FIRST_DATA_SECTOR + cluster - 2) * SECTOR_SIZE


def find_entry(
    image: bytes,
    directory_cluster: int | None,
    name: bytes,
) -> tuple[int, int]:
    offset = ROOT_OFFSET if directory_cluster is None else cluster_offset(directory_cluster)
    count = ROOT_ENTRIES if directory_cluster is None else SECTOR_SIZE // 32
    for index in range(count):
        entry = image[offset + index * 32 : offset + (index + 1) * 32]
        if not entry or entry[0] == 0:
            break
        if entry[0] == 0xE5 or bytes(entry[:11]) != name:
            continue
        return struct.unpack_from("<H", entry, 26)[0], struct.unpack_from("<I", entry, 28)[0]
    raise RuntimeError(f"missing FAT entry {name!r}")


def read_fat_file(image: bytes, first_cluster: int, size: int) -> bytes:
    data = bytearray()
    cluster = first_cluster
    fat_offset = RESERVED_SECTORS * SECTOR_SIZE
    while cluster < 0xFFF8 and len(data) < size:
        offset = cluster_offset(cluster)
        data.extend(image[offset : offset + SECTOR_SIZE])
        cluster = struct.unpack_from("<H", image, fat_offset + cluster * 2)[0]
    return bytes(data[:size])


def inspect_updated_disk(path: Path) -> tuple[str, bytes]:
    image = path.read_bytes()
    fluxos_cluster, _ = find_entry(image, None, b"FLUXOS     ")
    state_cluster, state_size = find_entry(image, fluxos_cluster, b"UPDATE  CFG")
    slot_cluster, slot_size = find_entry(image, fluxos_cluster, b"SLOTB   EFI")
    state = read_fat_file(image, state_cluster, state_size).split(b"\0", 1)[0]
    return state.decode("ascii"), read_fat_file(image, slot_cluster, slot_size)


def main() -> int:
    if not QEMU.exists() or not QEMU_EFI.exists():
        print("SKIP: QEMU AArch64 or EDK2 firmware is unavailable", file=sys.stderr)
        return 77
    subprocess.run(["make", "-C", str(ARM64), "ota-test-payload", "all"], check=True)
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE_IMAGE, TEST_IMAGE)
    shutil.copyfile(SOURCE_IMAGE, AUTO_TEST_IMAGE)

    server = ThreadingHTTPServer(("127.0.0.1", 0), UpdateHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    server_port = server.server_address[1]
    base_url = f"http://10.0.2.2:{server_port}"
    subprocess.run(
        [
            sys.executable,
            str(CHANNEL_BUILDER),
            "--kernel", str(PAYLOAD),
            "--version", "0.2.0",
            "--base-url", base_url,
            "--private-key", str(PRIVATE_KEY),
            "--public-header", str(PUBLIC_HEADER),
            "--output", str(PAYLOAD.parent),
        ],
        check=True,
    )

    try:
        UpdateHandler.manifest_requests = 0
        UpdateHandler.payload_requests = 0
        process, master = start_guest(TEST_IMAGE)
        output = bytearray()
        try:
            output.extend(read_until(master, PROMPT, 15.0))
            channel = f"{base_url}/manifest.fluxup"
            output.extend(send(master, f"update channel {channel}"))
            output.extend(send(master, "update check", 40.0))
            output.extend(send(master, "update apply", 150.0))
            output.extend(send(master, "version", 10.0))
            output.extend(send(master, "update status", 10.0))
        finally:
            stop_guest(process, master)

        text = normalize(bytes(output))
        required = (
            "Update channel saved",
            "Network: online at 10.0.2.15",
            "Manifest: signature valid",
            "Available: 0.2.0",
            "Update: available; run 'update apply'",
            "Image: downloading and verifying...",
            "Slot: writing inactive slot B",
            "Update staged; rebooting into trial slot...",
            "FluxOS boot manager: slot B",
            "FluxOS ARM64 0.2.0",
            "FluxOS ARM64 kernel 0.2.0 slot B",
            "Pending: -",
        )
        missing = [item for item in required if item not in text]
        if missing:
            print("FAIL: OTA output missing: " + ", ".join(missing), file=sys.stderr)
            print(text, file=sys.stderr)
            return 1
        state, installed_payload = inspect_updated_disk(TEST_IMAGE)
        state_required = ("active=B", "pending=-", "attempts=0", "version_b=0.2.0")
        if any(item not in state for item in state_required):
            print("FAIL: confirmed slot state was not persisted", file=sys.stderr)
            print(state, file=sys.stderr)
            return 1
        if installed_payload != PAYLOAD.read_bytes():
            print("FAIL: slot B does not exactly match the signed payload", file=sys.stderr)
            return 1
        if UpdateHandler.manifest_requests != 2 or UpdateHandler.payload_requests != 1:
            print(
                "FAIL: unexpected manual HTTP request counts "
                f"manifest={UpdateHandler.manifest_requests} payload={UpdateHandler.payload_requests}",
                file=sys.stderr,
            )
            return 1

        UpdateHandler.manifest_requests = 0
        UpdateHandler.payload_requests = 0
        process, master = start_guest(AUTO_TEST_IMAGE)
        setup_output = bytearray()
        try:
            setup_output.extend(read_until(master, PROMPT, 15.0))
            setup_output.extend(send(master, f"update channel {channel}"))
            setup_output.extend(send(master, "update auto on"))
        finally:
            stop_guest(process, master)
        if "Automatic updates on" not in normalize(bytes(setup_output)):
            print("FAIL: automatic update setting was not saved", file=sys.stderr)
            return 1

        process, master = start_guest(AUTO_TEST_IMAGE)
        automatic_output = bytearray()
        try:
            automatic_output.extend(read_until(master, PROMPT, 180.0))
            automatic_output.extend(send(master, "version", 10.0))
            automatic_output.extend(send(master, "update status", 10.0))
        finally:
            stop_guest(process, master)
        automatic_text = normalize(bytes(automatic_output))
        automatic_required = (
            "Manifest: signature valid",
            "Image: downloading and verifying...",
            "Update staged; rebooting into trial slot...",
            "FluxOS boot manager: slot B",
            "FluxOS ARM64 0.2.0",
            "Update: already current",
            "FluxOS ARM64 kernel 0.2.0 slot B",
            "Automatic: on",
            "Pending: -",
        )
        missing = [item for item in automatic_required if item not in automatic_text]
        if missing:
            print("FAIL: automatic OTA output missing: " + ", ".join(missing), file=sys.stderr)
            print(automatic_text, file=sys.stderr)
            return 1
        state, installed_payload = inspect_updated_disk(AUTO_TEST_IMAGE)
        auto_state_required = (
            "active=B", "pending=-", "attempts=0", "auto=1", "version_b=0.2.0",
        )
        if any(item not in state for item in auto_state_required):
            print("FAIL: automatic OTA state was not persisted", file=sys.stderr)
            print(state, file=sys.stderr)
            return 1
        if installed_payload != PAYLOAD.read_bytes():
            print("FAIL: automatic OTA slot B does not match the signed payload", file=sys.stderr)
            return 1
        if UpdateHandler.manifest_requests != 2 or UpdateHandler.payload_requests != 1:
            print(
                "FAIL: unexpected automatic HTTP request counts "
                f"manifest={UpdateHandler.manifest_requests} payload={UpdateHandler.payload_requests}",
                file=sys.stderr,
            )
            return 1
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=3)
    print("FluxOS ARM64 OTA end-to-end ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
