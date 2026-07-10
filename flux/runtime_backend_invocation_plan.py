#!/usr/bin/env python3
"""No-side-effect backend invocation plan for local runtime jobs."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_job_claim_plan import (
    LEDGER_RELATIVE_PATH,
    RECORD_TYPE as CLAIM_RECORD_TYPE,
    STATUS_TRANSITION as CLAIM_STATUS_TRANSITION,
    TASK_ID as CLAIM_TASK_ID,
)
from flux.runtime_job_readback import _validate_snapshot
from flux.runtime_prompt_envelope import (
    RECORD_TYPE as PROMPT_ENVELOPE_RECORD_TYPE,
    TASK_ID as PROMPT_ENVELOPE_TASK_ID,
)
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.12 Runtime Backend Invocation Plan Contract"
RECORD_TYPE = "runtime_backend_invocation_plan"
SUPPORTED_BACKENDS = {
    "llama.cpp-c-api": {
        "backend_adapter": "llama_cpp_c_api_native_generate",
        "requires_mmap": True,
    },
    "flux-mlx-direct": {
        "backend_adapter": "flux_mlx_direct_generate",
        "requires_mmap": True,
    },
}
MAX_NEW_TOKENS = 128
MAX_STOP_SEQUENCES = 4
MAX_STOP_SEQUENCE_BYTES = 64
MAX_SEED = 2**32 - 1
SCOPE_SIDE_EFFECTS = {
    "backend_invocations": 0,
    "generation_started": False,
    "ledger_appends": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "model_files_copied": 0,
    "downloads": 0,
}


class RuntimeBackendInvocationPlanError(ValueError):
    """Raised when a runtime backend invocation would not be planned."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.plan = plan
        codes = ", ".join(reason["code"] for reason in plan.get("blocked_reasons", []))
        super().__init__(f"runtime backend invocation plan rejected: {codes}")


def _blocked_reason(
    code: str,
    stage: str,
    field: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reason: dict[str, Any] = {
        "code": code,
        "stage": stage,
        "field": field,
        "message": message,
    }
    if details is not None:
        reason["details"] = details
    return reason


def _canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith("sha256:"):
        return False
    digest = value.removeprefix("sha256:")
    return len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)


def _validate_external_runtime_ref(
    value: Any,
    *,
    field: str,
    expected_prefix: str,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "external_ref_invalid",
                "external_refs",
                field,
                "backend invocation planning requires an external runtime-state reference",
            )
        )
        return None

    ref = deepcopy(value)
    relative_path = ref.get("relative_path")
    if ref.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "external_refs",
                f"{field}.kind",
                "model and artifact payloads must be external runtime-state refs",
            )
        )
    if ref.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "external_refs",
                f"{field}.root",
                "external references must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "external_refs",
                f"{field}.relative_path",
                "external reference relative_path must be non-empty and non-absolute",
            )
        )
        return None
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "external_refs",
                f"{field}.relative_path",
                "external reference relative_path must not traverse directories",
            )
        )
    if not relative_path.startswith(expected_prefix):
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "external_refs",
                f"{field}.relative_path",
                f"external reference must stay under {expected_prefix}",
            )
        )
    if ref.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "external_ref_uri_mismatch",
                "external_refs",
                f"{field}.uri",
                "runtime-state URI must match relative_path",
            )
        )
    if ref.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "external_refs",
                f"{field}.payload_present_in_repo",
                "model and generated artifact payloads must remain outside the repository",
            )
        )
    return ref


