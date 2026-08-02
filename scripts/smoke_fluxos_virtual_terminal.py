#!/usr/bin/env python3
"""Smoke test the FluxOS TCP serial virtual terminal."""

from __future__ import annotations

import contextlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FLUXOS = ROOT / "fluxos"


def find_free_port() -> int:
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def connect_with_retry(port: int, deadline: float) -> socket.socket:
    last_error: OSError | None = None
    while time.monotonic() < deadline:
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=0.5)
            sock.settimeout(0.2)
            return sock
        except OSError as exc:
            last_error = exc
            time.sleep(0.05)
    raise RuntimeError(f"timed out connecting to QEMU serial port {port}: {last_error}")


def read_for(sock: socket.socket, seconds: float) -> bytes:
    end = time.monotonic() + seconds
    chunks: list[bytes] = []
    while time.monotonic() < end:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            continue
        except ConnectionResetError:
            break
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


def send_line(sock: socket.socket, text: str) -> None:
    payload = text.encode() + b"\r"
    for offset in range(0, len(payload), 8):
        sock.sendall(payload[offset : offset + 8])
        time.sleep(0.01)


def read_until_prompt(sock: socket.socket, seconds: float = 5.0) -> bytes:
    end = time.monotonic() + seconds
    chunks: list[bytes] = []
    while time.monotonic() < end:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            continue
        except ConnectionResetError:
            break
        if not chunk:
            break
        chunks.append(chunk)
        data = b"".join(chunks)
        if b"@fluxos:" in data and data.rstrip().endswith(b">"):
            break
    return b"".join(chunks)


def main() -> int:
    qemu = shutil.which("qemu-system-i386")
    if not qemu:
        print("SKIP: qemu-system-i386 not found", file=sys.stderr)
        return 77

    subprocess.run(["make", "-C", str(FLUXOS), "fluxos.bin", "disk.img"], check=True)
    disk_fd, test_disk = tempfile.mkstemp(suffix=".img")
    os.close(disk_fd)
    shutil.copyfile(FLUXOS / "disk.img", test_disk)

    port = find_free_port()
    proc = subprocess.Popen(
        [
            qemu,
            "-kernel",
            "fluxos.bin",
            "-m",
            "32M",
            "-drive",
            f"file={test_disk},format=raw,if=ide",
            "-display",
            "none",
            "-serial",
            f"tcp:127.0.0.1:{port},server,wait",
        ],
        cwd=FLUXOS,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    output = b""
    try:
        with connect_with_retry(port, time.monotonic() + 8.0) as sock:
            output += read_for(sock, 1.5)
            send_line(sock, "guest")
            output += read_until_prompt(sock)
            commands = [
                "help",
                "cd /home",
                "pwd",
                "cd guest",
                "cd ../..",
                "cd ~",
                "echo FluxOS ready",
                "echo alpha beta | wc",
                "hostname",
                "uname -a",
                "history",
                "task 06",
                "false && echo BAD || echo recovered",
                "true || echo BAD && echo chained",
                "echo one; echo two",
                "echo first > shell.txt",
                "echo second >> shell.txt",
                "cat shell.txt",
                "echo alpha beta | wc > count.txt",
                "cat count.txt",
                "sleep 1 &",
                "jobs",
                "fg 00",
                "echo background work &",
                "fg 01",
                "sleep 30 &",
                "bg 02",
                "kill 02",
                "ps",
                "jobs",
            ]
            for command in commands:
                if os.environ.get("FLUXOS_SMOKE_TRACE"):
                    print(f"RUN {command}", flush=True)
                try:
                    send_line(sock, command)
                except OSError:
                    break
                output += read_until_prompt(sock)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
        Path(test_disk).unlink(missing_ok=True)

    text = output.decode("utf-8", "replace")
    qemu_error = proc.stderr.read() if proc.stderr else ""
    required = [
        "FluxOS v2.0 virtual terminal",
        "Username: guest",
        "Login successful.",
        "guest@fluxos:/> help",
        "FluxOS commands",
        "guest@fluxos:/home> pwd",
        "guest@fluxos:/home/guest> cd ../..",
        "guest@fluxos:/> cd ~",
        "FluxOS ready",
        "1 lines 2 words 11 chars",
        "fluxos",
        "FluxOS 2.0 i686",
        "0A history",
        "Rerun task #06: echo FluxOS ready",
        "recovered",
        "chained",
        "one\r\ntwo",
        "first\nsecond",
        "1 lines 2 words 11 chars",
        "00 RUNNING sleep 1",
        "sleep complete",
        "status=0",
        "01 DONE    echo background work",
        "background work",
        "02 KILLED  sleep 30",
        "-- RUNNING shell",
    ]
    missing = [item for item in required if item not in text]
    if missing:
        print("FAIL: virtual terminal output missing:", ", ".join(missing), file=sys.stderr)
        print("--- captured output ---", file=sys.stderr)
        print(text, file=sys.stderr)
        if qemu_error:
            print("--- qemu stderr ---", file=sys.stderr)
            print(qemu_error, file=sys.stderr)
        return 1

    print("FluxOS virtual terminal smoke ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
