#!/usr/bin/env python3
"""No-side-effect terminal completion plan for local runtime jobs."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_job_claim_plan import (
    LEDGER_PATH_REF,
    LEDGER_RELATIVE_PATH,
    SCOPE_SIDE_EFFECTS,
    _canonical_hash,
    _is_non_empty_string,
    _latest_snapshot_by_job,
    _projection_max_ledger_seq,
    _validate_ledger_metadata,
    _validate_readback_projection,
)
from flux.runtime_job_readback import ARTIFACT_FIELDS, RESOURCE_FIELDS, TIMING_FIELDS
from flux.runtime_job_state import JobStateTransitionError, TERMINAL_STATUSES, transition_snapshot
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.10 Runtime Job Completion Plan Contract"
RECORD_TYPE = "runtime_job_completion_plan"
MAX_TIMING_MS = 86_400_000
MAX_RESOURCE_BYTES = 4 * 1024 * 1024 * 1024 * 1024
STATUS_TRANSITION_FROM = "running"


class RuntimeJobCompletionPlanError(ValueError):
    """Raised when a runtime job completion plan would not complete a job."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.plan = plan
        codes = ", ".join(reason["code"] for reason in plan.get("blocked_reasons", []))
        super().__init__(f"runtime job completion plan rejected: {codes}")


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


def _is_bounded_number(value: Any, *, upper: float) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and 0 <= value <= upper


def _validate_external_artifact_ref(
    value: Any,
    *,
    field: str,
    blocked: list[dict[str, Any]],
    allow_null: bool,
) -> None:
    if value is None:
        if not allow_null:
            blocked.append(
                _blocked_reason(
                    "artifact_path_required",
                    "completion_artifacts",
                    field,
                    "terminal succeeded snapshots require an external artifact path reference",
                )
            )
        return
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "completion_artifacts",
                field,
                "artifact path must be an external runtime-state reference or null",
            )
        )
        return

    relative_path = value.get("relative_path")
    if value.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "completion_artifacts",
                f"{field}.kind",
                "artifact path kind must be external_runtime_state_ref",
            )
        )
    if value.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "completion_artifacts",
                f"{field}.root",
                "artifact path reference must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "completion_artifacts",
                f"{field}.relative_path",
                "artifact path relative_path must be non-empty and non-absolute",
            )
        )
        return
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "completion_artifacts",
                f"{field}.relative_path",
                "artifact path relative_path must not traverse directories",
            )
        )
    if value.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "completion_artifacts",
                f"{field}.uri",
                "artifact path URI must match relative_path",
            )
        )
    if value.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "completion_artifacts",
                f"{field}.payload_present_in_repo",
                "generated artifacts must remain outside the repository",
            )
        )


