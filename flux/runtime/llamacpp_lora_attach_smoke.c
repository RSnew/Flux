#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>

#ifdef __APPLE__
#include <libproc.h>
#include <unistd.h>
#elif defined(__linux__)
#include <unistd.h>
#endif

#include <ggml.h>
#include <ggml-backend.h>
#include <llama.h>

static void quiet_llama_log(enum ggml_log_level level, const char * text, void * user_data) {
    (void) level;
    (void) text;
    (void) user_data;
}

static int bool_int(bool value) {
    return value ? 1 : 0;
}

static uint64_t current_rss_bytes(void) {
#ifdef __APPLE__
    struct proc_taskinfo info;
    const int result = proc_pidinfo(getpid(), PROC_PIDTASKINFO, 0, &info, sizeof(info));
    if (result == (int) sizeof(info)) {
        return (uint64_t) info.pti_resident_size;
    }
    return 0;
#elif defined(__linux__)
    FILE * statm = fopen("/proc/self/statm", "r");
    if (!statm) {
        return 0;
    }
    unsigned long pages_total = 0;
    unsigned long pages_resident = 0;
    const int parsed = fscanf(statm, "%lu %lu", &pages_total, &pages_resident);
    fclose(statm);
    if (parsed != 2) {
        return 0;
    }
    const long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0) {
        return 0;
    }
    return (uint64_t) pages_resident * (uint64_t) page_size;
#else
    return 0;
#endif
}

static uint64_t max_rss_bytes(void) {
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage) != 0) {
        return 0;
    }
#ifdef __APPLE__
    return (uint64_t) usage.ru_maxrss;
#else
    return (uint64_t) usage.ru_maxrss * 1024ULL;
#endif
}

static int parse_positive_int(const char * text, int fallback) {
    if (!text || !text[0]) {
        return fallback;
    }
    char * end = NULL;
    const long value = strtol(text, &end, 10);
    if (!end || *end != '\0' || value <= 0 || value > 1048576L) {
        return fallback;
    }
    return (int) value;
}

static float parse_positive_float(const char * text, float fallback) {
    if (!text || !text[0]) {
        return fallback;
    }
    char * end = NULL;
    const float value = strtof(text, &end);
    if (!end || *end != '\0' || value <= 0.0f) {
        return fallback;
    }
    return value;
}

static void sanitize_line(char * text) {
    if (!text) {
        return;
    }
    for (char * cursor = text; *cursor; ++cursor) {
        if (*cursor == '\n' || *cursor == '\r') {
            *cursor = ' ';
        }
    }
}

