#include "wifi_manager.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"

#include "esp_event.h"
#include "esp_check.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_ota_ops.h"
#include "esp_wifi.h"
#include "nvs.h"
#include "sdkconfig.h"

#include "ble_explorer.h"

#define AP_PASSWORD "fluxos43"
#define WEB_AUTHORIZATION "Basic Zmx1eDpmbHV4b3M0Mw=="
#define WIFI_NAMESPACE "fluxwifi"

static const char *TAG = "fluxos-wifi";
static WifiManagerConfig s_config;
static httpd_handle_t s_server;
static EventGroupHandle_t s_wifi_events;
static bool s_sta_configured;
static char s_ap_ssid[24];
static const EventBits_t WIFI_CONNECTED = BIT0;

static void set_status(const char *text) {
    if (s_config.status) s_config.status(text);
}

static bool load_wifi_credentials(char *ssid, size_t ssid_size, char *password, size_t password_size) {
    nvs_handle_t nvs = 0;
    if (nvs_open(WIFI_NAMESPACE, NVS_READONLY, &nvs) != ESP_OK) return false;

    size_t saved_ssid_size = ssid_size;
    size_t saved_password_size = password_size;
    esp_err_t ssid_err = nvs_get_str(nvs, "ssid", ssid, &saved_ssid_size);
    esp_err_t password_err = nvs_get_str(nvs, "password", password, &saved_password_size);
    nvs_close(nvs);
    return ssid_err == ESP_OK && password_err == ESP_OK && ssid[0] != '\0';
}

static esp_err_t save_wifi_credentials(const char *ssid, const char *password) {
    nvs_handle_t nvs;
    ESP_RETURN_ON_ERROR(nvs_open(WIFI_NAMESPACE, NVS_READWRITE, &nvs), TAG, "open Wi-Fi NVS");
    esp_err_t err = nvs_set_str(nvs, "ssid", ssid);
    if (err == ESP_OK) err = nvs_set_str(nvs, "password", password);
    if (err == ESP_OK) err = nvs_commit(nvs);
    nvs_close(nvs);
    return err;
}

static int load_brightness(void) {
    nvs_handle_t nvs;
    int32_t brightness = 35;
    if (nvs_open(WIFI_NAMESPACE, NVS_READONLY, &nvs) == ESP_OK) {
        if (nvs_get_i32(nvs, "brightness", &brightness) != ESP_OK) brightness = 35;
        nvs_close(nvs);
    }
    if (brightness < 0 || brightness > 100) brightness = 35;
    return (int)brightness;
}

static esp_err_t save_brightness(int brightness) {
    nvs_handle_t nvs;
    ESP_RETURN_ON_ERROR(nvs_open(WIFI_NAMESPACE, NVS_READWRITE, &nvs), TAG, "open brightness NVS");
    esp_err_t err = nvs_set_i32(nvs, "brightness", brightness);
    if (err == ESP_OK) err = nvs_commit(nvs);
    nvs_close(nvs);
    return err;
}

static int load_animation(void) {
    nvs_handle_t nvs;
    int32_t variant = 2;
    if (nvs_open(WIFI_NAMESPACE, NVS_READONLY, &nvs) == ESP_OK) {
        if (nvs_get_i32(nvs, "animation", &variant) != ESP_OK) variant = 2;
        nvs_close(nvs);
    }
    return variant >= 0 && variant <= 3 ? (int)variant : 2;
}

static esp_err_t save_animation(int variant) {
    nvs_handle_t nvs;
    ESP_RETURN_ON_ERROR(nvs_open(WIFI_NAMESPACE, NVS_READWRITE, &nvs), TAG, "open animation NVS");
    esp_err_t err = nvs_set_i32(nvs, "animation", variant);
    if (err == ESP_OK) err = nvs_commit(nvs);
    nvs_close(nvs);
    return err;
}

static int load_style(int style_count) {
    nvs_handle_t nvs;
    int32_t style = style_count > 8 ? 8 : 0;
    if (nvs_open(WIFI_NAMESPACE, NVS_READONLY, &nvs) == ESP_OK) {
        if (nvs_get_i32(nvs, "style", &style) != ESP_OK) style = style_count > 8 ? 8 : 0;
        nvs_close(nvs);
    }
    if (style < 0 || style >= style_count) style = 0;
    return (int)style;
}

