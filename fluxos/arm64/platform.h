#ifndef FLUXOS_ARM64_PLATFORM_H
#define FLUXOS_ARM64_PLATFORM_H

#include "uefi.h"

EFI_STATUS flux_open_boot_volume(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    EFI_FILE_PROTOCOL **root
);

EFI_STATUS flux_read_file(
    EFI_FILE_PROTOCOL *root,
    const CHAR16 *path,
    void *buffer,
    UINTN capacity,
    UINTN *size
);

EFI_STATUS flux_write_file(
    EFI_FILE_PROTOCOL *root,
    const CHAR16 *path,
    const void *buffer,
    UINTN size
);

#endif
