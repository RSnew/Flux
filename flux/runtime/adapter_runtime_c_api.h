#ifndef FLUX_ADAPTER_RUNTIME_C_API_H
#define FLUX_ADAPTER_RUNTIME_C_API_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#define FLUX_AR_API __declspec(dllexport)
#else
#define FLUX_AR_API __attribute__((visibility("default")))
#endif

typedef struct flux_ar_model_handle flux_ar_model_handle;
typedef struct flux_ar_adapter_handle flux_ar_adapter_handle;

typedef struct flux_ar_model_open_request {
    const char *base_path;
    const char *base_model_id;
    const char *backend;
} flux_ar_model_open_request;

typedef struct flux_ar_adapter_open_request {
    const char *path;
} flux_ar_adapter_open_request;

typedef struct flux_ar_attach_request {
    flux_ar_model_handle *model;
    flux_ar_adapter_handle *adapter;
    const char *adapter_id;
    const char *base_model_id;
    const char *dtype;
    uint32_t rank;
    float scale;
} flux_ar_attach_request;

typedef struct flux_ar_generate_request {
    flux_ar_model_handle *model;
    const char *prompt;
    size_t prompt_len;
    uint32_t max_tokens;
} flux_ar_generate_request;

typedef struct flux_ar_response_json {
    char *data;
    size_t len;
    int ok;
} flux_ar_response_json;

FLUX_AR_API int flux_ar_model_open(
    const flux_ar_model_open_request *request,
    flux_ar_model_handle **out_model,
    flux_ar_response_json *out_response);

FLUX_AR_API int flux_ar_adapter_open(
    const flux_ar_adapter_open_request *request,
    flux_ar_adapter_handle **out_adapter,
    flux_ar_response_json *out_response);

FLUX_AR_API int flux_ar_model_attach_adapter(
    const flux_ar_attach_request *request,
    flux_ar_response_json *out_response);

FLUX_AR_API int flux_ar_model_detach_adapter(
    flux_ar_model_handle *model,
    const char *adapter_id,
    flux_ar_response_json *out_response);

FLUX_AR_API int flux_ar_model_generate(
    const flux_ar_generate_request *request,
    flux_ar_response_json *out_response);

FLUX_AR_API int flux_ar_adapter_close(
    flux_ar_adapter_handle *adapter,
    flux_ar_response_json *out_response);

FLUX_AR_API void flux_ar_model_free(flux_ar_model_handle *model);
FLUX_AR_API void flux_ar_adapter_free(flux_ar_adapter_handle *adapter);
FLUX_AR_API void flux_ar_response_json_free(flux_ar_response_json *response);

#ifdef __cplusplus
}
#endif

#endif