def _validate_timings(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    before = len(blocked)
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "completion_timings_invalid",
                "completion_timings",
                "timings",
                "completion timings must be an object",
            )
        )
        return None

    required = frozenset(TIMING_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "completion_timings_invalid",
                "completion_timings",
                "timings",
                "completion timings must match the 15.1 timing field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    for name in TIMING_FIELDS:
        timing = value[name]
        if timing is not None and not _is_bounded_number(timing, upper=MAX_TIMING_MS):
            blocked.append(
                _blocked_reason(
                    "completion_timing_out_of_bounds",
                    "completion_timings",
                    f"timings.{name}",
                    "completion timing values must be null or bounded non-negative numbers",
                    details={"max_timing_ms": MAX_TIMING_MS, "actual": timing},
                )
            )
    return deepcopy(value) if len(blocked) == before else None


def _validate_resource_snapshot(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    before = len(blocked)
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "resource_snapshot_invalid",
                "completion_resources",
                "resource_snapshot",
                "completion resource_snapshot must be an object",
            )
        )
        return None

    required = frozenset(RESOURCE_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "resource_snapshot_invalid",
                "completion_resources",
                "resource_snapshot",
                "completion resource_snapshot must match the 15.1 resource field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    for name in RESOURCE_FIELDS:
        resource = value[name]
        if isinstance(resource, bool) or not isinstance(resource, int) or resource < 0 or resource > MAX_RESOURCE_BYTES:
            blocked.append(
                _blocked_reason(
                    "resource_snapshot_out_of_bounds",
                    "completion_resources",
                    f"resource_snapshot.{name}",
                    "completion resource values must be bounded non-negative integers",
                    details={"max_resource_bytes": MAX_RESOURCE_BYTES, "actual": resource},
                )
            )
    return deepcopy(value) if len(blocked) == before else None


def _validate_artifact_paths(
    value: Any,
    terminal_status: str | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    before = len(blocked)
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "completion_artifacts",
                "artifact_paths",
                "completion artifact_paths must be an object",
            )
        )
        return None

    required = frozenset(ARTIFACT_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "completion_artifacts",
                "artifact_paths",
                "completion artifact_paths must match the 15.1 artifact field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    required_non_null = frozenset(ARTIFACT_FIELDS) if terminal_status == "succeeded" else frozenset()
    for name in ARTIFACT_FIELDS:
        _validate_external_artifact_ref(
            value[name],
            field=f"artifact_paths.{name}",
            blocked=blocked,
            allow_null=name not in required_non_null,
        )
    return deepcopy(value) if len(blocked) == before else None


def _validate_error(
    value: Any,
    terminal_status: str | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    before = len(blocked)
    if terminal_status == "failed" and value is None:
        blocked.append(
            _blocked_reason(
                "terminal_error_required",
                "completion_error",
                "error",
                "failed terminal snapshots require structured error details",
            )
        )
        return None
    if terminal_status == "succeeded" and value is not None:
        blocked.append(
            _blocked_reason(
                "terminal_error_forbidden",
                "completion_error",
                "error",
                "succeeded terminal snapshots must keep error null",
            )
        )
        return None
    if value is None:
        return None
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "completion_error",
                "error",
                "terminal error must be null or a structured object",
            )
        )
        return None

    required = frozenset(("code", "message", "stage", "retryable"))
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "completion_error",
                "error",
                "terminal error must match the 15.1 structured error field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None
    if not all(_is_non_empty_string(value[name]) for name in ("code", "message", "stage")):
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "completion_error",
                "error",
                "terminal error code, message, and stage must be non-empty strings",
            )
        )
    if not isinstance(value["retryable"], bool):
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "completion_error",
                "error.retryable",
                "terminal error retryable must be boolean",
            )
        )
    return deepcopy(value) if len(blocked) == before else None


