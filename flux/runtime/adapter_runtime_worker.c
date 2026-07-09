#include "adapter_runtime_c_api.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FLUX_AR_MAX_ID 128
#define FLUX_AR_MAX_BACKEND 64
#define FLUX_AR_MAX_ATTACHED 2
#define FLUX_AR_MODEL_MAGIC 0x464c555841524d4fULL
#define FLUX_AR_ADAPTER_MAGIC 0x464c555841524144ULL

struct flux_ar_attached_adapter {
    char adapter_id[FLUX_AR_MAX_ID];
    char base_model_id[FLUX_AR_MAX_ID];
    char dtype[16];
    uint32_t rank;
    float scale;
};

struct flux_ar_model_handle {
    uint64_t magic;
    char base_model_id[FLUX_AR_MAX_ID];
    char backend[FLUX_AR_MAX_BACKEND];
    size_t attached_count;
    struct flux_ar_attached_adapter attached[FLUX_AR_MAX_ATTACHED];
};

struct flux_ar_adapter_handle {
    uint64_t magic;
    char adapter_id[FLUX_AR_MAX_ID];
    char base_model_id[FLUX_AR_MAX_ID];
    char dtype[16];
    uint32_t rank;
    int open;
};

static const char *flux_ar_default_backend(const char *backend) {
    return backend && backend[0] ? backend : "llama.cpp";
}

static const char *flux_ar_default_base_model_id(const char *base_model_id) {
    return base_model_id && base_model_id[0] ? base_model_id : "qwen2.5-1.5b";
}

static void flux_ar_copy(char *dst, size_t dst_len, const char *src) {
    if (dst_len == 0) {
        return;
    }
    if (!src) {
        src = "";
    }
    snprintf(dst, dst_len, "%s", src);
}

static int flux_ar_is_mock_backend(const char *backend) {
    return strcmp(backend, "mock-adapter-runtime") == 0 || strcmp(backend, "mock") == 0;
}

static int flux_ar_set_response(
    flux_ar_response_json *out_response,
    int ok,
    const char *format,
    ...) {
    va_list args;
    va_list args_copy;
    int needed;
    char *data;

    if (!out_response) {
        return 1;
    }
    out_response->data = NULL;
    out_response->len = 0;
    out_response->ok = ok;

    va_start(args, format);
    va_copy(args_copy, args);
    needed = vsnprintf(NULL, 0, format, args);
    va_end(args);
    if (needed < 0) {
        va_end(args_copy);
        return 1;
    }

    data = (char *)malloc((size_t)needed + 1);
    if (!data) {
        va_end(args_copy);
        return 1;
    }
    if (vsnprintf(data, (size_t)needed + 1, format, args_copy) != needed) {
        va_end(args_copy);
        free(data);
        return 1;
    }
    va_end(args_copy);

    out_response->data = data;
    out_response->len = (size_t)needed;
    out_response->ok = ok;
    return 0;
}

static int flux_ar_appendf(char *dst, size_t dst_len, size_t *used, const char *format, ...) {
    va_list args;
    int needed;

    if (!dst || !used || *used >= dst_len) {
        return 1;
    }

    va_start(args, format);
    needed = vsnprintf(dst + *used, dst_len - *used, format, args);
    va_end(args);
    if (needed < 0 || (size_t)needed >= dst_len - *used) {
        return 1;
    }
    *used += (size_t)needed;
    return 0;
}

static int flux_ar_format_attached_adapters(
    const flux_ar_model_handle *model,
    char *dst,
    size_t dst_len) {
    size_t used = 0;
    size_t i;

    if (flux_ar_appendf(dst, dst_len, &used, "[")) {
        return 1;
    }
    for (i = 0; i < model->attached_count; ++i) {
        const struct flux_ar_attached_adapter *adapter = &model->attached[i];
        if (i > 0 && flux_ar_appendf(dst, dst_len, &used, ",")) {
            return 1;
        }
        if (flux_ar_appendf(
                dst,
                dst_len,
                &used,
                "{\"adapter_id\":\"%s\",\"base_model_id\":\"%s\","
                "\"domain\":\"mock\",\"dtype\":\"%s\",\"rank\":%u,"
                "\"scale\":%.6f,\"status\":\"stable\"}",
                adapter->adapter_id,
                adapter->base_model_id,
                adapter->dtype,
                adapter->rank,
                (double)adapter->scale)) {
            return 1;
        }
    }
    return flux_ar_appendf(dst, dst_len, &used, "]");
}

