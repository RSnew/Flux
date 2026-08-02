#include "slot_state.h"
#include "runtime.h"

static BOOLEAN field_equal(const char *text, UINTN length, const char *expected) {
    UINTN index = 0;
    while (expected[index]) {
        if (index >= length || text[index] != expected[index]) return 0;
        ++index;
    }
    return index == length;
}

static BOOLEAN copy_field(char *target, UINTN capacity, const char *value, UINTN length) {
    if (!capacity || length + 1 > capacity) return 0;
    for (UINTN index = 0; index < length; ++index) target[index] = value[index];
    target[length] = 0;
    return 1;
}

void flux_slot_state_default(FluxSlotState *state) {
    memset(state, 0, sizeof(*state));
    state->active = 'A';
    state->pending = '-';
    flux_copy_string(state->version_a, "0.1.0", sizeof(state->version_a));
    flux_copy_string(state->version_b, "0.1.0", sizeof(state->version_b));
}

BOOLEAN flux_slot_state_parse(const char *text, UINTN length, FluxSlotState *state) {
    static const char magic[] = "FLUXSLOT1\n";
    if (!text || !state || length < sizeof(magic) - 1) return 0;
    for (UINTN index = 0; index < sizeof(magic) - 1; ++index) {
        if (text[index] != magic[index]) return 0;
    }
    flux_slot_state_default(state);
    UINTN cursor = sizeof(magic) - 1;
    while (cursor < length && text[cursor]) {
        UINTN start = cursor;
        while (cursor < length && text[cursor] && text[cursor] != '\r' && text[cursor] != '\n') ++cursor;
        UINTN end = cursor;
        while (cursor < length && (text[cursor] == '\r' || text[cursor] == '\n')) ++cursor;
        UINTN equals = start;
        while (equals < end && text[equals] != '=') ++equals;
        if (equals == end) continue;
        const char *value = text + equals + 1;
        UINTN value_length = end - equals - 1;
        UINTN key_length = equals - start;
        if (field_equal(text + start, key_length, "active") && value_length == 1) {
            state->active = value[0];
        } else if (field_equal(text + start, key_length, "pending") && value_length == 1) {
            state->pending = value[0];
        } else if (field_equal(text + start, key_length, "attempts") && value_length == 1 &&
                   value[0] >= '0' && value[0] <= '9') {
            state->attempts = (uint8_t)(value[0] - '0');
        } else if (field_equal(text + start, key_length, "auto") && value_length == 1) {
            state->automatic = value[0] == '1';
        } else if (field_equal(text + start, key_length, "version_a")) {
            if (!copy_field(state->version_a, sizeof(state->version_a), value, value_length)) return 0;
        } else if (field_equal(text + start, key_length, "version_b")) {
            if (!copy_field(state->version_b, sizeof(state->version_b), value, value_length)) return 0;
        } else if (field_equal(text + start, key_length, "channel")) {
            if (!copy_field(state->channel, sizeof(state->channel), value, value_length)) return 0;
        }
    }
    if ((state->active != 'A' && state->active != 'B') ||
        (state->pending != '-' && state->pending != 'A' && state->pending != 'B')) return 0;
    return 1;
}

static UINTN append_text(char *output, UINTN used, const char *text) {
    while (*text && used + 1 < FLUX_SLOT_STATE_CAPACITY) output[used++] = *text++;
    output[used] = 0;
    return used;
}

UINTN flux_slot_state_serialize(
    const FluxSlotState *state,
    char output[FLUX_SLOT_STATE_CAPACITY]
) {
    memset(output, 0, FLUX_SLOT_STATE_CAPACITY);
    UINTN used = append_text(output, 0, "FLUXSLOT1\nactive=");
    output[used++] = state->active;
    used = append_text(output, used, "\npending=");
    output[used++] = state->pending;
    used = append_text(output, used, "\nattempts=");
    output[used++] = (char)('0' + (state->attempts > 9 ? 9 : state->attempts));
    used = append_text(output, used, "\nauto=");
    output[used++] = state->automatic ? '1' : '0';
    used = append_text(output, used, "\nversion_a=");
    used = append_text(output, used, state->version_a);
    used = append_text(output, used, "\nversion_b=");
    used = append_text(output, used, state->version_b);
    used = append_text(output, used, "\nchannel=");
    used = append_text(output, used, state->channel);
    used = append_text(output, used, "\n");
    return used;
}

const char *flux_slot_version(const FluxSlotState *state, char slot) {
    return slot == 'B' ? state->version_b : state->version_a;
}
