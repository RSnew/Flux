#include "ble_explorer.h"

#include <stdbool.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/semphr.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "mible_crypto.h"
#include "nvs.h"
#include "os/os_mbuf.h"

#define MAX_RESULTS 32
#define MAX_ADV_BYTES 62
#define BLE_READY BIT0
#define MAX_SERVICES 24
#define MAX_CHARACTERISTICS 64
#define XIAOMI_SERVICE_UUID 0xFE95
#define XIAOMI_DIFFUSER_02WH_PID 24876
#define XIAOMI_MJWSD06MMC_PID_ALT 21941
#define XIAOMI_MJWSD06MMC_PID 23530
#define DIFFUSER_AUTH_ECHO_SIZE 0x50
#define DIFFUSER_NVS_NAMESPACE "mible_diff"
#define DIFFUSER_WRITE_HISTORY_MAX 16
#define DIFFUSER_WRITE_PREFIX_MAX 32

typedef enum {
    DIFFUSER_AUTH_DISABLED = 0,
    DIFFUSER_AUTH_START_SENT,
    DIFFUSER_AUTH_CAPABILITY_RECEIVED,
    DIFFUSER_AUTH_ECHO_REQUEST_SENT,
    DIFFUSER_AUTH_ECHO_RECEIVED,
    DIFFUSER_AUTH_ECHO_RESPONSE_SENT,
    DIFFUSER_AUTH_PUBLIC_KEY_FLOW_SENT,
    DIFFUSER_AUTH_PUBLIC_KEY_FLOW_ACK,
    DIFFUSER_AUTH_APP_PUBLIC_KEY_SENT,
    DIFFUSER_AUTH_APP_PUBLIC_KEY_ACK,
    DIFFUSER_AUTH_DEVICE_PUBLIC_KEY_RECEIVED,
    DIFFUSER_AUTH_WAITING_LTMK,
    DIFFUSER_AUTH_AUTH_FLOW_SENT,
    DIFFUSER_AUTH_AUTH_FLOW_ACK,
    DIFFUSER_AUTH_AUTH_BLOB_SENT,
    DIFFUSER_AUTH_AUTH_BLOB_ACK,
    DIFFUSER_AUTH_COMPLETE,
    DIFFUSER_AUTH_FAILED,
} DiffuserAuthStage;

typedef enum {
    DIFFUSER_REGISTRATION_DISABLED = 0,
    DIFFUSER_REGISTRATION_REQUESTED,
    DIFFUSER_REGISTRATION_CAPABILITY_REQUESTED,
    DIFFUSER_REGISTRATION_PACKET_SIZE_READY,
    DIFFUSER_REGISTRATION_UNREGISTERED,
    DIFFUSER_REGISTRATION_REGISTERED_INFO,
    DIFFUSER_REGISTRATION_INFO_ACK_SENT,
    DIFFUSER_REGISTRATION_INFO_RECEIVED,
    DIFFUSER_REGISTRATION_PUBLIC_KEY_FLOW_SENT,
    DIFFUSER_REGISTRATION_PUBLIC_KEY_READY,
    DIFFUSER_REGISTRATION_APP_PUBLIC_KEY_SENT,
    DIFFUSER_REGISTRATION_DEVICE_KEY_FLOW,
    DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVING,
    DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVED,
    DIFFUSER_REGISTRATION_DID_FLOW_SENT,
    DIFFUSER_REGISTRATION_DID_READY,
    DIFFUSER_REGISTRATION_DID_SENT,
    DIFFUSER_REGISTRATION_DID_ACKED,
    DIFFUSER_REGISTRATION_CONFIRM_SENT,
    DIFFUSER_REGISTRATION_COMPLETE,
    DIFFUSER_REGISTRATION_FAILED,
    DIFFUSER_REGISTRATION_UNEXPECTED,
} DiffuserRegistrationState;

typedef struct {
    uint8_t address[6];
    uint8_t address_type;
    int8_t rssi;
    uint8_t event_type;
    bool connectable;
    char name[32];
    uint8_t adv[MAX_ADV_BYTES];
    uint8_t adv_length;
    bool xiaomi;
    uint16_t product_id;
    uint16_t frame_control;
    uint8_t mibeacon_version;
    bool registered;
    bool solicited;
    bool mesh;
    bool encrypted;
    bool request_timing;
    uint8_t auth_mode;
    bool capability_present;
    uint8_t capability;
} BleResult;

typedef struct {
    uint16_t start_handle;
    uint16_t end_handle;
    char uuid[40];
} ProbeService;

typedef struct {
    uint16_t service_index;
    uint16_t def_handle;
    uint16_t value_handle;
    uint8_t properties;
    char uuid[40];
    bool read_attempted;
    int read_status;
    uint8_t value[64];
    uint8_t value_length;
} ProbeCharacteristic;

typedef struct {
    uint16_t handle;
    uint16_t length;
    int status;
    uint8_t value[256];
} DiffuserWriteRecord;

static const char *TAG = "fluxos-ble";
static EventGroupHandle_t s_events;
static SemaphoreHandle_t s_scan_done;
static SemaphoreHandle_t s_scan_lock;
static SemaphoreHandle_t s_results_lock;
static SemaphoreHandle_t s_probe_lock;
static SemaphoreHandle_t s_probe_done;
static SemaphoreHandle_t s_sensor_lock;
static SemaphoreHandle_t s_sensor_read_done;
static SemaphoreHandle_t s_diffuser_lock;
static BleResult s_results[MAX_RESULTS];
static size_t s_result_count;
static bool s_scan_stop_on_solicited;
static uint8_t s_own_addr_type;
static ProbeService s_services[MAX_SERVICES];
static ProbeCharacteristic s_characteristics[MAX_CHARACTERISTICS];
static size_t s_service_count;
static size_t s_characteristic_count;
static size_t s_probe_service_index;
static size_t s_probe_read_index;
static uint16_t s_probe_conn_handle;
static uint8_t s_probe_target_address[6];
static int s_probe_status;
static bool s_probe_active;
static bool s_probe_hold;
static bool s_probe_sensor;
static bool s_probe_auth_probe;
static bool s_probe_register_probe;
static bool s_probe_mesh_register_probe;
static bool s_probe_register_local;
static uint16_t s_probe_mtu;
static volatile bool s_sensor_connected;
static uint16_t s_sensor_conn_handle;
static uint16_t s_sensor_data_handle;
static uint16_t s_sensor_battery_handle;
static uint8_t s_sensor_read_value[64];
static uint8_t s_sensor_read_length;
static int s_sensor_read_status;
static volatile bool s_diffuser_connected;
static uint16_t s_diffuser_conn_handle;
static uint16_t s_diffuser_b001_handle;
static uint16_t s_diffuser_b002_handle;
static uint16_t s_diffuser_b003_handle;
static uint16_t s_diffuser_b004_handle;
static uint16_t s_diffuser_device_info_handle;
static uint16_t s_diffuser_auth_prepare_handle;
static uint16_t s_diffuser_auth_main_handle;
/* Xiaomi Mesh products may expose auxiliary FE95 indications outside the
 * traditional 0x0010/0x0016 auth pair.  Keep their handles for passive
 * discovery; no writes are issued to these characteristics. */
static uint16_t s_diffuser_mesh_aux_handles[4];
static bool s_diffuser_notify_subscribed;
static bool s_diffuser_indicate_subscribed;
static bool s_diffuser_device_info_subscribed;
static bool s_diffuser_auth_prepare_subscribed;
static bool s_diffuser_auth_main_subscribed;
static bool s_diffuser_auth_probe_requested;
static bool s_diffuser_register_probe_requested;
static bool s_diffuser_mesh_register_probe_requested;
static bool s_diffuser_register_local_requested;
static volatile DiffuserRegistrationState s_diffuser_registration_state;
static bool s_diffuser_registration_modern;
static bool s_diffuser_registration_info_unregistered;
static bool s_diffuser_registration_large_flow;
static bool s_diffuser_registration_flow_fallback_sent;
static uint8_t s_diffuser_registration_info_query_attempts;
static int s_diffuser_auth_probe_write_status;
static DiffuserWriteRecord s_diffuser_write_history[DIFFUSER_WRITE_HISTORY_MAX];
static uint8_t s_diffuser_write_history_count;
static uint8_t s_diffuser_auth_response_count;
static uint16_t s_diffuser_auth_response_handles[12];
static uint8_t s_diffuser_auth_responses[12][256];
static uint8_t s_diffuser_auth_response_lengths[12];
static volatile DiffuserAuthStage s_diffuser_auth_stage;
static int s_diffuser_auth_step_status;
static uint32_t s_diffuser_auth_next_action_ms;
static uint8_t s_diffuser_auth_echo_payload[DIFFUSER_AUTH_ECHO_SIZE];
static uint8_t s_diffuser_auth_echo_payload_length;
static MibleKeyExchange s_diffuser_key_exchange;
static uint8_t s_diffuser_device_public_key[MIBLE_P256_PUBLIC_KEY_SIZE];
static bool s_diffuser_device_public_key_received;
static uint8_t s_diffuser_ltmk[MIBLE_LTMK_SIZE];
static bool s_diffuser_ltmk_present;
static uint8_t s_diffuser_session_keys[MIBLE_SESSION_KEYS_SIZE];
static bool s_diffuser_session_keys_ready;
static uint8_t s_diffuser_setup_keys[MIBLE_SETUP_KEYS_SIZE];
static uint8_t s_diffuser_registration_public_key[MIBLE_P256_PUBLIC_KEY_SIZE];
static uint8_t s_diffuser_registration_public_key_length;
static uint8_t s_diffuser_registration_public_key_frames;
static uint8_t s_diffuser_registration_did[32];
static uint8_t s_diffuser_registration_did_length;
static uint8_t s_diffuser_registration_encrypted_did[48];
static uint8_t s_diffuser_registration_encrypted_did_length;
static uint8_t s_diffuser_local_token[MIBLE_SETUP_TOKEN_SIZE];
static uint8_t s_diffuser_local_bind_key[MIBLE_SETUP_BIND_KEY_SIZE];
static bool s_diffuser_local_credentials_present;
static int s_diffuser_local_credentials_status;
static bool s_diffuser_local_credentials_store_attempted;
static int s_diffuser_subscription_status;
static uint8_t s_diffuser_b001_value[64];
static uint8_t s_diffuser_b001_length;
/* MiBLE f2 negotiation can arrive as a single notification with a 240-byte
 * payload.  Keep the complete ATT value for both the echo and state parser. */
static uint8_t s_diffuser_last_event[256];
static uint8_t s_diffuser_last_event_length;
static uint16_t s_diffuser_last_event_handle;
static bool s_diffuser_last_event_indication;
static uint32_t s_diffuser_event_count;
static int s_diffuser_last_disconnect_reason;
static uint32_t s_diffuser_connected_at_ms;
static uint32_t s_diffuser_last_session_ms;
static uint8_t s_diffuser_device_info_query_count;
static int s_diffuser_device_info_query_status;
static uint8_t s_diffuser_device_info_response_count;
static uint8_t s_diffuser_device_info_responses[4][64];
static uint8_t s_diffuser_device_info_response_lengths[4];
static size_t s_diffuser_subscription_index;
static uint16_t s_diffuser_cccd_handle;

static bool diffuser_is_event_handle(uint16_t handle) {
    if (handle == s_diffuser_b003_handle ||
        handle == s_diffuser_b004_handle ||
        handle == s_diffuser_device_info_handle ||
        handle == s_diffuser_auth_prepare_handle ||
        handle == s_diffuser_auth_main_handle) {
        return true;
    }
    for (size_t i = 0; i < sizeof(s_diffuser_mesh_aux_handles) /
                       sizeof(s_diffuser_mesh_aux_handles[0]); ++i) {
        if (s_diffuser_mesh_aux_handles[i] != 0 &&
            handle == s_diffuser_mesh_aux_handles[i]) {
            return true;
        }
    }
    return false;
}

static void probe_finish(int status) {
    if (!s_probe_active) return;
    s_probe_active = false;
    s_probe_status = status;
    xSemaphoreGive(s_probe_done);
}

static int characteristic_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                                const struct ble_gatt_chr *chr, void *arg);
static int service_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                         const struct ble_gatt_svc *service, void *arg);
static int read_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                      struct ble_gatt_attr *attr, void *arg);
static size_t diffuser_registration_frame_payload_size(void);

static int mtu_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                     uint16_t mtu, void *arg) {
    (void)arg;
    s_probe_mtu = error->status == 0 ? mtu : 23;
    int rc = ble_gattc_disc_all_svcs(conn_handle, service_event, NULL);
    if (rc != 0) probe_finish(rc);
    return 0;
}

static ProbeCharacteristic *find_characteristic(const char *uuid) {
    for (size_t i = 0; i < s_characteristic_count; ++i) {
        if (strcmp(s_characteristics[i].uuid, uuid) == 0) return &s_characteristics[i];
    }
    return NULL;
}