static esp_err_t save_style(int style) {
    nvs_handle_t nvs;
    ESP_RETURN_ON_ERROR(nvs_open(WIFI_NAMESPACE, NVS_READWRITE, &nvs), TAG, "open style NVS");
    esp_err_t err = nvs_set_i32(nvs, "style", style);
    if (err == ESP_OK) err = nvs_commit(nvs);
    nvs_close(nvs);
    return err;
}

static bool load_live_font(char *name, size_t name_size, uint8_t *glyphs, size_t glyph_size) {
    nvs_handle_t nvs;
    if (nvs_open(WIFI_NAMESPACE, NVS_READONLY, &nvs) != ESP_OK) return false;

    size_t saved_name_size = name_size;
    size_t saved_glyph_size = glyph_size;
    esp_err_t name_err = nvs_get_str(nvs, "font_name", name, &saved_name_size);
    esp_err_t glyph_err = nvs_get_blob(nvs, "font_data", glyphs, &saved_glyph_size);
    nvs_close(nvs);
    return name_err == ESP_OK && glyph_err == ESP_OK && saved_glyph_size == glyph_size;
}

static esp_err_t save_live_font(const char *name, const uint8_t *glyphs, size_t glyph_size) {
    nvs_handle_t nvs;
    ESP_RETURN_ON_ERROR(nvs_open(WIFI_NAMESPACE, NVS_READWRITE, &nvs), TAG, "open live font NVS");
    esp_err_t err = nvs_set_str(nvs, "font_name", name);
    if (err == ESP_OK) err = nvs_set_blob(nvs, "font_data", glyphs, glyph_size);
    if (err == ESP_OK) err = nvs_commit(nvs);
    nvs_close(nvs);
    return err;
}

static void load_palette(void) {
    if (!s_config.color_set || s_config.color_count <= 0) return;
    size_t bytes = (size_t)s_config.color_count * sizeof(uint32_t);
    uint32_t *colors = malloc(bytes);
    if (!colors) return;

    nvs_handle_t nvs;
    size_t saved_bytes = bytes;
    if (nvs_open(WIFI_NAMESPACE, NVS_READONLY, &nvs) == ESP_OK) {
        if (nvs_get_blob(nvs, "palette", colors, &saved_bytes) == ESP_OK && saved_bytes == bytes) {
            for (int role = 0; role < s_config.color_count; ++role) {
                (void)s_config.color_set(role, colors[role]);
            }
        }
        nvs_close(nvs);
    }
    free(colors);
}

static esp_err_t save_palette(void) {
    if (!s_config.color_get || s_config.color_count <= 0) return ESP_ERR_INVALID_STATE;
    size_t bytes = (size_t)s_config.color_count * sizeof(uint32_t);
    uint32_t *colors = malloc(bytes);
    if (!colors) return ESP_ERR_NO_MEM;
    for (int role = 0; role < s_config.color_count; ++role) colors[role] = s_config.color_get(role);

    nvs_handle_t nvs = 0;
    esp_err_t err = nvs_open(WIFI_NAMESPACE, NVS_READWRITE, &nvs);
    if (err == ESP_OK) err = nvs_set_blob(nvs, "palette", colors, bytes);
    if (err == ESP_OK) err = nvs_commit(nvs);
    if (nvs) nvs_close(nvs);
    free(colors);
    return err;
}

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START && s_sta_configured) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED && s_sta_configured) {
        xEventGroupClearBits(s_wifi_events, WIFI_CONNECTED);
        set_status("Wi-Fi reconnecting");
        vTaskDelay(pdMS_TO_TICKS(500));
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = data;
        xEventGroupSetBits(s_wifi_events, WIFI_CONNECTED);
        char message[64];
        snprintf(message, sizeof(message), "Online: " IPSTR "  web: /", IP2STR(&event->ip_info.ip));
        ESP_LOGI(TAG, "%s", message);
        set_status(message);
    }
}

static void url_decode(char *text) {
    char *src = text;
    char *dst = text;
    while (*src) {
        if (*src == '+') {
            *dst++ = ' ';
            src++;
        } else if (*src == '%' && isxdigit((unsigned char)src[1]) && isxdigit((unsigned char)src[2])) {
            char hex[3] = {src[1], src[2], '\0'};
            *dst++ = (char)strtol(hex, NULL, 16);
            src += 3;
        } else {
            *dst++ = *src++;
        }
    }
    *dst = '\0';
}