def _validate_job_snapshot(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "job_snapshot",
                "backend invocation planning requires one 15.1 runtime job snapshot",
            )
        )
        return None

    snapshot = deepcopy(value)
    snapshot_blockers: list[dict[str, Any]] = []
    _validate_snapshot(snapshot, row_index=0, blocked=snapshot_blockers)
    if snapshot_blockers:
        blocked_codes = {reason["code"] for reason in snapshot_blockers}
        if "non_external_payload_ref" in blocked_codes:
            blocked.append(
                _blocked_reason(
                    "non_external_payload_ref",
                    "job_snapshot",
                    "base_model_path_ref",
                    "backend invocation planning rejects repo-local model payload references",
                    details={"blocked_codes": sorted(blocked_codes)},
                )
            )
        elif "fixed_root_mismatch" in blocked_codes:
            blocked.append(
                _blocked_reason(
                    "fixed_root_mismatch",
                    "job_snapshot",
                    "base_model_path_ref.root",
                    "base model path ref must use the fixed runtime state root",
                    details={"blocked_codes": sorted(blocked_codes)},
                )
            )
        else:
            blocked.append(
                _blocked_reason(
                    "job_snapshot_contract_violation",
                    "job_snapshot",
                    "job_snapshot",
                    "backend invocation planning requires a schema-valid 15.1 runtime job snapshot",
                    details={"blocked_codes": sorted(blocked_codes)},
                )
            )
        if snapshot.get("status") != "running":
            blocked.append(
                _blocked_reason(
                    "job_not_running",
                    "job_snapshot",
                    "status",
                    "backend invocation planning requires the latest job state to be running",
                    details={"job_id": snapshot.get("job_id"), "status": snapshot.get("status")},
                )
            )
        return None

    if snapshot.get("status") != "running":
        blocked.append(
            _blocked_reason(
                "job_not_running",
                "job_snapshot",
                "status",
                "backend invocation planning requires the latest job state to be running",
                details={"job_id": snapshot.get("job_id"), "status": snapshot.get("status")},
            )
        )

    backend = snapshot.get("backend")
    if backend not in SUPPORTED_BACKENDS:
        blocked.append(
            _blocked_reason(
                "unsupported_backend",
                "backend",
                "backend",
                "backend must be one of the supported local runtime backends",
                details={"backend": backend, "supported_backends": sorted(SUPPORTED_BACKENDS)},
            )
        )

    _validate_external_runtime_ref(
        snapshot.get("base_model_path_ref"),
        field="base_model_path_ref",
        expected_prefix="models/base/",
        blocked=blocked,
    )

    cache_policy = snapshot.get("cache_policy")
    if not isinstance(cache_policy, dict):
        blocked.append(
            _blocked_reason(
                "cache_policy_invalid",
                "cache_policy",
                "cache_policy",
                "cache_policy must be an object with mmap/cache intent",
            )
        )
    elif (
        cache_policy.get("adapter_cache_mode") != "mmap_lru"
        or cache_policy.get("mmap") is not True
        or cache_policy.get("eviction") != "lru"
        or not isinstance(cache_policy.get("max_active_adapter_bytes"), int)
        or cache_policy.get("max_active_adapter_bytes") <= 0
    ):
        blocked.append(
            _blocked_reason(
                "cache_policy_no_mmap_intent",
                "cache_policy",
                "cache_policy",
                "backend invocation planning requires mmap_lru cache intent for disk-resident parameters",
                details={"cache_policy": cache_policy},
            )
        )

    return snapshot


