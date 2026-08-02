#include "http_client.h"

#include "http_response.h"
#include "network.h"
#include "runtime.h"

#include "lwip/dns.h"
#include "lwip/ip_addr.h"
#include "lwip/pbuf.h"
#include "lwip/tcp.h"

#define FLUX_HTTP_HOST_CAPACITY 128
#define FLUX_HTTP_PATH_CAPACITY 256
#define FLUX_HTTP_REQUEST_CAPACITY 512

typedef struct {
    char host[FLUX_HTTP_HOST_CAPACITY];
    char path[FLUX_HTTP_PATH_CAPACITY];
    uint16_t port;
} FluxParsedUrl;

typedef struct {
    struct tcp_pcb *pcb;
    FluxHttpResponseParser parser;
    FluxHttpResponse response;
    BOOLEAN done;
    FluxHttpResult result;
    uint32_t status_code;
    char request[FLUX_HTTP_REQUEST_CAPACITY];
    UINTN request_size;
} FluxHttpContext;

typedef struct {
    BOOLEAN done;
    BOOLEAN found;
    ip_addr_t address;
} FluxDnsContext;

static FluxDnsContext dns_context;
static BOOLEAN dns_inflight;

static BOOLEAN append_text(char *destination, UINTN capacity, UINTN *used, const char *text) {
    while (*text) {
        if (*used + 1 >= capacity) return 0;
        destination[(*used)++] = *text++;
    }
    destination[*used] = 0;
    return 1;
}

static BOOLEAN append_port(char *destination, UINTN capacity, UINTN *used, uint16_t port) {
    char digits[6];
    UINTN count = 0;
    do {
        digits[count++] = (char)('0' + port % 10);
        port = (uint16_t)(port / 10);
    } while (port && count < sizeof(digits));
    while (count) {
        char one[2] = {digits[--count], 0};
        if (!append_text(destination, capacity, used, one)) return 0;
    }
    return 1;
}

static BOOLEAN parse_url(const char *url, FluxParsedUrl *parsed) {
    const char prefix[] = "http://";
    if (!url || !parsed || !flux_string_starts_with(url, prefix)) return 0;
    const char *cursor = url + sizeof(prefix) - 1;
    UINTN host_length = 0;
    while (cursor[host_length] && cursor[host_length] != ':' && cursor[host_length] != '/') {
        if (host_length + 1 >= sizeof(parsed->host)) return 0;
        char character = cursor[host_length];
        if (!((character >= 'a' && character <= 'z') ||
              (character >= 'A' && character <= 'Z') ||
              (character >= '0' && character <= '9') || character == '.' || character == '-')) {
            return 0;
        }
        parsed->host[host_length] = cursor[host_length];
        ++host_length;
    }
    if (!host_length) return 0;
    parsed->host[host_length] = 0;
    cursor += host_length;
    parsed->port = 80;
    if (*cursor == ':') {
        ++cursor;
        uint32_t port = 0;
        UINTN digits = 0;
        while (*cursor >= '0' && *cursor <= '9') {
            port = port * 10 + (uint32_t)(*cursor++ - '0');
            ++digits;
            if (port > 65535) return 0;
        }
        if (!digits || !port) return 0;
        parsed->port = (uint16_t)port;
    }
    if (*cursor && *cursor != '/') return 0;
    if (!*cursor) {
        parsed->path[0] = '/';
        parsed->path[1] = 0;
        return 1;
    }
    UINTN path_length = flux_string_length(cursor);
    if (path_length + 1 > sizeof(parsed->path)) return 0;
    for (UINTN index = 0; index < path_length; ++index) {
        if ((uint8_t)cursor[index] < 33 || (uint8_t)cursor[index] > 126) return 0;
    }
    flux_copy_string(parsed->path, cursor, sizeof(parsed->path));
    return 1;
}

static void dns_callback(const char *name, const ip_addr_t *address, void *argument) {
    (void)name;
    FluxDnsContext *context = argument;
    if (address) {
        ip_addr_copy(context->address, *address);
        context->found = 1;
    }
    context->done = 1;
    dns_inflight = 0;
}

static FluxHttpResult resolve_host(
    const char *host,
    uint32_t timeout_ms,
    ip_addr_t *address
) {
    if (ipaddr_aton(host, address)) return FLUX_HTTP_OK;
    if (dns_inflight) return FLUX_HTTP_DNS_FAILED;
    memset(&dns_context, 0, sizeof(dns_context));
    err_t status = dns_gethostbyname(host, address, dns_callback, &dns_context);
    if (status == ERR_OK) return FLUX_HTTP_OK;
    if (status != ERR_INPROGRESS) return FLUX_HTTP_DNS_FAILED;
    dns_inflight = 1;
    uint32_t started = flux_network_now_ms();
    while (!dns_context.done && (uint32_t)(flux_network_now_ms() - started) < timeout_ms) {
        flux_network_poll();
        __asm__ volatile("yield");
    }
    if (!dns_context.done || !dns_context.found) return FLUX_HTTP_DNS_FAILED;
    ip_addr_copy(*address, dns_context.address);
    return FLUX_HTTP_OK;
}

