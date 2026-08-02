#ifndef FLUXOS_ARM64_HTTP_CLIENT_H
#define FLUXOS_ARM64_HTTP_CLIENT_H

#include "uefi.h"

typedef enum {
    FLUX_HTTP_OK = 0,
    FLUX_HTTP_BAD_URL,
    FLUX_HTTP_DNS_FAILED,
    FLUX_HTTP_CONNECT_FAILED,
    FLUX_HTTP_TIMEOUT,
    FLUX_HTTP_BAD_RESPONSE,
    FLUX_HTTP_STATUS_ERROR,
    FLUX_HTTP_TOO_LARGE,
} FluxHttpResult;

typedef struct {
    uint32_t status_code;
    UINTN body_size;
} FluxHttpResponse;

FluxHttpResult flux_http_get(
    const char *url,
    uint8_t *body,
    UINTN capacity,
    uint32_t timeout_ms,
    FluxHttpResponse *response
);

const char *flux_http_result_text(FluxHttpResult result);

#endif
