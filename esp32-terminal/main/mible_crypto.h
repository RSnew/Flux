#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "psa/crypto.h"

#define MIBLE_P256_PUBLIC_KEY_SIZE 64
#define MIBLE_LTMK_SIZE 32
#define MIBLE_SESSION_KEYS_SIZE 64
#define MIBLE_MESH_AUTH_BLOB_SIZE 8
#define MIBLE_SETUP_KEYS_SIZE 64
#define MIBLE_SETUP_TOKEN_SIZE 12
#define MIBLE_SETUP_BIND_KEY_SIZE 16
#define MIBLE_SETUP_AES_KEY_OFFSET 28
#define MIBLE_SETUP_TAG_SIZE 4

typedef struct {
    psa_key_id_t private_key;
    uint8_t public_key[MIBLE_P256_PUBLIC_KEY_SIZE];
    bool active;
} MibleKeyExchange;

esp_err_t mible_crypto_init(void);
esp_err_t mible_crypto_self_test(void);

esp_err_t mible_key_exchange_begin(MibleKeyExchange *exchange);
esp_err_t mible_key_exchange_finish(MibleKeyExchange *exchange,
                                    const uint8_t peer_public_key[MIBLE_P256_PUBLIC_KEY_SIZE],
                                    const uint8_t ltmk[MIBLE_LTMK_SIZE],
                                    uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE]);
esp_err_t mible_key_exchange_setup_finish(
    MibleKeyExchange *exchange,
    const uint8_t peer_public_key[MIBLE_P256_PUBLIC_KEY_SIZE],
    uint8_t setup_keys[MIBLE_SETUP_KEYS_SIZE]);
void mible_key_exchange_abort(MibleKeyExchange *exchange);

esp_err_t mible_derive_session_keys(const uint8_t shared_secret[32],
                                    const uint8_t ltmk[MIBLE_LTMK_SIZE],
                                    uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE]);
uint32_t mible_crc32(const uint8_t *data, size_t length);
esp_err_t mible_mesh_auth_blob(const uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE],
                               const uint8_t device_public_key[MIBLE_P256_PUBLIC_KEY_SIZE],
                               uint8_t auth_blob[MIBLE_MESH_AUTH_BLOB_SIZE]);
esp_err_t mible_setup_encrypt_did(const uint8_t setup_keys[MIBLE_SETUP_KEYS_SIZE],
                                  const uint8_t *did, size_t did_length,
                                  uint8_t *encrypted, size_t encrypted_size,
                                  size_t *encrypted_length);
