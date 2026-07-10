#!/usr/bin/env python3
"""Validate the 2T adapter runtime regression gate command."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"


def validate_gate_script() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    required_checks = (
        "validate_adpt_parser.py",
        "validate_adapter_registry.py",
        "validate_latest_stable.py",
        "validate_adapter_router.py",
        "validate_adapter_embedding_router.py",
        "validate_adapter_cache.py",
        "validate_memory_accounting.py",
        "validate_runtime_api_contract.py",
        "validate_adapter_runtime_c_abi.py",
        "validate_adapter_benchmark_json.py",
        "validate_cold_warm_benchmark.py",
        "validate_cache_pressure_benchmark.py",
        "validate_router_benchmark.py",
        "validate_adpt_ssd_layout.py",
        "validate_adpt_prefetch_hints.py",
        "validate_adapter_aware_scheduler.py",
        "validate_adapter_kv_cache.py",
        "validate_hot_cold_expert_tiering.py",
        "validate_adapter_format_bridge.py",
        "validate_llamacpp_lora_attach_prototype.py",
        "validate_adpt_real_artifact_bridge.py",
        "validate_llamacpp_runtime_binding_mvp.py",
        "validate_llamacpp_cli_backend_adapter.py",
        "validate_llamacpp_runtime_error_matrix.py",
        "validate_real_model_api_lora_runtime.py",
        "validate_llamacpp_c_api_shim_probe.py",
        "validate_llamacpp_c_api_runtime_contract.py",
        "validate_llamacpp_native_shim_build.py",
        "validate_llamacpp_inprocess_base_open_smoke.py",
        "validate_llamacpp_inprocess_lora_attach_smoke.py",
        "validate_llamacpp_c_api_backend_adapter.py",
        "validate_llamacpp_c_api_error_matrix.py",
        "validate_llamacpp_c_api_generate_smoke.py",
        "validate_llamacpp_c_api_native_generate_error_matrix.py",
        "validate_llamacpp_c_api_native_generate_benchmark_guardrail.py",
        "validate_router_registry_cache_native_generate_e2e.py",
        "validate_multi_adapter_attach.py",
        "validate_training_dataset_layout.py",
        "validate_training_data_source_manifest.py",
        "validate_source_gated_training_pack.py",
        "validate_tiny_lora_training_preflight.py",
        "validate_tiny_mlx_lora_training_smoke.py",
        "validate_tiny_mlx_lora_candidate_runtime_bridge.py",
        "validate_tiny_mlx_lora_runtime_payload_preflight.py",
        "validate_tiny_mlx_lora_direct_generate_smoke.py",
        "validate_tiny_mlx_lora_flux_backend_adapter.py",
        "validate_runtime_job_ledger_contract.py",
        "validate_fluxctl_cli_skeleton.py",
        "validate_runtime_job_state_machine.py",
        "validate_runtime_resource_guardrails.py",
        "validate_runtime_state_preflight.py",
        "validate_runtime_job_admission_dry_run.py",
        "validate_runtime_job_ledger_append_plan.py",
        "validate_runtime_job_readback_projection.py",
        "validate_runtime_job_claim_plan.py",
        "validate_runtime_job_completion_plan.py",
        "validate_runtime_prompt_envelope.py",
        "validate_runtime_backend_invocation_plan.py",
        "validate_runtime_invocation_result_capture.py",
        "validate_runtime_invocation_result_capture_task.py",
        "validate_runtime_artifact_manifest.py",
        "validate_runtime_artifact_manifest_task.py",
        "validate_runtime_job_audit_snapshot.py",
        "validate_runtime_job_audit_snapshot_task.py",
        "validate_runtime_active_working_set_plan.py",
        "validate_runtime_active_working_set_plan_task.py",
        "validate_runtime_working_set_materialization_dry_run_task.py",
        "validate_candidate_training_manifest.py",
        "validate_candidate_to_adpt.py",
        "validate_golden_regression.py",
        "validate_promote_stable.py",
    )
    missing = [check for check in required_checks if check not in text]
    if missing:
        raise AssertionError(f"regression gate missing checks: {missing}")
    if "2t-adapter-runtime" not in text:
        raise AssertionError("regression gate output must identify the 2T adapter runtime")
    if 'PYTHONDONTWRITEBYTECODE="${PYTHONDONTWRITEBYTECODE:-1}"' not in text:
        raise AssertionError("regression gate must disable Python bytecode writes")
    mode = os.stat(SCRIPT).st_mode
    if not mode & stat.S_IXUSR:
        raise AssertionError("regression gate script must be executable by the owner")


def validate_shell_syntax() -> None:
    subprocess.check_call(["bash", "-n", str(SCRIPT)])


def main() -> int:
    validate_gate_script()
    validate_shell_syntax()
    print("regression gate validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(f"regression gate validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
