#include "mible_crypto.h"

#include <stdbool.h>
#include <string.h>

static const uint8_t MESH_LOGIN_SALT[] = "miot-mesh-login-salt";
static const uint8_t MESH_LOGIN_INFO[] = "miot-mesh-login-info";
static const uint8_t SETUP_INFO[] = "mible-setup-info";
static const uint8_t SETUP_AAD[] = "devID";
static const uint8_t MESH_LOGIN_NONCE[12] = {
    0x10, 0x11, 0x12, 0x13, 0x14, 0x15,
    0x16, 0x17, 0x18, 0x19, 0x1a, 0x1b,
};

static bool s_crypto_ready;

esp_err_t mible_crypto_init(void) {
    if (s_crypto_ready) return ESP_OK;
    psa_status_t status = psa_crypto_init();
    if (status != PSA_SUCCESS) return ESP_FAIL;
    s_crypto_ready = true;
    return ESP_OK;
}

esp_err_t mible_derive_session_keys(const uint8_t shared_secret[32],
                                    const uint8_t ltmk[MIBLE_LTMK_SIZE],
                                    uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE]) {
    if (!shared_secret || !ltmk || !session_keys) return ESP_ERR_INVALID_ARG;
    if (mible_crypto_init() != ESP_OK) return ESP_FAIL;

    uint8_t key_material[32 + MIBLE_LTMK_SIZE];
    memcpy(key_material, shared_secret, 32);
    memcpy(key_material + 32, ltmk, MIBLE_LTMK_SIZE);

    psa_key_derivation_operation_t operation = PSA_KEY_DERIVATION_OPERATION_INIT;
    psa_status_t status = psa_key_derivation_setup(
        &operation, PSA_ALG_HKDF(PSA_ALG_SHA_256));
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_input_bytes(
            &operation, PSA_KEY_DERIVATION_INPUT_SALT,
            MESH_LOGIN_SALT, sizeof(MESH_LOGIN_SALT) - 1);
    }
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_input_bytes(
            &operation, PSA_KEY_DERIVATION_INPUT_SECRET,
            key_material, sizeof(key_material));
    }
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_input_bytes(
            &operation, PSA_KEY_DERIVATION_INPUT_INFO,
            MESH_LOGIN_INFO, sizeof(MESH_LOGIN_INFO) - 1);
    }
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_output_bytes(
            &operation, session_keys, MIBLE_SESSION_KEYS_SIZE);
    }
    (void)psa_key_derivation_abort(&operation);
    memset(key_material, 0, sizeof(key_material));
    return status == PSA_SUCCESS ? ESP_OK : ESP_FAIL;
}

esp_err_t mible_key_exchange_begin(MibleKeyExchange *exchange) {
    if (!exchange) return ESP_ERR_INVALID_ARG;
    if (mible_crypto_init() != ESP_OK) return ESP_FAIL;
    memset(exchange, 0, sizeof(*exchange));

    psa_key_attributes_t attributes = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&attributes, PSA_KEY_TYPE_ECC_KEY_PAIR(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&attributes, 256);
    psa_set_key_usage_flags(&attributes, PSA_KEY_USAGE_DERIVE);
    psa_set_key_algorithm(&attributes, PSA_ALG_ECDH);
    psa_status_t status = psa_generate_key(&attributes, &exchange->private_key);
    psa_reset_key_attributes(&attributes);
    if (status != PSA_SUCCESS) return ESP_FAIL;

    uint8_t encoded_public_key[65];
    size_t encoded_length = 0;
    status = psa_export_public_key(exchange->private_key, encoded_public_key,
                                   sizeof(encoded_public_key), &encoded_length);
    if (status != PSA_SUCCESS || encoded_length != sizeof(encoded_public_key) ||
        encoded_public_key[0] != 0x04) {
        (void)psa_destroy_key(exchange->private_key);
        memset(exchange, 0, sizeof(*exchange));
        return ESP_FAIL;
    }
    memcpy(exchange->public_key, encoded_public_key + 1, MIBLE_P256_PUBLIC_KEY_SIZE);
    memset(encoded_public_key, 0, sizeof(encoded_public_key));
    exchange->active = true;
    return ESP_OK;
}

