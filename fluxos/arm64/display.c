#include "display.h"

#include "../../esp32-terminal/main/terminal_fonts_generated.h"

#define GRID_COLS 66
#define GRID_ROWS 20
#define LEFT_COLS 49
#define DIVIDER_COL 49
#define HISTORY_COL 50

typedef enum {
    COLOR_TEXT,
    COLOR_USER,
    COLOR_HOST,
    COLOR_CWD,
    COLOR_COMMAND,
    COLOR_IDENTIFIER,
    COLOR_OPTION,
    COLOR_STRING,
    COLOR_NUMBER,
    COLOR_OPERATOR,
    COLOR_SUCCESS,
    COLOR_WARNING,
    COLOR_ERROR,
    COLOR_MUTED,
    COLOR_COUNT,
} ColorRole;

static EFI_GRAPHICS_OUTPUT_PROTOCOL *graphics;
static uint32_t *framebuffer;
static uint32_t width;
static uint32_t height;
static uint32_t stride;
static uint32_t pixel_format;
static EFI_PIXEL_BITMASK pixel_masks;
static uint32_t cell_width;
static uint32_t cell_height;
static uint32_t origin_x;
static uint32_t origin_y;

static const uint32_t ROLE_RGB[COLOR_COUNT] = {
    0xDDE5E5, 0x62D0B8, 0x8CA8C9, 0xE7AE5C, 0x76C7FF, 0xD7A6E6, 0xA8D984,
    0xEBCB8B, 0xF08A90, 0x9BA7AD, 0x62D0B8, 0xE7AE5C, 0xFF6B6B, 0x77838A,
};

static uint32_t mask_shift(uint32_t mask) {
    uint32_t shift = 0;
    if (!mask) return 0;
    while ((mask & 1U) == 0) {
        mask >>= 1;
        ++shift;
    }
    return shift;
}

static uint32_t mask_width(uint32_t mask) {
    uint32_t bits = 0;
    while (mask) {
        bits += mask & 1U;
        mask >>= 1;
    }
    return bits;
}

static uint32_t scale_channel(uint32_t channel, uint32_t mask) {
    if (!mask) return 0;
    uint32_t bits = mask_width(mask);
    uint32_t maximum = bits >= 31 ? 0xFFFFFFFFU : ((1U << bits) - 1U);
    return ((channel * maximum + 127U) / 255U) << mask_shift(mask);
}

static uint32_t color(uint32_t rgb) {
    uint32_t red = (rgb >> 16) & 0xFF;
    uint32_t green = (rgb >> 8) & 0xFF;
    uint32_t blue = rgb & 0xFF;
    if (pixel_format == 0) return red | (green << 8) | (blue << 16);
    if (pixel_format == 1) return blue | (green << 8) | (red << 16);
    return scale_channel(red, pixel_masks.RedMask) |
        scale_channel(green, pixel_masks.GreenMask) |
        scale_channel(blue, pixel_masks.BlueMask);
}

static void fill_rect(int x, int y, int rect_width, int rect_height, uint32_t rgb) {
    if (!framebuffer || rect_width <= 0 || rect_height <= 0) return;
    if (x < 0) {
        rect_width += x;
        x = 0;
    }
    if (y < 0) {
        rect_height += y;
        y = 0;
    }
    if (rect_width <= 0 || rect_height <= 0) return;
    if ((uint32_t)x >= width || (uint32_t)y >= height) return;
    if ((uint32_t)(x + rect_width) > width) rect_width = (int)width - x;
    if ((uint32_t)(y + rect_height) > height) rect_height = (int)height - y;
    uint32_t packed = color(rgb);
    for (int row = 0; row < rect_height; ++row) {
        uint32_t *line = framebuffer + ((uint32_t)(y + row) * stride) + (uint32_t)x;
        for (int column = 0; column < rect_width; ++column) line[column] = packed;
    }
}

static BOOLEAN font_pixel(char character, int x, int y) {
    const TerminalFont *font = &FONT_RECURSIVE_CASUAL_ITALIC_12X24;
    unsigned char code = (unsigned char)character;
    if (code < 32 || code > 126 || x < 0 || y < 0 ||
        x >= font->width || y >= font->height) return 0;
    UINTN glyph_size = (UINTN)font->height * font->row_bytes;
    UINTN offset = (UINTN)(code - 32) * glyph_size +
        (UINTN)y * font->row_bytes + (UINTN)(x / 8);
    return (font->glyphs[offset] & (1U << (7 - (x % 8)))) != 0;
}

static void draw_cell(
    int row,
    int column,
    char character,
    BOOLEAN inverse,
    ColorRole role
) {
    if (row < 0 || row >= GRID_ROWS || column < 0 || column >= GRID_COLS) return;
    uint32_t foreground = inverse ? 0xE1E9EC : ROLE_RGB[role];
    uint32_t background = inverse ? 0x404B59 : 0x07080B;
    uint32_t packed_foreground = color(foreground);
    uint32_t packed_background = color(background);
    uint32_t start_x = origin_x + (uint32_t)column * cell_width;
    uint32_t start_y = origin_y + (uint32_t)row * cell_height;

    for (uint32_t y = 0; y < cell_height; ++y) {
        int glyph_y = (int)(y * 24U / cell_height);
        uint32_t *line = framebuffer + (start_y + y) * stride + start_x;
        for (uint32_t x = 0; x < cell_width; ++x) {
            int glyph_x = (int)(x * 12U / cell_width);
            line[x] = font_pixel(character, glyph_x, glyph_y)
                ? packed_foreground
                : packed_background;
        }
    }
}

