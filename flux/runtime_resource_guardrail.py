#!/usr/bin/env python3
"""Admission guardrails for local runtime job resource snapshots."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"

RESOURCE_FIELDS = (
    "disk_free_bytes",
    "rss_bytes",
    "swap_used_bytes",
    "mapped_bytes",
    "adapter_cache_bytes",
    "adapter_cache_items",
)
BUDGET_FIELDS = (
    "min_disk_free_bytes",
    "max_rss_bytes",
    "max_swap_used_bytes",
    "max_mapped_bytes",
    "max_adapter_cache_bytes",
    "max_adapter_cache_items",
)


class ResourceGuardrailError(ValueError):
    """Raised when a runtime job cannot be admitted under resource budgets."""


def _non_negative_int(mapping: dict[str, Any], field: str, label: str) -> int:
    value = mapping.get(field)
    if not isinstance(value, int) or value < 0:
        raise ResourceGuardrailError(f"{label}.{field} must be a non-negative integer")
    return value


def normalize_resource_snapshot(snapshot: dict[str, Any]) -> dict[str, int]:
    if not isinstance(snapshot, dict):
        raise ResourceGuardrailError("resource_snapshot must be an object")
    return {
        field: _non_negative_int(snapshot, field, "resource_snapshot")
        for field in RESOURCE_FIELDS
    }


def normalize_budget(budget: dict[str, Any]) -> dict[str, int]:
    if not isinstance(budget, dict):
        raise ResourceGuardrailError("resource budget must be an object")
    return {
        field: _non_negative_int(budget, field, "resource_budget")
        for field in BUDGET_FIELDS
    }


def _below_min(field: str, actual: int, limit: int) -> dict[str, Any]:
    return {
        "field": field,
        "actual": actual,
        "limit": limit,
        "operator": ">=",
        "message": f"{field} is below admission minimum",
    }


def _above_max(field: str, actual: int, limit: int) -> dict[str, Any]:
    return {
        "field": field,
        "actual": actual,
        "limit": limit,
        "operator": "<=",
        "message": f"{field} exceeds admission maximum",
    }


def evaluate_resource_guardrails(
    snapshot: dict[str, Any],
    budget: dict[str, Any],
) -> dict[str, Any]:
    resources = normalize_resource_snapshot(snapshot)
    limits = normalize_budget(budget)
    violations: list[dict[str, Any]] = []

    if resources["disk_free_bytes"] < limits["min_disk_free_bytes"]:
        violations.append(
            _below_min(
                "disk_free_bytes",
                resources["disk_free_bytes"],
                limits["min_disk_free_bytes"],
            )
        )
    for resource_field, limit_field in (
        ("rss_bytes", "max_rss_bytes"),
        ("swap_used_bytes", "max_swap_used_bytes"),
        ("mapped_bytes", "max_mapped_bytes"),
        ("adapter_cache_bytes", "max_adapter_cache_bytes"),
        ("adapter_cache_items", "max_adapter_cache_items"),
    ):
        if resources[resource_field] > limits[limit_field]:
            violations.append(
                _above_max(resource_field, resources[resource_field], limits[limit_field])
            )

    return {
        "admitted": not violations,
        "resource_snapshot": resources,
        "violations": violations,
    }


def evaluate_job_admission(
    job_snapshot: dict[str, Any],
    budget: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(job_snapshot, dict):
        raise ResourceGuardrailError("job_snapshot must be an object")
    if job_snapshot.get("status") != "queued":
        raise ResourceGuardrailError("resource admission only accepts queued jobs")

    cache_policy = job_snapshot.get("cache_policy")
    if not isinstance(cache_policy, dict):
        raise ResourceGuardrailError("job_snapshot.cache_policy must be an object")
    if cache_policy.get("mmap") is not True:
        raise ResourceGuardrailError("job admission requires mmap cache policy")

    adapter_ids = job_snapshot.get("adapter_ids")
    if not isinstance(adapter_ids, list) or not adapter_ids:
        raise ResourceGuardrailError("job_snapshot.adapter_ids must be a non-empty list")

    decision = evaluate_resource_guardrails(job_snapshot.get("resource_snapshot"), budget)
    limits = normalize_budget(budget)
    violations = deepcopy(decision["violations"])

    max_active_adapter_bytes = cache_policy.get("max_active_adapter_bytes")
    if not isinstance(max_active_adapter_bytes, int) or max_active_adapter_bytes < 0:
        raise ResourceGuardrailError(
            "job_snapshot.cache_policy.max_active_adapter_bytes must be a non-negative integer"
        )
    if max_active_adapter_bytes > limits["max_adapter_cache_bytes"]:
        violations.append(
            _above_max(
                "cache_policy.max_active_adapter_bytes",
                max_active_adapter_bytes,
                limits["max_adapter_cache_bytes"],
            )
        )

    if len(adapter_ids) > limits["max_adapter_cache_items"]:
        violations.append(
            _above_max("adapter_ids", len(adapter_ids), limits["max_adapter_cache_items"])
        )

    return {
        "job_id": job_snapshot.get("job_id"),
        "runtime_state_root": RUNTIME_ROOT,
        "admitted": not violations,
        "resource_snapshot": decision["resource_snapshot"],
        "violations": violations,
    }


def require_job_admission(
    job_snapshot: dict[str, Any],
    budget: dict[str, Any],
) -> dict[str, Any]:
    decision = evaluate_job_admission(job_snapshot, budget)
    if not decision["admitted"]:
        fields = ", ".join(violation["field"] for violation in decision["violations"])
        raise ResourceGuardrailError(f"runtime job rejected by resource guardrail: {fields}")
    return decision