def _validate_claim_plan(
    value: Any,
    *,
    snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "claim_plan_contract_violation",
                "claim_plan",
                "claim_plan",
                "backend invocation planning requires a 15.9 claim plan",
            )
        )
        return None

    plan = deepcopy(value)
    required_markers = {
        "schema_version": 1,
        "record_type": CLAIM_RECORD_TYPE,
        "task_id": CLAIM_TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "would_claim": True,
        "status_on_claim": "running",
        "blocked_reasons": [],
    }
    invalid_fields = []
    for field, expected in required_markers.items():
        actual = plan.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "claim_plan_contract_violation",
                "claim_plan",
                "15.9_markers",
                "15.9 claim plan must be successful, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )
        return None

    claim_token = plan.get("claim_token")
    snapshot_hash = plan.get("snapshot_hash")
    snapshot_to_append = plan.get("snapshot_to_append")
    if not _is_sha256(claim_token):
        blocked.append(
            _blocked_reason(
                "claim_plan_contract_violation",
                "claim_plan",
                "claim_token",
                "15.9 claim plan must expose a sha256 claim_token",
            )
        )
    if not _is_sha256(snapshot_hash):
        blocked.append(
            _blocked_reason(
                "claim_plan_contract_violation",
                "claim_plan",
                "snapshot_hash",
                "15.9 claim plan must expose a sha256 snapshot_hash",
            )
        )
    elif isinstance(snapshot_to_append, dict) and snapshot_hash != _canonical_hash(snapshot_to_append):
        blocked.append(
            _blocked_reason(
                "claim_snapshot_hash_mismatch",
                "claim_plan",
                "snapshot_hash",
                "15.9 claim plan snapshot_hash must match snapshot_to_append",
            )
        )

    expected_claim_token = None
    if _is_sha256(snapshot_hash):
        expected_claim_token = _canonical_hash(
            {
                "job_id": plan.get("job_id"),
                "runtime_state_root": RUNTIME_ROOT,
                "ledger_relative_path": LEDGER_RELATIVE_PATH,
                "selection_mode": plan.get("selection_mode"),
                "source_ledger_seq": plan.get("source_ledger_seq"),
                "next_ledger_seq": plan.get("next_ledger_seq"),
                "status_transition": CLAIM_STATUS_TRANSITION,
                "snapshot_hash": snapshot_hash,
            }
        )
        if claim_token != expected_claim_token:
            blocked.append(
                _blocked_reason(
                    "claim_token_mismatch",
                    "claim_plan",
                    "claim_token",
                    "15.9 claim_token must match the selected running snapshot and ledger metadata",
                )
            )

    if snapshot is not None:
        if plan.get("job_id") != snapshot.get("job_id"):
            blocked.append(
                _blocked_reason(
                    "claim_job_mismatch",
                    "claim_plan",
                    "job_id",
                    "15.9 claim plan job_id must match the running job snapshot",
                )
            )
        if snapshot_to_append != snapshot:
            blocked.append(
                _blocked_reason(
                    "claim_snapshot_mismatch",
                    "claim_plan",
                    "snapshot_to_append",
                    "15.9 claim plan snapshot_to_append must equal the running job snapshot",
                )
            )

    return plan


def _validate_prompt_envelope_plan(
    value: Any,
    *,
    snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "prompt_envelope_contract_violation",
                "prompt_envelope",
                "prompt_envelope_plan",
                "backend invocation planning requires a 15.11 prompt envelope plan",
            )
        )
        return None

    plan = deepcopy(value)
    required_markers = {
        "schema_version": 1,
        "record_type": PROMPT_ENVELOPE_RECORD_TYPE,
        "task_id": PROMPT_ENVELOPE_TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "would_materialize": True,
        "blocked_reasons": [],
    }
    invalid_fields = []
    for field, expected in required_markers.items():
        actual = plan.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "prompt_envelope_contract_violation",
                "prompt_envelope",
                "15.11_markers",
                "15.11 prompt envelope plan must be successful, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )
        return None

    envelope_hash = plan.get("prompt_envelope_hash")
    envelope = plan.get("prompt_envelope")
    if not _is_sha256(envelope_hash):
        blocked.append(
            _blocked_reason(
                "prompt_envelope_contract_violation",
                "prompt_envelope",
                "prompt_envelope_hash",
                "15.11 prompt envelope plan must expose a sha256 prompt_envelope_hash",
            )
        )
    elif not isinstance(envelope, dict) or envelope_hash != _canonical_hash(envelope):
        blocked.append(
            _blocked_reason(
                "prompt_envelope_hash_mismatch",
                "prompt_envelope",
                "prompt_envelope_hash",
                "15.11 prompt_envelope_hash must match prompt_envelope",
            )
        )

    if snapshot is not None and isinstance(envelope, dict):
        comparisons = (
            ("job_id", envelope.get("job_id"), snapshot.get("job_id"), "prompt_envelope_job_mismatch"),
            ("job_status", envelope.get("job_status"), "running", "prompt_envelope_status_mismatch"),
            ("prompt_hash", envelope.get("prompt_hash"), snapshot.get("prompt_hash"), "prompt_envelope_hash_binding_mismatch"),
            (
                "requested_domains",
                envelope.get("requested_domains"),
                snapshot.get("requested_domains"),
                "prompt_envelope_domain_mismatch",
            ),
            (
                "router_decision_id",
                envelope.get("router_decision_id"),
                snapshot.get("router_decision", {}).get("decision_id"),
                "prompt_envelope_router_mismatch",
            ),
        )
        for field, actual, expected, code in comparisons:
            if actual != expected:
                blocked.append(
                    _blocked_reason(
                        code,
                        "prompt_envelope",
                        field,
                        "15.11 prompt envelope must bind to the same running job snapshot",
                        details={"actual": actual, "expected": expected},
                    )
                )

    return plan


