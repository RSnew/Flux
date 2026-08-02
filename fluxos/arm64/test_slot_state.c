#include "slot_state.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    FluxSlotState state;
    flux_slot_state_default(&state);
    state.active = 'B';
    state.pending = 'A';
    state.attempts = 2;
    state.automatic = 1;
    strcpy(state.channel, "http://10.0.2.2/manifest.fluxup");
    strcpy(state.version_a, "0.3.0");

    char text[FLUX_SLOT_STATE_CAPACITY];
    UINTN length = flux_slot_state_serialize(&state, text);
    assert(length > 0 && length < sizeof(text));

    FluxSlotState parsed;
    assert(flux_slot_state_parse(text, sizeof(text), &parsed));
    assert(parsed.active == 'B');
    assert(parsed.pending == 'A');
    assert(parsed.attempts == 2);
    assert(parsed.automatic == 1);
    assert(strcmp(parsed.channel, state.channel) == 0);
    assert(strcmp(parsed.version_a, "0.3.0") == 0);

    text[0] = 'X';
    assert(!flux_slot_state_parse(text, sizeof(text), &parsed));
    puts("arm64 slot state: ok");
    return 0;
}