esp_err_t mible_key_exchange_finish(MibleKeyExchange *exchange,
                                    const uint8_t peer_public_key[MIBLE_P256_PUBLIC_KEY_SIZE],
                                    const uint8_t ltmk[MIBLE_LTMK_SIZE],
                                    uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE]) {
    if (!exchange || !exchange->active || !peer_public_key || !ltmk || !session_keys) {
        return ESP_ERR_INVALID_ARG;
    }

    uint8_t encoded_peer_key[65] = {0x04};
    memcpy(encoded_peer_key + 1, peer_public_key, MIBLE_P256_PUBLIC_KEY_SIZE);
    uint8_t shared_secret[32];
    size_t shared_length = 0;
    psa_status_t status = psa_raw_key_agreement(
        PSA_ALG_ECDH, exchange->private_key,
        encoded_peer_key, sizeof(encoded_peer_key),
        shared_secret, sizeof(shared_secret), &shared_length);
    (void)psa_destroy_key(exchange->private_key);
    exchange->active = false;
    memset(&exchange->private_key, 0, sizeof(exchange->private_key));
    memset(encoded_peer_key, 0, sizeof(encoded_peer_key));
    if (status != PSA_SUCCESS || shared_length != sizeof(shared_secret)) {
        memset(shared_secret, 0, sizeof(shared_secret));
        return ESP_FAIL;
    }

    esp_err_t result = mible_derive_session_keys(shared_secret, ltmk, session_keys);
    memset(shared_secret, 0, sizeof(shared_secret));
    return result;
}

esp_err_t mible_key_exchange_setup_finish(
    MibleKeyExchange *exchange,
    const uint8_t peer_public_key[MIBLE_P256_PUBLIC_KEY_SIZE],
    uint8_t setup_keys[MIBLE_SETUP_KEYS_SIZE]) {
    if (!exchange || !exchange->active || !peer_public_key || !setup_keys) {
        return ESP_ERR_INVALID_ARG;
    }

    uint8_t encoded_peer_key[65] = {0x04};
    memcpy(encoded_peer_key + 1, peer_public_key, MIBLE_P256_PUBLIC_KEY_SIZE);
    uint8_t shared_secret[32];
    size_t shared_length = 0;
    psa_status_t status = psa_raw_key_agreement(
        PSA_ALG_ECDH, exchange->private_key,
        encoded_peer_key, sizeof(encoded_peer_key),
        shared_secret, sizeof(shared_secret), &shared_length);
    (void)psa_destroy_key(exchange->private_key);
    exchange->active = false;
    memset(&exchange->private_key, 0, sizeof(exchange->private_key));
    memset(encoded_peer_key, 0, sizeof(encoded_peer_key));
    if (status != PSA_SUCCESS || shared_length != sizeof(shared_secret)) {
        memset(shared_secret, 0, sizeof(shared_secret));
        return ESP_FAIL;
    }

    psa_key_derivation_operation_t operation = PSA_KEY_DERIVATION_OPERATION_INIT;
    status = psa_key_derivation_setup(&operation, PSA_ALG_HKDF(PSA_ALG_SHA_256));
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_input_bytes(
            &operation, PSA_KEY_DERIVATION_INPUT_SECRET,
            shared_secret, sizeof(shared_secret));
    }
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_input_bytes(
            &operation, PSA_KEY_DERIVATION_INPUT_INFO,
            SETUP_INFO, sizeof(SETUP_INFO) - 1);
    }
    if (status == PSA_SUCCESS) {
        status = psa_key_derivation_output_bytes(
            &operation, setup_keys, MIBLE_SETUP_KEYS_SIZE);
    }
    (void)psa_key_derivation_abort(&operation);
    memset(shared_secret, 0, sizeof(shared_secret));
    return status == PSA_SUCCESS ? ESP_OK : ESP_FAIL;
}

void mible_key_exchange_abort(MibleKeyExchange *exchange) {
    if (!exchange) return;
    if (exchange->active) (void)psa_destroy_key(exchange->private_key);
    memset(exchange, 0, sizeof(*exchange));
}

uint32_t mible_crc32(const uint8_t *data, size_t length) {
    uint32_t crc = 0xffffffffU;
    for (size_t i = 0; i < length; ++i) {
        crc ^= data[i];
        for (unsigned bit = 0; bit < 8; ++bit) {
            crc = (crc >> 1) ^ ((crc & 1U) ? 0xedb88320U : 0U);
        }
    }
    return crc ^ 0xffffffffU;
}