int main(int argc, char ** argv) {
    if (argc < 3) {
        fputs(
            "usage: llamacpp_lora_attach_smoke <base_model.gguf> <lora_adapter.gguf> "
            "[n_ctx] [n_threads] [scale]\n",
            stderr
        );
        return 64;
    }

    const char * model_path = argv[1];
    const char * lora_path = argv[2];
    const int requested_n_ctx = argc >= 4 ? parse_positive_int(argv[3], 128) : 128;
    const int requested_n_threads = argc >= 5 ? parse_positive_int(argv[4], 4) : 4;
    const float requested_scale = argc >= 6 ? parse_positive_float(argv[5], 1.0f) : 1.0f;

    struct llama_model * model = NULL;
    struct llama_context * ctx = NULL;
    struct llama_adapter_lora * adapter = NULL;

    int return_code = 0;
    int32_t attach_result = -1;
    int32_t detach_result = -1;
    bool backend_initialized = false;
    bool model_loaded = false;
    bool context_created = false;
    bool lora_loaded = false;
    bool lora_attach_succeeded = false;
    bool lora_detach_attempted = false;
    bool lora_detached = false;
    bool lora_freed = false;
    bool context_freed = false;
    bool model_freed = false;
    bool backend_freed = false;

    int64_t backend_init_us = 0;
    int64_t ggml_backend_load_all_us = 0;
    int64_t model_load_us = 0;
    int64_t context_init_us = 0;
    int64_t lora_load_us = 0;
    int64_t lora_attach_us = 0;
    int64_t lora_detach_us = 0;
    int64_t lora_free_us = 0;
    int64_t context_free_us = 0;
    int64_t model_free_us = 0;
    int64_t backend_free_us = 0;

    uint64_t rss_before_bytes = current_rss_bytes();
    uint64_t rss_after_backend_init_bytes = 0;
    uint64_t rss_after_model_load_bytes = 0;
    uint64_t rss_after_context_init_bytes = 0;
    uint64_t rss_after_lora_load_bytes = 0;
    uint64_t rss_after_lora_attach_bytes = 0;
    uint64_t rss_after_lora_detach_bytes = 0;
    uint64_t rss_after_lora_free_bytes = 0;
    uint64_t rss_after_context_free_bytes = 0;
    uint64_t rss_after_model_free_bytes = 0;
    uint64_t rss_after_backend_free_bytes = 0;

    uint64_t model_size_bytes = 0;
    uint64_t model_n_params = 0;
    int32_t model_n_layer = 0;
    uint32_t actual_n_ctx = 0;
    int32_t actual_n_threads = 0;
    char model_desc[256] = {0};

    llama_log_set(quiet_llama_log, NULL);

    const int64_t total_start_us = llama_time_us();
    int64_t step_start_us = llama_time_us();
    ggml_backend_load_all();
    ggml_backend_load_all_us = llama_time_us() - step_start_us;

    step_start_us = llama_time_us();
    llama_backend_init();
    backend_init_us = llama_time_us() - step_start_us;
    backend_initialized = true;
    rss_after_backend_init_bytes = current_rss_bytes();

    struct llama_model_params model_params = llama_model_default_params();
    model_params.use_mmap = true;
    model_params.use_mlock = false;
    model_params.n_gpu_layers = 0;

    step_start_us = llama_time_us();
    model = llama_model_load_from_file(model_path, model_params);
    model_load_us = llama_time_us() - step_start_us;
    rss_after_model_load_bytes = current_rss_bytes();
    if (!model) {
        fputs("llamacpp_lora_attach_smoke model_open_failed\n", stderr);
        return_code = 2;
        goto cleanup;
    }
    model_loaded = true;

    model_size_bytes = llama_model_size(model);
    model_n_params = llama_model_n_params(model);
    model_n_layer = llama_model_n_layer(model);
    if (llama_model_desc(model, model_desc, sizeof(model_desc)) < 0) {
        model_desc[0] = '\0';
    }
    sanitize_line(model_desc);

    struct llama_context_params context_params = llama_context_default_params();
    context_params.n_ctx = (uint32_t) requested_n_ctx;
    context_params.n_batch = (uint32_t) requested_n_ctx;
    context_params.n_ubatch = (uint32_t) requested_n_ctx;
    context_params.n_seq_max = 1;
    context_params.n_threads = requested_n_threads;
    context_params.n_threads_batch = requested_n_threads;

    step_start_us = llama_time_us();
    ctx = llama_init_from_model(model, context_params);
    context_init_us = llama_time_us() - step_start_us;
    rss_after_context_init_bytes = current_rss_bytes();
    if (!ctx) {
        fputs("llamacpp_lora_attach_smoke context_create_failed\n", stderr);
        return_code = 3;
        goto cleanup;
    }
    context_created = true;
    actual_n_ctx = llama_n_ctx(ctx);
    actual_n_threads = llama_n_threads(ctx);

    step_start_us = llama_time_us();
    adapter = llama_adapter_lora_init(model, lora_path);
    lora_load_us = llama_time_us() - step_start_us;
    rss_after_lora_load_bytes = current_rss_bytes();
    if (!adapter) {
        fputs("llamacpp_lora_attach_smoke lora_load_failed\n", stderr);
        return_code = 4;
        goto cleanup;
    }
    lora_loaded = true;

    struct llama_adapter_lora * adapters[1] = {adapter};
    float scales[1] = {requested_scale};
    step_start_us = llama_time_us();
    attach_result = llama_set_adapters_lora(ctx, adapters, 1, scales);
    lora_attach_us = llama_time_us() - step_start_us;
    rss_after_lora_attach_bytes = current_rss_bytes();
    if (attach_result != 0) {
        fputs("llamacpp_lora_attach_smoke lora_attach_failed\n", stderr);
        return_code = 5;
        goto cleanup;
    }
    lora_attach_succeeded = true;

    step_start_us = llama_time_us();
    lora_detach_attempted = true;
    detach_result = llama_set_adapters_lora(ctx, NULL, 0, NULL);
    lora_detach_us = llama_time_us() - step_start_us;
    rss_after_lora_detach_bytes = current_rss_bytes();
    if (detach_result != 0) {
        fputs("llamacpp_lora_attach_smoke lora_detach_failed\n", stderr);
        return_code = 6;
        goto cleanup;
    }
    lora_detached = true;

cleanup:
    if (ctx && lora_loaded && !lora_detach_attempted) {
        step_start_us = llama_time_us();
        lora_detach_attempted = true;
        detach_result = llama_set_adapters_lora(ctx, NULL, 0, NULL);
        lora_detach_us = llama_time_us() - step_start_us;
        if (detach_result == 0) {
            lora_detached = true;
        } else if (return_code == 0) {
            return_code = 6;
        }
    }
    if (rss_after_lora_detach_bytes == 0) {
        rss_after_lora_detach_bytes = current_rss_bytes();
    }

    if (adapter) {
        step_start_us = llama_time_us();
        llama_adapter_lora_free(adapter);
        lora_free_us = llama_time_us() - step_start_us;
        lora_freed = true;
        adapter = NULL;
    }
    rss_after_lora_free_bytes = current_rss_bytes();

    if (ctx) {
        step_start_us = llama_time_us();
        llama_free(ctx);
        context_free_us = llama_time_us() - step_start_us;
        context_freed = true;
        ctx = NULL;
    }
    rss_after_context_free_bytes = current_rss_bytes();

    if (model) {
        step_start_us = llama_time_us();
        llama_model_free(model);
        model_free_us = llama_time_us() - step_start_us;
        model_freed = true;
        model = NULL;
    }
    rss_after_model_free_bytes = current_rss_bytes();

    if (backend_initialized) {
        step_start_us = llama_time_us();
        llama_backend_free();
        backend_free_us = llama_time_us() - step_start_us;
        backend_freed = true;
    }
    rss_after_backend_free_bytes = current_rss_bytes();

    const int64_t total_us = llama_time_us() - total_start_us;

    if (return_code == 0) {
        puts("llamacpp_lora_attach_smoke ok");
    } else {
        puts("llamacpp_lora_attach_smoke failed");
    }
    printf("operation=lora_attach_detach\n");
    printf("backend=llama.cpp-c-api\n");
    printf("source=flux/runtime/llamacpp_lora_attach_smoke.c\n");
    printf("model_path=%s\n", model_path);
    printf("lora_path=%s\n", lora_path);
    printf("model_use_mmap=%d\n", bool_int(true));
    printf("model_use_mlock=%d\n", bool_int(false));
    printf("model_n_gpu_layers=0\n");
    printf("requested_n_ctx=%d\n", requested_n_ctx);
    printf("actual_n_ctx=%u\n", actual_n_ctx);
    printf("requested_n_threads=%d\n", requested_n_threads);
    printf("actual_n_threads=%d\n", actual_n_threads);
    printf("requested_scale=%.6f\n", (double) requested_scale);
    printf("backend_initialized=%d\n", bool_int(backend_initialized));
    printf("backend_freed=%d\n", bool_int(backend_freed));
    printf("model_loaded=%d\n", bool_int(model_loaded));
    printf("model_freed=%d\n", bool_int(model_freed));
    printf("context_created=%d\n", bool_int(context_created));
    printf("context_freed=%d\n", bool_int(context_freed));
    printf("lora_loaded=%d\n", bool_int(lora_loaded));
    printf("lora_attach_succeeded=%d\n", bool_int(lora_attach_succeeded));
    printf("lora_detach_attempted=%d\n", bool_int(lora_detach_attempted));
    printf("lora_detached=%d\n", bool_int(lora_detached));
    printf("lora_freed=%d\n", bool_int(lora_freed));
    printf("attach_result=%d\n", attach_result);
    printf("detach_result=%d\n", detach_result);
    printf("active_lora_count_after_detach=0\n");
    printf("tokens_generated=0\n");
    printf("cleanup_order=llama_set_adapters_lora_NULL,llama_adapter_lora_free,llama_free,llama_model_free,llama_backend_free\n");
    printf("supports_mmap=%d\n", bool_int(llama_supports_mmap()));
    printf("supports_mlock=%d\n", bool_int(llama_supports_mlock()));
    printf("supports_gpu_offload=%d\n", bool_int(llama_supports_gpu_offload()));
    printf("llama_max_devices=%zu\n", llama_max_devices());
    printf("model_size_bytes=%llu\n", (unsigned long long) model_size_bytes);
    printf("model_n_params=%llu\n", (unsigned long long) model_n_params);
    printf("model_n_layer=%d\n", model_n_layer);
    printf("model_desc=%s\n", model_desc);
    printf("ggml_backend_load_all_us=%lld\n", (long long) ggml_backend_load_all_us);
    printf("backend_init_us=%lld\n", (long long) backend_init_us);
    printf("model_load_us=%lld\n", (long long) model_load_us);
    printf("context_init_us=%lld\n", (long long) context_init_us);
    printf("lora_load_us=%lld\n", (long long) lora_load_us);
    printf("lora_attach_us=%lld\n", (long long) lora_attach_us);
    printf("lora_detach_us=%lld\n", (long long) lora_detach_us);
    printf("lora_free_us=%lld\n", (long long) lora_free_us);
    printf("context_free_us=%lld\n", (long long) context_free_us);
    printf("model_free_us=%lld\n", (long long) model_free_us);
    printf("backend_free_us=%lld\n", (long long) backend_free_us);
    printf("total_us=%lld\n", (long long) total_us);
    printf("rss_before_bytes=%llu\n", (unsigned long long) rss_before_bytes);
    printf("rss_after_backend_init_bytes=%llu\n", (unsigned long long) rss_after_backend_init_bytes);
    printf("rss_after_model_load_bytes=%llu\n", (unsigned long long) rss_after_model_load_bytes);
    printf("rss_after_context_init_bytes=%llu\n", (unsigned long long) rss_after_context_init_bytes);
    printf("rss_after_lora_load_bytes=%llu\n", (unsigned long long) rss_after_lora_load_bytes);
    printf("rss_after_lora_attach_bytes=%llu\n", (unsigned long long) rss_after_lora_attach_bytes);
    printf("rss_after_lora_detach_bytes=%llu\n", (unsigned long long) rss_after_lora_detach_bytes);
    printf("rss_after_lora_free_bytes=%llu\n", (unsigned long long) rss_after_lora_free_bytes);
    printf("rss_after_context_free_bytes=%llu\n", (unsigned long long) rss_after_context_free_bytes);
    printf("rss_after_model_free_bytes=%llu\n", (unsigned long long) rss_after_model_free_bytes);
    printf("rss_after_backend_free_bytes=%llu\n", (unsigned long long) rss_after_backend_free_bytes);
    printf("max_rss_bytes=%llu\n", (unsigned long long) max_rss_bytes());

    return return_code;
}
