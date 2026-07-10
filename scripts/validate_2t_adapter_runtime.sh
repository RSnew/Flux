#!/usr/bin/env bash
# Regression gate for the disk-resident 2T adapter runtime path.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
export PYTHONDONTWRITEBYTECODE="${PYTHONDONTWRITEBYTECODE:-1}"

run_check() {
  printf '[2t-adapter-runtime] %s\n' "$*"
  "$@"
}

run_check python3 flux/tests/validate_adpt_parser.py
run_check python3 flux/tests/validate_mmap_adapter.py
run_check python3 flux/tests/validate_mmap_errors.py
run_check python3 flux/tests/validate_adapter_cache.py
run_check python3 flux/tests/validate_memory_accounting.py
run_check python3 flux/tests/validate_adapter_registry.py
run_check python3 flux/tests/validate_latest_stable.py
run_check python3 flux/tests/validate_adapter_router.py
run_check python3 flux/tests/validate_adapter_embedding_router.py
run_check python3 flux/tests/validate_routing_telemetry.py
run_check python3 flux/tests/validate_adapter_benchmark_json.py
run_check python3 flux/tests/validate_cold_warm_benchmark.py
run_check python3 flux/tests/validate_cache_pressure_benchmark.py
run_check python3 flux/tests/validate_router_benchmark.py
run_check python3 flux/tests/validate_adpt_ssd_layout.py
run_check python3 flux/tests/validate_adpt_prefetch_hints.py
run_check python3 flux/tests/validate_adapter_aware_scheduler.py
run_check python3 flux/tests/validate_adapter_kv_cache.py
run_check python3 flux/tests/validate_hot_cold_expert_tiering.py
run_check python3 flux/tests/validate_runtime_api_contract.py
run_check python3 flux/tests/validate_adapter_runtime_c_abi.py
run_check python3 flux/tests/validate_adapter_format_bridge.py
run_check python3 flux/tests/validate_llamacpp_lora_attach_prototype.py
run_check python3 flux/tests/validate_adpt_real_artifact_bridge.py
run_check python3 flux/tests/validate_llamacpp_runtime_binding_mvp.py
run_check python3 flux/tests/validate_llamacpp_cli_backend_adapter.py
run_check python3 flux/tests/validate_llamacpp_runtime_error_matrix.py
run_check python3 flux/tests/validate_real_model_api_lora_runtime.py
run_check python3 flux/tests/validate_llamacpp_c_api_shim_probe.py
run_check python3 flux/tests/validate_llamacpp_c_api_runtime_contract.py
run_check python3 flux/tests/validate_llamacpp_native_shim_build.py
run_check python3 flux/tests/validate_llamacpp_inprocess_base_open_smoke.py
run_check python3 flux/tests/validate_llamacpp_inprocess_lora_attach_smoke.py
run_check python3 flux/tests/validate_llamacpp_c_api_backend_adapter.py
run_check python3 flux/tests/validate_llamacpp_c_api_error_matrix.py
run_check python3 flux/tests/validate_llamacpp_c_api_generate_smoke.py
run_check python3 flux/tests/validate_llamacpp_c_api_native_generate_error_matrix.py
run_check python3 flux/tests/validate_llamacpp_c_api_native_generate_benchmark_guardrail.py
run_check python3 flux/tests/validate_router_registry_cache_native_generate_e2e.py
run_check python3 flux/tests/validate_multi_adapter_attach.py
run_check python3 flux/tests/validate_training_dataset_layout.py
run_check python3 flux/tests/validate_training_data_source_manifest.py
run_check python3 flux/tests/validate_source_gated_training_pack.py
run_check python3 flux/tests/validate_tiny_lora_training_preflight.py
run_check python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py
run_check python3 flux/tests/validate_tiny_mlx_lora_candidate_runtime_bridge.py
run_check python3 flux/tests/validate_tiny_mlx_lora_runtime_payload_preflight.py
run_check python3 flux/tests/validate_tiny_mlx_lora_direct_generate_smoke.py
run_check python3 flux/tests/validate_tiny_mlx_lora_flux_backend_adapter.py
run_check python3 flux/tests/validate_runtime_job_ledger_contract.py
run_check python3 flux/tests/validate_fluxctl_cli_skeleton.py
run_check python3 flux/tests/validate_runtime_job_state_machine.py
run_check python3 flux/tests/validate_runtime_resource_guardrails.py
run_check python3 flux/tests/validate_runtime_state_preflight.py
run_check python3 flux/tests/validate_runtime_job_admission_dry_run.py
run_check python3 flux/tests/validate_runtime_job_ledger_append_plan.py
run_check python3 flux/tests/validate_runtime_job_readback_projection.py
run_check python3 flux/tests/validate_runtime_job_claim_plan.py
run_check python3 flux/tests/validate_runtime_job_completion_plan.py
run_check python3 flux/tests/validate_runtime_prompt_envelope.py
run_check python3 flux/tests/validate_runtime_backend_invocation_plan.py
run_check python3 flux/tests/validate_runtime_invocation_result_capture.py
run_check python3 flux/tests/validate_runtime_invocation_result_capture_task.py
run_check python3 flux/tests/validate_runtime_artifact_manifest.py
run_check python3 flux/tests/validate_runtime_artifact_manifest_task.py
run_check python3 flux/tests/validate_runtime_job_audit_snapshot.py
run_check python3 flux/tests/validate_runtime_job_audit_snapshot_task.py
run_check python3 flux/tests/validate_runtime_active_working_set_plan.py
run_check python3 flux/tests/validate_runtime_active_working_set_plan_task.py
run_check python3 flux/tests/validate_runtime_working_set_materialization_dry_run_task.py
run_check python3 flux/tests/validate_candidate_training_manifest.py
run_check python3 flux/tests/validate_candidate_to_adpt.py
run_check python3 flux/tests/validate_golden_regression.py
run_check python3 flux/tests/validate_promote_stable.py

printf '[2t-adapter-runtime] regression gate ok\n'