esp_err_t mible_mesh_auth_blob(const uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE],
                               const uint8_t device_public_key[MIBLE_P256_PUBLIC_KEY_SIZE],
                               uint8_t auth_blob[MIBLE_MESH_AUTH_BLOB_SIZE]) {
    if (!session_keys || !device_public_key || !auth_blob) return ESP_ERR_INVALID_ARG;
    if (mible_crypto_init() != ESP_OK) return ESP_FAIL;

    uint32_t crc = mible_crc32(device_public_key, MIBLE_P256_PUBLIC_KEY_SIZE);
    uint8_t plaintext[4] = {
        (uint8_t)crc, (uint8_t)(crc >> 8), (uint8_t)(crc >> 16), (uint8_t)(crc >> 24),
    };
    psa_algorithm_t algorithm = PSA_ALG_AEAD_WITH_SHORTENED_TAG(PSA_ALG_CCM, 4);
    psa_key_attributes_t attributes = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&attributes, PSA_KEY_TYPE_AES);
    psa_set_key_bits(&attributes, 128);
    psa_set_key_usage_flags(&attributes, PSA_KEY_USAGE_ENCRYPT);
    psa_set_key_algorithm(&attributes, algorithm);
    psa_key_id_t key = 0;
    psa_status_t status = psa_import_key(&attributes, session_keys + 16, 16, &key);
    psa_reset_key_attributes(&attributes);
    if (status != PSA_SUCCESS) return ESP_FAIL;

    size_t output_length = 0;
    status = psa_aead_encrypt(key, algorithm,
                              MESH_LOGIN_NONCE, sizeof(MESH_LOGIN_NONCE),
                              NULL, 0, plaintext, sizeof(plaintext),
                              auth_blob, MIBLE_MESH_AUTH_BLOB_SIZE, &output_length);
    (void)psa_destroy_key(key);
    memset(plaintext, 0, sizeof(plaintext));
    if (status != PSA_SUCCESS || output_length != MIBLE_MESH_AUTH_BLOB_SIZE) {
        memset(auth_blob, 0, MIBLE_MESH_AUTH_BLOB_SIZE);
        return ESP_FAIL;
    }
    return ESP_OK;
}

esp_err_t mible_setup_encrypt_did(const uint8_t setup_keys[MIBLE_SETUP_KEYS_SIZE],
                                  const uint8_t *did, size_t did_length,
                                  uint8_t *encrypted, size_t encrypted_size,
                                  size_t *encrypted_length) {
    if (!setup_keys || !did || did_length == 0 || !encrypted || !encrypted_length ||
        encrypted_size < did_length + MIBLE_SETUP_TAG_SIZE) return ESP_ERR_INVALID_ARG;
    if (mible_crypto_init() != ESP_OK) return ESP_FAIL;

    psa_algorithm_t algorithm = PSA_ALG_AEAD_WITH_SHORTENED_TAG(
        PSA_ALG_CCM, MIBLE_SETUP_TAG_SIZE);
    psa_key_attributes_t attributes = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&attributes, PSA_KEY_TYPE_AES);
    psa_set_key_bits(&attributes, 128);
    psa_set_key_usage_flags(&attributes, PSA_KEY_USAGE_ENCRYPT);
    psa_set_key_algorithm(&attributes, algorithm);
    psa_key_id_t key = 0;
    psa_status_t status = psa_import_key(
        &attributes, setup_keys + MIBLE_SETUP_AES_KEY_OFFSET, 16, &key);
    psa_reset_key_attributes(&attributes);
    if (status != PSA_SUCCESS) return ESP_FAIL;

    size_t output_length = 0;
    status = psa_aead_encrypt(
        key, algorithm, MESH_LOGIN_NONCE, sizeof(MESH_LOGIN_NONCE),
        SETUP_AAD, sizeof(SETUP_AAD) - 1, did, did_length,
        encrypted, encrypted_size, &output_length);
    (void)psa_destroy_key(key);
    if (status != PSA_SUCCESS || output_length != did_length + MIBLE_SETUP_TAG_SIZE) {
        memset(encrypted, 0, encrypted_size);
        *encrypted_length = 0;
        return ESP_FAIL;
    }
    *encrypted_length = output_length;
    return ESP_OK;
}

