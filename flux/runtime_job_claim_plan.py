#!/usr/bin/env python3
"""No-side-effect queued-job claim plan for the local runtime ledger."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from flux.runtime_job_readback import (
    LEDGER_PATH_REF as READBACK_LEDGER_PATH_REF,
    LEDGER_RELATIVE_PATH,
    RECORD_TYPE as READBACK_RECORD_TYPE,
    SIDE_EFFECTS as READBACK_SIDE_EFFECTS,
    TASK_ID as READBACK_TASK_ID,
)
from flux.runtime_job_state import JobStateTransitionError, transition_snapshot
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.9 Runtime Job Claim Plan Contract"
RECORD_TYPE = "runtime_job_claim_plan"
LEDGER_PATH_REF = deepcopy(READBACK_LEDGER_PATH_REF)
SCOPE_SIDE_EFFECTS = {
    "ledger_appends": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "generation_started": False,
}
STATUS_TRANSITION = {"from": "queued", "to": "running"}


class RuntimeJobClaimPlanError(ValueError):
    """Raised when a runtime job claim plan would not claim a job."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.plan = plan
        codes = ", ".join(reason["code"] for reason in plan.get("blocked_reasons", []))
        super().__init__(f"runtime job claim plan rejected: {codes}")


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


def _canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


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


def _validate_ledger_metadata(metadata: Any, blocked: list[dict[str, Any]]) -> int | None:
    if not isinstance(metadata, dict):
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "ledger_metadata",
                "ledger metadata must be an object",
            )
        )
        return None

    if metadata.get("runtime_state_root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "ledger_metadata",
                "runtime_state_root",
                "ledger metadata must declare the fixed runtime state root",
            )
        )
    if metadata.get("append_only") is not True:
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "append_only",
                "ledger metadata must declare append_only=true",
            )
        )
    _validate_ledger_path_ref(metadata.get("ledger_path_ref"), blocked)

    current_max = metadata.get("current_max_ledger_seq")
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

    known_job_ids = metadata.get("known_job_ids", [])
    if not isinstance(known_job_ids, list) or not all(_is_non_empty_string(item) for item in known_job_ids):
        blocked.append(
            _blocked_reason(
                "ledger_metadata_contract_violation",
                "ledger_metadata",
                "known_job_ids",
                "known_job_ids must be a string list when present",
            )
        )

    return current_max


def _validate_readback_projection(projection: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(projection, dict):
        blocked.append(
            _blocked_reason(
                "readback_projection_contract_violation",
                "readback_projection",
                "projection",
                "claim planning requires a 15.8 readback projection object",
            )
        )
        return None

    invalid_fields = []
    for field, expected in (
        ("schema_version", 1),
        ("record_type", READBACK_RECORD_TYPE),
        ("task_id", READBACK_TASK_ID),
        ("runtime_state_root", RUNTIME_ROOT),
        ("read_only", True),
        ("ledger_valid", True),
        ("ledger_path_ref", LEDGER_PATH_REF),
        ("blocked_reasons", []),
        ("side_effects", READBACK_SIDE_EFFECTS),
    ):
        actual = projection.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})

    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "readback_projection_contract_violation",
                "readback_projection",
                "15.8_markers",
                "15.8 readback projection must be valid, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )
        return None

    latest_jobs = projection.get("latest_jobs")
    history_by_job = projection.get("history_by_job")
    fluxctl_inputs = projection.get("fluxctl_inputs")
    jobs_show = fluxctl_inputs.get("jobs_show") if isinstance(fluxctl_inputs, dict) else None
    if not isinstance(latest_jobs, list) or not isinstance(history_by_job, dict) or not isinstance(jobs_show, dict):
        blocked.append(
            _blocked_reason(
                "readback_projection_contract_violation",
                "readback_projection",
                "projection_shape",
                "15.8 projection must include latest_jobs, history_by_job, and fluxctl jobs_show input",
            )
        )
        return None

    return projection


