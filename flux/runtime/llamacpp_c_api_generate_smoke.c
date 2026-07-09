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

static bool string_eq(const char * left, const char * right) {
    return strcmp(left, right) == 0;
}

static void append_cleanup(char * dest, size_t dest_size, const char * item) {
    if (dest_size == 0 || !item || !item[0]) {
        return;
    }
    const size_t used = strlen(dest);
    if (used >= dest_size) {
        return;
    }
    const char * comma = used == 0 ? "" : ",";
    (void) snprintf(dest + used, dest_size - used, "%s%s", comma, item);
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

static void append_csv_token(char * dest, size_t dest_size, llama_token token) {
    const size_t used = strlen(dest);
    if (used >= dest_size) {
        return;
    }
    const char * comma = used == 0 ? "" : ",";
    (void) snprintf(dest + used, dest_size - used, "%s%d", comma, (int) token);
}

static void append_piece_as_ascii_preview(char * dest, size_t dest_size, const char * piece, int32_t piece_len) {
    size_t used = strlen(dest);
    for (int32_t i = 0; i < piece_len && used + 1 < dest_size; ++i) {
        const unsigned char value = (unsigned char) piece[i];
        if (value == '\n' || value == '\r' || value == '\t') {
            dest[used++] = ' ';
        } else if (value >= 32 && value <= 126) {
            dest[used++] = (char) value;
        } else {
            dest[used++] = '.';
        }
    }
    dest[used] = '\0';
}

static bool append_piece_as_hex(char * dest, size_t dest_size, const char * piece, int32_t piece_len) {
    static const char hex[] = "0123456789abcdef";
    size_t used = strlen(dest);
    for (int32_t i = 0; i < piece_len; ++i) {
        if (used + 2 >= dest_size) {
            return false;
        }
        const unsigned char value = (unsigned char) piece[i];
        dest[used++] = hex[value >> 4];
        dest[used++] = hex[value & 0x0f];
    }
    dest[used] = '\0';
    return true;
}

static int tokenize_prompt(
    const struct llama_vocab * vocab,
    const char * prompt,
    llama_token ** out_tokens,
    int32_t * out_count,
    int32_t * out_capacity
) {
    const size_t prompt_len = strlen(prompt);
    if (prompt_len > (size_t) INT32_MAX - 16U) {
        return 1;
    }
    int32_t capacity = (int32_t) prompt_len + 16;
    if (capacity < 32) {
        capacity = 32;
    }

    llama_token * tokens = (llama_token *) calloc((size_t) capacity, sizeof(llama_token));
    if (!tokens) {
        return 2;
    }

    int32_t count = llama_tokenize(
        vocab,
        prompt,
        (int32_t) prompt_len,
        tokens,
        capacity,
        true,
        false
    );
    if (count < 0) {
        capacity = -count;
        llama_token * resized = (llama_token *) realloc(tokens, (size_t) capacity * sizeof(llama_token));
        if (!resized) {
            free(tokens);
            return 2;
        }
        tokens = resized;
        count = llama_tokenize(
            vocab,
            prompt,
            (int32_t) prompt_len,
            tokens,
            capacity,
            true,
            false
        );
    }
    if (count <= 0) {
        free(tokens);
        return 3;
    }

    *out_tokens = tokens;
    *out_count = count;
    *out_capacity = capacity;
    return 0;
}

static int fill_batch(struct llama_batch * batch, llama_token token, llama_pos pos, bool logits) {
    if (!batch || !batch->token || !batch->pos || !batch->n_seq_id || !batch->seq_id || !batch->logits) {
        return 1;
    }
    batch->n_tokens = 1;
    batch->token[0] = token;
    batch->pos[0] = pos;
    batch->n_seq_id[0] = 1;
    batch->seq_id[0][0] = 0;
    batch->logits[0] = logits ? 1 : 0;
    return 0;
}

static int fill_prompt_batch(struct llama_batch * batch, const llama_token * tokens, int32_t n_tokens) {
    if (!batch || !batch->token || !batch->pos || !batch->n_seq_id || !batch->seq_id || !batch->logits) {
        return 1;
    }
    batch->n_tokens = n_tokens;
    for (int32_t i = 0; i < n_tokens; ++i) {
        batch->token[i] = tokens[i];
        batch->pos[i] = i;
        batch->n_seq_id[i] = 1;
        batch->seq_id[i][0] = 0;
        batch->logits[i] = i == n_tokens - 1 ? 1 : 0;
    }
    return 0;
}

int main(int argc, char ** argv) {
    if (argc < 3) {
        fputs(
            "usage: llamacpp_c_api_generate_smoke <base_model.gguf> <lora_adapter.gguf> "
            "[prompt] [max_tokens] [n_ctx] [n_threads] [scale] [failure_case]\n",
            stderr
        );
        return 64;
    }

    const char * model_path = argv[1];
    const char * lora_path = argv[2];
    const char * prompt = argc >= 4 ? argv[3] : "Say ok.";
    int requested_max_tokens = argc >= 5 ? parse_positive_int(argv[4], 4) : 4;
    if (requested_max_tokens > 8) {
        requested_max_tokens = 8;
    }
    const int requested_n_ctx = argc >= 6 ? parse_positive_int(argv[5], 256) : 256;
    const int requested_n_threads = argc >= 7 ? parse_positive_int(argv[6], 4) : 4;
    const float requested_scale = argc >= 8 ? parse_positive_float(argv[7], 1.0f) : 1.0f;
    const char * failure_case = argc >= 9 ? argv[8] : "none";
    const bool failure_injection_requested = !string_eq(failure_case, "none");

    struct llama_model * model = NULL;
    struct llama_context * ctx = NULL;
    struct llama_adapter_lora * adapter = NULL;
    struct llama_sampler * sampler = NULL;
    const struct llama_vocab * vocab = NULL;
    llama_token * prompt_tokens = NULL;
    struct llama_batch prompt_batch = {0};
    struct llama_batch generation_batch = {0};

    int return_code = 0;
    const char * error_code = "none";
    const char * error_message = "none";
    const char * failure_stage = "none";
    int32_t attach_result = -1;
    int32_t detach_result = -1;
    int32_t prompt_decode_result = -1;
    int32_t last_decode_result = -1;
    bool backend_initialized = false;
    bool model_loaded = false;
    bool context_created = false;
    bool lora_loaded = false;
    bool lora_attach_succeeded = false;
    bool sampler_created = false;
    bool prompt_tokenized = false;
    bool prompt_tokens_freed = false;
    bool prompt_batch_created = false;
    bool prompt_batch_initialized = false;
    bool generation_batch_created = false;
    bool generation_batch_initialized = false;
    bool prompt_decoded = false;
    bool generated_tokens_decoded = false;
    bool lora_detach_attempted = false;
    bool lora_detached = false;
    bool sampler_freed = false;
    bool prompt_batch_freed = false;
    bool generation_batch_freed = false;
    bool lora_freed = false;
    bool context_freed = false;
    bool model_freed = false;
    bool backend_freed = false;
    bool generated_text_truncated = false;
    bool stopped_on_eog = false;

    int32_t prompt_token_count = 0;
    int32_t prompt_token_capacity = 0;
    int32_t generated_token_count = 0;
    int32_t generated_decode_count = 0;
    llama_token last_token = -1;
    char generated_token_ids[256] = {0};
    char generated_text_hex[8192] = {0};
    char generated_text_preview[1024] = {0};
    char model_desc[256] = {0};
    char cleanup_order[512] = {0};

    int64_t ggml_backend_load_all_us = 0;
    int64_t backend_init_us = 0;
    int64_t model_load_us = 0;
    int64_t context_init_us = 0;
    int64_t lora_load_us = 0;
    int64_t lora_attach_us = 0;
    int64_t tokenize_us = 0;
    int64_t sampler_init_us = 0;
    int64_t prompt_decode_us = 0;
    int64_t sampling_us = 0;
    int64_t generated_decode_us = 0;
    int64_t first_token_us = 0;
    int64_t generate_us = 0;
    int64_t lora_detach_us = 0;
    int64_t sampler_free_us = 0;
    int64_t prompt_batch_free_us = 0;
    int64_t generation_batch_free_us = 0;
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
    uint64_t rss_after_prompt_decode_bytes = 0;
    uint64_t rss_after_generate_bytes = 0;
    uint64_t rss_after_lora_detach_bytes = 0;
    uint64_t rss_after_sampler_free_bytes = 0;
    uint64_t rss_after_batches_free_bytes = 0;
    uint64_t rss_after_lora_free_bytes = 0;
    uint64_t rss_after_context_free_bytes = 0;
    uint64_t rss_after_model_free_bytes = 0;
    uint64_t rss_after_backend_free_bytes = 0;

    uint64_t model_size_bytes = 0;
    uint64_t model_n_params = 0;
    int32_t model_n_layer = 0;
    int32_t vocab_n_tokens = 0;
    uint32_t actual_n_ctx = 0;
    int32_t actual_n_threads = 0;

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
        fputs("llamacpp_c_api_generate_smoke model_open_failed\n", stderr);
        error_code = "model_open_failed";
        error_message = "llama_model_load_from_file returned NULL";
        failure_stage = "llama_model_load_from_file";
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

    vocab = llama_model_get_vocab(model);
    if (!vocab) {
        fputs("llamacpp_c_api_generate_smoke vocab_unavailable\n", stderr);
        error_code = "vocab_unavailable";
        error_message = "llama_model_get_vocab returned NULL";
        failure_stage = "llama_model_get_vocab";
        return_code = 3;
        goto cleanup;
    }
    vocab_n_tokens = llama_vocab_n_tokens(vocab);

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
        fputs("llamacpp_c_api_generate_smoke context_create_failed\n", stderr);
        error_code = "context_creation_failed";
        error_message = "llama_init_from_model returned NULL";
        failure_stage = "llama_init_from_model";
        return_code = 4;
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
        fputs("llamacpp_c_api_generate_smoke lora_load_failed\n", stderr);
        error_code = "lora_load_failed";
        error_message = "llama_adapter_lora_init returned NULL";
        failure_stage = "llama_adapter_lora_init";
        return_code = 5;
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
        fputs("llamacpp_c_api_generate_smoke lora_attach_failed\n", stderr);
        error_code = "lora_attach_failed";
        error_message = "llama_set_adapters_lora returned a non-zero status";
        failure_stage = "llama_set_adapters_lora";
        return_code = 6;
        goto cleanup;
    }
    lora_attach_succeeded = true;

    step_start_us = llama_time_us();
    int tokenize_result = 0;
    if (string_eq(failure_case, "tokenization_failure")) {
        tokenize_result = 9001;
    } else {
        tokenize_result = tokenize_prompt(vocab, prompt, &prompt_tokens, &prompt_token_count, &prompt_token_capacity);
    }
    tokenize_us = llama_time_us() - step_start_us;
    if (tokenize_result != 0) {
        fputs("llamacpp_c_api_generate_smoke prompt_tokenize_failed\n", stderr);
        error_code = "tokenization_failed";
        error_message = string_eq(failure_case, "tokenization_failure")
            ? "deterministic tokenization failure injection"
            : "llama_tokenize failed for prompt";
        failure_stage = "llama_tokenize";
        return_code = 7;
        goto cleanup;
    }
    prompt_tokenized = true;
    if ((uint32_t) (prompt_token_count + requested_max_tokens + 1) > actual_n_ctx) {
        fputs("llamacpp_c_api_generate_smoke context_too_small_for_prompt\n", stderr);
        error_code = "context_window_overflow";
        error_message = "prompt tokens plus requested generation exceed context window";
        failure_stage = "context_window";
        return_code = 8;
        goto cleanup;
    }

    prompt_batch = llama_batch_init(prompt_token_count, 0, 1);
    prompt_batch_created = true;
    prompt_batch_initialized = true;
    generation_batch = llama_batch_init(1, 0, 1);
    generation_batch_created = true;
    generation_batch_initialized = true;
    if (
        fill_prompt_batch(&prompt_batch, prompt_tokens, prompt_token_count) != 0
        || fill_batch(&generation_batch, prompt_tokens[prompt_token_count - 1], prompt_token_count - 1, true) != 0
    ) {
        fputs("llamacpp_c_api_generate_smoke batch_init_failed\n", stderr);
        error_code = "batch_init_failed";
        error_message = "llama_batch_init or batch fill failed";
        failure_stage = "llama_batch_init";
        return_code = 9;
        goto cleanup;
    }

    struct llama_sampler_chain_params sampler_params = llama_sampler_chain_default_params();
    step_start_us = llama_time_us();
    sampler = llama_sampler_chain_init(sampler_params);
    if (sampler) {
        llama_sampler_chain_add(sampler, llama_sampler_init_greedy());
    }
    sampler_init_us = llama_time_us() - step_start_us;
    if (!sampler) {
        fputs("llamacpp_c_api_generate_smoke sampler_init_failed\n", stderr);
        error_code = "sampler_init_failed";
        error_message = "llama_sampler_chain_init returned NULL";
        failure_stage = "llama_sampler_chain_init";
        return_code = 10;
        goto cleanup;
    }
    sampler_created = true;

    for (int32_t i = 0; i < prompt_token_count; ++i) {
        llama_sampler_accept(sampler, prompt_tokens[i]);
    }

    const int64_t generate_start_us = llama_time_us();
    step_start_us = llama_time_us();
    if (string_eq(failure_case, "decode_failure")) {
        prompt_decode_result = -9002;
    } else {
        prompt_decode_result = llama_decode(ctx, prompt_batch);
    }
    prompt_decode_us = llama_time_us() - step_start_us;
    rss_after_prompt_decode_bytes = current_rss_bytes();
    if (prompt_decode_result != 0) {
        fputs("llamacpp_c_api_generate_smoke prompt_decode_failed\n", stderr);
        error_code = "decode_failed";
        error_message = string_eq(failure_case, "decode_failure")
            ? "deterministic prompt decode failure injection"
            : "llama_decode failed for prompt batch";
        failure_stage = "llama_decode_prompt";
        return_code = 11;
        goto cleanup;
    }
    prompt_decoded = true;

    for (int32_t i = 0; i < requested_max_tokens; ++i) {
        step_start_us = llama_time_us();
        if (string_eq(failure_case, "sampler_selection_failure")) {
            sampling_us += llama_time_us() - step_start_us;
            fputs("llamacpp_c_api_generate_smoke sampler_selection_failed\n", stderr);
            error_code = "sampler_selection_failed";
            error_message = "deterministic sampler selection failure injection";
            failure_stage = "llama_sampler_sample";
            return_code = 12;
            goto cleanup;
        }
        const llama_token token = llama_sampler_sample(sampler, ctx, -1);
        sampling_us += llama_time_us() - step_start_us;
        last_token = token;
        append_csv_token(generated_token_ids, sizeof(generated_token_ids), token);

        char piece[512];
        const int32_t piece_len = llama_token_to_piece(vocab, token, piece, (int32_t) sizeof(piece), 0, true);
        if (piece_len < 0) {
            fputs("llamacpp_c_api_generate_smoke token_piece_decode_failed\n", stderr);
            error_code = "token_piece_decode_failed";
            error_message = "llama_token_to_piece returned a negative length";
            failure_stage = "llama_token_to_piece";
            return_code = 13;
            goto cleanup;
        }
        if (!append_piece_as_hex(generated_text_hex, sizeof(generated_text_hex), piece, piece_len)) {
            generated_text_truncated = true;
        }
        append_piece_as_ascii_preview(generated_text_preview, sizeof(generated_text_preview), piece, piece_len);
        ++generated_token_count;
        if (first_token_us == 0) {
            first_token_us = llama_time_us() - generate_start_us;
        }

        if (fill_batch(&generation_batch, token, prompt_token_count + i, true) != 0) {
            fputs("llamacpp_c_api_generate_smoke generation_batch_fill_failed\n", stderr);
            error_code = "generation_batch_fill_failed";
            error_message = "failed to fill generation batch";
            failure_stage = "fill_generation_batch";
            return_code = 14;
            goto cleanup;
        }
        step_start_us = llama_time_us();
        if (string_eq(failure_case, "partial_generation_cleanup")) {
            last_decode_result = -9003;
        } else {
            last_decode_result = llama_decode(ctx, generation_batch);
        }
        generated_decode_us += llama_time_us() - step_start_us;
        if (last_decode_result != 0) {
            fputs("llamacpp_c_api_generate_smoke generated_token_decode_failed\n", stderr);
            error_code = "decode_failed";
            error_message = string_eq(failure_case, "partial_generation_cleanup")
                ? "deterministic generated-token decode failure after partial generation"
                : "llama_decode failed for generated token batch";
            failure_stage = "llama_decode_generated_token";
            return_code = 15;
            goto cleanup;
        }
        ++generated_decode_count;
        generated_tokens_decoded = true;

        if (llama_vocab_is_eog(vocab, token)) {
            stopped_on_eog = true;
            break;
        }
    }
    generate_us = llama_time_us() - generate_start_us;
    rss_after_generate_bytes = current_rss_bytes();
    if (generated_token_count <= 0 || generated_token_count > 8) {
        fputs("llamacpp_c_api_generate_smoke generated_token_count_out_of_bounds\n", stderr);
        error_code = "generated_token_count_out_of_bounds";
        error_message = "generated token count was outside the bounded budget";
        failure_stage = "generated_token_budget";
        return_code = 16;
        goto cleanup;
    }

cleanup:
    if (sampler) {
        step_start_us = llama_time_us();
        llama_sampler_free(sampler);
        sampler_free_us = llama_time_us() - step_start_us;
        sampler_freed = true;
        sampler = NULL;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_sampler_free");
    }
    rss_after_sampler_free_bytes = current_rss_bytes();

    if (generation_batch_initialized) {
        step_start_us = llama_time_us();
        llama_batch_free(generation_batch);
        generation_batch_free_us = llama_time_us() - step_start_us;
        generation_batch_freed = true;
        generation_batch_initialized = false;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_batch_free_generation");
    }
    if (prompt_batch_initialized) {
        step_start_us = llama_time_us();
        llama_batch_free(prompt_batch);
        prompt_batch_free_us = llama_time_us() - step_start_us;
        prompt_batch_freed = true;
        prompt_batch_initialized = false;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_batch_free_prompt");
    }
    rss_after_batches_free_bytes = current_rss_bytes();

    if (prompt_tokens) {
        free(prompt_tokens);
        prompt_tokens = NULL;
        prompt_tokens_freed = true;
    }

    if (ctx && lora_attach_succeeded) {
        step_start_us = llama_time_us();
        lora_detach_attempted = true;
        detach_result = llama_set_adapters_lora(ctx, NULL, 0, NULL);
        lora_detach_us = llama_time_us() - step_start_us;
        if (detach_result == 0) {
            lora_detached = true;
            lora_attach_succeeded = false;
            append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_set_adapters_lora_NULL");
        } else if (return_code == 0) {
            fputs("llamacpp_c_api_generate_smoke lora_detach_failed\n", stderr);
            error_code = "lora_detach_failed";
            error_message = "llama_set_adapters_lora detach returned a non-zero status";
            failure_stage = "llama_set_adapters_lora_NULL";
            return_code = 17;
        }
    }
    rss_after_lora_detach_bytes = current_rss_bytes();

    if (adapter) {
        step_start_us = llama_time_us();
        llama_adapter_lora_free(adapter);
        lora_free_us = llama_time_us() - step_start_us;
        lora_freed = true;
        adapter = NULL;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_adapter_lora_free");
    }
    rss_after_lora_free_bytes = current_rss_bytes();

    if (ctx) {
        step_start_us = llama_time_us();
        llama_free(ctx);
        context_free_us = llama_time_us() - step_start_us;
        context_freed = true;
        ctx = NULL;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_free");
    }
    rss_after_context_free_bytes = current_rss_bytes();

    if (model) {
        step_start_us = llama_time_us();
        llama_model_free(model);
        model_free_us = llama_time_us() - step_start_us;
        model_freed = true;
        model = NULL;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_model_free");
    }
    rss_after_model_free_bytes = current_rss_bytes();

    if (backend_initialized) {
        step_start_us = llama_time_us();
        llama_backend_free();
        backend_free_us = llama_time_us() - step_start_us;
        backend_freed = true;
        append_cleanup(cleanup_order, sizeof(cleanup_order), "llama_backend_free");
    }
    rss_after_backend_free_bytes = current_rss_bytes();

    const int64_t total_us = llama_time_us() - total_start_us;

    if (return_code == 0) {
        puts("llamacpp_c_api_generate_smoke ok");
    } else {
        puts("llamacpp_c_api_generate_smoke failed");
    }
    printf("operation=%s\n", return_code == 0 ? "native_generate" : "Model.generate");
    printf("backend=llama.cpp-c-api\n");
    printf("error_code=%s\n", return_code == 0 ? "none" : error_code);
    printf("message=%s\n", return_code == 0 ? "none" : error_message);
    printf("retryable=0\n");
    printf("return_code=%d\n", return_code);
    printf("failure_case=%s\n", failure_case);
    printf("failure_injection=%d\n", bool_int(failure_injection_requested));
    printf("failure_stage=%s\n", return_code == 0 ? "none" : failure_stage);
    printf("token_budget_bounded=%d\n", bool_int(requested_max_tokens > 0 && requested_max_tokens <= 8));
    printf("max_supported_tokens=8\n");
    printf("source=flux/runtime/llamacpp_c_api_generate_smoke.c\n");
    printf("native_generate_enabled=1\n");
    printf("fallback_backend=null\n");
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
    printf("requested_max_tokens=%d\n", requested_max_tokens);
    printf("prompt_tokenized=%d\n", bool_int(prompt_tokenized));
    printf("prompt_tokens_freed=%d\n", bool_int(prompt_tokens_freed));
    printf("prompt_decoded=%d\n", bool_int(prompt_decoded));
    printf("prompt_token_count=%d\n", prompt_token_count);
    printf("prompt_token_capacity=%d\n", prompt_token_capacity);
    printf("generated_tokens_decoded=%d\n", bool_int(generated_tokens_decoded));
    printf("generated_decode_count=%d\n", generated_decode_count);
    printf("tokens_generated=%d\n", generated_token_count);
    printf("generated_token_ids=%s\n", generated_token_ids);
    printf("last_token=%d\n", (int) last_token);
    printf("stopped_on_eog=%d\n", bool_int(stopped_on_eog));
    printf("generated_text_hex=%s\n", generated_text_hex);
    printf("generated_text_preview=%s\n", generated_text_preview);
    printf("generated_text_truncated=%d\n", bool_int(generated_text_truncated));
    printf("backend_initialized=%d\n", bool_int(backend_initialized));
    printf("backend_freed=%d\n", bool_int(backend_freed));
    printf("model_loaded=%d\n", bool_int(model_loaded));
    printf("model_freed=%d\n", bool_int(model_freed));
    printf("context_created=%d\n", bool_int(context_created));
    printf("context_freed=%d\n", bool_int(context_freed));
    printf("lora_loaded=%d\n", bool_int(lora_loaded));
    printf("lora_attach_succeeded=%d\n", bool_int(lora_loaded && (lora_detached || lora_attach_succeeded)));
    printf("lora_detach_attempted=%d\n", bool_int(lora_detach_attempted));
    printf("lora_detached=%d\n", bool_int(lora_detached));
    printf("lora_freed=%d\n", bool_int(lora_freed));
    printf("sampler_created=%d\n", bool_int(sampler_created));
    printf("sampler_freed=%d\n", bool_int(sampler_freed));
    printf("prompt_batch_created=%d\n", bool_int(prompt_batch_created));
    printf("prompt_batch_freed=%d\n", bool_int(prompt_batch_freed));
    printf("generation_batch_created=%d\n", bool_int(generation_batch_created));
    printf("generation_batch_freed=%d\n", bool_int(generation_batch_freed));
    printf("attach_result=%d\n", attach_result);
    printf("detach_result=%d\n", detach_result);
    printf("prompt_decode_result=%d\n", prompt_decode_result);
    printf("last_decode_result=%d\n", last_decode_result);
    printf("active_lora_count_after_detach=0\n");
    printf("cleanup_order=%s\n", cleanup_order);
    printf("all_acquired_handles_released=%d\n", bool_int(
        (!backend_initialized || backend_freed)
        && (!model_loaded || model_freed)
        && (!context_created || context_freed)
        && (!lora_loaded || lora_freed)
        && (!sampler_created || sampler_freed)
        && (!prompt_batch_created || prompt_batch_freed)
        && (!generation_batch_created || generation_batch_freed)
    ));
    printf("supports_mmap=%d\n", bool_int(llama_supports_mmap()));
    printf("supports_mlock=%d\n", bool_int(llama_supports_mlock()));
    printf("supports_gpu_offload=%d\n", bool_int(llama_supports_gpu_offload()));
    printf("llama_max_devices=%zu\n", llama_max_devices());
    printf("model_size_bytes=%llu\n", (unsigned long long) model_size_bytes);
    printf("model_n_params=%llu\n", (unsigned long long) model_n_params);
    printf("model_n_layer=%d\n", model_n_layer);
    printf("model_desc=%s\n", model_desc);
    printf("vocab_n_tokens=%d\n", vocab_n_tokens);
    printf("ggml_backend_load_all_us=%lld\n", (long long) ggml_backend_load_all_us);
    printf("backend_init_us=%lld\n", (long long) backend_init_us);
    printf("model_load_us=%lld\n", (long long) model_load_us);
    printf("context_init_us=%lld\n", (long long) context_init_us);
    printf("lora_load_us=%lld\n", (long long) lora_load_us);
    printf("lora_attach_us=%lld\n", (long long) lora_attach_us);
    printf("tokenize_us=%lld\n", (long long) tokenize_us);
    printf("sampler_init_us=%lld\n", (long long) sampler_init_us);
    printf("prompt_decode_us=%lld\n", (long long) prompt_decode_us);
    printf("sampling_us=%lld\n", (long long) sampling_us);
    printf("generated_decode_us=%lld\n", (long long) generated_decode_us);
    printf("first_token_us=%lld\n", (long long) first_token_us);
    printf("generate_us=%lld\n", (long long) generate_us);
    printf("lora_detach_us=%lld\n", (long long) lora_detach_us);
    printf("sampler_free_us=%lld\n", (long long) sampler_free_us);
    printf("prompt_batch_free_us=%lld\n", (long long) prompt_batch_free_us);
    printf("generation_batch_free_us=%lld\n", (long long) generation_batch_free_us);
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
    printf("rss_after_prompt_decode_bytes=%llu\n", (unsigned long long) rss_after_prompt_decode_bytes);
    printf("rss_after_generate_bytes=%llu\n", (unsigned long long) rss_after_generate_bytes);
    printf("rss_after_sampler_free_bytes=%llu\n", (unsigned long long) rss_after_sampler_free_bytes);
    printf("rss_after_batches_free_bytes=%llu\n", (unsigned long long) rss_after_batches_free_bytes);
    printf("rss_after_lora_detach_bytes=%llu\n", (unsigned long long) rss_after_lora_detach_bytes);
    printf("rss_after_lora_free_bytes=%llu\n", (unsigned long long) rss_after_lora_free_bytes);
    printf("rss_after_context_free_bytes=%llu\n", (unsigned long long) rss_after_context_free_bytes);
    printf("rss_after_model_free_bytes=%llu\n", (unsigned long long) rss_after_model_free_bytes);
    printf("rss_after_backend_free_bytes=%llu\n", (unsigned long long) rss_after_backend_free_bytes);
    printf("max_rss_bytes=%llu\n", (unsigned long long) max_rss_bytes());

    return return_code;
}