static bool form_value(char *body, const char *key, char *out, size_t out_size) {
    char prefix[32];
    snprintf(prefix, sizeof(prefix), "%s=", key);
    char *start = strstr(body, prefix);
    if (!start) return false;
    start += strlen(prefix);
    char *end = strchr(start, '&');
    size_t length = end ? (size_t)(end - start) : strlen(start);
    if (length >= out_size) length = out_size - 1;
    memcpy(out, start, length);
    out[length] = '\0';
    url_decode(out);
    return true;
}

static bool require_web_auth(httpd_req_t *req) {
    char authorization[64] = {0};
    size_t length = httpd_req_get_hdr_value_len(req, "Authorization");
    if (length > 0 && length < sizeof(authorization) &&
        httpd_req_get_hdr_value_str(req, "Authorization", authorization, sizeof(authorization)) == ESP_OK &&
        strcmp(authorization, WEB_AUTHORIZATION) == 0) {
        return true;
    }
    httpd_resp_set_status(req, "401 Unauthorized");
    httpd_resp_set_hdr(req, "WWW-Authenticate", "Basic realm=\"FluxTerm\"");
    httpd_resp_sendstr(req, "Authentication required");
    return false;
}

static esp_err_t read_request_body(httpd_req_t *req, char *body, size_t body_size) {
    if (req->content_len <= 0 || req->content_len >= body_size) return ESP_ERR_INVALID_SIZE;
    int received = 0;
    while (received < req->content_len) {
        int n = httpd_req_recv(req, body + received, req->content_len - received);
        if (n == HTTPD_SOCK_ERR_TIMEOUT) continue;
        if (n <= 0) return ESP_FAIL;
        received += n;
    }
    body[received] = '\0';
    return ESP_OK;
}

static esp_err_t root_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    static const char head[] =
        "<!doctype html><html><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>FluxTerm</title><style>"
        "body{margin:0;background:#0b0d0f;color:#d7e2e5;font:16px ui-monospace,SFMono-Regular,Menlo,monospace}"
        "main{max-width:720px;margin:auto;padding:24px}h1{font-size:22px;font-weight:600}h2{font-size:15px;color:#94a9b1;margin-top:30px}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px}form{margin:0}"
        "button,input{box-sizing:border-box;border:1px solid #34434a;background:#12171a;color:#d7e2e5;padding:12px;font:inherit}"
        "button{width:100%;cursor:pointer}button:hover{border-color:#8eb9c8}input{width:100%;margin:4px 0 8px}"
        ".primary{background:#244753;border-color:#5f9caf}.status{min-height:24px;color:#8eb9c8}.wifi{max-width:420px}"
        "</style></head><body><main><h1>FluxTerm</h1><h2>TYPEFACE</h2><div class=grid>";
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    httpd_resp_send_chunk(req, head, HTTPD_RESP_USE_STRLEN);

    for (int i = 0; i < s_config.style_count; ++i) {
        char item[256];
        snprintf(item, sizeof(item),
            "<form method=post action=/style><button name=index value=%d>%02d&nbsp;&nbsp;%s</button></form>",
            i, i + 1, s_config.style_name(i));
        httpd_resp_send_chunk(req, item, HTTPD_RESP_USE_STRLEN);
    }

    int brightness = s_config.brightness_get ? s_config.brightness_get() : 35;
    char display_panel[640];
    snprintf(display_panel, sizeof(display_panel),
        "</div><h2>DISPLAY</h2><form class=wifi method=post action=/brightness>"
        "<input name=percent type=range min=0 max=100 value=%d oninput=\"bval.value=this.value+'%%'\">"
        "<output id=bval class=status>%d%%</output><button class=primary type=submit>Set brightness</button></form>",
        brightness, brightness);
    httpd_resp_send_chunk(req, display_panel, HTTPD_RESP_USE_STRLEN);

    static const char tail[] =
        "<h2>WI-FI 2.4 GHZ</h2><form class=wifi method=post action=/wifi>"
        "<input name=ssid placeholder=SSID maxlength=32 required>"
        "<input name=password type=password placeholder=Password maxlength=64>"
        "<button class=primary type=submit>Connect</button></form>"
        "<h2>FIRMWARE OTA</h2><div class=wifi><input id=fw type=file accept=.bin>"
        "<button class=primary onclick=uploadFirmware()>Upload and restart</button><p id=ota class=status></p></div>"
        "<script>async function uploadFirmware(){const f=document.getElementById('fw').files[0],s=document.getElementById('ota');"
        "if(!f){s.textContent='Choose a .bin file';return}s.textContent='Uploading...';"
        "try{const r=await fetch('/ota',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f});"
        "s.textContent=await r.text()}catch(e){s.textContent='Upload failed: '+e}}</script>"
        "</main></body></html>";
    httpd_resp_send_chunk(req, tail, HTTPD_RESP_USE_STRLEN);
    return httpd_resp_send_chunk(req, NULL, 0);
}

