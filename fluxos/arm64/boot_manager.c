#include "platform.h"
#include "runtime.h"
#include "slot_state.h"
#include "uefi.h"

#define SLOT_IMAGE_CAPACITY (4U * 1024U * 1024U)
#define MAX_PENDING_ATTEMPTS 3

static EFI_SYSTEM_TABLE *system_table;

EFI_STATUS EFIAPI efi_main(EFI_HANDLE image_handle, EFI_SYSTEM_TABLE *table);
static void *volatile image_relocation_anchor = (void *)&efi_main;

static void write_console(const char *text) {
    CHAR16 buffer[160];
    UINTN used = 0;
    while (*text) {
        char character = *text++;
        if (character == '\n') {
            buffer[used++] = '\r';
            buffer[used++] = '\n';
        } else {
            buffer[used++] = (CHAR16)(uint8_t)character;
        }
        if (used + 2 >= sizeof(buffer) / sizeof(buffer[0])) {
            buffer[used] = 0;
            system_table->ConOut->OutputString(system_table->ConOut, buffer);
            used = 0;
        }
    }
    if (used) {
        buffer[used] = 0;
        system_table->ConOut->OutputString(system_table->ConOut, buffer);
    }
}

static EFI_STATUS save_state(EFI_FILE_PROTOCOL *root, const FluxSlotState *state) {
    char buffer[FLUX_SLOT_STATE_CAPACITY];
    (void)flux_slot_state_serialize(state, buffer);
    return flux_write_file(root, L"\\FLUXOS\\UPDATE.CFG", buffer, sizeof(buffer));
}

static EFI_STATUS start_slot(
    EFI_HANDLE parent_image,
    EFI_FILE_PROTOCOL *root,
    char slot
) {
    CHAR16 path[] = L"\\FLUXOS\\SLOTA.EFI";
    path[12] = (CHAR16)slot;
    void *image_buffer = 0;
    EFI_STATUS status = system_table->BootServices->AllocatePool(
        EFI_LOADER_DATA,
        SLOT_IMAGE_CAPACITY,
        &image_buffer
    );
    if (EFI_ERROR(status)) return status;
    UINTN image_size = 0;
    status = flux_read_file(root, path, image_buffer, SLOT_IMAGE_CAPACITY, &image_size);
    if (EFI_ERROR(status) || !image_size || image_size == SLOT_IMAGE_CAPACITY) {
        system_table->BootServices->FreePool(image_buffer);
        return EFI_ERROR(status) ? status : EFI_BAD_BUFFER_SIZE;
    }

    EFI_HANDLE child = 0;
    status = system_table->BootServices->LoadImage(
        0,
        parent_image,
        0,
        image_buffer,
        image_size,
        &child
    );
    system_table->BootServices->FreePool(image_buffer);
    if (EFI_ERROR(status)) return status;

    EFI_GUID loaded_image_guid = {
        0x5b1b31a1, 0x9562, 0x11d2,
        {0x8e, 0x3f, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
    };
    EFI_LOADED_IMAGE_PROTOCOL *loaded = 0;
    EFI_LOADED_IMAGE_PROTOCOL *parent_loaded = 0;
    CHAR16 options[] = L"FLUXSLOT=A";
    options[9] = (CHAR16)slot;
    (void)system_table->BootServices->HandleProtocol(
        parent_image,
        &loaded_image_guid,
        (void **)&parent_loaded
    );
    if (!EFI_ERROR(system_table->BootServices->HandleProtocol(
            child,
            &loaded_image_guid,
            (void **)&loaded
        )) && loaded) {
        loaded->LoadOptions = options;
        loaded->LoadOptionsSize = sizeof(options);
        if (parent_loaded) loaded->DeviceHandle = parent_loaded->DeviceHandle;
    }
    status = system_table->BootServices->StartImage(child, 0, 0);
    if (system_table->BootServices->UnloadImage) {
        (void)system_table->BootServices->UnloadImage(child);
    }
    return status;
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE image_handle, EFI_SYSTEM_TABLE *table) {
    (void)image_relocation_anchor;
    system_table = table;
    EFI_FILE_PROTOCOL *root = 0;
    EFI_STATUS status = flux_open_boot_volume(table, image_handle, &root);
    if (EFI_ERROR(status)) {
        write_console("FluxOS boot: volume unavailable\n");
        return status;
    }

    char state_buffer[FLUX_SLOT_STATE_CAPACITY];
    UINTN state_size = 0;
    FluxSlotState state;
    status = flux_read_file(
        root,
        L"\\FLUXOS\\UPDATE.CFG",
        state_buffer,
        sizeof(state_buffer),
        &state_size
    );
    if (EFI_ERROR(status) || !flux_slot_state_parse(state_buffer, state_size, &state)) {
        flux_slot_state_default(&state);
    }

    char selected = state.active;
    if (state.pending == 'A' || state.pending == 'B') {
        if (state.attempts >= MAX_PENDING_ATTEMPTS) {
            state.pending = '-';
            state.attempts = 0;
            (void)save_state(root, &state);
        } else {
            selected = state.pending;
            ++state.attempts;
            status = save_state(root, &state);
            if (EFI_ERROR(status)) selected = state.active;
        }
    }

    write_console("FluxOS boot manager: slot ");
    char selected_text[3] = {selected, '\n', 0};
    write_console(selected_text);
    status = start_slot(image_handle, root, selected);
    if (EFI_ERROR(status) && selected != state.active) {
        write_console("FluxOS boot: pending slot failed, rolling back\n");
        state.pending = '-';
        state.attempts = 0;
        (void)save_state(root, &state);
        status = start_slot(image_handle, root, state.active);
    }
    root->Close(root);
    if (EFI_ERROR(status)) write_console("FluxOS boot: no bootable slot\n");
    return status;
}
