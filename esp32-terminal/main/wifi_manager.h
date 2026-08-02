#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

typedef struct {
    int style_count;
    const char *(*style_name)(int index);
    int (*style_get)(void);
    void (*style_select)(int index);
    size_t live_font_bytes;
    bool (*live_font_set)(const char *name, const uint8_t *glyphs, size_t length);
    int color_count;
    const char *(*color_name)(int role);
    uint32_t (*color_get)(int role);
    bool (*color_set)(int role, uint32_t rgb888);
    bool (*command_send)(const char *command, size_t length);
    size_t (*terminal_snapshot)(char *output, size_t output_size);
    void (*animate)(int variant);
    int (*animation_get)(void);
    int (*brightness_get)(void);
    void (*brightness_set)(int percent);
    void (*status)(const char *text);
} WifiManagerConfig;

esp_err_t wifi_manager_start(const WifiManagerConfig *config);
const char *wifi_manager_ap_ssid(void);
void wifi_manager_wait_connected(void);
