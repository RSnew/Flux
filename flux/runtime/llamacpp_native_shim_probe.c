#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#include <ggml.h>
#include <llama.h>

#ifndef LLAMACPP_NATIVE_SHIM_LLAMA_PKG_VERSION
#define LLAMACPP_NATIVE_SHIM_LLAMA_PKG_VERSION "unknown"
#endif

#ifndef LLAMACPP_NATIVE_SHIM_GGML_PKG_VERSION
#define LLAMACPP_NATIVE_SHIM_GGML_PKG_VERSION "unknown"
#endif

static int shim_bool(bool value) {
    return value ? 1 : 0;
}

int main(void) {
    const int64_t start_us = llama_time_us();
    llama_backend_init();
    const int64_t init_done_us = llama_time_us();

    const int supports_mmap = shim_bool(llama_supports_mmap());
    const int supports_mlock = shim_bool(llama_supports_mlock());
    const int supports_gpu_offload = shim_bool(llama_supports_gpu_offload());
    const size_t max_devices = llama_max_devices();

    llama_backend_free();
    const int64_t free_done_us = llama_time_us();

    printf("llamacpp_native_shim_probe ok\n");
    printf("operation=backend_init_free_probe\n");
    printf("backend=llama.cpp-c-api\n");
    printf("llama_pkg_config_version=%s\n", LLAMACPP_NATIVE_SHIM_LLAMA_PKG_VERSION);
    printf("ggml_pkg_config_version=%s\n", LLAMACPP_NATIVE_SHIM_GGML_PKG_VERSION);
    printf("pkg_config_modules=llama ggml\n");
    printf("source=flux/runtime/llamacpp_native_shim_probe.c\n");
    printf("backend_initialized=1\n");
    printf("backend_freed=1\n");
    printf("model_loaded=0\n");
    printf("lora_loaded=0\n");
    printf("supports_mmap=%d\n", supports_mmap);
    printf("supports_mlock=%d\n", supports_mlock);
    printf("supports_gpu_offload=%d\n", supports_gpu_offload);
    printf("llama_max_devices=%zu\n", max_devices);
    printf("ggml_max_dims=%d\n", GGML_MAX_DIMS);
    printf("init_us=%lld\n", (long long)(init_done_us - start_us));
    printf("free_us=%lld\n", (long long)(free_done_us - init_done_us));
    return 0;
}