static int flux_ar_find_attached_adapter(const flux_ar_model_handle *model, const char *adapter_id) {
    size_t i;

    for (i = 0; i < model->attached_count; ++i) {
        if (strcmp(model->attached[i].adapter_id, adapter_id) == 0) {
            return (int)i;
        }
    }
    return -1;
}

static void flux_ar_remove_attached_adapter(flux_ar_model_handle *model, size_t index) {
    size_t i;

    if (index >= model->attached_count) {
        return;
    }
    for (i = index; i + 1 < model->attached_count; ++i) {
        model->attached[i] = model->attached[i + 1];
    }
    memset(&model->attached[model->attached_count - 1], 0, sizeof(model->attached[0]));
    model->attached_count -= 1;
}

static int flux_ar_error_response(
    flux_ar_response_json *out_response,
    const char *operation,
    const char *backend,
    const char *code,
    const char *message) {
    return flux_ar_set_response(
        out_response,
        0,
        "{\"ok\":false,\"operation\":\"%s\",\"backend\":\"%s\","
        "\"error\":{\"code\":\"%s\",\"message\":\"%s\","
        "\"retryable\":false,\"details\":{}}}",
        operation,
        backend,
        code,
        message);
}

static void flux_ar_adapter_id_from_path(char *dst, size_t dst_len, const char *path) {
    const char *start = path;
    const char *cursor;
    size_t len;

    if (!path || !path[0]) {
        flux_ar_copy(dst, dst_len, "mock_adapter");
        return;
    }
    for (cursor = path; *cursor; ++cursor) {
        if (*cursor == '/' || *cursor == '\\') {
            start = cursor + 1;
        }
    }
    len = strcspn(start, ".");
    if (len == 0 || len >= dst_len) {
        flux_ar_copy(dst, dst_len, "mock_adapter");
        return;
    }
    memcpy(dst, start, len);
    dst[len] = '\0';
}

FLUX_AR_API int flux_ar_model_open(
    const flux_ar_model_open_request *request,
    flux_ar_model_handle **out_model,
    flux_ar_response_json *out_response) {
    const char *backend;
    const char *base_model_id;
    flux_ar_model_handle *model;

    if (!out_model) {
        return flux_ar_error_response(
            out_response,
            "Model.open",
            "unknown",
            "invalid_request",
            "out_model must not be null");
    }
    *out_model = NULL;
    if (!request || !request->base_path || !request->base_path[0]) {
        return flux_ar_error_response(
            out_response,
            "Model.open",
            "unknown",
            "invalid_request",
            "base_path must be non-empty");
    }

    backend = flux_ar_default_backend(request->backend);
    base_model_id = flux_ar_default_base_model_id(request->base_model_id);
    if (!flux_ar_is_mock_backend(backend)) {
        return flux_ar_error_response(
            out_response,
            "Model.open",
            backend,
            "backend_unavailable",
            "llama.cpp backend is unavailable in this C ABI worker");
    }

    model = (flux_ar_model_handle *)calloc(1, sizeof(*model));
    if (!model) {
        return flux_ar_error_response(
            out_response,
            "Model.open",
            backend,
            "allocation_failed",
            "model handle allocation failed");
    }
    model->magic = FLUX_AR_MODEL_MAGIC;
    flux_ar_copy(model->base_model_id, sizeof(model->base_model_id), base_model_id);
    flux_ar_copy(model->backend, sizeof(model->backend), backend);
    *out_model = model;

    return flux_ar_set_response(
        out_response,
        1,
        "{\"ok\":true,\"operation\":\"Model.open\",\"backend\":\"%s\","
        "\"base_model_id\":\"%s\",\"attached_adapters\":[]}",
        model->backend,
        model->base_model_id);
}

