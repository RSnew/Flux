#include "board_vterm.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/ledc.h"
#include "esp_check.h"
#include "esp_err.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_rgb.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "terminal_fonts_generated.h"

#define LCD_H_RES 800
#define LCD_V_RES 480
#define CELL_W 12
#define CELL_H 24
#define MAX_COLS (LCD_H_RES / CELL_W)
#define MAX_ROWS (LCD_V_RES / CELL_H)

#define RGB565(r, g, b) (uint16_t)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3))

typedef enum {
    FONT_BLOCK,
    FONT_THIN,
    FONT_SCANLINE,
    FONT_DOT,
    FONT_BOLD_X,
} FontMode;

typedef struct {
    const char *name;
    const TerminalFont *font;
    uint16_t frame;
    uint16_t panel;
    uint16_t bg;
    uint16_t fg;
    uint16_t status;
    uint16_t status_fg;
    uint16_t accent;
    uint16_t shadow;
    uint8_t scale_x;
    uint8_t scale_y;
    uint8_t offset_x;
    uint8_t offset_y;
    uint8_t draw_w;
    uint8_t draw_h;
    FontMode mode;
} TerminalStyle;

#define PREVIEW_STYLE(label, font_ref, ox, oy, width, height, font_mode) \
    { \
        .name = label, \
        .font = font_ref, \
        .frame = RGB565(5, 6, 8), \
        .panel = RGB565(10, 11, 15), \
        .bg = RGB565(7, 8, 11), \
        .fg = RGB565(215, 226, 229), \
        .status = RGB565(64, 75, 89), \
        .status_fg = RGB565(225, 233, 236), \
        .accent = RGB565(148, 174, 205), \
        .shadow = RGB565(1, 2, 4), \
        .scale_x = 1, \
        .scale_y = 1, \
        .offset_x = ox, \
        .offset_y = oy, \
        .draw_w = width, \
        .draw_h = height, \
        .mode = font_mode, \
    }

static char s_live_font_name[49] = "Live Font";
static uint8_t s_live_font_data[BOARD_VTERM_LIVE_FONT_BYTES];
static TerminalFont s_live_font = {
    .name = s_live_font_name,
    .width = 12,
    .height = 24,
    .row_bytes = 2,
    .glyphs = s_live_font_data,
};

