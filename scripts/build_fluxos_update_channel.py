#!/usr/bin/env python3
"""Build and sign a FluxOS ARM64 update channel directory."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
from pathlib import Path


def read_der_length(data: bytes, position: int) -> tuple[int, int]:
    first = data[position]
    position += 1
    if first < 0x80:
        return first, position
    count = first & 0x7F
    if not count or count > 2 or position + count > len(data):
        raise ValueError("unsupported DER length")
    value = int.from_bytes(data[position : position + count], "big")
    return value, position + count


def ecdsa_der_to_raw(signature: bytes) -> bytes:
    position = 0
    if not signature or signature[position] != 0x30:
        raise ValueError("signature is not a DER sequence")
    sequence_length, position = read_der_length(signature, position + 1)
    if position + sequence_length != len(signature):
        raise ValueError("invalid DER sequence length")
    values: list[bytes] = []
    for _ in range(2):
        if position >= len(signature) or signature[position] != 0x02:
            raise ValueError("signature component is not an integer")
        length, position = read_der_length(signature, position + 1)
        value = signature[position : position + length]
        position += length
        value = value.lstrip(b"\0")
        if len(value) > 32:
            raise ValueError("signature component exceeds P-256 width")
        values.append(value.rjust(32, b"\0"))
    if position != len(signature):
        raise ValueError("trailing data in signature")
    return values[0] + values[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--private-key", type=Path, required=True)
    parser.add_argument("--public-header", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if not args.kernel.is_file():
        parser.error(f"kernel not found: {args.kernel}")
    if not args.private_key.is_file():
        parser.error(f"private key not found: {args.private_key}")
    if not args.public_header.is_file():
        parser.error(f"public key header not found: {args.public_header}")
    if not args.base_url.startswith("http://"):
        parser.error("current UEFI client requires an http:// base URL")

    args.output.mkdir(parents=True, exist_ok=True)
    public_der = args.output / ".release-public.der"
    try:
        subprocess.run(
            [
                "openssl", "pkey", "-in", str(args.private_key), "-pubout",
                "-outform", "DER", "-out", str(public_der),
            ],
            check=True,
        )
        encoded_public = public_der.read_bytes()
    finally:
        public_der.unlink(missing_ok=True)
    if len(encoded_public) < 65 or encoded_public[-65] != 0x04:
        parser.error("private key did not produce an uncompressed P-256 public key")
    header_bytes = bytes(
        int(value, 16)
        for value in re.findall(r"0x([0-9a-fA-F]{2})", args.public_header.read_text())
    )
    if header_bytes != encoded_public[-64:]:
        parser.error("private key does not match the public key pinned in the kernel")

    payload_name = "FLUXKERN.EFI"
    payload_path = args.output / payload_name
    if args.kernel.resolve() != payload_path.resolve():
        shutil.copyfile(args.kernel, payload_path)
    payload = payload_path.read_bytes()
    base_url = args.base_url.rstrip("/")
    canonical = (
        "FLUXUP2\n"
        f"version={args.version}\n"
        f"image_url={base_url}/{payload_name}\n"
        f"sha256={hashlib.sha256(payload).hexdigest()}\n"
        f"size={len(payload)}\n"
    ).encode("ascii")

    signing_input = args.output / ".manifest-signing-input"
    signature_der = args.output / ".manifest-signature.der"
    signing_input.write_bytes(canonical)
    try:
        subprocess.run(
            [
                "openssl", "dgst", "-sha256", "-sign", str(args.private_key),
                "-out", str(signature_der), str(signing_input),
            ],
            check=True,
        )
        signature = ecdsa_der_to_raw(signature_der.read_bytes())
    finally:
        signing_input.unlink(missing_ok=True)
        signature_der.unlink(missing_ok=True)

    manifest = canonical + f"signature={signature.hex()}\n".encode("ascii")
    (args.output / "manifest.fluxup").write_bytes(manifest)
    print(args.output / "manifest.fluxup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
