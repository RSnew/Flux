#ifndef FLUXOS_ARM64_HTTP_RESPONSE_H
#define FLUXOS_ARM64_HTTP_RESPONSE_H

#include "http_client.h"

#define FLUX_HTTP_HEADER_CAPACITY 1024

typedef struct {
    uint8_t *body;
    UINTN capacity;
    UINTN body_size;
    char header[FLUX_HTTP_HEADER_CAPACITY];
    UINTN header_size;
    UINTN content_length;
    uint32_t status_code;
    BOOLEAN header_complete;
    BOOLEAN has_content_length;
    FluxHttpResult result;
} FluxHttpResponseParser;

void flux_http_response_init(
    FluxHttpResponseParser *parser,
    uint8_t *body,
    UINTN capacity
);

BOOLEAN flux_http_response_feed(
    FluxHttpResponseParser *parser,
    const uint8_t *data,
    UINTN length
);

FluxHttpResult flux_http_response_finish(
    FluxHttpResponseParser *parser,
    FluxHttpResponse *response
);

#endif