static esp_err_t style_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char body[64];
    if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid request");
    }
    char index_text[12];
    if (!form_value(body, "index", index_text, sizeof(index_text))) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "missing index");
    }
    int index = atoi(index_text);
    if (index < 0 || index >= s_config.style_count) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid style");
    }
    if (s_config.style_select) s_config.style_select(index);
    ESP_RETURN_ON_ERROR(save_style(index), TAG, "save style");
    httpd_resp_set_status(req, "303 See Other");
    httpd_resp_set_hdr(req, "Location", "/");
    return httpd_resp_send(req, NULL, 0);
}

static esp_err_t brightness_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char body[64];
    if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid request");
    }
    char percent_text[12];
    if (!form_value(body, "percent", percent_text, sizeof(percent_text))) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "missing brightness");
    }
    int brightness = atoi(percent_text);
    if (brightness < 0 || brightness > 100) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid brightness");
    }
    if (s_config.brightness_set) s_config.brightness_set(brightness);
    ESP_RETURN_ON_ERROR(save_brightness(brightness), TAG, "save brightness");
    httpd_resp_set_status(req, "303 See Other");
    httpd_resp_set_hdr(req, "Location", "/");
    return httpd_resp_send(req, NULL, 0);
}

static esp_err_t api_state_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    int style = s_config.style_get ? s_config.style_get() : 0;
    int brightness = s_config.brightness_get ? s_config.brightness_get() : 35;
    int animation = s_config.animation_get ? s_config.animation_get() : 2;
    if (style < 0 || style >= s_config.style_count) style = 0;

    time_t now = time(NULL);
    struct tm local = {0};
    localtime_r(&now, &local);
    char clock[12] = "--:--:--";
    if (local.tm_year >= 120) strftime(clock, sizeof(clock), "%H:%M:%S", &local);

    char json[288];
    snprintf(json, sizeof(json),
        "{\"online\":true,\"style\":%d,\"styleCount\":%d,\"styleName\":\"%s\",\"brightness\":%d,\"animation\":%d,\"liveStyle\":%d,\"time\":\"%s\"}",
        style, s_config.style_count, s_config.style_name(style), brightness, animation,
        s_config.style_count - 1, clock);
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, json);
}

