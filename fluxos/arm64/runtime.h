#ifndef FLUXOS_ARM64_RUNTIME_H
#define FLUXOS_ARM64_RUNTIME_H

#include "uefi.h"

void *memcpy(void *destination, const void *source, UINTN length);
void *memset(void *destination, int value, UINTN length);
void *memmove(void *destination, const void *source, UINTN length);
int memcmp(const void *left, const void *right, UINTN length);
UINTN strlen(const char *text);
int strcmp(const char *left, const char *right);
int strncmp(const char *left, const char *right, UINTN length);
int atoi(const char *text);
UINTN flux_string_length(const char *text);
int flux_string_equal(const char *left, const char *right);
int flux_string_starts_with(const char *text, const char *prefix);
void flux_copy_string(char *destination, const char *source, UINTN capacity);
void flux_ascii_to_utf16(CHAR16 *destination, const char *source, UINTN capacity);

#endif