static void draw_text(int row, int column, const char *text, ColorRole role) {
    while (*text && column < GRID_COLS) {
        draw_cell(row, column++, *text++, 0, role);
    }
}

static void draw_padded_text(
    int row,
    int column,
    int end_column,
    const char *text,
    ColorRole role,
    BOOLEAN inverse
) {
    while (column <= end_column) {
        char character = *text ? *text++ : ' ';
        draw_cell(row, column++, character, inverse, role);
    }
}

static void draw_command(int row, int column, int end_column, const char *command) {
    BOOLEAN first_token = 1;
    BOOLEAN in_token = 0;
    ColorRole token_role = COLOR_COMMAND;
    while (*command && column <= end_column) {
        char character = *command++;
        ColorRole role = COLOR_IDENTIFIER;
        if (character == '|' || character == ';' || character == '&' ||
            character == '>' || character == '=') {
            role = COLOR_OPERATOR;
            first_token = 1;
            in_token = 0;
        } else if (character == ' ' || character == '\t') {
            role = COLOR_TEXT;
            in_token = 0;
        } else if (!in_token) {
            token_role = first_token ? COLOR_COMMAND :
                (character == '-' ? COLOR_OPTION : COLOR_IDENTIFIER);
            role = token_role;
            first_token = 0;
            in_token = 1;
        } else {
            role = token_role;
        }
        draw_cell(row, column++, character == '\t' ? ' ' : character, 0, role);
    }
}

static void draw_output_line(int row, int column, const char *text) {
    BOOLEAN in_string = 0;
    BOOLEAN in_path = 0;
    BOOLEAN first_token = 1;
    BOOLEAN in_token = 0;
    ColorRole token_role = COLOR_TEXT;
    while (*text && column < LEFT_COLS - 1) {
        char character = *text++;
        ColorRole role = COLOR_TEXT;
        if (in_string) {
            role = COLOR_STRING;
            if (character == '"') in_string = 0;
        } else if (character == '"') {
            role = COLOR_STRING;
            in_string = 1;
        } else if (in_path) {
            role = COLOR_CWD;
            if (character == ' ' || character == '\t') in_path = 0;
        } else if (character == '/') {
            role = COLOR_CWD;
            in_path = 1;
        } else if ((character >= '0' && character <= '9') ||
                   (character == '.' && *text >= '0' && *text <= '9')) {
            role = COLOR_NUMBER;
        } else if (character == '=' || character == '|' || character == '&' ||
                   character == '>' || character == '<') {
            role = COLOR_OPERATOR;
        } else if (character == ' ' || character == '\t') {
            in_token = 0;
        } else if (!in_token) {
            const char *token_end = text;
            while (*token_end && *token_end != ' ' && *token_end != '\t') ++token_end;
            UINTN token_length = (UINTN)(token_end - (text - 1));
            if (token_length == 7 &&
                (text - 1)[0] == 'S' && (text - 1)[1] == 'U' &&
                (text - 1)[2] == 'C' && (text - 1)[3] == 'C' &&
                (text - 1)[4] == 'E' && (text - 1)[5] == 'S' &&
                (text - 1)[6] == 'S') {
                token_role = COLOR_SUCCESS;
            } else if (token_length == 5 &&
                       (text - 1)[0] == 'E' && (text - 1)[1] == 'R' &&
                       (text - 1)[2] == 'R' && (text - 1)[3] == 'O' &&
                       (text - 1)[4] == 'R') {
                token_role = COLOR_ERROR;
            } else {
                token_role = first_token ? COLOR_MUTED : COLOR_IDENTIFIER;
            }
            role = token_role;
            first_token = 0;
            in_token = 1;
        } else {
            role = token_role;
        }
        draw_cell(row, column++, character == '\t' ? ' ' : character, 0, role);
    }
}

static void draw_chrome(void) {
    uint32_t terminal_width = cell_width * GRID_COLS;
    uint32_t terminal_height = cell_height * GRID_ROWS;
    int pad = (int)(cell_height / 2);
    if (pad < 6) pad = 6;
    fill_rect(0, 0, (int)width, (int)height, 0x050608);
    fill_rect(
        (int)origin_x - pad + 3,
        (int)origin_y - pad + 3,
        (int)terminal_width + pad * 2,
        (int)terminal_height + pad * 2,
        0x010204
    );
    fill_rect(
        (int)origin_x - pad,
        (int)origin_y - pad,
        (int)terminal_width + pad * 2,
        (int)terminal_height + pad * 2,
        0x0A0B0F
    );
    fill_rect(
        (int)origin_x - pad,
        (int)origin_y - pad,
        (int)terminal_width + pad * 2,
        3,
        0x94AECD
    );
    fill_rect(
        (int)origin_x,
        (int)origin_y,
        (int)terminal_width,
        (int)terminal_height,
        0x07080B
    );
}