static esp_err_t api_style_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char body[64];
    if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid request");
    }
    int index = -1;
    if (sscanf(body, "{\"index\":%d}", &index) != 1) {
        char index_text[12];
        if (!form_value(body, "index", index_text, sizeof(index_text))) {
            return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "missing index");
        }
        index = atoi(index_text);
    }
    if (index < 0 || index >= s_config.style_count) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid style");
    }
    if (s_config.style_select) s_config.style_select(index);
    ESP_RETURN_ON_ERROR(save_style(index), TAG, "save style");
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t api_brightness_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char body[64];
    if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid request");
    }
    int brightness = -1;
    if (sscanf(body, "{\"percent\":%d}", &brightness) != 1) {
        char percent_text[12];
        if (!form_value(body, "percent", percent_text, sizeof(percent_text))) {
            return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "missing brightness");
        }
        brightness = atoi(percent_text);
    }
    if (brightness < 0 || brightness > 100) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid brightness");
    }
    if (s_config.brightness_set) s_config.brightness_set(brightness);
    ESP_RETURN_ON_ERROR(save_brightness(brightness), TAG, "save brightness");
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t api_live_font_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    if (!s_config.live_font_set || s_config.live_font_bytes == 0 ||
        req->content_len != (int)s_config.live_font_bytes) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid live font size");
    }

    char name[49] = "Live Font";
    size_t name_length = httpd_req_get_hdr_value_len(req, "X-Font-Name");
    if (name_length > 0 && name_length < sizeof(name)) {
        (void)httpd_req_get_hdr_value_str(req, "X-Font-Name", name, sizeof(name));
    }

    uint8_t *glyphs = malloc(s_config.live_font_bytes);
    if (!glyphs) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "out of memory");
    int received = 0;
    while (received < req->content_len) {
        int n = httpd_req_recv(req, (char *)glyphs + received, req->content_len - received);
        if (n == HTTPD_SOCK_ERR_TIMEOUT) continue;
        if (n <= 0) {
            free(glyphs);
            return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "font upload failed");
        }
        received += n;
    }

    bool loaded = s_config.live_font_set(name, glyphs, s_config.live_font_bytes);
    esp_err_t saved = loaded ? save_live_font(name, glyphs, s_config.live_font_bytes) : ESP_FAIL;
    free(glyphs);
    if (saved != ESP_OK) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "font save failed");

    int live_style = s_config.style_count - 1;
    if (s_config.style_select) s_config.style_select(live_style);
    ESP_RETURN_ON_ERROR(save_style(live_style), TAG, "save live style");
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t api_theme_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    if (!s_config.color_name || !s_config.color_get || s_config.color_count <= 0) {
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "theme unavailable");
    }

    httpd_resp_set_type(req, "application/json");
    httpd_resp_send_chunk(req, "{\"colors\":[", HTTPD_RESP_USE_STRLEN);
    for (int role = 0; role < s_config.color_count; ++role) {
        char item[128];
        snprintf(item, sizeof(item), "%s{\"role\":%d,\"name\":\"%s\",\"color\":\"#%06lx\"}",
            role ? "," : "", role, s_config.color_name(role),
            (unsigned long)(s_config.color_get(role) & 0xFFFFFF));
        httpd_resp_send_chunk(req, item, HTTPD_RESP_USE_STRLEN);
    }
    httpd_resp_send_chunk(req, "]}", HTTPD_RESP_USE_STRLEN);
    return httpd_resp_send_chunk(req, NULL, 0);
}

static esp_err_t api_theme_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char body[96];
    if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid request");
    }
    int role = -1;
    unsigned int color = 0;
    if (sscanf(body, "{\"role\":%d,\"color\":\"#%x\"}", &role, &color) != 2 ||
        role < 0 || role >= s_config.color_count || color > 0xFFFFFF ||
        !s_config.color_set || !s_config.color_set(role, color)) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid theme color");
    }
    ESP_RETURN_ON_ERROR(save_palette(), TAG, "save palette");
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t api_command_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    if (!s_config.command_send) {
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "terminal unavailable");
    }
    char command[121];
    if (read_request_body(req, command, sizeof(command)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid command");
    }
    size_t length = strlen(command);
    while (length > 0 && (command[length - 1] == '\r' || command[length - 1] == '\n')) {
        command[--length] = '\0';
    }
    if (length == 0 || !s_config.command_send(command, length)) {
        httpd_resp_set_status(req, "503 Service Unavailable");
        return httpd_resp_sendstr(req, "FluxOS is not connected");
    }
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t api_terminal_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    if (!s_config.terminal_snapshot) {
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "terminal unavailable");
    }
    char *snapshot = malloc(1024);
    if (!snapshot) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "out of memory");
    size_t length = s_config.terminal_snapshot(snapshot, 1024);
    httpd_resp_set_type(req, "text/plain; charset=utf-8");
    esp_err_t err = httpd_resp_send(req, snapshot, length);
    free(snapshot);
    return err;
}

static esp_err_t api_animate_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    if (!s_config.animate) {
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "animation unavailable");
    }
    int variant = 2;
    if (req->content_len > 0) {
        char body[48];
        if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
            variant = 2;
        } else {
            char *value = strstr(body, "\"variant\"");
            value = value ? strchr(value, ':') : NULL;
            if (!value || sscanf(value + 1, "%d", &variant) != 1) variant = 2;
        }
    }
    if (variant < 0 || variant > 3) variant = 2;
    ESP_RETURN_ON_ERROR(save_animation(variant), TAG, "save animation");
    s_config.animate(variant);
    char response[32];
    snprintf(response, sizeof(response), "{\"ok\":true,\"variant\":%d}", variant);
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, response);
}