static uint16_t characteristic_end_handle(const ProbeCharacteristic *target) {
    uint16_t end_handle = target->value_handle + 4;
    if (target->service_index < s_service_count &&
        s_services[target->service_index].end_handle < end_handle) {
        end_handle = s_services[target->service_index].end_handle;
    }
    for (size_t i = 0; i < s_characteristic_count; ++i) {
        ProbeCharacteristic *chr = &s_characteristics[i];
        if (chr->service_index == target->service_index &&
            chr->def_handle > target->value_handle && chr->def_handle - 1 < end_handle) {
            end_handle = chr->def_handle - 1;
        }
    }
    return end_handle;
}

static const char *diffuser_auth_stage_name(DiffuserAuthStage stage) {
    switch (stage) {
        case DIFFUSER_AUTH_DISABLED: return "disabled";
        case DIFFUSER_AUTH_START_SENT: return "start_sent";
        case DIFFUSER_AUTH_CAPABILITY_RECEIVED: return "capability_received";
        case DIFFUSER_AUTH_ECHO_REQUEST_SENT: return "echo_request_sent";
        case DIFFUSER_AUTH_ECHO_RECEIVED: return "echo_received";
        case DIFFUSER_AUTH_ECHO_RESPONSE_SENT: return "echo_response_sent";
        case DIFFUSER_AUTH_PUBLIC_KEY_FLOW_SENT: return "public_key_flow_sent";
        case DIFFUSER_AUTH_PUBLIC_KEY_FLOW_ACK: return "public_key_flow_ack";
        case DIFFUSER_AUTH_APP_PUBLIC_KEY_SENT: return "app_public_key_sent";
        case DIFFUSER_AUTH_APP_PUBLIC_KEY_ACK: return "app_public_key_ack";
        case DIFFUSER_AUTH_DEVICE_PUBLIC_KEY_RECEIVED: return "device_public_key_received";
        case DIFFUSER_AUTH_WAITING_LTMK: return "waiting_ltmk";
        case DIFFUSER_AUTH_AUTH_FLOW_SENT: return "auth_flow_sent";
        case DIFFUSER_AUTH_AUTH_FLOW_ACK: return "auth_flow_ack";
        case DIFFUSER_AUTH_AUTH_BLOB_SENT: return "auth_blob_sent";
        case DIFFUSER_AUTH_AUTH_BLOB_ACK: return "auth_blob_ack";
        case DIFFUSER_AUTH_COMPLETE: return "complete";
        case DIFFUSER_AUTH_FAILED: return "failed";
        default: return "unknown";
    }
}

static const char *diffuser_registration_state_name(DiffuserRegistrationState state) {
    switch (state) {
        case DIFFUSER_REGISTRATION_DISABLED: return "disabled";
        case DIFFUSER_REGISTRATION_REQUESTED: return "requested";
        case DIFFUSER_REGISTRATION_CAPABILITY_REQUESTED: return "capability_requested";
        case DIFFUSER_REGISTRATION_PACKET_SIZE_READY: return "packet_size_ready";
        case DIFFUSER_REGISTRATION_UNREGISTERED: return "unregistered";
        case DIFFUSER_REGISTRATION_REGISTERED_INFO: return "registered_info";
        case DIFFUSER_REGISTRATION_INFO_ACK_SENT: return "info_ack_sent";
        case DIFFUSER_REGISTRATION_INFO_RECEIVED: return "info_received";
        case DIFFUSER_REGISTRATION_PUBLIC_KEY_FLOW_SENT: return "public_key_flow_sent";
        case DIFFUSER_REGISTRATION_PUBLIC_KEY_READY: return "public_key_ready";
        case DIFFUSER_REGISTRATION_APP_PUBLIC_KEY_SENT: return "app_public_key_sent";
        case DIFFUSER_REGISTRATION_DEVICE_KEY_FLOW: return "device_key_flow";
        case DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVING: return "device_public_key_receiving";
        case DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVED: return "device_public_key_received";
        case DIFFUSER_REGISTRATION_DID_FLOW_SENT: return "did_flow_sent";
        case DIFFUSER_REGISTRATION_DID_READY: return "did_ready";
        case DIFFUSER_REGISTRATION_DID_SENT: return "did_sent";
        case DIFFUSER_REGISTRATION_DID_ACKED: return "did_acked";
        case DIFFUSER_REGISTRATION_CONFIRM_SENT: return "confirm_sent";
        case DIFFUSER_REGISTRATION_COMPLETE: return "complete";
        case DIFFUSER_REGISTRATION_FAILED: return "failed";
        case DIFFUSER_REGISTRATION_UNEXPECTED: return "unexpected";
        default: return "unknown";
    }
}

static void diffuser_local_credentials_load(void) {
    s_diffuser_local_credentials_present = false;
    s_diffuser_local_credentials_status = ESP_ERR_NOT_FOUND;
    nvs_handle_t nvs = 0;
    esp_err_t err = nvs_open(DIFFUSER_NVS_NAMESPACE, NVS_READONLY, &nvs);
    if (err != ESP_OK) return;

    size_t token_length = sizeof(s_diffuser_local_token);
    size_t bind_key_length = sizeof(s_diffuser_local_bind_key);
    size_t did_length = sizeof(s_diffuser_registration_did);
    err = nvs_get_blob(nvs, "token", s_diffuser_local_token, &token_length);
    if (err == ESP_OK) {
        err = nvs_get_blob(nvs, "bind_key", s_diffuser_local_bind_key, &bind_key_length);
    }
    if (err == ESP_OK) {
        err = nvs_get_blob(nvs, "did", s_diffuser_registration_did, &did_length);
    }
    nvs_close(nvs);
    if (err == ESP_OK && token_length == sizeof(s_diffuser_local_token) &&
        bind_key_length == sizeof(s_diffuser_local_bind_key) && did_length > 0 &&
        did_length <= sizeof(s_diffuser_registration_did)) {
        s_diffuser_registration_did_length = did_length;
        s_diffuser_local_credentials_present = true;
        s_diffuser_local_credentials_status = ESP_OK;
    } else {
        memset(s_diffuser_local_token, 0, sizeof(s_diffuser_local_token));
        memset(s_diffuser_local_bind_key, 0, sizeof(s_diffuser_local_bind_key));
        memset(s_diffuser_registration_did, 0, sizeof(s_diffuser_registration_did));
        s_diffuser_registration_did_length = 0;
        s_diffuser_local_credentials_status = err;
    }
}

static esp_err_t diffuser_local_credentials_store(void) {
    nvs_handle_t nvs = 0;
    esp_err_t err = nvs_open(DIFFUSER_NVS_NAMESPACE, NVS_READWRITE, &nvs);
    if (err == ESP_OK) {
        err = nvs_set_blob(nvs, "token", s_diffuser_local_token,
                           sizeof(s_diffuser_local_token));
    }
    if (err == ESP_OK) {
        err = nvs_set_blob(nvs, "bind_key", s_diffuser_local_bind_key,
                           sizeof(s_diffuser_local_bind_key));
    }
    if (err == ESP_OK) {
        err = nvs_set_blob(nvs, "did", s_diffuser_registration_did,
                           s_diffuser_registration_did_length);
    }
    if (err == ESP_OK) err = nvs_commit(nvs);
    if (nvs) nvs_close(nvs);
    s_diffuser_local_credentials_status = err;
    s_diffuser_local_credentials_present = err == ESP_OK;
    return err;
}

static void diffuser_registration_prepare_did(void) {
    if (s_diffuser_registration_did_length > 0) return;
    s_diffuser_registration_did[0] = 0x00;
    int written = snprintf((char *)s_diffuser_registration_did + 1,
                           sizeof(s_diffuser_registration_did) - 1,
                           "blt.3.%02x%02x%02x%02x%02x%02xF",
                           s_probe_target_address[5], s_probe_target_address[4],
                           s_probe_target_address[3], s_probe_target_address[2],
                           s_probe_target_address[1], s_probe_target_address[0]);
    if (written > 0 && (size_t)written < sizeof(s_diffuser_registration_did) - 1) {
        s_diffuser_registration_did_length = (uint8_t)written + 1;
    }
}

static void retain_sensor_connection(void) {
    s_sensor_conn_handle = s_probe_conn_handle;
    s_sensor_data_handle = 0;
    s_sensor_battery_handle = 0;
    for (size_t i = 0; i < s_characteristic_count; ++i) {
        ProbeCharacteristic *chr = &s_characteristics[i];
        if (strcmp(chr->uuid, "ebe0ccc1-7a0a-4b0c-8a1a-6ff2997da3a6") == 0) {
            s_sensor_data_handle = chr->value_handle;
        } else if (strcmp(chr->uuid, "ebe0ccc4-7a0a-4b0c-8a1a-6ff2997da3a6") == 0) {
            s_sensor_battery_handle = chr->value_handle;
        }
    }
    s_sensor_connected = s_sensor_data_handle != 0 && s_sensor_battery_handle != 0;
    ESP_LOGI(TAG, "sensor connection retained: handle=%u data=%u battery=%u",
             s_sensor_conn_handle, s_sensor_data_handle, s_sensor_battery_handle);
}

static bool retain_diffuser_connection(void) {
    ProbeCharacteristic *b001 = find_characteristic("0xb001");
    ProbeCharacteristic *b002 = find_characteristic("0xb002");
    ProbeCharacteristic *b003 = find_characteristic("0xb003");
    ProbeCharacteristic *b004 = find_characteristic("0xb004");
    ProbeCharacteristic *device_info = find_characteristic("0x001c");
    ProbeCharacteristic *auth_prepare = find_characteristic("0x0010");
    ProbeCharacteristic *auth_main = find_characteristic("0x0016");
    if (!b001 || !b002 || !b003 || !b004 || !device_info ||
        ((s_probe_auth_probe || s_probe_register_probe || s_probe_mesh_register_probe ||
          s_probe_register_local) &&
         (!auth_prepare || !auth_main))) return false;

    s_diffuser_conn_handle = s_probe_conn_handle;
    s_diffuser_b001_handle = b001->value_handle;
    s_diffuser_b002_handle = b002->value_handle;
    s_diffuser_b003_handle = b003->value_handle;
    s_diffuser_b004_handle = b004->value_handle;
    s_diffuser_device_info_handle = device_info->value_handle;
    s_diffuser_auth_prepare_handle = auth_prepare ? auth_prepare->value_handle : 0;
    s_diffuser_auth_main_handle = auth_main ? auth_main->value_handle : 0;
    memset(s_diffuser_mesh_aux_handles, 0, sizeof(s_diffuser_mesh_aux_handles));
    static const char *const mesh_aux_uuids[] = {
        "0x0017", "0x0018", "0x001a", "0x001b"
    };
    for (size_t i = 0; i < sizeof(mesh_aux_uuids) / sizeof(mesh_aux_uuids[0]); ++i) {
        ProbeCharacteristic *aux = find_characteristic(mesh_aux_uuids[i]);
        if (aux) s_diffuser_mesh_aux_handles[i] = aux->value_handle;
    }
    s_diffuser_notify_subscribed = false;
    s_diffuser_indicate_subscribed = false;
    s_diffuser_device_info_subscribed = false;
    s_diffuser_auth_prepare_subscribed = false;
    s_diffuser_auth_main_subscribed = false;
    s_diffuser_auth_probe_requested = s_probe_auth_probe;
    s_diffuser_register_probe_requested = s_probe_register_probe;
    s_diffuser_mesh_register_probe_requested = s_probe_mesh_register_probe;
    s_diffuser_register_local_requested = s_probe_register_local;
    s_diffuser_registration_state = (s_probe_register_probe || s_probe_register_local)
        ? DIFFUSER_REGISTRATION_REQUESTED : DIFFUSER_REGISTRATION_DISABLED;
    s_diffuser_registration_modern = false;
    s_diffuser_registration_info_unregistered = false;
    s_diffuser_registration_large_flow = false;
    s_diffuser_registration_flow_fallback_sent = false;
    s_diffuser_registration_info_query_attempts = 0;
    s_diffuser_auth_probe_write_status = BLE_HS_ETIMEOUT;
    s_diffuser_write_history_count = 0;
    memset(s_diffuser_write_history, 0, sizeof(s_diffuser_write_history));
    s_diffuser_auth_response_count = 0;
    memset(s_diffuser_auth_response_lengths, 0, sizeof(s_diffuser_auth_response_lengths));
    s_diffuser_auth_stage = s_probe_auth_probe ? DIFFUSER_AUTH_START_SENT : DIFFUSER_AUTH_DISABLED;
    s_diffuser_auth_step_status = BLE_HS_ETIMEOUT;
    s_diffuser_auth_next_action_ms = 0;
    s_diffuser_auth_echo_payload_length = 0;
    mible_key_exchange_abort(&s_diffuser_key_exchange);
    memset(s_diffuser_device_public_key, 0, sizeof(s_diffuser_device_public_key));
    s_diffuser_device_public_key_received = false;
    memset(s_diffuser_session_keys, 0, sizeof(s_diffuser_session_keys));
    s_diffuser_session_keys_ready = false;
    memset(s_diffuser_setup_keys, 0, sizeof(s_diffuser_setup_keys));
    memset(s_diffuser_registration_public_key, 0,
           sizeof(s_diffuser_registration_public_key));
    s_diffuser_registration_public_key_length = 0;
    s_diffuser_registration_public_key_frames = 0;
    s_diffuser_registration_encrypted_did_length = 0;
    s_diffuser_local_credentials_store_attempted = false;
    s_diffuser_subscription_status = BLE_HS_ETIMEOUT;
    s_diffuser_event_count = 0;
    s_diffuser_device_info_query_count = 0;
    s_diffuser_device_info_query_status = BLE_HS_ETIMEOUT;
    s_diffuser_device_info_response_count = 0;
    memset(s_diffuser_device_info_response_lengths, 0, sizeof(s_diffuser_device_info_response_lengths));
    s_diffuser_last_event_length = 0;
    s_diffuser_connected_at_ms = (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
    s_diffuser_b001_length = b001->value_length;
    memcpy(s_diffuser_b001_value, b001->value, b001->value_length);
    s_diffuser_connected = true;
    ESP_LOGI(TAG, "diffuser connection retained: handle=%u b001=%u b002=%u b003=%u b004=%u",
             s_diffuser_conn_handle, s_diffuser_b001_handle, s_diffuser_b002_handle,
             s_diffuser_b003_handle, s_diffuser_b004_handle);
    return true;
}

static void diffuser_subscription_fail(int status) {
    uint16_t conn_handle = s_diffuser_conn_handle;
    s_diffuser_subscription_status = status;
    s_diffuser_connected = false;
    probe_finish(status);
    (void)ble_gap_terminate(conn_handle, BLE_ERR_REM_USER_CONN_TERM);
}

static void diffuser_next_subscription(void);
static void diffuser_record_write(uint16_t handle, const uint8_t *value,
                                  size_t length, int status);

static void diffuser_device_info_task(void *arg) {
    (void)arg;
    static const uint8_t commands[][1] = {{0x00}};
    static const uint8_t lengths[] = {1};
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(700));
        if (!s_diffuser_connected || s_diffuser_auth_probe_requested ||
            s_diffuser_register_probe_requested ||
            s_diffuser_mesh_register_probe_requested ||
            s_diffuser_register_local_requested ||
            !s_diffuser_device_info_subscribed ||
            s_diffuser_device_info_handle == 0 ||
            s_diffuser_device_info_query_count >= sizeof(lengths)) {
            continue;
        }
        uint8_t index = s_diffuser_device_info_query_count;
        int rc = ble_gattc_write_no_rsp_flat(s_diffuser_conn_handle,
                                              s_diffuser_device_info_handle,
                                              commands[index], lengths[index]);
        diffuser_record_write(s_diffuser_device_info_handle,
                              commands[index], lengths[index], rc);
        if (xSemaphoreTake(s_diffuser_lock, pdMS_TO_TICKS(100)) == pdTRUE) {
            s_diffuser_device_info_query_status = rc;
            if (rc == 0) ++s_diffuser_device_info_query_count;
            xSemaphoreGive(s_diffuser_lock);
        }
    }
}

