#!/usr/bin/env python3
"""No-side-effect audit snapshot contract for terminal runtime jobs."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_artifact_manifest import (
    RECORD_TYPE as ARTIFACT_MANIFEST_RECORD_TYPE,
    SCOPE_SIDE_EFFECTS as ARTIFACT_MANIFEST_SIDE_EFFECTS,
    TASK_ID as ARTIFACT_MANIFEST_TASK_ID,
)
from flux.runtime_backend_invocation_plan import (
    RECORD_TYPE as INVOCATION_PLAN_RECORD_TYPE,
    SCOPE_SIDE_EFFECTS as INVOCATION_PLAN_SIDE_EFFECTS,
    TASK_ID as INVOCATION_PLAN_TASK_ID,
)
from flux.runtime_invocation_result_capture import (
    RECORD_TYPE as RESULT_CAPTURE_RECORD_TYPE,
    SCOPE_SIDE_EFFECTS as RESULT_CAPTURE_SIDE_EFFECTS,
    TASK_ID as RESULT_CAPTURE_TASK_ID,
)
from flux.runtime_job_completion_plan import (
    RECORD_TYPE as COMPLETION_PLAN_RECORD_TYPE,
    SCOPE_SIDE_EFFECTS as COMPLETION_PLAN_SIDE_EFFECTS,
    TASK_ID as COMPLETION_PLAN_TASK_ID,
)
from flux.runtime_job_readback import (
    ARTIFACT_FIELDS,
    RECORD_TYPE as READBACK_RECORD_TYPE,
    SIDE_EFFECTS as READBACK_SIDE_EFFECTS,
    TASK_ID as READBACK_TASK_ID,
    project_runtime_job_ledger,
)
from flux.runtime_job_state import TERMINAL_STATUSES
from flux.runtime_prompt_envelope import (
    RECORD_TYPE as PROMPT_ENVELOPE_RECORD_TYPE,
    SCOPE_SIDE_EFFECTS as PROMPT_ENVELOPE_SIDE_EFFECTS,
    TASK_ID as PROMPT_ENVELOPE_TASK_ID,
)
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.15 Runtime Job Audit Snapshot Contract"
RECORD_TYPE = "runtime_job_audit_snapshot"
AUDIT_SNAPSHOT_FIELDS = frozenset(
    (
        "job_id",
        "ledger_seq",
        "prompt_hash",
        "requested_domains",
        "router_decision",
        "adapter_ids",
        "backend",
        "base_model_id",
        "base_model_path_ref",
        "cache_policy",
        "status",
        "runtime_state_root",
        "timings",
        "resource_snapshot",
        "artifact_paths",
        "claim_token",
        "completion_plan_hash",
        "prompt_envelope_hash",
        "invocation_plan_hash",
        "result_capture_hash",
        "artifact_manifest_hash",
        "artifact_manifest_metadata",
    )
)
MODEL_PAYLOAD_SUFFIXES = frozenset((".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".mlx", ".adpt"))
FORBIDDEN_INLINE_FIELDS = frozenset(
    (
        "prompt",
        "prompt_text",
        "raw_prompt",
        "raw_prompt_text",
        "generated",
        "generated_response",
        "generated_response_text",
        "output",
        "output_text",
        "response",
        "response_text",
        "text",
        "content",
        "body",
        "payload",
        "bytes",
        "model_weights",
        "adapter_payload",
        "copied_external_runtime_state",
    )
)
SCOPE_SIDE_EFFECTS = {
    "backend_invocations": 0,
    "generation_started": False,
    "ledger_appends": 0,
    "artifact_files_opened": 0,
    "artifact_files_read": 0,
    "artifact_files_created": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "prompt_bodies_read": 0,
    "model_weights_loaded": 0,
    "adapter_payloads_loaded": 0,
    "model_files_copied": 0,
    "downloads": 0,
    "training_runs": 0,
}


class RuntimeJobAuditSnapshotError(ValueError):
    """Raised when a runtime job audit snapshot would not be accepted."""

    def __init__(self, audit_plan: dict[str, Any]) -> None:
        self.audit_plan = audit_plan
        codes = ", ".join(reason["code"] for reason in audit_plan.get("blocked_reasons", []))
        super().__init__(f"runtime job audit snapshot rejected: {codes}")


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


def _forbidden_field_paths(value: Any, *, prefix: str = "") -> list[str]:
    paths: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if key in FORBIDDEN_INLINE_FIELDS:
                paths.append(path)
            paths.extend(_forbidden_field_paths(item, prefix=path))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            paths.extend(_forbidden_field_paths(item, prefix=f"{prefix}[{index}]"))
    return paths


def _validate_external_ref(
    value: Any,
    *,
    field: str,
    blocked: list[dict[str, Any]],
    allow_null: bool = False,
    artifact_job_id: str | None = None,
    reject_payload_suffix: bool = False,
) -> dict[str, Any] | None:
    if value is None:
        if not allow_null:
            blocked.append(
                _blocked_reason(
                    "external_ref_required",
                    "audit_refs",
                    field,
                    "audit snapshots require external runtime-state references",
                )
            )
        return None
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "external_ref_invalid",
                "audit_refs",
                field,
                "external runtime reference must be an object or null",
            )
        )
        return None

    ref = deepcopy(value)
    relative_path = ref.get("relative_path")
    if ref.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "audit_refs",
                f"{field}.kind",
                "audit snapshots only accept external runtime-state references",
            )
        )
    if ref.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "audit_refs",
                f"{field}.root",
                "audit snapshot refs must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "audit_refs",
                f"{field}.relative_path",
                "external runtime reference relative_path must be non-empty and non-absolute",
            )
        )
        return ref
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "audit_refs",
                f"{field}.relative_path",
                "external runtime reference relative_path must not traverse directories",
            )
        )
    if artifact_job_id is not None and not relative_path.startswith(f"artifacts/{artifact_job_id}/"):
        blocked.append(
            _blocked_reason(
                "non_external_artifact_ref",
                "audit_refs",
                f"{field}.relative_path",
                "artifact refs must stay under artifacts/<job_id>/",
                details={"job_id": artifact_job_id, "actual": relative_path},
            )
        )
    if ref.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "external_ref_uri_mismatch",
                "audit_refs",
                f"{field}.uri",
                "runtime-state URI must match relative_path",
            )
        )
    if ref.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "audit_refs",
                f"{field}.payload_present_in_repo",
                "model, adapter, prompt, and artifact payloads must remain outside the repository",
            )
        )
    if reject_payload_suffix and Path(relative_path).suffix.lower() in MODEL_PAYLOAD_SUFFIXES:
        blocked.append(
            _blocked_reason(
                "model_or_adapter_payload_ref",
                "audit_refs",
                f"{field}.relative_path",
                "artifact refs must not point at model weights or adapter payloads",
            )
        )
    return ref


def _validate_artifact_paths(value: Any, *, job_id: str | None, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "audit_refs",
                "artifact_paths",
                "artifact_paths must be an object with the 15.1 artifact fields",
            )
        )
        return None
    missing = sorted(set(ARTIFACT_FIELDS) - set(value))
    extra = sorted(set(value) - set(ARTIFACT_FIELDS))
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "audit_refs",
                "artifact_paths",
                "artifact_paths must match the 15.1 artifact field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None
    normalized: dict[str, Any] = {}
    for name in ARTIFACT_FIELDS:
        normalized[name] = _validate_external_ref(
            value[name],
            field=f"artifact_paths.{name}",
            blocked=blocked,
            allow_null=True,
            artifact_job_id=job_id,
            reject_payload_suffix=True,
        )
    return normalized


def _validate_terminal_snapshot(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_contract_violation",
                "terminal_snapshot",
                "terminal_snapshot",
                "audit snapshots require one 15.1 job ledger snapshot object",
            )
        )
        return None

    snapshot = deepcopy(value)
    projection = project_runtime_job_ledger([snapshot])
    if projection.get("blocked_reasons"):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_contract_violation",
                "terminal_snapshot",
                "15.1_snapshot",
                "terminal snapshot must satisfy the 15.1 append-only ledger schema",
                details={"blocked_reasons": projection["blocked_reasons"]},
            )
        )
        return snapshot

    status = snapshot.get("status")
    if status not in TERMINAL_STATUSES:
        blocked.append(
            _blocked_reason(
                "terminal_status_mismatch",
                "terminal_snapshot",
                "status",
                "audit snapshots require a terminal job status",
                details={"status": status},
            )
        )
    _validate_external_ref(snapshot.get("base_model_path_ref"), field="base_model_path_ref", blocked=blocked)
    _validate_artifact_paths(snapshot.get("artifact_paths"), job_id=snapshot.get("job_id"), blocked=blocked)
    return snapshot


def _validate_success_markers(
    record: dict[str, Any],
    *,
    stage: str,
    expected_record_type: str,
    expected_task_id: str,
    expected_success_field: str,
    expected_side_effects: dict[str, Any],
    blocked: list[dict[str, Any]],
) -> bool:
    invalid_fields = []
    expected = {
        "schema_version": 1,
        "record_type": expected_record_type,
        "task_id": expected_task_id,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "blocked_reasons": [],
        "side_effects": expected_side_effects,
        expected_success_field: True,
    }
    if expected_success_field != "ledger_valid":
        expected["dry_run_only"] = True
    for field, expected_value in expected.items():
        actual = record.get(field)
        if actual != expected_value:
            invalid_fields.append({"field": field, "expected": expected_value, "actual": actual})
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                f"{stage}_contract_violation",
                stage,
                "markers",
                f"{stage} must be successful, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )
        return False
    return True


def _validate_readback_projection(
    value: Any,
    *,
    terminal_snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "readback_projection_contract_violation",
                "readback_projection",
                "readback_projection",
                "audit snapshots require one valid 15.8 readback projection",
            )
        )
        return None
    projection = deepcopy(value)
    _validate_success_markers(
        projection,
        stage="readback_projection",
        expected_record_type=READBACK_RECORD_TYPE,
        expected_task_id=READBACK_TASK_ID,
        expected_success_field="ledger_valid",
        expected_side_effects=READBACK_SIDE_EFFECTS,
        blocked=blocked,
    )
    if terminal_snapshot is None:
        return projection
    job_id = terminal_snapshot.get("job_id")
    history_by_job = projection.get("history_by_job")
    history = history_by_job.get(job_id) if isinstance(history_by_job, dict) else None
    latest = history[-1] if isinstance(history, list) and history else None
    show_latest = None
    fluxctl_inputs = projection.get("fluxctl_inputs")
    if isinstance(fluxctl_inputs, dict):
        jobs_show = fluxctl_inputs.get("jobs_show")
        if isinstance(jobs_show, dict) and isinstance(jobs_show.get(job_id), dict):
            show_latest = jobs_show[job_id].get("latest")
    if latest != terminal_snapshot or show_latest != terminal_snapshot:
        blocked.append(
            _blocked_reason(
                "readback_terminal_snapshot_mismatch",
                "readback_projection",
                "history_by_job",
                "15.8 projection latest history must contain the exact terminal snapshot",
                details={"job_id": job_id},
            )
        )
    return projection


def _completion_plan_metadata(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "record_type": plan.get("record_type"),
        "task_id": plan.get("task_id"),
        "runtime_state_root": RUNTIME_ROOT,
        "job_id": plan.get("job_id"),
        "source_ledger_seq": plan.get("source_ledger_seq"),
        "next_ledger_seq": plan.get("next_ledger_seq"),
        "status_transition": deepcopy(plan.get("status_transition")),
        "completion_token": plan.get("completion_token"),
        "snapshot_hash": plan.get("snapshot_hash"),
        "snapshot_to_append": deepcopy(plan.get("snapshot_to_append")),
    }


def _validate_completion_plan(
    value: Any,
    *,
    terminal_snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "completion_plan_contract_violation",
                "completion_plan",
                "completion_plan",
                "audit snapshots require one successful 15.10 completion plan",
            )
        )
        return None, None
    plan = deepcopy(value)
    markers_ok = _validate_success_markers(
        plan,
        stage="completion_plan",
        expected_record_type=COMPLETION_PLAN_RECORD_TYPE,
        expected_task_id=COMPLETION_PLAN_TASK_ID,
        expected_success_field="would_complete",
        expected_side_effects=COMPLETION_PLAN_SIDE_EFFECTS,
        blocked=blocked,
    )
    snapshot = plan.get("snapshot_to_append")
    if not isinstance(snapshot, dict):
        blocked.append(
            _blocked_reason(
                "completion_plan_contract_violation",
                "completion_plan",
                "snapshot_to_append",
                "15.10 completion plan must expose the terminal snapshot_to_append",
            )
        )
        return plan, None
    if terminal_snapshot is not None and snapshot != terminal_snapshot:
        blocked.append(
            _blocked_reason(
                "completion_snapshot_mismatch",
                "completion_plan",
                "snapshot_to_append",
                "15.10 completion snapshot must exactly match the terminal ledger snapshot",
            )
        )
    if plan.get("snapshot_hash") != _canonical_hash(snapshot):
        blocked.append(
            _blocked_reason(
                "completion_snapshot_hash_mismatch",
                "completion_plan",
                "snapshot_hash",
                "15.10 snapshot_hash must match snapshot_to_append",
            )
        )
    if terminal_snapshot is not None and plan.get("status_on_completion") != terminal_snapshot.get("status"):
        blocked.append(
            _blocked_reason(
                "terminal_status_mismatch",
                "completion_plan",
                "status_on_completion",
                "15.10 completion status must match the terminal snapshot",
            )
        )
    if not _is_sha256(plan.get("completion_token")):
        blocked.append(
            _blocked_reason(
                "completion_plan_contract_violation",
                "completion_plan",
                "completion_token",
                "15.10 completion plan must expose a sha256 completion_token",
            )
        )
    if not markers_ok:
        return plan, None
    return plan, _canonical_hash(_completion_plan_metadata(plan))


def _validate_prompt_envelope_plan(
    value: Any,
    *,
    terminal_snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "prompt_envelope_contract_violation",
                "prompt_envelope",
                "prompt_envelope_plan",
                "audit snapshots require one successful 15.11 prompt envelope plan",
            )
        )
        return None
    plan = deepcopy(value)
    _validate_success_markers(
        plan,
        stage="prompt_envelope",
        expected_record_type=PROMPT_ENVELOPE_RECORD_TYPE,
        expected_task_id=PROMPT_ENVELOPE_TASK_ID,
        expected_success_field="would_materialize",
        expected_side_effects=PROMPT_ENVELOPE_SIDE_EFFECTS,
        blocked=blocked,
    )
    envelope = plan.get("prompt_envelope")
    if not isinstance(envelope, dict):
        blocked.append(
            _blocked_reason(
                "prompt_envelope_contract_violation",
                "prompt_envelope",
                "prompt_envelope",
                "15.11 prompt envelope plan must expose prompt_envelope metadata",
            )
        )
        return plan
    if _forbidden_field_paths(envelope):
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "prompt_envelope",
                "prompt_envelope",
                "audit snapshots must not carry raw prompt bodies",
            )
        )
    prompt_hash = plan.get("prompt_envelope_hash")
    if not _is_sha256(prompt_hash) or prompt_hash != _canonical_hash(envelope):
        blocked.append(
            _blocked_reason(
                "prompt_envelope_hash_mismatch",
                "prompt_envelope",
                "prompt_envelope_hash",
                "15.11 prompt_envelope_hash must match prompt_envelope",
            )
        )
    if terminal_snapshot is not None:
        router = terminal_snapshot.get("router_decision") if isinstance(terminal_snapshot.get("router_decision"), dict) else {}
        comparisons = (
            ("job_id", plan.get("job_id"), terminal_snapshot.get("job_id")),
            ("prompt_hash", plan.get("prompt_hash"), terminal_snapshot.get("prompt_hash")),
            ("requested_domains", plan.get("requested_domains"), terminal_snapshot.get("requested_domains")),
            ("router_decision_id", plan.get("router_decision_id"), router.get("decision_id")),
            ("router_selected_domain", envelope.get("router_selected_domain"), router.get("selected_domain")),
        )
        mismatches = [
            {"field": field, "actual": actual, "expected": expected}
            for field, actual, expected in comparisons
            if actual != expected
        ]
        if mismatches:
            blocked.append(
                _blocked_reason(
                    "prompt_envelope_binding_mismatch",
                    "prompt_envelope",
                    "terminal_snapshot",
                    "15.11 prompt envelope must bind to the audited job snapshot",
                    details={"mismatches": mismatches},
                )
            )
    return plan


def _validate_backend_invocation_plan(
    value: Any,
    *,
    terminal_snapshot: dict[str, Any] | None,
    prompt_envelope_plan: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_plan",
                "audit snapshots require one successful 15.12 backend invocation plan",
            )
        )
        return None
    plan = deepcopy(value)
    _validate_success_markers(
        plan,
        stage="invocation_plan",
        expected_record_type=INVOCATION_PLAN_RECORD_TYPE,
        expected_task_id=INVOCATION_PLAN_TASK_ID,
        expected_success_field="would_invoke",
        expected_side_effects=INVOCATION_PLAN_SIDE_EFFECTS,
        blocked=blocked,
    )
    invocation = plan.get("invocation_plan")
    if not isinstance(invocation, dict):
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_plan",
                "15.12 invocation plan must expose invocation_plan metadata",
            )
        )
        return plan
    invocation_hash = plan.get("invocation_plan_hash")
    if not _is_sha256(invocation_hash) or invocation_hash != _canonical_hash(invocation):
        blocked.append(
            _blocked_reason(
                "invocation_plan_hash_mismatch",
                "invocation_plan",
                "invocation_plan_hash",
                "15.12 invocation_plan_hash must match invocation_plan",
            )
        )
    prompt_hash = prompt_envelope_plan.get("prompt_envelope_hash") if isinstance(prompt_envelope_plan, dict) else None
    if invocation.get("prompt_envelope_hash") != prompt_hash or plan.get("prompt_envelope_hash") != prompt_hash:
        blocked.append(
            _blocked_reason(
                "prompt_envelope_hash_mismatch",
                "invocation_plan",
                "prompt_envelope_hash",
                "15.12 invocation plan must bind the 15.11 prompt envelope hash",
            )
        )
    if not _is_sha256(invocation.get("claim_token")):
        blocked.append(
            _blocked_reason(
                "claim_token_mismatch",
                "invocation_plan",
                "claim_token",
                "15.12 invocation plan must carry a sha256 claim_token",
            )
        )
    if terminal_snapshot is not None:
        comparisons = (
            ("job_id", invocation.get("job_id"), terminal_snapshot.get("job_id"), "job_id_mismatch"),
            ("prompt_hash", invocation.get("prompt_hash"), terminal_snapshot.get("prompt_hash"), "prompt_hash_mismatch"),
            ("router_decision", invocation.get("router_decision"), terminal_snapshot.get("router_decision"), "router_decision_mismatch"),
            ("adapter_ids", invocation.get("adapter_ids"), terminal_snapshot.get("adapter_ids"), "adapter_ids_mismatch"),
            ("backend", invocation.get("backend"), terminal_snapshot.get("backend"), "backend_mismatch"),
            ("base_model_id", invocation.get("base_model_id"), terminal_snapshot.get("base_model_id"), "base_model_ref_mismatch"),
            ("base_model_path_ref", invocation.get("base_model_path_ref"), terminal_snapshot.get("base_model_path_ref"), "base_model_ref_mismatch"),
            ("cache_policy", invocation.get("cache_policy"), terminal_snapshot.get("cache_policy"), "cache_policy_mismatch"),
        )
        for field, actual, expected, code in comparisons:
            if actual != expected:
                blocked.append(
                    _blocked_reason(
                        code,
                        "invocation_plan",
                        field,
                        "15.12 invocation metadata must match the audited terminal snapshot",
                        details={"actual": actual, "expected": expected},
                    )
                )
    return plan


def _validate_result_capture(
    value: Any,
    *,
    terminal_snapshot: dict[str, Any] | None,
    invocation_plan: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "result_capture",
                "audit snapshots require one successful 15.13 invocation result capture",
            )
        )
        return None
    capture = deepcopy(value)
    _validate_success_markers(
        capture,
        stage="result_capture",
        expected_record_type=RESULT_CAPTURE_RECORD_TYPE,
        expected_task_id=RESULT_CAPTURE_TASK_ID,
        expected_success_field="would_capture",
        expected_side_effects=RESULT_CAPTURE_SIDE_EFFECTS,
        blocked=blocked,
    )
    metadata = capture.get("completion_input_metadata")
    if not isinstance(metadata, dict):
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "completion_input_metadata",
                "15.13 result capture must expose completion input metadata",
            )
        )
        return capture
    if capture.get("result_capture_hash") != _canonical_hash(metadata):
        blocked.append(
            _blocked_reason(
                "result_capture_hash_mismatch",
                "result_capture",
                "result_capture_hash",
                "15.13 result_capture_hash must match completion_input_metadata",
            )
        )
    invocation_hash = invocation_plan.get("invocation_plan_hash") if isinstance(invocation_plan, dict) else None
    if metadata.get("invocation_plan_hash") != invocation_hash or capture.get("invocation_plan_hash") != invocation_hash:
        blocked.append(
            _blocked_reason(
                "invocation_plan_hash_mismatch",
                "result_capture",
                "invocation_plan_hash",
                "15.13 result capture must bind the 15.12 invocation plan hash",
            )
        )
    if terminal_snapshot is not None:
        comparisons = (
            ("job_id", metadata.get("job_id"), terminal_snapshot.get("job_id"), "job_id_mismatch"),
            ("terminal_status", metadata.get("terminal_status"), terminal_snapshot.get("status"), "terminal_status_mismatch"),
            ("backend", metadata.get("backend"), terminal_snapshot.get("backend"), "backend_mismatch"),
            ("timings", metadata.get("timings"), terminal_snapshot.get("timings"), "timings_mismatch"),
            ("resource_snapshot", metadata.get("resource_snapshot"), terminal_snapshot.get("resource_snapshot"), "resource_snapshot_mismatch"),
            ("artifact_paths", metadata.get("artifact_paths"), terminal_snapshot.get("artifact_paths"), "artifact_paths_mismatch"),
            ("error", metadata.get("error"), terminal_snapshot.get("error"), "terminal_error_mismatch"),
        )
        for field, actual, expected, code in comparisons:
            if actual != expected:
                blocked.append(
                    _blocked_reason(
                        code,
                        "result_capture",
                        field,
                        "15.13 result capture completion metadata must match the terminal snapshot",
                    )
                )
    return capture


def _validate_artifact_manifest_plan(
    value: Any,
    *,
    terminal_snapshot: dict[str, Any] | None,
    result_capture: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_manifest_contract_violation",
                "artifact_manifest",
                "artifact_manifest",
                "audit snapshots require one successful 15.14 artifact manifest plan",
            )
        )
        return None
    plan = deepcopy(value)
    _validate_success_markers(
        plan,
        stage="artifact_manifest",
        expected_record_type=ARTIFACT_MANIFEST_RECORD_TYPE,
        expected_task_id=ARTIFACT_MANIFEST_TASK_ID,
        expected_success_field="would_accept_manifest",
        expected_side_effects=ARTIFACT_MANIFEST_SIDE_EFFECTS,
        blocked=blocked,
    )
    metadata = plan.get("artifact_manifest_metadata")
    if not isinstance(metadata, dict):
        blocked.append(
            _blocked_reason(
                "artifact_manifest_contract_violation",
                "artifact_manifest",
                "artifact_manifest_metadata",
                "15.14 artifact manifest must expose accepted artifact metadata",
            )
        )
        return plan
    if _forbidden_field_paths(metadata):
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "artifact_manifest",
                "artifact_manifest_metadata",
                "artifact manifest metadata must not inline prompt text, generated response text, or payload bytes",
            )
        )
    if plan.get("artifact_manifest_hash") != _canonical_hash(metadata):
        blocked.append(
            _blocked_reason(
                "artifact_manifest_hash_mismatch",
                "artifact_manifest",
                "artifact_manifest_hash",
                "15.14 artifact_manifest_hash must match artifact_manifest_metadata",
            )
        )
    result_hash = result_capture.get("result_capture_hash") if isinstance(result_capture, dict) else None
    if metadata.get("result_capture_hash") != result_hash or plan.get("result_capture_hash") != result_hash:
        blocked.append(
            _blocked_reason(
                "result_capture_hash_mismatch",
                "artifact_manifest",
                "result_capture_hash",
                "15.14 artifact manifest must bind the 15.13 result capture hash",
            )
        )
    if terminal_snapshot is not None:
        comparisons = (
            ("job_id", metadata.get("job_id"), terminal_snapshot.get("job_id"), "job_id_mismatch"),
            ("terminal_status", metadata.get("terminal_status"), terminal_snapshot.get("status"), "terminal_status_mismatch"),
            ("backend", metadata.get("backend"), terminal_snapshot.get("backend"), "backend_mismatch"),
            ("artifact_paths", metadata.get("artifact_paths"), terminal_snapshot.get("artifact_paths"), "artifact_paths_mismatch"),
        )
        for field, actual, expected, code in comparisons:
            if actual != expected:
                blocked.append(
                    _blocked_reason(
                        code,
                        "artifact_manifest",
                        field,
                        "15.14 artifact manifest metadata must match the terminal snapshot",
                    )
                )
    return plan


def _expected_audit_snapshot(
    *,
    terminal_snapshot: dict[str, Any],
    completion_plan_hash: str,
    prompt_envelope_plan: dict[str, Any],
    invocation_plan: dict[str, Any],
    result_capture: dict[str, Any],
    artifact_manifest_plan: dict[str, Any],
) -> dict[str, Any]:
    return {
        "job_id": terminal_snapshot["job_id"],
        "ledger_seq": terminal_snapshot["ledger_seq"],
        "prompt_hash": terminal_snapshot["prompt_hash"],
        "requested_domains": deepcopy(terminal_snapshot["requested_domains"]),
        "router_decision": deepcopy(terminal_snapshot["router_decision"]),
        "adapter_ids": deepcopy(terminal_snapshot["adapter_ids"]),
        "backend": terminal_snapshot["backend"],
        "base_model_id": terminal_snapshot["base_model_id"],
        "base_model_path_ref": deepcopy(terminal_snapshot["base_model_path_ref"]),
        "cache_policy": deepcopy(terminal_snapshot["cache_policy"]),
        "status": terminal_snapshot["status"],
        "runtime_state_root": RUNTIME_ROOT,
        "timings": deepcopy(terminal_snapshot["timings"]),
        "resource_snapshot": deepcopy(terminal_snapshot["resource_snapshot"]),
        "artifact_paths": deepcopy(terminal_snapshot["artifact_paths"]),
        "claim_token": invocation_plan["claim_token"],
        "completion_plan_hash": completion_plan_hash,
        "prompt_envelope_hash": prompt_envelope_plan["prompt_envelope_hash"],
        "invocation_plan_hash": invocation_plan["invocation_plan_hash"],
        "result_capture_hash": result_capture["result_capture_hash"],
        "artifact_manifest_hash": artifact_manifest_plan["artifact_manifest_hash"],
        "artifact_manifest_metadata": deepcopy(artifact_manifest_plan["artifact_manifest_metadata"]),
    }


def _snapshot_metadata(audit_snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": audit_snapshot["job_id"],
        "ledger_seq": audit_snapshot["ledger_seq"],
        "prompt_hash": audit_snapshot["prompt_hash"],
        "requested_domains": deepcopy(audit_snapshot["requested_domains"]),
        "router_decision": deepcopy(audit_snapshot["router_decision"]),
        "adapter_ids": deepcopy(audit_snapshot["adapter_ids"]),
        "backend": audit_snapshot["backend"],
        "base_model_id": audit_snapshot["base_model_id"],
        "base_model_path_ref": deepcopy(audit_snapshot["base_model_path_ref"]),
        "cache_policy": deepcopy(audit_snapshot["cache_policy"]),
        "terminal_status": audit_snapshot["status"],
        "runtime_state_root": RUNTIME_ROOT,
        "timings": deepcopy(audit_snapshot["timings"]),
        "resource_snapshot": deepcopy(audit_snapshot["resource_snapshot"]),
        "artifact_paths": deepcopy(audit_snapshot["artifact_paths"]),
        "chain_hashes": {
            "claim_token": audit_snapshot["claim_token"],
            "completion_plan_hash": audit_snapshot["completion_plan_hash"],
            "prompt_envelope_hash": audit_snapshot["prompt_envelope_hash"],
            "invocation_plan_hash": audit_snapshot["invocation_plan_hash"],
            "result_capture_hash": audit_snapshot["result_capture_hash"],
            "artifact_manifest_hash": audit_snapshot["artifact_manifest_hash"],
        },
        "artifact_manifest_metadata": deepcopy(audit_snapshot["artifact_manifest_metadata"]),
    }


def _validate_audit_snapshot(
    value: Any,
    *,
    expected: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "audit_snapshot_invalid",
                "audit_snapshot",
                "audit_snapshot",
                "audit snapshot must be a compact metadata object",
            )
        )
        return None

    audit = deepcopy(value)
    forbidden = _forbidden_field_paths(audit)
    if forbidden:
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "audit_snapshot",
                "audit_snapshot",
                "audit snapshots must not inline raw prompt text, generated response text, payload bytes, or copied external state",
                details={"forbidden_fields": forbidden},
            )
        )
    missing = sorted(AUDIT_SNAPSHOT_FIELDS - set(audit))
    extra = sorted((set(audit) - AUDIT_SNAPSHOT_FIELDS) - FORBIDDEN_INLINE_FIELDS)
    if missing or extra or forbidden:
        blocked.append(
            _blocked_reason(
                "audit_snapshot_invalid",
                "audit_snapshot",
                "audit_snapshot",
                "audit snapshot must match the 15.15 field set",
                details={"missing": missing, "extra": extra, "forbidden": forbidden},
            )
        )
        return audit

    if audit.get("runtime_state_root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "audit_snapshot",
                "runtime_state_root",
                "audit snapshot must use the fixed runtime state root",
            )
        )
    _validate_external_ref(audit.get("base_model_path_ref"), field="base_model_path_ref", blocked=blocked)
    _validate_artifact_paths(audit.get("artifact_paths"), job_id=audit.get("job_id"), blocked=blocked)

    if expected is None:
        return audit

    hash_mismatch_codes = {
        "claim_token": "claim_token_mismatch",
        "completion_plan_hash": "completion_plan_hash_mismatch",
        "prompt_envelope_hash": "prompt_envelope_hash_mismatch",
        "invocation_plan_hash": "invocation_plan_hash_mismatch",
        "result_capture_hash": "result_capture_hash_mismatch",
        "artifact_manifest_hash": "artifact_manifest_hash_mismatch",
    }
    field_codes = {
        "job_id": "job_id_mismatch",
        "ledger_seq": "ledger_seq_mismatch",
        "prompt_hash": "prompt_hash_mismatch",
        "requested_domains": "requested_domains_mismatch",
        "router_decision": "router_decision_mismatch",
        "adapter_ids": "adapter_ids_mismatch",
        "backend": "backend_mismatch",
        "base_model_id": "base_model_ref_mismatch",
        "base_model_path_ref": "base_model_ref_mismatch",
        "cache_policy": "cache_policy_mismatch",
        "status": "terminal_status_mismatch",
        "timings": "timings_mismatch",
        "resource_snapshot": "resource_snapshot_mismatch",
        "artifact_paths": "artifact_paths_mismatch",
        "artifact_manifest_metadata": "artifact_manifest_hash_mismatch",
    }
    for field in sorted(AUDIT_SNAPSHOT_FIELDS):
        if audit.get(field) == expected.get(field):
            continue
        code = hash_mismatch_codes.get(field, field_codes.get(field, "audit_snapshot_binding_mismatch"))
        blocked.append(
            _blocked_reason(
                code,
                "audit_snapshot",
                field,
                "audit snapshot metadata must exactly bind the validated runtime metadata chain",
                details={"actual": audit.get(field), "expected": expected.get(field)},
            )
        )
    return audit


def plan_runtime_job_audit_snapshot(
    terminal_snapshot: dict[str, Any],
    readback_projection: dict[str, Any],
    completion_plan: dict[str, Any],
    prompt_envelope_plan: dict[str, Any],
    backend_invocation_plan: dict[str, Any],
    result_capture: dict[str, Any],
    artifact_manifest_plan: dict[str, Any],
    audit_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Validate one terminal-job audit snapshot without side effects."""

    blocked: list[dict[str, Any]] = []
    terminal = _validate_terminal_snapshot(deepcopy(terminal_snapshot), blocked)
    _validate_readback_projection(deepcopy(readback_projection), terminal_snapshot=terminal, blocked=blocked)
    completion, completion_hash = _validate_completion_plan(
        deepcopy(completion_plan),
        terminal_snapshot=terminal,
        blocked=blocked,
    )
    prompt = _validate_prompt_envelope_plan(deepcopy(prompt_envelope_plan), terminal_snapshot=terminal, blocked=blocked)
    invocation = _validate_backend_invocation_plan(
        deepcopy(backend_invocation_plan),
        terminal_snapshot=terminal,
        prompt_envelope_plan=prompt,
        blocked=blocked,
    )
    capture = _validate_result_capture(
        deepcopy(result_capture),
        terminal_snapshot=terminal,
        invocation_plan=invocation,
        blocked=blocked,
    )
    manifest = _validate_artifact_manifest_plan(
        deepcopy(artifact_manifest_plan),
        terminal_snapshot=terminal,
        result_capture=capture,
        blocked=blocked,
    )

    expected: dict[str, Any] | None = None
    if (
        terminal is not None
        and completion is not None
        and completion_hash is not None
        and prompt is not None
        and invocation is not None
        and capture is not None
        and manifest is not None
        and manifest.get("artifact_manifest_metadata") is not None
    ):
        expected = _expected_audit_snapshot(
            terminal_snapshot=terminal,
            completion_plan_hash=completion_hash,
            prompt_envelope_plan=prompt,
            invocation_plan=invocation,
            result_capture=capture,
            artifact_manifest_plan=manifest,
        )

    audit = _validate_audit_snapshot(deepcopy(audit_snapshot), expected=expected, blocked=blocked)

    metadata: dict[str, Any] | None = None
    audit_hash: str | None = None
    if not blocked and audit is not None:
        metadata = _snapshot_metadata(audit)
        audit_hash = _canonical_hash(metadata)

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": audit.get("job_id") if isinstance(audit, dict) else None,
        "ledger_seq": audit.get("ledger_seq") if isinstance(audit, dict) else None,
        "prompt_hash": audit.get("prompt_hash") if isinstance(audit, dict) else None,
        "backend": audit.get("backend") if isinstance(audit, dict) else None,
        "status": audit.get("status") if isinstance(audit, dict) else None,
        "claim_token": audit.get("claim_token") if isinstance(audit, dict) else None,
        "completion_plan_hash": audit.get("completion_plan_hash") if isinstance(audit, dict) else None,
        "prompt_envelope_hash": audit.get("prompt_envelope_hash") if isinstance(audit, dict) else None,
        "invocation_plan_hash": audit.get("invocation_plan_hash") if isinstance(audit, dict) else None,
        "result_capture_hash": audit.get("result_capture_hash") if isinstance(audit, dict) else None,
        "artifact_manifest_hash": audit.get("artifact_manifest_hash") if isinstance(audit, dict) else None,
        "artifact_paths": deepcopy(audit.get("artifact_paths")) if isinstance(audit, dict) else None,
        "snapshot_metadata": metadata,
        "audit_snapshot_hash": audit_hash,
        "would_accept_snapshot": not blocked,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_job_audit_snapshot(
    terminal_snapshot: dict[str, Any],
    readback_projection: dict[str, Any],
    completion_plan: dict[str, Any],
    prompt_envelope_plan: dict[str, Any],
    backend_invocation_plan: dict[str, Any],
    result_capture: dict[str, Any],
    artifact_manifest_plan: dict[str, Any],
    audit_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Return the audit plan or raise when snapshot metadata is blocked."""

    audit_plan = plan_runtime_job_audit_snapshot(
        terminal_snapshot,
        readback_projection,
        completion_plan,
        prompt_envelope_plan,
        backend_invocation_plan,
        result_capture,
        artifact_manifest_plan,
        audit_snapshot,
    )
    if not audit_plan["would_accept_snapshot"]:
        raise RuntimeJobAuditSnapshotError(audit_plan)
    return audit_plan
