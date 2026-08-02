#ifndef FLUXOS_ARM64_DISPLAY_H
#define FLUXOS_ARM64_DISPLAY_H

#include "uefi.h"

#define FLUX_UI_OUTPUT_ROWS 12
#define FLUX_UI_OUTPUT_COLS 49
#define FLUX_UI_HISTORY_ROWS 5

typedef struct {
    uint8_t marker;
    BOOLEAN background;
    BOOLEAN success;
    const char *command;
} FluxUiHistoryEntry;

typedef struct {
    const char *clock;
    const char *screen;
    const char *directory;
    const char *username;
    const char *active_command;
    const char (*output)[FLUX_UI_OUTPUT_COLS + 1];
    uint32_t output_count;
    const FluxUiHistoryEntry *history;
    uint32_t history_count;
    const char *input;
} FluxUiState;

BOOLEAN flux_display_init(EFI_SYSTEM_TABLE *table);
BOOLEAN flux_display_available(void);
void flux_display_render(const FluxUiState *state);

#endif