FLUX_AR_API int flux_ar_adapter_open(
    const flux_ar_adapter_open_request *request,
    flux_ar_adapter_handle **out_adapter,
    flux_ar_response_json *out_response) {
    flux_ar_adapter_handle *adapter;

    if (!out_adapter) {
        return flux_ar_error_response(
            out_response,
            "Adapter.open",
            "adpt-mmap",
            "invalid_request",
            "out_adapter must not be null");
    }
    *out_adapter = NULL;
    if (!request || !request->path || !request->path[0]) {
        return flux_ar_error_response(
            out_response,
            "Adapter.open",
            "adpt-mmap",
            "invalid_request",
            "path must be non-empty");
    }

    adapter = (flux_ar_adapter_handle *)calloc(1, sizeof(*adapter));
    if (!adapter) {
        return flux_ar_error_response(
            out_response,
            "Adapter.open",
            "adpt-mmap",
            "allocation_failed",
            "adapter handle allocation failed");
    }
    adapter->magic = FLUX_AR_ADAPTER_MAGIC;
    adapter->open = 1;
    adapter->rank = 8;
    flux_ar_adapter_id_from_path(adapter->adapter_id, sizeof(adapter->adapter_id), request->path);
    flux_ar_copy(adapter->base_model_id, sizeof(adapter->base_model_id), "qwen2.5-1.5b");
    flux_ar_copy(adapter->dtype, sizeof(adapter->dtype), "f16");
    *out_adapter = adapter;

    return flux_ar_set_response(
        out_response,
        1,
        "{\"ok\":true,\"operation\":\"Adapter.open\",\"backend\":\"adpt-mmap\","
        "\"adapter\":{\"adapter_id\":\"%s\",\"base_model_id\":\"%s\","
        "\"dtype\":\"%s\",\"rank\":%u}}",
        adapter->adapter_id,
        adapter->base_model_id,
        adapter->dtype,
        adapter->rank);
}

FLUX_AR_API int flux_ar_model_attach_adapter(
    const flux_ar_attach_request *request,
    flux_ar_response_json *out_response) {
    const char *adapter_id;
    const char *base_model_id;
    const char *dtype;
    uint32_t rank;
    int existing_index;
    size_t i;
    struct flux_ar_attached_adapter *slot;
    char attached_json[1024];

    if (!request || !request->model || !request->adapter) {
        return flux_ar_error_response(
            out_response,
            "Model.attach_adapter",
            "mock-adapter-runtime",
            "invalid_request",
            "model and adapter handles are required");
    }
    if (request->model->magic != FLUX_AR_MODEL_MAGIC
        || request->adapter->magic != FLUX_AR_ADAPTER_MAGIC
        || !request->adapter->open) {
        return flux_ar_error_response(
            out_response,
            "Model.attach_adapter",
            request->model->backend,
            "invalid_request",
            "invalid or closed handle");
    }
    if (request->scale <= 0.0f) {
        return flux_ar_error_response(
            out_response,
            "Model.attach_adapter",
            request->model->backend,
            "invalid_request",
            "scale must be positive");
    }

    adapter_id = request->adapter_id && request->adapter_id[0]
        ? request->adapter_id
        : request->adapter->adapter_id;
    base_model_id = request->base_model_id && request->base_model_id[0]
        ? request->base_model_id
        : request->adapter->base_model_id;
    dtype = request->dtype && request->dtype[0] ? request->dtype : request->adapter->dtype;
    rank = request->rank ? request->rank : request->adapter->rank;
    if (strcmp(base_model_id, request->model->base_model_id) != 0) {
        return flux_ar_error_response(
            out_response,
            "Model.attach_adapter",
            request->model->backend,
            "incompatible_adapter",
            "adapter base_model_id does not match model base_model_id");
    }

    existing_index = flux_ar_find_attached_adapter(request->model, adapter_id);
    for (i = 0; i < request->model->attached_count; ++i) {
        if ((int)i != existing_index && strcmp(request->model->attached[i].dtype, dtype) != 0) {
            return flux_ar_error_response(
                out_response,
                "Model.attach_adapter",
                request->model->backend,
                "incompatible_adapter",
                "adapter dtype does not match attached adapter dtype");
        }
    }
    if (existing_index >= 0) {
        flux_ar_remove_attached_adapter(request->model, (size_t)existing_index);
    } else if (request->model->attached_count >= FLUX_AR_MAX_ATTACHED) {
        return flux_ar_error_response(
            out_response,
            "Model.attach_adapter",
            request->model->backend,
            "adapter_limit_exceeded",
            "at most two adapters can be attached");
    }

    slot = &request->model->attached[request->model->attached_count];
    flux_ar_copy(slot->adapter_id, sizeof(slot->adapter_id), adapter_id);
    flux_ar_copy(slot->base_model_id, sizeof(slot->base_model_id), base_model_id);
    flux_ar_copy(slot->dtype, sizeof(slot->dtype), dtype);
    slot->rank = rank;
    slot->scale = request->scale;
    request->model->attached_count += 1;

    if (flux_ar_format_attached_adapters(request->model, attached_json, sizeof(attached_json))) {
        return flux_ar_error_response(
            out_response,
            "Model.attach_adapter",
            request->model->backend,
            "allocation_failed",
            "attached adapter JSON buffer is too small");
    }
    return flux_ar_set_response(
        out_response,
        1,
        "{\"ok\":true,\"operation\":\"Model.attach_adapter\",\"backend\":\"%s\","
        "\"base_model_id\":\"%s\",\"attached_adapters\":%s}",
        request->model->backend,
        request->model->base_model_id,
        attached_json);
}