def _select_completion_job(
    projection: dict[str, Any],
    job_id: Any,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not _is_non_empty_string(job_id):
        blocked.append(
            _blocked_reason(
                "selection_contract_violation",
                "selection",
                "job_id",
                "completion planning requires an explicit non-empty job_id",
            )
        )
        return None

    latest_by_job = _latest_snapshot_by_job(projection, blocked)
    if blocked:
        return None
    selected = latest_by_job.get(job_id)
    if selected is None:
        blocked.append(
            _blocked_reason(
                "job_not_found",
                "selection",
                "job_id",
                "explicit job_id was not present in the 15.8 latest-state projection",
                details={"job_id": job_id},
            )
        )
        return None
    if selected.get("status") != STATUS_TRANSITION_FROM:
        blocked.append(
            _blocked_reason(
                "job_not_running",
                "selection",
                "status",
                "completion planning requires the latest job state to be running",
                details={"job_id": job_id, "status": selected.get("status")},
            )
        )
        return None
    return selected


def plan_runtime_job_completion(
    readback_projection: dict[str, Any],
    ledger_metadata: dict[str, Any],
    *,
    job_id: str,
    terminal_status: str,
    timings: dict[str, Any],
    resource_snapshot: dict[str, Any],
    artifact_paths: dict[str, Any],
    error: dict[str, Any] | None,
) -> dict[str, Any]:
    """Plan one terminal runtime job snapshot without appending the ledger."""

    projection_copy = deepcopy(readback_projection)
    metadata_copy = deepcopy(ledger_metadata)
    timings_copy = deepcopy(timings)
    resources_copy = deepcopy(resource_snapshot)
    artifacts_copy = deepcopy(artifact_paths)
    error_copy = deepcopy(error)

    blocked: list[dict[str, Any]] = []
    projection = _validate_readback_projection(projection_copy, blocked)
    current_max = _validate_ledger_metadata(metadata_copy, blocked)
    selected: dict[str, Any] | None = None
    projection_max: int | None = None

    if projection is not None:
        projection_max = _projection_max_ledger_seq(projection, blocked)
        selected = _select_completion_job(projection, job_id, blocked)

    if current_max is not None and projection_max is not None:
        if current_max < projection_max:
            blocked.append(
                _blocked_reason(
                    "ledger_metadata_stale",
                    "ledger_metadata",
                    "current_max_ledger_seq",
                    "ledger metadata must match the 15.8 projection before completion planning",
                    details={"current_max_ledger_seq": current_max, "projection_max_ledger_seq": projection_max},
                )
            )
        elif current_max > projection_max:
            blocked.append(
                _blocked_reason(
                    "readback_projection_stale",
                    "readback_projection",
                    "history_by_job.ledger_seq",
                    "15.8 readback projection must match current ledger metadata before completion planning",
                    details={"current_max_ledger_seq": current_max, "projection_max_ledger_seq": projection_max},
                )
            )

    terminal_status_valid = isinstance(terminal_status, str) and terminal_status in TERMINAL_STATUSES
    if not terminal_status_valid:
        blocked.append(
            _blocked_reason(
                "terminal_status_invalid",
                "completion_status",
                "terminal_status",
                "completion planning only supports succeeded, failed, or cancelled terminal statuses",
                details={"terminal_status": terminal_status},
            )
        )
        terminal_status_for_validation = None
    else:
        terminal_status_for_validation = terminal_status

    validated_timings = _validate_timings(timings_copy, blocked)
    validated_resources = _validate_resource_snapshot(resources_copy, blocked)
    validated_artifacts = _validate_artifact_paths(artifacts_copy, terminal_status_for_validation, blocked)
    validated_error = _validate_error(error_copy, terminal_status_for_validation, blocked)

    next_ledger_seq = current_max + 1 if current_max is not None else None
    status_transition = (
        {"from": STATUS_TRANSITION_FROM, "to": terminal_status}
        if terminal_status_valid
        else None
    )
    snapshot_to_append: dict[str, Any] | None = None
    snapshot_hash: str | None = None
    completion_token: str | None = None

    if (
        not blocked
        and selected is not None
        and next_ledger_seq is not None
        and terminal_status_valid
        and validated_timings is not None
        and validated_resources is not None
        and validated_artifacts is not None
    ):
        try:
            snapshot_to_append = transition_snapshot(selected, terminal_status, ledger_seq=next_ledger_seq)
        except JobStateTransitionError as exc:
            blocked.append(
                _blocked_reason(
                    "transition_not_allowed",
                    "state_transition",
                    "status",
                    "completion planning only supports running -> terminal transitions",
                    details={"error": str(exc), "status": selected.get("status"), "terminal_status": terminal_status},
                )
            )
            snapshot_to_append = None
        else:
            snapshot_to_append["timings"] = validated_timings
            snapshot_to_append["resource_snapshot"] = validated_resources
            snapshot_to_append["artifact_paths"] = validated_artifacts
            snapshot_to_append["error"] = validated_error

    if not blocked and snapshot_to_append is not None and status_transition is not None:
        snapshot_hash = _canonical_hash(snapshot_to_append)
        completion_token = _canonical_hash(
            {
                "job_id": snapshot_to_append["job_id"],
                "runtime_state_root": RUNTIME_ROOT,
                "ledger_relative_path": LEDGER_RELATIVE_PATH,
                "source_ledger_seq": selected["ledger_seq"] if selected else None,
                "next_ledger_seq": next_ledger_seq,
                "status_transition": status_transition,
                "snapshot_hash": snapshot_hash,
            }
        )
    else:
        next_ledger_seq = None

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "requested_job_id": job_id,
        "job_id": selected.get("job_id") if selected else None,
        "requested_terminal_status": terminal_status,
        "source_ledger_seq": selected.get("ledger_seq") if selected else None,
        "ledger_path_ref": deepcopy(LEDGER_PATH_REF),
        "next_ledger_seq": next_ledger_seq,
        "status_transition": deepcopy(status_transition),
        "completion_token": completion_token,
        "snapshot_hash": snapshot_hash,
        "snapshot_to_append": snapshot_to_append,
        "would_complete": not blocked,
        "status_on_completion": terminal_status if not blocked else None,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_job_completion_plan(
    readback_projection: dict[str, Any],
    ledger_metadata: dict[str, Any],
    *,
    job_id: str,
    terminal_status: str,
    timings: dict[str, Any],
    resource_snapshot: dict[str, Any],
    artifact_paths: dict[str, Any],
    error: dict[str, Any] | None,
) -> dict[str, Any]:
    """Return the completion plan or raise when terminal append would be blocked."""

    plan = plan_runtime_job_completion(
        readback_projection,
        ledger_metadata,
        job_id=job_id,
        terminal_status=terminal_status,
        timings=timings,
        resource_snapshot=resource_snapshot,
        artifact_paths=artifact_paths,
        error=error,
    )
    if not plan["would_complete"]:
        raise RuntimeJobCompletionPlanError(plan)
    return plan
