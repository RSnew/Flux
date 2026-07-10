#!/usr/bin/env python3
"""Read-only projection for append-only runtime job ledger snapshots."""

from __future__ import annotations

import json
import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_job_state import STATUSES
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.8 Runtime Job Ledger Readback Projection Contract"
RECORD_TYPE = "runtime_job_ledger_readback_projection"
LEDGER_RELATIVE_PATH = "ledger/jobs.jsonl"
LEDGER_PATH_REF = {
    "kind": "external_runtime_state_ref",
    "root": RUNTIME_ROOT,
    "relative_path": LEDGER_RELATIVE_PATH,
    "uri": f"runtime-state://{LEDGER_RELATIVE_PATH}",
    "payload_present_in_repo": False,
}
SIDE_EFFECTS = {
    "ledger_appends": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "generation_started": False,
}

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
TOP_LEVEL_FIELDS = frozenset(("schema_version", "record_type", "ledger_seq", *REQUIRED_JOB_FIELDS))
TIMING_FIELDS = (
    "queue_ms",
    "route_ms",
    "adapter_load_ms",
    "adapter_attach_ms",
    "first_token_ms",
    "generate_ms",
    "adapter_detach_ms",
    "total_ms",
)
RESOURCE_FIELDS = (
    "rss_bytes",
    "mapped_bytes",
    "adapter_cache_bytes",
    "base_model_mapped_bytes",
    "disk_free_bytes",
)
ARTIFACT_FIELDS = ("generated_text", "log", "metrics")
ROUTER_FIELDS = frozenset(("strategy", "decision_id", "selected_domain", "scores"))
ROUTER_STRATEGIES = frozenset(("keyword_v0", "embedding_stub_v1", "manual_fixture"))
CACHE_POLICY_FIELDS = frozenset(("adapter_cache_mode", "mmap", "max_active_adapter_bytes", "eviction"))
CACHE_MODES = frozenset(("mmap_lru", "metadata_only_fixture"))
EVICTIONS = frozenset(("lru", "none_fixture"))
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
JOB_ID_RE = re.compile(r"^job_[0-9]{8}T[0-9]{6}Z_[a-z0-9]{6,32}$")
CREATED_AT_RE = re.compile(r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


class RuntimeJobReadbackProjectionError(ValueError):
    """Raised when callers require a valid runtime job readback projection."""

    def __init__(self, projection: dict[str, Any]) -> None:
        self.projection = projection
        codes = ", ".join(reason["code"] for reason in projection.get("blocked_reasons", []))
        super().__init__(f"runtime job ledger readback projection rejected: {codes}")


def _blocked_reason(code: str, field: str, message: str, *, details: dict[str, Any] | None = None) -> dict[str, Any]:
    reason: dict[str, Any] = {
        "code": code,
        "stage": "ledger_readback_projection",
        "field": field,
        "message": message,
    }
    if details is not None:
        reason["details"] = details
    return reason


def _is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _validate_external_ref(
    value: Any,
    *,
    field: str,
    blocked: list[dict[str, Any]],
    allow_null: bool = False,
) -> None:
    if value is None:
        if not allow_null:
            blocked.append(
                _blocked_reason(
                    "ledger_snapshot_schema_violation",
                    field,
                    "external runtime reference is required",
                )
            )
        return
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "external runtime reference must be an object or null",
            )
        )
        return

    relative_path = value.get("relative_path")
    if value.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                f"{field}.kind",
                "ledger readback only accepts external runtime-state references",
            )
        )
    if value.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                f"{field}.root",
                "external runtime reference must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                f"{field}.relative_path",
                "external runtime reference relative_path must be non-absolute",
            )
        )
        return
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                f"{field}.relative_path",
                "external runtime reference relative_path must not traverse directories",
            )
        )
    if value.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "external_ref_uri_mismatch",
                f"{field}.uri",
                "runtime-state URI must match relative_path",
            )
        )
    if value.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                f"{field}.payload_present_in_repo",
                "model, adapter, and artifact payloads must remain outside the repository",
            )
        )


def _validate_string_list(value: Any, *, field: str, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, list) or not value or not all(_is_non_empty_string(item) for item in value):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "field must be a non-empty string list",
            )
        )
        return
    if len(value) != len(set(value)):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "field must not contain duplicate values",
            )
        )