def _projection_max_ledger_seq(projection: dict[str, Any], blocked: list[dict[str, Any]]) -> int | None:
    values: list[int] = []
    history_by_job = projection.get("history_by_job", {})
    for job_id, history in history_by_job.items():
        if not isinstance(history, list) or not history:
            blocked.append(
                _blocked_reason(
                    "readback_projection_contract_violation",
                    "readback_projection",
                    "history_by_job",
                    "each 15.8 job history must be a non-empty list",
                    details={"job_id": job_id},
                )
            )
            continue
        for row in history:
            ledger_seq = row.get("ledger_seq") if isinstance(row, dict) else None
            if not isinstance(ledger_seq, int) or ledger_seq < 1:
                blocked.append(
                    _blocked_reason(
                        "readback_projection_contract_violation",
                        "readback_projection",
                        "history_by_job.ledger_seq",
                        "15.8 histories must expose positive integer ledger_seq values",
                        details={"job_id": job_id, "ledger_seq": ledger_seq},
                    )
                )
            else:
                values.append(ledger_seq)
    if blocked:
        return None
    return max(values, default=0)


def _latest_snapshot_by_job(projection: dict[str, Any], blocked: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for job_id, history in projection.get("history_by_job", {}).items():
        if not isinstance(job_id, str) or not isinstance(history, list) or not history:
            blocked.append(
                _blocked_reason(
                    "readback_projection_contract_violation",
                    "readback_projection",
                    "history_by_job",
                    "15.8 history_by_job must map job ids to non-empty histories",
                )
            )
            continue
        latest_snapshot = history[-1]
        if not isinstance(latest_snapshot, dict) or latest_snapshot.get("job_id") != job_id:
            blocked.append(
                _blocked_reason(
                    "readback_projection_contract_violation",
                    "readback_projection",
                    "history_by_job.latest",
                    "latest history row must be a full snapshot for its job_id",
                    details={"job_id": job_id},
                )
            )
            continue
        latest[job_id] = deepcopy(latest_snapshot)
    return latest


def _select_claim_job(
    projection: dict[str, Any],
    requested_job_id: str | None,
    blocked: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    latest_by_job = _latest_snapshot_by_job(projection, blocked)
    if blocked:
        return ("explicit_job_id" if requested_job_id is not None else "oldest_queued", None)

    if requested_job_id is not None:
        if not _is_non_empty_string(requested_job_id):
            blocked.append(
                _blocked_reason(
                    "selection_contract_violation",
                    "selection",
                    "job_id",
                    "explicit job_id selection must be a non-empty string",
                )
            )
            return ("explicit_job_id", None)
        selected = latest_by_job.get(requested_job_id)
        if selected is None:
            blocked.append(
                _blocked_reason(
                    "job_not_found",
                    "selection",
                    "job_id",
                    "explicit job_id was not present in the 15.8 latest-state projection",
                    details={"job_id": requested_job_id},
                )
            )
            return ("explicit_job_id", None)
        if selected.get("status") != "queued":
            blocked.append(
                _blocked_reason(
                    "job_not_queued",
                    "selection",
                    "status",
                    "explicit claim requires the latest job state to be queued",
                    details={"job_id": requested_job_id, "status": selected.get("status")},
                )
            )
            return ("explicit_job_id", None)
        return ("explicit_job_id", selected)

    for summary in projection.get("latest_jobs", []):
        if not isinstance(summary, dict):
            blocked.append(
                _blocked_reason(
                    "readback_projection_contract_violation",
                    "readback_projection",
                    "latest_jobs",
                    "15.8 latest_jobs entries must be objects",
                )
            )
            return ("oldest_queued", None)
        if summary.get("status") != "queued":
            continue
        selected = latest_by_job.get(summary.get("job_id"))
        if selected is None or selected.get("status") != "queued":
            blocked.append(
                _blocked_reason(
                    "readback_projection_contract_violation",
                    "readback_projection",
                    "latest_jobs",
                    "queued latest_jobs summaries must match full queued histories",
                    details={"job_id": summary.get("job_id")},
                )
            )
            return ("oldest_queued", None)
        return ("oldest_queued", selected)

    blocked.append(
        _blocked_reason(
            "no_queued_jobs",
            "selection",
            "latest_jobs",
            "oldest queued selection requires at least one latest job in queued state",
        )
    )
    return ("oldest_queued", None)


def plan_runtime_job_claim(
    readback_projection: dict[str, Any],
    ledger_metadata: dict[str, Any],
    *,
    job_id: str | None = None,
) -> dict[str, Any]:
    """Plan claiming one queued job as running without appending the ledger."""

    projection_copy = deepcopy(readback_projection)
    metadata_copy = deepcopy(ledger_metadata)

    blocked: list[dict[str, Any]] = []
    projection = _validate_readback_projection(projection_copy, blocked)
    current_max = _validate_ledger_metadata(metadata_copy, blocked)
    selection_mode = "explicit_job_id" if job_id is not None else "oldest_queued"
    selected: dict[str, Any] | None = None
    projection_max: int | None = None

    if projection is not None:
        projection_max = _projection_max_ledger_seq(projection, blocked)
        selection_mode, selected = _select_claim_job(projection, job_id, blocked)

    if current_max is not None and projection_max is not None:
        if current_max < projection_max:
            blocked.append(
                _blocked_reason(
                    "ledger_metadata_stale",
                    "ledger_metadata",
                    "current_max_ledger_seq",
                    "ledger metadata must match the 15.8 projection before claim planning",
                    details={"current_max_ledger_seq": current_max, "projection_max_ledger_seq": projection_max},
                )
            )
        elif current_max > projection_max:
            blocked.append(
                _blocked_reason(
                    "readback_projection_stale",
                    "readback_projection",
                    "history_by_job.ledger_seq",
                    "15.8 readback projection must match current ledger metadata before claim planning",
                    details={"current_max_ledger_seq": current_max, "projection_max_ledger_seq": projection_max},
                )
            )

    next_ledger_seq = current_max + 1 if current_max is not None else None
    snapshot_to_append: dict[str, Any] | None = None
    snapshot_hash: str | None = None
    claim_token: str | None = None

    if not blocked and selected is not None and next_ledger_seq is not None:
        try:
            snapshot_to_append = transition_snapshot(selected, "running", ledger_seq=next_ledger_seq)
        except JobStateTransitionError as exc:
            blocked.append(
                _blocked_reason(
                    "transition_not_allowed",
                    "state_transition",
                    "status",
                    "claim planning only supports the queued -> running transition",
                    details={"error": str(exc), "status": selected.get("status")},
                )
            )
            snapshot_to_append = None

    if not blocked and snapshot_to_append is not None:
        snapshot_hash = _canonical_hash(snapshot_to_append)
        claim_token = _canonical_hash(
            {
                "job_id": snapshot_to_append["job_id"],
                "runtime_state_root": RUNTIME_ROOT,
                "ledger_relative_path": LEDGER_RELATIVE_PATH,
                "selection_mode": selection_mode,
                "source_ledger_seq": selected["ledger_seq"] if selected else None,
                "next_ledger_seq": next_ledger_seq,
                "status_transition": STATUS_TRANSITION,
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
        "selection_mode": selection_mode,
        "requested_job_id": job_id,
        "job_id": selected.get("job_id") if selected else None,
        "source_ledger_seq": selected.get("ledger_seq") if selected else None,
        "ledger_path_ref": deepcopy(LEDGER_PATH_REF),
        "next_ledger_seq": next_ledger_seq,
        "status_transition": deepcopy(STATUS_TRANSITION),
        "claim_token": claim_token,
        "snapshot_hash": snapshot_hash,
        "snapshot_to_append": snapshot_to_append,
        "would_claim": not blocked,
        "status_on_claim": "running" if not blocked else None,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_job_claim_plan(
    readback_projection: dict[str, Any],
    ledger_metadata: dict[str, Any],
    *,
    job_id: str | None = None,
) -> dict[str, Any]:
    """Return the claim plan or raise when the queued job would be blocked."""

    plan = plan_runtime_job_claim(readback_projection, ledger_metadata, job_id=job_id)
    if not plan["would_claim"]:
        raise RuntimeJobClaimPlanError(plan)
    return plan
