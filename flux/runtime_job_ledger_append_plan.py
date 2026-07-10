#!/usr/bin/env python3
"""No-side-effect ledger append plan for local runtime jobs."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_job_admission import dry_run_runtime_job_admission
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.7 Runtime Job Ledger Append Plan Contract"
RECORD_TYPE = "runtime_job_ledger_append_plan"
ADMISSION_TASK_ID = "15.6 Runtime Job Admission Dry-Run Contract"
ADMISSION_RECORD_TYPE = "runtime_job_admission_dry_run"
PREFLIGHT_TASK_ID = "15.5 Runtime State Bootstrap Preflight Contract"
PREFLIGHT_RECORD_TYPE = "runtime_state_bootstrap_preflight"
LEDGER_RELATIVE_PATH = "ledger/jobs.jsonl"
LEDGER_PATH_REF = {
    "kind": "external_runtime_state_ref",
    "root": RUNTIME_ROOT,
    "relative_path": LEDGER_RELATIVE_PATH,
    "uri": f"runtime-state://{LEDGER_RELATIVE_PATH}",
    "payload_present_in_repo": False,
}
SCOPE_SIDE_EFFECTS = {
    "ledger_appends": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "generation_started": False,
}
ADMISSION_SIDE_EFFECTS = dict(SCOPE_SIDE_EFFECTS)
GUARDRAIL_RESOURCE_FIELDS = (
    "disk_free_bytes",
    "rss_bytes",
    "swap_used_bytes",
    "mapped_bytes",
    "adapter_cache_bytes",
    "adapter_cache_items",
)
REQUIRED_JOB_FIELDS = (
    "job_id",
    "created_at",
    "prompt_hash",
    "requested_domains",
    "router_decision",
    "adapter_ids",
    "backend",
    "base_model_id",
    "base_model_path_ref",
    "cache_policy",
    "status",
    "timings",
    "resource_snapshot",
    "artifact_paths",
    "error",
)
REQUIRED_ARTIFACT_FIELDS = ("generated_text", "log", "metrics")


class RuntimeJobLedgerAppendPlanError(ValueError):
    """Raised when a runtime job ledger append plan would not append."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.plan = plan
        codes = ", ".join(reason["code"] for reason in plan.get("blocked_reasons", []))
        super().__init__(f"runtime job ledger append plan rejected: {codes}")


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


def _is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _is_sha256_hash(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("sha256:") and len(value) == 71


def _validate_ledger_path_ref(value: Any, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "ledger_path_ref_invalid",
                "ledger_metadata",
                "ledger_path_ref",
                "ledger path reference must be an object",
            )
        )
        return
    if value.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "ledger_path_ref_invalid",
                "ledger_metadata",
                "ledger_path_ref.kind",
                "ledger path reference kind must be external_runtime_state_ref",
            )
        )
    if value.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "ledger_metadata",
                "ledger_path_ref.root",
                "ledger path reference must use the fixed runtime state root",
            )
        )
    if value.get("relative_path") != LEDGER_RELATIVE_PATH:
        blocked.append(
            _blocked_reason(
                "ledger_path_ref_invalid",
                "ledger_metadata",
                "ledger_path_ref.relative_path",
                "ledger path reference must point at ledger/jobs.jsonl",
            )
        )
    if value.get("uri") != f"runtime-state://{LEDGER_RELATIVE_PATH}":
        blocked.append(
            _blocked_reason(
                "ledger_path_ref_invalid",
                "ledger_metadata",
                "ledger_path_ref.uri",
                "ledger path URI must match the fixed relative path",
            )
        )
    if value.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "ledger_metadata",
                "ledger_path_ref.payload_present_in_repo",
                "ledger path must remain an external runtime-state reference",
            )
        )