def _validate_router_decision(row: dict[str, Any], *, field: str, blocked: list[dict[str, Any]]) -> None:
    router = row.get("router_decision")
    requested_domains = row.get("requested_domains")
    if not isinstance(router, dict):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "router_decision must be an object",
            )
        )
        return
    missing = sorted(ROUTER_FIELDS - set(router))
    extra = sorted(set(router) - ROUTER_FIELDS)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "router_decision must match the 15.1 schema field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return
    if router["strategy"] not in ROUTER_STRATEGIES or not _is_non_empty_string(router["decision_id"]):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "router_decision strategy must be known and decision_id must be non-empty",
            )
        )
    if isinstance(requested_domains, list) and router.get("selected_domain") not in requested_domains:
        blocked.append(
            _blocked_reason(
                "router_domain_mismatch",
                f"{field}.selected_domain",
                "router selected domain must come from requested_domains",
            )
        )
    scores = router.get("scores")
    if not isinstance(scores, dict) or not scores:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.scores",
                "router scores must be a non-empty object",
            )
        )
    elif not all(_is_non_empty_string(key) and isinstance(score, (int, float)) and score >= 0 for key, score in scores.items()):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.scores",
                "router scores must map non-empty domain ids to non-negative numbers",
            )
        )


def _validate_cache_policy(value: Any, *, field: str, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", field, "cache_policy must be an object")
        )
        return
    missing = sorted(CACHE_POLICY_FIELDS - set(value))
    extra = sorted(set(value) - CACHE_POLICY_FIELDS)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "cache_policy must match the 15.1 schema field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return
    if value["adapter_cache_mode"] not in CACHE_MODES or value["eviction"] not in EVICTIONS:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "cache_policy mode and eviction must be known 15.1 values",
            )
        )
    if not isinstance(value["mmap"], bool):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", f"{field}.mmap", "mmap must be boolean")
        )
    if not isinstance(value["max_active_adapter_bytes"], int) or value["max_active_adapter_bytes"] < 0:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.max_active_adapter_bytes",
                "max_active_adapter_bytes must be a non-negative integer",
            )
        )


def _validate_timings(value: Any, *, field: str, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, dict):
        blocked.append(_blocked_reason("ledger_snapshot_schema_violation", field, "timings must be an object"))
        return
    required = frozenset(TIMING_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "timings must match the 15.1 schema field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return
    for name in TIMING_FIELDS:
        timing = value[name]
        if timing is not None and (not isinstance(timing, (int, float)) or timing < 0):
            blocked.append(
                _blocked_reason(
                    "ledger_snapshot_schema_violation",
                    f"{field}.{name}",
                    "timing values must be null or non-negative numbers",
                )
            )


def _validate_resources(value: Any, *, field: str, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", field, "resource_snapshot must be an object")
        )
        return
    required = frozenset(RESOURCE_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "resource_snapshot must match the 15.1 schema field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return
    for name in RESOURCE_FIELDS:
        resource = value[name]
        if not isinstance(resource, int) or resource < 0:
            blocked.append(
                _blocked_reason(
                    "ledger_snapshot_schema_violation",
                    f"{field}.{name}",
                    "resource values must be non-negative integers",
                )
            )


def _validate_artifacts(value: Any, *, field: str, blocked: list[dict[str, Any]]) -> None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", field, "artifact_paths must be an object")
        )
        return
    required = frozenset(ARTIFACT_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "artifact_paths must match the 15.1 schema field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return
    for name in ARTIFACT_FIELDS:
        _validate_external_ref(value[name], field=f"{field}.{name}", blocked=blocked, allow_null=True)


def _validate_error(value: Any, *, field: str, blocked: list[dict[str, Any]]) -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", field, "error must be null or an object")
        )
        return
    required = frozenset(("code", "message", "stage", "retryable"))
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "error must match the 15.1 schema field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return
    if not all(_is_non_empty_string(value[name]) for name in ("code", "message", "stage")):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "error code, message, and stage must be non-empty strings",
            )
        )
    if not isinstance(value["retryable"], bool):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.retryable",
                "error.retryable must be boolean",
            )
        )


