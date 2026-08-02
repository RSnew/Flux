#include "ota.h"

#include "http_client.h"
#include "network.h"
#include "platform.h"
#include "runtime.h"
#include "updater.h"
#include "update_public_key.h"

#define FLUX_OTA_MANIFEST_CAPACITY 4096
#define FLUX_OTA_MAX_IMAGE_SIZE (4U * 1024U * 1024U)

static const CHAR16 update_state_path[] = L"\\FLUXOS\\UPDATE.CFG";
static const CHAR16 slot_a_path[] = L"\\FLUXOS\\SLOTA.EFI";
static const CHAR16 slot_b_path[] = L"\\FLUXOS\\SLOTB.EFI";

static void write_log(FluxOtaLog log, const char *text) {
    if (log) log(text);
}

static BOOLEAN read_state_from_root(EFI_FILE_PROTOCOL *root, FluxSlotState *state) {
    char buffer[FLUX_SLOT_STATE_CAPACITY];
    UINTN size = 0;
    if (EFI_ERROR(flux_read_file(root, update_state_path, buffer, sizeof(buffer), &size))) return 0;
    return flux_slot_state_parse(buffer, size, state);
}

static BOOLEAN write_state_to_root(EFI_FILE_PROTOCOL *root, const FluxSlotState *state) {
    char buffer[FLUX_SLOT_STATE_CAPACITY];
    (void)flux_slot_state_serialize(state, buffer);
    return !EFI_ERROR(flux_write_file(root, update_state_path, buffer, sizeof(buffer)));
}

BOOLEAN flux_ota_load_state(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    FluxSlotState *state
) {
    EFI_FILE_PROTOCOL *root = 0;
    if (EFI_ERROR(flux_open_boot_volume(table, image_handle, &root))) return 0;
    BOOLEAN ok = read_state_from_root(root, state);
    root->Close(root);
    return ok;
}

BOOLEAN flux_ota_set_channel(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    const char *channel
) {
    if (!channel || !flux_string_starts_with(channel, "http://") ||
        flux_string_length(channel) >= FLUX_UPDATE_CHANNEL_CAPACITY) return 0;
    EFI_FILE_PROTOCOL *root = 0;
    if (EFI_ERROR(flux_open_boot_volume(table, image_handle, &root))) return 0;
    FluxSlotState state;
    BOOLEAN ok = read_state_from_root(root, &state);
    if (ok) {
        flux_copy_string(state.channel, channel, sizeof(state.channel));
        ok = write_state_to_root(root, &state);
    }
    root->Close(root);
    return ok;
}

BOOLEAN flux_ota_set_automatic(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    BOOLEAN automatic
) {
    EFI_FILE_PROTOCOL *root = 0;
    if (EFI_ERROR(flux_open_boot_volume(table, image_handle, &root))) return 0;
    FluxSlotState state;
    BOOLEAN ok = read_state_from_root(root, &state);
    if (ok) {
        state.automatic = automatic;
        ok = write_state_to_root(root, &state);
    }
    root->Close(root);
    return ok;
}

static FluxOtaResult ensure_network(EFI_SYSTEM_TABLE *table, FluxOtaLog log) {
    write_log(log, "Network: acquiring DHCP...\n");
    FluxNetworkResult network = flux_network_init(table);
    if (network == FLUX_NETWORK_OK) network = flux_network_wait_ready(10000);
    if (network != FLUX_NETWORK_OK) {
        write_log(log, "Network: unavailable\n");
        return FLUX_OTA_NETWORK_ERROR;
    }
    write_log(log, "Network: online at ");
    write_log(log, flux_network_address());
    write_log(log, "\n");
    return FLUX_OTA_OK;
}