def _validate_ledger_metadata(
    ledger_metadata: Any,
    *,
    job_id: str | None,
    blocked: list[dict[str, Any]],
) -> int | None:
    if not isinstance(ledger_metadata, dict):
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "ledger_metadata",
                "ledger metadata must be an object",
            )
        )
        return None

    if ledger_metadata.get("runtime_state_root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "ledger_metadata",
                "runtime_state_root",
                "ledger metadata must declare the fixed runtime state root",
            )
        )
    _validate_ledger_path_ref(ledger_metadata.get("ledger_path_ref"), blocked)
    if ledger_metadata.get("append_only") is not True:
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "append_only",
                "ledger metadata must declare append_only=true",
            )
        )

    current_max = ledger_metadata.get("current_max_ledger_seq")
    if not isinstance(current_max, int) or current_max < 0:
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "current_max_ledger_seq",
                "current_max_ledger_seq must be a non-negative integer",
            )
        )
        return None

    known_job_ids = ledger_metadata.get("known_job_ids", [])
    if not isinstance(known_job_ids, list) or not all(_is_non_empty_string(item) for item in known_job_ids):
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "known_job_ids",
                "known_job_ids must be a string list",
            )
        )
    elif job_id is not None and job_id in known_job_ids:
        blocked.append(
            _blocked_reason(
                "duplicate_job_id",
                "ledger_metadata",
                "known_job_ids",
                "queued admission append must not reuse an existing job_id",
                details={"job_id": job_id},
            )
        )

    return current_max


def _validate_admission_decision(
    admission_decision: Any,
    *,
    job_id: str | None,
    job_snapshot_hash: str | None,
    job_snapshot: dict[str, Any] | None,
    admission_recheck_context: Any,
    blocked: list[dict[str, Any]],
) -> None:
    if not isinstance(admission_decision, dict):
        blocked.append(
            _blocked_reason(
                "admission_not_passed",
                "admission_dry_run",
                "admission_decision",
                "15.6 admission decision must be an object",
            )
        )
        return
    marker_mismatches = []
    for field, expected in (
        ("schema_version", 1),
        ("record_type", ADMISSION_RECORD_TYPE),
        ("task_id", ADMISSION_TASK_ID),
    ):
        actual = admission_decision.get(field)
        if actual != expected:
            marker_mismatches.append({"field": field, "expected": expected, "actual": actual})
    if marker_mismatches:
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "15.6_markers",
                "15.6 admission decision markers must match the dry-run contract",
                details={"invalid_fields": marker_mismatches},
            )
        )
    if admission_decision.get("runtime_state_root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "admission_dry_run",
                "runtime_state_root",
                "15.6 admission decision must use the fixed runtime state root",
            )
        )
    if admission_decision.get("dry_run_only") is not True or admission_decision.get("read_only") is not True:
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "read_only",
                "15.6 admission decision must be a read-only dry-run result",
            )
        )
    if admission_decision.get("job_id") != job_id:
        blocked.append(
            _blocked_reason(
                "admission_job_mismatch",
                "admission_dry_run",
                "job_id",
                "15.6 admission decision job_id must match the append snapshot",
                details={"job_id": job_id, "admission_job_id": admission_decision.get("job_id")},
            )
        )
    if admission_decision.get("would_admit") is not True:
        blocked.append(
            _blocked_reason(
                "admission_not_passed",
                "admission_dry_run",
                "would_admit",
                "ledger append plan requires a passing 15.6 admission dry-run",
                details={
                    "admission_blocked_codes": [
                        reason.get("code")
                        for reason in admission_decision.get("blocked_reasons", [])
                        if isinstance(reason, dict)
                    ]
                },
            )
        )
    else:
        _validate_passing_admission_shape(
            admission_decision,
            job_id=job_id,
            job_snapshot=job_snapshot,
            blocked=blocked,
        )

    if admission_decision.get("would_admit") is True and job_snapshot_hash is not None:
        admission_hash = admission_decision.get("job_snapshot_hash")
        if not _is_sha256_hash(admission_hash) or admission_hash != job_snapshot_hash:
            blocked.append(
                _blocked_reason(
                    "admission_snapshot_hash_mismatch",
                    "admission_dry_run",
                    "job_snapshot_hash",
                    "15.6 admission decision must bind the exact job snapshot planned for append",
                    details={
                        "expected_job_snapshot_hash": job_snapshot_hash,
                        "admission_job_snapshot_hash": admission_hash,
                    },
                )
            )

    if not blocked:
        _validate_admission_recheck_context(
            admission_recheck_context,
            admission_decision=admission_decision,
            job_snapshot=job_snapshot,
            blocked=blocked,
        )


