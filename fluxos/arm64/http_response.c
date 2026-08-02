#include "http_response.h"

#include "runtime.h"

static char ascii_lower(char character) {
    return character >= 'A' && character <= 'Z'
        ? (char)(character + ('a' - 'A'))
        : character;
}

static BOOLEAN text_equal_case_insensitive(
    const char *left,
    UINTN left_length,
    const char *right
) {
    UINTN index = 0;
    while (right[index]) {
        if (index >= left_length || ascii_lower(left[index]) != ascii_lower(right[index])) return 0;
        ++index;
    }
    return index == left_length;
}

static BOOLEAN parse_decimal(const char *text, UINTN length, UINTN *value) {
    if (!length) return 0;
    UINTN parsed = 0;
    for (UINTN index = 0; index < length; ++index) {
        if (text[index] < '0' || text[index] > '9') return 0;
        UINTN next = parsed * 10 + (UINTN)(text[index] - '0');
        if (next < parsed) return 0;
        parsed = next;
    }
    *value = parsed;
    return 1;
}

static BOOLEAN parse_status(FluxHttpResponseParser *parser, UINTN line_end) {
    if (line_end < 12 || !text_equal_case_insensitive(parser->header, 5, "HTTP/")) return 0;
    UINTN position = 5;
    while (position < line_end && parser->header[position] != ' ') ++position;
    while (position < line_end && parser->header[position] == ' ') ++position;
    if (position + 3 > line_end) return 0;
    UINTN status = 0;
    if (!parse_decimal(parser->header + position, 3, &status)) return 0;
    parser->status_code = (uint32_t)status;
    return 1;
}

static BOOLEAN parse_header_line(
    FluxHttpResponseParser *parser,
    UINTN line_start,
    UINTN line_end
) {
    UINTN colon = line_start;
    while (colon < line_end && parser->header[colon] != ':') ++colon;
    if (colon == line_end) return 0;
    UINTN value_start = colon + 1;
    while (value_start < line_end &&
           (parser->header[value_start] == ' ' || parser->header[value_start] == '\t')) {
        ++value_start;
    }
    UINTN value_end = line_end;
    while (value_end > value_start &&
           (parser->header[value_end - 1] == ' ' || parser->header[value_end - 1] == '\t')) {
        --value_end;
    }
    UINTN name_length = colon - line_start;
    UINTN value_length = value_end - value_start;
    if (text_equal_case_insensitive(parser->header + line_start, name_length, "content-length")) {
        UINTN content_length = 0;
        if (parser->has_content_length ||
            !parse_decimal(parser->header + value_start, value_length, &content_length)) return 0;
        parser->content_length = content_length;
        parser->has_content_length = 1;
    } else if (text_equal_case_insensitive(
                   parser->header + line_start,
                   name_length,
                   "transfer-encoding"
               )) {
        return 0;
    }
    return 1;
}

static void parse_headers(FluxHttpResponseParser *parser) {
    UINTN line_start = 0;
    UINTN line_end = 0;
    while (line_end + 1 < parser->header_size &&
           !(parser->header[line_end] == '\r' && parser->header[line_end + 1] == '\n')) {
        ++line_end;
    }
    if (line_end + 1 >= parser->header_size || !parse_status(parser, line_end)) {
        parser->result = FLUX_HTTP_BAD_RESPONSE;
        return;
    }
    line_start = line_end + 2;
    while (line_start + 1 < parser->header_size) {
        line_end = line_start;
        while (line_end + 1 < parser->header_size &&
               !(parser->header[line_end] == '\r' && parser->header[line_end + 1] == '\n')) {
            ++line_end;
        }
        if (line_end == line_start) break;
        if (line_end + 1 >= parser->header_size ||
            !parse_header_line(parser, line_start, line_end)) {
            parser->result = FLUX_HTTP_BAD_RESPONSE;
            return;
        }
        line_start = line_end + 2;
    }
    if (parser->status_code < 200 || parser->status_code >= 300) {
        parser->result = FLUX_HTTP_STATUS_ERROR;
    } else if (!parser->has_content_length) {
        parser->result = FLUX_HTTP_BAD_RESPONSE;
    } else if (parser->content_length > parser->capacity) {
        parser->result = FLUX_HTTP_TOO_LARGE;
    }
}

void flux_http_response_init(
    FluxHttpResponseParser *parser,
    uint8_t *body,
    UINTN capacity
) {
    memset(parser, 0, sizeof(*parser));
    parser->body = body;
    parser->capacity = capacity;
    parser->result = FLUX_HTTP_OK;
}

BOOLEAN flux_http_response_feed(
    FluxHttpResponseParser *parser,
    const uint8_t *data,
    UINTN length
) {
    if (!parser || !data || parser->result != FLUX_HTTP_OK) return 0;
    for (UINTN index = 0; index < length; ++index) {
        uint8_t byte = data[index];
        if (!parser->header_complete) {
            if (parser->header_size + 1 >= sizeof(parser->header)) {
                parser->result = FLUX_HTTP_BAD_RESPONSE;
                return 0;
            }
            parser->header[parser->header_size++] = (char)byte;
            parser->header[parser->header_size] = 0;
            if (parser->header_size >= 4 &&
                parser->header[parser->header_size - 4] == '\r' &&
                parser->header[parser->header_size - 3] == '\n' &&
                parser->header[parser->header_size - 2] == '\r' &&
                parser->header[parser->header_size - 1] == '\n') {
                parser->header_complete = 1;
                parse_headers(parser);
                if (parser->result != FLUX_HTTP_OK) return 0;
            }
            continue;
        }
        if (parser->body_size >= parser->content_length) {
            parser->result = FLUX_HTTP_BAD_RESPONSE;
            return 0;
        }
        parser->body[parser->body_size++] = byte;
    }
    return 1;
}

FluxHttpResult flux_http_response_finish(
    FluxHttpResponseParser *parser,
    FluxHttpResponse *response
) {
    if (!parser || !response) return FLUX_HTTP_BAD_RESPONSE;
    if (parser->result == FLUX_HTTP_OK &&
        (!parser->header_complete || !parser->has_content_length ||
         parser->body_size != parser->content_length)) {
        parser->result = FLUX_HTTP_BAD_RESPONSE;
    }
    response->status_code = parser->status_code;
    response->body_size = parser->body_size;
    return parser->result;
}
