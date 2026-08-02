#include "terminal.h"

#include <ctype.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#include "board_vterm.h"

#define CSI_MAX 16

static int term_cols;
static int term_rows;
static int cursor_col;
static int cursor_row;
static int region_left;
static int region_right;
static int region_top;
static int region_bottom;
static bool cursor_updates_enabled = true;
static int esc_state;
static char csi[CSI_MAX];
static size_t csi_len;
static BoardVTermColorRole current_role = VTERM_COLOR_TEXT;
static char current_directory[49] = "/home/guest";
static char current_username[17] = "guest";

typedef struct {
    char ch;
    uint8_t role;
} TerminalCell;

static TerminalCell *cells;

static TerminalCell *cell_at(int row, int col) {
    return &cells[(row * term_cols) + col];
}

static void draw_at(int row, int col) {
    TerminalCell *cell = cell_at(row, col);
    board_vterm_draw_cell_role(
        row, col, cell->ch ? cell->ch : ' ', false,
        (BoardVTermColorRole)cell->role
    );
}

static void cursor_update(void) {
    if (cursor_updates_enabled) board_vterm_set_cursor(cursor_row, cursor_col);
}

static void clear_screen(void) {
    for (int row = region_top; row <= region_bottom; ++row) {
        for (int col = region_left; col <= region_right; ++col) {
            TerminalCell *cell = cell_at(row, col);
            cell->ch = ' ';
            cell->role = VTERM_COLOR_TEXT;
        }
    }
    for (int row = region_top; row <= region_bottom; ++row) {
        for (int col = region_left; col <= region_right; ++col) {
            draw_at(row, col);
        }
    }
    cursor_row = region_top;
    cursor_col = region_left;
    cursor_update();
}

static void scroll_up(void) {
    for (int row = region_top; row < region_bottom; ++row) {
        for (int col = region_left; col <= region_right; ++col) {
            *cell_at(row, col) = *cell_at(row + 1, col);
        }
    }
    for (int col = region_left; col <= region_right; ++col) {
        TerminalCell *cell = cell_at(region_bottom, col);
        cell->ch = ' ';
        cell->role = VTERM_COLOR_TEXT;
    }
    for (int row = region_top; row <= region_bottom; ++row) {
        for (int col = region_left; col <= region_right; ++col) {
            draw_at(row, col);
        }
    }
}

static void newline(void) {
    cursor_col = region_left;
    if (++cursor_row > region_bottom) {
        cursor_row = region_bottom;
        scroll_up();
    }
    cursor_update();
}

static void set_cell_role(int row, int col, BoardVTermColorRole role) {
    TerminalCell *cell = cell_at(row, col);
    if (cell->role == (uint8_t)role) return;
    cell->role = (uint8_t)role;
    draw_at(row, col);
}

static void recolor_shell_prompt(int row, int last_col) {
    static const char marker[] = "@fluxos:";
    int marker_col = -1;
    int marker_length = (int)strlen(marker);
    for (int col = 0; col + marker_length - 1 <= last_col; ++col) {
        bool match = true;
        for (int i = 0; i < marker_length; ++i) {
            if (cell_at(row, col + i)->ch != marker[i]) {
                match = false;
                break;
            }
        }
        if (match) {
            marker_col = col;
            break;
        }
    }
    if (marker_col < 0) return;

    int colon_col = marker_col + marker_length - 1;
    int prompt_col = -1;
    for (int col = colon_col + 1; col <= last_col; ++col) {
        if (cell_at(row, col)->ch == '>') {
            prompt_col = col;
            break;
        }
    }

    if (marker_col > 0) {
        int username_length = marker_col;
        if (username_length >= (int)sizeof(current_username)) username_length = sizeof(current_username) - 1;
        for (int i = 0; i < username_length; ++i) current_username[i] = cell_at(row, i)->ch;
        current_username[username_length] = '\0';
    }
    for (int col = 0; col < marker_col; ++col) set_cell_role(row, col, VTERM_COLOR_USER);
    for (int col = marker_col; col <= colon_col; ++col) set_cell_role(row, col, VTERM_COLOR_HOST);
    for (int col = colon_col + 1; col <= last_col && (prompt_col < 0 || col < prompt_col); ++col) {
        set_cell_role(row, col, VTERM_COLOR_CWD);
    }
    if (prompt_col < 0) return;
    int path_length = prompt_col - colon_col - 1;
    if (path_length > 0) {
        if (path_length >= (int)sizeof(current_directory)) path_length = sizeof(current_directory) - 1;
        for (int i = 0; i < path_length; ++i) {
            current_directory[i] = cell_at(row, colon_col + 1 + i)->ch;
        }
        current_directory[path_length] = '\0';
    }
    set_cell_role(row, prompt_col, VTERM_COLOR_OPERATOR);

    int token = 0;
    BoardVTermColorRole token_role = VTERM_COLOR_TEXT;
    bool in_token = false;
    bool in_quote = false;
    for (int col = prompt_col + 1; col <= last_col; ++col) {
        char ch = cell_at(row, col)->ch;
        if (in_quote) {
            set_cell_role(row, col, VTERM_COLOR_STRING);
            if (ch == '"' || ch == '\'') in_quote = false;
            continue;
        }
        if (ch == ' ' || ch == '\t') {
            set_cell_role(row, col, VTERM_COLOR_TEXT);
            in_token = false;
            continue;
        }
        if (ch == '"' || ch == '\'') {
            if (!in_token) ++token;
            in_token = true;
            in_quote = true;
            token_role = VTERM_COLOR_STRING;
            set_cell_role(row, col, token_role);
            continue;
        }
        if (strchr("|&;><=+*/", ch)) {
            set_cell_role(row, col, VTERM_COLOR_OPERATOR);
            in_token = false;
            if (ch == '|' || ch == '&' || ch == ';') token = 0;
            continue;
        }
        if (!in_token) {
            ++token;
            in_token = true;
            if (token == 1) token_role = VTERM_COLOR_COMMAND;
            else if (ch == '-') token_role = VTERM_COLOR_OPTION;
            else if (ch >= '0' && ch <= '9') token_role = VTERM_COLOR_NUMBER;
            else token_role = VTERM_COLOR_IDENTIFIER;
        }
        set_cell_role(row, col, token_role);
    }
}