static const TerminalStyle STYLES[] = {
    PREVIEW_STYLE("Radon Regular", &FONT_RADON_REGULAR_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Radon Light", &FONT_RADON_LIGHT_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Radon Italic", &FONT_RADON_ITALIC_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Radon Medium Italic", &FONT_RADON_MEDIUM_ITALIC_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Victor Regular", &FONT_VICTOR_REGULAR_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Victor Italic", &FONT_VICTOR_ITALIC_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Victor Oblique", &FONT_VICTOR_OBLIQUE_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Recursive Casual", &FONT_RECURSIVE_CASUAL_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Recursive Casual Italic", &FONT_RECURSIVE_CASUAL_ITALIC_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE("Recursive Linear Italic", &FONT_RECURSIVE_LINEAR_ITALIC_12X24, 0, 0, 0, 0, FONT_BLOCK),
    PREVIEW_STYLE(s_live_font_name, &s_live_font, 0, 0, 0, 0, FONT_BLOCK),
};

#undef PREVIEW_STYLE
#define STYLE_COUNT ((int)(sizeof(STYLES) / sizeof(STYLES[0])))

#define LCD_BL_GPIO 2
#define LCD_BL_PWM_FREQ_HZ 20000
#define LCD_BL_PWM_MAX 1023

#define I2C_SDA_GPIO 19
#define I2C_SCL_GPIO 20
#define I2C_FREQ_HZ 400000
#define I2C_TIMEOUT_MS 100

#define CH422G_WR_SET_ADDR (0x48 >> 1)
#define CH422G_WR_OC_ADDR (0x46 >> 1)
#define CH422G_WR_IO_ADDR (0x70 >> 1)
#define CH422G_IO_LCD_BL 2
#define CH422G_IO_LCD_RST 3

#define GT911_ADDR_A 0x5D
#define GT911_ADDR_B 0x14
#define GT911_COMMAND_REG 0x8040
#define GT911_STATUS_REG 0x814E
#define GT911_POINT1_REG 0x8150

static const char *TAG = "fluxos-board-lcd";
static esp_lcd_panel_handle_t s_panel;
static SemaphoreHandle_t s_lcd_lock;
static i2c_master_bus_handle_t s_i2c_bus;
static i2c_master_dev_handle_t s_ch422_wr_set;
static i2c_master_dev_handle_t s_ch422_wr_oc;
static i2c_master_dev_handle_t s_ch422_wr_io;
static i2c_master_dev_handle_t s_gt911;
static bool s_ready;
static bool s_backlight_ready;
static int s_brightness = 35;
static int s_cols;
static int s_rows;
static int s_origin_x;
static int s_origin_y;
static int s_style_index;
static int s_cursor_row = -1;
static int s_cursor_col = -1;
static char s_shadow[MAX_ROWS][MAX_COLS];
static bool s_shadow_inverse[MAX_ROWS][MAX_COLS];
static uint8_t s_shadow_role[MAX_ROWS][MAX_COLS];

static const char *COLOR_ROLE_NAMES[VTERM_COLOR_COUNT] = {
    "Text", "User", "Host", "Current directory", "Command", "Identifier", "Option",
    "String", "Number", "Operator", "Success", "Warning", "Error", "Muted",
};

static uint32_t s_role_rgb[VTERM_COLOR_COUNT] = {
    0xDDE5E5, 0x62D0B8, 0x8CA8C9, 0xE7AE5C, 0x76C7FF, 0xD7A6E6, 0xA8D984,
    0xEBCB8B, 0xF08A90, 0x9BA7AD, 0x62D0B8, 0xE7AE5C, 0xFF6B6B, 0x77838A,
};

static uint16_t role_rgb565(BoardVTermColorRole role) {
    if (role < 0 || role >= VTERM_COLOR_COUNT) role = VTERM_COLOR_TEXT;
    uint32_t color = s_role_rgb[role];
    return RGB565((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF);
}

static const TerminalStyle *current_style(void) {
    if (s_style_index < 0 || s_style_index >= STYLE_COUNT) {
        s_style_index = 0;
    }
    return &STYLES[s_style_index];
}

static esp_err_t lcd_backlight_init(void) {
    ledc_timer_config_t timer = {
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .duty_resolution = LEDC_TIMER_10_BIT,
        .timer_num = LEDC_TIMER_0,
        .freq_hz = LCD_BL_PWM_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_RETURN_ON_ERROR(ledc_timer_config(&timer), TAG, "configure backlight PWM timer");

    ledc_channel_config_t channel = {
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .channel = LEDC_CHANNEL_0,
        .timer_sel = LEDC_TIMER_0,
        .gpio_num = LCD_BL_GPIO,
        .duty = 0,
        .hpoint = 0,
    };
    ESP_RETURN_ON_ERROR(ledc_channel_config(&channel), TAG, "configure backlight PWM channel");
    s_backlight_ready = true;
    return ESP_OK;
}

static const uint8_t DIGITS[10][7] = {
    {0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E},
    {0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E},
    {0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F},
    {0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E},
    {0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02},
    {0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E},
    {0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E},
    {0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08},
    {0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E},
    {0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x1C},
};

static const uint8_t LETTERS[26][7] = {
    {0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11},
    {0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E},
    {0x0F, 0x10, 0x10, 0x10, 0x10, 0x10, 0x0F},
    {0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E},
    {0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F},
    {0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10},
    {0x0F, 0x10, 0x10, 0x17, 0x11, 0x11, 0x0E},
    {0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11},
    {0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E},
    {0x01, 0x01, 0x01, 0x01, 0x11, 0x11, 0x0E},
    {0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11},
    {0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F},
    {0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11},
    {0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11},
    {0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E},
    {0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10},
    {0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D},
    {0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11},
    {0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E},
    {0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04},
    {0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E},
    {0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04},
    {0x11, 0x11, 0x11, 0x15, 0x15, 0x15, 0x0A},
    {0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11},
    {0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04},
    {0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F},
};

static const uint8_t LOWER[26][7] = {
    {0x00, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F},
    {0x10, 0x10, 0x16, 0x19, 0x11, 0x11, 0x1E},
    {0x00, 0x00, 0x0E, 0x10, 0x10, 0x11, 0x0E},
    {0x01, 0x01, 0x0D, 0x13, 0x11, 0x11, 0x0F},
    {0x00, 0x00, 0x0E, 0x11, 0x1F, 0x10, 0x0E},
    {0x06, 0x08, 0x08, 0x1E, 0x08, 0x08, 0x08},
    {0x00, 0x00, 0x0F, 0x11, 0x0F, 0x01, 0x0E},
    {0x10, 0x10, 0x16, 0x19, 0x11, 0x11, 0x11},
    {0x04, 0x00, 0x0C, 0x04, 0x04, 0x04, 0x0E},
    {0x02, 0x00, 0x06, 0x02, 0x02, 0x12, 0x0C},
    {0x10, 0x10, 0x12, 0x14, 0x18, 0x14, 0x12},
    {0x0C, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E},
    {0x00, 0x00, 0x1A, 0x15, 0x15, 0x15, 0x15},
    {0x00, 0x00, 0x16, 0x19, 0x11, 0x11, 0x11},
    {0x00, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E},
    {0x00, 0x00, 0x1E, 0x11, 0x1E, 0x10, 0x10},
    {0x00, 0x00, 0x0F, 0x11, 0x0F, 0x01, 0x01},
    {0x00, 0x00, 0x16, 0x19, 0x10, 0x10, 0x10},
    {0x00, 0x00, 0x0F, 0x10, 0x0E, 0x01, 0x1E},
    {0x08, 0x08, 0x1E, 0x08, 0x08, 0x09, 0x06},
    {0x00, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D},
    {0x00, 0x00, 0x11, 0x11, 0x11, 0x0A, 0x04},
    {0x00, 0x00, 0x11, 0x15, 0x15, 0x15, 0x0A},
    {0x00, 0x00, 0x11, 0x0A, 0x04, 0x0A, 0x11},
    {0x00, 0x00, 0x11, 0x11, 0x0F, 0x01, 0x0E},
    {0x00, 0x00, 0x1F, 0x02, 0x04, 0x08, 0x1F},
};

static const uint8_t GLYPH_SPACE[7] = {0, 0, 0, 0, 0, 0, 0};
static const uint8_t GLYPH_DASH[7] = {0, 0, 0, 0x1F, 0, 0, 0};
static const uint8_t GLYPH_UNDERSCORE[7] = {0, 0, 0, 0, 0, 0, 0x1F};
static const uint8_t GLYPH_COLON[7] = {0, 0x04, 0x04, 0, 0x04, 0x04, 0};
static const uint8_t GLYPH_SEMI[7] = {0, 0x04, 0x04, 0, 0x04, 0x04, 0x08};
static const uint8_t GLYPH_DOT[7] = {0, 0, 0, 0, 0, 0x04, 0x04};
static const uint8_t GLYPH_COMMA[7] = {0, 0, 0, 0, 0x04, 0x04, 0x08};
static const uint8_t GLYPH_SLASH[7] = {0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10};
static const uint8_t GLYPH_BACKSLASH[7] = {0x10, 0x08, 0x08, 0x04, 0x02, 0x02, 0x01};
static const uint8_t GLYPH_GT[7] = {0x10, 0x08, 0x04, 0x02, 0x04, 0x08, 0x10};
static const uint8_t GLYPH_LT[7] = {0x01, 0x02, 0x04, 0x08, 0x04, 0x02, 0x01};
static const uint8_t GLYPH_EQ[7] = {0, 0x1F, 0, 0x1F, 0, 0, 0};
static const uint8_t GLYPH_PLUS[7] = {0, 0x04, 0x04, 0x1F, 0x04, 0x04, 0};
static const uint8_t GLYPH_BANG[7] = {0x04, 0x04, 0x04, 0x04, 0x04, 0, 0x04};
static const uint8_t GLYPH_QUESTION[7] = {0x0E, 0x11, 0x01, 0x02, 0x04, 0, 0x04};
static const uint8_t GLYPH_LPAREN[7] = {0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02};
static const uint8_t GLYPH_RPAREN[7] = {0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08};
static const uint8_t GLYPH_LBRACKET[7] = {0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E};
static const uint8_t GLYPH_RBRACKET[7] = {0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E};
static const uint8_t GLYPH_HASH[7] = {0x0A, 0x1F, 0x0A, 0x0A, 0x1F, 0x0A, 0x0A};
static const uint8_t GLYPH_DOLLAR[7] = {0x04, 0x0F, 0x14, 0x0E, 0x05, 0x1E, 0x04};
static const uint8_t GLYPH_PERCENT[7] = {0x19, 0x1A, 0x02, 0x04, 0x08, 0x0B, 0x13};
static const uint8_t GLYPH_QUOTE[7] = {0x0A, 0x0A, 0, 0, 0, 0, 0};
static const uint8_t GLYPH_APOSTROPHE[7] = {0x04, 0x04, 0x08, 0, 0, 0, 0};
static const uint8_t GLYPH_AT[7] = {0x0E, 0x11, 0x17, 0x15, 0x17, 0x10, 0x0E};
static const uint8_t GLYPH_PIPE[7] = {0x04, 0x04, 0x04, 0, 0x04, 0x04, 0x04};
static const uint8_t GLYPH_TILDE[7] = {0, 0, 0x08, 0x15, 0x02, 0, 0};

static const uint8_t *glyph_for(char ch) __attribute__((unused));
static const uint8_t *glyph_for(char ch) {
    unsigned char c = (unsigned char)ch;
    if (c >= '0' && c <= '9') return DIGITS[c - '0'];
    if (c >= 'A' && c <= 'Z') return LETTERS[c - 'A'];
    if (c >= 'a' && c <= 'z') return LOWER[c - 'a'];

    switch (c) {
    case ' ': return GLYPH_SPACE;
    case '-': return GLYPH_DASH;
    case '_': return GLYPH_UNDERSCORE;
    case ':': return GLYPH_COLON;
    case ';': return GLYPH_SEMI;
    case '.': return GLYPH_DOT;
    case ',': return GLYPH_COMMA;
    case '/': return GLYPH_SLASH;
    case '\\': return GLYPH_BACKSLASH;
    case '>': return GLYPH_GT;
    case '<': return GLYPH_LT;
    case '=': return GLYPH_EQ;
    case '+': return GLYPH_PLUS;
    case '!': return GLYPH_BANG;
    case '?': return GLYPH_QUESTION;
    case '(': return GLYPH_LPAREN;
    case ')': return GLYPH_RPAREN;
    case '[': return GLYPH_LBRACKET;
    case ']': return GLYPH_RBRACKET;
    case '#': return GLYPH_HASH;
    case '$': return GLYPH_DOLLAR;
    case '%': return GLYPH_PERCENT;
    case '"': return GLYPH_QUOTE;
    case '\'': return GLYPH_APOSTROPHE;
    case '@': return GLYPH_AT;
    case '|': return GLYPH_PIPE;
    case '~': return GLYPH_TILDE;
    default: return GLYPH_QUESTION;
    }
}

static esp_err_t ch422g_add_device(uint8_t address, i2c_master_dev_handle_t *out) {
    i2c_device_config_t dev_config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = address,
        .scl_speed_hz = I2C_FREQ_HZ,
    };
    return i2c_master_bus_add_device(s_i2c_bus, &dev_config, out);
}

static esp_err_t ch422g_write(i2c_master_dev_handle_t dev, uint8_t value) {
    return i2c_master_transmit(dev, &value, sizeof(value), I2C_TIMEOUT_MS);
}

static esp_err_t ch422g_init(void) {
    i2c_master_bus_config_t bus_config = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = I2C_SDA_GPIO,
        .scl_io_num = I2C_SCL_GPIO,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    ESP_RETURN_ON_ERROR(i2c_new_master_bus(&bus_config, &s_i2c_bus), TAG, "init I2C bus");
    ESP_RETURN_ON_ERROR(ch422g_add_device(CH422G_WR_SET_ADDR, &s_ch422_wr_set), TAG, "add CH422G WR_SET");
    ESP_RETURN_ON_ERROR(ch422g_add_device(CH422G_WR_OC_ADDR, &s_ch422_wr_oc), TAG, "add CH422G WR_OC");
    ESP_RETURN_ON_ERROR(ch422g_add_device(CH422G_WR_IO_ADDR, &s_ch422_wr_io), TAG, "add CH422G WR_IO");

    ESP_RETURN_ON_ERROR(ch422g_write(s_ch422_wr_set, 0x01), TAG, "enable CH422G outputs");
    ESP_RETURN_ON_ERROR(ch422g_write(s_ch422_wr_oc, 0x0F), TAG, "set CH422G OC outputs");
    ESP_RETURN_ON_ERROR(ch422g_write(s_ch422_wr_io, 0xFF), TAG, "set CH422G IO outputs high");

    uint8_t io = (uint8_t)(0xFF & ~(1 << CH422G_IO_LCD_RST));
    ESP_RETURN_ON_ERROR(ch422g_write(s_ch422_wr_io, io), TAG, "LCD reset low");
    vTaskDelay(pdMS_TO_TICKS(10));
    io = (uint8_t)(io | (1 << CH422G_IO_LCD_RST) | (1 << CH422G_IO_LCD_BL));
    ESP_RETURN_ON_ERROR(ch422g_write(s_ch422_wr_io, io), TAG, "LCD reset/backlight high");
    vTaskDelay(pdMS_TO_TICKS(100));

    return ESP_OK;
}

static void i2c_scan_bus(void) {
    if (!s_i2c_bus) return;

    char line[128];
    int used = snprintf(line, sizeof(line), "I2C scan:");
    for (uint8_t address = 0x08; address < 0x78; ++address) {
        if (i2c_master_probe(s_i2c_bus, address, I2C_TIMEOUT_MS) == ESP_OK) {
            used += snprintf(line + used, sizeof(line) - used, " 0x%02x", address);
            if (used >= (int)sizeof(line)) break;
        }
    }
    ESP_LOGI(TAG, "%s", line);
}

static esp_err_t gt911_add_device(uint8_t address, i2c_master_dev_handle_t *out) {
    i2c_device_config_t dev_config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = address,
        .scl_speed_hz = I2C_FREQ_HZ,
    };
    return i2c_master_bus_add_device(s_i2c_bus, &dev_config, out);
}

static esp_err_t gt911_read_reg(uint16_t reg, uint8_t *data, size_t len) {
    if (!s_gt911) return ESP_ERR_INVALID_STATE;
    uint8_t addr[2] = {(uint8_t)(reg >> 8), (uint8_t)(reg & 0xFF)};
    return i2c_master_transmit_receive(s_gt911, addr, sizeof(addr), data, len, I2C_TIMEOUT_MS);
}

static esp_err_t gt911_write_u8(uint16_t reg, uint8_t value) {
    if (!s_gt911) return ESP_ERR_INVALID_STATE;
    uint8_t data[3] = {(uint8_t)(reg >> 8), (uint8_t)(reg & 0xFF), value};
    return i2c_master_transmit(s_gt911, data, sizeof(data), I2C_TIMEOUT_MS);
}

static esp_err_t gt911_init(void) {
    if (!s_i2c_bus) return ESP_ERR_INVALID_STATE;

    const uint8_t addresses[] = {GT911_ADDR_A, GT911_ADDR_B};
    for (size_t i = 0; i < sizeof(addresses); ++i) {
        uint8_t address = addresses[i];
        if (i2c_master_probe(s_i2c_bus, address, I2C_TIMEOUT_MS) != ESP_OK) {
            continue;
        }

        i2c_master_dev_handle_t dev = NULL;
        ESP_RETURN_ON_ERROR(gt911_add_device(address, &dev), TAG, "add GT911");
        s_gt911 = dev;

        uint8_t product[4] = {0};
        esp_err_t err = gt911_read_reg(0x8140, product, sizeof(product));
        if (err == ESP_OK) {
            ESP_LOGI(TAG, "GT911 touch at 0x%02x id %.4s", address, (char *)product);
        } else {
            ESP_LOGW(TAG, "GT911 product id read failed at 0x%02x: %s", address, esp_err_to_name(err));
        }
        (void)gt911_write_u8(GT911_COMMAND_REG, 0);
        (void)gt911_write_u8(GT911_STATUS_REG, 0);
        return ESP_OK;
    }

    return ESP_ERR_NOT_FOUND;
}

static void lcd_draw_bitmap(int x0, int y0, int x1, int y1, const uint16_t *pixels) {
    if (!s_ready || !s_panel) return;
    if (s_lcd_lock) xSemaphoreTake(s_lcd_lock, portMAX_DELAY);
    esp_err_t err = esp_lcd_panel_draw_bitmap(s_panel, x0, y0, x1, y1, pixels);
    if (s_lcd_lock) xSemaphoreGive(s_lcd_lock);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "draw bitmap failed: %s", esp_err_to_name(err));
    }
}

