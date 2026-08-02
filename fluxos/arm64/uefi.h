#ifndef FLUXOS_ARM64_UEFI_H
#define FLUXOS_ARM64_UEFI_H

#include <stdint.h>

typedef void *EFI_HANDLE;
typedef void *EFI_EVENT;
typedef uint64_t EFI_STATUS;
typedef uint64_t UINTN;
typedef uint16_t CHAR16;
typedef char CHAR8;
typedef uint8_t BOOLEAN;
typedef UINTN EFI_TPL;

#define EFIAPI
#define EFI_SUCCESS 0
#define EFI_ERROR(status) (((status) & (1ULL << 63)) != 0)
#define EFI_LOAD_ERROR ((EFI_STATUS)(1ULL << 63) | 1)
#define EFI_INVALID_PARAMETER ((EFI_STATUS)(1ULL << 63) | 2)
#define EFI_UNSUPPORTED ((EFI_STATUS)(1ULL << 63) | 3)
#define EFI_BAD_BUFFER_SIZE ((EFI_STATUS)(1ULL << 63) | 4)
#define EFI_BUFFER_TOO_SMALL ((EFI_STATUS)(1ULL << 63) | 5)
#define EFI_NOT_READY ((EFI_STATUS)(1ULL << 63) | 6)
#define EFI_DEVICE_ERROR ((EFI_STATUS)(1ULL << 63) | 7)
#define EFI_WRITE_PROTECTED ((EFI_STATUS)(1ULL << 63) | 8)
#define EFI_OUT_OF_RESOURCES ((EFI_STATUS)(1ULL << 63) | 9)
#define EFI_NOT_FOUND ((EFI_STATUS)(1ULL << 63) | 14)
#define EFI_TIMEOUT ((EFI_STATUS)(1ULL << 63) | 18)

#define EFI_LOADER_DATA 2
#define EVT_NOTIFY_SIGNAL 0x00000200U
#define TPL_CALLBACK 8

typedef struct {
    uint64_t Signature;
    uint32_t Revision;
    uint32_t HeaderSize;
    uint32_t CRC32;
    uint32_t Reserved;
} EFI_TABLE_HEADER;

typedef struct {
    uint16_t ScanCode;
    CHAR16 UnicodeChar;
} EFI_INPUT_KEY;

typedef struct {
    uint32_t Data1;
    uint16_t Data2;
    uint16_t Data3;
    uint8_t Data4[8];
} EFI_GUID;

typedef struct {
    uint16_t Year;
    uint8_t Month;
    uint8_t Day;
    uint8_t Hour;
    uint8_t Minute;
    uint8_t Second;
    uint8_t Pad1;
    uint32_t Nanosecond;
    int16_t TimeZone;
    uint8_t Daylight;
    uint8_t Pad2;
} EFI_TIME;

typedef struct EFI_SIMPLE_TEXT_INPUT_PROTOCOL EFI_SIMPLE_TEXT_INPUT_PROTOCOL;
typedef struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;
typedef struct EFI_GRAPHICS_OUTPUT_PROTOCOL EFI_GRAPHICS_OUTPUT_PROTOCOL;
typedef struct EFI_FILE_PROTOCOL EFI_FILE_PROTOCOL;
typedef struct EFI_SIMPLE_FILE_SYSTEM_PROTOCOL EFI_SIMPLE_FILE_SYSTEM_PROTOCOL;

struct EFI_SIMPLE_TEXT_INPUT_PROTOCOL {
    EFI_STATUS(EFIAPI *Reset)(EFI_SIMPLE_TEXT_INPUT_PROTOCOL *self, BOOLEAN extended);
    EFI_STATUS(EFIAPI *ReadKeyStroke)(
        EFI_SIMPLE_TEXT_INPUT_PROTOCOL *self,
        EFI_INPUT_KEY *key
    );
    void *WaitForKey;
};

typedef struct {
    int32_t MaxMode;
    int32_t Mode;
    int32_t Attribute;
    int32_t CursorColumn;
    int32_t CursorRow;
    BOOLEAN CursorVisible;
} SIMPLE_TEXT_OUTPUT_MODE;

struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL {
    EFI_STATUS(EFIAPI *Reset)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self, BOOLEAN extended);
    EFI_STATUS(EFIAPI *OutputString)(
        EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self,
        CHAR16 *string
    );
    EFI_STATUS(EFIAPI *TestString)(
        EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self,
        CHAR16 *string
    );
    EFI_STATUS(EFIAPI *QueryMode)(
        EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self,
        UINTN mode,
        UINTN *columns,
        UINTN *rows
    );
    EFI_STATUS(EFIAPI *SetMode)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self, UINTN mode);
    EFI_STATUS(EFIAPI *SetAttribute)(
        EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self,
        UINTN attribute
    );
    EFI_STATUS(EFIAPI *ClearScreen)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self);
    EFI_STATUS(EFIAPI *SetCursorPosition)(
        EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self,
        UINTN column,
        UINTN row
    );
    EFI_STATUS(EFIAPI *EnableCursor)(
        EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self,
        BOOLEAN visible
    );
    SIMPLE_TEXT_OUTPUT_MODE *Mode;
};

typedef struct {
    uint32_t RedMask;
    uint32_t GreenMask;
    uint32_t BlueMask;
    uint32_t ReservedMask;
} EFI_PIXEL_BITMASK;

typedef struct {
    uint32_t Version;
    uint32_t HorizontalResolution;
    uint32_t VerticalResolution;
    uint32_t PixelFormat;
    EFI_PIXEL_BITMASK PixelInformation;
    uint32_t PixelsPerScanLine;
} EFI_GRAPHICS_OUTPUT_MODE_INFORMATION;

typedef struct {
    uint32_t MaxMode;
    uint32_t Mode;
    EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *Info;
    UINTN SizeOfInfo;
    uint64_t FrameBufferBase;
    UINTN FrameBufferSize;
} EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE;

struct EFI_GRAPHICS_OUTPUT_PROTOCOL {
    EFI_STATUS(EFIAPI *QueryMode)(
        EFI_GRAPHICS_OUTPUT_PROTOCOL *self,
        uint32_t mode,
        UINTN *size,
        EFI_GRAPHICS_OUTPUT_MODE_INFORMATION **info
    );
    EFI_STATUS(EFIAPI *SetMode)(
        EFI_GRAPHICS_OUTPUT_PROTOCOL *self,
        uint32_t mode
    );
    void *Blt;
    EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE *Mode;
};

typedef struct {
    EFI_TABLE_HEADER Hdr;
    EFI_STATUS(EFIAPI *GetTime)(EFI_TIME *time, void *capabilities);
    void *ServicesBeforeResetSystem[9];
    void(EFIAPI *ResetSystem)(
        uint32_t reset_type,
        EFI_STATUS reset_status,
        UINTN data_size,
        void *reset_data
    );
} EFI_RUNTIME_SERVICES;

typedef struct {
    EFI_TABLE_HEADER Hdr;
    void *RaiseTPL;
    void *RestoreTPL;
    void *AllocatePages;
    void *FreePages;
    void *GetMemoryMap;
    EFI_STATUS(EFIAPI *AllocatePool)(
        uint32_t pool_type,
        UINTN size,
        void **buffer
    );
    EFI_STATUS(EFIAPI *FreePool)(void *buffer);
    EFI_STATUS(EFIAPI *CreateEvent)(
        uint32_t type,
        EFI_TPL notify_tpl,
        void(EFIAPI *notify_function)(EFI_EVENT event, void *context),
        void *notify_context,
        EFI_EVENT *event
    );
    void *SetTimer;
    EFI_STATUS(EFIAPI *WaitForEvent)(
        UINTN number_of_events,
        EFI_EVENT *event,
        UINTN *index
    );
    void *SignalEvent;
    EFI_STATUS(EFIAPI *CloseEvent)(EFI_EVENT event);
    void *CheckEvent;
    void *InstallProtocolInterface;
    void *ReinstallProtocolInterface;
    void *UninstallProtocolInterface;
    EFI_STATUS(EFIAPI *HandleProtocol)(
        EFI_HANDLE handle,
        EFI_GUID *protocol,
        void **interface
    );
    void *Reserved;
    void *RegisterProtocolNotify;
    void *LocateHandle;
    void *LocateDevicePath;
    void *InstallConfigurationTable;
    EFI_STATUS(EFIAPI *LoadImage)(
        BOOLEAN boot_policy,
        EFI_HANDLE parent_image_handle,
        void *device_path,
        void *source_buffer,
        UINTN source_size,
        EFI_HANDLE *image_handle
    );
    EFI_STATUS(EFIAPI *StartImage)(
        EFI_HANDLE image_handle,
        UINTN *exit_data_size,
        CHAR16 **exit_data
    );
    void *Exit;
    EFI_STATUS(EFIAPI *UnloadImage)(EFI_HANDLE image_handle);
    void *ExitBootServices;
    void *GetNextMonotonicCount;
    EFI_STATUS(EFIAPI *Stall)(UINTN microseconds);
    void *SetWatchdogTimer;
    void *ConnectController;
    void *DisconnectController;
    void *OpenProtocol;
    void *CloseProtocol;
    void *OpenProtocolInformation;
    void *ProtocolsPerHandle;
    void *LocateHandleBuffer;
    EFI_STATUS(EFIAPI *LocateProtocol)(
        EFI_GUID *protocol,
        void *registration,
        void **interface
    );
} EFI_BOOT_SERVICES;