static void put_printable(unsigned char ch) {
    TerminalCell *cell = cell_at(cursor_row, cursor_col);
    cell->ch = (char)ch;
    cell->role = (uint8_t)current_role;
    draw_at(cursor_row, cursor_col);
    recolor_shell_prompt(cursor_row, cursor_col);
    if (++cursor_col > region_right) {
        newline();
    } else {
        cursor_update();
    }
}

static int parse_num(const char **p, int fallback) {
    int value = 0;
    bool seen = false;
    while (**p >= '0' && **p <= '9') {
        value = value * 10 + (**p - '0');
        ++*p;
        seen = true;
    }
    return seen ? value : fallback;
}

static void clear_line_from_cursor(void) {
    for (int col = cursor_col; col <= region_right; ++col) {
        TerminalCell *cell = cell_at(cursor_row, col);
        cell->ch = ' ';
        cell->role = VTERM_COLOR_TEXT;
        draw_at(cursor_row, col);
    }
    cursor_update();
}

static BoardVTermColorRole role_for_ansi_256(int color) {
    switch (color) {
    case 75: return VTERM_COLOR_HOST;
    case 78: return VTERM_COLOR_SUCCESS;
    case 81: return VTERM_COLOR_COMMAND;
    case 102: return VTERM_COLOR_MUTED;
    case 149: return VTERM_COLOR_OPTION;
    case 179: return VTERM_COLOR_CWD;
    case 183: return VTERM_COLOR_IDENTIFIER;
    case 203: return VTERM_COLOR_ERROR;
    case 210: return VTERM_COLOR_NUMBER;
    case 215: return VTERM_COLOR_WARNING;
    case 222: return VTERM_COLOR_STRING;
    case 247: return VTERM_COLOR_OPERATOR;
    default: return VTERM_COLOR_TEXT;
    }
}

static void handle_sgr(void) {
    const char *p = csi;
    if (*p == '\0') {
        current_role = VTERM_COLOR_TEXT;
        return;
    }

    while (*p) {
        int code = parse_num(&p, 0);
        if (code == 0 || code == 39) current_role = VTERM_COLOR_TEXT;
        else if (code == 31 || code == 91) current_role = VTERM_COLOR_ERROR;
        else if (code == 32 || code == 92) current_role = VTERM_COLOR_SUCCESS;
        else if (code == 33 || code == 93) current_role = VTERM_COLOR_WARNING;
        else if (code == 34) current_role = VTERM_COLOR_CWD;
        else if (code == 94) current_role = VTERM_COLOR_HOST;
        else if (code == 35) current_role = VTERM_COLOR_IDENTIFIER;
        else if (code == 95) current_role = VTERM_COLOR_STRING;
        else if (code == 36 || code == 96) current_role = VTERM_COLOR_COMMAND;
        else if (code == 90) current_role = VTERM_COLOR_MUTED;
        else if (code == 38 && *p == ';') {
            ++p;
            int mode = parse_num(&p, 0);
            if (mode == 5 && *p == ';') {
                ++p;
                current_role = role_for_ansi_256(parse_num(&p, 0));
            }
        }
        if (*p == ';') ++p;
        else if (*p) break;
    }
}

