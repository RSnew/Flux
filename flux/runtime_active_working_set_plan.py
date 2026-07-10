#!/usr/bin/env python3
"""No-side-effect active working-set plan for one audited runtime job."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_job_audit_snapshot import (
    RECORD_TYPE as AUDIT_RECORD_TYPE,
    SCOPE_SIDE_EFFECTS as AUDIT_SIDE_EFFECTS,
    TASK_ID as AUDIT_TASK_ID,
)
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.16 Runtime Active Working Set Plan Contract"
RECORD_TYPE = "runtime_active_working_set_plan"
MAX_WORKING_SET_ITEMS = 16
MAX_EVICTION_CANDIDATES = 16
MAX_PLANNED_MMAP_BYTES = 2 * 1024**4
MAX_RESIDENT_MEMORY_BUDGET_BYTES = 512 * 1024**3
ALLOWED_ITEM_KINDS = frozenset(("base_model", "adapter", "expert", "small_model"))
ALLOWED_SOURCE_INDEXES = frozenset(("base_models", "adapters", "experts", "small_models"))
ALLOWED_MMAP_READ_MODES = frozenset(("mmap", "read_through_cache"))
ALLOWED_CACHE_POLICIES = frozenset(("mmap_lru",))
CREATED_AT_RE = re.compile(r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
PLAN_FIELDS = frozenset(
    (
        "working_set_plan_id",
        "job_id",
        "created_at",
        "audit_snapshot_hash",
        "prompt_hash",
        "requested_domains",
        "router_decision",
        "adapter_ids",
        "backend",
        "base_model_id",
        "base_model_path_ref",
        "cache_policy",
        "runtime_state_root",
        "mmap_policy",
        "resident_memory_budget_bytes",
        "planned_mmap_bytes",
        "planned_resident_bytes",
        "load_order",
        "working_set_items",
        "eviction_candidates",
        "blocked_reasons",
    )
)
ITEM_FIELDS = frozenset(
    (
        "item_id",
        "item_kind",
        "source_index",
        "path_ref",
        "expected_byte_count",
        "resident_byte_count",
        "mmap_read_mode",
        "attach_order",
        "cache_key",
        "compatibility_hash",
    )
)
EVICTION_FIELDS = frozenset(("cache_key", "reason", "expected_free_bytes"))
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
        "payload",
        "payload_bytes",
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
    "mmap_opens": 0,
    "payload_bytes_read": 0,
    "downloads": 0,
    "training_runs": 0,
}


class RuntimeActiveWorkingSetPlanError(ValueError):
    """Raised when an active working-set plan would not be accepted."""

    def __init__(self, working_set_plan: dict[str, Any]) -> None:
        self.working_set_plan = working_set_plan
        codes = ", ".join(reason["code"] for reason in working_set_plan.get("blocked_reasons", []))
        super().__init__(f"runtime active working-set plan rejected: {codes}")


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


def _is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _is_bounded_int(value: Any, *, upper: int) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and 0 <= value <= upper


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
                "active working-set items require external runtime-state references",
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
                "parameter path refs must be external runtime-state references",
            )
        )
    if ref.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "external_refs",
                f"{field}.root",
                "parameter path refs must use the fixed runtime state root",
            )
        )
    if ref.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "repo_local_payload_ref",
                "external_refs",
                f"{field}.payload_present_in_repo",
                "model and adapter payloads must not be present in the repository",
            )
        )
    if not isinstance(relative_path, str) or not relative_path:
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "external_refs",
                f"{field}.relative_path",
                "external runtime ref relative_path must be non-empty",
            )
        )
        return ref
    if relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "system_disk_payload_ref",
                "external_refs",
                f"{field}.relative_path",
                "parameter refs must not be absolute system-disk paths",
            )
        )
        return ref
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "external_refs",
                f"{field}.relative_path",
                "external runtime ref relative_path must not traverse directories",
            )
        )
    if not relative_path.startswith(expected_prefix):
        blocked.append(
            _blocked_reason(
                "external_ref_path_invalid",
                "external_refs",
                f"{field}.relative_path",
                f"parameter ref must stay under {expected_prefix}",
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
    return ref


def _validate_audit_plan(value: Any, blocked: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "audit_snapshot_contract_violation",
                "audit_snapshot",
                "audit_plan",
                "active working-set planning requires one accepted 15.15 audit plan",
            )
        )
        return None, None

    plan = deepcopy(value)
    required_markers = {
        "schema_version": 1,
        "record_type": AUDIT_RECORD_TYPE,
        "task_id": AUDIT_TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "would_accept_snapshot": True,
        "blocked_reasons": [],
        "side_effects": AUDIT_SIDE_EFFECTS,
    }
    invalid_fields = []
    for field, expected in required_markers.items():
        actual = plan.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "audit_snapshot_contract_violation",
                "audit_snapshot",
                "15.15_markers",
                "15.15 audit plan must be accepted, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )

    metadata = plan.get("snapshot_metadata")
    audit_hash = plan.get("audit_snapshot_hash")
    if not isinstance(metadata, dict):
        blocked.append(
            _blocked_reason(
                "audit_snapshot_contract_violation",
                "audit_snapshot",
                "snapshot_metadata",
                "15.15 audit plan must expose compact snapshot metadata",
            )
        )
        return plan, None
    if _forbidden_field_paths(metadata):
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "audit_snapshot",
                "snapshot_metadata",
                "15.15 audit metadata must not inline prompt text, generated text, or payload bytes",
            )
        )
    if not _is_sha256(audit_hash) or audit_hash != _canonical_hash(metadata):
        blocked.append(
            _blocked_reason(
                "audit_snapshot_hash_mismatch",
                "audit_snapshot",
                "audit_snapshot_hash",
                "15.15 audit_snapshot_hash must match snapshot_metadata",
            )
        )
    return plan, metadata


def _rows_by_id(rows: Any, *, id_field: str) -> dict[str, dict[str, Any]]:
    if not isinstance(rows, list):
        return {}
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and _is_non_empty_string(row.get(id_field)):
            indexed[row[id_field]] = deepcopy(row)
    return indexed


def _validate_runtime_metadata(value: Any, blocked: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    indexes: dict[str, dict[str, dict[str, Any]]] = {
        "base_models": {},
        "adapters": {},
        "experts": {},
        "small_models": {},
        "backends": {},
    }
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "runtime_metadata_contract_violation",
                "runtime_metadata",
                "runtime_metadata",
                "active working-set planning requires indexed runtime metadata",
            )
        )
        return indexes

    if value.get("runtime_state_root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "runtime_metadata",
                "runtime_state_root",
                "runtime metadata must use the fixed runtime state root",
            )
        )
    indexes["base_models"] = _rows_by_id(value.get("base_models"), id_field="base_model_id")
    indexes["adapters"] = _rows_by_id(value.get("adapters"), id_field="adapter_id")
    indexes["experts"] = _rows_by_id(value.get("experts", []), id_field="expert_id")
    indexes["small_models"] = _rows_by_id(value.get("small_models", []), id_field="small_model_id")
    indexes["backends"] = _rows_by_id(value.get("backends"), id_field="backend_id")
    if not indexes["base_models"]:
        blocked.append(
            _blocked_reason(
                "runtime_metadata_contract_violation",
                "runtime_metadata",
                "base_models",
                "runtime metadata must include a base model index",
            )
        )
    if not indexes["adapters"]:
        blocked.append(
            _blocked_reason(
                "runtime_metadata_contract_violation",
                "runtime_metadata",
                "adapters",
                "runtime metadata must include an adapter index",
            )
        )
    if not indexes["backends"]:
        blocked.append(
            _blocked_reason(
                "runtime_metadata_contract_violation",
                "runtime_metadata",
                "backends",
                "runtime metadata must include a backend index",
            )
        )
    return indexes


def _row_int(row: dict[str, Any], field: str, *, upper: int, blocked: list[dict[str, Any]], row_name: str) -> int | None:
    value = row.get(field)
    if not _is_bounded_int(value, upper=upper):
        blocked.append(
            _blocked_reason(
                "indexed_metadata_invalid",
                "runtime_metadata",
                f"{row_name}.{field}",
                f"{field} must be a bounded non-negative integer",
            )
        )
        return None
    return value


def _indexed_item(
    *,
    item_id: str,
    item_kind: str,
    source_index: str,
    path_ref: dict[str, Any],
    expected_byte_count: int,
    resident_byte_count: int,
    attach_order: int,
    cache_key: str,
    compatibility_hash: str,
) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "item_kind": item_kind,
        "source_index": source_index,
        "path_ref": deepcopy(path_ref),
        "expected_byte_count": expected_byte_count,
        "resident_byte_count": resident_byte_count,
        "mmap_read_mode": "mmap",
        "attach_order": attach_order,
        "cache_key": cache_key,
        "compatibility_hash": compatibility_hash,
    }


def _validate_indexed_row_common(
    row: dict[str, Any],
    *,
    row_name: str,
    path_field: str,
    expected_prefix: str,
    blocked: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, int | None, int | None, str | None, str | None]:
    ref = _validate_external_runtime_ref(
        row.get(path_field),
        field=f"{row_name}.{path_field}",
        expected_prefix=expected_prefix,
        blocked=blocked,
    )
    expected_bytes = _row_int(row, "bytes", upper=MAX_PLANNED_MMAP_BYTES, blocked=blocked, row_name=row_name)
    resident_bytes = _row_int(
        row,
        "resident_bytes",
        upper=MAX_RESIDENT_MEMORY_BUDGET_BYTES,
        blocked=blocked,
        row_name=row_name,
    )
    compatibility_hash = row.get("compatibility_hash")
    cache_key = row.get("cache_key")
    if not _is_sha256(compatibility_hash):
        blocked.append(
            _blocked_reason(
                "indexed_metadata_invalid",
                "runtime_metadata",
                f"{row_name}.compatibility_hash",
                "indexed parameter rows require a sha256 compatibility hash",
            )
        )
        compatibility_hash = None
    if not _is_non_empty_string(cache_key):
        blocked.append(
            _blocked_reason(
                "indexed_metadata_invalid",
                "runtime_metadata",
                f"{row_name}.cache_key",
                "indexed parameter rows require a cache key",
            )
        )
        cache_key = None
    if row.get("mmap_eligible") is not True:
        blocked.append(
            _blocked_reason(
                "indexed_metadata_invalid",
                "runtime_metadata",
                f"{row_name}.mmap_eligible",
                "active working-set parameters must be mmap eligible",
            )
        )
    return ref, expected_bytes, resident_bytes, cache_key, compatibility_hash


def _expected_items(
    audit_metadata: dict[str, Any] | None,
    indexes: dict[str, dict[str, dict[str, Any]]],
    blocked: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if audit_metadata is None:
        return []

    items: list[dict[str, Any]] = []
    backend_id = audit_metadata.get("backend")
    backend = indexes["backends"].get(backend_id)
    if backend is None:
        blocked.append(
            _blocked_reason(
                "unknown_backend_id",
                "runtime_metadata",
                "backend",
                "audited backend must be present in the runtime backend index",
                details={"backend": backend_id},
            )
        )
    else:
        if backend.get("available") is not True:
            blocked.append(
                _blocked_reason(
                    "backend_unavailable",
                    "runtime_metadata",
                    "backend.available",
                    "audited backend must be available before planning a working set",
                )
            )
        capabilities = backend.get("capabilities") if isinstance(backend.get("capabilities"), dict) else {}
        if capabilities.get("mmap_adapters") is not True:
            blocked.append(
                _blocked_reason(
                    "backend_no_mmap",
                    "runtime_metadata",
                    "backend.capabilities.mmap_adapters",
                    "audited backend must support mmap adapter access",
                )
            )
        if backend.get("default_cache_policy") not in ALLOWED_CACHE_POLICIES:
            blocked.append(
                _blocked_reason(
                    "unknown_cache_policy",
                    "runtime_metadata",
                    "backend.default_cache_policy",
                    "backend default cache policy must be a known mmap policy",
                )
            )

    cache_policy = audit_metadata.get("cache_policy")
    if (
        not isinstance(cache_policy, dict)
        or cache_policy.get("adapter_cache_mode") not in ALLOWED_CACHE_POLICIES
        or cache_policy.get("mmap") is not True
        or cache_policy.get("eviction") != "lru"
    ):
        blocked.append(
            _blocked_reason(
                "unknown_cache_policy",
                "audit_snapshot",
                "cache_policy",
                "audited cache policy must be mmap_lru with lru eviction",
            )
        )

    base_model_id = audit_metadata.get("base_model_id")
    base_model = indexes["base_models"].get(base_model_id)
    if base_model is None:
        blocked.append(
            _blocked_reason(
                "base_model_not_indexed",
                "runtime_metadata",
                "base_model_id",
                "audited base model must be present in the runtime base model index",
                details={"base_model_id": base_model_id},
            )
        )
    else:
        ref, expected_bytes, resident_bytes, cache_key, compatibility_hash = _validate_indexed_row_common(
            base_model,
            row_name=f"base_models.{base_model_id}",
            path_field="path_ref",
            expected_prefix="models/base/",
            blocked=blocked,
        )
        if ref != audit_metadata.get("base_model_path_ref"):
            blocked.append(
                _blocked_reason(
                    "base_model_ref_mismatch",
                    "runtime_metadata",
                    "base_model_path_ref",
                    "indexed base model path ref must match the 15.15 audit snapshot",
                )
            )
        if ref is not None and expected_bytes is not None and resident_bytes is not None and cache_key and compatibility_hash:
            items.append(
                _indexed_item(
                    item_id=f"base_model:{base_model_id}",
                    item_kind="base_model",
                    source_index="base_models",
                    path_ref=ref,
                    expected_byte_count=expected_bytes,
                    resident_byte_count=resident_bytes,
                    attach_order=0,
                    cache_key=cache_key,
                    compatibility_hash=compatibility_hash,
                )
            )

    adapter_ids = audit_metadata.get("adapter_ids")
    if not isinstance(adapter_ids, list):
        blocked.append(
            _blocked_reason(
                "adapter_ids_mismatch",
                "audit_snapshot",
                "adapter_ids",
                "15.15 audit metadata must expose adapter ids",
            )
        )
        return items

    for offset, adapter_id in enumerate(adapter_ids, start=1):
        adapter = indexes["adapters"].get(adapter_id)
        if adapter is None:
            blocked.append(
                _blocked_reason(
                    "adapter_not_indexed",
                    "runtime_metadata",
                    "adapter_ids",
                    "audited adapter must be present in the runtime adapter index",
                    details={"adapter_id": adapter_id},
                )
            )
            continue
        if adapter.get("status") != "available":
            blocked.append(
                _blocked_reason(
                    "adapter_unavailable",
                    "runtime_metadata",
                    f"adapters.{adapter_id}.status",
                    "audited adapter must be available before planning a working set",
                )
            )
        ref, expected_bytes, resident_bytes, cache_key, compatibility_hash = _validate_indexed_row_common(
            adapter,
            row_name=f"adapters.{adapter_id}",
            path_field="adapter_path_ref",
            expected_prefix="adapters/",
            blocked=blocked,
        )
        if ref is not None and expected_bytes is not None and resident_bytes is not None and cache_key and compatibility_hash:
            items.append(
                _indexed_item(
                    item_id=f"adapter:{adapter_id}",
                    item_kind="adapter",
                    source_index="adapters",
                    path_ref=ref,
                    expected_byte_count=expected_bytes,
                    resident_byte_count=resident_bytes,
                    attach_order=offset,
                    cache_key=cache_key,
                    compatibility_hash=compatibility_hash,
                )
            )
    return items


def _expected_eviction_candidates(runtime_metadata: dict[str, Any]) -> list[dict[str, Any]]:
    cache_state = runtime_metadata.get("cache_state") if isinstance(runtime_metadata, dict) else {}
    candidates = cache_state.get("eviction_candidates") if isinstance(cache_state, dict) else []
    return deepcopy(candidates) if isinstance(candidates, list) else []


def _default_mmap_policy() -> dict[str, Any]:
    return {
        "mode": "mmap_lru",
        "open_mode": "read_only",
        "parameter_access": "mmap",
        "cache_key_namespace": "runtime-working-set-v1",
    }


def build_runtime_active_working_set_candidate(
    audit_plan: dict[str, Any],
    runtime_metadata: dict[str, Any],
    *,
    working_set_plan_id: str,
    created_at: str,
    resident_memory_budget_bytes: int | None = None,
) -> dict[str, Any]:
    """Derive a candidate active working-set plan from accepted metadata only."""

    snapshot = audit_plan["snapshot_metadata"]
    indexes = {
        "base_models": _rows_by_id(runtime_metadata.get("base_models"), id_field="base_model_id"),
        "adapters": _rows_by_id(runtime_metadata.get("adapters"), id_field="adapter_id"),
    }

    items: list[dict[str, Any]] = []
    base_model = indexes["base_models"][snapshot["base_model_id"]]
    items.append(
        _indexed_item(
            item_id=f"base_model:{snapshot['base_model_id']}",
            item_kind="base_model",
            source_index="base_models",
            path_ref=base_model["path_ref"],
            expected_byte_count=base_model["bytes"],
            resident_byte_count=base_model["resident_bytes"],
            attach_order=0,
            cache_key=base_model["cache_key"],
            compatibility_hash=base_model["compatibility_hash"],
        )
    )
    for offset, adapter_id in enumerate(snapshot["adapter_ids"], start=1):
        adapter = indexes["adapters"][adapter_id]
        items.append(
            _indexed_item(
                item_id=f"adapter:{adapter_id}",
                item_kind="adapter",
                source_index="adapters",
                path_ref=adapter["adapter_path_ref"],
                expected_byte_count=adapter["bytes"],
                resident_byte_count=adapter["resident_bytes"],
                attach_order=offset,
                cache_key=adapter["cache_key"],
                compatibility_hash=adapter["compatibility_hash"],
            )
        )

    planned_mmap_bytes = sum(item["expected_byte_count"] for item in items)
    planned_resident_bytes = sum(item["resident_byte_count"] for item in items)
    budget = resident_memory_budget_bytes if resident_memory_budget_bytes is not None else max(
        planned_resident_bytes,
        128 * 1024 * 1024,
    )
    return {
        "working_set_plan_id": working_set_plan_id,
        "job_id": snapshot["job_id"],
        "created_at": created_at,
        "audit_snapshot_hash": audit_plan["audit_snapshot_hash"],
        "prompt_hash": snapshot["prompt_hash"],
        "requested_domains": deepcopy(snapshot["requested_domains"]),
        "router_decision": deepcopy(snapshot["router_decision"]),
        "adapter_ids": deepcopy(snapshot["adapter_ids"]),
        "backend": snapshot["backend"],
        "base_model_id": snapshot["base_model_id"],
        "base_model_path_ref": deepcopy(snapshot["base_model_path_ref"]),
        "cache_policy": deepcopy(snapshot["cache_policy"]),
        "runtime_state_root": RUNTIME_ROOT,
        "mmap_policy": _default_mmap_policy(),
        "resident_memory_budget_bytes": budget,
        "planned_mmap_bytes": planned_mmap_bytes,
        "planned_resident_bytes": planned_resident_bytes,
        "load_order": [item["item_id"] for item in sorted(items, key=lambda item: item["attach_order"])],
        "working_set_items": items,
        "eviction_candidates": _expected_eviction_candidates(runtime_metadata),
        "blocked_reasons": [],
    }


def _validate_cache_and_mmap_policy(candidate: dict[str, Any], blocked: list[dict[str, Any]]) -> None:
    cache_policy = candidate.get("cache_policy")
    if (
        not isinstance(cache_policy, dict)
        or cache_policy.get("adapter_cache_mode") not in ALLOWED_CACHE_POLICIES
        or cache_policy.get("mmap") is not True
        or cache_policy.get("eviction") != "lru"
    ):
        blocked.append(
            _blocked_reason(
                "unknown_cache_policy",
                "working_set_plan",
                "cache_policy",
                "working-set plan cache policy must be mmap_lru with lru eviction",
            )
        )
    mmap_policy = candidate.get("mmap_policy")
    expected = _default_mmap_policy()
    if not isinstance(mmap_policy, dict):
        blocked.append(
            _blocked_reason(
                "mmap_policy_invalid",
                "working_set_plan",
                "mmap_policy",
                "mmap_policy must describe read-only mmap access",
            )
        )
        return
    if mmap_policy.get("mode") not in ALLOWED_CACHE_POLICIES:
        blocked.append(
            _blocked_reason(
                "unknown_cache_policy",
                "working_set_plan",
                "mmap_policy.mode",
                "mmap_policy.mode must be a known mmap cache policy",
            )
        )
    mismatches = [
        {"field": field, "actual": mmap_policy.get(field), "expected": expected_value}
        for field, expected_value in expected.items()
        if mmap_policy.get(field) != expected_value
    ]
    if mismatches:
        blocked.append(
            _blocked_reason(
                "mmap_policy_mismatch",
                "working_set_plan",
                "mmap_policy",
                "mmap_policy must describe read-only future mmap access only",
                details={"mismatches": mismatches},
            )
        )


def _validate_items(
    candidate: dict[str, Any],
    *,
    expected_items: list[dict[str, Any]],
    blocked: list[dict[str, Any]],
) -> tuple[int | None, int | None]:
    items = candidate.get("working_set_items")
    if not isinstance(items, list) or not items or len(items) > MAX_WORKING_SET_ITEMS:
        blocked.append(
            _blocked_reason(
                "working_set_items_invalid",
                "working_set_plan",
                "working_set_items",
                "working_set_items must be a bounded non-empty list",
            )
        )
        return None, None

    item_blocker_count = len(blocked)
    seen_cache_keys: set[str] = set()
    seen_attach_orders: set[int] = set()
    item_ids_by_attach_order: list[tuple[int, str]] = []
    planned_mmap = 0
    planned_resident = 0
    for index, item in enumerate(items):
        field = f"working_set_items[{index}]"
        if not isinstance(item, dict):
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    field,
                    "working set item must be an object",
                )
            )
            continue
        missing = sorted(ITEM_FIELDS - set(item))
        extra = sorted(set(item) - ITEM_FIELDS)
        if missing or extra:
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    field,
                    "working set item must match the 15.16 item field set",
                    details={"missing": missing, "extra": extra},
                )
            )
            continue
        item_kind = item.get("item_kind")
        source_index = item.get("source_index")
        if item_kind not in ALLOWED_ITEM_KINDS or source_index not in ALLOWED_SOURCE_INDEXES:
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    field,
                    "working set item kind and source index must be known",
                    details={"item_kind": item_kind, "source_index": source_index},
                )
            )
        prefix = {
            "base_model": "models/base/",
            "adapter": "adapters/",
            "expert": "experts/",
            "small_model": "small_models/",
        }.get(item_kind, "")
        _validate_external_runtime_ref(item.get("path_ref"), field=f"{field}.path_ref", expected_prefix=prefix, blocked=blocked)
        expected_byte_count = item.get("expected_byte_count")
        resident_byte_count = item.get("resident_byte_count")
        if not _is_bounded_int(expected_byte_count, upper=MAX_PLANNED_MMAP_BYTES):
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    f"{field}.expected_byte_count",
                    "expected byte count must be bounded",
                )
            )
        else:
            planned_mmap += expected_byte_count
        if not _is_bounded_int(resident_byte_count, upper=MAX_RESIDENT_MEMORY_BUDGET_BYTES):
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    f"{field}.resident_byte_count",
                    "resident byte count must be bounded",
                )
            )
        else:
            planned_resident += resident_byte_count
        if item.get("mmap_read_mode") not in ALLOWED_MMAP_READ_MODES:
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    f"{field}.mmap_read_mode",
                    "working-set item read mode must be a known mmap/read mode",
                )
            )
        attach_order = item.get("attach_order")
        if not _is_bounded_int(attach_order, upper=MAX_WORKING_SET_ITEMS):
            blocked.append(
                _blocked_reason(
                    "out_of_order_attach_plan",
                    "working_set_plan",
                    f"{field}.attach_order",
                    "attach_order must be a bounded integer",
                )
            )
        else:
            if attach_order in seen_attach_orders:
                blocked.append(
                    _blocked_reason(
                        "out_of_order_attach_plan",
                        "working_set_plan",
                        f"{field}.attach_order",
                        "attach_order values must be unique",
                    )
                )
            seen_attach_orders.add(attach_order)
            item_ids_by_attach_order.append((attach_order, item.get("item_id")))
        cache_key = item.get("cache_key")
        if not _is_non_empty_string(cache_key):
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    f"{field}.cache_key",
                    "working-set items require non-empty cache keys",
                )
            )
        elif cache_key in seen_cache_keys:
            blocked.append(
                _blocked_reason(
                    "duplicate_cache_key",
                    "working_set_plan",
                    f"{field}.cache_key",
                    "working-set cache keys must be unique",
                    details={"cache_key": cache_key},
                )
            )
        else:
            seen_cache_keys.add(cache_key)
        if not _is_sha256(item.get("compatibility_hash")):
            blocked.append(
                _blocked_reason(
                    "working_set_items_invalid",
                    "working_set_plan",
                    f"{field}.compatibility_hash",
                    "working-set items require sha256 compatibility hashes",
                )
            )

    expected_load_order = [item_id for _, item_id in sorted(item_ids_by_attach_order)]
    if candidate.get("load_order") != expected_load_order or expected_load_order != [item["item_id"] for item in expected_items]:
        blocked.append(
            _blocked_reason(
                "out_of_order_attach_plan",
                "working_set_plan",
                "load_order",
                "load_order must match item attach_order and keep base before adapters",
                details={"actual": candidate.get("load_order"), "expected": [item["item_id"] for item in expected_items]},
            )
        )
    if len(blocked) == item_blocker_count and items != expected_items:
        blocked.append(
            _blocked_reason(
                "working_set_items_mismatch",
                "working_set_plan",
                "working_set_items",
                "working-set items must exactly match the audited base model and selected adapters",
            )
        )
    return planned_mmap, planned_resident


def _validate_eviction_candidates(
    candidate: dict[str, Any],
    *,
    expected_candidates: list[dict[str, Any]],
    blocked: list[dict[str, Any]],
) -> None:
    candidates = candidate.get("eviction_candidates")
    if not isinstance(candidates, list) or len(candidates) > MAX_EVICTION_CANDIDATES:
        blocked.append(
            _blocked_reason(
                "eviction_candidates_invalid",
                "working_set_plan",
                "eviction_candidates",
                "eviction_candidates must be a bounded list",
            )
        )
        return
    for index, candidate_row in enumerate(candidates):
        if not isinstance(candidate_row, dict):
            blocked.append(
                _blocked_reason(
                    "eviction_candidates_invalid",
                    "working_set_plan",
                    f"eviction_candidates[{index}]",
                    "eviction candidate must be an object",
                )
            )
            return
        missing = sorted(EVICTION_FIELDS - set(candidate_row))
        extra = sorted(set(candidate_row) - EVICTION_FIELDS)
        if missing or extra:
            blocked.append(
                _blocked_reason(
                    "eviction_candidates_invalid",
                    "working_set_plan",
                    f"eviction_candidates[{index}]",
                    "eviction candidate must match the 15.16 field set",
                    details={"missing": missing, "extra": extra},
                )
            )
        if not _is_non_empty_string(candidate_row.get("cache_key")) or not _is_non_empty_string(candidate_row.get("reason")):
            blocked.append(
                _blocked_reason(
                    "eviction_candidates_invalid",
                    "working_set_plan",
                    f"eviction_candidates[{index}]",
                    "eviction candidates require cache_key and reason",
                )
            )
        if not _is_bounded_int(candidate_row.get("expected_free_bytes"), upper=MAX_PLANNED_MMAP_BYTES):
            blocked.append(
                _blocked_reason(
                    "eviction_candidates_invalid",
                    "working_set_plan",
                    f"eviction_candidates[{index}].expected_free_bytes",
                    "eviction candidates require bounded expected_free_bytes",
                )
            )
    if candidates != expected_candidates:
        blocked.append(
            _blocked_reason(
                "eviction_candidates_mismatch",
                "working_set_plan",
                "eviction_candidates",
                "eviction candidates must be copied from the runtime cache metadata",
            )
        )


def _validate_candidate_plan(
    value: Any,
    *,
    audit_plan: dict[str, Any] | None,
    audit_metadata: dict[str, Any] | None,
    runtime_metadata: dict[str, Any],
    expected_items: list[dict[str, Any]],
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "working_set_plan_invalid",
                "working_set_plan",
                "candidate_plan",
                "active working-set candidate plan must be an object",
            )
        )
        return None

    candidate = deepcopy(value)
    forbidden = _forbidden_field_paths(candidate)
    missing = sorted(PLAN_FIELDS - set(candidate))
    extra = sorted((set(candidate) - PLAN_FIELDS) - FORBIDDEN_INLINE_FIELDS)
    if missing or extra or forbidden:
        blocked.append(
            _blocked_reason(
                "working_set_plan_invalid",
                "working_set_plan",
                "candidate_plan",
                "candidate plan must match the 15.16 field set and exclude inline payloads",
                details={"missing": missing, "extra": extra, "forbidden": forbidden},
            )
        )
        if forbidden:
            blocked.append(
                _blocked_reason(
                    "raw_text_forbidden",
                    "working_set_plan",
                    "candidate_plan",
                    "working-set plans must not inline prompt text, generated response text, or payload bytes",
                )
            )
        return candidate

    if not _is_non_empty_string(candidate.get("working_set_plan_id")):
        blocked.append(
            _blocked_reason(
                "working_set_plan_invalid",
                "working_set_plan",
                "working_set_plan_id",
                "working_set_plan_id is required",
            )
        )
    if not isinstance(candidate.get("created_at"), str) or not CREATED_AT_RE.match(candidate["created_at"]):
        blocked.append(
            _blocked_reason(
                "working_set_plan_invalid",
                "working_set_plan",
                "created_at",
                "created_at must be a UTC timestamp",
            )
        )
    if candidate.get("runtime_state_root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "working_set_plan",
                "runtime_state_root",
                "working-set plan must use the fixed runtime state root",
            )
        )
    if candidate.get("blocked_reasons") != []:
        blocked.append(
            _blocked_reason(
                "working_set_plan_invalid",
                "working_set_plan",
                "blocked_reasons",
                "candidate plans must start with empty blocked_reasons",
            )
        )

    if audit_plan is not None and audit_metadata is not None:
        audit_hash = audit_plan.get("audit_snapshot_hash")
        field_comparisons = (
            ("audit_snapshot_hash", candidate.get("audit_snapshot_hash"), audit_hash, "audit_snapshot_hash_mismatch"),
            ("job_id", candidate.get("job_id"), audit_metadata.get("job_id"), "job_id_mismatch"),
            ("prompt_hash", candidate.get("prompt_hash"), audit_metadata.get("prompt_hash"), "prompt_hash_mismatch"),
            (
                "requested_domains",
                candidate.get("requested_domains"),
                audit_metadata.get("requested_domains"),
                "requested_domains_mismatch",
            ),
            ("router_decision", candidate.get("router_decision"), audit_metadata.get("router_decision"), "router_decision_mismatch"),
            ("adapter_ids", candidate.get("adapter_ids"), audit_metadata.get("adapter_ids"), "adapter_ids_mismatch"),
            ("backend", candidate.get("backend"), audit_metadata.get("backend"), "backend_mismatch"),
            ("base_model_id", candidate.get("base_model_id"), audit_metadata.get("base_model_id"), "base_model_ref_mismatch"),
            (
                "base_model_path_ref",
                candidate.get("base_model_path_ref"),
                audit_metadata.get("base_model_path_ref"),
                "base_model_ref_mismatch",
            ),
            ("cache_policy", candidate.get("cache_policy"), audit_metadata.get("cache_policy"), "cache_policy_mismatch"),
        )
        for field, actual, expected, code in field_comparisons:
            if actual != expected:
                blocked.append(
                    _blocked_reason(
                        code,
                        "working_set_plan",
                        field,
                        "working-set plan fields must bind exactly to the 15.15 audit snapshot",
                        details={"actual": actual, "expected": expected},
                    )
                )

    _validate_cache_and_mmap_policy(candidate, blocked)
    planned_mmap, planned_resident = _validate_items(candidate, expected_items=expected_items, blocked=blocked)

    expected_mmap = sum(item["expected_byte_count"] for item in expected_items)
    expected_resident = sum(item["resident_byte_count"] for item in expected_items)
    requested_mmap = candidate.get("planned_mmap_bytes")
    requested_resident = candidate.get("planned_resident_bytes")
    budget = candidate.get("resident_memory_budget_bytes")
    if not _is_bounded_int(requested_mmap, upper=MAX_PLANNED_MMAP_BYTES):
        blocked.append(
            _blocked_reason(
                "unbounded_mmap_bytes",
                "working_set_plan",
                "planned_mmap_bytes",
                "planned mmap bytes must be bounded",
            )
        )
    elif requested_mmap != expected_mmap or planned_mmap != expected_mmap:
        blocked.append(
            _blocked_reason(
                "planned_mmap_bytes_mismatch",
                "working_set_plan",
                "planned_mmap_bytes",
                "planned mmap bytes must equal the working-set item byte total",
                details={"actual": requested_mmap, "expected": expected_mmap},
            )
        )
    if not _is_bounded_int(requested_resident, upper=MAX_RESIDENT_MEMORY_BUDGET_BYTES):
        blocked.append(
            _blocked_reason(
                "resident_memory_budget_overflow",
                "working_set_plan",
                "planned_resident_bytes",
                "planned resident bytes must be bounded",
            )
        )
    elif requested_resident != expected_resident or planned_resident != expected_resident:
        blocked.append(
            _blocked_reason(
                "planned_resident_bytes_mismatch",
                "working_set_plan",
                "planned_resident_bytes",
                "planned resident bytes must equal the working-set resident byte total",
                details={"actual": requested_resident, "expected": expected_resident},
            )
        )
    if not _is_bounded_int(budget, upper=MAX_RESIDENT_MEMORY_BUDGET_BYTES) or budget <= 0:
        blocked.append(
            _blocked_reason(
                "resident_memory_budget_overflow",
                "working_set_plan",
                "resident_memory_budget_bytes",
                "resident memory budget must be bounded and positive",
            )
        )
    elif isinstance(requested_resident, int) and requested_resident > budget:
        blocked.append(
            _blocked_reason(
                "resident_memory_budget_overflow",
                "working_set_plan",
                "resident_memory_budget_bytes",
                "planned resident bytes must fit the resident memory budget",
                details={"planned_resident_bytes": requested_resident, "budget": budget},
            )
        )

    _validate_eviction_candidates(
        candidate,
        expected_candidates=_expected_eviction_candidates(runtime_metadata),
        blocked=blocked,
    )
    return candidate


def plan_runtime_active_working_set(
    audit_plan: dict[str, Any],
    runtime_metadata: dict[str, Any],
    candidate_plan: dict[str, Any],
) -> dict[str, Any]:
    """Validate one future active working-set plan without opening payloads."""

    blocked: list[dict[str, Any]] = []
    audit, audit_metadata = _validate_audit_plan(deepcopy(audit_plan), blocked)
    runtime_metadata_copy = deepcopy(runtime_metadata)
    indexes = _validate_runtime_metadata(runtime_metadata_copy, blocked)
    expected_items = _expected_items(audit_metadata, indexes, blocked)
    candidate = _validate_candidate_plan(
        deepcopy(candidate_plan),
        audit_plan=audit,
        audit_metadata=audit_metadata,
        runtime_metadata=runtime_metadata_copy,
        expected_items=expected_items,
        blocked=blocked,
    )

    metadata: dict[str, Any] | None = None
    working_set_hash: str | None = None
    if not blocked and candidate is not None:
        metadata = deepcopy(candidate)
        working_set_hash = _canonical_hash(metadata)

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": candidate.get("job_id") if isinstance(candidate, dict) else None,
        "prompt_hash": candidate.get("prompt_hash") if isinstance(candidate, dict) else None,
        "backend": candidate.get("backend") if isinstance(candidate, dict) else None,
        "audit_snapshot_hash": candidate.get("audit_snapshot_hash") if isinstance(candidate, dict) else None,
        "planned_mmap_bytes": candidate.get("planned_mmap_bytes") if isinstance(candidate, dict) else None,
        "planned_resident_bytes": candidate.get("planned_resident_bytes") if isinstance(candidate, dict) else None,
        "resident_memory_budget_bytes": (
            candidate.get("resident_memory_budget_bytes") if isinstance(candidate, dict) else None
        ),
        "working_set_metadata": metadata,
        "working_set_plan_hash": working_set_hash,
        "would_accept_working_set_plan": not blocked,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_active_working_set(
    audit_plan: dict[str, Any],
    runtime_metadata: dict[str, Any],
    candidate_plan: dict[str, Any],
) -> dict[str, Any]:
    """Return the active working-set plan or raise when metadata is blocked."""

    working_set_plan = plan_runtime_active_working_set(audit_plan, runtime_metadata, candidate_plan)
    if not working_set_plan["would_accept_working_set_plan"]:
        raise RuntimeActiveWorkingSetPlanError(working_set_plan)
    return working_set_plan