def _validate_generation_settings(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "generation_settings_invalid",
                "generation_settings",
                "generation_settings",
                "generation settings must be an object",
            )
        )
        return None

    settings = deepcopy(value)
    required = frozenset(("max_new_tokens", "temperature", "top_p", "seed", "stop"))
    missing = sorted(required - set(settings))
    extra = sorted(set(settings) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "generation_settings_invalid",
                "generation_settings",
                "generation_settings",
                "generation settings must match the bounded 15.12 field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    max_new_tokens = settings["max_new_tokens"]
    if isinstance(max_new_tokens, bool) or not isinstance(max_new_tokens, int) or not (1 <= max_new_tokens <= MAX_NEW_TOKENS):
        blocked.append(
            _blocked_reason(
                "generation_settings_out_of_bounds",
                "generation_settings",
                "max_new_tokens",
                "max_new_tokens must be a small positive integer for invocation planning",
                details={"max_new_tokens_limit": MAX_NEW_TOKENS, "actual": max_new_tokens},
            )
        )

    temperature = settings["temperature"]
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not (0 <= temperature <= 2):
        blocked.append(
            _blocked_reason(
                "generation_settings_out_of_bounds",
                "generation_settings",
                "temperature",
                "temperature must be a bounded number between 0 and 2",
            )
        )

    top_p = settings["top_p"]
    if isinstance(top_p, bool) or not isinstance(top_p, (int, float)) or not (0 < top_p <= 1):
        blocked.append(
            _blocked_reason(
                "generation_settings_out_of_bounds",
                "generation_settings",
                "top_p",
                "top_p must be a bounded number in (0, 1]",
            )
        )

    seed = settings["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int) or not (0 <= seed <= MAX_SEED):
        blocked.append(
            _blocked_reason(
                "generation_settings_out_of_bounds",
                "generation_settings",
                "seed",
                "seed must be a bounded unsigned 32-bit integer",
            )
        )

    stop = settings["stop"]
    if (
        not isinstance(stop, list)
        or len(stop) > MAX_STOP_SEQUENCES
        or not all(isinstance(item, str) and len(item.encode("utf-8")) <= MAX_STOP_SEQUENCE_BYTES for item in stop)
    ):
        blocked.append(
            _blocked_reason(
                "generation_settings_out_of_bounds",
                "generation_settings",
                "stop",
                "stop must be a short list of bounded strings",
                details={
                    "max_stop_sequences": MAX_STOP_SEQUENCES,
                    "max_stop_sequence_bytes": MAX_STOP_SEQUENCE_BYTES,
                },
            )
        )

    return settings


def _validate_artifact_paths(
    value: Any,
    *,
    job_id: str | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "artifact_paths",
                "artifact_paths",
                "artifact paths must be an object of external runtime-state refs",
            )
        )
        return None

    paths = deepcopy(value)
    required = frozenset(("generated_text", "log", "metrics"))
    missing = sorted(required - set(paths))
    extra = sorted(set(paths) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "artifact_paths",
                "artifact_paths",
                "artifact paths must match the 15.1 artifact field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    expected_prefix = f"artifacts/{job_id}/" if job_id else "artifacts/"
    refs: dict[str, Any] = {}
    for name in sorted(required):
        ref = _validate_external_runtime_ref(
            paths[name],
            field=f"artifact_paths.{name}",
            expected_prefix=expected_prefix,
            blocked=blocked,
        )
        refs[name] = ref
    return refs


def plan_runtime_backend_invocation(
    job_snapshot: dict[str, Any],
    claim_plan: dict[str, Any],
    prompt_envelope_plan: dict[str, Any],
    generation_settings: dict[str, Any],
    artifact_paths: dict[str, Any],
) -> dict[str, Any]:
    """Plan a local backend invocation without invoking the backend."""

    snapshot_copy = deepcopy(job_snapshot)
    claim_copy = deepcopy(claim_plan)
    prompt_copy = deepcopy(prompt_envelope_plan)
    generation_copy = deepcopy(generation_settings)
    artifact_copy = deepcopy(artifact_paths)

    blocked: list[dict[str, Any]] = []
    snapshot = _validate_job_snapshot(snapshot_copy, blocked)
    claim = _validate_claim_plan(claim_copy, snapshot=snapshot, blocked=blocked)
    prompt = _validate_prompt_envelope_plan(prompt_copy, snapshot=snapshot, blocked=blocked)
    settings = _validate_generation_settings(generation_copy, blocked)
    artifacts = _validate_artifact_paths(artifact_copy, job_id=snapshot.get("job_id") if snapshot else None, blocked=blocked)

    backend_profile = SUPPORTED_BACKENDS.get(snapshot.get("backend")) if snapshot else None
    invocation_plan: dict[str, Any] | None = None
    invocation_plan_hash: str | None = None
    invocation_token: str | None = None

    if not blocked and snapshot is not None and claim is not None and prompt is not None and settings is not None and artifacts is not None:
        invocation_plan = {
            "job_id": snapshot["job_id"],
            "claim_token": claim["claim_token"],
            "prompt_envelope_hash": prompt["prompt_envelope_hash"],
            "prompt_hash": snapshot["prompt_hash"],
            "prompt_byte_length": prompt["prompt_byte_length"],
            "router_decision": deepcopy(snapshot["router_decision"]),
            "adapter_ids": deepcopy(snapshot["adapter_ids"]),
            "backend": snapshot["backend"],
            "backend_adapter": backend_profile["backend_adapter"] if backend_profile else None,
            "base_model_id": snapshot["base_model_id"],
            "base_model_path_ref": deepcopy(snapshot["base_model_path_ref"]),
            "cache_policy": deepcopy(snapshot["cache_policy"]),
            "generation_settings": settings,
            "artifact_paths": artifacts,
            "runtime_state_root": RUNTIME_ROOT,
        }
        invocation_plan_hash = _canonical_hash(invocation_plan)
        invocation_token = _canonical_hash(
            {
                "job_id": snapshot["job_id"],
                "claim_token": claim["claim_token"],
                "prompt_envelope_hash": prompt["prompt_envelope_hash"],
                "backend": snapshot["backend"],
                "base_model_id": snapshot["base_model_id"],
                "adapter_ids": snapshot["adapter_ids"],
                "invocation_plan_hash": invocation_plan_hash,
                "runtime_state_root": RUNTIME_ROOT,
            }
        )

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": snapshot.get("job_id") if snapshot else None,
        "claim_token": claim.get("claim_token") if claim else None,
        "prompt_envelope_hash": prompt.get("prompt_envelope_hash") if prompt else None,
        "backend": snapshot.get("backend") if snapshot else None,
        "base_model_id": snapshot.get("base_model_id") if snapshot else None,
        "adapter_ids": deepcopy(snapshot.get("adapter_ids")) if snapshot else None,
        "cache_policy": deepcopy(snapshot.get("cache_policy")) if snapshot else None,
        "generation_settings": settings,
        "artifact_paths": artifacts,
        "invocation_plan": invocation_plan,
        "invocation_plan_hash": invocation_plan_hash,
        "invocation_token": invocation_token,
        "would_invoke": not blocked,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_backend_invocation_plan(
    job_snapshot: dict[str, Any],
    claim_plan: dict[str, Any],
    prompt_envelope_plan: dict[str, Any],
    generation_settings: dict[str, Any],
    artifact_paths: dict[str, Any],
) -> dict[str, Any]:
    """Return the invocation plan or raise when planning is blocked."""

    plan = plan_runtime_backend_invocation(
        job_snapshot,
        claim_plan,
        prompt_envelope_plan,
        generation_settings,
        artifact_paths,
    )
    if not plan["would_invoke"]:
        raise RuntimeBackendInvocationPlanError(plan)
    return plan