static esp_err_t api_ble_scan_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    uint32_t duration_ms = 4000;
    bool stop_on_solicited = false;
    char query[96];
    char value[16];
    if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
        if (httpd_query_key_value(query, "duration_ms", value, sizeof(value)) == ESP_OK) {
            long requested = strtol(value, NULL, 10);
            if (requested >= 500 && requested <= 10000) duration_ms = (uint32_t)requested;
        }
        if (httpd_query_key_value(query, "stop_on_solicited", value, sizeof(value)) == ESP_OK) {
            stop_on_solicited = strcmp(value, "1") == 0;
        }
    }
    char *response = malloc(12288);
    if (!response) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "out of memory");
    esp_err_t err = ble_explorer_scan_json(response, 12288, duration_ms, stop_on_solicited);
    if (err != ESP_OK) {
        free(response);
        if (err == ESP_ERR_INVALID_STATE) {
            httpd_resp_set_status(req, "409 Conflict");
            return httpd_resp_sendstr(req, "BLE scan already running");
        }
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, esp_err_to_name(err));
    }
    httpd_resp_set_type(req, "application/json");
    err = httpd_resp_sendstr(req, response);
    free(response);
    return err;
}

static esp_err_t api_ble_gatt_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char target[16] = "diffuser";
    char hold_value[8] = "0";
    char auth_probe_value[8] = "0";
    char register_probe_value[8] = "0";
    char mesh_register_probe_value[8] = "0";
    char register_local_value[8] = "0";
    char query[160];
    if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
        (void)httpd_query_key_value(query, "target", target, sizeof(target));
        (void)httpd_query_key_value(query, "hold", hold_value, sizeof(hold_value));
        (void)httpd_query_key_value(query, "auth_probe", auth_probe_value, sizeof(auth_probe_value));
        (void)httpd_query_key_value(query, "register_probe", register_probe_value,
                                    sizeof(register_probe_value));
        (void)httpd_query_key_value(query, "mesh_register_probe", mesh_register_probe_value,
                                    sizeof(mesh_register_probe_value));
        (void)httpd_query_key_value(query, "register_local", register_local_value,
                                    sizeof(register_local_value));
    }
    char *response = malloc(12288);
    if (!response) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "out of memory");
    esp_err_t err = ble_explorer_gatt_json(response, 12288, target,
                                           strcmp(hold_value, "1") == 0,
                                           strcmp(auth_probe_value, "1") == 0,
                                           strcmp(register_probe_value, "1") == 0,
                                           strcmp(mesh_register_probe_value, "1") == 0,
                                           strcmp(register_local_value, "1") == 0);
    if (err != ESP_OK) {
        free(response);
        if (err == ESP_ERR_INVALID_STATE) {
            httpd_resp_set_status(req, "409 Conflict");
            return httpd_resp_sendstr(req, "BLE operation already running");
        }
        if (err == ESP_ERR_INVALID_RESPONSE) {
            httpd_resp_set_status(req, "412 Precondition Failed");
            return httpd_resp_sendstr(req, "diffuser is not soliciting registration");
        }
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, esp_err_to_name(err));
    }
    httpd_resp_set_type(req, "application/json");
    err = httpd_resp_sendstr(req, response);
    free(response);
    return err;
}

static esp_err_t api_ble_sensor_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char response[384];
    esp_err_t err = ble_explorer_sensor_json(response, sizeof(response));
    if (err != ESP_OK) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, esp_err_to_name(err));
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, response);
}

static esp_err_t api_ble_diffuser_get(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char *response = malloc(12288);
    if (!response) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "out of memory");
    esp_err_t err = ble_explorer_diffuser_json(response, 12288);
    if (err != ESP_OK) {
        free(response);
        return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, esp_err_to_name(err));
    }
    httpd_resp_set_type(req, "application/json");
    err = httpd_resp_sendstr(req, response);
    free(response);
    return err;
}

static esp_err_t wifi_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    char body[256];
    if (read_request_body(req, body, sizeof(body)) != ESP_OK) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "invalid request");
    }

    char ssid[33] = {0};
    char password[65] = {0};
    if (!form_value(body, "ssid", ssid, sizeof(ssid)) || ssid[0] == '\0') {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "SSID required");
    }
    (void)form_value(body, "password", password, sizeof(password));
    ESP_RETURN_ON_ERROR(save_wifi_credentials(ssid, password), TAG, "save Wi-Fi credentials");

    wifi_config_t sta = {0};
    strlcpy((char *)sta.sta.ssid, ssid, sizeof(sta.sta.ssid));
    strlcpy((char *)sta.sta.password, password, sizeof(sta.sta.password));
    sta.sta.threshold.authmode = password[0] ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    sta.sta.pmf_cfg.capable = true;
    sta.sta.pmf_cfg.required = false;
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_STA, &sta), TAG, "set Wi-Fi station config");
    s_sta_configured = true;
    esp_wifi_disconnect();
    ESP_RETURN_ON_ERROR(esp_wifi_connect(), TAG, "connect Wi-Fi");
    set_status("Joining Wi-Fi...");

    httpd_resp_set_type(req, "text/html");
    return httpd_resp_sendstr(req,
        "<!doctype html><meta name=viewport content='width=device-width'><body style='background:#0b0d0f;color:#d7e2e5;font:18px monospace;padding:30px'>"
        "Joining Wi-Fi. Check the terminal screen for its local IP.<br><br><a style='color:#8eb9c8' href='/'>Back</a></body>");
}

