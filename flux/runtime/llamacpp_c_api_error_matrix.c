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

struct matrix_state {
    const char * case_id;
    const char * error_code;
    const char * operation;
    const char * message;
    int return_code;

    struct llama_model * model;
    struct llama_context * ctx;
    struct llama_adapter_lora * adapter;

    bool failure_injection;
    const char * failure_stage;
    bool backend_initialized;
    bool model_loaded;
    bool context_create_attempted;
    bool context_created;
    bool lora_load_attempted;
    bool lora_loaded;
    bool lora_attach_attempted;
    bool lora_attach_native_call_attempted;
    bool lora_attach_succeeded;
    bool lora_detach_attempted;
    bool lora_detached;
    bool second_detach_attempted;
    bool second_detach_guarded;
    bool adapter_freed;
    bool adapter_double_free_guarded;
    bool context_freed;
    bool context_double_free_guarded;
    bool model_freed;
    bool model_double_free_guarded;
    bool backend_freed;
    bool backend_double_free_guarded;

    int32_t attach_result;
    int32_t detach_result;
    int32_t second_detach_result;

    int64_t ggml_backend_load_all_us;
    int64_t backend_init_us;
    int64_t model_load_us;
    int64_t context_init_us;
    int64_t lora_load_us;
    int64_t lora_attach_us;
    int64_t lora_detach_us;
    int64_t adapter_free_us;
    int64_t context_free_us;
    int64_t model_free_us;
    int64_t backend_free_us;
    int64_t total_us;

    uint64_t rss_before_bytes;
    uint64_t rss_after_model_load_bytes;
    uint64_t rss_after_context_init_bytes;
    uint64_t rss_after_lora_load_bytes;
    uint64_t rss_after_lora_attach_bytes;
    uint64_t rss_after_cleanup_bytes;
    uint64_t model_size_bytes;
    uint64_t model_n_params;
    int32_t model_n_layer;
    uint32_t actual_n_ctx;
    int32_t actual_n_threads;

    char cleanup_order[384];
};

static void append_cleanup(struct matrix_state * state, const char * item) {
    if (state->cleanup_order[0] != '\0') {
        strncat(state->cleanup_order, ",", sizeof(state->cleanup_order) - strlen(state->cleanup_order) - 1);
    }
    strncat(state->cleanup_order, item, sizeof(state->cleanup_order) - strlen(state->cleanup_order) - 1);
}

static void free_adapter_once(struct matrix_state * state, bool guard_only) {
    if (state->adapter) {
        const int64_t start_us = llama_time_us();
        llama_adapter_lora_free(state->adapter);
        state->adapter_free_us += llama_time_us() - start_us;
        state->adapter_freed = true;
        state->adapter = NULL;
        append_cleanup(state, "llama_adapter_lora_free");
    } else if (guard_only) {
        state->adapter_double_free_guarded = true;
    }
}

static void free_context_once(struct matrix_state * state, bool guard_only) {
    if (state->ctx) {
        const int64_t start_us = llama_time_us();
        llama_free(state->ctx);
        state->context_free_us += llama_time_us() - start_us;
        state->context_freed = true;
        state->ctx = NULL;
        append_cleanup(state, "llama_free");
    } else if (guard_only) {
        state->context_double_free_guarded = true;
    }
}

static void free_model_once(struct matrix_state * state, bool guard_only) {
    if (state->model) {
        const int64_t start_us = llama_time_us();
        llama_model_free(state->model);
        state->model_free_us += llama_time_us() - start_us;
        state->model_freed = true;
        state->model = NULL;
        append_cleanup(state, "llama_model_free");
    } else if (guard_only) {
        state->model_double_free_guarded = true;
    }
}

static void free_backend_once(struct matrix_state * state, bool guard_only) {
    if (state->backend_initialized) {
        const int64_t start_us = llama_time_us();
        llama_backend_free();
        state->backend_free_us += llama_time_us() - start_us;
        state->backend_freed = true;
        state->backend_initialized = false;
        append_cleanup(state, "llama_backend_free");
    } else if (guard_only) {
        state->backend_double_free_guarded = true;
    }
}

static void detach_once(struct matrix_state * state, bool guard_only) {
    if (state->ctx && state->lora_attach_succeeded) {
        const int64_t start_us = llama_time_us();
        state->lora_detach_attempted = true;
        state->detach_result = llama_set_adapters_lora(state->ctx, NULL, 0, NULL);
        state->lora_detach_us += llama_time_us() - start_us;
        append_cleanup(state, "llama_set_adapters_lora_NULL");
        if (state->detach_result == 0) {
            state->lora_detached = true;
            state->lora_attach_succeeded = false;
        }
    } else if (guard_only) {
        state->second_detach_attempted = true;
        state->second_detach_guarded = true;
        state->second_detach_result = 1;
    }
}

