#include <errno.h>
#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#include "esp_log.h"
#include "esp_sntp.h"
#include "esp_system.h"
#include "nvs_flash.h"

#include "lwip/inet.h"
#include "lwip/netdb.h"
#include "lwip/sockets.h"

#include "board_vterm.h"
#include "sdkconfig.h"
#include "terminal.h"
#include "wifi_manager.h"
#include "ble_explorer.h"

static const char *TAG = "fluxos-vterm";
static int flux_sock = -1;
static int preview_style = 8;
static volatile int requested_style = -1;
static volatile bool preview_running;
static volatile bool actual_terminal_mode;
static int current_screen = 1;
static uint8_t command_marker;
static bool login_sent;
static size_t login_prompt_match;
static bool shell_ready;
static bool suppress_prompt_line;
static char rx_line[384];
static size_t rx_line_length;
static char active_command[121];
static bool active_command_pending;
static bool active_command_had_output;
static bool active_command_group;
static QueueHandle_t ui_animation_queue;
static int current_animation_variant = 2;

typedef struct {
    int history_row;
    bool task_group;
    int variant;
} UiAnimationRequest;

typedef struct {
    uint8_t marker;
    bool background;
    char command[11];
} CommandRecord;

static CommandRecord command_history[5];
static int command_history_count;
static int last_history_row = -1;