static void diffuser_record_write(uint16_t handle, const uint8_t *value,
                                  size_t length, int status) {
    if (s_diffuser_write_history_count >= DIFFUSER_WRITE_HISTORY_MAX) return;
    DiffuserWriteRecord *record =
        &s_diffuser_write_history[s_diffuser_write_history_count++];
    record->handle = handle;
    record->length = length > sizeof(record->value) ? sizeof(record->value) : length;
    record->status = status;
    memcpy(record->value, value, record->length);
}

static int diffuser_auth_write(uint16_t handle, const uint8_t *value, size_t length) {
    int rc = ble_gattc_write_no_rsp_flat(s_diffuser_conn_handle, handle, value, length);
    diffuser_record_write(handle, value, length, rc);
    s_diffuser_auth_step_status = rc;
    if (rc != 0) s_diffuser_auth_stage = DIFFUSER_AUTH_FAILED;
    return rc;
}

static void diffuser_auth_task(void *arg) {
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(20));
        if (!s_diffuser_connected || !s_diffuser_auth_probe_requested) continue;

        DiffuserAuthStage stage = s_diffuser_auth_stage;
        if (stage == DIFFUSER_AUTH_CAPABILITY_RECEIVED) {
            const uint8_t echo_request[] = {0x00, 0x00, 0x05, 0x00, 0x06, DIFFUSER_AUTH_ECHO_SIZE};
            s_diffuser_auth_stage = DIFFUSER_AUTH_ECHO_REQUEST_SENT;
            diffuser_auth_write(s_diffuser_auth_main_handle, echo_request,
                                sizeof(echo_request));
        } else if (stage == DIFFUSER_AUTH_ECHO_RECEIVED) {
            uint8_t echo_response[4 + DIFFUSER_AUTH_ECHO_SIZE] = {0x00, 0x00, 0x05, 0x01};
            memcpy(echo_response + 4, s_diffuser_auth_echo_payload,
                   s_diffuser_auth_echo_payload_length);
            s_diffuser_auth_stage = DIFFUSER_AUTH_ECHO_RESPONSE_SENT;
            if (diffuser_auth_write(s_diffuser_auth_main_handle, echo_response,
                                    4 + s_diffuser_auth_echo_payload_length) == 0) {
                s_diffuser_auth_next_action_ms =
                    (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) + 200;
            }
        } else if (stage == DIFFUSER_AUTH_ECHO_RESPONSE_SENT) {
            uint32_t now = (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
            if ((int32_t)(now - s_diffuser_auth_next_action_ms) < 0) continue;
            const uint8_t login_start[] = {0x50, 0x00, 0x00, 0x00};
            const uint8_t public_key_flow[] = {0x00, 0x00, 0x00, 0x03, 0x01, 0x00};
            if (diffuser_auth_write(s_diffuser_auth_prepare_handle, login_start,
                                    sizeof(login_start)) != 0) continue;
            s_diffuser_auth_stage = DIFFUSER_AUTH_PUBLIC_KEY_FLOW_SENT;
            diffuser_auth_write(s_diffuser_auth_main_handle, public_key_flow,
                                sizeof(public_key_flow));
        } else if (stage == DIFFUSER_AUTH_PUBLIC_KEY_FLOW_ACK) {
            uint8_t public_key_packet[2 + MIBLE_P256_PUBLIC_KEY_SIZE] = {0x01, 0x00};
            if (mible_key_exchange_begin(&s_diffuser_key_exchange) != ESP_OK) {
                s_diffuser_auth_step_status = ESP_FAIL;
                s_diffuser_auth_stage = DIFFUSER_AUTH_FAILED;
                continue;
            }
            memcpy(public_key_packet + 2, s_diffuser_key_exchange.public_key,
                   MIBLE_P256_PUBLIC_KEY_SIZE);
            s_diffuser_auth_stage = DIFFUSER_AUTH_APP_PUBLIC_KEY_SENT;
            diffuser_auth_write(s_diffuser_auth_main_handle, public_key_packet,
                                sizeof(public_key_packet));
        } else if (stage == DIFFUSER_AUTH_DEVICE_PUBLIC_KEY_RECEIVED) {
            const uint8_t device_key_ack[] = {0x00, 0x00, 0x03, 0x00};
            if (diffuser_auth_write(s_diffuser_auth_main_handle, device_key_ack,
                                    sizeof(device_key_ack)) != 0) {
                continue;
            }
            if (!s_diffuser_ltmk_present) {
                s_diffuser_auth_stage = DIFFUSER_AUTH_WAITING_LTMK;
                continue;
            }
            if (mible_key_exchange_finish(&s_diffuser_key_exchange,
                                           s_diffuser_device_public_key,
                                           s_diffuser_ltmk,
                                           s_diffuser_session_keys) != ESP_OK) {
                s_diffuser_auth_step_status = ESP_FAIL;
                s_diffuser_auth_stage = DIFFUSER_AUTH_FAILED;
                continue;
            }
            s_diffuser_session_keys_ready = true;
            const uint8_t auth_flow[] = {0x00, 0x00, 0x00, 0x05, 0x01, 0x00};
            s_diffuser_auth_stage = DIFFUSER_AUTH_AUTH_FLOW_SENT;
            diffuser_auth_write(s_diffuser_auth_main_handle, auth_flow,
                                sizeof(auth_flow));
        } else if (stage == DIFFUSER_AUTH_AUTH_FLOW_ACK) {
            uint8_t auth_blob[MIBLE_MESH_AUTH_BLOB_SIZE];
            uint8_t auth_packet[2 + MIBLE_MESH_AUTH_BLOB_SIZE] = {0x01, 0x00};
            if (!s_diffuser_session_keys_ready ||
                mible_mesh_auth_blob(s_diffuser_session_keys,
                                     s_diffuser_device_public_key, auth_blob) != ESP_OK) {
                s_diffuser_auth_step_status = ESP_FAIL;
                s_diffuser_auth_stage = DIFFUSER_AUTH_FAILED;
                continue;
            }
            memcpy(auth_packet + 2, auth_blob, sizeof(auth_blob));
            memset(auth_blob, 0, sizeof(auth_blob));
            s_diffuser_auth_stage = DIFFUSER_AUTH_AUTH_BLOB_SENT;
            diffuser_auth_write(s_diffuser_auth_main_handle, auth_packet,
                                sizeof(auth_packet));
        }
    }
}

static int diffuser_registration_write(uint16_t handle, const uint8_t *value, size_t length) {
    int rc = ble_gattc_write_no_rsp_flat(s_diffuser_conn_handle, handle, value, length);
    diffuser_record_write(handle, value, length, rc);
    s_diffuser_auth_step_status = rc;
    if (rc != 0) s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
    return rc;
}

static size_t diffuser_registration_frame_payload_size(void) {
    if (s_diffuser_registration_large_flow) {
        size_t payload_size = s_probe_mtu > 5 ? s_probe_mtu - 5 : 18;
        return payload_size > MIBLE_P256_PUBLIC_KEY_SIZE
            ? MIBLE_P256_PUBLIC_KEY_SIZE : payload_size;
    }
    /* The classic MiBLE activation flow uses four fixed 18-byte packets. */
    return 18;
}

static bool diffuser_registration_write_frames(const uint8_t *value, size_t length) {
    size_t offset = 0;
    uint16_t sequence = 1;
    size_t frame_payload_size = diffuser_registration_frame_payload_size();
    while (offset < length) {
        size_t payload_length = length - offset;
        if (payload_length > frame_payload_size) payload_length = frame_payload_size;
        uint8_t packet[2 + MIBLE_P256_PUBLIC_KEY_SIZE];
        packet[0] = (uint8_t)sequence;
        packet[1] = (uint8_t)(sequence >> 8);
        memcpy(packet + 2, value + offset, payload_length);
        if (diffuser_registration_write(s_diffuser_auth_main_handle, packet,
                                        payload_length + 2) != 0) return false;
        offset += payload_length;
        ++sequence;
        vTaskDelay(pdMS_TO_TICKS(15));
    }
    return true;
}