static err_t receive_callback(void *argument, struct tcp_pcb *pcb, struct pbuf *packet, err_t error) {
    FluxHttpContext *context = argument;
    if (error != ERR_OK) {
        context->result = FLUX_HTTP_CONNECT_FAILED;
        context->done = 1;
        return error;
    }
    if (!packet) {
        context->result = flux_http_response_finish(&context->parser, &context->response);
        context->done = 1;
        context->pcb = 0;
        tcp_arg(pcb, 0);
        tcp_recv(pcb, 0);
        tcp_err(pcb, 0);
        return tcp_close(pcb);
    }

    for (struct pbuf *segment = packet; segment; segment = segment->next) {
        if (!flux_http_response_feed(&context->parser, segment->payload, segment->len)) {
            context->result = context->parser.result;
            tcp_recved(pcb, packet->tot_len);
            pbuf_free(packet);
            context->done = 1;
            context->pcb = 0;
            tcp_abort(pcb);
            return ERR_ABRT;
        }
    }
    tcp_recved(pcb, packet->tot_len);
    pbuf_free(packet);
    return ERR_OK;
}

static void error_callback(void *argument, err_t error) {
    (void)error;
    FluxHttpContext *context = argument;
    context->pcb = 0;
    context->result = FLUX_HTTP_CONNECT_FAILED;
    context->done = 1;
}

static err_t connected_callback(void *argument, struct tcp_pcb *pcb, err_t error) {
    FluxHttpContext *context = argument;
    if (error != ERR_OK) {
        context->result = FLUX_HTTP_CONNECT_FAILED;
        context->done = 1;
        return error;
    }
    err_t status = tcp_write(
        pcb,
        context->request,
        (uint16_t)context->request_size,
        TCP_WRITE_FLAG_COPY
    );
    if (status == ERR_OK) status = tcp_output(pcb);
    if (status != ERR_OK) {
        context->result = FLUX_HTTP_CONNECT_FAILED;
        context->done = 1;
        context->pcb = 0;
        tcp_abort(pcb);
        return ERR_ABRT;
    }
    return status;
}

static BOOLEAN build_request(FluxHttpContext *context, const FluxParsedUrl *url) {
    UINTN used = 0;
    if (!append_text(context->request, sizeof(context->request), &used, "GET ") ||
        !append_text(context->request, sizeof(context->request), &used, url->path) ||
        !append_text(context->request, sizeof(context->request), &used, " HTTP/1.1\r\nHost: ") ||
        !append_text(context->request, sizeof(context->request), &used, url->host)) return 0;
    if (url->port != 80) {
        if (!append_text(context->request, sizeof(context->request), &used, ":") ||
            !append_port(context->request, sizeof(context->request), &used, url->port)) return 0;
    }
    if (!append_text(
            context->request,
            sizeof(context->request),
            &used,
            "\r\nUser-Agent: FluxOS-Updater/1\r\nAccept: */*\r\nConnection: close\r\n\r\n"
        )) return 0;
    context->request_size = used;
    return 1;
}

FluxHttpResult flux_http_get(
    const char *url,
    uint8_t *body,
    UINTN capacity,
    uint32_t timeout_ms,
    FluxHttpResponse *response
) {
    if (!body || !capacity || !response || !flux_network_ready()) return FLUX_HTTP_CONNECT_FAILED;
    FluxParsedUrl parsed;
    if (!parse_url(url, &parsed)) return FLUX_HTTP_BAD_URL;

    ip_addr_t address;
    FluxHttpResult resolve_result = resolve_host(parsed.host, timeout_ms, &address);
    if (resolve_result != FLUX_HTTP_OK) return resolve_result;

    FluxHttpContext context;
    memset(&context, 0, sizeof(context));
    flux_http_response_init(&context.parser, body, capacity);
    context.result = FLUX_HTTP_CONNECT_FAILED;
    if (!build_request(&context, &parsed)) return FLUX_HTTP_BAD_URL;

    context.pcb = tcp_new_ip_type(IPADDR_TYPE_V4);
    if (!context.pcb) return FLUX_HTTP_CONNECT_FAILED;
    tcp_arg(context.pcb, &context);
    tcp_recv(context.pcb, receive_callback);
    tcp_err(context.pcb, error_callback);
    err_t status = tcp_connect(context.pcb, &address, parsed.port, connected_callback);
    if (status != ERR_OK) {
        tcp_abort(context.pcb);
        return FLUX_HTTP_CONNECT_FAILED;
    }

    uint32_t started = flux_network_now_ms();
    while (!context.done && (uint32_t)(flux_network_now_ms() - started) < timeout_ms) {
        flux_network_poll();
        __asm__ volatile("yield");
    }
    if (!context.done) {
        if (context.pcb) {
            tcp_arg(context.pcb, 0);
            tcp_recv(context.pcb, 0);
            tcp_err(context.pcb, 0);
            tcp_abort(context.pcb);
        }
        return FLUX_HTTP_TIMEOUT;
    }
    *response = context.response;
    return context.result;
}

const char *flux_http_result_text(FluxHttpResult result) {
    switch (result) {
        case FLUX_HTTP_OK: return "ok";
        case FLUX_HTTP_BAD_URL: return "bad URL";
        case FLUX_HTTP_DNS_FAILED: return "DNS failed";
        case FLUX_HTTP_CONNECT_FAILED: return "connection failed";
        case FLUX_HTTP_TIMEOUT: return "timeout";
        case FLUX_HTTP_BAD_RESPONSE: return "bad response";
        case FLUX_HTTP_STATUS_ERROR: return "HTTP status error";
        case FLUX_HTTP_TOO_LARGE: return "response too large";
    }
    return "unknown error";
}