static void lcd_fill_rect(int x, int y, int w, int h, uint16_t color) {
    if (w <= 0 || h <= 0) return;
    static uint16_t line[LCD_H_RES];
    if (w > LCD_H_RES) w = LCD_H_RES;
    for (int i = 0; i < w; ++i) {
        line[i] = color;
    }
    for (int row = 0; row < h; ++row) {
        lcd_draw_bitmap(x, y + row, x + w, y + row + 1, line);
    }
}

static void lcd_fill_box(int x, int y, int w, int h, uint16_t color) {
    if (x < 0) {
        w += x;
        x = 0;
    }
    if (y < 0) {
        h += y;
        y = 0;
    }
    if (x + w > LCD_H_RES) w = LCD_H_RES - x;
    if (y + h > LCD_V_RES) h = LCD_V_RES - y;
    lcd_fill_rect(x, y, w, h, color);
}

static void lcd_draw_chrome(void) {
    const TerminalStyle *style = current_style();
    int terminal_w = s_cols * CELL_W;
    int terminal_h = s_rows * CELL_H;
    int panel_x = s_origin_x - 10;
    int panel_y = s_origin_y - 10;
    int panel_w = terminal_w + 20;
    int panel_h = terminal_h + 20;

    lcd_fill_rect(0, 0, LCD_H_RES, LCD_V_RES, style->frame);
    lcd_fill_box(panel_x + 3, panel_y + 3, panel_w, panel_h, style->shadow);
    lcd_fill_box(panel_x, panel_y, panel_w, panel_h, style->panel);
    lcd_fill_box(panel_x, panel_y, panel_w, 3, style->accent);
    lcd_fill_box(s_origin_x, s_origin_y, terminal_w, terminal_h, style->bg);
}