esp_err_t mible_crypto_self_test(void) {
    static const uint8_t expected_session[MIBLE_SESSION_KEYS_SIZE] = {
        0xe7,0xf8,0x4d,0xeb,0x02,0x39,0x98,0x53,0x82,0x49,0x22,0xac,0xea,0x8c,0x57,0x69,
        0xb9,0xae,0x64,0xb6,0xd3,0x71,0x5d,0x0e,0x76,0xfc,0xed,0x1b,0xf6,0xaf,0x88,0x72,
        0x1f,0x35,0x79,0xaa,0xfb,0x7c,0xf3,0xd8,0xcf,0xca,0x42,0x62,0xa3,0xd2,0xb9,0x30,
        0x35,0xa1,0x37,0x7d,0xfb,0xde,0xf6,0xad,0x53,0xde,0xe7,0xfa,0xf0,0x58,0xec,0x56,
    };
    static const uint8_t expected_auth[MIBLE_MESH_AUTH_BLOB_SIZE] = {
        0x40,0x22,0x43,0x85,0xfa,0x19,0x37,0x2b,
    };
    uint8_t shared_secret[32];
    uint8_t ltmk[MIBLE_LTMK_SIZE];
    uint8_t public_key[MIBLE_P256_PUBLIC_KEY_SIZE];
    for (size_t i = 0; i < sizeof(shared_secret); ++i) shared_secret[i] = (uint8_t)i;
    for (size_t i = 0; i < sizeof(ltmk); ++i) ltmk[i] = (uint8_t)(i + 32);
    for (size_t i = 0; i < sizeof(public_key); ++i) public_key[i] = (uint8_t)i;

    uint8_t session_keys[MIBLE_SESSION_KEYS_SIZE];
    uint8_t auth_blob[MIBLE_MESH_AUTH_BLOB_SIZE];
    esp_err_t result = mible_derive_session_keys(shared_secret, ltmk, session_keys);
    if (result == ESP_OK && memcmp(session_keys, expected_session, sizeof(session_keys)) != 0) {
        result = ESP_FAIL;
    }
    if (result == ESP_OK) result = mible_mesh_auth_blob(session_keys, public_key, auth_blob);
    if (result == ESP_OK && memcmp(auth_blob, expected_auth, sizeof(auth_blob)) != 0) {
        result = ESP_FAIL;
    }
    if (result == ESP_OK && mible_crc32(public_key, sizeof(public_key)) != 0x100ece8cU) {
        result = ESP_FAIL;
    }

    MibleKeyExchange app_exchange = {0};
    MibleKeyExchange device_exchange = {0};
    uint8_t app_public_key[MIBLE_P256_PUBLIC_KEY_SIZE];
    uint8_t device_public_key[MIBLE_P256_PUBLIC_KEY_SIZE];
    uint8_t app_session[MIBLE_SESSION_KEYS_SIZE];
    uint8_t device_session[MIBLE_SESSION_KEYS_SIZE];
    uint8_t app_setup[MIBLE_SETUP_KEYS_SIZE];
    uint8_t device_setup[MIBLE_SETUP_KEYS_SIZE];
    if (result == ESP_OK) result = mible_key_exchange_begin(&app_exchange);
    if (result == ESP_OK) result = mible_key_exchange_begin(&device_exchange);
    if (result == ESP_OK) {
        memcpy(app_public_key, app_exchange.public_key, sizeof(app_public_key));
        memcpy(device_public_key, device_exchange.public_key, sizeof(device_public_key));
        result = mible_key_exchange_finish(&app_exchange, device_public_key, ltmk, app_session);
    }
    if (result == ESP_OK) {
        result = mible_key_exchange_finish(&device_exchange, app_public_key, ltmk, device_session);
    }
    if (result == ESP_OK && memcmp(app_session, device_session, sizeof(app_session)) != 0) {
        result = ESP_FAIL;
    }
    mible_key_exchange_abort(&app_exchange);
    mible_key_exchange_abort(&device_exchange);

    memset(&app_exchange, 0, sizeof(app_exchange));
    memset(&device_exchange, 0, sizeof(device_exchange));
    if (result == ESP_OK) result = mible_key_exchange_begin(&app_exchange);
    if (result == ESP_OK) result = mible_key_exchange_begin(&device_exchange);
    if (result == ESP_OK) {
        memcpy(app_public_key, app_exchange.public_key, sizeof(app_public_key));
        memcpy(device_public_key, device_exchange.public_key, sizeof(device_public_key));
        result = mible_key_exchange_setup_finish(
            &app_exchange, device_public_key, app_setup);
    }
    if (result == ESP_OK) {
        result = mible_key_exchange_setup_finish(
            &device_exchange, app_public_key, device_setup);
    }
    if (result == ESP_OK && memcmp(app_setup, device_setup, sizeof(app_setup)) != 0) {
        result = ESP_FAIL;
    }
    if (result == ESP_OK) {
        static const uint8_t did[] = {0x00, 'b', 'l', 't', '.', '3', '.', 't', 'e', 's', 't'};
        uint8_t encrypted[sizeof(did) + MIBLE_SETUP_TAG_SIZE];
        size_t encrypted_length = 0;
        result = mible_setup_encrypt_did(app_setup, did, sizeof(did), encrypted,
                                         sizeof(encrypted), &encrypted_length);
        if (result == ESP_OK && encrypted_length != sizeof(encrypted)) result = ESP_FAIL;
        memset(encrypted, 0, sizeof(encrypted));
    }
    mible_key_exchange_abort(&app_exchange);
    mible_key_exchange_abort(&device_exchange);
    memset(session_keys, 0, sizeof(session_keys));
    memset(auth_blob, 0, sizeof(auth_blob));
    memset(app_session, 0, sizeof(app_session));
    memset(device_session, 0, sizeof(device_session));
    memset(app_setup, 0, sizeof(app_setup));
    memset(device_setup, 0, sizeof(device_setup));
    return result;
}