static void restart_task(void *arg) {
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(1000));
    esp_restart();
}

static esp_err_t ota_post(httpd_req_t *req) {
    if (!require_web_auth(req)) return ESP_OK;
    const esp_partition_t *partition = esp_ota_get_next_update_partition(NULL);
    if (!partition) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "OTA partition unavailable");

    esp_ota_handle_t ota;
    esp_err_t err = esp_ota_begin(partition, OTA_SIZE_UNKNOWN, &ota);
    if (err != ESP_OK) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "OTA begin failed");

    char buffer[2048];
    int remaining = req->content_len;
    while (remaining > 0) {
        int n = httpd_req_recv(req, buffer, remaining < (int)sizeof(buffer) ? remaining : (int)sizeof(buffer));
        if (n == HTTPD_SOCK_ERR_TIMEOUT) continue;
        if (n <= 0 || esp_ota_write(ota, buffer, n) != ESP_OK) {
            esp_ota_abort(ota);
            return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "OTA write failed");
        }
        remaining -= n;
    }

    err = esp_ota_end(ota);
    if (err == ESP_OK) err = esp_ota_set_boot_partition(partition);
    if (err != ESP_OK) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "OTA validation failed");

    ESP_LOGI(TAG, "OTA update ready in partition %s", partition->label);
    httpd_resp_sendstr(req, "Update installed. Restarting...");
    xTaskCreate(restart_task, "ota-restart", 2048, NULL, 5, NULL);
    return ESP_OK;
}

static esp_err_t start_http_server(void) {
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.stack_size = 8192;
    config.max_uri_handlers = 18;
    ESP_RETURN_ON_ERROR(httpd_start(&s_server, &config), TAG, "start web server");

    const httpd_uri_t routes[] = {
        {.uri = "/", .method = HTTP_GET, .handler = root_get},
        {.uri = "/style", .method = HTTP_POST, .handler = style_post},
        {.uri = "/brightness", .method = HTTP_POST, .handler = brightness_post},
        {.uri = "/wifi", .method = HTTP_POST, .handler = wifi_post},
        {.uri = "/ota", .method = HTTP_POST, .handler = ota_post},
        {.uri = "/api/state", .method = HTTP_GET, .handler = api_state_get},
        {.uri = "/api/style", .method = HTTP_POST, .handler = api_style_post},
        {.uri = "/api/brightness", .method = HTTP_POST, .handler = api_brightness_post},
        {.uri = "/api/live-font", .method = HTTP_POST, .handler = api_live_font_post},
        {.uri = "/api/theme", .method = HTTP_GET, .handler = api_theme_get},
        {.uri = "/api/theme", .method = HTTP_POST, .handler = api_theme_post},
        {.uri = "/api/command", .method = HTTP_POST, .handler = api_command_post},
        {.uri = "/api/terminal", .method = HTTP_GET, .handler = api_terminal_get},
        {.uri = "/api/animate", .method = HTTP_POST, .handler = api_animate_post},
        {.uri = "/api/ble/scan", .method = HTTP_GET, .handler = api_ble_scan_get},
        {.uri = "/api/ble/gatt", .method = HTTP_GET, .handler = api_ble_gatt_get},
        {.uri = "/api/ble/sensor", .method = HTTP_GET, .handler = api_ble_sensor_get},
        {.uri = "/api/ble/diffuser", .method = HTTP_GET, .handler = api_ble_diffuser_get},
    };
    for (size_t i = 0; i < sizeof(routes) / sizeof(routes[0]); ++i) {
        ESP_RETURN_ON_ERROR(httpd_register_uri_handler(s_server, &routes[i]), TAG, "register web route");
    }
    return ESP_OK;
}