static void cleanup_all(struct matrix_state * state) {
    if (state->ctx && state->lora_attach_succeeded) {
        detach_once(state, false);
    }
    free_adapter_once(state, false);
    free_context_once(state, false);
    free_model_once(state, false);
    free_backend_once(state, false);
    state->rss_after_cleanup_bytes = current_rss_bytes();
}

static void load_model(struct matrix_state * state, const char * model_path, int requested_n_ctx, int requested_n_threads) {
    int64_t start_us = llama_time_us();
    ggml_backend_load_all();
    state->ggml_backend_load_all_us = llama_time_us() - start_us;

    start_us = llama_time_us();
    llama_backend_init();
    state->backend_init_us = llama_time_us() - start_us;
    state->backend_initialized = true;

    struct llama_model_params model_params = llama_model_default_params();
    model_params.use_mmap = true;
    model_params.use_mlock = false;
    model_params.n_gpu_layers = 0;

    start_us = llama_time_us();
    state->model = llama_model_load_from_file(model_path, model_params);
    state->model_load_us = llama_time_us() - start_us;
    state->rss_after_model_load_bytes = current_rss_bytes();
    if (!state->model) {
        state->error_code = "model_open_failed";
        state->operation = "Model.open";
        state->message = "llama_model_load_from_file returned NULL";
        state->return_code = 2;
        return;
    }
    state->model_loaded = true;
    state->model_size_bytes = llama_model_size(state->model);
    state->model_n_params = llama_model_n_params(state->model);
    state->model_n_layer = llama_model_n_layer(state->model);

    if (strcmp(state->case_id, "failed_context_creation") == 0) {
        state->failure_injection = true;
        state->failure_stage = "llama_init_from_model";
        state->context_create_attempted = true;
        state->error_code = "context_creation_failed";
        state->operation = "Model.open";
        state->message = "deterministic context creation failure injection";
        state->return_code = 3;
        return;
    }

    struct llama_context_params context_params = llama_context_default_params();
    context_params.n_ctx = (uint32_t) requested_n_ctx;
    context_params.n_batch = (uint32_t) requested_n_ctx;
    context_params.n_ubatch = (uint32_t) requested_n_ctx;
    context_params.n_seq_max = 1;
    context_params.n_threads = requested_n_threads;
    context_params.n_threads_batch = requested_n_threads;

    start_us = llama_time_us();
    state->context_create_attempted = true;
    state->ctx = llama_init_from_model(state->model, context_params);
    state->context_init_us = llama_time_us() - start_us;
    state->rss_after_context_init_bytes = current_rss_bytes();
    if (!state->ctx) {
        state->error_code = "context_creation_failed";
        state->operation = "Model.open";
        state->message = "llama_init_from_model returned NULL";
        state->return_code = 3;
        return;
    }
    state->context_created = true;
    state->actual_n_ctx = llama_n_ctx(state->ctx);
    state->actual_n_threads = llama_n_threads(state->ctx);
}

static void load_lora(struct matrix_state * state, const char * lora_path) {
    const int64_t start_us = llama_time_us();
    state->lora_load_attempted = true;
    state->adapter = llama_adapter_lora_init(state->model, lora_path);
    state->lora_load_us = llama_time_us() - start_us;
    state->rss_after_lora_load_bytes = current_rss_bytes();
    if (!state->adapter) {
        state->error_code = "lora_load_failed";
        state->operation = "Model.attach_adapter";
        state->message = "llama_adapter_lora_init returned NULL";
        state->return_code = 4;
        return;
    }
    state->lora_loaded = true;
}

static void attach_lora(struct matrix_state * state, float scale) {
    state->lora_attach_attempted = true;
    struct llama_adapter_lora * adapters[1] = {state->adapter};
    float scales[1] = {scale};

    const int64_t start_us = llama_time_us();
    if (strcmp(state->case_id, "failed_lora_attach") == 0) {
        state->failure_injection = true;
        state->failure_stage = "llama_set_adapters_lora";
        state->attach_result = -9001;
    } else {
        state->lora_attach_native_call_attempted = true;
        state->attach_result = llama_set_adapters_lora(state->ctx, adapters, 1, scales);
    }
    state->lora_attach_us = llama_time_us() - start_us;
    state->rss_after_lora_attach_bytes = current_rss_bytes();
    if (state->attach_result != 0) {
        state->error_code = "lora_attach_failed";
        state->operation = "Model.attach_adapter";
        state->message = "llama_set_adapters_lora returned a non-zero status";
        state->return_code = 5;
        return;
    }
    state->lora_attach_succeeded = true;
}