static void diffuser_registration_task(void *arg) {
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(20));
        if (s_diffuser_register_local_requested &&
            s_diffuser_registration_state == DIFFUSER_REGISTRATION_COMPLETE &&
            !s_diffuser_local_credentials_store_attempted) {
            s_diffuser_local_credentials_store_attempted = true;
            if (diffuser_local_credentials_store() != ESP_OK) {
                s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
            }
            memset(s_diffuser_setup_keys, 0, sizeof(s_diffuser_setup_keys));
            memset(s_diffuser_registration_encrypted_did, 0,
                   sizeof(s_diffuser_registration_encrypted_did));
        }
        if (!s_diffuser_connected || !s_diffuser_register_local_requested) continue;

        DiffuserRegistrationState state = s_diffuser_registration_state;
        if (state == DIFFUSER_REGISTRATION_REQUESTED &&
            s_diffuser_registration_info_query_attempts > 0 &&
            !s_diffuser_registration_modern) {
            uint32_t now = (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
            if (s_diffuser_auth_next_action_ms != 0 &&
                (int32_t)(now - s_diffuser_auth_next_action_ms) >= 0 &&
                s_diffuser_registration_info_query_attempts < 2) {
                static const uint8_t register_start[] = {0xa2, 0x00, 0x00, 0x00};
                ++s_diffuser_registration_info_query_attempts;
                s_diffuser_auth_next_action_ms = now + 1000;
                diffuser_registration_write(s_diffuser_auth_prepare_handle,
                                             register_start, sizeof(register_start));
            }
        } else if (state == DIFFUSER_REGISTRATION_PUBLIC_KEY_FLOW_SENT &&
                   !s_diffuser_registration_flow_fallback_sent) {
            uint32_t now = (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
            if (s_diffuser_auth_next_action_ms != 0 &&
                (int32_t)(now - s_diffuser_auth_next_action_ms) >= 0) {
                /* Mesh devices also use 0x50 as the login-step-3 preamble.
                 * The normal activation path uses 0x15, but trying this
                 * bounded alternate before abandoning the session lets us
                 * distinguish a mesh preamble variant without sending any
                 * key, DID, or credential material. */
                static const uint8_t alternate_prepare[] = {
                    0x50, 0x00, 0x00, 0x00
                };
                uint8_t alternate_flow[] = {
                    0x00, 0x00, 0x00, 0x03,
                    s_diffuser_registration_modern ? 0x01 : 0x04, 0x00
                };
                s_diffuser_registration_flow_fallback_sent = true;
                s_diffuser_registration_large_flow = true;
                s_diffuser_auth_next_action_ms = 0;
                if (diffuser_registration_write(s_diffuser_auth_prepare_handle,
                                                alternate_prepare,
                                                sizeof(alternate_prepare)) == 0) {
                    vTaskDelay(pdMS_TO_TICKS(120));
                    diffuser_registration_write(s_diffuser_auth_main_handle,
                                                alternate_flow,
                                                sizeof(alternate_flow));
                }
            }
        } else if (state == DIFFUSER_REGISTRATION_PACKET_SIZE_READY) {
            uint32_t now = (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
            if ((int32_t)(now - s_diffuser_auth_next_action_ms) < 0) continue;
            static const uint8_t register_start[] = {0xa2, 0x00, 0x00, 0x00};
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_REQUESTED;
            diffuser_registration_write(s_diffuser_auth_prepare_handle,
                                         register_start, sizeof(register_start));
            s_diffuser_registration_info_query_attempts = 1;
            s_diffuser_auth_next_action_ms =
                (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) + 1000;
        } else if (state == DIFFUSER_REGISTRATION_UNREGISTERED) {
            static const uint8_t ready[] = {0x00, 0x00, 0x01, 0x01};
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_INFO_ACK_SENT;
            diffuser_registration_write(s_diffuser_auth_main_handle, ready, sizeof(ready));
        } else if (state == DIFFUSER_REGISTRATION_INFO_RECEIVED) {
            static const uint8_t ack[] = {0x00, 0x00, 0x01, 0x00};
            static const uint8_t set_key[] = {0x15, 0x00, 0x00, 0x00};
            uint8_t public_key_flow[] = {0x00, 0x00, 0x00, 0x03, 0x00, 0x00};
            if (s_diffuser_registration_modern) {
                uint32_t now = (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
                if ((int32_t)(now - s_diffuser_auth_next_action_ms) < 0) continue;
            }
            /* An unregistered modern-info response still uses the classic
             * registration acknowledgement before key exchange.  The
             * already-registered modern path uses the single-frame flow. */
            public_key_flow[4] = s_diffuser_registration_modern ? 0x01 : 0x04;
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_PUBLIC_KEY_FLOW_SENT;
            s_diffuser_registration_large_flow = s_diffuser_registration_modern;
            s_diffuser_registration_flow_fallback_sent = false;
            if (!s_diffuser_registration_modern &&
                diffuser_registration_write(s_diffuser_auth_main_handle,
                                             ack, sizeof(ack)) != 0) {
                continue;
            }
            vTaskDelay(pdMS_TO_TICKS(120));
            if (diffuser_registration_write(s_diffuser_auth_prepare_handle,
                                             set_key, sizeof(set_key)) != 0) continue;
            vTaskDelay(pdMS_TO_TICKS(120));
            diffuser_registration_write(s_diffuser_auth_main_handle,
                                         public_key_flow, sizeof(public_key_flow));
            s_diffuser_auth_next_action_ms =
                (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) + 1500;
        } else if (state == DIFFUSER_REGISTRATION_PUBLIC_KEY_READY) {
            if (mible_key_exchange_begin(&s_diffuser_key_exchange) != ESP_OK) {
                s_diffuser_auth_step_status = ESP_FAIL;
                s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
                continue;
            }
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_APP_PUBLIC_KEY_SENT;
            diffuser_registration_write_frames(s_diffuser_key_exchange.public_key,
                                                sizeof(s_diffuser_key_exchange.public_key));
        } else if (state == DIFFUSER_REGISTRATION_DEVICE_KEY_FLOW) {
            static const uint8_t ready[] = {0x00, 0x00, 0x01, 0x01};
            s_diffuser_registration_state =
                DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVING;
            diffuser_registration_write(s_diffuser_auth_main_handle, ready, sizeof(ready));
        } else if (state == DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVED) {
            static const uint8_t ack[] = {0x00, 0x00, 0x01, 0x00};
            static const uint8_t modern_prepare[] = {0x00, 0x00, 0x03, 0x00};
            uint8_t did_flow[] = {0x00, 0x00, 0x00, 0x00, 0x00, 0x00};
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_DID_FLOW_SENT;
            const uint8_t *flow_ack = s_diffuser_registration_modern
                ? modern_prepare : ack;
            size_t flow_ack_length = s_diffuser_registration_modern
                ? sizeof(modern_prepare) : sizeof(ack);
            if (diffuser_registration_write(s_diffuser_auth_main_handle,
                                            flow_ack, flow_ack_length) != 0) {
                continue;
            }
            if (mible_key_exchange_setup_finish(
                    &s_diffuser_key_exchange, s_diffuser_registration_public_key,
                    s_diffuser_setup_keys) != ESP_OK) {
                s_diffuser_auth_step_status = ESP_FAIL;
                s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
                continue;
            }
            diffuser_registration_prepare_did();
            size_t encrypted_length = 0;
            if (s_diffuser_registration_did_length == 0 ||
                mible_setup_encrypt_did(
                    s_diffuser_setup_keys, s_diffuser_registration_did,
                    s_diffuser_registration_did_length,
                    s_diffuser_registration_encrypted_did,
                    sizeof(s_diffuser_registration_encrypted_did),
                    &encrypted_length) != ESP_OK || encrypted_length > UINT8_MAX) {
                s_diffuser_auth_step_status = ESP_FAIL;
                s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
                continue;
            }
            s_diffuser_registration_encrypted_did_length = encrypted_length;
            did_flow[4] = (uint8_t)((encrypted_length +
                diffuser_registration_frame_payload_size() - 1) /
                diffuser_registration_frame_payload_size());
            memcpy(s_diffuser_local_token, s_diffuser_setup_keys,
                   sizeof(s_diffuser_local_token));
            memcpy(s_diffuser_local_bind_key,
                   s_diffuser_setup_keys + MIBLE_SETUP_TOKEN_SIZE,
                   sizeof(s_diffuser_local_bind_key));
            diffuser_registration_write(s_diffuser_auth_main_handle,
                                         did_flow, sizeof(did_flow));
        } else if (state == DIFFUSER_REGISTRATION_DID_READY) {
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_DID_SENT;
            diffuser_registration_write_frames(
                s_diffuser_registration_encrypted_did,
                s_diffuser_registration_encrypted_did_length);
        } else if (state == DIFFUSER_REGISTRATION_DID_ACKED) {
            static const uint8_t confirm[] = {0x13, 0x00, 0x00, 0x00};
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_CONFIRM_SENT;
            diffuser_registration_write(s_diffuser_auth_prepare_handle,
                                         confirm, sizeof(confirm));
        }
    }
}

static int diffuser_cccd_write_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                                     struct ble_gatt_attr *attr, void *arg) {
    (void)conn_handle;
    (void)attr;
    (void)arg;
    if (error->status != 0) {
        diffuser_subscription_fail(error->status);
        return 0;
    }
    if (s_diffuser_subscription_index == 0) {
        s_diffuser_notify_subscribed = true;
    } else if (s_diffuser_subscription_index == 1) {
        s_diffuser_indicate_subscribed = true;
    } else if (s_diffuser_subscription_index == 2) {
        s_diffuser_device_info_subscribed = true;
    } else if (s_diffuser_subscription_index == 3) {
        s_diffuser_auth_prepare_subscribed = true;
    } else {
        s_diffuser_auth_main_subscribed = true;
    }
    ++s_diffuser_subscription_index;
    /* Subscribe to the four auxiliary FE95 channels as well.  Some Xiaomi
     * Mesh firmware puts provisioning/status indications there instead of
     * on the traditional 0x0010/0x0016 pair. */
    size_t subscription_count = 9;
    if (s_diffuser_subscription_index >= subscription_count) {
        s_diffuser_subscription_status = 0;
        if (s_diffuser_auth_probe_requested) {
            static const uint8_t auth_start = 0xa4;
            s_diffuser_auth_probe_write_status = ble_gattc_write_no_rsp_flat(
                s_diffuser_conn_handle, s_diffuser_auth_prepare_handle, &auth_start, sizeof(auth_start));
            s_diffuser_auth_step_status = s_diffuser_auth_probe_write_status;
            if (s_diffuser_auth_probe_write_status != 0) {
                s_diffuser_auth_stage = DIFFUSER_AUTH_FAILED;
            }
        } else if (s_diffuser_mesh_register_probe_requested) {
            /* Xiaomi's public mesh_auth headers define MESH_REG_START as
             * 0x40.  Keep this bounded probe separate from the A2 standard
             * BLE registration query: it sends no certificate, key, OOB,
             * network data, or confirmation and never writes NVS. */
            static const uint8_t mesh_register_start[] = {0x40, 0x00, 0x00, 0x00};
            s_diffuser_auth_probe_write_status = diffuser_registration_write(
                s_diffuser_auth_prepare_handle, mesh_register_start,
                sizeof(mesh_register_start));
        } else if (s_diffuser_register_local_requested) {
            /* For a new diffuser, the un-negotiated A2 query exposes the
             * classic registration status.  Keep the f2 capability probe
             * separate; local registration must start at the standard A2
             * entry point so the device can enter 00000101/010001000000. */
            static const uint8_t register_start[] = {0xa2, 0x00, 0x00, 0x00};
            s_diffuser_auth_probe_write_status = ble_gattc_write_no_rsp_flat(
                s_diffuser_conn_handle, s_diffuser_auth_prepare_handle,
                register_start, sizeof(register_start));
            s_diffuser_auth_step_status = s_diffuser_auth_probe_write_status;
            s_diffuser_registration_info_query_attempts = 1;
            s_diffuser_auth_next_action_ms =
                (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) + 1000;
        } else if (s_diffuser_register_probe_requested) {
            static const uint8_t register_start[] = {0xa2, 0x00, 0x00, 0x00};
            s_diffuser_auth_probe_write_status = ble_gattc_write_no_rsp_flat(
                s_diffuser_conn_handle, s_diffuser_auth_prepare_handle,
                register_start, sizeof(register_start));
            s_diffuser_auth_step_status = s_diffuser_auth_probe_write_status;
        }
        probe_finish(0);
    } else {
        diffuser_next_subscription();
    }
    return 0;
}

static int diffuser_descriptor_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                                     uint16_t chr_val_handle, const struct ble_gatt_dsc *dsc,
                                     void *arg) {
    (void)chr_val_handle;
    (void)arg;
    if (error->status == 0 && dsc) {
        if (ble_uuid_cmp(&dsc->uuid.u, BLE_UUID16_DECLARE(BLE_GATT_DSC_CLT_CFG_UUID16)) == 0) {
            s_diffuser_cccd_handle = dsc->handle;
        }
        return 0;
    }
    if (error->status != BLE_HS_EDONE) {
        diffuser_subscription_fail(error->status);
        return 0;
    }
    if (s_diffuser_cccd_handle == 0) {
        diffuser_subscription_fail(BLE_HS_ENOENT);
        return 0;
    }

    uint8_t cccd[2] = {
        s_diffuser_subscription_index == 1 ? 0x02 : 0x01,
        0x00,
    };
    int rc = ble_gattc_write_flat(conn_handle, s_diffuser_cccd_handle, cccd, sizeof(cccd),
                                  diffuser_cccd_write_event, NULL);
    if (rc != 0) diffuser_subscription_fail(rc);
    return 0;
}

static void diffuser_next_subscription(void) {
    static const char *const uuids[] = {
        "0xb003", "0xb004", "0x001c", "0x0010", "0x0016",
        "0x0017", "0x0018", "0x001a", "0x001b"
    };
    const char *uuid = uuids[s_diffuser_subscription_index];
    ProbeCharacteristic *chr = find_characteristic(uuid);
    if (!chr) {
        diffuser_subscription_fail(BLE_HS_ENOENT);
        return;
    }
    s_diffuser_cccd_handle = 0;
    int rc = ble_gattc_disc_all_dscs(s_diffuser_conn_handle, chr->value_handle,
                                     characteristic_end_handle(chr), diffuser_descriptor_event, NULL);
    if (rc != 0) diffuser_subscription_fail(rc);
}

static void probe_next_read(void) {
    while (s_probe_read_index < s_characteristic_count) {
        ProbeCharacteristic *chr = &s_characteristics[s_probe_read_index];
        if (chr->properties & BLE_GATT_CHR_F_READ) {
            chr->read_attempted = true;
            int rc = ble_gattc_read(s_probe_conn_handle, chr->value_handle, read_event, NULL);
            if (rc == 0) return;
            chr->read_status = rc;
        }
        ++s_probe_read_index;
    }
    uint16_t conn_handle = s_probe_conn_handle;
    bool retain_sensor = s_probe_hold && s_probe_sensor;
    bool retain_diffuser = s_probe_hold && !s_probe_sensor;
    if (retain_sensor) {
        retain_sensor_connection();
        probe_finish(s_sensor_connected ? 0 : BLE_HS_ENOENT);
        if (!s_sensor_connected) (void)ble_gap_terminate(conn_handle, BLE_ERR_REM_USER_CONN_TERM);
        return;
    }
    if (retain_diffuser) {
        if (!retain_diffuser_connection()) {
            diffuser_subscription_fail(BLE_HS_ENOENT);
            return;
        }
        s_diffuser_subscription_index = 0;
        diffuser_next_subscription();
        return;
    }
    probe_finish(0);
    (void)ble_gap_terminate(conn_handle, BLE_ERR_REM_USER_CONN_TERM);
}

