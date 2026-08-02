#ifndef FLUXOS_ARM64_NETWORK_H
#define FLUXOS_ARM64_NETWORK_H

#include "uefi.h"

typedef enum {
    FLUX_NETWORK_OK = 0,
    FLUX_NETWORK_UNAVAILABLE,
    FLUX_NETWORK_START_FAILED,
    FLUX_NETWORK_DHCP_TIMEOUT,
} FluxNetworkResult;

FluxNetworkResult flux_network_init(EFI_SYSTEM_TABLE *table);
FluxNetworkResult flux_network_wait_ready(uint32_t timeout_ms);
void flux_network_poll(void);
BOOLEAN flux_network_ready(void);
const char *flux_network_address(void);
uint32_t flux_network_now_ms(void);

#endif