static void draw_status(const FluxUiState *state) {
    char status[GRID_COLS + 1];
    for (int index = 0; index < GRID_COLS; ++index) status[index] = ' ';
    status[GRID_COLS] = 0;
    const char *parts[] = {
        state->clock,
        state->screen,
        state->directory,
    };
    const int columns[] = {0, 17, 25};
    const int limits[] = {15, 7, 24};
    for (int part = 0; part < 3; ++part) {
        const char *text = parts[part] ? parts[part] : "";
        for (int index = 0; text[index] && index < limits[part]; ++index) {
            status[columns[part] + index] = text[index];
        }
    }
    UINTN username_length = 0;
    while (state->username && state->username[username_length]) ++username_length;
    if (username_length > 15) username_length = 15;
    int username_column = GRID_COLS - (int)username_length;
    for (UINTN index = 0; index < username_length; ++index) {
        status[username_column + (int)index] = state->username[index];
    }
    draw_padded_text(0, 0, GRID_COLS - 1, status, COLOR_TEXT, 1);
}

static void draw_workspace(const FluxUiState *state) {
    draw_text(1, 0, " EXECUTION", COLOR_COMMAND);
    if (state->active_command && state->active_command[0]) {
        draw_command(1, 11, LEFT_COLS - 1, state->active_command);
    }
    draw_text(1, HISTORY_COL, "HISTORY", COLOR_CWD);
    for (int row = 1; row <= 16; ++row) {
        draw_cell(row, DIVIDER_COL, '|', 0, COLOR_MUTED);
    }
    for (int column = 0; column < GRID_COLS; ++column) {
        draw_cell(17, column, '-', 0, COLOR_MUTED);
    }

    uint32_t output_count = state->output_count;
    if (output_count > FLUX_UI_OUTPUT_ROWS) output_count = FLUX_UI_OUTPUT_ROWS;
    for (uint32_t row = 0; row < output_count; ++row) {
        draw_output_line((int)row + 2, 1, state->output[row]);
    }

    static const char hex[] = "0123456789ABCDEF";
    uint32_t history_count = state->history_count;
    if (history_count > FLUX_UI_HISTORY_ROWS) history_count = FLUX_UI_HISTORY_ROWS;
    for (uint32_t index = 0; index < history_count; ++index) {
        int row = 2 + (int)index * 2;
        char marker[3] = {
            hex[state->history[index].marker >> 4],
            hex[state->history[index].marker & 0x0F],
            0,
        };
        draw_text(row, HISTORY_COL, marker, COLOR_MUTED);
        draw_text(
            row,
            HISTORY_COL + 3,
            state->history[index].background ? "." :
                (state->history[index].success ? "OK" : "ER"),
            state->history[index].background ? COLOR_COMMAND :
                (state->history[index].success ? COLOR_SUCCESS : COLOR_ERROR)
        );
        draw_text(row, HISTORY_COL + 6, state->history[index].command, COLOR_TEXT);
    }

    const char *input = state->input ? state->input : "";
    int column = 1;
    while (*input && column < GRID_COLS - 2) {
        draw_cell(18, column++, *input++, 0, COLOR_COMMAND);
    }
    draw_cell(18, column, '_', 0, COLOR_TEXT);
}

BOOLEAN flux_display_init(EFI_SYSTEM_TABLE *table) {
    static EFI_GUID gop_guid = {
        0x9042A9DE,
        0x23DC,
        0x4A38,
        {0x96, 0xFB, 0x7A, 0xDE, 0xD0, 0x80, 0x51, 0x6A},
    };
    if (!table || !table->BootServices ||
        !table->BootServices->LocateProtocol) return 0;
    EFI_STATUS status = table->BootServices->LocateProtocol(
        &gop_guid,
        0,
        (void **)&graphics
    );
    if (EFI_ERROR(status) || !graphics || !graphics->Mode ||
        !graphics->Mode->Info || !graphics->Mode->FrameBufferBase) return 0;

    EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *info = graphics->Mode->Info;
    if (info->PixelFormat == 3 || info->HorizontalResolution < GRID_COLS ||
        info->VerticalResolution < GRID_ROWS) return 0;
    width = info->HorizontalResolution;
    height = info->VerticalResolution;
    stride = info->PixelsPerScanLine;
    pixel_format = info->PixelFormat;
    pixel_masks = info->PixelInformation;
    framebuffer = (uint32_t *)(UINTN)graphics->Mode->FrameBufferBase;

    cell_width = width / GRID_COLS;
    cell_height = height / GRID_ROWS;
    if (!cell_width || !cell_height) return 0;
    origin_x = (width - cell_width * GRID_COLS) / 2;
    origin_y = (height - cell_height * GRID_ROWS) / 2;
    return 1;
}

BOOLEAN flux_display_available(void) {
    return framebuffer != 0;
}

void flux_display_render(const FluxUiState *state) {
    if (!framebuffer || !state) return;
    draw_chrome();
    draw_status(state);
    draw_workspace(state);
}