static void run_case(struct matrix_state * state, const char * model_path, const char * lora_path, int n_ctx, int n_threads) {
    const int64_t total_start_us = llama_time_us();
    state->rss_before_bytes = current_rss_bytes();

    load_model(state, model_path, n_ctx, n_threads);
    if (state->return_code != 0) {
        cleanup_all(state);
        state->total_us = llama_time_us() - total_start_us;
        return;
    }

    if (strcmp(state->case_id, "failed_context_creation") == 0) {
        cleanup_all(state);
        state->total_us = llama_time_us() - total_start_us;
        return;
    }

    load_lora(state, lora_path);
    if (state->return_code != 0) {
        cleanup_all(state);
        state->total_us = llama_time_us() - total_start_us;
        return;
    }

    attach_lora(state, 1.0f);
    if (state->return_code != 0) {
        cleanup_all(state);
        state->total_us = llama_time_us() - total_start_us;
        return;
    }

    if (strcmp(state->case_id, "double_detach_free_guardrails") == 0) {
        detach_once(state, false);
        detach_once(state, true);
        free_adapter_once(state, false);
        free_adapter_once(state, true);
        free_context_once(state, false);
        free_context_once(state, true);
        free_model_once(state, false);
        free_model_once(state, true);
        free_backend_once(state, false);
        free_backend_once(state, true);
        state->rss_after_cleanup_bytes = current_rss_bytes();
        state->error_code = "native_handle_already_released";
        state->operation = "Model.detach_adapter";
        state->message = "double detach/free request was guarded without calling native free twice";
        state->return_code = 7;
        state->total_us = llama_time_us() - total_start_us;
        return;
    }

    state->error_code = "invalid_request";
    state->operation = "llamacpp_c_api_error_matrix";
    state->message = "unsupported error matrix case";
    state->return_code = 64;
    cleanup_all(state);
    state->total_us = llama_time_us() - total_start_us;
}

