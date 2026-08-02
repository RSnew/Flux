#ifndef FLUXOS_ARM64_OTA_H
#define FLUXOS_ARM64_OTA_H

#include "slot_state.h"
#include "uefi.h"

typedef enum {
    FLUX_OTA_OK = 0,
    FLUX_OTA_UPDATE_AVAILABLE,
    FLUX_OTA_ALREADY_CURRENT,
    FLUX_OTA_NO_CHANNEL,
    FLUX_OTA_STORAGE_ERROR,
    FLUX_OTA_NETWORK_ERROR,
    FLUX_OTA_MANIFEST_ERROR,
    FLUX_OTA_IMAGE_TOO_LARGE,
    FLUX_OTA_IMAGE_ERROR,
    FLUX_OTA_INTEGRITY_ERROR,
    FLUX_OTA_REBOOT_ERROR,
} FluxOtaResult;

typedef void (*FluxOtaLog)(const char *text);

BOOLEAN flux_ota_load_state(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    FluxSlotState *state
);

BOOLEAN flux_ota_set_channel(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    const char *channel
);

BOOLEAN flux_ota_set_automatic(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    BOOLEAN automatic
);

FluxOtaResult flux_ota_run(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    const char *current_version,
    char current_slot,
    BOOLEAN apply,
    FluxOtaLog log
);

const char *flux_ota_result_text(FluxOtaResult result);

#endif