FluxOtaResult flux_ota_run(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    const char *current_version,
    char current_slot,
    BOOLEAN apply,
    FluxOtaLog log
) {
    EFI_FILE_PROTOCOL *root = 0;
    if (EFI_ERROR(flux_open_boot_volume(table, image_handle, &root))) {
        write_log(log, "Storage: boot volume unavailable\n");
        return FLUX_OTA_STORAGE_ERROR;
    }
    FluxSlotState state;
    if (!read_state_from_root(root, &state)) {
        root->Close(root);
        write_log(log, "Storage: invalid UPDATE.CFG\n");
        return FLUX_OTA_STORAGE_ERROR;
    }
    if (!state.channel[0]) {
        root->Close(root);
        write_log(log, "Channel: not configured\n");
        return FLUX_OTA_NO_CHANNEL;
    }

    FluxOtaResult network_result = ensure_network(table, log);
    if (network_result != FLUX_OTA_OK) {
        root->Close(root);
        return network_result;
    }

    char manifest_text[FLUX_OTA_MANIFEST_CAPACITY];
    FluxHttpResponse response;
    write_log(log, "Manifest: downloading ");
    write_log(log, state.channel);
    write_log(log, "\n");
    FluxHttpResult http = flux_http_get(
        state.channel,
        (uint8_t *)manifest_text,
        sizeof(manifest_text) - 1,
        30000,
        &response
    );
    if (http != FLUX_HTTP_OK) {
        root->Close(root);
        write_log(log, "Manifest: ");
        write_log(log, flux_http_result_text(http));
        write_log(log, "\n");
        return FLUX_OTA_NETWORK_ERROR;
    }
    manifest_text[response.body_size] = 0;
    FluxUpdateManifest manifest;
    if (flux_update_parse_manifest(manifest_text, response.body_size, &manifest) !=
        FLUX_UPDATE_PARSE_OK) {
        root->Close(root);
        write_log(log, "Manifest: invalid\n");
        return FLUX_OTA_MANIFEST_ERROR;
    }
    if (!flux_update_verify_manifest_signature(
            manifest_text,
            &manifest,
            flux_update_public_key
        )) {
        root->Close(root);
        write_log(log, "Manifest: signature rejected\n");
        return FLUX_OTA_MANIFEST_ERROR;
    }
    write_log(log, "Manifest: signature valid\n");
    write_log(log, "Available: ");
    write_log(log, manifest.version);
    write_log(log, "\n");
    if (flux_update_version_compare(manifest.version, current_version) <= 0) {
        root->Close(root);
        write_log(log, "Update: already current\n");
        return FLUX_OTA_ALREADY_CURRENT;
    }
    if (!apply) {
        root->Close(root);
        write_log(log, "Update: available; run 'update apply'\n");
        return FLUX_OTA_UPDATE_AVAILABLE;
    }
    if (!manifest.size || manifest.size > FLUX_OTA_MAX_IMAGE_SIZE) {
        root->Close(root);
        write_log(log, "Image: exceeds 4 MiB slot limit\n");
        return FLUX_OTA_IMAGE_TOO_LARGE;
    }

    void *image = 0;
    if (EFI_ERROR(table->BootServices->AllocatePool(EFI_LOADER_DATA, (UINTN)manifest.size, &image))) {
        root->Close(root);
        write_log(log, "Image: memory allocation failed\n");
        return FLUX_OTA_IMAGE_ERROR;
    }
    write_log(log, "Image: downloading and verifying...\n");
    http = flux_http_get(
        manifest.image_url,
        image,
        (UINTN)manifest.size,
        120000,
        &response
    );
    if (http != FLUX_HTTP_OK || response.body_size != manifest.size) {
        table->BootServices->FreePool(image);
        root->Close(root);
        write_log(log, "Image: download failed\n");
        return FLUX_OTA_IMAGE_ERROR;
    }
    if (!flux_update_sha256_matches(image, manifest.size, manifest.sha256)) {
        table->BootServices->FreePool(image);
        root->Close(root);
        write_log(log, "Image: SHA-256 mismatch\n");
        return FLUX_OTA_INTEGRITY_ERROR;
    }

    char inactive = current_slot == 'A' ? 'B' : 'A';
    const CHAR16 *inactive_path = inactive == 'B' ? slot_b_path : slot_a_path;
    write_log(log, "Slot: writing inactive slot ");
    char slot_text[3] = {inactive, '\n', 0};
    write_log(log, slot_text);
    if (EFI_ERROR(flux_write_file(root, inactive_path, image, (UINTN)manifest.size))) {
        table->BootServices->FreePool(image);
        root->Close(root);
        write_log(log, "Slot: write failed\n");
        return FLUX_OTA_STORAGE_ERROR;
    }

    memset(image, 0, (UINTN)manifest.size);
    UINTN verify_size = 0;
    if (EFI_ERROR(flux_read_file(
            root,
            inactive_path,
            image,
            (UINTN)manifest.size,
            &verify_size
        )) || verify_size != manifest.size ||
        !flux_update_sha256_matches(image, manifest.size, manifest.sha256)) {
        table->BootServices->FreePool(image);
        root->Close(root);
        write_log(log, "Slot: post-write verification failed\n");
        return FLUX_OTA_INTEGRITY_ERROR;
    }
    table->BootServices->FreePool(image);

    state.pending = inactive;
    state.attempts = 0;
    if (inactive == 'B') {
        flux_copy_string(state.version_b, manifest.version, sizeof(state.version_b));
    } else {
        flux_copy_string(state.version_a, manifest.version, sizeof(state.version_a));
    }
    if (!write_state_to_root(root, &state)) {
        root->Close(root);
        write_log(log, "Slot: could not commit pending state\n");
        return FLUX_OTA_STORAGE_ERROR;
    }
    root->Close(root);
    write_log(log, "Update staged; rebooting into trial slot...\n");
    if (!table->RuntimeServices || !table->RuntimeServices->ResetSystem) {
        return FLUX_OTA_REBOOT_ERROR;
    }
    table->RuntimeServices->ResetSystem(0, EFI_SUCCESS, 0, 0);
    return FLUX_OTA_REBOOT_ERROR;
}

const char *flux_ota_result_text(FluxOtaResult result) {
    switch (result) {
        case FLUX_OTA_OK: return "ok";
        case FLUX_OTA_UPDATE_AVAILABLE: return "update available";
        case FLUX_OTA_ALREADY_CURRENT: return "already current";
        case FLUX_OTA_NO_CHANNEL: return "no channel configured";
        case FLUX_OTA_STORAGE_ERROR: return "storage error";
        case FLUX_OTA_NETWORK_ERROR: return "network error";
        case FLUX_OTA_MANIFEST_ERROR: return "manifest error";
        case FLUX_OTA_IMAGE_TOO_LARGE: return "image too large";
        case FLUX_OTA_IMAGE_ERROR: return "image error";
        case FLUX_OTA_INTEGRITY_ERROR: return "integrity error";
        case FLUX_OTA_REBOOT_ERROR: return "reboot failed";
    }
    return "unknown error";
}