static void print_state(const struct matrix_state * state, const char * model_path, const char * lora_path, int n_ctx, int n_threads) {
    puts("llamacpp_c_api_error_matrix failed");
    printf("schema_version=1\n");
    printf("case_id=%s\n", state->case_id);
    printf("backend=llama.cpp-c-api\n");
    printf("operation=%s\n", state->operation);
    printf("error_code=%s\n", state->error_code);
    printf("message=%s\n", state->message);
    printf("retryable=0\n");
    printf("return_code=%d\n", state->return_code);
    printf("model_path=%s\n", model_path);
    printf("lora_path=%s\n", lora_path);
    printf("requested_n_ctx=%d\n", n_ctx);
    printf("requested_n_threads=%d\n", n_threads);
    printf("actual_n_ctx=%u\n", state->actual_n_ctx);
    printf("actual_n_threads=%d\n", state->actual_n_threads);
    printf("failure_injection=%d\n", bool_int(state->failure_injection));
    printf("failure_stage=%s\n", state->failure_stage);
    printf("model_use_mmap=1\n");
    printf("model_use_mlock=0\n");
    printf("model_n_gpu_layers=0\n");
    printf("backend_initialized=%d\n", bool_int(state->backend_initialized || state->backend_freed));
    printf("backend_freed=%d\n", bool_int(state->backend_freed));
    printf("model_loaded=%d\n", bool_int(state->model_loaded));
    printf("model_freed=%d\n", bool_int(state->model_freed));
    printf("context_create_attempted=%d\n", bool_int(state->context_create_attempted));
    printf("context_created=%d\n", bool_int(state->context_created));
    printf("context_freed=%d\n", bool_int(state->context_freed));
    printf("lora_load_attempted=%d\n", bool_int(state->lora_load_attempted));
    printf("lora_loaded=%d\n", bool_int(state->lora_loaded));
    printf("lora_attach_attempted=%d\n", bool_int(state->lora_attach_attempted));
    printf("lora_attach_native_call_attempted=%d\n", bool_int(state->lora_attach_native_call_attempted));
    printf("lora_attach_succeeded=%d\n", bool_int(state->lora_attach_succeeded));
    printf("lora_detach_attempted=%d\n", bool_int(state->lora_detach_attempted));
    printf("lora_detached=%d\n", bool_int(state->lora_detached));
    printf("second_detach_attempted=%d\n", bool_int(state->second_detach_attempted));
    printf("second_detach_guarded=%d\n", bool_int(state->second_detach_guarded));
    printf("adapter_freed=%d\n", bool_int(state->adapter_freed));
    printf("adapter_double_free_guarded=%d\n", bool_int(state->adapter_double_free_guarded));
    printf("context_double_free_guarded=%d\n", bool_int(state->context_double_free_guarded));
    printf("model_double_free_guarded=%d\n", bool_int(state->model_double_free_guarded));
    printf("backend_double_free_guarded=%d\n", bool_int(state->backend_double_free_guarded));
    printf("attach_result=%d\n", state->attach_result);
    printf("detach_result=%d\n", state->detach_result);
    printf("second_detach_result=%d\n", state->second_detach_result);
    printf("active_lora_count_after_cleanup=0\n");
    printf("tokens_generated=0\n");
    printf("cleanup_order=%s\n", state->cleanup_order);
    printf("all_acquired_handles_released=%d\n", bool_int(
        (!state->model_loaded || state->model_freed)
        && (!state->context_created || state->context_freed)
        && (!state->lora_loaded || state->adapter_freed)
        && state->backend_freed
    ));
    printf("model_size_bytes=%llu\n", (unsigned long long) state->model_size_bytes);
    printf("model_n_params=%llu\n", (unsigned long long) state->model_n_params);
    printf("model_n_layer=%d\n", state->model_n_layer);
    printf("ggml_backend_load_all_us=%lld\n", (long long) state->ggml_backend_load_all_us);
    printf("backend_init_us=%lld\n", (long long) state->backend_init_us);
    printf("model_load_us=%lld\n", (long long) state->model_load_us);
    printf("context_init_us=%lld\n", (long long) state->context_init_us);
    printf("lora_load_us=%lld\n", (long long) state->lora_load_us);
    printf("lora_attach_us=%lld\n", (long long) state->lora_attach_us);
    printf("lora_detach_us=%lld\n", (long long) state->lora_detach_us);
    printf("adapter_free_us=%lld\n", (long long) state->adapter_free_us);
    printf("context_free_us=%lld\n", (long long) state->context_free_us);
    printf("model_free_us=%lld\n", (long long) state->model_free_us);
    printf("backend_free_us=%lld\n", (long long) state->backend_free_us);
    printf("total_us=%lld\n", (long long) state->total_us);
    printf("rss_before_bytes=%llu\n", (unsigned long long) state->rss_before_bytes);
    printf("rss_after_model_load_bytes=%llu\n", (unsigned long long) state->rss_after_model_load_bytes);
    printf("rss_after_context_init_bytes=%llu\n", (unsigned long long) state->rss_after_context_init_bytes);
    printf("rss_after_lora_load_bytes=%llu\n", (unsigned long long) state->rss_after_lora_load_bytes);
    printf("rss_after_lora_attach_bytes=%llu\n", (unsigned long long) state->rss_after_lora_attach_bytes);
    printf("rss_after_cleanup_bytes=%llu\n", (unsigned long long) state->rss_after_cleanup_bytes);
    printf("max_rss_bytes=%llu\n", (unsigned long long) max_rss_bytes());
    printf("supports_mmap=%d\n", bool_int(llama_supports_mmap()));
    printf("supports_mlock=%d\n", bool_int(llama_supports_mlock()));
    printf("supports_gpu_offload=%d\n", bool_int(llama_supports_gpu_offload()));
}

int main(int argc, char ** argv) {
    if (argc < 4) {
        fputs("usage: llamacpp_c_api_error_matrix <case_id> <base_model.gguf> <lora_adapter.gguf> [n_ctx] [n_threads]\n", stderr);
        return 64;
    }

    struct matrix_state state = {
        .case_id = argv[1],
        .error_code = "internal_error",
        .operation = "llamacpp_c_api_error_matrix",
        .message = "case did not set a deterministic error",
        .return_code = 0,
        .failure_stage = "none",
        .attach_result = -1,
        .detach_result = -1,
        .second_detach_result = -1,
    };

    if (
        strcmp(state.case_id, "failed_context_creation") != 0
        && strcmp(state.case_id, "failed_lora_attach") != 0
        && strcmp(state.case_id, "double_detach_free_guardrails") != 0
    ) {
        fprintf(stderr, "unsupported case_id: %s\n", state.case_id);
        return 64;
    }

    const char * model_path = argv[2];
    const char * lora_path = argv[3];
    const int n_ctx = argc >= 5 ? parse_positive_int(argv[4], 128) : 128;
    const int n_threads = argc >= 6 ? parse_positive_int(argv[5], 4) : 4;

    llama_log_set(quiet_llama_log, NULL);
    run_case(&state, model_path, lora_path, n_ctx, n_threads);
    print_state(&state, model_path, lora_path, n_ctx, n_threads);
    return state.return_code;
}