def _validate_admission_recheck_context(
    context: Any,
    *,
    admission_decision: dict[str, Any],
    job_snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> None:
    if admission_decision.get("would_admit") is not True or job_snapshot is None:
        return

    if context is None:
        blocked.append(
            _blocked_reason(
                "admission_recheck_missing",
                "admission_dry_run",
                "admission_recheck_context",
                "append planning requires a local 15.6 dry-run recheck context before would_append=true",
            )
        )
        return
    if not isinstance(context, dict):
        blocked.append(
            _blocked_reason(
                "admission_recheck_contract_violation",
                "admission_dry_run",
                "admission_recheck_context",
                "admission recheck context must be an object",
            )
        )
        return

    budget = context.get("budget")
    runtime_state_documents = context.get("runtime_state_documents")
    checked_state_root_path = context.get("checked_state_root_path")
    invalid_fields = []
    if not isinstance(budget, dict):
        invalid_fields.append({"field": "budget", "expected": "object", "actual": type(budget).__name__})
    if not isinstance(runtime_state_documents, dict):
        invalid_fields.append(
            {
                "field": "runtime_state_documents",
                "expected": "object",
                "actual": type(runtime_state_documents).__name__,
            }
        )
    if checked_state_root_path is not None and not isinstance(checked_state_root_path, str):
        invalid_fields.append(
            {
                "field": "checked_state_root_path",
                "expected": "string or null",
                "actual": type(checked_state_root_path).__name__,
            }
        )
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "admission_recheck_contract_violation",
                "admission_dry_run",
                "admission_recheck_context",
                "admission recheck context must include the 15.6 budget and runtime-state documents",
                details={"invalid_fields": invalid_fields},
            )
        )
        return

    recomputed = dry_run_runtime_job_admission(
        job_snapshot,
        budget,
        runtime_state_documents,
        checked_state_root_path=checked_state_root_path,
    )
    if recomputed.get("would_admit") is not True:
        blocked.append(
            _blocked_reason(
                "admission_recheck_failed",
                "admission_dry_run",
                "admission_recheck_context",
                "recomputed 15.6 admission dry-run rejected the append snapshot",
                details={
                    "admission_blocked_codes": [
                        reason.get("code")
                        for reason in recomputed.get("blocked_reasons", [])
                        if isinstance(reason, dict)
                    ],
                    "recomputed_job_snapshot_hash": recomputed.get("job_snapshot_hash"),
                    "admission_job_snapshot_hash": admission_decision.get("job_snapshot_hash"),
                },
            )
        )
        return

    if _snapshot_hash(recomputed) != _snapshot_hash(admission_decision):
        blocked.append(
            _blocked_reason(
                "admission_recheck_mismatch",
                "admission_dry_run",
                "admission_decision",
                "caller-provided 15.6 admission decision must match the local recomputed dry-run",
                details={
                    "recomputed_decision_hash": _snapshot_hash(recomputed),
                    "admission_decision_hash": _snapshot_hash(admission_decision),
                    "recomputed_job_snapshot_hash": recomputed.get("job_snapshot_hash"),
                    "admission_job_snapshot_hash": admission_decision.get("job_snapshot_hash"),
                },
            )
        )