static void probe_next_service(void) {
    if (s_probe_service_index >= s_service_count) {
        s_probe_read_index = 0;
        probe_next_read();
        return;
    }
    ProbeService *service = &s_services[s_probe_service_index];
    int rc = ble_gattc_disc_all_chrs(s_probe_conn_handle, service->start_handle,
                                     service->end_handle, characteristic_event, NULL);
    if (rc != 0) probe_finish(rc);
}

static int read_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                      struct ble_gatt_attr *attr, void *arg) {
    (void)conn_handle;
    (void)arg;
    ProbeCharacteristic *chr = &s_characteristics[s_probe_read_index];
    chr->read_status = error->status;
    if (error->status == 0 && attr && attr->om) {
        uint16_t length = OS_MBUF_PKTLEN(attr->om);
        chr->value_length = length < sizeof(chr->value) ? length : sizeof(chr->value);
        if (os_mbuf_copydata(attr->om, 0, chr->value_length, chr->value) != 0) {
            chr->read_status = BLE_HS_EUNKNOWN;
            chr->value_length = 0;
        }
    }
    ++s_probe_read_index;
    probe_next_read();
    return 0;
}

static int service_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                         const struct ble_gatt_svc *service, void *arg) {
    (void)conn_handle;
    (void)arg;
    if (error->status == 0 && service) {
        if (s_service_count < MAX_SERVICES) {
            ProbeService *result = &s_services[s_service_count++];
            result->start_handle = service->start_handle;
            result->end_handle = service->end_handle;
            ble_uuid_to_str(&service->uuid.u, result->uuid);
        }
    } else if (error->status == BLE_HS_EDONE) {
        s_probe_service_index = 0;
        probe_next_service();
    } else {
        probe_finish(error->status);
    }
    return 0;
}

static int characteristic_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                                const struct ble_gatt_chr *chr, void *arg) {
    (void)conn_handle;
    (void)arg;
    if (error->status == 0 && chr) {
        if (s_characteristic_count < MAX_CHARACTERISTICS) {
            ProbeCharacteristic *result = &s_characteristics[s_characteristic_count++];
            result->service_index = (uint16_t)s_probe_service_index;
            result->def_handle = chr->def_handle;
            result->value_handle = chr->val_handle;
            result->properties = chr->properties;
            ble_uuid_to_str(&chr->uuid.u, result->uuid);
        }
    } else if (error->status == BLE_HS_EDONE) {
        ++s_probe_service_index;
        probe_next_service();
    } else {
        probe_finish(error->status);
    }
    return 0;
}

static void parse_advertisement(BleResult *result) {
    size_t offset = 0;
    while (offset < result->adv_length) {
        uint8_t length = result->adv[offset++];
        if (length == 0) break;
        if (offset + length > result->adv_length) break;

        uint8_t type = result->adv[offset];
        const uint8_t *data = &result->adv[offset + 1];
        size_t data_length = length - 1;
        if ((type == 0x08 || type == 0x09) && data_length > 0) {
            size_t copy = data_length < sizeof(result->name) - 1 ? data_length : sizeof(result->name) - 1;
            memcpy(result->name, data, copy);
            result->name[copy] = '\0';
        } else if (type == 0x16 && data_length >= 2) {
            uint16_t uuid = (uint16_t)data[0] | ((uint16_t)data[1] << 8);
            if (uuid == XIAOMI_SERVICE_UUID) {
                result->xiaomi = true;
                if (data_length >= 6) {
                    result->frame_control = (uint16_t)data[2] | ((uint16_t)data[3] << 8);
                    result->mibeacon_version = (uint8_t)(result->frame_control >> 12);
                    result->product_id = (uint16_t)data[4] | ((uint16_t)data[5] << 8);
                    result->registered = (result->frame_control & (1U << 8)) != 0;
                    result->solicited = (result->frame_control & (1U << 9)) != 0;
                    result->auth_mode = (uint8_t)((result->frame_control >> 10) & 0x03U);
                    result->mesh = (result->frame_control & (1U << 7)) != 0;
                    result->encrypted = (result->frame_control & (1U << 3)) != 0;
                    result->request_timing = (result->frame_control & 0x0001U) != 0;
                    size_t capability_offset = 7;
                    if (result->frame_control & (1U << 4)) capability_offset += 6;
                    if ((result->frame_control & (1U << 5)) && data_length > capability_offset) {
                        result->capability_present = true;
                        result->capability = data[capability_offset];
                    }
                }
            }
        }
        offset += length;
    }
}

static bool bytes_equal(const uint8_t *value, size_t length,
                        const uint8_t *expected, size_t expected_length) {
    return length == expected_length && memcmp(value, expected, expected_length) == 0;
}

static void diffuser_registration_handle_event(uint16_t handle, const uint8_t *value,
                                               size_t length) {
    if (!s_diffuser_register_probe_requested && !s_diffuser_register_local_requested) return;

    if (handle == s_diffuser_auth_prepare_handle) {
        static const uint8_t complete[] = {0x11, 0x00, 0x00, 0x00};
        static const uint8_t failed[] = {0x12, 0x00, 0x00, 0x00};
        if (bytes_equal(value, length, complete, sizeof(complete)) &&
            s_diffuser_registration_state == DIFFUSER_REGISTRATION_CONFIRM_SENT) {
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_COMPLETE;
        } else if (bytes_equal(value, length, failed, sizeof(failed))) {
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
        }
        return;
    }
    if (handle != s_diffuser_auth_main_handle) return;

    static const uint8_t unregistered[] = {0x00, 0x00, 0x00, 0x00, 0x01, 0x00};
    static const uint8_t registered_info[] = {0x00, 0x00, 0x00, 0x00, 0x02, 0x00};
    static const uint8_t capability[] = {0x00, 0x00, 0x04, 0x00, 0x06, 0xf2};
    static const uint8_t ready[] = {0x00, 0x00, 0x01, 0x01};
    static const uint8_t ack[] = {0x00, 0x00, 0x01, 0x00};
    DiffuserRegistrationState state = s_diffuser_registration_state;

    if (state == DIFFUSER_REGISTRATION_REQUESTED &&
        bytes_equal(value, length, capability, sizeof(capability))) {
        static const uint8_t packet_size_request[] = {
            0x00, 0x00, 0x05, 0x00, 0x06, 0xf2
        };
        s_diffuser_registration_state =
            DIFFUSER_REGISTRATION_CAPABILITY_REQUESTED;
        s_diffuser_registration_info_query_attempts = 0;
        diffuser_registration_write(s_diffuser_auth_main_handle,
                                     packet_size_request,
                                     sizeof(packet_size_request));
    } else if (state == DIFFUSER_REGISTRATION_CAPABILITY_REQUESTED &&
               length >= 5 && value[0] == 0x00 && value[1] == 0x00 &&
               value[2] == 0x04 && value[3] == 0x01) {
        uint8_t packet[4 + 240] = {0x00, 0x00, 0x05, 0x01};
        size_t payload_length = length - 4;
        if (payload_length > sizeof(packet) - 4) {
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
            return;
        }
        memcpy(packet + 4, value + 4, payload_length);
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_PACKET_SIZE_READY;
        diffuser_registration_write(s_diffuser_auth_main_handle, packet,
                                     payload_length + 4);
        s_diffuser_auth_next_action_ms =
            (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) + 250;
    } else if (state == DIFFUSER_REGISTRATION_REQUESTED && length >= 4 &&
               value[0] == 0x00 && value[1] == 0x00 &&
               value[2] == 0x02 && value[3] == 0x00) {
        static const uint8_t device_info_ack[] = {0x00, 0x00, 0x03, 0x00};
        /* The first status byte after 00000200 distinguishes an already
         * provisioned device (01) from the new/unregistered variant (00).
         * The latter follows the classic 00000101/010001000000 registration
         * handshake even though it arrived through the modern info command. */
        s_diffuser_registration_info_unregistered = length >= 5 && value[4] == 0x00;
        s_diffuser_registration_modern = !s_diffuser_registration_info_unregistered;
        s_diffuser_registration_info_query_attempts = 0;
        if (s_diffuser_registration_info_unregistered) {
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_INFO_ACK_SENT;
            diffuser_registration_write(s_diffuser_auth_main_handle,
                                         ready, sizeof(ready));
        } else {
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_INFO_RECEIVED;
            diffuser_registration_write(s_diffuser_auth_main_handle,
                                         device_info_ack, sizeof(device_info_ack));
        }
        s_diffuser_auth_next_action_ms =
            (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) + 50;
    } else if (state == DIFFUSER_REGISTRATION_REQUESTED &&
        bytes_equal(value, length, unregistered, sizeof(unregistered))) {
        s_diffuser_registration_info_query_attempts = 0;
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_UNREGISTERED;
    } else if (state == DIFFUSER_REGISTRATION_REQUESTED &&
               bytes_equal(value, length, registered_info, sizeof(registered_info))) {
        s_diffuser_registration_info_query_attempts = 0;
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_REGISTERED_INFO;
    } else if (state == DIFFUSER_REGISTRATION_REQUESTED) {
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_UNEXPECTED;
    } else if (state == DIFFUSER_REGISTRATION_INFO_ACK_SENT && length >= 2 &&
               value[0] == 0x01 && value[1] == 0x00) {
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_INFO_RECEIVED;
    } else if (state == DIFFUSER_REGISTRATION_PUBLIC_KEY_FLOW_SENT) {
        static const uint8_t public_key_flow_legacy[] = {
            0x00, 0x00, 0x00, 0x03, 0x04, 0x00
        };
        static const uint8_t public_key_flow_modern[] = {
            0x00, 0x00, 0x00, 0x03, 0x01, 0x00
        };
        if (bytes_equal(value, length, public_key_flow_legacy,
                        sizeof(public_key_flow_legacy))) {
            /* The device echoes the selected flow before accepting the
             * ready-to-receive marker. */
            s_diffuser_registration_large_flow = false;
            s_diffuser_auth_next_action_ms = 0;
            diffuser_registration_write(s_diffuser_auth_main_handle,
                                         ready, sizeof(ready));
        } else if (bytes_equal(value, length, public_key_flow_modern,
                               sizeof(public_key_flow_modern))) {
            s_diffuser_registration_large_flow = true;
            s_diffuser_auth_next_action_ms = 0;
            diffuser_registration_write(s_diffuser_auth_main_handle,
                                         ready, sizeof(ready));
        } else if (bytes_equal(value, length, ready, sizeof(ready))) {
            s_diffuser_auth_next_action_ms = 0;
            s_diffuser_registration_state = DIFFUSER_REGISTRATION_PUBLIC_KEY_READY;
        }
    } else if (state == DIFFUSER_REGISTRATION_APP_PUBLIC_KEY_SENT && length == 6 &&
               value[0] == 0x00 && value[1] == 0x00 && value[2] == 0x00 &&
               value[3] == 0x03 && value[4] >= 1) {
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_DEVICE_KEY_FLOW;
    } else if (state == DIFFUSER_REGISTRATION_APP_PUBLIC_KEY_SENT &&
               length == 4 + MIBLE_P256_PUBLIC_KEY_SIZE &&
               value[0] == 0x00 && value[1] == 0x00 &&
               value[2] == 0x02 && value[3] == 0x03) {
        memcpy(s_diffuser_registration_public_key, value + 4,
               sizeof(s_diffuser_registration_public_key));
        s_diffuser_registration_public_key_length =
            sizeof(s_diffuser_registration_public_key);
        s_diffuser_registration_public_key_frames = 0x01;
        s_diffuser_registration_state =
            DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVED;
    } else if (state == DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVING && length > 2) {
        uint16_t sequence = (uint16_t)value[0] | ((uint16_t)value[1] << 8);
        size_t frame_payload_size = diffuser_registration_frame_payload_size();
        size_t expected_frames = (MIBLE_P256_PUBLIC_KEY_SIZE + frame_payload_size - 1) /
                                 frame_payload_size;
        if (sequence >= 1 && sequence <= expected_frames) {
            size_t offset = (sequence - 1) * frame_payload_size;
            size_t payload_length = length - 2;
            if (offset + payload_length <= sizeof(s_diffuser_registration_public_key)) {
                memcpy(s_diffuser_registration_public_key + offset, value + 2, payload_length);
                if (offset + payload_length > s_diffuser_registration_public_key_length) {
                    s_diffuser_registration_public_key_length = offset + payload_length;
                }
                s_diffuser_registration_public_key_frames |= (uint8_t)(1U << (sequence - 1));
                uint8_t expected_mask = (uint8_t)((1U << expected_frames) - 1U);
                if (s_diffuser_registration_public_key_frames == expected_mask &&
                    s_diffuser_registration_public_key_length ==
                        sizeof(s_diffuser_registration_public_key)) {
                    s_diffuser_registration_state =
                        DIFFUSER_REGISTRATION_DEVICE_PUBLIC_KEY_RECEIVED;
                }
            } else {
                s_diffuser_registration_state = DIFFUSER_REGISTRATION_FAILED;
            }
        }
    } else if (state == DIFFUSER_REGISTRATION_DID_FLOW_SENT &&
               bytes_equal(value, length, ready, sizeof(ready))) {
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_DID_READY;
    } else if (state == DIFFUSER_REGISTRATION_DID_SENT &&
               bytes_equal(value, length, ack, sizeof(ack))) {
        s_diffuser_registration_state = DIFFUSER_REGISTRATION_DID_ACKED;
    }
}

