#include "uefi.h"
#include "display.h"
#include "network.h"
#include "ota.h"
#include "platform.h"
#include "runtime.h"
#include "slot_state.h"
#include "updater.h"

#define INPUT_CAPACITY 320
#define HISTORY_CAPACITY 256
#define DIRECTORY_CAPACITY 64

#ifndef FLUXOS_VERSION
#define FLUXOS_VERSION "0.1.0"
#endif

static EFI_SYSTEM_TABLE *system_table;
static EFI_HANDLE current_image_handle;
static char history[HISTORY_CAPACITY][INPUT_CAPACITY];
static uint8_t history_marker[HISTORY_CAPACITY];
static BOOLEAN history_background[HISTORY_CAPACITY];
static BOOLEAN history_success[HISTORY_CAPACITY];
static uint32_t history_count;
static uint32_t command_count;
static uint8_t next_marker;
static uint8_t last_clock_second = 0xFF;
static uint64_t uptime_seconds;
static char current_slot = 'A';
static char active_command[INPUT_CAPACITY];
static char current_input[INPUT_CAPACITY];
static char current_directory[DIRECTORY_CAPACITY] = "/";
static char ui_output[FLUX_UI_OUTPUT_ROWS][FLUX_UI_OUTPUT_COLS + 1];
static uint32_t ui_output_count;
static uint32_t ui_output_column;
static BOOLEAN capture_output;

EFI_STATUS EFIAPI efi_main(EFI_HANDLE image_handle, EFI_SYSTEM_TABLE *table);

// Keep one absolute image address so the PE loader emits a relocation section.
static void *volatile image_relocation_anchor = (void *)&efi_main;

static UINTN string_length(const char *text) {
    UINTN length = 0;
    while (text[length]) ++length;
    return length;
}

static int string_equal(const char *left, const char *right) {
    UINTN index = 0;
    while (left[index] && right[index]) {
        if (left[index] != right[index]) return 0;
        ++index;
    }
    return left[index] == right[index];
}

static int string_starts_with(const char *text, const char *prefix) {
    UINTN index = 0;
    while (prefix[index]) {
        if (text[index] != prefix[index]) return 0;
        ++index;
    }
    return 1;
}

static void copy_string(char *destination, const char *source, UINTN capacity) {
    UINTN index = 0;
    if (!capacity) return;
    while (source[index] && index + 1 < capacity) {
        destination[index] = source[index];
        ++index;
    }
    destination[index] = 0;
}

static void ui_reset_output(void) {
    memset(ui_output, 0, sizeof(ui_output));
    ui_output_count = 1;
    ui_output_column = 0;
}

static void ui_scroll_output(void) {
    for (uint32_t row = 1; row < FLUX_UI_OUTPUT_ROWS; ++row) {
        copy_string(
            ui_output[row - 1],
            ui_output[row],
            FLUX_UI_OUTPUT_COLS + 1
        );
    }
    memset(ui_output[FLUX_UI_OUTPUT_ROWS - 1], 0, FLUX_UI_OUTPUT_COLS + 1);
    ui_output_count = FLUX_UI_OUTPUT_ROWS;
    ui_output_column = 0;
}

static void ui_capture_character(char character) {
    if (!ui_output_count) ui_output_count = 1;
    if (character == '\r') return;
    if (character == '\n') {
        if (ui_output_count < FLUX_UI_OUTPUT_ROWS) {
            ++ui_output_count;
            ui_output_column = 0;
        } else {
            ui_scroll_output();
        }
        return;
    }
    if ((unsigned char)character < 32) return;
    if (ui_output_column < FLUX_UI_OUTPUT_COLS) {
        ui_output[ui_output_count - 1][ui_output_column++] = character;
        ui_output[ui_output_count - 1][ui_output_column] = 0;
    }
}

