#ifndef FLUXOS_ARM64_UEFI_SNP_H
#define FLUXOS_ARM64_UEFI_SNP_H

#include "uefi.h"

#define EFI_SIMPLE_NETWORK_STOPPED 0
#define EFI_SIMPLE_NETWORK_STARTED 1
#define EFI_SIMPLE_NETWORK_INITIALIZED 2

#define EFI_SIMPLE_NETWORK_RECEIVE_UNICAST 0x01U
#define EFI_SIMPLE_NETWORK_RECEIVE_MULTICAST 0x02U
#define EFI_SIMPLE_NETWORK_RECEIVE_BROADCAST 0x04U

typedef struct {
    uint8_t Addr[32];
} EFI_MAC_ADDRESS;

typedef struct {
    uint32_t State;
    uint32_t HwAddressSize;
    uint32_t MediaHeaderSize;
    uint32_t MaxPacketSize;
    uint32_t NvRamSize;
    uint32_t NvRamAccessSize;
    uint32_t ReceiveFilterMask;
    uint32_t ReceiveFilterSetting;
    uint32_t MaxMCastFilterCount;
    uint32_t MCastFilterCount;
    EFI_MAC_ADDRESS MCastFilter[16];
    EFI_MAC_ADDRESS CurrentAddress;
    EFI_MAC_ADDRESS BroadcastAddress;
    EFI_MAC_ADDRESS PermanentAddress;
    uint8_t IfType;
    BOOLEAN MacAddressChangeable;
    BOOLEAN MultipleTxSupported;
    BOOLEAN MediaPresentSupported;
    BOOLEAN MediaPresent;
} EFI_SIMPLE_NETWORK_MODE;

typedef struct EFI_SIMPLE_NETWORK_PROTOCOL EFI_SIMPLE_NETWORK_PROTOCOL;

struct EFI_SIMPLE_NETWORK_PROTOCOL {
    uint64_t Revision;
    EFI_STATUS(EFIAPI *Start)(EFI_SIMPLE_NETWORK_PROTOCOL *self);
    EFI_STATUS(EFIAPI *Stop)(EFI_SIMPLE_NETWORK_PROTOCOL *self);
    EFI_STATUS(EFIAPI *Initialize)(
        EFI_SIMPLE_NETWORK_PROTOCOL *self,
        UINTN extra_receive_buffer_size,
        UINTN extra_transmit_buffer_size
    );
    EFI_STATUS(EFIAPI *Reset)(EFI_SIMPLE_NETWORK_PROTOCOL *self, BOOLEAN extended_verification);
    EFI_STATUS(EFIAPI *Shutdown)(EFI_SIMPLE_NETWORK_PROTOCOL *self);
    EFI_STATUS(EFIAPI *ReceiveFilters)(
        EFI_SIMPLE_NETWORK_PROTOCOL *self,
        uint32_t enable,
        uint32_t disable,
        BOOLEAN reset_multicast_filter,
        UINTN multicast_filter_count,
        EFI_MAC_ADDRESS *multicast_filter
    );
    EFI_STATUS(EFIAPI *StationAddress)(
        EFI_SIMPLE_NETWORK_PROTOCOL *self,
        BOOLEAN reset,
        EFI_MAC_ADDRESS *new_address
    );
    void *Statistics;
    void *MCastIpToMac;
    void *NvData;
    EFI_STATUS(EFIAPI *GetStatus)(
        EFI_SIMPLE_NETWORK_PROTOCOL *self,
        uint32_t *interrupt_status,
        void **transmit_buffer
    );
    EFI_STATUS(EFIAPI *Transmit)(
        EFI_SIMPLE_NETWORK_PROTOCOL *self,
        UINTN header_size,
        UINTN buffer_size,
        void *buffer,
        EFI_MAC_ADDRESS *source_address,
        EFI_MAC_ADDRESS *destination_address,
        uint16_t *protocol
    );
    EFI_STATUS(EFIAPI *Receive)(
        EFI_SIMPLE_NETWORK_PROTOCOL *self,
        UINTN *header_size,
        UINTN *buffer_size,
        void *buffer,
        EFI_MAC_ADDRESS *source_address,
        EFI_MAC_ADDRESS *destination_address,
        uint16_t *protocol
    );
    EFI_EVENT WaitForPacket;
    EFI_SIMPLE_NETWORK_MODE *Mode;
};

#endif