static bool font_pixel(const TerminalFont *font, char ch, int x, int y) {
    if (!font || x < 0 || y < 0 || x >= font->width || y >= font->height) {
        return false;
    }

    unsigned char c = (unsigned char)ch;
    if (c < 32 || c > 126) c = '?';
    size_t glyph_size = (size_t)font->height * font->row_bytes;
    size_t glyph_offset = (size_t)(c - 32) * glyph_size;
    size_t byte_offset = glyph_offset + (size_t)y * font->row_bytes + (size_t)(x / 8);
    uint8_t value = font->glyphs[byte_offset];
    return (value & (1 << (7 - (x % 8)))) != 0;
}

static void draw_cell_offset_internal(
    int row, int col, char ch, bool inverse, BoardVTermColorRole role,
    int glyph_offset_x, int glyph_offset_y
) {
    if (!s_ready || row < 0 || col < 0 || row >= s_rows || col >= s_cols) return;

    const TerminalStyle *style = current_style();
    const TerminalFont *font = style->font;
    uint16_t fg = inverse ? style->status_fg : role_rgb565(role);
    uint16_t bg = inverse ? style->status : style->bg;
    uint16_t pixels[CELL_W * CELL_H];
    int draw_w = style->draw_w ? style->draw_w : font->width * style->scale_x;
    int draw_h = style->draw_h ? style->draw_h : font->height * style->scale_y;

    for (int y = 0; y < CELL_H; ++y) {
        for (int x = 0; x < CELL_W; ++x) {
            bool on = false;
            int local_x = x - style->offset_x - glyph_offset_x;
            int local_y = y - style->offset_y - glyph_offset_y;
            int gx = local_x >= 0 && local_x < draw_w ? local_x * font->width / draw_w : -1;
            int gy = local_y >= 0 && local_y < draw_h ? local_y * font->height / draw_h : -1;
            int phase_x = local_x >= 0 ? local_x % style->scale_x : 0;
            int phase_y = local_y >= 0 ? local_y % style->scale_y : 0;
            bool glyph_on = font_pixel(font, ch, gx, gy);
            if (style->mode == FONT_BOLD_X) {
                glyph_on = glyph_on || font_pixel(font, ch, gx - 1, gy);
            }
            if (glyph_on) {
                on = true;
                if (on && style->mode == FONT_SCANLINE && phase_y == 0) {
                    on = false;
                } else if (on && style->mode == FONT_DOT) {
                    on = phase_x == 0 && phase_y == 0;
                }
            }
            pixels[(y * CELL_W) + x] = on ? fg : bg;
        }
    }

    int px = s_origin_x + (col * CELL_W);
    int py = s_origin_y + (row * CELL_H);
    lcd_draw_bitmap(px, py, px + CELL_W, py + CELL_H, pixels);
}