typedef struct {
    uint32_t Revision;
    EFI_HANDLE ParentHandle;
    void *SystemTable;
    EFI_HANDLE DeviceHandle;
    void *FilePath;
    void *Reserved;
    uint32_t LoadOptionsSize;
    void *LoadOptions;
    void *ImageBase;
    uint64_t ImageSize;
    uint32_t ImageCodeType;
    uint32_t ImageDataType;
    EFI_STATUS(EFIAPI *Unload)(EFI_HANDLE image_handle);
} EFI_LOADED_IMAGE_PROTOCOL;

struct EFI_SIMPLE_FILE_SYSTEM_PROTOCOL {
    uint64_t Revision;
    EFI_STATUS(EFIAPI *OpenVolume)(
        EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *self,
        EFI_FILE_PROTOCOL **root
    );
};

struct EFI_FILE_PROTOCOL {
    uint64_t Revision;
    EFI_STATUS(EFIAPI *Open)(
        EFI_FILE_PROTOCOL *self,
        EFI_FILE_PROTOCOL **new_handle,
        CHAR16 *file_name,
        uint64_t open_mode,
        uint64_t attributes
    );
    EFI_STATUS(EFIAPI *Close)(EFI_FILE_PROTOCOL *self);
    void *Delete;
    EFI_STATUS(EFIAPI *Read)(
        EFI_FILE_PROTOCOL *self,
        UINTN *buffer_size,
        void *buffer
    );
    EFI_STATUS(EFIAPI *Write)(
        EFI_FILE_PROTOCOL *self,
        UINTN *buffer_size,
        void *buffer
    );
    EFI_STATUS(EFIAPI *GetPosition)(
        EFI_FILE_PROTOCOL *self,
        uint64_t *position
    );
    EFI_STATUS(EFIAPI *SetPosition)(
        EFI_FILE_PROTOCOL *self,
        uint64_t position
    );
    EFI_STATUS(EFIAPI *GetInfo)(
        EFI_FILE_PROTOCOL *self,
        EFI_GUID *information_type,
        UINTN *buffer_size,
        void *buffer
    );
    EFI_STATUS(EFIAPI *SetInfo)(
        EFI_FILE_PROTOCOL *self,
        EFI_GUID *information_type,
        UINTN buffer_size,
        void *buffer
    );
    EFI_STATUS(EFIAPI *Flush)(EFI_FILE_PROTOCOL *self);
};

typedef struct {
    uint64_t Size;
    uint64_t FileSize;
    uint64_t PhysicalSize;
    EFI_TIME CreateTime;
    EFI_TIME LastAccessTime;
    EFI_TIME ModificationTime;
    uint64_t Attribute;
    CHAR16 FileName[1];
} EFI_FILE_INFO;

#define EFI_FILE_MODE_READ 0x0000000000000001ULL
#define EFI_FILE_MODE_WRITE 0x0000000000000002ULL

typedef struct {
    EFI_TABLE_HEADER Hdr;
    CHAR16 *FirmwareVendor;
    uint32_t FirmwareRevision;
    uint32_t Pad;
    EFI_HANDLE ConsoleInHandle;
    EFI_SIMPLE_TEXT_INPUT_PROTOCOL *ConIn;
    EFI_HANDLE ConsoleOutHandle;
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *ConOut;
    EFI_HANDLE StandardErrorHandle;
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *StdErr;
    EFI_RUNTIME_SERVICES *RuntimeServices;
    EFI_BOOT_SERVICES *BootServices;
    UINTN NumberOfTableEntries;
    void *ConfigurationTable;
} EFI_SYSTEM_TABLE;

#endif
