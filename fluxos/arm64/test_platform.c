#include "platform.h"

#include <stdio.h>
#include <string.h>

static EFI_FILE_PROTOCOL root;
static EFI_FILE_PROTOCOL file;
static uint8_t contents[64];
static UINTN position;
static UINTN logical_size;
static BOOLEAN set_info_called;
static BOOLEAN flush_called;
static EFI_STATUS set_info_status;

static EFI_STATUS EFIAPI mock_open(
    EFI_FILE_PROTOCOL *self,
    EFI_FILE_PROTOCOL **new_handle,
    CHAR16 *file_name,
    uint64_t open_mode,
    uint64_t attributes
) {
    (void)self;
    (void)file_name;
    (void)open_mode;
    (void)attributes;
    *new_handle = &file;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI mock_close(EFI_FILE_PROTOCOL *self) {
    (void)self;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI mock_write(
    EFI_FILE_PROTOCOL *self,
    UINTN *buffer_size,
    void *buffer
) {
    (void)self;
    if (position + *buffer_size > sizeof(contents)) return EFI_BAD_BUFFER_SIZE;
    memcpy(contents + position, buffer, *buffer_size);
    position += *buffer_size;
    if (position > logical_size) logical_size = position;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI mock_set_position(EFI_FILE_PROTOCOL *self, uint64_t next) {
    (void)self;
    position = (UINTN)next;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI mock_get_info(
    EFI_FILE_PROTOCOL *self,
    EFI_GUID *information_type,
    UINTN *buffer_size,
    void *buffer
) {
    (void)self;
    (void)information_type;
    if (*buffer_size < sizeof(EFI_FILE_INFO)) return EFI_BUFFER_TOO_SMALL;
    EFI_FILE_INFO *info = buffer;
    memset(info, 0, sizeof(*info));
    info->Size = sizeof(*info);
    info->FileSize = logical_size;
    *buffer_size = sizeof(*info);
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI mock_set_info(
    EFI_FILE_PROTOCOL *self,
    EFI_GUID *information_type,
    UINTN buffer_size,
    void *buffer
) {
    (void)self;
    (void)information_type;
    if (buffer_size < sizeof(EFI_FILE_INFO)) return EFI_BAD_BUFFER_SIZE;
    set_info_called = 1;
    if (EFI_ERROR(set_info_status)) return set_info_status;
    logical_size = ((EFI_FILE_INFO *)buffer)->FileSize;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI mock_flush(EFI_FILE_PROTOCOL *self) {
    (void)self;
    flush_called = 1;
    return EFI_SUCCESS;
}

static void reset_mock(void) {
    memset(contents, 0xA5, sizeof(contents));
    memset(&root, 0, sizeof(root));
    memset(&file, 0, sizeof(file));
    root.Open = mock_open;
    file.Close = mock_close;
    file.Write = mock_write;
    file.SetPosition = mock_set_position;
    file.GetInfo = mock_get_info;
    file.SetInfo = mock_set_info;
    file.Flush = mock_flush;
    position = 0;
    logical_size = 32;
    set_info_called = 0;
    flush_called = 0;
    set_info_status = EFI_SUCCESS;
}

static int expect(BOOLEAN condition, const char *message) {
    if (condition) return 0;
    fprintf(stderr, "FAIL: %s\n", message);
    return 1;
}

int main(void) {
    static const CHAR16 path[] = {
        '\\', 'F', 'L', 'U', 'X', 'O', 'S', '\\',
        'S', 'L', 'O', 'T', 'B', '.', 'E', 'F', 'I', 0,
    };
    static const uint8_t payload[] = {1, 2, 3, 4, 5};

    reset_mock();
    EFI_STATUS status = flux_write_file(&root, path, payload, sizeof(payload));
    if (expect(status == EFI_SUCCESS, "short write succeeds") ||
        expect(set_info_called, "SetInfo is called") ||
        expect(logical_size == sizeof(payload), "old file tail is truncated") ||
        expect(flush_called, "truncated file is flushed") ||
        expect(memcmp(contents, payload, sizeof(payload)) == 0, "payload is written")) {
        return 1;
    }

    reset_mock();
    logical_size = sizeof(payload);
    status = flux_write_file(&root, path, payload, sizeof(payload));
    if (expect(status == EFI_SUCCESS, "equal-size write succeeds") ||
        expect(!set_info_called, "equal-size write does not ask firmware to resize") ||
        expect(flush_called, "equal-size transaction is flushed")) {
        return 1;
    }

    reset_mock();
    set_info_status = EFI_DEVICE_ERROR;
    status = flux_write_file(&root, path, payload, sizeof(payload));
    if (expect(status == EFI_DEVICE_ERROR, "truncate failure is propagated") ||
        expect(!flush_called, "failed transaction is not reported as flushed")) {
        return 1;
    }

    puts("arm64 platform file transaction: ok");
    return 0;
}