static void draw_cell_internal(int row, int col, char ch, bool inverse, BoardVTermColorRole role) {
    draw_cell_offset_internal(row, col, ch, inverse, role, 0, 0);
}

static esp_err_t lcd_init_panel(void) {
    esp_lcd_rgb_panel_config_t panel_config = {
        .clk_src = LCD_CLK_SRC_DEFAULT,
        .data_width = 16,
        .in_color_format = LCD_COLOR_FMT_RGB565,
        .out_color_format = LCD_COLOR_FMT_RGB565,
        .dma_burst_size = 64,
        .num_fbs = 1,
        .bounce_buffer_size_px = LCD_H_RES * 10,
        .disp_gpio_num = -1,
        .pclk_gpio_num = 42,
        .vsync_gpio_num = 41,
        .hsync_gpio_num = 39,
        .de_gpio_num = 40,
        .data_gpio_nums = {
            45, 48, 47, 21, 14,
            5, 6, 7, 15, 16, 4,
            8, 3, 46, 9, 1,
        },
        .timings = {
            .pclk_hz = 14 * 1000 * 1000,
            .h_res = LCD_H_RES,
            .v_res = LCD_V_RES,
            .hsync_pulse_width = 4,
            .hsync_back_porch = 8,
            .hsync_front_porch = 8,
            .vsync_pulse_width = 4,
            .vsync_back_porch = 8,
            .vsync_front_porch = 8,
            .flags.pclk_active_neg = true,
        },
        .flags.fb_in_psram = true,
    };

    ESP_RETURN_ON_ERROR(esp_lcd_new_rgb_panel(&panel_config, &s_panel), TAG, "new RGB panel");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_reset(s_panel), TAG, "reset RGB panel");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_init(s_panel), TAG, "init RGB panel");
    esp_err_t display_on = esp_lcd_panel_disp_on_off(s_panel, true);
    if (display_on != ESP_OK && display_on != ESP_ERR_NOT_SUPPORTED) {
        return display_on;
    }

    return ESP_OK;
}