def _validate_passing_admission_shape(
    admission_decision: dict[str, Any],
    *,
    job_id: str | None,
    job_snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> None:
    if admission_decision.get("status_on_admit") != "queued":
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "status_on_admit",
                "passing 15.6 admission decision must report status_on_admit=queued",
            )
        )

    if admission_decision.get("blocked_reasons") != []:
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "blocked_reasons",
                "passing 15.6 admission decision must have no blocked reasons",
                details={"blocked_reasons": admission_decision.get("blocked_reasons")},
            )
        )

    if admission_decision.get("side_effects") != ADMISSION_SIDE_EFFECTS:
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "side_effects",
                "15.6 admission decision must preserve zero side effects",
            )
        )

    _validate_passing_preflight_shape(admission_decision.get("preflight"), blocked)
    _validate_passing_guardrail_shape(
        admission_decision.get("resource_guardrail"),
        job_id=job_id,
        job_snapshot=job_snapshot,
        blocked=blocked,
    )


def _validate_passing_preflight_shape(value: Any, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "preflight",
                "passing 15.6 admission decision must embed a 15.5 preflight result",
            )
        )
        return

    invalid_fields = []
    for field, expected in (
        ("schema_version", 1),
        ("record_type", PREFLIGHT_RECORD_TYPE),
        ("task_id", PREFLIGHT_TASK_ID),
        ("runtime_state_root", RUNTIME_ROOT),
        ("read_only", True),
        ("ready_for_job_admission", True),
    ):
        actual = value.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})
    if value.get("failures") != []:
        invalid_fields.append({"field": "failures", "expected": [], "actual": value.get("failures")})

    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "preflight",
                "embedded 15.5 preflight result must be passing and fixed-root",
                details={"invalid_fields": invalid_fields},
            )
        )


def _validate_passing_guardrail_shape(
    value: Any,
    *,
    job_id: str | None,
    job_snapshot: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "resource_guardrail",
                "passing 15.6 admission decision must embed a 15.4 guardrail result",
            )
        )
        return

    invalid_fields = []
    for field, expected in (
        ("job_id", job_id),
        ("runtime_state_root", RUNTIME_ROOT),
        ("admitted", True),
        ("violations", []),
    ):
        actual = value.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})

    resource_snapshot = value.get("resource_snapshot")
    job_resources = job_snapshot.get("resource_snapshot") if isinstance(job_snapshot, dict) else None
    if not isinstance(resource_snapshot, dict):
        invalid_fields.append(
            {"field": "resource_snapshot", "expected": "object", "actual": resource_snapshot}
        )
    elif isinstance(job_resources, dict):
        expected_resources = {field: job_resources.get(field) for field in GUARDRAIL_RESOURCE_FIELDS}
        if resource_snapshot != expected_resources:
            invalid_fields.append(
                {
                    "field": "resource_snapshot",
                    "expected": expected_resources,
                    "actual": resource_snapshot,
                }
            )

    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "admission_contract_violation",
                "admission_dry_run",
                "resource_guardrail",
                "embedded 15.4 guardrail result must be passing and bound to the job",
                details={"invalid_fields": invalid_fields},
            )
        )


def _validate_external_runtime_ref(
    value: Any,
    *,
    field: str,
    expected_prefix: str,
    blocked: list[dict[str, Any]],
) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                field,
                "external runtime reference must be an object",
            )
        )
        return

    relative_path = value.get("relative_path")
    if value.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "job_snapshot",
                f"{field}.kind",
                "runtime job append only accepts external runtime state refs",
            )
        )
    if value.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "job_snapshot",
                f"{field}.root",
                "external runtime ref must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                f"{field}.relative_path",
                "external runtime ref relative_path must be non-absolute",
            )
        )
        return
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                f"{field}.relative_path",
                "external runtime ref relative_path must not traverse directories",
            )
        )
    if not relative_path.startswith(expected_prefix):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                f"{field}.relative_path",
                f"external runtime ref must stay under {expected_prefix}",
            )
        )
    if value.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                f"{field}.uri",
                "runtime-state URI must match relative_path",
            )
        )
    if value.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "job_snapshot",
                f"{field}.payload_present_in_repo",
                "model payload refs must remain external-only",
            )
        )


