#include "runtime.h"

void *memcpy(void *destination, const void *source, UINTN length) {
    uint8_t *out = destination;
    const uint8_t *in = source;
    for (UINTN index = 0; index < length; ++index) out[index] = in[index];
    return destination;
}

void *memset(void *destination, int value, UINTN length) {
    uint8_t *out = destination;
    for (UINTN index = 0; index < length; ++index) out[index] = (uint8_t)value;
    return destination;
}

void *memmove(void *destination, const void *source, UINTN length) {
    uint8_t *out = destination;
    const uint8_t *in = source;
    if (out < in) {
        for (UINTN index = 0; index < length; ++index) out[index] = in[index];
    } else if (out > in) {
        for (UINTN index = length; index; --index) out[index - 1] = in[index - 1];
    }
    return destination;
}

int memcmp(const void *left, const void *right, UINTN length) {
    const uint8_t *left_bytes = left;
    const uint8_t *right_bytes = right;
    for (UINTN index = 0; index < length; ++index) {
        if (left_bytes[index] != right_bytes[index]) {
            return left_bytes[index] < right_bytes[index] ? -1 : 1;
        }
    }
    return 0;
}

UINTN strlen(const char *text) {
    UINTN length = 0;
    while (text[length]) ++length;
    return length;
}

int strcmp(const char *left, const char *right) {
    while (*left && *left == *right) {
        ++left;
        ++right;
    }
    return (uint8_t)*left - (uint8_t)*right;
}

int strncmp(const char *left, const char *right, UINTN length) {
    while (length && *left && *left == *right) {
        ++left;
        ++right;
        --length;
    }
    return length ? (uint8_t)*left - (uint8_t)*right : 0;
}

int atoi(const char *text) {
    int sign = 1;
    int value = 0;
    while (*text == ' ' || *text == '\t') ++text;
    if (*text == '-') {
        sign = -1;
        ++text;
    } else if (*text == '+') {
        ++text;
    }
    while (*text >= '0' && *text <= '9') {
        value = value * 10 + (*text++ - '0');
    }
    return value * sign;
}

UINTN flux_string_length(const char *text) {
    UINTN length = 0;
    while (text[length]) ++length;
    return length;
}

int flux_string_equal(const char *left, const char *right) {
    UINTN index = 0;
    while (left[index] && right[index]) {
        if (left[index] != right[index]) return 0;
        ++index;
    }
    return left[index] == right[index];
}

int flux_string_starts_with(const char *text, const char *prefix) {
    UINTN index = 0;
    while (prefix[index]) {
        if (text[index] != prefix[index]) return 0;
        ++index;
    }
    return 1;
}

void flux_copy_string(char *destination, const char *source, UINTN capacity) {
    UINTN index = 0;
    if (!capacity) return;
    while (source[index] && index + 1 < capacity) {
        destination[index] = source[index];
        ++index;
    }
    destination[index] = 0;
}

void flux_ascii_to_utf16(CHAR16 *destination, const char *source, UINTN capacity) {
    UINTN index = 0;
    if (!capacity) return;
    while (source[index] && index + 1 < capacity) {
        destination[index] = (CHAR16)(uint8_t)source[index];
        ++index;
    }
    destination[index] = 0;
}