void board_vterm_init(int cols, int rows) {
    memcpy(s_live_font_data, FONT_RECURSIVE_CASUAL_ITALIC_12X24.glyphs, sizeof(s_live_font_data));
    s_cols = cols < MAX_COLS ? cols : MAX_COLS;
    s_rows = rows < MAX_ROWS ? rows : MAX_ROWS;
    if (s_cols <= 0) s_cols = MAX_COLS;
    if (s_rows <= 0) s_rows = MAX_ROWS;
    s_origin_x = (LCD_H_RES - (s_cols * CELL_W)) / 2;
    s_origin_y = (LCD_V_RES - (s_rows * CELL_H)) / 2;
    if (s_origin_x < 0) s_origin_x = 0;
    if (s_origin_y < 0) s_origin_y = 0;
    memset(s_shadow, ' ', sizeof(s_shadow));
    memset(s_shadow_inverse, 0, sizeof(s_shadow_inverse));
    memset(s_shadow_role, VTERM_COLOR_TEXT, sizeof(s_shadow_role));
    s_lcd_lock = xSemaphoreCreateMutex();

    int flags = fcntl(fileno(stdin), F_GETFL, 0);
    if (flags >= 0) {
        fcntl(fileno(stdin), F_SETFL, flags | O_NONBLOCK);
    }

    esp_err_t err = ch422g_init();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "CH422G init failed: %s; continuing with RGB panel only", esp_err_to_name(err));
        i2c_scan_bus();
    }

    err = gt911_init();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "GT911 touch init failed: %s", esp_err_to_name(err));
    }

    err = lcd_init_panel();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "LCD init failed: %s", esp_err_to_name(err));
        return;
    }

    s_ready = true;
    lcd_draw_chrome();
    err = lcd_backlight_init();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "backlight PWM init failed: %s", esp_err_to_name(err));
    } else {
        board_vterm_set_brightness(s_brightness);
    }
    ESP_LOGI(
        TAG,
        "Sunton/Guition ESP32-8048S043 LCD terminal surface %dx%d at %d,%d",
        s_cols,
        s_rows,
        s_origin_x,
        s_origin_y
    );
}

void board_vterm_set_brightness(int percent) {
    if (percent < 0) percent = 0;
    if (percent > 100) percent = 100;
    s_brightness = percent;
    if (!s_backlight_ready) return;

    uint32_t duty = (LCD_BL_PWM_MAX * (uint32_t)percent + 50) / 100;
    esp_err_t err = ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, duty);
    if (err == ESP_OK) err = ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "set backlight to %d%% failed: %s", percent, esp_err_to_name(err));
        return;
    }
    ESP_LOGI(TAG, "backlight %d%%", percent);
}

int board_vterm_get_brightness(void) {
    return s_brightness;
}

static void redraw_all_cells(void) {
    if (!s_ready) return;

    lcd_draw_chrome();
    for (int row = 0; row < s_rows; ++row) {
        for (int col = 0; col < s_cols; ++col) {
            bool inverse = s_shadow_inverse[row][col];
            if (row == s_cursor_row && col == s_cursor_col) {
                inverse = !inverse;
            }
            draw_cell_internal(
                row, col, s_shadow[row][col], inverse,
                (BoardVTermColorRole)s_shadow_role[row][col]
            );
        }
        vTaskDelay(1);
    }
}

int board_vterm_style_count(void) {
    return STYLE_COUNT;
}

const char *board_vterm_style_name(int index) {
    if (index < 0 || index >= STYLE_COUNT) return "Unknown";
    return STYLES[index].name;
}

void board_vterm_set_style(int index) {
    if (STYLE_COUNT <= 0) return;
    while (index < 0) index += STYLE_COUNT;
    index %= STYLE_COUNT;
    if (index == s_style_index && s_ready) return;

    s_style_index = index;
    ESP_LOGI(TAG, "terminal style %d/%d: %s", s_style_index + 1, STYLE_COUNT, STYLES[s_style_index].name);
    redraw_all_cells();
}

bool board_vterm_set_live_font(const char *name, const uint8_t *glyphs, size_t length) {
    if (!name || !glyphs || length != sizeof(s_live_font_data)) return false;

    strlcpy(s_live_font_name, name, sizeof(s_live_font_name));
    memcpy(s_live_font_data, glyphs, sizeof(s_live_font_data));
    ESP_LOGI(TAG, "loaded live font: %s", s_live_font_name);
    if (s_style_index == STYLE_COUNT - 1) redraw_all_cells();
    return true;
}

const char *board_vterm_color_role_name(int role) {
    if (role < 0 || role >= VTERM_COLOR_COUNT) return "Unknown";
    return COLOR_ROLE_NAMES[role];
}

uint32_t board_vterm_get_color(int role) {
    if (role < 0 || role >= VTERM_COLOR_COUNT) return 0;
    return s_role_rgb[role];
}

bool board_vterm_set_color(int role, uint32_t rgb888) {
    if (role < 0 || role >= VTERM_COLOR_COUNT || rgb888 > 0xFFFFFF) return false;
    s_role_rgb[role] = rgb888;
    redraw_all_cells();
    return true;
}

void board_vterm_status(const char *message) {
    ESP_LOGI(TAG, "%s", message ? message : "");
    if (!s_ready || !message) return;

    for (int col = 0; col < s_cols; ++col) {
        char ch = message[col] ? message[col] : ' ';
        s_shadow[0][col] = ch;
        s_shadow_inverse[0][col] = true;
        s_shadow_role[0][col] = VTERM_COLOR_TEXT;
        draw_cell_internal(0, col, ch, true, VTERM_COLOR_TEXT);
        if (!message[col]) {
            for (++col; col < s_cols; ++col) {
                s_shadow[0][col] = ' ';
                s_shadow_inverse[0][col] = true;
                s_shadow_role[0][col] = VTERM_COLOR_TEXT;
                draw_cell_internal(0, col, ' ', true, VTERM_COLOR_TEXT);
            }
            break;
        }
    }
}

void board_vterm_draw_cell(int row, int col, char ch, bool inverse) {
    board_vterm_draw_cell_role(row, col, ch, inverse, VTERM_COLOR_TEXT);
}