static void diffuser_auth_handle_event(uint16_t handle, const uint8_t *value, size_t length) {
    if (!s_diffuser_auth_probe_requested) return;

    if (handle == s_diffuser_auth_prepare_handle) {
        static const uint8_t login_complete[] = {0x51, 0x00, 0x00, 0x00};
        if (bytes_equal(value, length, login_complete, sizeof(login_complete)) &&
            s_diffuser_auth_stage == DIFFUSER_AUTH_AUTH_BLOB_ACK) {
            s_diffuser_auth_stage = DIFFUSER_AUTH_COMPLETE;
        }
        return;
    }
    if (handle != s_diffuser_auth_main_handle) return;

    static const uint8_t capability[] = {0x00, 0x00, 0x04, 0x00, 0x06, 0xf2};
    static const uint8_t flow_ack_ready[] = {0x00, 0x00, 0x01, 0x01};
    static const uint8_t data_ack[] = {0x00, 0x00, 0x01, 0x00};
    DiffuserAuthStage stage = s_diffuser_auth_stage;
    if (bytes_equal(value, length, capability, sizeof(capability)) &&
        stage == DIFFUSER_AUTH_START_SENT) {
        s_diffuser_auth_stage = DIFFUSER_AUTH_CAPABILITY_RECEIVED;
    } else if (length >= 4 && length <= 4 + DIFFUSER_AUTH_ECHO_SIZE &&
               value[0] == 0x00 && value[1] == 0x00 &&
               value[2] == 0x04 && value[3] == 0x01 &&
               stage == DIFFUSER_AUTH_ECHO_REQUEST_SENT) {
        bool valid_echo = true;
        for (size_t i = 4; i < length; ++i) {
            if (value[i] != DIFFUSER_AUTH_ECHO_SIZE) {
                valid_echo = false;
                break;
            }
        }
        if (valid_echo) {
            s_diffuser_auth_echo_payload_length = length - 4;
            memcpy(s_diffuser_auth_echo_payload, value + 4,
                   s_diffuser_auth_echo_payload_length);
        }
        s_diffuser_auth_stage = valid_echo ? DIFFUSER_AUTH_ECHO_RECEIVED
                                           : DIFFUSER_AUTH_FAILED;
    } else if (bytes_equal(value, length, flow_ack_ready, sizeof(flow_ack_ready))) {
        if (stage == DIFFUSER_AUTH_PUBLIC_KEY_FLOW_SENT) {
            s_diffuser_auth_stage = DIFFUSER_AUTH_PUBLIC_KEY_FLOW_ACK;
        } else if (stage == DIFFUSER_AUTH_AUTH_FLOW_SENT) {
            s_diffuser_auth_stage = DIFFUSER_AUTH_AUTH_FLOW_ACK;
        }
    } else if (bytes_equal(value, length, data_ack, sizeof(data_ack))) {
        if (stage == DIFFUSER_AUTH_APP_PUBLIC_KEY_SENT) {
            s_diffuser_auth_stage = DIFFUSER_AUTH_APP_PUBLIC_KEY_ACK;
        } else if (stage == DIFFUSER_AUTH_AUTH_BLOB_SENT) {
            s_diffuser_auth_stage = DIFFUSER_AUTH_AUTH_BLOB_ACK;
        }
    } else if (length == 4 + MIBLE_P256_PUBLIC_KEY_SIZE &&
               value[0] == 0x00 && value[1] == 0x00 &&
               value[2] == 0x02 && value[3] == 0x03 &&
               (stage == DIFFUSER_AUTH_APP_PUBLIC_KEY_SENT ||
                stage == DIFFUSER_AUTH_APP_PUBLIC_KEY_ACK)) {
        memcpy(s_diffuser_device_public_key, value + 4, MIBLE_P256_PUBLIC_KEY_SIZE);
        s_diffuser_device_public_key_received = true;
        s_diffuser_auth_stage = DIFFUSER_AUTH_DEVICE_PUBLIC_KEY_RECEIVED;
    }
}

static int gap_event(struct ble_gap_event *event, void *arg) {
    (void)arg;
    if (event->type == BLE_GAP_EVENT_DISC) {
        const struct ble_gap_disc_desc *disc = &event->disc;
        if (xSemaphoreTake(s_results_lock, 0) != pdTRUE) return 0;
        bool stop_scan = false;

        size_t index = s_result_count;
        for (size_t i = 0; i < s_result_count; ++i) {
            if (memcmp(s_results[i].address, disc->addr.val, sizeof(disc->addr.val)) == 0) {
                index = i;
                break;
            }
        }
        if (index < MAX_RESULTS) {
            BleResult incoming = {0};
            memcpy(incoming.address, disc->addr.val, sizeof(incoming.address));
            incoming.rssi = disc->rssi;
            incoming.address_type = disc->addr.type;
            incoming.event_type = disc->event_type;
            incoming.connectable = disc->event_type == BLE_HCI_ADV_RPT_EVTYPE_ADV_IND;
            incoming.adv_length = disc->length_data < MAX_ADV_BYTES ? disc->length_data : MAX_ADV_BYTES;
            memcpy(incoming.adv, disc->data, incoming.adv_length);
            parse_advertisement(&incoming);

            BleResult *result = &s_results[index];
            if (index == s_result_count) {
                *result = incoming;
                ++s_result_count;
            } else {
                result->rssi = incoming.rssi;
                result->connectable = result->connectable || incoming.connectable;
                if (incoming.name[0]) strlcpy(result->name, incoming.name, sizeof(result->name));
                if (incoming.xiaomi) {
                    result->xiaomi = true;
                    result->product_id = incoming.product_id;
                    result->frame_control = incoming.frame_control;
                    result->mibeacon_version = incoming.mibeacon_version;
                    result->registered = incoming.registered;
                    result->solicited = result->solicited || incoming.solicited;
                    result->auth_mode = incoming.auth_mode;
                    result->mesh = incoming.mesh;
                    result->encrypted = incoming.encrypted;
                    result->request_timing = incoming.request_timing;
                    result->capability_present = incoming.capability_present;
                    result->capability = incoming.capability;
                    result->adv_length = incoming.adv_length;
                    memcpy(result->adv, incoming.adv, incoming.adv_length);
                } else if (!result->xiaomi && incoming.adv_length > result->adv_length) {
                    result->adv_length = incoming.adv_length;
                    memcpy(result->adv, incoming.adv, incoming.adv_length);
                }
            }
            if (strncmp(result->name, "xiaomi.", 7) == 0) result->xiaomi = true;
            stop_scan = s_scan_stop_on_solicited && result->solicited &&
                (result->product_id == XIAOMI_DIFFUSER_02WH_PID ||
                 strcmp(result->name, "xiaomi.diffuser.02wh") == 0);
        }
        xSemaphoreGive(s_results_lock);
        if (stop_scan) (void)ble_gap_disc_cancel();
    } else if (event->type == BLE_GAP_EVENT_DISC_COMPLETE) {
        xSemaphoreGive(s_scan_done);
    } else if (event->type == BLE_GAP_EVENT_CONNECT && s_probe_active) {
        if (event->connect.status != 0) {
            probe_finish(event->connect.status);
        } else {
            s_probe_conn_handle = event->connect.conn_handle;
            int rc = ble_gattc_exchange_mtu(s_probe_conn_handle, mtu_event, NULL);
            if (rc != 0) {
                s_probe_mtu = 23;
                rc = ble_gattc_disc_all_svcs(s_probe_conn_handle, service_event, NULL);
                if (rc != 0) probe_finish(rc);
            }
        }
    } else if (event->type == BLE_GAP_EVENT_DISCONNECT) {
        if (s_sensor_connected && event->disconnect.conn.conn_handle == s_sensor_conn_handle) {
            ESP_LOGW(TAG, "retained sensor disconnected: reason=%d", event->disconnect.reason);
            s_sensor_connected = false;
            s_sensor_conn_handle = 0;
        }
        if (s_diffuser_connected && event->disconnect.conn.conn_handle == s_diffuser_conn_handle) {
            ESP_LOGW(TAG, "retained diffuser disconnected: reason=%d", event->disconnect.reason);
            s_diffuser_last_disconnect_reason = event->disconnect.reason;
            s_diffuser_last_session_ms =
                (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS) - s_diffuser_connected_at_ms;
            s_diffuser_connected = false;
            s_diffuser_conn_handle = 0;
            s_diffuser_notify_subscribed = false;
            s_diffuser_indicate_subscribed = false;
            s_diffuser_device_info_subscribed = false;
            s_diffuser_auth_prepare_subscribed = false;
            s_diffuser_auth_main_subscribed = false;
            mible_key_exchange_abort(&s_diffuser_key_exchange);
            memset(s_diffuser_session_keys, 0, sizeof(s_diffuser_session_keys));
            s_diffuser_session_keys_ready = false;
        }
        if (s_probe_active) probe_finish(event->disconnect.reason);
    } else if (event->type == BLE_GAP_EVENT_NOTIFY_RX && s_diffuser_connected &&
               event->notify_rx.conn_handle == s_diffuser_conn_handle &&
               diffuser_is_event_handle(event->notify_rx.attr_handle)) {
        if (xSemaphoreTake(s_diffuser_lock, 0) == pdTRUE) {
            uint16_t length = OS_MBUF_PKTLEN(event->notify_rx.om);
            s_diffuser_last_event_length = length < sizeof(s_diffuser_last_event)
                ? length : sizeof(s_diffuser_last_event);
            if (os_mbuf_copydata(event->notify_rx.om, 0, s_diffuser_last_event_length,
                                 s_diffuser_last_event) == 0) {
                s_diffuser_last_event_handle = event->notify_rx.attr_handle;
                s_diffuser_last_event_indication = event->notify_rx.indication;
                ++s_diffuser_event_count;
                if (event->notify_rx.attr_handle == s_diffuser_device_info_handle &&
                    s_diffuser_device_info_response_count < 4) {
                    uint8_t index = s_diffuser_device_info_response_count++;
                    s_diffuser_device_info_response_lengths[index] = s_diffuser_last_event_length;
                    memcpy(s_diffuser_device_info_responses[index], s_diffuser_last_event,
                           s_diffuser_last_event_length);
                }
                if ((event->notify_rx.attr_handle == s_diffuser_auth_prepare_handle ||
                     event->notify_rx.attr_handle == s_diffuser_auth_main_handle) &&
                    s_diffuser_auth_response_count < 12) {
                    uint8_t index = s_diffuser_auth_response_count++;
                    s_diffuser_auth_response_handles[index] = event->notify_rx.attr_handle;
                    s_diffuser_auth_response_lengths[index] = s_diffuser_last_event_length;
                    memcpy(s_diffuser_auth_responses[index], s_diffuser_last_event,
                           s_diffuser_last_event_length);
                }
                diffuser_auth_handle_event(event->notify_rx.attr_handle,
                                           s_diffuser_last_event,
                                           s_diffuser_last_event_length);
                diffuser_registration_handle_event(event->notify_rx.attr_handle,
                                                   s_diffuser_last_event,
                                                   s_diffuser_last_event_length);
                ESP_LOGI(TAG, "diffuser %s: handle=%u length=%u count=%lu",
                         event->notify_rx.indication ? "indication" : "notification",
                         event->notify_rx.attr_handle, s_diffuser_last_event_length,
                         (unsigned long)s_diffuser_event_count);
            } else {
                s_diffuser_last_event_length = 0;
            }
            xSemaphoreGive(s_diffuser_lock);
        }
    }
    return 0;
}

static void on_reset(int reason) {
    ESP_LOGW(TAG, "NimBLE reset: %d", reason);
    xEventGroupClearBits(s_events, BLE_READY);
}

static void on_sync(void) {
    int rc = ble_hs_util_ensure_addr(0);
    if (rc == 0) rc = ble_hs_id_infer_auto(0, &s_own_addr_type);
    if (rc != 0) {
        ESP_LOGE(TAG, "cannot select BLE address: %d", rc);
        return;
    }
    xEventGroupSetBits(s_events, BLE_READY);
    ESP_LOGI(TAG, "BLE observer ready");
}

static void host_task(void *param) {
    (void)param;
    nimble_port_run();
    nimble_port_freertos_deinit();
}