static void handle_csi(char final) {
    csi[csi_len] = 0;
    const char *p = csi;

    if (final == 'm') {
        handle_sgr();
        return;
    }

    if (final == 'J') {
        int mode = parse_num(&p, 0);
        if (mode == 2 || mode == 0) {
            clear_screen();
        }
        return;
    }

    if (final == 'K') {
        clear_line_from_cursor();
        return;
    }

    if (final == 'H' || final == 'f') {
        int row = parse_num(&p, 1);
        int col = 1;
        if (*p == ';') {
            ++p;
            col = parse_num(&p, 1);
        }
        cursor_row = row > 0 ? row - 1 : 0;
        cursor_col = col > 0 ? col - 1 : 0;
        if (cursor_row >= term_rows) cursor_row = term_rows - 1;
        if (cursor_col >= term_cols) cursor_col = term_cols - 1;
        cursor_update();
        return;
    }
}

void terminal_init(int cols, int rows) {
    term_cols = cols > 0 ? cols : 80;
    term_rows = rows > 0 ? rows : 30;
    region_left = 0;
    region_right = term_cols - 1;
    region_top = 0;
    region_bottom = term_rows - 1;
    cells = calloc((size_t)term_cols * (size_t)term_rows, sizeof(TerminalCell));
    board_vterm_init(term_cols, term_rows);
    clear_screen();
}

void terminal_put(unsigned char ch) {
    if (!cells) return;

    if (esc_state == 1) {
        if (ch == '[') {
            esc_state = 2;
            csi_len = 0;
            return;
        }
        esc_state = 0;
    } else if (esc_state == 2) {
        if (isalpha(ch)) {
            handle_csi((char)ch);
            esc_state = 0;
            csi_len = 0;
            return;
        }
        if (csi_len + 1 < CSI_MAX) {
            csi[csi_len++] = (char)ch;
        }
        return;
    }

    switch (ch) {
    case 0x1B:
        esc_state = 1;
        return;
    case '\r':
        cursor_col = 0;
        cursor_update();
        return;
    case '\n':
        newline();
        return;
    case '\b':
    case 127:
        if (cursor_col > region_left) {
            --cursor_col;
            TerminalCell *cell = cell_at(cursor_row, cursor_col);
            cell->ch = ' ';
            cell->role = VTERM_COLOR_TEXT;
            draw_at(cursor_row, cursor_col);
        }
        cursor_update();
        return;
    case '\f':
        clear_screen();
        return;
    case '\t':
        do {
            put_printable(' ');
        } while ((cursor_col % 4) != 0);
        return;
    default:
        if (ch >= 32) {
            put_printable(ch);
        }
        return;
    }
}

void terminal_feed(const unsigned char *data, size_t len) {
    for (size_t i = 0; i < len; ++i) {
        terminal_put(data[i]);
    }
}

const char *terminal_current_directory(void) {
    return current_directory;
}

void terminal_set_shell_context(const char *username, const char *directory) {
    if (username && username[0]) {
        strlcpy(current_username, username, sizeof(current_username));
    }
    if (directory && directory[0]) {
        size_t written = 0;
        for (size_t i = 0; directory[i] && written + 1 < sizeof(current_directory); ++i) {
            char ch = directory[i];
            if (ch == '/' && written > 0 && current_directory[written - 1] == '/') continue;
            current_directory[written++] = ch;
        }
        if (written > 1 && current_directory[written - 1] == '/') --written;
        current_directory[written] = '\0';
    }
}

void terminal_set_region(int top, int left, int bottom, int right) {
    if (top < 0) top = 0;
    if (left < 0) left = 0;
    if (bottom >= term_rows) bottom = term_rows - 1;
    if (right >= term_cols) right = term_cols - 1;
    if (top > bottom || left > right) return;
    region_top = top;
    region_left = left;
    region_bottom = bottom;
    region_right = right;
    cursor_row = region_top;
    cursor_col = region_left;
    cursor_update();
}

void terminal_clear_region(void) {
    for (int row = region_top; row <= region_bottom; ++row) {
        for (int col = region_left; col <= region_right; ++col) {
            TerminalCell *cell = cell_at(row, col);
            cell->ch = ' ';
            cell->role = VTERM_COLOR_TEXT;
            draw_at(row, col);
        }
    }
    cursor_row = region_top;
    cursor_col = region_left;
    cursor_update();
}

void terminal_set_cursor_visible(bool visible) {
    if (cursor_updates_enabled && !visible) board_vterm_set_cursor(-1, -1);
    cursor_updates_enabled = visible;
    if (visible) cursor_update();
}

size_t terminal_snapshot(char *output, size_t output_size) {
    if (!output || output_size == 0) return 0;
    size_t used = 0;
    for (int row = region_top; row <= region_bottom && used + 1 < output_size; ++row) {
        int last = region_right;
        while (last >= region_left && cell_at(row, last)->ch == ' ') --last;
        for (int col = region_left; col <= last && used + 1 < output_size; ++col) {
            output[used++] = cell_at(row, col)->ch;
        }
        if (used + 1 < output_size) output[used++] = '\n';
    }
    output[used] = '\0';
    return used;
}

const char *terminal_current_username(void) {
    return current_username;
}
