#include <stdint.h>
#include <stdio.h>

#include <llama.h>

typedef void (*llama_backend_init_fn)(void);
typedef void (*llama_backend_free_fn)(void);
typedef struct llama_model_params (*llama_model_default_params_fn)(void);
typedef struct llama_context_params (*llama_context_default_params_fn)(void);
typedef struct llama_model * (*llama_model_load_from_file_fn)(
    const char * path_model,
    struct llama_model_params params);
typedef struct llama_context * (*llama_init_from_model_fn)(
    struct llama_model * model,
    struct llama_context_params params);
typedef void (*llama_free_fn)(struct llama_context * ctx);
typedef void (*llama_model_free_fn)(struct llama_model * model);
typedef struct llama_adapter_lora * (*llama_adapter_lora_init_fn)(
    struct llama_model * model,
    const char * path_lora);
typedef int32_t (*llama_set_adapters_lora_fn)(
    struct llama_context * ctx,
    struct llama_adapter_lora ** adapters,
    size_t n_adapters,
    float * scales);
typedef void (*llama_adapter_lora_free_fn)(struct llama_adapter_lora * adapter);

int main(void) {
    const llama_backend_init_fn backend_init = llama_backend_init;
    const llama_backend_free_fn backend_free = llama_backend_free;
    const llama_model_default_params_fn model_default_params = llama_model_default_params;
    const llama_context_default_params_fn context_default_params = llama_context_default_params;
    const llama_model_load_from_file_fn model_load_from_file = llama_model_load_from_file;
    const llama_init_from_model_fn init_from_model = llama_init_from_model;
    const llama_free_fn context_free = llama_free;
    const llama_model_free_fn model_free = llama_model_free;
    const llama_adapter_lora_init_fn adapter_lora_init = llama_adapter_lora_init;
    const llama_set_adapters_lora_fn set_adapters_lora = llama_set_adapters_lora;
    const llama_adapter_lora_free_fn adapter_lora_free = llama_adapter_lora_free;

    if (!backend_init || !backend_free || !model_default_params ||
        !context_default_params || !model_load_from_file || !init_from_model ||
        !context_free || !model_free || !adapter_lora_init ||
        !set_adapters_lora || !adapter_lora_free) {
        fputs("llamacpp_c_api_probe missing required symbol\n", stderr);
        return 2;
    }

    struct llama_model_params model_params = model_default_params();
    struct llama_context_params context_params = context_default_params();
    model_params.use_mmap = true;
    model_params.use_mlock = false;

    printf("llamacpp_c_api_probe ok\n");
    printf("model_use_mmap=%d\n", model_params.use_mmap ? 1 : 0);
    printf("model_use_mlock=%d\n", model_params.use_mlock ? 1 : 0);
    printf("context_n_ctx_default=%u\n", context_params.n_ctx);
    printf(
        "symbols=llama_backend_init,llama_backend_free,"
        "llama_model_default_params,llama_model_load_from_file,"
        "llama_context_default_params,llama_init_from_model,llama_free,"
        "llama_model_free,llama_adapter_lora_init,llama_set_adapters_lora,"
        "llama_adapter_lora_free\n");
    return 0;
}
