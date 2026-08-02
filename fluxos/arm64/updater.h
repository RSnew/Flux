#ifndef FLUXOS_ARM64_UPDATER_H
#define FLUXOS_ARM64_UPDATER_H

#include <stdint.h>

#define FLUX_UPDATE_VERSION_CAPACITY 32
#define FLUX_UPDATE_URL_CAPACITY 256
#define FLUX_UPDATE_SHA256_HEX_CAPACITY 65
#define FLUX_UPDATE_SIGNATURE_HEX_CAPACITY 129

typedef struct {
    char version[FLUX_UPDATE_VERSION_CAPACITY];
    char image_url[FLUX_UPDATE_URL_CAPACITY];
    char sha256[FLUX_UPDATE_SHA256_HEX_CAPACITY];
    char signature[FLUX_UPDATE_SIGNATURE_HEX_CAPACITY];
    uint64_t size;
    uint64_t signed_length;
} FluxUpdateManifest;

typedef enum {
    FLUX_UPDATE_PARSE_OK = 0,
    FLUX_UPDATE_PARSE_BAD_MAGIC,
    FLUX_UPDATE_PARSE_BAD_FIELD,
    FLUX_UPDATE_PARSE_MISSING_FIELD,
    FLUX_UPDATE_PARSE_OVERFLOW,
} FluxUpdateParseResult;

FluxUpdateParseResult flux_update_parse_manifest(
    const char *text,
    uint64_t length,
    FluxUpdateManifest *manifest
);

int flux_update_version_compare(const char *left, const char *right);
void flux_update_sha256(const uint8_t *data, uint64_t length, uint8_t digest[32]);
void flux_update_sha256_hex(const uint8_t digest[32], char output[65]);
int flux_update_sha256_matches(
    const uint8_t *data,
    uint64_t length,
    const char *expected_hex
);
int flux_update_verify_manifest_signature(
    const char *text,
    const FluxUpdateManifest *manifest,
    const uint8_t public_key[64]
);

#endif