FLUX_AR_API int flux_ar_model_detach_adapter(
    flux_ar_model_handle *model,
    const char *adapter_id,
    flux_ar_response_json *out_response) {
    int existing_index;
    char attached_json[1024];

    if (!model || model->magic != FLUX_AR_MODEL_MAGIC || !adapter_id || !adapter_id[0]) {
        return flux_ar_error_response(
            out_response,
            "Model.detach_adapter",
            "mock-adapter-runtime",
            "invalid_request",
            "model handle and adapter_id are required");
    }
    existing_index = flux_ar_find_attached_adapter(model, adapter_id);
    if (existing_index < 0) {
        return flux_ar_error_response(
            out_response,
            "Model.detach_adapter",
            model->backend,
            "adapter_not_attached",
            "adapter is not attached");
    }
    flux_ar_remove_attached_adapter(model, (size_t)existing_index);
    if (flux_ar_format_attached_adapters(model, attached_json, sizeof(attached_json))) {
        return flux_ar_error_response(
            out_response,
            "Model.detach_adapter",
            model->backend,
            "allocation_failed",
            "attached adapter JSON buffer is too small");
    }
    return flux_ar_set_response(
        out_response,
        1,
        "{\"ok\":true,\"operation\":\"Model.detach_adapter\",\"backend\":\"%s\","
        "\"base_model_id\":\"%s\",\"attached_adapters\":%s}",
        model->backend,
        model->base_model_id,
        attached_json);
}

FLUX_AR_API int flux_ar_model_generate(
    const flux_ar_generate_request *request,
    flux_ar_response_json *out_response) {
    char attached_json[1024];

    if (!request || !request->model || request->model->magic != FLUX_AR_MODEL_MAGIC) {
        return flux_ar_error_response(
            out_response,
            "Model.generate",
            "mock-adapter-runtime",
            "invalid_request",
            "model handle is required");
    }
    if (!request->prompt || request->prompt_len == 0 || request->max_tokens == 0) {
        return flux_ar_error_response(
            out_response,
            "Model.generate",
            request->model->backend,
            "invalid_request",
            "prompt and max_tokens are required");
    }

    if (flux_ar_format_attached_adapters(request->model, attached_json, sizeof(attached_json))) {
        return flux_ar_error_response(
            out_response,
            "Model.generate",
            request->model->backend,
            "allocation_failed",
            "attached adapter JSON buffer is too small");
    }
    return flux_ar_set_response(
        out_response,
        1,
        "{\"ok\":true,\"operation\":\"Model.generate\",\"backend\":\"%s\","
        "\"base_model_id\":\"%s\","
        "\"prompt_hash\":\"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\","
        "\"max_tokens\":%u,\"attached_adapters\":%s,"
        "\"text\":\"mock C ABI backend attached_count=%zu\"}",
        request->model->backend,
        request->model->base_model_id,
        request->max_tokens,
        attached_json,
        request->model->attached_count);
}