static void console_write(const char *text) {
    CHAR16 buffer[160];
    UINTN used = 0;
    while (*text) {
        char current = *text++;
        if (capture_output) ui_capture_character(current);
        if (current == '\n') {
            if (used + 2 >= sizeof(buffer) / sizeof(buffer[0])) {
                buffer[used] = 0;
                system_table->ConOut->OutputString(system_table->ConOut, buffer);
                used = 0;
            }
            buffer[used++] = '\r';
            buffer[used++] = '\n';
            continue;
        }
        if (used + 1 >= sizeof(buffer) / sizeof(buffer[0])) {
            buffer[used] = 0;
            system_table->ConOut->OutputString(system_table->ConOut, buffer);
            used = 0;
        }
        buffer[used++] = (CHAR16)(uint8_t)current;
    }
    if (used) {
        buffer[used] = 0;
        system_table->ConOut->OutputString(system_table->ConOut, buffer);
    }
}

static void format_two_digits(char *output, uint32_t value) {
    output[0] = (char)('0' + (value / 10) % 10);
    output[1] = (char)('0' + value % 10);
}

static void format_four_digits(char *output, uint32_t value) {
    output[0] = (char)('0' + (value / 1000) % 10);
    output[1] = (char)('0' + (value / 100) % 10);
    output[2] = (char)('0' + (value / 10) % 10);
    output[3] = (char)('0' + value % 10);
}

