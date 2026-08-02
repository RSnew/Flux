#include "network.h"

#include "runtime.h"
#include "uefi_snp.h"

#include "lwip/dhcp.h"
#include "lwip/etharp.h"
#include "lwip/init.h"
#include "lwip/ip4_addr.h"
#include "lwip/netif.h"
#include "lwip/pbuf.h"
#include "lwip/timeouts.h"
#include "netif/ethernet.h"

#define FLUX_NETWORK_FRAME_CAPACITY 2048

static EFI_SYSTEM_TABLE *network_table;
static EFI_SIMPLE_NETWORK_PROTOCOL *network_snp;
static struct netif network_interface;
static BOOLEAN network_initialized;
static BOOLEAN network_has_address;
static char network_address_text[16] = "0.0.0.0";
static uint8_t receive_frame[FLUX_NETWORK_FRAME_CAPACITY];
static uint8_t transmit_frame[FLUX_NETWORK_FRAME_CAPACITY];

static uint64_t timer_count(void) {
    uint64_t value;
    __asm__ volatile("mrs %0, cntpct_el0" : "=r"(value));
    return value;
}

static uint64_t timer_frequency(void) {
    uint64_t value;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(value));
    return value;
}

uint32_t flux_network_now_ms(void) {
    uint64_t count = timer_count();
    uint64_t frequency = timer_frequency();
    if (!frequency) return 0;
    return (uint32_t)((count / frequency) * 1000ULL +
        ((count % frequency) * 1000ULL) / frequency);
}

uint32_t sys_now(void) {
    return flux_network_now_ms();
}

uint32_t flux_lwip_rand(void) {
    uint64_t value = timer_count();
    value ^= value >> 17;
    value ^= value << 13;
    return (uint32_t)(value ^ (value >> 32));
}

void flux_lwip_assert(const char *message) {
    (void)message;
    for (;;) {
        __asm__ volatile("wfe");
    }
}

static err_t snp_link_output(struct netif *netif, struct pbuf *packet) {
    (void)netif;
    if (!network_snp || !packet || packet->tot_len > sizeof(transmit_frame)) return ERR_BUF;
    uint16_t copied = pbuf_copy_partial(packet, transmit_frame, packet->tot_len, 0);
    if (copied != packet->tot_len) return ERR_BUF;

    EFI_STATUS status = network_snp->Transmit(
        network_snp,
        0,
        copied,
        transmit_frame,
        0,
        0,
        0
    );
    if (status == EFI_NOT_READY) {
        for (uint32_t attempt = 0; attempt < 2000 && status == EFI_NOT_READY; ++attempt) {
            void *completed = 0;
            if (EFI_ERROR(network_snp->GetStatus(network_snp, 0, &completed))) return ERR_IF;
            network_table->BootServices->Stall(50);
            status = network_snp->Transmit(network_snp, 0, copied, transmit_frame, 0, 0, 0);
        }
    }
    if (EFI_ERROR(status)) return ERR_IF;

    for (uint32_t attempt = 0; attempt < 2000; ++attempt) {
        void *completed = 0;
        if (EFI_ERROR(network_snp->GetStatus(network_snp, 0, &completed))) return ERR_IF;
        if (completed == transmit_frame) return ERR_OK;
        network_table->BootServices->Stall(50);
    }
    return ERR_TIMEOUT;
}

static err_t snp_netif_init(struct netif *netif) {
    if (!network_snp || !network_snp->Mode || network_snp->Mode->HwAddressSize < 6) return ERR_IF;
    netif->name[0] = 'f';
    netif->name[1] = 'x';
    netif->output = etharp_output;
    netif->linkoutput = snp_link_output;
    netif->hwaddr_len = 6;
    memcpy(netif->hwaddr, network_snp->Mode->CurrentAddress.Addr, 6);
    netif->mtu = 1500;
    netif->flags = NETIF_FLAG_BROADCAST | NETIF_FLAG_ETHARP | NETIF_FLAG_LINK_UP;
    return ERR_OK;
}

