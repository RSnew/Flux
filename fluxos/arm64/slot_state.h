#ifndef FLUXOS_ARM64_SLOT_STATE_H
#define FLUXOS_ARM64_SLOT_STATE_H

#include "uefi.h"

#define FLUX_SLOT_STATE_CAPACITY 512
#define FLUX_SLOT_VERSION_CAPACITY 32
#define FLUX_UPDATE_CHANNEL_CAPACITY 256

typedef struct {
    char active;
    char pending;
    uint8_t attempts;
    BOOLEAN automatic;
    char version_a[FLUX_SLOT_VERSION_CAPACITY];
    char version_b[FLUX_SLOT_VERSION_CAPACITY];
    char channel[FLUX_UPDATE_CHANNEL_CAPACITY];
} FluxSlotState;

void flux_slot_state_default(FluxSlotState *state);
BOOLEAN flux_slot_state_parse(const char *text, UINTN length, FluxSlotState *state);
UINTN flux_slot_state_serialize(
    const FluxSlotState *state,
    char output[FLUX_SLOT_STATE_CAPACITY]
);
const char *flux_slot_version(const FluxSlotState *state, char slot);

#endif