def _validate_snapshot(row: dict[str, Any], *, row_index: int, blocked: list[dict[str, Any]]) -> bool:
    field = f"ledger_rows[{row_index}]"
    keys = set(row)
    missing = sorted(TOP_LEVEL_FIELDS - keys)
    extra = sorted(keys - TOP_LEVEL_FIELDS)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "ledger row must match the 15.1 snapshot field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return False
    if row["schema_version"] != 1 or row["record_type"] != "runtime_job_snapshot":
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                field,
                "ledger row schema_version and record_type must match the 15.1 contract",
            )
        )
        return False
    if not isinstance(row["ledger_seq"], int) or row["ledger_seq"] < 1:
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.ledger_seq",
                "ledger_seq must be a positive integer",
            )
        )
        return False
    if not isinstance(row["job_id"], str) or not JOB_ID_RE.match(row["job_id"]):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", f"{field}.job_id", "job_id format is invalid")
        )
        return False
    if not isinstance(row["created_at"], str) or not CREATED_AT_RE.match(row["created_at"]):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.created_at",
                "created_at must be a UTC timestamp string",
            )
        )
    if not isinstance(row["prompt_hash"], str) or not SHA256_RE.match(row["prompt_hash"]):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.prompt_hash",
                "prompt_hash must be a sha256 digest and must not include raw prompt text",
            )
        )
    _validate_string_list(row["requested_domains"], field=f"{field}.requested_domains", blocked=blocked)
    _validate_router_decision(row, field=f"{field}.router_decision", blocked=blocked)
    _validate_string_list(row["adapter_ids"], field=f"{field}.adapter_ids", blocked=blocked)
    if not _is_non_empty_string(row["backend"]):
        blocked.append(
            _blocked_reason("ledger_snapshot_schema_violation", f"{field}.backend", "backend is required")
        )
    if not _is_non_empty_string(row["base_model_id"]):
        blocked.append(
            _blocked_reason(
                "ledger_snapshot_schema_violation",
                f"{field}.base_model_id",
                "base_model_id is required",
            )
        )
    _validate_external_ref(row["base_model_path_ref"], field=f"{field}.base_model_path_ref", blocked=blocked)
    _validate_cache_policy(row["cache_policy"], field=f"{field}.cache_policy", blocked=blocked)
    if row["status"] not in STATUSES:
        blocked.append(
            _blocked_reason(
                "unknown_status",
                f"{field}.status",
                "ledger row status must be one of the known queue states",
            )
        )
    _validate_timings(row["timings"], field=f"{field}.timings", blocked=blocked)
    _validate_resources(row["resource_snapshot"], field=f"{field}.resource_snapshot", blocked=blocked)
    _validate_artifacts(row["artifact_paths"], field=f"{field}.artifact_paths", blocked=blocked)
    _validate_error(row["error"], field=f"{field}.error", blocked=blocked)
    return True


def _summarize_job(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": row["job_id"],
        "created_at": row["created_at"],
        "ledger_seq": row["ledger_seq"],
        "status": row["status"],
        "requested_domains": deepcopy(row["requested_domains"]),
        "adapter_ids": deepcopy(row["adapter_ids"]),
        "backend": row["backend"],
        "base_model_id": row["base_model_id"],
        "total_ms": row["timings"].get("total_ms"),
        "error": deepcopy(row["error"]),
    }


def _history_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "ledger_seq": row["ledger_seq"],
        "status": row["status"],
        "timings": deepcopy(row["timings"]),
        "resource_snapshot": deepcopy(row["resource_snapshot"]),
        "artifact_paths": deepcopy(row["artifact_paths"]),
        "error": deepcopy(row["error"]),
    }


def _empty_projection(
    *,
    blocked: list[dict[str, Any]],
    snapshot_count: int = 0,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "ledger_path_ref": deepcopy(LEDGER_PATH_REF),
        "ledger_valid": False,
        "snapshot_count": snapshot_count,
        "latest_count": 0,
        "status_counts": {},
        "latest_jobs": [],
        "history_by_job": {},
        "fluxctl_inputs": {
            "status": {"snapshot_count": snapshot_count, "latest_count": 0, "by_status": {}},
            "jobs_list": [],
            "jobs_show": {},
        },
        "blocked_reasons": blocked,
        "side_effects": dict(SIDE_EFFECTS),
    }


