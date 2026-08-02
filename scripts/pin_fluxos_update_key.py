#!/usr/bin/env python3
"""Create or rotate the FluxOS OTA signing key and pin its public half."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key", type=Path, required=True)
    parser.add_argument("--public-header", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--create", action="store_true")
    mode.add_argument("--rotate", action="store_true")
    args = parser.parse_args()

    if args.rotate or (args.create and not args.private_key.exists()):
        args.private_key.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "openssl", "genpkey", "-algorithm", "EC",
                "-pkeyopt", "ec_paramgen_curve:P-256",
                "-out", str(args.private_key),
            ],
            check=True,
        )
        os.chmod(args.private_key, 0o600)
    if not args.private_key.is_file():
        parser.error("private key is missing; pass --create to create it")

    public_der = args.private_key.with_suffix(".public.der")
    try:
        subprocess.run(
            [
                "openssl", "pkey", "-in", str(args.private_key), "-pubout",
                "-outform", "DER", "-out", str(public_der),
            ],
            check=True,
        )
        encoded = public_der.read_bytes()
    finally:
        public_der.unlink(missing_ok=True)
    if len(encoded) < 65 or encoded[-65] != 0x04:
        parser.error("OpenSSL did not produce an uncompressed P-256 public key")
    public_key = encoded[-64:]
    rows = []
    for offset in range(0, len(public_key), 8):
        rows.append("    " + ", ".join(f"0x{value:02x}" for value in public_key[offset : offset + 8]) + ",")
    header = (
        "#ifndef FLUXOS_ARM64_UPDATE_PUBLIC_KEY_H\n"
        "#define FLUXOS_ARM64_UPDATE_PUBLIC_KEY_H\n\n"
        "#include <stdint.h>\n\n"
        "/* Generated public half of the gitignored FluxOS release key. */\n"
        "static const uint8_t flux_update_public_key[64] = {\n"
        + "\n".join(rows)
        + "\n};\n\n#endif\n"
    )
    args.public_header.write_text(header)
    print("public-key-sha256=" + hashlib.sha256(public_key).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
