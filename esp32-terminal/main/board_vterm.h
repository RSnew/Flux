#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BOARD_VTERM_LIVE_FONT_BYTES (95 * 24 * 2)

typedef enum {
    VTERM_COLOR_TEXT,
    VTERM_COLOR_USER,
    VTERM_COLOR_HOST,
    VTERM_COLOR_CWD,
    VTERM_COLOR_COMMAND,
    VTERM_COLOR_IDENTIFIER,
    VTERM_COLOR_OPTION,
    VTERM_COLOR_STRING,
    VTERM_COLOR_NUMBER,
    VTERM_COLOR_OPERATOR,
    VTERM_COLOR_SUCCESS,
    VTERM_COLOR_WARNING,
    VTERM_COLOR_ERROR,
    VTERM_COLOR_MUTED,
    VTERM_COLOR_COUNT,
} BoardVTermColorRole;

void board_vterm_init(int cols, int rows);
void board_vterm_status(const char *message);
void board_vterm_draw_cell(int row, int col, char ch, bool inverse);
void board_vterm_draw_cell_role(int row, int col, char ch, bool inverse, BoardVTermColorRole role);
void board_vterm_animate_command_ui(int history_row, bool task_group, int variant);
void board_vterm_set_cursor(int row, int col);
int board_vterm_read_key(void);
int board_vterm_style_count(void);
const char *board_vterm_style_name(int index);
void board_vterm_set_style(int index);
bool board_vterm_set_live_font(const char *name, const uint8_t *glyphs, size_t length);
const char *board_vterm_color_role_name(int role);
uint32_t board_vterm_get_color(int role);
bool board_vterm_set_color(int role, uint32_t rgb888);
void board_vterm_set_brightness(int percent);
int board_vterm_get_brightness(void);
bool board_vterm_read_touch(int *x, int *y);