def load_ledger_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Read a JSONL ledger file without writing, repairing, or summarizing it."""

    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                raise ValueError(f"blank JSONL row in runtime job ledger at line {line_number}")
            value = json.loads(stripped)
            if not isinstance(value, dict):
                raise ValueError(f"runtime job ledger row must be an object at line {line_number}")
            rows.append(value)
    return rows


def project_runtime_job_ledger(snapshots: Any) -> dict[str, Any]:
    """Derive latest jobs, per-job history, and status counts from snapshots."""

    if not isinstance(snapshots, list):
        return _empty_projection(
            blocked=[
                _blocked_reason(
                    "ledger_input_contract_violation",
                    "ledger_rows",
                    "runtime job ledger projection input must be a list of snapshot objects",
                )
            ]
        )

    rows = deepcopy(snapshots)
    blocked: list[dict[str, Any]] = []
    previous_seq = 0
    per_job: dict[str, list[dict[str, Any]]] = {}
    first_identity: dict[str, dict[str, Any]] = {}

    for index, row in enumerate(rows):
        field = f"ledger_rows[{index}]"
        if not isinstance(row, dict):
            blocked.append(
                _blocked_reason(
                    "ledger_input_contract_violation",
                    field,
                    "runtime job ledger rows must be objects",
                )
            )
            continue

        row_is_usable = _validate_snapshot(row, row_index=index, blocked=blocked)
        ledger_seq = row.get("ledger_seq")
        if isinstance(ledger_seq, int):
            if ledger_seq <= previous_seq:
                blocked.append(
                    _blocked_reason(
                        "ledger_seq_not_monotonic",
                        f"{field}.ledger_seq",
                        "ledger_seq must strictly increase in append order",
                        details={"previous_ledger_seq": previous_seq, "ledger_seq": ledger_seq},
                    )
                )
            previous_seq = ledger_seq

        if not row_is_usable:
            continue
        job_id = row["job_id"]
        identity = first_identity.setdefault(
            job_id,
            {"created_at": row["created_at"], "prompt_hash": row["prompt_hash"]},
        )
        for stable_field, expected in identity.items():
            if row[stable_field] != expected:
                blocked.append(
                    _blocked_reason(
                        "stable_job_field_mismatch",
                        f"{field}.{stable_field}",
                        "created_at and prompt_hash must stay stable across snapshots for a job_id",
                        details={"job_id": job_id, "expected": expected, "actual": row[stable_field]},
                    )
                )
        per_job.setdefault(job_id, []).append(deepcopy(row))

    if blocked:
        return _empty_projection(blocked=blocked, snapshot_count=len(rows))

    history_by_job = {
        job_id: sorted(history, key=lambda item: item["ledger_seq"])
        for job_id, history in sorted(per_job.items())
    }
    latest_full = [
        history[-1]
        for _job_id, history in history_by_job.items()
    ]
    latest_full = sorted(latest_full, key=lambda item: (item["created_at"], item["job_id"]))
    status_counts = dict(sorted(Counter(item["status"] for item in latest_full).items()))
    latest_jobs = [_summarize_job(item) for item in latest_full]
    jobs_show = {
        job_id: {
            "job_id": job_id,
            "latest": deepcopy(history[-1]),
            "history": [_history_row(item) for item in history],
        }
        for job_id, history in history_by_job.items()
    }

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "ledger_path_ref": deepcopy(LEDGER_PATH_REF),
        "ledger_valid": True,
        "snapshot_count": len(rows),
        "latest_count": len(latest_jobs),
        "status_counts": status_counts,
        "latest_jobs": latest_jobs,
        "history_by_job": deepcopy(history_by_job),
        "fluxctl_inputs": {
            "status": {
                "snapshot_count": len(rows),
                "latest_count": len(latest_jobs),
                "by_status": status_counts,
            },
            "jobs_list": latest_jobs,
            "jobs_show": jobs_show,
        },
        "blocked_reasons": [],
        "side_effects": dict(SIDE_EFFECTS),
    }


def require_runtime_job_ledger_projection(snapshots: Any) -> dict[str, Any]:
    """Return the projection or raise with structured blockers."""

    projection = project_runtime_job_ledger(snapshots)
    if projection["blocked_reasons"]:
        raise RuntimeJobReadbackProjectionError(projection)
    return projection
