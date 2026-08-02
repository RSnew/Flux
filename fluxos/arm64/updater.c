#include "updater.h"
#include "p256-m.h"

typedef struct {
    uint32_t state[8];
    uint64_t bit_length;
    uint8_t block[64];
    uint32_t used;
} FluxSha256;

static const uint32_t sha256_constants[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
    0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
    0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
    0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
    0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
    0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

static uint32_t rotate_right(uint32_t value, uint32_t count) {
    return (value >> count) | (value << (32 - count));
}

static void sha256_transform(FluxSha256 *context) {
    uint32_t words[64];
    for (uint32_t index = 0; index < 16; ++index) {
        uint32_t offset = index * 4;
        words[index] = ((uint32_t)context->block[offset] << 24) |
            ((uint32_t)context->block[offset + 1] << 16) |
            ((uint32_t)context->block[offset + 2] << 8) |
            context->block[offset + 3];
    }
    for (uint32_t index = 16; index < 64; ++index) {
        uint32_t s0 = rotate_right(words[index - 15], 7) ^
            rotate_right(words[index - 15], 18) ^ (words[index - 15] >> 3);
        uint32_t s1 = rotate_right(words[index - 2], 17) ^
            rotate_right(words[index - 2], 19) ^ (words[index - 2] >> 10);
        words[index] = words[index - 16] + s0 + words[index - 7] + s1;
    }

    uint32_t a = context->state[0];
    uint32_t b = context->state[1];
    uint32_t c = context->state[2];
    uint32_t d = context->state[3];
    uint32_t e = context->state[4];
    uint32_t f = context->state[5];
    uint32_t g = context->state[6];
    uint32_t h = context->state[7];
    for (uint32_t index = 0; index < 64; ++index) {
        uint32_t upper = rotate_right(e, 6) ^ rotate_right(e, 11) ^ rotate_right(e, 25);
        uint32_t choice = (e & f) ^ ((~e) & g);
        uint32_t first = h + upper + choice + sha256_constants[index] + words[index];
        uint32_t lower = rotate_right(a, 2) ^ rotate_right(a, 13) ^ rotate_right(a, 22);
        uint32_t majority = (a & b) ^ (a & c) ^ (b & c);
        uint32_t second = lower + majority;
        h = g;
        g = f;
        f = e;
        e = d + first;
        d = c;
        c = b;
        b = a;
        a = first + second;
    }
    context->state[0] += a;
    context->state[1] += b;
    context->state[2] += c;
    context->state[3] += d;
    context->state[4] += e;
    context->state[5] += f;
    context->state[6] += g;
    context->state[7] += h;
}

static void sha256_init(FluxSha256 *context) {
    static const uint32_t initial[8] = {
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    };
    for (uint32_t index = 0; index < 8; ++index) context->state[index] = initial[index];
    context->bit_length = 0;
    context->used = 0;
}

static void sha256_update(FluxSha256 *context, const uint8_t *data, uint64_t length) {
    for (uint64_t index = 0; index < length; ++index) {
        context->block[context->used++] = data[index];
        if (context->used == 64) {
            sha256_transform(context);
            context->bit_length += 512;
            context->used = 0;
        }
    }
}

static void sha256_finish(FluxSha256 *context, uint8_t digest[32]) {
    uint32_t index = context->used;
    context->block[index++] = 0x80;
    if (index > 56) {
        while (index < 64) context->block[index++] = 0;
        sha256_transform(context);
        index = 0;
    }
    while (index < 56) context->block[index++] = 0;
    context->bit_length += (uint64_t)context->used * 8;
    for (uint32_t byte = 0; byte < 8; ++byte) {
        context->block[63 - byte] = (uint8_t)(context->bit_length >> (byte * 8));
    }
    sha256_transform(context);
    for (uint32_t word = 0; word < 8; ++word) {
        digest[word * 4] = (uint8_t)(context->state[word] >> 24);
        digest[word * 4 + 1] = (uint8_t)(context->state[word] >> 16);
        digest[word * 4 + 2] = (uint8_t)(context->state[word] >> 8);
        digest[word * 4 + 3] = (uint8_t)context->state[word];
    }
}

void flux_update_sha256(const uint8_t *data, uint64_t length, uint8_t digest[32]) {
    FluxSha256 context;
    sha256_init(&context);
    sha256_update(&context, data, length);
    sha256_finish(&context, digest);
}

void flux_update_sha256_hex(const uint8_t digest[32], char output[65]) {
    static const char hex[] = "0123456789abcdef";
    for (uint32_t index = 0; index < 32; ++index) {
        output[index * 2] = hex[digest[index] >> 4];
        output[index * 2 + 1] = hex[digest[index] & 15];
    }
    output[64] = 0;
}

static uint8_t ascii_lower(uint8_t value) {
    return value >= 'A' && value <= 'F' ? (uint8_t)(value + ('a' - 'A')) : value;
}

int flux_update_sha256_matches(const uint8_t *data, uint64_t length, const char *expected_hex) {
    uint8_t digest[32];
    char actual[65];
    flux_update_sha256(data, length, digest);
    flux_update_sha256_hex(digest, actual);
    for (uint32_t index = 0; index < 64; ++index) {
        if (!expected_hex[index] || ascii_lower((uint8_t)expected_hex[index]) != (uint8_t)actual[index]) return 0;
    }
    return expected_hex[64] == 0;
}

static int text_equal_n(const char *left, uint64_t left_length, const char *right) {
    uint64_t index = 0;
    while (right[index]) {
        if (index >= left_length || left[index] != right[index]) return 0;
        ++index;
    }
    return index == left_length;
}

static FluxUpdateParseResult copy_field(
    char *destination,
    uint64_t capacity,
    const char *source,
    uint64_t length
) {
    if (length + 1 > capacity) return FLUX_UPDATE_PARSE_OVERFLOW;
    for (uint64_t index = 0; index < length; ++index) destination[index] = source[index];
    destination[length] = 0;
    return FLUX_UPDATE_PARSE_OK;
}

FluxUpdateParseResult flux_update_parse_manifest(
    const char *text,
    uint64_t length,
    FluxUpdateManifest *manifest
) {
    const char magic[] = "FLUXUP2\n";
    if (!text || !manifest || length < sizeof(magic) - 1) return FLUX_UPDATE_PARSE_BAD_MAGIC;
    for (uint32_t index = 0; index < sizeof(magic) - 1; ++index) {
        if (text[index] != magic[index]) return FLUX_UPDATE_PARSE_BAD_MAGIC;
    }
    manifest->version[0] = 0;
    manifest->image_url[0] = 0;
    manifest->sha256[0] = 0;
    manifest->signature[0] = 0;
    manifest->size = 0;
    manifest->signed_length = 0;
    uint8_t seen_fields = 0;

    uint64_t cursor = sizeof(magic) - 1;
    while (cursor < length) {
        uint64_t line_start = cursor;
        while (cursor < length && text[cursor] != '\n' && text[cursor] != '\r') ++cursor;
        uint64_t line_end = cursor;
        while (cursor < length && (text[cursor] == '\n' || text[cursor] == '\r')) ++cursor;
        if (line_end == line_start) continue;
        if (seen_fields & 16) return FLUX_UPDATE_PARSE_BAD_FIELD;
        uint64_t equals = line_start;
        while (equals < line_end && text[equals] != '=') ++equals;
        if (equals == line_end || equals + 1 == line_end) return FLUX_UPDATE_PARSE_BAD_FIELD;
        const char *key = text + line_start;
        uint64_t key_length = equals - line_start;
        const char *value = text + equals + 1;
        uint64_t value_length = line_end - equals - 1;
        FluxUpdateParseResult result;
        if (text_equal_n(key, key_length, "version")) {
            if (seen_fields & 1) return FLUX_UPDATE_PARSE_BAD_FIELD;
            seen_fields |= 1;
            result = copy_field(manifest->version, sizeof(manifest->version), value, value_length);
        } else if (text_equal_n(key, key_length, "image_url")) {
            if (seen_fields & 2) return FLUX_UPDATE_PARSE_BAD_FIELD;
            seen_fields |= 2;
            result = copy_field(manifest->image_url, sizeof(manifest->image_url), value, value_length);
        } else if (text_equal_n(key, key_length, "sha256")) {
            if (seen_fields & 4) return FLUX_UPDATE_PARSE_BAD_FIELD;
            seen_fields |= 4;
            if (value_length != 64) return FLUX_UPDATE_PARSE_BAD_FIELD;
            result = copy_field(manifest->sha256, sizeof(manifest->sha256), value, value_length);
        } else if (text_equal_n(key, key_length, "size")) {
            if (seen_fields & 8) return FLUX_UPDATE_PARSE_BAD_FIELD;
            seen_fields |= 8;
            result = FLUX_UPDATE_PARSE_OK;
            uint64_t size = 0;
            for (uint64_t index = 0; index < value_length; ++index) {
                if (value[index] < '0' || value[index] > '9') return FLUX_UPDATE_PARSE_BAD_FIELD;
                uint64_t next = size * 10 + (uint64_t)(value[index] - '0');
                if (next < size) return FLUX_UPDATE_PARSE_OVERFLOW;
                size = next;
            }
            manifest->size = size;
        } else if (text_equal_n(key, key_length, "signature")) {
            if (seen_fields & 16) return FLUX_UPDATE_PARSE_BAD_FIELD;
            seen_fields |= 16;
            if (value_length != 128) return FLUX_UPDATE_PARSE_BAD_FIELD;
            for (uint64_t index = 0; index < value_length; ++index) {
                char digit = value[index];
                if (!((digit >= '0' && digit <= '9') ||
                      (digit >= 'a' && digit <= 'f') ||
                      (digit >= 'A' && digit <= 'F'))) {
                    return FLUX_UPDATE_PARSE_BAD_FIELD;
                }
            }
            manifest->signed_length = line_start;
            result = copy_field(
                manifest->signature,
                sizeof(manifest->signature),
                value,
                value_length
            );
        } else {
            return FLUX_UPDATE_PARSE_BAD_FIELD;
        }
        if (result != FLUX_UPDATE_PARSE_OK) return result;
    }
    if (!manifest->version[0] || !manifest->image_url[0] || !manifest->sha256[0] ||
        !manifest->signature[0] || !manifest->size || !manifest->signed_length) {
        return FLUX_UPDATE_PARSE_MISSING_FIELD;
    }
    return FLUX_UPDATE_PARSE_OK;
}

static int hex_value(char character) {
    if (character >= '0' && character <= '9') return character - '0';
    if (character >= 'a' && character <= 'f') return character - 'a' + 10;
    if (character >= 'A' && character <= 'F') return character - 'A' + 10;
    return -1;
}

int flux_update_verify_manifest_signature(
    const char *text,
    const FluxUpdateManifest *manifest,
    const uint8_t public_key[64]
) {
    if (!text || !manifest || !public_key || !manifest->signed_length) return 0;
    uint8_t signature[64];
    for (uint32_t index = 0; index < 64; ++index) {
        int upper = hex_value(manifest->signature[index * 2]);
        int lower = hex_value(manifest->signature[index * 2 + 1]);
        if (upper < 0 || lower < 0) return 0;
        signature[index] = (uint8_t)((upper << 4) | lower);
    }
    uint8_t digest[32];
    flux_update_sha256((const uint8_t *)text, manifest->signed_length, digest);
    return p256_ecdsa_verify(signature, public_key, digest, sizeof(digest)) == P256_SUCCESS;
}

static uint64_t version_component(const char **cursor) {
    uint64_t value = 0;
    while (**cursor >= '0' && **cursor <= '9') {
        value = value * 10 + (uint64_t)(**cursor - '0');
        ++*cursor;
    }
    if (**cursor == '.') ++*cursor;
    return value;
}

int flux_update_version_compare(const char *left, const char *right) {
    for (uint32_t part = 0; part < 3; ++part) {
        uint64_t left_value = version_component(&left);
        uint64_t right_value = version_component(&right);
        if (left_value < right_value) return -1;
        if (left_value > right_value) return 1;
    }
    return 0;
}
