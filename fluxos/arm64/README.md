# FluxOS ARM64

This directory contains the ARM64 UEFI bring-up for FluxOS. It is independent
from the existing i386 Multiboot kernel and produces standard removable-media
UEFI output at `EFI/BOOT/BOOTAA64.EFI`.

The first stage is a UEFI-hosted kernel console. It establishes the ARM64
calling convention, boot path, command dispatch, and bootable media format
before hardware ownership moves from UEFI protocols to native FluxOS drivers.
When GOP is available, the kernel draws the same 66x20 semantic terminal used
by the ESP32 display: top status, 8:2 execution/history workspace, color roles,
and a bottom command cursor. UEFI text output remains as a diagnostic mirror.

## Build

```bash
make -C fluxos/arm64
```

Outputs:

- `fluxos/arm64/build/BOOTAA64.EFI`
- `fluxos/arm64/build/FLUXKERN.EFI`
- `fluxos/arm64/build/fluxos-arm64.img`
- `fluxos/arm64/build/fluxos-arm64.iso`
- `fluxos/arm64/build/fluxos-arm64.hdd` (Parallels format, writable)

All build output remains on the repository's external volume.

## Run with QEMU

```bash
make -C fluxos/arm64 run
```

Use `make -C fluxos/arm64 run-iso` to test the same EFI El Torito ISO intended
for a virtual machine optical drive.

Available commands include `help`, `info`, `uname`, `arch`, `echo`, `pwd`,
`ls`, `cd`, `cat`, `date`, `history`, `net status`, `update status`,
`update check`, `update apply`, `clear`, and `version`.

Run the automated boot and console regression from the repository root:

```bash
python3 scripts/smoke_fluxos_arm64_uefi.py
python3 scripts/test_fluxos_arm64_slots.py
```

## Parallels target

`fluxos-arm64.iso` contains an EFI El Torito boot catalog with platform ID
`0xEF` and the standard `EFI/BOOT/BOOTAA64.EFI` removable-media path.

To create a Parallels VM:

1. Select **Install Windows, Linux, or macOS from an image file**.
2. Choose `fluxos/arm64/build/fluxos-arm64.iso`.
3. Select **Other Linux** with ARM64 architecture.
4. Assign one CPU and at least 256 MiB of memory.
5. Disable Secure Boot if Parallels enables it for the new VM.

The ISO is suitable for first boot and inspection. Network updates require a
writable disk. Attach `fluxos-arm64.hdd` as the VM's primary disk; it is a
Parallels-format conversion of the tested raw image. The ISO intentionally
reports its storage as read-only. This Mac's Parallels CLI still requires the
app's first-run initialization before unattended VM creation can be tested.

## Migration stages

1. UEFI boot and interactive console.
2. Exit boot services and retain the GOP framebuffer.
3. ARM generic timer and GIC interrupt controller.
4. VirtIO block, keyboard, and network drivers.
5. Port the FluxOS filesystem, jobs, shell grammar, and Flux interpreter.
