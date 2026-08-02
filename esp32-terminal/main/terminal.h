#pragma once

#include <stdbool.h>
#include <stddef.h>

void terminal_init(int cols, int rows);
void terminal_feed(const unsigned char *data, size_t len);
void terminal_put(unsigned char ch);
void terminal_set_region(int top, int left, int bottom, int right);
void terminal_clear_region(void);
void terminal_set_cursor_visible(bool visible);
size_t terminal_snapshot(char *output, size_t output_size);
const char *terminal_current_directory(void);
const char *terminal_current_username(void);
void terminal_set_shell_context(const char *username, const char *directory);
