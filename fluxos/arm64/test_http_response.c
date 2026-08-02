#include "http_response.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

static void test_split_response(void) {
    uint8_t body[8];
    FluxHttpResponseParser parser;
    FluxHttpResponse response;
    flux_http_response_init(&parser, body, sizeof(body));
    static const char first[] = "HTTP/1.1 200 OK\r\nCont";
    static const char second[] = "ent-Length: 3\r\nX-Test: yes\r\n\r\na";
    assert(flux_http_response_feed(&parser, (const uint8_t *)first, sizeof(first) - 1));
    assert(flux_http_response_feed(&parser, (const uint8_t *)second, sizeof(second) - 1));
    assert(flux_http_response_feed(&parser, (const uint8_t *)"bc", 2));
    assert(flux_http_response_finish(&parser, &response) == FLUX_HTTP_OK);
    assert(response.status_code == 200);
    assert(response.body_size == 3);
    assert(memcmp(body, "abc", 3) == 0);
}

static void test_truncated_response(void) {
    uint8_t body[8];
    FluxHttpResponseParser parser;
    FluxHttpResponse response;
    static const char message[] = "HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nabc";
    flux_http_response_init(&parser, body, sizeof(body));
    assert(flux_http_response_feed(&parser, (const uint8_t *)message, sizeof(message) - 1));
    assert(flux_http_response_finish(&parser, &response) == FLUX_HTTP_BAD_RESPONSE);
}

static void test_rejections(void) {
    uint8_t body[3];
    FluxHttpResponseParser parser;
    static const char too_large[] = "HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\n";
    flux_http_response_init(&parser, body, sizeof(body));
    assert(!flux_http_response_feed(&parser, (const uint8_t *)too_large, sizeof(too_large) - 1));
    assert(parser.result == FLUX_HTTP_TOO_LARGE);

    static const char chunked[] =
        "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nContent-Length: 0\r\n\r\n";
    flux_http_response_init(&parser, body, sizeof(body));
    assert(!flux_http_response_feed(&parser, (const uint8_t *)chunked, sizeof(chunked) - 1));
    assert(parser.result == FLUX_HTTP_BAD_RESPONSE);

    static const char error[] = "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n";
    flux_http_response_init(&parser, body, sizeof(body));
    assert(!flux_http_response_feed(&parser, (const uint8_t *)error, sizeof(error) - 1));
    assert(parser.result == FLUX_HTTP_STATUS_ERROR);

    static const char extra[] = "HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabcX";
    flux_http_response_init(&parser, body, sizeof(body));
    assert(!flux_http_response_feed(&parser, (const uint8_t *)extra, sizeof(extra) - 1));
    assert(parser.result == FLUX_HTTP_BAD_RESPONSE);
}

int main(void) {
    test_split_response();
    test_truncated_response();
    test_rejections();
    puts("arm64 HTTP response parser: ok");
    return 0;
}