def _validate_job_snapshot(job_snapshot: Any, blocked: list[dict[str, Any]]) -> str | None:
    if not isinstance(job_snapshot, dict):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "job_snapshot",
                "job snapshot must be an object",
            )
        )
        return None

    missing = [field for field in REQUIRED_JOB_FIELDS if field not in job_snapshot]
    if missing:
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "required_fields",
                "job snapshot is missing required 15.1 ledger fields",
                details={"missing": missing},
            )
        )

    job_id = job_snapshot.get("job_id")
    if not _is_non_empty_string(job_id):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "job_id",
                "job_id is required",
            )
        )
        return None

    if job_snapshot.get("status") != "queued":
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "status",
                "initial ledger append plan only accepts queued snapshots",
            )
        )
    if job_snapshot.get("error") is not None:
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "error",
                "queued ledger append snapshot must not carry an error",
            )
        )
    prompt_hash = job_snapshot.get("prompt_hash")
    if not isinstance(prompt_hash, str) or not prompt_hash.startswith("sha256:") or len(prompt_hash) != 71:
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "prompt_hash",
                "prompt_hash must be a sha256 digest and must not contain raw prompt text",
            )
        )

    artifact_paths = job_snapshot.get("artifact_paths")
    if not isinstance(artifact_paths, dict):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "artifact_paths",
                "artifact_paths must be an object",
            )
        )
    else:
        for field in REQUIRED_ARTIFACT_FIELDS:
            if artifact_paths.get(field) is not None:
                blocked.append(
                    _blocked_reason(
                        "artifact_path_not_empty",
                        "job_snapshot",
                        f"artifact_paths.{field}",
                        "initial queued append must not pre-create artifact refs",
                    )
                )

    _validate_external_runtime_ref(
        job_snapshot.get("base_model_path_ref"),
        field="base_model_path_ref",
        expected_prefix="models/base/",
        blocked=blocked,
    )

    return job_id


def _snapshot_hash(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def plan_runtime_job_ledger_append(
    job_snapshot: dict[str, Any],
    admission_decision: dict[str, Any],
    ledger_metadata: dict[str, Any],
    admission_recheck_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the append plan for a queued job without writing the ledger."""

    job_copy = deepcopy(job_snapshot)
    admission_copy = deepcopy(admission_decision)
    metadata_copy = deepcopy(ledger_metadata)

    blocked: list[dict[str, Any]] = []
    job_id = _validate_job_snapshot(job_copy, blocked)
    job_snapshot_hash = _snapshot_hash(job_copy) if isinstance(job_copy, dict) else None
    _validate_admission_decision(
        admission_copy,
        job_id=job_id,
        job_snapshot_hash=job_snapshot_hash,
        job_snapshot=job_copy if isinstance(job_copy, dict) else None,
        admission_recheck_context=admission_recheck_context,
        blocked=blocked,
    )
    current_max = _validate_ledger_metadata(metadata_copy, job_id=job_id, blocked=blocked)

    next_ledger_seq: int | None = None
    snapshot_to_append: dict[str, Any] | None = None
    snapshot_hash: str | None = None
    if current_max is not None:
        next_ledger_seq = current_max + 1
        if isinstance(job_copy, dict):
            snapshot_to_append = deepcopy(job_copy)
            snapshot_to_append["ledger_seq"] = next_ledger_seq
            snapshot_hash = _snapshot_hash(snapshot_to_append)
    if blocked:
        snapshot_to_append = None
        snapshot_hash = None

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": job_id,
        "ledger_path_ref": dict(LEDGER_PATH_REF),
        "next_ledger_seq": next_ledger_seq if not blocked else None,
        "snapshot_hash": snapshot_hash,
        "snapshot_to_append": snapshot_to_append,
        "would_append": not blocked,
        "status_on_append": "queued" if not blocked else None,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_job_ledger_append_plan(
    job_snapshot: dict[str, Any],
    admission_decision: dict[str, Any],
    ledger_metadata: dict[str, Any],
    admission_recheck_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the append plan or raise when the snapshot would be blocked."""

    plan = plan_runtime_job_ledger_append(
        job_snapshot,
        admission_decision,
        ledger_metadata,
        admission_recheck_context,
    )
    if not plan["would_append"]:
        raise RuntimeJobLedgerAppendPlanError(plan)
    return plan