static int connect_fluxos(void) {
    struct sockaddr_in addr = {0};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(CONFIG_FLUXOS_PORT);

    if (inet_pton(AF_INET, CONFIG_FLUXOS_HOST, &addr.sin_addr) != 1) {
        struct hostent *host = gethostbyname(CONFIG_FLUXOS_HOST);
        if (!host || host->h_addrtype != AF_INET) {
            ESP_LOGE(TAG, "cannot resolve host %s", CONFIG_FLUXOS_HOST);
            return -1;
        }
        memcpy(&addr.sin_addr, host->h_addr_list[0], sizeof(addr.sin_addr));
    }

    int sock = socket(AF_INET, SOCK_STREAM, IPPROTO_IP);
    if (sock < 0) {
        ESP_LOGE(TAG, "socket failed: errno=%d", errno);
        return -1;
    }

    if (connect(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        ESP_LOGW(TAG, "connect %s:%d failed: errno=%d", CONFIG_FLUXOS_HOST, CONFIG_FLUXOS_PORT, errno);
        close(sock);
        return -1;
    }

    ESP_LOGI(TAG, "connected to FluxOS at %s:%d", CONFIG_FLUXOS_HOST, CONFIG_FLUXOS_PORT);
    board_vterm_status("FluxOS connected");
    return sock;
}

static void draw_board_text(int row, int col, const char *text, BoardVTermColorRole role) {
    for (int i = 0; text[i] && col + i < CONFIG_FLUXOS_TERMINAL_COLS; ++i) {
        board_vterm_draw_cell_role(row, col + i, text[i], false, role);
    }
}

static bool command_is_group(const char *command) {
    char quote = 0;
    bool escaped = false;
    for (size_t i = 0; command[i]; ++i) {
        char ch = command[i];
        if (escaped) {
            escaped = false;
            continue;
        }
        if (ch == '\\') {
            escaped = true;
            continue;
        }
        if (quote) {
            if (ch == quote) quote = 0;
            continue;
        }
        if (ch == '\'' || ch == '"') {
            quote = ch;
            continue;
        }
        if (ch == '|' || ch == ';' || ch == '\n' ||
            (ch == '&' && command[i + 1] == '&')) return true;
    }
    return false;
}

static void draw_group_command(const char *command, size_t length) {
    int row = 2;
    int col = 0;
    draw_board_text(row, col, "RUN ", VTERM_COLOR_MUTED);
    col += 4;
    bool command_token = true;
    bool in_token = false;
    BoardVTermColorRole token_role = VTERM_COLOR_COMMAND;
    for (size_t i = 0; i < length && row <= 4; ++i) {
        char ch = command[i];
        BoardVTermColorRole role = VTERM_COLOR_IDENTIFIER;
        if (ch == '|' || ch == ';' || ch == '&' || ch == '>') {
            role = VTERM_COLOR_OPERATOR;
            command_token = true;
            in_token = false;
        } else if (ch == ' ' || ch == '\t') {
            role = VTERM_COLOR_TEXT;
            in_token = false;
        } else if (!in_token) {
            token_role = command_token ? VTERM_COLOR_COMMAND :
                (ch == '-' ? VTERM_COLOR_OPTION : VTERM_COLOR_IDENTIFIER);
            role = token_role;
            command_token = false;
            in_token = true;
        } else {
            role = token_role;
        }
        board_vterm_draw_cell_role(row, col, ch == '\t' ? ' ' : ch, false, role);
        if (++col > 48) {
            col = 0;
            ++row;
        }
    }
    for (int separator_col = 0; separator_col <= 48; ++separator_col) {
        board_vterm_draw_cell_role(5, separator_col, '-', false, VTERM_COLOR_MUTED);
    }
}

static void render_active_command(const char *command, size_t length) {
    terminal_set_region(2, 0, 13, 48);
    terminal_clear_region();
    if (length >= sizeof(active_command)) length = sizeof(active_command) - 1;
    memcpy(active_command, command, length);
    active_command[length] = '\0';
    active_command_pending = true;
    active_command_had_output = false;
    active_command_group = command_is_group(active_command);
    for (int col = 0; col <= 48; ++col) {
        board_vterm_draw_cell_role(1, col, ' ', false, VTERM_COLOR_TEXT);
    }
    draw_board_text(1, 0, " EXECUTION", VTERM_COLOR_COMMAND);

    if (active_command_group) {
        draw_board_text(1, 11, "TASK GROUP", VTERM_COLOR_IDENTIFIER);
        draw_group_command(active_command, length);
        terminal_set_region(6, 0, 13, 48);
        terminal_clear_region();
        return;
    }

    const int command_col = 11;
    const size_t available = 49 - command_col;
    size_t visible = length < available ? length : available;
    if (length > available) visible = available - 3;
    for (size_t i = 0; i < visible; ++i) {
        board_vterm_draw_cell_role(1, command_col + (int)i, command[i], false, VTERM_COLOR_IDENTIFIER);
    }
    if (length > available) {
        draw_board_text(1, command_col + (int)visible, "...", VTERM_COLOR_MUTED);
    }
}

static bool command_is_background(const char *command) {
    size_t length = strlen(command);
    return (length > 0 && command[length - 1] == '&') ||
        strncmp(command, "build", 5) == 0 ||
        strncmp(command, "watch", 5) == 0;
}

static bool command_is_cd(const char *command) {
    while (*command == ' ' || *command == '\t') ++command;
    return command[0] == 'c' && command[1] == 'd' &&
        (command[2] == '\0' || command[2] == ' ' || command[2] == '\t');
}

static bool has_visible_text(const char *text, size_t length) {
    for (size_t i = 0; i < length;) {
        if ((unsigned char)text[i] == 0x1B && i + 1 < length && text[i + 1] == '[') {
            i += 2;
            while (i < length && !((unsigned char)text[i] >= 0x40 && (unsigned char)text[i] <= 0x7E)) ++i;
            if (i < length) ++i;
            continue;
        }
        if ((unsigned char)text[i] >= 32) return true;
        ++i;
    }
    return false;
}

static void finish_active_command(void) {
    if (!active_command_pending) return;
    if (!active_command_had_output) {
        const char *feedback = command_is_background(active_command)
            ? "\033[38;5;81m. RUNNING\033[0m\n"
            : "\033[32mOK\033[0m";
        terminal_feed((const unsigned char *)feedback, strlen(feedback));
        if (command_is_cd(active_command)) {
            const char *directory = terminal_current_directory();
            static const char directory_color[] = "  \033[38;5;179m";
            terminal_feed((const unsigned char *)directory_color, strlen(directory_color));
            terminal_feed((const unsigned char *)directory, strlen(directory));
            terminal_feed((const unsigned char *)"\033[0m\n", 5);
        } else if (!command_is_background(active_command)) {
            terminal_feed((const unsigned char *)"\n", 1);
        }
    }
    active_command_pending = false;
}

static void render_command_history(void) {
    for (int row = 2; row <= 13; ++row) {
        for (int col = 50; col < CONFIG_FLUXOS_TERMINAL_COLS; ++col) {
            board_vterm_draw_cell_role(row, col, ' ', false, VTERM_COLOR_TEXT);
        }
    }
    static const char hex[] = "0123456789ABCDEF";
    for (int i = 0; i < command_history_count; ++i) {
        int row = 2 + i * 2;
        char marker[3] = {
            hex[command_history[i].marker >> 4],
            hex[command_history[i].marker & 0x0F],
            '\0',
        };
        draw_board_text(row, 50, marker, VTERM_COLOR_MUTED);
        if (command_history[i].background) {
            draw_board_text(row, 53, ".", VTERM_COLOR_COMMAND);
        } else {
            draw_board_text(row, 53, "OK", VTERM_COLOR_SUCCESS);
        }
        draw_board_text(row, 56, command_history[i].command, VTERM_COLOR_TEXT);
    }
}

static int remember_command(const char *command) {
    bool background = command_is_background(command);
    bool group = command_is_group(command);

    int insert = 0;
    if (!background) {
        while (insert < command_history_count && command_history[insert].background) ++insert;
    }
    int limit = command_history_count < 5 ? command_history_count : 4;
    for (int i = limit; i > insert; --i) command_history[i] = command_history[i - 1];
    if (insert < 5) {
        command_history[insert].marker = command_marker++;
        command_history[insert].background = background;
        strlcpy(command_history[insert].command, group ? "TASK GROUP" : command,
            sizeof(command_history[insert].command));
        if (command_history_count < 5) ++command_history_count;
    } else {
        ++command_marker;
    }
    render_command_history();
    return insert < 5 ? 2 + insert * 2 : -1;
}

static void ui_animation_task(void *arg) {
    (void)arg;
    UiAnimationRequest request;
    for (;;) {
        if (xQueueReceive(ui_animation_queue, &request, portMAX_DELAY) == pdTRUE) {
            board_vterm_animate_command_ui(request.history_row, request.task_group, request.variant);
        }
    }
}

static void queue_ui_animation(int history_row, bool task_group, int variant) {
    if (!ui_animation_queue) return;
    UiAnimationRequest request = {
        .history_row = history_row,
        .task_group = task_group,
        .variant = variant,
    };
    (void)xQueueOverwrite(ui_animation_queue, &request);
}

static void request_ui_animation(int variant) {
    if (variant < 0 || variant > 3) variant = 2;
    current_animation_variant = variant;
    queue_ui_animation(last_history_row, active_command_group, current_animation_variant);
}

static int current_ui_animation(void) {
    return current_animation_variant;
}

static bool send_fluxos_command(const char *command, size_t length) {
    if (flux_sock < 0 || !command || length == 0 || length > 120) return false;
    render_active_command(command, length);
    size_t sent = 0;
    while (sent < length) {
        int n = send(flux_sock, command + sent, length - sent, 0);
        if (n <= 0) return false;
        sent += (size_t)n;
    }
    unsigned char enter = '\r';
    if (send(flux_sock, &enter, 1, 0) != 1) return false;
    int history_row = remember_command(command);
    last_history_row = history_row;
    queue_ui_animation(last_history_row, active_command_group, current_animation_variant);
    return true;
}

static bool consume_shell_prompt(const char *line, size_t length, size_t *offset) {
    static const char marker[] = "@fluxos:";
    const char *at = memchr(line, '@', length);
    if (!at) return false;
    const char *username_start = at;
    while (username_start > line) {
        unsigned char ch = (unsigned char)username_start[-1];
        if (!isalnum(ch) && ch != '_' && ch != '-') break;
        --username_start;
    }
    if (username_start == at) return false;
    size_t remaining = length - (size_t)(at - line);
    if (remaining < sizeof(marker) - 1 || memcmp(at, marker, sizeof(marker) - 1) != 0) {
        return false;
    }

    const char *path = at + sizeof(marker) - 1;
    const char *prompt = memchr(path, '>', length - (size_t)(path - line));
    if (!prompt || prompt == path) return false;

    char username[17];
    char directory[49];
    size_t username_length = (size_t)(at - username_start);
    size_t directory_length = (size_t)(prompt - path);
    if (username_length >= sizeof(username)) username_length = sizeof(username) - 1;
    if (directory_length >= sizeof(directory)) directory_length = sizeof(directory) - 1;
    memcpy(username, username_start, username_length);
    username[username_length] = '\0';
    memcpy(directory, path, directory_length);
    directory[directory_length] = '\0';
    terminal_set_shell_context(username, directory);
    if (offset) *offset = (size_t)(username_start - line);

    if (!shell_ready) {
        shell_ready = true;
        terminal_clear_region();
    }
    return true;
}

static void flush_rx_line(void) {
    if (rx_line_length == 0) {
        if (shell_ready) terminal_feed((const unsigned char *)"\n", 1);
        return;
    }
    size_t prompt_offset = 0;
    bool was_ready = shell_ready;
    if (consume_shell_prompt(rx_line, rx_line_length, &prompt_offset)) {
        if (was_ready && prompt_offset > 0) {
            active_command_had_output = active_command_had_output || has_visible_text(rx_line, prompt_offset);
            terminal_feed((const unsigned char *)rx_line, prompt_offset);
        }
        if (was_ready) finish_active_command();
    } else if (shell_ready) {
        active_command_had_output = active_command_had_output || has_visible_text(rx_line, rx_line_length);
        terminal_feed((const unsigned char *)rx_line, rx_line_length);
        terminal_feed((const unsigned char *)"\n", 1);
    }
    rx_line_length = 0;
}

static void feed_fluxos_output(const unsigned char *data, size_t length) {
    for (size_t i = 0; i < length; ++i) {
        unsigned char ch = data[i];
        if (ch == '\r') continue;
        if (ch == '\n') {
            if (suppress_prompt_line) {
                suppress_prompt_line = false;
                rx_line_length = 0;
                continue;
            }
            flush_rx_line();
            continue;
        }
        if (suppress_prompt_line) continue;
        if (rx_line_length + 1 >= sizeof(rx_line)) {
            if (shell_ready) terminal_feed((const unsigned char *)rx_line, rx_line_length);
            rx_line_length = 0;
        }
        rx_line[rx_line_length++] = (char)ch;
        if (ch == '>') {
            size_t prompt_offset = 0;
            bool was_ready = shell_ready;
            if (consume_shell_prompt(rx_line, rx_line_length, &prompt_offset)) {
                if (was_ready && prompt_offset > 0) {
                    active_command_had_output = active_command_had_output || has_visible_text(rx_line, prompt_offset);
                    terminal_feed((const unsigned char *)rx_line, prompt_offset);
                }
                if (was_ready) finish_active_command();
                rx_line_length = 0;
                suppress_prompt_line = true;
            }
        }
    }
}

static void rx_task(void *arg) {
    (void)arg;
    unsigned char buf[256];

    for (;;) {
        wifi_manager_wait_connected();
        board_vterm_status("Connecting to FluxOS");
        flux_sock = connect_fluxos();
        if (flux_sock < 0) {
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }

        actual_terminal_mode = true;
        login_sent = false;
        login_prompt_match = 0;
        shell_ready = false;
        suppress_prompt_line = false;
        rx_line_length = 0;
        terminal_set_cursor_visible(false);
        terminal_set_region(2, 0, 13, 48);
        terminal_clear_region();
        board_vterm_set_cursor(16, 1);

        for (;;) {
            int n = recv(flux_sock, buf, sizeof(buf), 0);
            if (n <= 0) {
                ESP_LOGW(TAG, "FluxOS connection closed");
                close(flux_sock);
                flux_sock = -1;
                board_vterm_status("FluxOS disconnected");
                actual_terminal_mode = false;
                break;
            }
            if (!login_sent) {
                static const char login_prompt[] = "Username:";
                for (int i = 0; i < n && !login_sent; ++i) {
                    if (buf[i] == (unsigned char)login_prompt[login_prompt_match]) {
                        if (++login_prompt_match == sizeof(login_prompt) - 1) {
                            (void)send(flux_sock, "guest\r", 6, 0);
                            login_sent = true;
                        }
                    } else {
                        login_prompt_match = buf[i] == (unsigned char)login_prompt[0] ? 1 : 0;
                    }
                }
            }
            feed_fluxos_output(buf, (size_t)n);
        }
    }
}

static void __attribute__((unused)) input_task(void *arg) {
    (void)arg;
    for (;;) {
        int key = board_vterm_read_key();
        if (key >= 0 && flux_sock >= 0) {
            unsigned char ch = (unsigned char)key;
            if (ch == '\n') ch = '\r';
            (void)send(flux_sock, &ch, 1, 0);
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

static void terminal_feed_text(const char *text) {
    terminal_feed((const unsigned char *)text, strlen(text));
}

static void terminal_preview_line(int row, int col, const char *text) {
    char buf[160];
    snprintf(buf, sizeof(buf), "\033[%d;%dH%s", row, col, text);
    terminal_feed_text(buf);
}

static void draw_workspace_frame(void) {
    char divider[2] = "|";
    char horizontal[CONFIG_FLUXOS_TERMINAL_COLS + 1];
    memset(horizontal, '-', CONFIG_FLUXOS_TERMINAL_COLS);
    horizontal[CONFIG_FLUXOS_TERMINAL_COLS] = '\0';

    terminal_preview_line(2, 1, "\033[38;5;81m EXECUTION\033[0m");
    terminal_preview_line(2, 51, "\033[38;5;183mHISTORY\033[0m");
    for (int row = 2; row <= 14; ++row) {
        terminal_preview_line(row, 50, "\033[90m");
        terminal_feed_text(divider);
        terminal_feed_text("\033[0m");
    }
    terminal_preview_line(15, 1, "\033[90m");
    terminal_feed_text(horizontal);
    terminal_feed_text("\033[0m");
}

static void render_preview(int style) {
    const char *name = board_vterm_style_name(style);

    board_vterm_set_style(style);
    terminal_feed_text("\033[2J");
    draw_workspace_frame();

    terminal_preview_line(3, 2, "\033[90mFluxOS v2.0  x86_32  semantic terminal\033[0m");
    terminal_preview_line(5, 2, "\033[38;5;78mSUCCESS\033[0m  hot reload armed");
    terminal_preview_line(6, 2, "loaded  \033[38;5;183mterminal.fx\033[0m");
    terminal_preview_line(8, 2, "watching \033[38;5;179m/home/guest/src\033[0m");
    terminal_preview_line(10, 2, "\033[38;5;81mvar\033[0m \033[38;5;183msessionId\033[0m \033[38;5;247m=\033[0m \033[38;5;222m\"flux-8054\"\033[0m");
    terminal_preview_line(12, 2, "memory  \033[38;5;210m24.8\033[0m MB free");
    terminal_preview_line(14, 2, "\033[90mUse \033[38;5;81mtask A7\033[90m to foreground or rerun\033[0m");

    terminal_preview_line(3, 51, "\033[90m#A7\033[0m \033[38;5;81m.\033[0m build");
    terminal_preview_line(5, 51, "\033[90m#3C\033[0m \033[38;5;81m.\033[0m sync");
    terminal_preview_line(7, 51, "\033[90m#08\033[0m \033[38;5;78mOK\033[0m pwd");
    terminal_preview_line(9, 51, "\033[90m#06\033[0m \033[38;5;78mOK\033[0m mem");
    terminal_preview_line(11, 51, "\033[90m#05\033[0m \033[38;5;78mOK\033[0m ls");

    terminal_preview_line(17, 2, " ");
    terminal_feed_text("\033[17;2H");

    ESP_LOGI(TAG, "workspace preview style: %s", name);
}

static void status_clock_task(void *arg) {
    (void)arg;
    wifi_manager_wait_connected();
    setenv("TZ", "CST-8", 1);
    tzset();
    esp_sntp_setoperatingmode(SNTP_OPMODE_POLL);
    esp_sntp_setservername(0, "ntp.aliyun.com");
    esp_sntp_init();

    for (;;) {
        time_t now = 0;
        struct tm local = {0};
        time(&now);
        localtime_r(&now, &local);
        char status[CONFIG_FLUXOS_TERMINAL_COLS + 1];
        memset(status, ' ', CONFIG_FLUXOS_TERMINAL_COLS);
        status[CONFIG_FLUXOS_TERMINAL_COLS] = '\0';
        char clock[24];
        if (local.tm_year >= 120) {
            snprintf(clock, sizeof(clock), "%02d:%02d:%02d",
                local.tm_hour, local.tm_min, local.tm_sec);
        } else {
            strlcpy(clock, "--:--:--", sizeof(clock));
        }
        memcpy(status, clock, strlen(clock) < 16 ? strlen(clock) : 16);
        char screen[12];
        snprintf(screen, sizeof(screen), "SCR %02d", current_screen);
        memcpy(status + 17, screen, strlen(screen));

        const char *username = terminal_current_username();
        size_t username_length = strlen(username);
        if (username_length > 15) username_length = 15;
        int username_col = CONFIG_FLUXOS_TERMINAL_COLS - (int)username_length;
        memcpy(status + username_col, username, username_length);

        const char *directory = terminal_current_directory();
        size_t directory_length = strlen(directory);
        size_t directory_space = username_col > 26 ? (size_t)(username_col - 26) : 0;
        if (directory_length > directory_space) directory_length = directory_space;
        memcpy(status + 25, directory, directory_length);
        board_vterm_status(status);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

static void request_preview_style(int style) {
    if (preview_running) requested_style = style;
    else preview_style = style;
}

static int current_preview_style(void) {
    return preview_style;
}

static void preview_task(void *arg) {
    (void)arg;

    preview_running = true;
    render_preview(preview_style);

    for (;;) {
        int remote_style = requested_style;
        if (remote_style >= 0 && remote_style < board_vterm_style_count()) {
            requested_style = -1;
            preview_style = remote_style;
            if (actual_terminal_mode) board_vterm_set_style(preview_style);
            else render_preview(preview_style);
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

void app_main(void) {
    esp_err_t nvs = nvs_flash_init();
    if (nvs == ESP_ERR_NVS_NO_FREE_PAGES || nvs == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    } else {
        ESP_ERROR_CHECK(nvs);
    }

    terminal_init(CONFIG_FLUXOS_TERMINAL_COLS, CONFIG_FLUXOS_TERMINAL_ROWS);

    WifiManagerConfig wifi = {
        .style_count = board_vterm_style_count(),
        .style_name = board_vterm_style_name,
        .style_get = current_preview_style,
        .style_select = request_preview_style,
        .live_font_bytes = BOARD_VTERM_LIVE_FONT_BYTES,
        .live_font_set = board_vterm_set_live_font,
        .color_count = VTERM_COLOR_COUNT,
        .color_name = board_vterm_color_role_name,
        .color_get = board_vterm_get_color,
        .color_set = board_vterm_set_color,
        .command_send = send_fluxos_command,
        .terminal_snapshot = terminal_snapshot,
        .animate = request_ui_animation,
        .animation_get = current_ui_animation,
        .brightness_get = board_vterm_get_brightness,
        .brightness_set = board_vterm_set_brightness,
        .status = board_vterm_status,
    };
    ESP_ERROR_CHECK(wifi_manager_start(&wifi));
    ESP_ERROR_CHECK(ble_explorer_start());
    ui_animation_queue = xQueueCreate(1, sizeof(UiAnimationRequest));
    if (ui_animation_queue) {
        xTaskCreate(ui_animation_task, "ui-animation", 4096, NULL, 3, NULL);
    }
    xTaskCreate(preview_task, "style-preview", 4096, NULL, 4, NULL);
    xTaskCreate(rx_task, "fluxos-rx", 4096, NULL, 4, NULL);
    xTaskCreate(status_clock_task, "status-clock", 3072, NULL, 3, NULL);
}