void board_vterm_draw_cell_role(int row, int col, char ch, bool inverse, BoardVTermColorRole role) {
    if (!s_ready || row < 0 || col < 0 || row >= s_rows || col >= s_cols) return;
    if (role < 0 || role >= VTERM_COLOR_COUNT) role = VTERM_COLOR_TEXT;
    s_shadow[row][col] = ch;
    s_shadow_inverse[row][col] = inverse;
    s_shadow_role[row][col] = (uint8_t)role;
    if (row == s_cursor_row && col == s_cursor_col) {
        inverse = !inverse;
    }
    draw_cell_internal(row, col, ch, inverse, role);
}

static void draw_shadow_cell_offset(int row, int col, int glyph_offset_x, int glyph_offset_y) {
    if (row < 0 || col < 0 || row >= s_rows || col >= s_cols) return;
    bool inverse = s_shadow_inverse[row][col];
    if (row == s_cursor_row && col == s_cursor_col) inverse = !inverse;
    draw_cell_offset_internal(
        row, col, s_shadow[row][col], inverse,
        (BoardVTermColorRole)s_shadow_role[row][col], glyph_offset_x, glyph_offset_y
    );
}

static void animation_blank_segment(int row, int left, int right) {
    if (row < 0 || row >= s_rows) return;
    if (left < 0) left = 0;
    if (right >= s_cols) right = s_cols - 1;
    for (int col = left; col <= right; ++col) {
        if (s_shadow[row][col] == ' ') continue;
        draw_cell_offset_internal(row, col, ' ', s_shadow_inverse[row][col], VTERM_COLOR_TEXT, 0, 0);
    }
}

static int animation_count_segment(int row, int left, int right) {
    if (row < 0 || row >= s_rows) return 0;
    if (left < 0) left = 0;
    if (right >= s_cols) right = s_cols - 1;
    int count = 0;
    for (int col = left; col <= right; ++col) count += s_shadow[row][col] != ' ';
    return count;
}

static int animation_reveal_segment(int row, int left, int right, int sequence, int start, int end) {
    if (row < 0 || row >= s_rows) return sequence;
    if (right >= s_cols) right = s_cols - 1;
    for (int col = left; col <= right; ++col) {
        if (s_shadow[row][col] == ' ') continue;
        if (sequence >= start && sequence < end) draw_shadow_cell_offset(row, col, 0, 0);
        ++sequence;
    }
    return sequence;
}

static int animation_offset_segment(
    int row, int left, int right, int sequence, int frame,
    const int *offsets, int motion_frames, int cascade_frames, int stride
) {
    if (row < 0 || row >= s_rows) return sequence;
    if (right >= s_cols) right = s_cols - 1;
    for (int col = left; col <= right; ++col) {
        if (s_shadow[row][col] == ' ') continue;
        int delay = sequence / stride;
        if (delay > cascade_frames) delay = cascade_frames;
        int motion_frame = frame - delay;
        if (motion_frame >= 0) {
            int offset = motion_frame < motion_frames ? offsets[motion_frame] : 0;
            draw_shadow_cell_offset(row, col, 0, offset);
        }
        ++sequence;
    }
    return sequence;
}

static int animation_highlight_segment(
    int row, int left, int right, int sequence, int start, int end, bool highlight
) {
    if (row < 0 || row >= s_rows) return sequence;
    if (right >= s_cols) right = s_cols - 1;
    for (int col = left; col <= right; ++col) {
        if (s_shadow[row][col] == ' ') continue;
        if (sequence >= start && sequence < end) {
            bool inverse = highlight ? !s_shadow_inverse[row][col] : s_shadow_inverse[row][col];
            draw_cell_offset_internal(
                row, col, s_shadow[row][col], inverse,
                (BoardVTermColorRole)s_shadow_role[row][col], 0, 0
            );
        }
        ++sequence;
    }
    return sequence;
}

static int animation_total_cells(int history_row, bool task_group) {
    int total = animation_count_segment(1, 0, 48);
    if (task_group) {
        for (int row = 2; row <= 5; ++row) total += animation_count_segment(row, 0, 48);
    }
    total += animation_count_segment(history_row, 50, s_cols - 1);
    return total;
}

static void animation_blank_all(int history_row, bool task_group) {
    animation_blank_segment(1, 0, 48);
    if (task_group) {
        for (int row = 2; row <= 5; ++row) animation_blank_segment(row, 0, 48);
    }
    animation_blank_segment(history_row, 50, s_cols - 1);
}

static int animation_reveal_all(int history_row, bool task_group, int start, int end) {
    int sequence = animation_reveal_segment(1, 0, 48, 0, start, end);
    if (task_group) {
        for (int row = 2; row <= 5; ++row) {
            sequence = animation_reveal_segment(row, 0, 48, sequence, start, end);
        }
    }
    return animation_reveal_segment(history_row, 50, s_cols - 1, sequence, start, end);
}

static int animation_offset_all(
    int history_row, bool task_group, int frame,
    const int *offsets, int motion_frames, int cascade_frames, int stride
) {
    int sequence = animation_offset_segment(
        1, 0, 48, 0, frame, offsets, motion_frames, cascade_frames, stride
    );
    if (task_group) {
        for (int row = 2; row <= 5; ++row) {
            sequence = animation_offset_segment(
                row, 0, 48, sequence, frame, offsets, motion_frames, cascade_frames, stride
            );
        }
    }
    return animation_offset_segment(
        history_row, 50, s_cols - 1, sequence, frame,
        offsets, motion_frames, cascade_frames, stride
    );
}

static int animation_highlight_all(
    int history_row, bool task_group, int start, int end, bool highlight
) {
    int sequence = animation_highlight_segment(1, 0, 48, 0, start, end, highlight);
    if (task_group) {
        for (int row = 2; row <= 5; ++row) {
            sequence = animation_highlight_segment(row, 0, 48, sequence, start, end, highlight);
        }
    }
    return animation_highlight_segment(
        history_row, 50, s_cols - 1, sequence, start, end, highlight
    );
}