FLUX_AR_API int flux_ar_adapter_close(
    flux_ar_adapter_handle *adapter,
    flux_ar_response_json *out_response) {
    const char *adapter_id = adapter ? adapter->adapter_id : "";

    if (!adapter || adapter->magic != FLUX_AR_ADAPTER_MAGIC) {
        return flux_ar_error_response(
            out_response,
            "Adapter.close",
            "adpt-mmap",
            "invalid_request",
            "adapter handle is required");
    }
    adapter->open = 0;
    return flux_ar_set_response(
        out_response,
        1,
        "{\"ok\":true,\"operation\":\"Adapter.close\",\"backend\":\"adpt-mmap\","
        "\"adapter_id\":\"%s\"}",
        adapter_id);
}

FLUX_AR_API void flux_ar_model_free(flux_ar_model_handle *model) {
    free(model);
}

FLUX_AR_API void flux_ar_adapter_free(flux_ar_adapter_handle *adapter) {
    free(adapter);
}

FLUX_AR_API void flux_ar_response_json_free(flux_ar_response_json *response) {
    if (!response) {
        return;
    }
    free(response->data);
    response->data = NULL;
    response->len = 0;
    response->ok = 0;
}

int main(int argc, char **argv) {
    flux_ar_response_json response = {0};
    flux_ar_model_handle *model = NULL;
    flux_ar_adapter_handle *adapter = NULL;
    flux_ar_adapter_handle *code_adapter = NULL;
    flux_ar_model_open_request model_request = {
        "/models/qwen2.5-1.5b.gguf",
        "qwen2.5-1.5b",
        "mock-adapter-runtime",
    };
    flux_ar_adapter_open_request adapter_request = {
        "security_stable_v1.adpt",
    };
    flux_ar_adapter_open_request code_adapter_request = {
        "code_candidate_v1.adpt",
    };
    flux_ar_attach_request attach_request = {0};
    flux_ar_generate_request generate_request = {0};
    int status = 0;

    if (argc != 2 || strcmp(argv[1], "abi-smoke") != 0) {
        fprintf(stderr, "usage: %s abi-smoke\n", argv[0]);
        return 2;
    }

    if (flux_ar_model_open(&model_request, &model, &response) != 0) {
        status = 1;
        goto done;
    }
    flux_ar_response_json_free(&response);

    if (flux_ar_adapter_open(&adapter_request, &adapter, &response) != 0) {
        status = 1;
        goto done;
    }
    flux_ar_response_json_free(&response);

    if (flux_ar_adapter_open(&code_adapter_request, &code_adapter, &response) != 0) {
        status = 1;
        goto done;
    }
    flux_ar_response_json_free(&response);

    attach_request.model = model;
    attach_request.adapter = adapter;
    attach_request.adapter_id = "security_stable_v1";
    attach_request.base_model_id = "qwen2.5-1.5b";
    attach_request.dtype = "f16";
    attach_request.rank = 8;
    attach_request.scale = 0.75f;
    if (flux_ar_model_attach_adapter(&attach_request, &response) != 0) {
        status = 1;
        goto done;
    }
    flux_ar_response_json_free(&response);

    attach_request.adapter = code_adapter;
    attach_request.adapter_id = "code_candidate_v1";
    attach_request.scale = 0.50f;
    if (flux_ar_model_attach_adapter(&attach_request, &response) != 0) {
        status = 1;
        goto done;
    }
    flux_ar_response_json_free(&response);

    generate_request.model = model;
    generate_request.prompt = "Explain safe password hashing.";
    generate_request.prompt_len = strlen(generate_request.prompt);
    generate_request.max_tokens = 8;
    if (flux_ar_model_generate(&generate_request, &response) != 0) {
        status = 1;
        goto done;
    }
    if (response.data) {
        puts(response.data);
    }

done:
    flux_ar_response_json_free(&response);
    if (adapter) {
        flux_ar_adapter_close(adapter, &response);
        flux_ar_response_json_free(&response);
    }
    if (code_adapter) {
        flux_ar_adapter_close(code_adapter, &response);
        flux_ar_response_json_free(&response);
    }
    flux_ar_adapter_free(adapter);
    flux_ar_adapter_free(code_adapter);
    flux_ar_model_free(model);
    return status;
}