static void update_address_text(void) {
    const ip4_addr_t *address = netif_ip4_addr(&network_interface);
    if (ip4_addr_isany_val(*address)) return;
    uint32_t value = lwip_ntohl(ip4_addr_get_u32(address));
    uint8_t octets[4] = {
        (uint8_t)(value >> 24),
        (uint8_t)(value >> 16),
        (uint8_t)(value >> 8),
        (uint8_t)value,
    };
    uint32_t position = 0;
    for (uint32_t index = 0; index < 4; ++index) {
        uint8_t octet = octets[index];
        if (octet >= 100) network_address_text[position++] = (char)('0' + octet / 100);
        if (octet >= 10) network_address_text[position++] = (char)('0' + (octet / 10) % 10);
        network_address_text[position++] = (char)('0' + octet % 10);
        if (index != 3) network_address_text[position++] = '.';
    }
    network_address_text[position] = 0;
    network_has_address = 1;
}

FluxNetworkResult flux_network_init(EFI_SYSTEM_TABLE *table) {
    if (network_initialized) return FLUX_NETWORK_OK;
    if (!table || !table->BootServices || !table->BootServices->LocateProtocol) {
        return FLUX_NETWORK_UNAVAILABLE;
    }
    EFI_GUID snp_guid = {
        0xa19832b9, 0xac25, 0x11d3,
        {0x9a, 0x2d, 0x00, 0x90, 0x27, 0x3f, 0xc1, 0x4d}
    };
    EFI_STATUS status = table->BootServices->LocateProtocol(
        &snp_guid,
        0,
        (void **)&network_snp
    );
    if (EFI_ERROR(status) || !network_snp || !network_snp->Mode) {
        return FLUX_NETWORK_UNAVAILABLE;
    }
    network_table = table;
    if (network_snp->Mode->State == EFI_SIMPLE_NETWORK_STOPPED) {
        status = network_snp->Start(network_snp);
        if (EFI_ERROR(status)) return FLUX_NETWORK_START_FAILED;
    }
    if (network_snp->Mode->State == EFI_SIMPLE_NETWORK_STARTED) {
        status = network_snp->Initialize(network_snp, 0, 0);
        if (EFI_ERROR(status)) return FLUX_NETWORK_START_FAILED;
    }
    if (network_snp->Mode->State != EFI_SIMPLE_NETWORK_INITIALIZED) {
        return FLUX_NETWORK_START_FAILED;
    }
    (void)network_snp->ReceiveFilters(
        network_snp,
        EFI_SIMPLE_NETWORK_RECEIVE_UNICAST | EFI_SIMPLE_NETWORK_RECEIVE_BROADCAST,
        0,
        0,
        0,
        0
    );

    lwip_init();
    ip4_addr_t zero;
    ip4_addr_set_zero(&zero);
    if (!netif_add(
            &network_interface,
            &zero,
            &zero,
            &zero,
            0,
            snp_netif_init,
            ethernet_input
        )) {
        return FLUX_NETWORK_START_FAILED;
    }
    netif_set_default(&network_interface);
    netif_set_up(&network_interface);
    netif_set_link_up(&network_interface);
    netif_set_hostname(&network_interface, "fluxos-arm64");
    if (dhcp_start(&network_interface) != ERR_OK) return FLUX_NETWORK_START_FAILED;
    network_initialized = 1;
    return FLUX_NETWORK_OK;
}

void flux_network_poll(void) {
    if (!network_initialized || !network_snp) return;
    for (;;) {
        UINTN frame_size = sizeof(receive_frame);
        EFI_STATUS status = network_snp->Receive(
            network_snp,
            0,
            &frame_size,
            receive_frame,
            0,
            0,
            0
        );
        if (status == EFI_NOT_READY) break;
        if (EFI_ERROR(status) || !frame_size || frame_size > sizeof(receive_frame)) break;
        struct pbuf *packet = pbuf_alloc(PBUF_RAW, (uint16_t)frame_size, PBUF_POOL);
        if (!packet) continue;
        if (pbuf_take(packet, receive_frame, (uint16_t)frame_size) != ERR_OK ||
            network_interface.input(packet, &network_interface) != ERR_OK) {
            pbuf_free(packet);
        }
    }
    sys_check_timeouts();
    update_address_text();
}

FluxNetworkResult flux_network_wait_ready(uint32_t timeout_ms) {
    if (!network_initialized) return FLUX_NETWORK_UNAVAILABLE;
    uint32_t started = flux_network_now_ms();
    while (!network_has_address && (uint32_t)(flux_network_now_ms() - started) < timeout_ms) {
        flux_network_poll();
        network_table->BootServices->Stall(1000);
    }
    return network_has_address ? FLUX_NETWORK_OK : FLUX_NETWORK_DHCP_TIMEOUT;
}

BOOLEAN flux_network_ready(void) {
    return network_has_address;
}

const char *flux_network_address(void) {
    return network_address_text;
}
