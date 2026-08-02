#!/usr/bin/env python3
"""Wait for the Xiaomi diffuser's solicited bit and run one safe mesh probe."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def request_json(base_url: str, path: str, auth_header: str, timeout: float) -> dict:
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        headers={"Authorization": auth_header, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def write_result(output_dir: Path, name: str, payload: dict) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / name
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Poll the ESP32 BLE scanner and send MESH_REG_START exactly once, "
            "only after PID 0x612c advertises solicited=1."
        )
    )
    parser.add_argument("--base-url", default="http://192.168.1.2")
    parser.add_argument("--max-wait-seconds", type=int, default=1800)
    parser.add_argument("--scan-ms", type=int, default=10000)
    parser.add_argument("--poll-delay-seconds", type=float, default=1.0)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/Volumes/Mac/Code/.tmp/xiaomi-mesh-probe"),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    username = os.environ.get("FLUXTERM_USERNAME", "flux")
    password = os.environ.get("FLUXTERM_PASSWORD")
    if not password:
        print("FLUXTERM_PASSWORD is required", file=sys.stderr)
        return 2
    if args.max_wait_seconds <= 0 or args.poll_delay_seconds < 0 or not 500 <= args.scan_ms <= 10000:
        print("wait and delay must be valid; scan-ms must be between 500 and 10000", file=sys.stderr)
        return 2

    encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
    auth_header = f"Basic {encoded}"
    deadline = time.monotonic() + args.max_wait_seconds
    attempt = 0

    while time.monotonic() < deadline:
        attempt += 1
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        try:
            scan = request_json(
                args.base_url,
                f"/api/ble/scan?duration_ms={args.scan_ms}&stop_on_solicited=1",
                auth_header,
                timeout=(args.scan_ms / 1000) + 5,
            )
        except (OSError, urllib.error.HTTPError, json.JSONDecodeError) as error:
            print(f"attempt={attempt} scan_error={error}", flush=True)
            time.sleep(args.poll_delay_seconds)
            continue

        target = next(
            (device for device in scan.get("devices", []) if device.get("product_id") == 0x612C),
            None,
        )
        print(
            f"attempt={attempt} found={target is not None} "
            f"solicited={bool(target and target.get('solicited'))}",
            flush=True,
        )
        if target and target.get("solicited"):
            scan_path = write_result(args.output_dir, f"{timestamp}-scan.json", scan)
            try:
                probe = request_json(
                    args.base_url,
                    "/api/ble/gatt?target=diffuser&hold=1&mesh_register_probe=1",
                    auth_header,
                    timeout=25,
                )
            except (OSError, urllib.error.HTTPError, json.JSONDecodeError) as error:
                print(f"probe_error={error} scan={scan_path}", file=sys.stderr)
                return 1
            probe_path = write_result(args.output_dir, f"{timestamp}-probe.json", probe)
            print(f"probe_complete scan={scan_path} result={probe_path}", flush=True)
            return 0

        time.sleep(args.poll_delay_seconds)

    print(f"timeout attempts={attempt}; no solicited target observed", file=sys.stderr)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