esp_err_t ble_explorer_start(void) {
    esp_err_t crypto_err = mible_crypto_self_test();
    if (crypto_err != ESP_OK) {
        ESP_LOGE(TAG, "MiBLE crypto self-test failed: %s", esp_err_to_name(crypto_err));
        return crypto_err;
    }
    ESP_LOGI(TAG, "MiBLE crypto self-test passed");
    diffuser_local_credentials_load();
    s_events = xEventGroupCreate();
    s_scan_done = xSemaphoreCreateBinary();
    s_scan_lock = xSemaphoreCreateMutex();
    s_results_lock = xSemaphoreCreateMutex();
    s_probe_lock = xSemaphoreCreateMutex();
    s_probe_done = xSemaphoreCreateBinary();
    s_sensor_lock = xSemaphoreCreateMutex();
    s_sensor_read_done = xSemaphoreCreateBinary();
    s_diffuser_lock = xSemaphoreCreateMutex();
    if (!s_events || !s_scan_done || !s_scan_lock || !s_results_lock || !s_probe_lock || !s_probe_done ||
        !s_sensor_lock || !s_sensor_read_done || !s_diffuser_lock) {
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = nimble_port_init();
    if (err != ESP_OK) return err;
    ble_hs_cfg.reset_cb = on_reset;
    ble_hs_cfg.sync_cb = on_sync;
    nimble_port_freertos_init(host_task);
    if (xTaskCreate(diffuser_device_info_task, "ble-diffuser-info", 3072, NULL, 4, NULL) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    if (xTaskCreate(diffuser_auth_task, "ble-diffuser-auth", 4096, NULL, 4, NULL) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    if (xTaskCreate(diffuser_registration_task, "ble-diffuser-register", 4096,
                    NULL, 4, NULL) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

static bool append_json(char *output, size_t output_size, size_t *used, const char *format, ...) {
    if (*used >= output_size) return false;
    va_list args;
    va_start(args, format);
    int written = vsnprintf(output + *used, output_size - *used, format, args);
    va_end(args);
    if (written < 0 || (size_t)written >= output_size - *used) return false;
    *used += (size_t)written;
    return true;
}

static void append_escaped_name(char *output, size_t output_size, size_t *used, const char *name) {
    for (const unsigned char *p = (const unsigned char *)name; *p && *used + 2 < output_size; ++p) {
        unsigned char ch = *p;
        if (ch == '"' || ch == '\\') {
            output[(*used)++] = '\\';
            output[(*used)++] = (char)ch;
        } else if (ch >= 0x20 && ch < 0x7f) {
            output[(*used)++] = (char)ch;
        } else {
            output[(*used)++] = '?';
        }
    }
    output[*used] = '\0';
}

static const char *known_model(const BleResult *result) {
    if (result->product_id == XIAOMI_DIFFUSER_02WH_PID ||
        strcmp(result->name, "xiaomi.diffuser.02wh") == 0) return "xiaomi.diffuser.02wh";
    if (result->product_id == XIAOMI_MJWSD06MMC_PID_ALT ||
        result->product_id == XIAOMI_MJWSD06MMC_PID) return "MJWSD06MMC";
    return "";
}

esp_err_t ble_explorer_scan_json(char *output, size_t output_size, uint32_t duration_ms,
                                 bool stop_on_solicited) {
    if (!output || output_size < 128) return ESP_ERR_INVALID_ARG;
    if (duration_ms < 500) duration_ms = 500;
    if (duration_ms > 10000) duration_ms = 10000;
    if (xSemaphoreTake(s_scan_lock, 0) != pdTRUE) return ESP_ERR_INVALID_STATE;

    EventBits_t ready = xEventGroupWaitBits(s_events, BLE_READY, pdFALSE, pdTRUE, pdMS_TO_TICKS(3000));
    if (!(ready & BLE_READY)) {
        xSemaphoreGive(s_scan_lock);
        return ESP_ERR_TIMEOUT;
    }

    while (xSemaphoreTake(s_scan_done, 0) == pdTRUE) {}
    xSemaphoreTake(s_results_lock, portMAX_DELAY);
    memset(s_results, 0, sizeof(s_results));
    s_result_count = 0;
    s_scan_stop_on_solicited = stop_on_solicited;
    xSemaphoreGive(s_results_lock);

    struct ble_gap_disc_params params = {
        .itvl = 0,
        .window = 0,
        .filter_policy = 0,
        .limited = 0,
        .passive = 0,
        .filter_duplicates = 0,
    };
    int rc = ble_gap_disc(s_own_addr_type, (int32_t)duration_ms, &params, gap_event, NULL);
    if (rc != 0) {
        s_scan_stop_on_solicited = false;
        xSemaphoreGive(s_scan_lock);
        ESP_LOGW(TAG, "scan start failed: %d", rc);
        return ESP_FAIL;
    }
    if (xSemaphoreTake(s_scan_done, pdMS_TO_TICKS(duration_ms + 1500)) != pdTRUE) {
        (void)ble_gap_disc_cancel();
        s_scan_stop_on_solicited = false;
        xSemaphoreGive(s_scan_lock);
        return ESP_ERR_TIMEOUT;
    }

    xSemaphoreTake(s_results_lock, portMAX_DELAY);
    size_t used = 0;
    size_t xiaomi_count = 0;
    bool diffuser_found = false;
    bool diffuser_solicited = false;
    bool sensor_found = false;
    for (size_t i = 0; i < s_result_count; ++i) {
        if (s_results[i].xiaomi) ++xiaomi_count;
        if (s_results[i].product_id == XIAOMI_DIFFUSER_02WH_PID ||
            strcmp(s_results[i].name, "xiaomi.diffuser.02wh") == 0) {
            diffuser_found = true;
            diffuser_solicited = diffuser_solicited || s_results[i].solicited;
        }
        if (s_results[i].product_id == XIAOMI_MJWSD06MMC_PID_ALT ||
            s_results[i].product_id == XIAOMI_MJWSD06MMC_PID) sensor_found = true;
    }
    bool ok = append_json(output, output_size, &used,
        "{\"ok\":true,\"duration_ms\":%lu,\"stop_on_solicited\":%s,"
        "\"diffuser_solicited\":%s,\"count\":%u,\"xiaomi_count\":%u,"
        "\"diffuser_pid\":%u,\"diffuser_found\":%s,\"sensor_pids\":[%u,%u],\"sensor_found\":%s,\"devices\":[",
        (unsigned long)duration_ms, stop_on_solicited ? "true" : "false",
        diffuser_solicited ? "true" : "false", (unsigned)s_result_count,
        (unsigned)xiaomi_count,
        XIAOMI_DIFFUSER_02WH_PID, diffuser_found ? "true" : "false",
        XIAOMI_MJWSD06MMC_PID_ALT, XIAOMI_MJWSD06MMC_PID, sensor_found ? "true" : "false");

    for (size_t i = 0; ok && i < s_result_count; ++i) {
        BleResult *result = &s_results[i];
        ok = append_json(output, output_size, &used,
            "%s{\"address\":\"%02x:%02x:%02x:%02x:%02x:%02x\",\"rssi\":%d,\"name\":\"",
            i ? "," : "", result->address[5], result->address[4], result->address[3],
            result->address[2], result->address[1], result->address[0], result->rssi);
        if (!ok) break;
        append_escaped_name(output, output_size, &used, result->name);
        ok = append_json(output, output_size, &used,
            "\",\"model\":\"%s\",\"connectable\":%s,\"xiaomi\":%s,\"product_id\":%u,\"adv\":\"",
            known_model(result),
            result->connectable ? "true" : "false",
            result->xiaomi ? "true" : "false", result->product_id);
        for (size_t j = 0; ok && j < result->adv_length; ++j) {
            ok = append_json(output, output_size, &used, "%02x", result->adv[j]);
        }
        if (ok && result->xiaomi) {
            ok = append_json(output, output_size, &used,
                "\",\"mibeacon\":{\"frame_control\":%u,\"version\":%u,"
                "\"registered\":%s,\"solicited\":%s,\"auth_mode\":%u,"
                "\"mesh\":%s,\"encrypted\":%s,\"request_timing\":%s,"
                "\"capability\":%u,\"capability_present\":%s,\"bond_ability\":%u}}",
                result->frame_control, result->mibeacon_version,
                result->registered ? "true" : "false",
                result->solicited ? "true" : "false", result->auth_mode,
                result->mesh ? "true" : "false",
                result->encrypted ? "true" : "false",
                result->request_timing ? "true" : "false", result->capability,
                result->capability_present ? "true" : "false",
                result->capability_present ? (result->capability >> 3) & 0x03 : 0);
        } else if (ok) {
            ok = append_json(output, output_size, &used, "\"}");
        }
    }
    if (ok) ok = append_json(output, output_size, &used, "]}");
    xSemaphoreGive(s_results_lock);
    s_scan_stop_on_solicited = false;
    xSemaphoreGive(s_scan_lock);
    if (!ok) return ESP_ERR_NO_MEM;
    ESP_LOGI(TAG, "scan complete: %u devices, %u Xiaomi, target=%s",
        (unsigned)s_result_count, (unsigned)xiaomi_count, diffuser_found ? "yes" : "no");
    return ESP_OK;
}

esp_err_t ble_explorer_gatt_json(char *output, size_t output_size, const char *target_model,
                                 bool hold_connection, bool auth_probe, bool register_probe,
                                 bool mesh_register_probe, bool register_local) {
    if (!output || output_size < 256) return ESP_ERR_INVALID_ARG;
    bool want_sensor = target_model && strcmp(target_model, "sensor") == 0;
    if ((auth_probe || register_probe || mesh_register_probe || register_local) &&
        (want_sensor || !hold_connection)) {
        return ESP_ERR_INVALID_ARG;
    }
    unsigned operation_count = (auth_probe ? 1U : 0U) + (register_probe ? 1U : 0U) +
                               (mesh_register_probe ? 1U : 0U) +
                               (register_local ? 1U : 0U);
    if (operation_count > 1) return ESP_ERR_INVALID_ARG;
    if ((want_sensor && s_sensor_connected) || (!want_sensor && s_diffuser_connected)) {
        return ESP_ERR_INVALID_STATE;
    }
    if (xSemaphoreTake(s_probe_lock, 0) != pdTRUE) return ESP_ERR_INVALID_STATE;
    if (xSemaphoreTake(s_scan_lock, 0) != pdTRUE) {
        xSemaphoreGive(s_probe_lock);
        return ESP_ERR_INVALID_STATE;
    }
    while (xSemaphoreTake(s_probe_done, 0) == pdTRUE) {}

    ble_addr_t target = {0};
    bool found = false;
    bool target_solicited = false;
    bool target_registered = false;
    xSemaphoreTake(s_results_lock, portMAX_DELAY);
    for (size_t i = 0; i < s_result_count; ++i) {
        bool matches = want_sensor
            ? (s_results[i].product_id == XIAOMI_MJWSD06MMC_PID_ALT ||
               s_results[i].product_id == XIAOMI_MJWSD06MMC_PID ||
               strcmp(s_results[i].name, "MJWSD06MMC") == 0)
            : (s_results[i].product_id == XIAOMI_DIFFUSER_02WH_PID ||
               strcmp(s_results[i].name, "xiaomi.diffuser.02wh") == 0);
        if (matches) {
            target.type = s_results[i].address_type;
            memcpy(target.val, s_results[i].address, sizeof(target.val));
            target_solicited = s_results[i].solicited;
            target_registered = s_results[i].registered;
            found = true;
            break;
        }
    }
    xSemaphoreGive(s_results_lock);
    if (!found) {
        xSemaphoreGive(s_scan_lock);
        xSemaphoreGive(s_probe_lock);
        return ESP_ERR_NOT_FOUND;
    }
    /* Some MiBeacon products use APP/RSSI-confirmed pairing and never set
     * solicited=1.  An explicitly unregistered diffuser is still safe to
     * send through the local registration flow; keep the guard for devices
     * that advertise as already registered. */
    if (register_local && target_registered && !target_solicited) {
        xSemaphoreGive(s_scan_lock);
        xSemaphoreGive(s_probe_lock);
        return ESP_ERR_INVALID_RESPONSE;
    }
    memcpy(s_probe_target_address, target.val, sizeof(s_probe_target_address));

    memset(s_services, 0, sizeof(s_services));
    memset(s_characteristics, 0, sizeof(s_characteristics));
    s_service_count = 0;
    s_characteristic_count = 0;
    s_probe_service_index = 0;
    s_probe_mtu = 23;
    s_probe_status = BLE_HS_ETIMEOUT;
    s_probe_active = true;
    s_probe_sensor = want_sensor;
    s_probe_hold = hold_connection;
    s_probe_auth_probe = auth_probe;
    s_probe_register_probe = register_probe;
    s_probe_mesh_register_probe = mesh_register_probe;
    s_probe_register_local = register_local;
    int rc = ble_gap_connect(s_own_addr_type, &target, 10000, NULL, gap_event, NULL);
    if (rc != 0) {
        s_probe_active = false;
        xSemaphoreGive(s_scan_lock);
        xSemaphoreGive(s_probe_lock);
        return ESP_FAIL;
    }
    if (xSemaphoreTake(s_probe_done, pdMS_TO_TICKS(15000)) != pdTRUE) {
        s_probe_active = false;
        (void)ble_gap_conn_cancel();
        xSemaphoreGive(s_scan_lock);
        xSemaphoreGive(s_probe_lock);
        return ESP_ERR_TIMEOUT;
    }

    size_t used = 0;
    bool ok = append_json(output, output_size, &used,
        "{\"ok\":%s,\"target\":\"%s\",\"held\":%s,\"auth_probe\":%s,"
        "\"register_probe\":%s,\"mesh_register_probe\":%s,"
        "\"register_local\":%s,\"mtu\":%u,\"status\":%d,"
        "\"service_count\":%u,"
        "\"characteristic_count\":%u,\"services\":[",
        s_probe_status == 0 ? "true" : "false", want_sensor ? "sensor" : "diffuser",
        (want_sensor ? s_sensor_connected : s_diffuser_connected) ? "true" : "false",
        auth_probe ? "true" : "false", register_probe ? "true" : "false",
        mesh_register_probe ? "true" : "false",
        register_local ? "true" : "false",
        s_probe_mtu, s_probe_status,
        (unsigned)s_service_count, (unsigned)s_characteristic_count);
    for (size_t i = 0; ok && i < s_service_count; ++i) {
        ProbeService *service = &s_services[i];
        ok = append_json(output, output_size, &used,
            "%s{\"uuid\":\"%s\",\"start\":%u,\"end\":%u,\"characteristics\":[",
            i ? "," : "", service->uuid, service->start_handle, service->end_handle);
        bool first = true;
        for (size_t j = 0; ok && j < s_characteristic_count; ++j) {
            ProbeCharacteristic *chr = &s_characteristics[j];
            if (chr->service_index != i) continue;
            ok = append_json(output, output_size, &used,
                "%s{\"uuid\":\"%s\",\"def_handle\":%u,\"value_handle\":%u,\"properties\":%u,"
                "\"read_attempted\":%s,\"read_status\":%d,\"value\":\"",
                first ? "" : ",", chr->uuid, chr->def_handle, chr->value_handle, chr->properties,
                chr->read_attempted ? "true" : "false", chr->read_status);
            for (size_t k = 0; ok && k < chr->value_length; ++k) {
                ok = append_json(output, output_size, &used, "%02x", chr->value[k]);
            }
            if (ok) ok = append_json(output, output_size, &used, "\"}");
            first = false;
        }
        if (ok) ok = append_json(output, output_size, &used, "]}");
    }
    if (ok) ok = append_json(output, output_size, &used, "]}");
    xSemaphoreGive(s_scan_lock);
    xSemaphoreGive(s_probe_lock);
    return ok ? ESP_OK : ESP_ERR_NO_MEM;
}

static int sensor_read_event(uint16_t conn_handle, const struct ble_gatt_error *error,
                             struct ble_gatt_attr *attr, void *arg) {
    (void)conn_handle;
    (void)arg;
    s_sensor_read_status = error->status;
    s_sensor_read_length = 0;
    if (error->status == 0 && attr && attr->om) {
        uint16_t length = OS_MBUF_PKTLEN(attr->om);
        s_sensor_read_length = length < sizeof(s_sensor_read_value) ? length : sizeof(s_sensor_read_value);
        if (os_mbuf_copydata(attr->om, 0, s_sensor_read_length, s_sensor_read_value) != 0) {
            s_sensor_read_status = BLE_HS_EUNKNOWN;
            s_sensor_read_length = 0;
        }
    }
    xSemaphoreGive(s_sensor_read_done);
    return 0;
}

static esp_err_t sensor_read(uint16_t handle, uint8_t *value, size_t value_size, size_t *value_length) {
    while (xSemaphoreTake(s_sensor_read_done, 0) == pdTRUE) {}
    s_sensor_read_length = 0;
    s_sensor_read_status = BLE_HS_ETIMEOUT;
    int rc = ble_gattc_read(s_sensor_conn_handle, handle, sensor_read_event, NULL);
    if (rc != 0) return ESP_FAIL;
    if (xSemaphoreTake(s_sensor_read_done, pdMS_TO_TICKS(3000)) != pdTRUE) return ESP_ERR_TIMEOUT;
    if (s_sensor_read_status != 0) return ESP_FAIL;
    size_t copy = s_sensor_read_length < value_size ? s_sensor_read_length : value_size;
    memcpy(value, s_sensor_read_value, copy);
    *value_length = copy;
    return ESP_OK;
}

esp_err_t ble_explorer_sensor_json(char *output, size_t output_size) {
    if (!output || output_size < 128) return ESP_ERR_INVALID_ARG;
    if (!s_sensor_connected) {
        snprintf(output, output_size, "{\"ok\":true,\"connected\":false}");
        return ESP_OK;
    }
    if (xSemaphoreTake(s_sensor_lock, pdMS_TO_TICKS(100)) != pdTRUE) return ESP_ERR_INVALID_STATE;

    uint8_t data[8] = {0};
    uint8_t battery[4] = {0};
    size_t data_length = 0;
    size_t battery_length = 0;
    esp_err_t data_err = sensor_read(s_sensor_data_handle, data, sizeof(data), &data_length);
    esp_err_t battery_err = sensor_read(s_sensor_battery_handle, battery, sizeof(battery), &battery_length);
    bool valid = data_err == ESP_OK && battery_err == ESP_OK && data_length >= 5 && battery_length >= 1;
    if (!valid) {
        xSemaphoreGive(s_sensor_lock);
        snprintf(output, output_size,
                 "{\"ok\":false,\"connected\":%s,\"data_error\":%d,\"battery_error\":%d}",
                 s_sensor_connected ? "true" : "false", data_err, battery_err);
        return ESP_OK;
    }

    int16_t temperature_raw = (int16_t)((uint16_t)data[0] | ((uint16_t)data[1] << 8));
    uint16_t voltage_mv = (uint16_t)data[3] | ((uint16_t)data[4] << 8);
    snprintf(output, output_size,
             "{\"ok\":true,\"connected\":true,\"temperature_c\":%.2f,\"humidity_percent\":%u,"
             "\"voltage_mv\":%u,\"battery_percent\":%u,\"raw\":\"%02x%02x%02x%02x%02x\"}",
             temperature_raw / 100.0, data[2], voltage_mv, battery[0],
             data[0], data[1], data[2], data[3], data[4]);
    xSemaphoreGive(s_sensor_lock);
    return ESP_OK;
}

esp_err_t ble_explorer_diffuser_json(char *output, size_t output_size) {
    if (!output || output_size < 256) return ESP_ERR_INVALID_ARG;
    if (xSemaphoreTake(s_diffuser_lock, pdMS_TO_TICKS(100)) != pdTRUE) {
        return ESP_ERR_INVALID_STATE;
    }
    size_t used = 0;
    bool ok = append_json(output, output_size, &used,
        "{\"ok\":true,\"connected\":%s,\"connection_handle\":%u,"
        "\"handles\":{\"b001\":%u,\"b002\":%u,\"b003\":%u,\"b004\":%u,\"device_info\":%u,"
        "\"auth_prepare\":%u,\"auth_main\":%u},"
        "\"subscriptions\":{\"notify\":%s,\"indicate\":%s,\"device_info\":%s,"
        "\"auth_prepare\":%s,\"auth_main\":%s,\"status\":%d},"
        "\"last_disconnect_reason\":%d,\"last_session_ms\":%lu,"
        "\"protocol_version\":\"",
        s_diffuser_connected ? "true" : "false", s_diffuser_conn_handle,
        s_diffuser_b001_handle, s_diffuser_b002_handle,
        s_diffuser_b003_handle, s_diffuser_b004_handle, s_diffuser_device_info_handle,
        s_diffuser_auth_prepare_handle, s_diffuser_auth_main_handle,
        s_diffuser_notify_subscribed ? "true" : "false",
        s_diffuser_indicate_subscribed ? "true" : "false",
        s_diffuser_device_info_subscribed ? "true" : "false",
        s_diffuser_auth_prepare_subscribed ? "true" : "false",
        s_diffuser_auth_main_subscribed ? "true" : "false",
        s_diffuser_subscription_status, s_diffuser_last_disconnect_reason,
        (unsigned long)s_diffuser_last_session_ms);
    for (size_t i = 0; ok && i < s_diffuser_b001_length; ++i) {
        ok = append_json(output, output_size, &used, "%02x", s_diffuser_b001_value[i]);
    }
    if (ok) ok = append_json(output, output_size, &used,
        "\",\"device_info\":{\"query_count\":%u,\"query_status\":%d,\"responses\":[",
        s_diffuser_device_info_query_count, s_diffuser_device_info_query_status);
    for (size_t i = 0; ok && i < s_diffuser_device_info_response_count; ++i) {
        ok = append_json(output, output_size, &used, "%s\"", i ? "," : "");
        for (size_t j = 0; ok && j < s_diffuser_device_info_response_lengths[i]; ++j) {
            ok = append_json(output, output_size, &used, "%02x", s_diffuser_device_info_responses[i][j]);
        }
        if (ok) ok = append_json(output, output_size, &used, "\"");
    }
    if (ok) ok = append_json(output, output_size, &used,
        "]},\"auth_probe\":{\"requested\":%s,\"registration_requested\":%s,"
        "\"mesh_registration_requested\":%s,"
        "\"registration_local_requested\":%s,\"registration_state\":\"%s\","
        "\"registration_non_persistent\":%s,\"local_credentials_present\":%s,"
        "\"local_credentials_status\":%d,\"nvs_encryption_enabled\":false,\"write_status\":%d,"
        "\"stage\":\"%s\",\"step_status\":%d,\"mtu\":%u,"
        "\"modern_flow\":%s,\"large_flow\":%s,\"flow_fallback_sent\":%s,"
        "\"device_public_key_received\":%s,\"ltmk_present\":%s,"
        "\"session_keys_ready\":%s,\"device_public_key\":\"",
        s_diffuser_auth_probe_requested ? "true" : "false",
        s_diffuser_register_probe_requested ? "true" : "false",
        s_diffuser_mesh_register_probe_requested ? "true" : "false",
        s_diffuser_register_local_requested ? "true" : "false",
        diffuser_registration_state_name(s_diffuser_registration_state),
        s_diffuser_register_probe_requested ? "true" : "false",
        s_diffuser_local_credentials_present ? "true" : "false",
        s_diffuser_local_credentials_status,
        s_diffuser_auth_probe_write_status,
        diffuser_auth_stage_name(s_diffuser_auth_stage), s_diffuser_auth_step_status, s_probe_mtu,
        s_diffuser_registration_modern ? "true" : "false",
        s_diffuser_registration_large_flow ? "true" : "false",
        s_diffuser_registration_flow_fallback_sent ? "true" : "false",
        s_diffuser_device_public_key_received ? "true" : "false",
        s_diffuser_ltmk_present ? "true" : "false",
        s_diffuser_session_keys_ready ? "true" : "false");
    if (s_diffuser_device_public_key_received) {
        for (size_t i = 0; ok && i < sizeof(s_diffuser_device_public_key); ++i) {
            ok = append_json(output, output_size, &used, "%02x", s_diffuser_device_public_key[i]);
        }
    }
    if (ok) ok = append_json(output, output_size, &used, "\",\"responses\":[");
    for (size_t i = 0; ok && i < s_diffuser_auth_response_count; ++i) {
        ok = append_json(output, output_size, &used, "%s{\"handle\":%u,\"value\":\"",
                         i ? "," : "", s_diffuser_auth_response_handles[i]);
        for (size_t j = 0; ok && j < s_diffuser_auth_response_lengths[i]; ++j) {
            ok = append_json(output, output_size, &used, "%02x", s_diffuser_auth_responses[i][j]);
        }
        if (ok) ok = append_json(output, output_size, &used, "\"}");
    }
    if (ok) ok = append_json(output, output_size, &used, "],\"writes\":[");
    for (size_t i = 0; ok && i < s_diffuser_write_history_count; ++i) {
        DiffuserWriteRecord *record = &s_diffuser_write_history[i];
        ok = append_json(output, output_size, &used,
                         "%s{\"handle\":%u,\"status\":%d,\"length\":%u,\"value_prefix\":\"",
                         i ? "," : "", record->handle, record->status, record->length);
        size_t prefix_length = record->length < DIFFUSER_WRITE_PREFIX_MAX
            ? record->length : DIFFUSER_WRITE_PREFIX_MAX;
        for (size_t j = 0; ok && j < prefix_length; ++j) {
            ok = append_json(output, output_size, &used, "%02x", record->value[j]);
        }
        if (ok) ok = append_json(output, output_size, &used, "\"}");
    }
    if (ok) ok = append_json(output, output_size, &used,
        "]},\"event_count\":%lu,\"last_event\":{\"handle\":%u,\"indication\":%s,\"value\":\"",
        (unsigned long)s_diffuser_event_count, s_diffuser_last_event_handle,
        s_diffuser_last_event_indication ? "true" : "false");
    for (size_t i = 0; ok && i < s_diffuser_last_event_length; ++i) {
        ok = append_json(output, output_size, &used, "%02x", s_diffuser_last_event[i]);
    }
    if (ok) ok = append_json(output, output_size, &used, "\"}}");
    xSemaphoreGive(s_diffuser_lock);
    return ok ? ESP_OK : ESP_ERR_NO_MEM;
}
