#pragma once

#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

esp_err_t ble_explorer_start(void);
esp_err_t ble_explorer_scan_json(char *output, size_t output_size, uint32_t duration_ms,
                                 bool stop_on_solicited);
esp_err_t ble_explorer_gatt_json(char *output, size_t output_size, const char *target_model,
                                 bool hold_connection, bool auth_probe, bool register_probe,
                                 bool mesh_register_probe, bool register_local);
esp_err_t ble_explorer_sensor_json(char *output, size_t output_size);
esp_err_t ble_explorer_diffuser_json(char *output, size_t output_size);