static BOOLEAN leap_year(uint32_t year) {
    return (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
}

static uint8_t days_in_month(uint32_t year, uint8_t month) {
    static const uint8_t days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (month == 2 && leap_year(year)) return 29;
    return month >= 1 && month <= 12 ? days[month - 1] : 31;
}

static BOOLEAN get_local_time(EFI_TIME *time) {
    if (!system_table->RuntimeServices || !system_table->RuntimeServices->GetTime ||
        EFI_ERROR(system_table->RuntimeServices->GetTime(time, 0))) return 0;
    uint32_t hour = (uint32_t)time->Hour + 8;
    if (hour >= 24) {
        hour -= 24;
        ++time->Day;
        if (time->Day > days_in_month(time->Year, time->Month)) {
            time->Day = 1;
            ++time->Month;
            if (time->Month > 12) {
                time->Month = 1;
                ++time->Year;
            }
        }
    }
    time->Hour = (uint8_t)hour;
    return 1;
}

static void render_display(void) {
    if (!flux_display_available()) return;
    char clock[9] = "--:--:--";
    EFI_TIME time;
    if (get_local_time(&time)) {
        format_two_digits(clock, time.Hour);
        format_two_digits(clock + 3, time.Minute);
        format_two_digits(clock + 6, time.Second);
        last_clock_second = time.Second;
    }

    FluxUiHistoryEntry visible_history[FLUX_UI_HISTORY_ROWS];
    uint32_t visible_count = history_count < FLUX_UI_HISTORY_ROWS
        ? history_count
        : FLUX_UI_HISTORY_ROWS;
    for (uint32_t index = 0; index < visible_count; ++index) {
        uint32_t source = history_count - index - 1;
        visible_history[index].marker = history_marker[source];
        visible_history[index].background = history_background[source];
        visible_history[index].success = history_success[source];
        visible_history[index].command = history[source];
    }

    FluxUiState state = {
        .clock = clock,
        .screen = "SCR 01",
        .directory = current_directory,
        .username = "guest",
        .active_command = active_command,
        .output = ui_output,
        .output_count = ui_output_count,
        .history = visible_history,
        .history_count = visible_count,
        .input = current_input,
    };
    flux_display_render(&state);
}

static void console_write_uint(uint64_t value) {
    char digits[24];
    UINTN length = 0;
    if (!value) {
        console_write("0");
        return;
    }
    while (value && length < sizeof(digits)) {
        digits[length++] = (char)('0' + value % 10);
        value /= 10;
    }
    while (length) {
        char one[2] = {digits[--length], 0};
        console_write(one);
    }
}

static void console_write_hex(uint64_t value) {
    static const char digits[] = "0123456789ABCDEF";
    char output[19] = "0x0000000000000000";
    for (int index = 17; index >= 2; --index) {
        output[index] = digits[value & 0xF];
        value >>= 4;
    }
    console_write(output);
}

static char detect_current_slot(EFI_HANDLE image_handle) {
    EFI_GUID loaded_image_guid = {
        0x5b1b31a1, 0x9562, 0x11d2,
        {0x8e, 0x3f, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
    };
    EFI_LOADED_IMAGE_PROTOCOL *loaded = 0;
    if (EFI_ERROR(system_table->BootServices->HandleProtocol(
            image_handle,
            &loaded_image_guid,
            (void **)&loaded
        )) || !loaded || !loaded->LoadOptions || loaded->LoadOptionsSize < 20) return 'A';
    CHAR16 *options = loaded->LoadOptions;
    return options[9] == 'B' ? 'B' : 'A';
}

#ifndef FLUXOS_SKIP_CONFIRM
static void confirm_current_slot(void) {
    EFI_FILE_PROTOCOL *root = 0;
    if (EFI_ERROR(flux_open_boot_volume(system_table, current_image_handle, &root))) return;
    char buffer[FLUX_SLOT_STATE_CAPACITY];
    UINTN size = 0;
    FluxSlotState state;
    EFI_STATUS status = flux_read_file(
        root,
        L"\\FLUXOS\\UPDATE.CFG",
        buffer,
        sizeof(buffer),
        &size
    );
    if (!EFI_ERROR(status) && flux_slot_state_parse(buffer, size, &state) &&
        state.pending == current_slot) {
        state.active = current_slot;
        state.pending = '-';
        state.attempts = 0;
        if (current_slot == 'B') {
            copy_string(state.version_b, FLUXOS_VERSION, sizeof(state.version_b));
        } else {
            copy_string(state.version_a, FLUXOS_VERSION, sizeof(state.version_a));
        }
        (void)flux_slot_state_serialize(&state, buffer);
        (void)flux_write_file(root, L"\\FLUXOS\\UPDATE.CFG", buffer, sizeof(buffer));
    }
    root->Close(root);
}
#endif

static BOOLEAN command_is_background(const char *command) {
    UINTN length = string_length(command);
    return length && command[length - 1] == '&';
}

static uint32_t add_history(const char *command) {
    uint32_t slot;
    if (history_count < HISTORY_CAPACITY) {
        slot = history_count++;
    } else {
        for (uint32_t index = 1; index < HISTORY_CAPACITY; ++index) {
            copy_string(history[index - 1], history[index], INPUT_CAPACITY);
            history_marker[index - 1] = history_marker[index];
            history_background[index - 1] = history_background[index];
            history_success[index - 1] = history_success[index];
        }
        slot = HISTORY_CAPACITY - 1;
    }
    copy_string(history[slot], command, INPUT_CAPACITY);
    history_marker[slot] = next_marker++;
    history_background[slot] = command_is_background(command);
    history_success[slot] = 1;
    return slot;
}

static void print_banner(void) {
    console_write("\n");
    console_write("FluxOS ARM64 ");
    console_write(FLUXOS_VERSION);
    console_write("\n");
    console_write("UEFI kernel bring-up for Apple Silicon\n");
    console_write("Type 'help' for commands.\n\n");
}

static void print_help(void) {
    console_write("FluxOS ARM64 commands\n");
    console_write("  help       show this command list\n");
    console_write("  info       kernel and firmware information\n");
    console_write("  uname      print system identity\n");
    console_write("  arch       print CPU architecture\n");
    console_write("  echo TEXT  print text\n");
    console_write("  pwd        print current directory\n");
    console_write("  ls [-la]   list virtual files\n");
    console_write("  cd PATH    change current directory\n");
    console_write("  cat FILE   print a virtual system file\n");
    console_write("  date       print local system time\n");
    console_write("  uptime     print session uptime\n");
    console_write("  whoami     print current user\n");
    console_write("  hostname   print system hostname\n");
    console_write("  history    show commands from this boot\n");
    console_write("  clear      clear the UEFI console\n");
    console_write("  version    print kernel version\n");
    console_write("  update     show A/B updater status\n");
    console_write("  update check  connect network and check channel\n");
    console_write("  update apply  install available update and reboot\n");
    console_write("  update channel URL  set manifest URL\n");
    console_write("  update auto on|off  configure checks at boot\n");
    console_write("  net status    show IPv4 network status\n");
}

static BOOLEAN directory_exists(const char *path) {
    return string_equal(path, "/") || string_equal(path, "/bin") ||
        string_equal(path, "/etc") || string_equal(path, "/fluxos") ||
        string_equal(path, "/home") || string_equal(path, "/home/guest") ||
        string_equal(path, "/tmp");
}

static BOOLEAN change_directory(const char *path) {
    char resolved[DIRECTORY_CAPACITY];
    if (!path[0] || string_equal(path, "~")) {
        copy_string(resolved, "/home/guest", sizeof(resolved));
    } else if (string_equal(path, "..")) {
        if (string_equal(current_directory, "/home/guest")) {
            copy_string(resolved, "/home", sizeof(resolved));
        } else {
            copy_string(resolved, "/", sizeof(resolved));
        }
    } else if (path[0] == '/') {
        copy_string(resolved, path, sizeof(resolved));
    } else if (string_equal(current_directory, "/") &&
               (string_equal(path, "bin") || string_equal(path, "etc") ||
                string_equal(path, "fluxos") || string_equal(path, "home") ||
                string_equal(path, "tmp"))) {
        resolved[0] = '/';
        copy_string(resolved + 1, path, sizeof(resolved) - 1);
    } else if (string_equal(current_directory, "/home") && string_equal(path, "guest")) {
        copy_string(resolved, "/home/guest", sizeof(resolved));
    } else {
        return 0;
    }
    if (!directory_exists(resolved)) return 0;
    copy_string(current_directory, resolved, sizeof(current_directory));
    return 1;
}

static void print_directory_listing(BOOLEAN detailed) {
    if (string_equal(current_directory, "/")) {
        console_write(detailed ? "dr-x bin\ndr-x etc\ndr-x fluxos\ndr-x home\ndrwx tmp\n" :
            "bin  etc  fluxos  home  tmp\n");
    } else if (string_equal(current_directory, "/bin")) {
        console_write("arch  cat  cd  clear  date  echo  help  history\n");
        console_write("hostname  info  ls  pwd  uname  update  uptime  version  whoami\n");
    } else if (string_equal(current_directory, "/etc")) {
        console_write(detailed ? "-r-- hostname\n-r-- os-release\n" : "hostname  os-release\n");
    } else if (string_equal(current_directory, "/fluxos")) {
        console_write(detailed ? "-r-- UPDATE.CFG\n-r-x SLOTA.EFI\n-r-x SLOTB.EFI\n" :
            "SLOTA.EFI  SLOTB.EFI  UPDATE.CFG\n");
    } else if (string_equal(current_directory, "/home")) {
        console_write(detailed ? "dr-x guest\n" : "guest\n");
    } else if (string_equal(current_directory, "/home/guest")) {
        console_write(detailed ? "-r-- welcome.txt\n" : "welcome.txt\n");
    } else {
        console_write("\n");
    }
}

static BOOLEAN print_virtual_file(const char *path) {
    if (string_equal(path, "/etc/os-release") ||
        (string_equal(current_directory, "/etc") && string_equal(path, "os-release"))) {
        console_write("NAME=FluxOS\nVERSION=");
        console_write(FLUXOS_VERSION);
        console_write("\nARCH=arm64\n");
    } else if (string_equal(path, "/etc/hostname") ||
               (string_equal(current_directory, "/etc") && string_equal(path, "hostname"))) {
        console_write("fluxos-arm64\n");
    } else if (string_equal(path, "/home/guest/welcome.txt") ||
               (string_equal(current_directory, "/home/guest") && string_equal(path, "welcome.txt"))) {
        console_write("FluxOS ARM64 terminal is ready.\n");
    } else if (string_equal(path, "/fluxos/UPDATE.CFG") ||
               (string_equal(current_directory, "/fluxos") && string_equal(path, "UPDATE.CFG"))) {
        FluxSlotState state;
        char state_text[FLUX_SLOT_STATE_CAPACITY];
        if (!flux_ota_load_state(system_table, current_image_handle, &state)) return 0;
        (void)flux_slot_state_serialize(&state, state_text);
        console_write(state_text);
    } else {
        return 0;
    }
    return 1;
}

static void print_date(void) {
    EFI_TIME time;
    char output[] = "0000-00-00 00:00:00\n";
    if (!get_local_time(&time)) {
        console_write("date: clock unavailable\n");
        return;
    }
    format_four_digits(output, time.Year);
    format_two_digits(output + 5, time.Month);
    format_two_digits(output + 8, time.Day);
    format_two_digits(output + 11, time.Hour);
    format_two_digits(output + 14, time.Minute);
    format_two_digits(output + 17, time.Second);
    console_write(output);
}

static BOOLEAN locate_protocol(EFI_GUID *guid, void **interface) {
    if (!system_table->BootServices || !system_table->BootServices->LocateProtocol) return 0;
    return !EFI_ERROR(system_table->BootServices->LocateProtocol(guid, 0, interface));
}

static BOOLEAN update_http_available(void) {
    EFI_GUID http_service_binding = {
        0xbdc8e6af, 0xd9bc, 0x4379,
        {0xa7, 0x2a, 0xe0, 0xc4, 0xe7, 0x5d, 0xae, 0x1c}
    };
    void *protocol = 0;
    return locate_protocol(&http_service_binding, &protocol);
}

static BOOLEAN update_snp_available(void) {
    EFI_GUID simple_network_protocol = {
        0xa19832b9, 0xac25, 0x11d3,
        {0x9a, 0x2d, 0x00, 0x90, 0x27, 0x3f, 0xc1, 0x4d}
    };
    void *protocol = 0;
    return locate_protocol(&simple_network_protocol, &protocol);
}

static BOOLEAN update_tcp4_available(void) {
    EFI_GUID tcp4_service_binding = {
        0x00720665, 0x67eb, 0x4a99,
        {0xba, 0xf7, 0xd3, 0xc3, 0x3a, 0x1c, 0x7c, 0xc9}
    };
    void *protocol = 0;
    return locate_protocol(&tcp4_service_binding, &protocol);
}

static BOOLEAN update_storage_writable(void) {
    EFI_GUID loaded_image_guid = {
        0x5b1b31a1, 0x9562, 0x11d2,
        {0x8e, 0x3f, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
    };
    EFI_GUID simple_file_system_guid = {
        0x964e5b22, 0x6459, 0x11d2,
        {0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b}
    };
    EFI_LOADED_IMAGE_PROTOCOL *loaded = 0;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *file_system = 0;
    EFI_FILE_PROTOCOL *root = 0;
    EFI_FILE_PROTOCOL *state = 0;
    CHAR16 state_path[] = L"\\FLUXOS\\UPDATE.CFG";
    EFI_BOOT_SERVICES *boot = system_table->BootServices;
    if (!boot || !boot->HandleProtocol) return 0;
    if (EFI_ERROR(boot->HandleProtocol(current_image_handle, &loaded_image_guid, (void **)&loaded))) return 0;
    if (!loaded || EFI_ERROR(boot->HandleProtocol(loaded->DeviceHandle, &simple_file_system_guid, (void **)&file_system))) return 0;
    if (!file_system || EFI_ERROR(file_system->OpenVolume(file_system, &root))) return 0;
    EFI_STATUS status = root->Open(
        root,
        &state,
        state_path,
        EFI_FILE_MODE_READ | EFI_FILE_MODE_WRITE,
        0
    );
    if (state) state->Close(state);
    root->Close(root);
    return !EFI_ERROR(status);
}

static void print_update_status(void) {
    BOOLEAN writable = update_storage_writable();
    BOOLEAN http = update_http_available();
    BOOLEAN snp = update_snp_available();
    BOOLEAN tcp4 = update_tcp4_available();
    char inactive_slot = current_slot == 'A' ? 'B' : 'A';
    console_write("FluxOS updater 0.1\n");
    console_write("Current: ");
    console_write(FLUXOS_VERSION);
    console_write(" (slot ");
    char slot_text[3] = {current_slot, ')', 0};
    console_write(slot_text);
    console_write("\nInactive: slot ");
    char inactive_text[2] = {inactive_slot, 0};
    console_write(inactive_text);
    console_write("\n");
    console_write("Storage: ");
    console_write(writable ? "writable\n" : "read-only or unavailable\n");
    console_write("Integrity: SHA-256 ready\n");
    console_write("Authenticity: ECDSA P-256 pinned key\n");
    FluxSlotState state;
    if (flux_ota_load_state(system_table, current_image_handle, &state)) {
        console_write("Channel: ");
        console_write(state.channel[0] ? state.channel : "not configured");
        console_write("\nAutomatic: ");
        console_write(state.automatic ? "on\n" : "off\n");
        console_write("Pending: ");
        char pending_text[2] = {state.pending, 0};
        console_write(pending_text);
        console_write("\n");
    }
    console_write("UEFI HTTP: ");
    console_write(http ? "available\n" : "not exposed by firmware\n");
    console_write("UEFI network: ");
    console_write(snp ? "SNP available\n" : "not exposed by firmware\n");
    console_write("UEFI TCP4: ");
    console_write(tcp4 ? "available\n" : "not exposed by firmware\n");
    FluxNetworkResult network_result = flux_network_ready()
        ? FLUX_NETWORK_OK
        : FLUX_NETWORK_UNAVAILABLE;
    console_write("lwIP IPv4: ");
    if (network_result == FLUX_NETWORK_OK) {
        console_write(flux_network_address());
        console_write("\n");
    } else {
        console_write("not started\n");
    }
    console_write("Use 'update check' to authenticate the channel.\n");
}

static BOOLEAN run_ota(BOOLEAN apply) {
    FluxOtaResult result = flux_ota_run(
        system_table,
        current_image_handle,
        FLUXOS_VERSION,
        current_slot,
        apply,
        console_write
    );
    if (result == FLUX_OTA_UPDATE_AVAILABLE || result == FLUX_OTA_ALREADY_CURRENT ||
        result == FLUX_OTA_OK) return 1;
    console_write("Update failed: ");
    console_write(flux_ota_result_text(result));
    console_write("\n");
    return 0;
}

static void print_network_status(void) {
    FluxNetworkResult result = flux_network_init(system_table);
    if (result == FLUX_NETWORK_OK) result = flux_network_wait_ready(8000);
    console_write("Network: ");
    if (result == FLUX_NETWORK_OK) {
        console_write("online\nIPv4: ");
        console_write(flux_network_address());
        console_write("\nTransport: UEFI SNP + lwIP\n");
    } else if (result == FLUX_NETWORK_DHCP_TIMEOUT) {
        console_write("DHCP timeout\n");
    } else {
        console_write("unavailable\n");
    }
}

static void print_info(void) {
    console_write("Kernel: FluxOS ARM64 ");
    console_write(FLUXOS_VERSION);
    console_write("\nSlot: ");
    char slot_text[2] = {current_slot, 0};
    console_write(slot_text);
    console_write("\n");
    console_write("ABI: AArch64 UEFI\n");
    console_write("Firmware revision: ");
    console_write_uint(system_table->FirmwareRevision);
    console_write("\nSystem table: ");
    console_write_hex((uint64_t)(UINTN)system_table);
    console_write("\nCommands executed: ");
    console_write_uint(command_count);
    console_write("\n");
}

static void print_history(void) {
    for (uint32_t index = 0; index < history_count; ++index) {
        char marker[7];
        static const char digits[] = "0123456789ABCDEF";
        marker[0] = digits[(history_marker[index] >> 4) & 0xF];
        marker[1] = digits[history_marker[index] & 0xF];
        marker[2] = ' ';
        marker[3] = history_success[index] ? 'O' : 'E';
        marker[4] = history_success[index] ? 'K' : 'R';
        marker[5] = ' ';
        marker[6] = 0;
        console_write(marker);
        console_write(history[index]);
        console_write("\n");
    }
}

static void execute_command(char *command) {
    while (*command == ' ') ++command;
    UINTN length = string_length(command);
    while (length && command[length - 1] == ' ') command[--length] = 0;
    if (!length) return;

    copy_string(active_command, command, sizeof(active_command));
    ui_reset_output();
    uint32_t history_slot = add_history(command);
    ++command_count;
    capture_output = 1;
    BOOLEAN success = 1;

    if (string_equal(command, "help")) {
        print_help();
    } else if (string_equal(command, "info")) {
        print_info();
    } else if (string_equal(command, "uname") || string_equal(command, "uname -a")) {
        console_write("FluxOS fluxos-arm64 ");
        console_write(FLUXOS_VERSION);
        console_write(" arm64 UEFI\n");
    } else if (string_equal(command, "arch")) {
        console_write("arm64\n");
    } else if (string_equal(command, "pwd")) {
        console_write(current_directory);
        console_write("\n");
    } else if (string_equal(command, "ls") || string_equal(command, "ls -l") ||
               string_equal(command, "ls -la") || string_equal(command, "ls -al")) {
        print_directory_listing(!string_equal(command, "ls"));
    } else if (string_equal(command, "cd")) {
        (void)change_directory("");
        console_write(current_directory);
        console_write("\n");
    } else if (string_starts_with(command, "cd ")) {
        const char *path = command + 3;
        while (*path == ' ') ++path;
        if (change_directory(path)) {
            console_write(current_directory);
            console_write("\n");
        } else {
            console_write("cd: no such directory: ");
            console_write(path);
            console_write("\n");
            success = 0;
        }
    } else if (string_equal(command, "date")) {
        print_date();
    } else if (string_equal(command, "uptime")) {
        console_write("up ");
        console_write_uint(uptime_seconds);
        console_write(" seconds\n");
    } else if (string_equal(command, "whoami")) {
        console_write("guest\n");
    } else if (string_equal(command, "hostname")) {
        console_write("fluxos-arm64\n");
    } else if (string_starts_with(command, "cat ")) {
        const char *path = command + 4;
        while (*path == ' ') ++path;
        if (!print_virtual_file(path)) {
            console_write("cat: no such file: ");
            console_write(path);
            console_write("\n");
            success = 0;
        }
    } else if (string_equal(command, "cat")) {
        console_write("cat: missing file operand\n");
        success = 0;
    } else if (string_equal(command, "version")) {
        console_write("FluxOS ARM64 kernel ");
        console_write(FLUXOS_VERSION);
        console_write(" slot ");
        char slot_text[2] = {current_slot, 0};
        console_write(slot_text);
        console_write("\n");
    } else if (string_equal(command, "history")) {
        print_history();
    } else if (string_equal(command, "update") || string_equal(command, "update status")) {
        print_update_status();
    } else if (string_equal(command, "update check")) {
        success = run_ota(0);
    } else if (string_equal(command, "update apply")) {
        success = run_ota(1);
    } else if (string_starts_with(command, "update channel ")) {
        const char *channel = command + 15;
        while (*channel == ' ') ++channel;
        success = channel[0] && flux_ota_set_channel(
            system_table,
            current_image_handle,
            channel
        );
        console_write(success ? "Update channel saved\n" : "Could not save update channel\n");
    } else if (string_equal(command, "update auto on") ||
               string_equal(command, "update auto off")) {
        BOOLEAN automatic = string_equal(command, "update auto on");
        success = flux_ota_set_automatic(system_table, current_image_handle, automatic);
        console_write(success ? (automatic ? "Automatic updates on\n" : "Automatic updates off\n") :
            "Could not save automatic update setting\n");
    } else if (string_equal(command, "net") || string_equal(command, "net status")) {
        print_network_status();
    } else if (string_equal(command, "clear")) {
        system_table->ConOut->ClearScreen(system_table->ConOut);
    } else if (string_starts_with(command, "echo ")) {
        console_write(command + 5);
        console_write("\n");
    } else if (string_equal(command, "echo")) {
        console_write("\n");
    } else {
        console_write("Command not found: ");
        console_write(command);
        console_write("\n");
        success = 0;
    }
    history_success[history_slot] = success;
    capture_output = 0;
    render_display();
}

static void refresh_clock_if_needed(void) {
    if (!flux_display_available()) return;
    EFI_TIME time;
    if (get_local_time(&time) && time.Second != last_clock_second) {
        ++uptime_seconds;
        render_display();
    }
}

static void read_command(char *buffer) {
    UINTN length = 0;
    memset(buffer, 0, INPUT_CAPACITY);
    for (;;) {
        EFI_INPUT_KEY key;
        EFI_STATUS status = system_table->ConIn->ReadKeyStroke(system_table->ConIn, &key);
        if (status == EFI_NOT_READY) {
            flux_network_poll();
            refresh_clock_if_needed();
            continue;
        }
        if (EFI_ERROR(status)) continue;

        if (key.UnicodeChar == '\r' || key.UnicodeChar == '\n') {
            if (!flux_display_available()) console_write("\n");
            buffer[length] = 0;
            current_input[0] = 0;
            render_display();
            return;
        }
        if (key.UnicodeChar == 8) {
            if (length) {
                --length;
                buffer[length] = 0;
                copy_string(current_input, buffer, sizeof(current_input));
                if (!flux_display_available()) console_write("\b \b");
                render_display();
            }
            continue;
        }
        if (key.UnicodeChar >= 32 && key.UnicodeChar <= 126 && length + 1 < INPUT_CAPACITY) {
            char one[2] = {(char)key.UnicodeChar, 0};
            buffer[length++] = one[0];
            buffer[length] = 0;
            copy_string(current_input, buffer, sizeof(current_input));
            if (!flux_display_available()) console_write(one);
            render_display();
        }
    }
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE image_handle, EFI_SYSTEM_TABLE *table) {
    (void)image_relocation_anchor;
    current_image_handle = image_handle;
    system_table = table;
    current_slot = detect_current_slot(image_handle);
    table->ConOut->Reset(table->ConOut, 0);
    table->ConIn->Reset(table->ConIn, 0);
    print_banner();
    ui_reset_output();
    copy_string(active_command, "system boot", sizeof(active_command));
    copy_string(
        ui_output[0],
        "FluxOS v" FLUXOS_VERSION " ARM64 UEFI semantic terminal",
        FLUX_UI_OUTPUT_COLS + 1
    );
    copy_string(
        ui_output[1],
        "SUCCESS  GOP framebuffer online",
        FLUX_UI_OUTPUT_COLS + 1
    );
    copy_string(
        ui_output[2],
        "loaded   BOOTAA64.EFI",
        FLUX_UI_OUTPUT_COLS + 1
    );
    copy_string(
        ui_output[3],
        "arch     arm64",
        FLUX_UI_OUTPUT_COLS + 1
    );
    copy_string(
        ui_output[4],
        "ready    UEFI command console",
        FLUX_UI_OUTPUT_COLS + 1
    );
    ui_output_count = 5;
    add_history("system boot");
    command_count = 1;
    (void)flux_display_init(table);
    render_display();
#ifndef FLUXOS_SKIP_CONFIRM
    confirm_current_slot();
#endif

    FluxSlotState boot_state;
    if (flux_ota_load_state(table, image_handle, &boot_state) &&
        boot_state.automatic && boot_state.channel[0]) {
        capture_output = 1;
        copy_string(active_command, "update auto", sizeof(active_command));
        ui_reset_output();
        (void)run_ota(1);
        capture_output = 0;
        render_display();
    }

    char command[INPUT_CAPACITY];
    for (;;) {
        console_write("guest@fluxos-arm64:/> ");
        render_display();
        read_command(command);
        execute_command(command);
    }
}
