# FluxOS ARM64 Network Updates

## Runtime architecture

The writable FAT image contains a stable boot manager and two kernel slots:

```text
/EFI/BOOT/BOOTAA64.EFI   stable boot manager
/FLUXOS/SLOTA.EFI        confirmed or inactive kernel
/FLUXOS/SLOTB.EFI        confirmed or inactive kernel
/FLUXOS/UPDATE.CFG       channel, slot state, and attempt counter
```

The kernel drives the firmware's UEFI Simple Network Protocol directly and
runs lwIP 2.2 in `NO_SYS` mode for DHCP, DNS, IPv4, TCP, and HTTP. It does not
depend on optional firmware HTTP or TCP4 drivers.

## Safe transaction

1. Download the channel manifest without changing either slot.
2. Verify its ECDSA P-256 signature against the public key pinned in the kernel.
3. Compare the signed semantic version with the running version.
4. Download the signed manifest's EFI payload into memory.
5. Check its exact byte count and signed SHA-256 digest.
6. Write only the inactive slot, truncate it to the signed byte count, read it
   back, and verify SHA-256 again. A resize or flush error aborts the update.
7. Mark that slot `pending`, flush `UPDATE.CFG`, and reboot.
8. The boot manager starts the pending slot as a trial. A healthy kernel confirms
   itself; a load failure or three unconfirmed boots restore the prior slot.

The active slot is never overwritten. The read-only ISO can inspect networking
but cannot apply an update; boot `fluxos-arm64.img` as a writable disk.

## Signed manifest v2

```text
FLUXUP2
version=0.2.0
image_url=http://updates.example/arm64/FLUXKERN.EFI
sha256=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
size=123456
signature=<128 lowercase hex characters: raw P-256 r || s>
```

All bytes before `signature=` are signed with ECDSA P-256 and SHA-256. Unknown,
duplicate, reordered-after-signature, malformed, oversized, and missing fields
are rejected. HTTP is acceptable for transport because publisher identity and
payload integrity are independently authenticated by the pinned key.

## Terminal commands

```text
net status
update status
update channel http://host/path/manifest.fluxup
update check
update apply
update auto on
update auto off
```

`update check` downloads and authenticates only the manifest. `update apply`
performs the transaction and reboots. Automatic mode runs the same authenticated
apply path at boot and remains off by default.

## Release channel

The gitignored private key currently lives at
`fluxos/arm64/.keys/ota-p256-private.pem` with mode `0600`. Its public half is
compiled from `fluxos/arm64/update_public_key.h`. To create the pair on a fresh
checkout, or deliberately rotate it, run:

```bash
python3 scripts/pin_fluxos_update_key.py \
  --private-key fluxos/arm64/.keys/ota-p256-private.pem \
  --public-header fluxos/arm64/update_public_key.h \
  --create
```

Use `--rotate` only when intentionally invalidating the old release key. Build
a static channel directory with:

```bash
python3 scripts/build_fluxos_update_channel.py \
  --kernel fluxos/arm64/build/FLUXKERN.EFI \
  --version 0.2.0 \
  --base-url http://updates.example/arm64 \
  --private-key fluxos/arm64/.keys/ota-p256-private.pem \
  --public-header fluxos/arm64/update_public_key.h \
  --output /Volumes/Mac/FluxOS/releases/arm64
```

The builder refuses a private key that does not match the public key pinned in
the image. Serve the output directory from an HTTP server that sends a normal
`Content-Length` and does not require redirects or chunked transfer encoding.
For a local QEMU/Parallels channel on the Mac host:

```bash
python3 scripts/serve_fluxos_update_channel.py \
  --directory /Volumes/Mac/FluxOS/releases/arm64 \
  --host 127.0.0.1 \
  --port 18080
```

QEMU user networking reaches that endpoint through `10.0.2.2`, so configure
the guest with `update channel http://10.0.2.2:18080/manifest.fluxup`.

## Verification

```bash
make -C fluxos/arm64 test-updater
make -C fluxos/arm64 test-slot-state
make -C fluxos/arm64 test-http-response
make -C fluxos/arm64 test-platform
python3 scripts/smoke_fluxos_arm64_uefi.py
python3 scripts/test_fluxos_arm64_slots.py
python3 scripts/test_fluxos_arm64_ota.py
```

The final OTA test starts a loopback HTTP server and covers both paths. The
manual path checks and applies 0.2.0 from a 0.1.0 guest. The automatic path only
enables `update auto on`, cold-boots the image, and verifies that it downloads,
writes slot B, reboots, confirms 0.2.0, and then reports itself current. Both
paths inspect the final FAT image to require an exact payload match and persisted
`active=B`, `pending=-`, and `attempts=0` state. The test requires permission to
bind a temporary loopback port; the other tests remain fully sandboxed.
