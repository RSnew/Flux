#!/usr/bin/env python3
"""Read-only runtime job admission dry-run for the local 2T adapter runtime."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_resource_guardrail import ResourceGuardrailError, evaluate_job_admission
from flux.runtime_state_preflight import RUNTIME_ROOT, preflight_runtime_state_documents


TASK_ID = "15.6 Runtime Job Admission Dry-Run Contract"
RECORD_TYPE = "runtime_job_admission_dry_run"

REQUIRED_ARTIFACT_FIELDS = ("generated_text", "log", "metrics")
SCOPE_SIDE_EFFECTS = {
    "ledger_appends": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "generation_started": False,
}


class RuntimeJobAdmissionError(ValueError):
    """Raised when a runtime job admission dry-run would reject the job."""

    def __init__(self, decision: dict[str, Any]) -> None:
        self.decision = decision
        codes = ", ".join(reason["code"] for reason in decision.get("blocked_reasons", []))
        super().__init__(f"runtime job admission dry-run rejected: {codes}")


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


def _snapshot_hash(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _indexed_adapters(documents: dict[str, Any]) -> set[str]:
    adapters = documents.get("adapters")
    if not isinstance(adapters, dict):
        return set()
    rows = adapters.get("adapters")
    if not isinstance(rows, list):
        return set()
    return {
        row["adapter_id"]
        for row in rows
        if isinstance(row, dict) and _is_non_empty_string(row.get("adapter_id"))
    }


def _indexed_backends(documents: dict[str, Any]) -> dict[str, dict[str, Any]]:
    backends = documents.get("backends")
    if not isinstance(backends, dict):
        return {}
    rows = backends.get("backends")
    if not isinstance(rows, list):
        return {}
    return {
        row["backend_id"]: row
        for row in rows
        if isinstance(row, dict) and _is_non_empty_string(row.get("backend_id"))
    }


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
                "request_contract_violation",
                "request",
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
                "request",
                f"{field}.kind",
                "runtime job admission only accepts external runtime state refs",
            )
        )
    if value.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "request",
                f"{field}.root",
                "external runtime ref must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                f"{field}.relative_path",
                "external runtime ref relative_path must be non-absolute",
            )
        )
        return
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                f"{field}.relative_path",
                "external runtime ref relative_path must not traverse directories",
            )
        )
    if not relative_path.startswith(expected_prefix):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                f"{field}.relative_path",
                f"external runtime ref must stay under {expected_prefix}",
            )
        )
    if value.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                f"{field}.uri",
                "runtime-state URI must match relative_path",
            )
        )
    if value.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "request",
                f"{field}.payload_present_in_repo",
                "model and adapter payload refs must remain external-only",
            )
        )


def _validate_request_contract(
    job_snapshot: dict[str, Any],
    documents: dict[str, Any],
    *,
    state_ready: bool,
) -> list[dict[str, Any]]:
    blocked: list[dict[str, Any]] = []

    if not _is_non_empty_string(job_snapshot.get("job_id")):
        blocked.append(
            _blocked_reason("request_contract_violation", "request", "job_id", "job_id is required")
        )
    prompt_hash = job_snapshot.get("prompt_hash")
    if not isinstance(prompt_hash, str) or not prompt_hash.startswith("sha256:") or len(prompt_hash) != 71:
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "prompt_hash",
                "prompt_hash must be a sha256 digest and must not contain raw prompt text",
            )
        )
    requested_domains = job_snapshot.get("requested_domains")
    if (
        not isinstance(requested_domains, list)
        or not requested_domains
        or not all(_is_non_empty_string(domain) for domain in requested_domains)
    ):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "requested_domains",
                "requested_domains must be a non-empty string list",
            )
        )
    router_decision = job_snapshot.get("router_decision")
    if not isinstance(router_decision, dict):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "router_decision",
                "router_decision must be an object",
            )
        )
    elif requested_domains and router_decision.get("selected_domain") not in requested_domains:
        blocked.append(
            _blocked_reason(
                "router_domain_mismatch",
                "request",
                "router_decision.selected_domain",
                "router selected domain must come from requested_domains",
            )
        )

    adapter_ids = job_snapshot.get("adapter_ids")
    if (
        not isinstance(adapter_ids, list)
        or not adapter_ids
        or not all(_is_non_empty_string(adapter_id) for adapter_id in adapter_ids)
    ):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "adapter_ids",
                "adapter_ids must be a non-empty string list",
            )
        )
    elif state_ready:
        indexed = _indexed_adapters(documents)
        for adapter_id in adapter_ids:
            if adapter_id not in indexed:
                blocked.append(
                    _blocked_reason(
                        "adapter_not_indexed",
                        "request",
                        "adapter_ids",
                        "requested adapter id is not present in the runtime adapter index",
                        details={"adapter_id": adapter_id},
                    )
                )

    backend = job_snapshot.get("backend")
    if not _is_non_empty_string(backend):
        blocked.append(
            _blocked_reason("request_contract_violation", "request", "backend", "backend id is required")
        )
    elif state_ready:
        backend_rows = _indexed_backends(documents)
        backend_row = backend_rows.get(backend)
        if backend_row is None:
            blocked.append(
                _blocked_reason(
                    "backend_not_indexed",
                    "request",
                    "backend",
                    "requested backend id is not present in the runtime backend index",
                    details={"backend": backend},
                )
            )
        elif backend_row.get("available") is not True:
            blocked.append(
                _blocked_reason(
                    "backend_unavailable",
                    "request",
                    "backend",
                    "requested backend is indexed but not available",
                    details={"backend": backend},
                )
            )
        else:
            cache_policy = job_snapshot.get("cache_policy")
            default_policy = backend_row.get("default_cache_policy")
            if isinstance(cache_policy, dict) and cache_policy.get("adapter_cache_mode") != default_policy:
                blocked.append(
                    _blocked_reason(
                        "cache_policy_mismatch",
                        "request",
                        "cache_policy.adapter_cache_mode",
                        "cache policy must match the selected backend default policy",
                        details={"backend": backend, "default_cache_policy": default_policy},
                    )
                )

    if not _is_non_empty_string(job_snapshot.get("base_model_id")):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "base_model_id",
                "base_model_id is required",
            )
        )
    _validate_external_runtime_ref(
        job_snapshot.get("base_model_path_ref"),
        field="base_model_path_ref",
        expected_prefix="models/base/",
        blocked=blocked,
    )

    if job_snapshot.get("status") != "queued":
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "status",
                "admission dry-run only accepts queued jobs",
            )
        )
    artifact_paths = job_snapshot.get("artifact_paths")
    if not isinstance(artifact_paths, dict):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "artifact_paths",
                "artifact_paths must be present and empty before admission",
            )
        )
    else:
        for field in REQUIRED_ARTIFACT_FIELDS:
            if artifact_paths.get(field) is not None:
                blocked.append(
                    _blocked_reason(
                        "artifact_path_not_empty",
                        "request",
                        f"artifact_paths.{field}",
                        "dry-run admission must not pre-create artifact refs",
                    )
                )
    if job_snapshot.get("error") is not None:
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "error",
                "queued admission request must not carry an error object",
            )
        )
    return blocked


def dry_run_runtime_job_admission(
    job_snapshot: dict[str, Any],
    budget: dict[str, Any],
    runtime_state_documents: dict[str, Any],
    *,
    checked_state_root_path: str | None = None,
) -> dict[str, Any]:
    """Return a read-only admission decision without mutating runtime state."""

    job_copy = deepcopy(job_snapshot)
    budget_copy = deepcopy(budget)
    documents_copy = deepcopy(runtime_state_documents)

    preflight = preflight_runtime_state_documents(
        documents_copy,
        checked_state_root_path=checked_state_root_path,
    )
    blocked: list[dict[str, Any]] = []
    if not preflight["ready_for_job_admission"]:
        blocked.append(
            _blocked_reason(
                "state_preflight_failed",
                "bootstrap_preflight",
                "runtime_state",
                "runtime state bootstrap preflight failed",
                details={
                    "failure_codes": [failure["code"] for failure in preflight["failures"]],
                    "failure_count": len(preflight["failures"]),
                },
            )
        )

    if not isinstance(job_copy, dict):
        blocked.append(
            _blocked_reason(
                "request_contract_violation",
                "request",
                "job_snapshot",
                "job_snapshot must be an object",
            )
        )
        resource_guardrail = None
    else:
        blocked.extend(
            _validate_request_contract(
                job_copy,
                documents_copy,
                state_ready=preflight["ready_for_job_admission"],
            )
        )
        try:
            resource_guardrail = evaluate_job_admission(job_copy, budget_copy)
        except ResourceGuardrailError as exc:
            resource_guardrail = None
            blocked.append(
                _blocked_reason(
                    "resource_guardrail_contract_error",
                    "resource_guardrail",
                    "job_snapshot",
                    str(exc),
                )
            )
        else:
            for violation in resource_guardrail["violations"]:
                blocked.append(
                    _blocked_reason(
                        "resource_guardrail_rejected",
                        "resource_guardrail",
                        violation["field"],
                        violation["message"],
                        details={
                            "actual": violation["actual"],
                            "limit": violation["limit"],
                            "operator": violation["operator"],
                        },
                    )
                )

    job_snapshot_hash = _snapshot_hash(job_copy) if not blocked and isinstance(job_copy, dict) else None

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": job_copy.get("job_id") if isinstance(job_copy, dict) else None,
        "job_snapshot_hash": job_snapshot_hash,
        "would_admit": not blocked,
        "status_on_admit": "queued" if not blocked else None,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "preflight": preflight,
        "resource_guardrail": resource_guardrail,
        "blocked_reasons": blocked,
    }


def require_runtime_job_admission_dry_run(
    job_snapshot: dict[str, Any],
    budget: dict[str, Any],
    runtime_state_documents: dict[str, Any],
    *,
    checked_state_root_path: str | None = None,
) -> dict[str, Any]:
    """Return the dry-run decision or raise when the job would be blocked."""

    decision = dry_run_runtime_job_admission(
        job_snapshot,
        budget,
        runtime_state_documents,
        checked_state_root_path=checked_state_root_path,
    )
    if not decision["would_admit"]:
        raise RuntimeJobAdmissionError(decision)
    return decision
