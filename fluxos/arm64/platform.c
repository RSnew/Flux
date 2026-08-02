#include "platform.h"

static EFI_GUID loaded_image_guid = {
    0x5b1b31a1, 0x9562, 0x11d2,
    {0x8e, 0x3f, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
};

static EFI_GUID simple_file_system_guid = {
    0x964e5b22, 0x6459, 0x11d2,
    {0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
};

static EFI_GUID file_info_guid = {
    0x09576e92, 0x6d3f, 0x11d2,
    {0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
};

#define FILE_INFO_CAPACITY 512

EFI_STATUS flux_open_boot_volume(
    EFI_SYSTEM_TABLE *table,
    EFI_HANDLE image_handle,
    EFI_FILE_PROTOCOL **root
) {
    EFI_LOADED_IMAGE_PROTOCOL *loaded = 0;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *file_system = 0;
    if (!table || !table->BootServices || !root) return EFI_INVALID_PARAMETER;
    EFI_STATUS status = table->BootServices->HandleProtocol(
        image_handle,
        &loaded_image_guid,
        (void **)&loaded
    );
    if (EFI_ERROR(status) || !loaded) return status;
    status = table->BootServices->HandleProtocol(
        loaded->DeviceHandle,
        &simple_file_system_guid,
        (void **)&file_system
    );
    if (EFI_ERROR(status) || !file_system) return status;
    return file_system->OpenVolume(file_system, root);
}

EFI_STATUS flux_read_file(
    EFI_FILE_PROTOCOL *root,
    const CHAR16 *path,
    void *buffer,
    UINTN capacity,
    UINTN *size
) {
    EFI_FILE_PROTOCOL *file = 0;
    if (!root || !path || !buffer || !size) return EFI_INVALID_PARAMETER;
    EFI_STATUS status = root->Open(
        root,
        &file,
        (CHAR16 *)path,
        EFI_FILE_MODE_READ,
        0
    );
    if (EFI_ERROR(status)) return status;
    *size = capacity;
    status = file->Read(file, size, buffer);
    file->Close(file);
    return status;
}

EFI_STATUS flux_write_file(
    EFI_FILE_PROTOCOL *root,
    const CHAR16 *path,
    const void *buffer,
    UINTN size
) {
    EFI_FILE_PROTOCOL *file = 0;
    if (!root || !path || !buffer) return EFI_INVALID_PARAMETER;
    EFI_STATUS status = root->Open(
        root,
        &file,
        (CHAR16 *)path,
        EFI_FILE_MODE_READ | EFI_FILE_MODE_WRITE,
        0
    );
    if (EFI_ERROR(status)) return status;
    status = file->SetPosition(file, 0);
    UINTN written = size;
    if (!EFI_ERROR(status)) status = file->Write(file, &written, (void *)buffer);
    if (!EFI_ERROR(status) && written != size) status = EFI_DEVICE_ERROR;
    if (!EFI_ERROR(status)) {
        uint8_t info_buffer[FILE_INFO_CAPACITY];
        UINTN info_size = sizeof(info_buffer);
        if (!file->GetInfo || !file->SetInfo) {
            status = EFI_UNSUPPORTED;
        } else {
            status = file->GetInfo(file, &file_info_guid, &info_size, info_buffer);
            if (!EFI_ERROR(status)) {
                EFI_FILE_INFO *info = (EFI_FILE_INFO *)info_buffer;
                if (info->FileSize > size) {
                    info->FileSize = size;
                    status = file->SetInfo(file, &file_info_guid, info_size, info);
                }
            }
        }
    }
    if (!EFI_ERROR(status) && file->Flush) status = file->Flush(file);
    file->Close(file);
    return status;
}
