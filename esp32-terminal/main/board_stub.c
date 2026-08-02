#include "board_vterm.h"

#include "esp_log.h"

static const char *TAG = "fluxos-board";

void __attribute__((weak)) board_vterm_init(int cols, int rows) {
    ESP_LOGI(TAG, "terminal surface %dx%d; add board LCD/touch hooks to render it", cols, rows);
}

void __attribute__((weak)) board_vterm_status(const char *message) {
    ESP_LOGI(TAG, "%s", message);
}

void __attribute__((weak)) board_vterm_draw_cell(int row, int col, char ch, bool inverse) {
    (void)row;
    (void)col;
    (void)ch;
    (void)inverse;
}

void __attribute__((weak)) board_vterm_animate_command_ui(int history_row, bool task_group, int variant) {
    (void)history_row;
    (void)task_group;
    (void)variant;
}

void __attribute__((weak)) board_vterm_set_cursor(int row, int col) {
    (void)row;
    (void)col;
}

int __attribute__((weak)) board_vterm_read_key(void) {
    return -1;
}