static void animate_drop(int history_row, bool task_group) {
    static const int offsets[] = {7, 3, -2, 1, 0};
    const int motion_frames = (int)(sizeof(offsets) / sizeof(offsets[0]));
    const int cascade_frames = 3;
    animation_blank_all(history_row, task_group);
    for (int frame = 0; frame < motion_frames + cascade_frames; ++frame) {
        (void)animation_offset_all(
            history_row, task_group, frame, offsets, motion_frames, cascade_frames, 12
        );
        vTaskDelay(pdMS_TO_TICKS(24));
    }
}

static void animate_typewriter(int history_row, bool task_group) {
    const int frames = 8;
    int total = animation_total_cells(history_row, task_group);
    animation_blank_all(history_row, task_group);
    int revealed = 0;
    for (int frame = 0; frame < frames; ++frame) {
        int next = ((frame + 1) * total + frames - 1) / frames;
        (void)animation_reveal_all(history_row, task_group, revealed, next);
        revealed = next;
        vTaskDelay(pdMS_TO_TICKS(22));
    }
}

static void animate_wave(int history_row, bool task_group) {
    static const int offsets[] = {0, -2, -4, -2, 1, 0};
    const int motion_frames = (int)(sizeof(offsets) / sizeof(offsets[0]));
    const int cascade_frames = 4;
    for (int frame = 0; frame < motion_frames + cascade_frames; ++frame) {
        (void)animation_offset_all(
            history_row, task_group, frame, offsets, motion_frames, cascade_frames, 10
        );
        vTaskDelay(pdMS_TO_TICKS(22));
    }
}

static void animate_scan(int history_row, bool task_group) {
    const int frames = 12;
    int total = animation_total_cells(history_row, task_group);
    int band = total / 10;
    if (band < 4) band = 4;
    int previous_start = 0;
    int previous_end = 0;
    for (int frame = 0; frame < frames; ++frame) {
        (void)animation_highlight_all(
            history_row, task_group, previous_start, previous_end, false
        );
        int start = frame * (total + band) / (frames - 1) - band;
        int end = start + band;
        if (start < 0) start = 0;
        if (end > total) end = total;
        (void)animation_highlight_all(history_row, task_group, start, end, true);
        previous_start = start;
        previous_end = end;
        vTaskDelay(pdMS_TO_TICKS(18));
    }
    (void)animation_highlight_all(
        history_row, task_group, previous_start, previous_end, false
    );
}

void board_vterm_animate_command_ui(int history_row, bool task_group, int variant) {
    if (!s_ready) return;
    if (variant == 1) animate_typewriter(history_row, task_group);
    else if (variant == 2) animate_wave(history_row, task_group);
    else if (variant == 3) animate_scan(history_row, task_group);
    else animate_drop(history_row, task_group);
}

void board_vterm_set_cursor(int row, int col) {
    if (!s_ready) return;
    if (s_cursor_row >= 0 && s_cursor_col >= 0 && s_cursor_row < s_rows && s_cursor_col < s_cols) {
        draw_cell_internal(
            s_cursor_row,
            s_cursor_col,
            s_shadow[s_cursor_row][s_cursor_col],
            s_shadow_inverse[s_cursor_row][s_cursor_col],
            (BoardVTermColorRole)s_shadow_role[s_cursor_row][s_cursor_col]
        );
    }
    s_cursor_row = row;
    s_cursor_col = col;
    if (s_cursor_row >= 0 && s_cursor_col >= 0 && s_cursor_row < s_rows && s_cursor_col < s_cols) {
        draw_cell_internal(
            s_cursor_row,
            s_cursor_col,
            s_shadow[s_cursor_row][s_cursor_col],
            !s_shadow_inverse[s_cursor_row][s_cursor_col],
            (BoardVTermColorRole)s_shadow_role[s_cursor_row][s_cursor_col]
        );
    }
}

int board_vterm_read_key(void) {
    int ch = getchar();
    if (ch == EOF) {
        if (errno == EAGAIN || errno == EWOULDBLOCK) {
            clearerr(stdin);
        }
        return -1;
    }
    if (ch == '\n') return '\r';
    return ch & 0xFF;
}

bool board_vterm_read_touch(int *x, int *y) {
    if (!s_gt911) return false;

    uint8_t status = 0;
    if (gt911_read_reg(GT911_STATUS_REG, &status, sizeof(status)) != ESP_OK) {
        return false;
    }

    if ((status & 0x80) == 0) {
        return false;
    }

    uint8_t points = status & 0x0F;
    if (points == 0 || points > 5) {
        (void)gt911_write_u8(GT911_STATUS_REG, 0);
        return false;
    }

    uint8_t data[8] = {0};
    if (gt911_read_reg(GT911_POINT1_REG, data, sizeof(data)) != ESP_OK) {
        (void)gt911_write_u8(GT911_STATUS_REG, 0);
        if (x) *x = -1;
        if (y) *y = -1;
        return true;
    }
    (void)gt911_write_u8(GT911_STATUS_REG, 0);

    int raw_x = data[1] | (data[2] << 8);
    int raw_y = data[3] | (data[4] << 8);
    if (raw_x < 0 || raw_y < 0 || raw_x >= LCD_H_RES || raw_y >= LCD_V_RES) {
        if (raw_x >= 0 && raw_x < LCD_V_RES && raw_y >= 0 && raw_y < LCD_H_RES) {
            int swapped_x = raw_y;
            raw_y = raw_x;
            raw_x = swapped_x;
        } else {
            if (x) *x = raw_x;
            if (y) *y = raw_y;
            return true;
        }
    }

    if (x) *x = raw_x;
    if (y) *y = raw_y;
    return true;
}