esp_err_t wifi_manager_start(const WifiManagerConfig *config) {
    if (!config || !config->style_name || config->style_count <= 0) return ESP_ERR_INVALID_ARG;
    s_config = *config;
    load_palette();
    if (s_config.live_font_set && s_config.live_font_bytes > 0) {
        uint8_t *glyphs = malloc(s_config.live_font_bytes);
        char name[49] = {0};
        if (glyphs && load_live_font(name, sizeof(name), glyphs, s_config.live_font_bytes)) {
            (void)s_config.live_font_set(name, glyphs, s_config.live_font_bytes);
        }
        free(glyphs);
    }
    if (s_config.style_select) s_config.style_select(load_style(s_config.style_count));
    if (s_config.brightness_set) s_config.brightness_set(load_brightness());
    if (s_config.animate) s_config.animate(load_animation());
    s_wifi_events = xEventGroupCreate();
    if (!s_wifi_events) return ESP_ERR_NO_MEM;

    ESP_RETURN_ON_ERROR(esp_netif_init(), TAG, "init network stack");
    ESP_RETURN_ON_ERROR(esp_event_loop_create_default(), TAG, "create event loop");
    esp_netif_create_default_wifi_ap();
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_RETURN_ON_ERROR(esp_wifi_init(&init), TAG, "init Wi-Fi");
    ESP_RETURN_ON_ERROR(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL), TAG, "Wi-Fi event handler");
    ESP_RETURN_ON_ERROR(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event_handler, NULL), TAG, "IP event handler");

    uint8_t mac[6];
    ESP_RETURN_ON_ERROR(esp_read_mac(mac, ESP_MAC_WIFI_STA), TAG, "read Wi-Fi MAC");
    snprintf(s_ap_ssid, sizeof(s_ap_ssid), "FluxTerm-%02X%02X", mac[4], mac[5]);

    wifi_config_t ap = {0};
    strlcpy((char *)ap.ap.ssid, s_ap_ssid, sizeof(ap.ap.ssid));
    strlcpy((char *)ap.ap.password, AP_PASSWORD, sizeof(ap.ap.password));
    ap.ap.ssid_len = strlen(s_ap_ssid);
    ap.ap.channel = 1;
    ap.ap.max_connection = 4;
    ap.ap.authmode = WIFI_AUTH_WPA2_PSK;
    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_APSTA), TAG, "set AP+station mode");
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_AP, &ap), TAG, "configure setup AP");

    char ssid[33] = {0};
    char password[65] = {0};
    s_sta_configured = load_wifi_credentials(ssid, sizeof(ssid), password, sizeof(password));
    if (!s_sta_configured && strlen(CONFIG_FLUXOS_WIFI_SSID) > 0) {
        strlcpy(ssid, CONFIG_FLUXOS_WIFI_SSID, sizeof(ssid));
        strlcpy(password, CONFIG_FLUXOS_WIFI_PASSWORD, sizeof(password));
        s_sta_configured = true;
        ESP_RETURN_ON_ERROR(save_wifi_credentials(ssid, password), TAG, "persist configured Wi-Fi");
    }
    if (s_sta_configured) {
        wifi_config_t sta = {0};
        strlcpy((char *)sta.sta.ssid, ssid, sizeof(sta.sta.ssid));
        strlcpy((char *)sta.sta.password, password, sizeof(sta.sta.password));
        sta.sta.threshold.authmode = password[0] ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
        sta.sta.pmf_cfg.capable = true;
        ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_STA, &sta), TAG, "configure station");
    }

    ESP_RETURN_ON_ERROR(esp_wifi_start(), TAG, "start Wi-Fi");
    ESP_RETURN_ON_ERROR(start_http_server(), TAG, "start control page");
    ESP_LOGI(TAG, "setup AP %s password %s at http://192.168.4.1", s_ap_ssid, AP_PASSWORD);
    if (!s_sta_configured) {
        char message[80];
        snprintf(message, sizeof(message), "%s / %s / 192.168.4.1", s_ap_ssid, AP_PASSWORD);
        set_status(message);
    }
    return ESP_OK;
}

const char *wifi_manager_ap_ssid(void) {
    return s_ap_ssid;
}

void wifi_manager_wait_connected(void) {
    xEventGroupWaitBits(s_wifi_events, WIFI_CONNECTED, pdFALSE, pdTRUE, portMAX_DELAY);
}
