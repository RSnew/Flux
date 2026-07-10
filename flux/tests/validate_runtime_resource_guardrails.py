#!/usr/bin/env python3
"""Validate Phase 15.4 runtime resource admission guardrails."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "flux" / "runtime_resource_guardrail.py"
DOC = ROOT / "docs" / "runtime-resource-guardrails.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "resource_guardrails.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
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
SCOPE_FALSE_FIELDS = (
    "gui",
    "os_shell",
    "daemon_supervisor",
    "app_runtime",
    "training",
    "downloads",
    "generation",
    "external_state_mutation",
)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def load_guardrail_module() -> Any:
    spec = importlib.util.spec_from_file_location("runtime_resource_guardrail_under_test", MODULE)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load runtime resource guardrail module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(RUNTIME_FIXTURE_ROOT.rglob("*")):
        if path.is_file():
            hashes[str(path.relative_to(RUNTIME_FIXTURE_ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "15.4 Runtime Resource Guardrail Integration",
        "single-user local",
        RUNTIME_ROOT,
        "`disk_free_bytes`",
        "`rss_bytes`",
        "`swap_used_bytes`",
        "`mapped_bytes`",
        "`adapter_cache_bytes`",
        "`adapter_cache_items`",
        "mmap budget check",
        "ResourceGuardrailError",
        "no GUI",
        "daemon supervisor",
        "app runtime",
        "external state mutation",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.4 resource guardrail doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.4 Resource Guardrails" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.4 resource guardrails")


def validate_fixture(fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.4 fixture schema_version mismatch")
    if fixture.get("task_id") != "15.4 Runtime Resource Guardrail Integration":
        raise AssertionError("15.4 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.4 fixture runtime root mismatch")
    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.4 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.4 scope must keep {field}=false")

    budget = fixture.get("budget")
    if not isinstance(budget, dict):
        raise AssertionError("15.4 fixture budget must be an object")
    for field in BUDGET_FIELDS:
        if not isinstance(budget.get(field), int) or budget[field] < 0:
            raise AssertionError(f"15.4 budget field must be non-negative integer: {field}")

    if tuple(fixture.get("resource_fields", [])) != RESOURCE_FIELDS:
        raise AssertionError("15.4 resource field order mismatch")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 6:
        raise AssertionError("15.4 fixture needs accepted and rejected cases")

    seen_case_ids = set()
    for case in cases:
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            raise AssertionError("15.4 case_id must be a non-empty string")
        if case_id in seen_case_ids:
            raise AssertionError(f"duplicate 15.4 case id: {case_id}")
        seen_case_ids.add(case_id)
        if not isinstance(case.get("expected_admitted"), bool):
            raise AssertionError(f"{case_id} expected_admitted must be boolean")
        expected_fields = case.get("expected_violation_fields")
        if not isinstance(expected_fields, list):
            raise AssertionError(f"{case_id} expected_violation_fields must be a list")
        job = case.get("job_snapshot")
        if not isinstance(job, dict):
            raise AssertionError(f"{case_id} job_snapshot must be an object")
        if job.get("status") != "queued":
            raise AssertionError(f"{case_id} must describe a queued admission job")
        if not isinstance(job.get("adapter_ids"), list) or not job["adapter_ids"]:
            raise AssertionError(f"{case_id} adapter_ids must be non-empty")
        snapshot = job.get("resource_snapshot")
        if not isinstance(snapshot, dict):
            raise AssertionError(f"{case_id} resource_snapshot must be an object")
        for field in RESOURCE_FIELDS:
            if not isinstance(snapshot.get(field), int) or snapshot[field] < 0:
                raise AssertionError(f"{case_id} resource field must be non-negative integer: {field}")


def validate_module_contract(module: Any, fixture: dict[str, Any]) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_resource_guardrail.RUNTIME_ROOT mismatch")
    if tuple(module.RESOURCE_FIELDS) != RESOURCE_FIELDS:
        raise AssertionError("runtime_resource_guardrail.RESOURCE_FIELDS mismatch")
    if tuple(module.BUDGET_FIELDS) != BUDGET_FIELDS:
        raise AssertionError("runtime_resource_guardrail.BUDGET_FIELDS mismatch")

    budget = fixture["budget"]
    admitted_count = 0
    rejected_count = 0
    for case in fixture["cases"]:
        job = case["job_snapshot"]
        before = deepcopy(job)
        decision = module.evaluate_job_admission(job, budget)
        if job != before:
            raise AssertionError(f"{case['case_id']} admission mutated job snapshot")
        if decision["runtime_state_root"] != RUNTIME_ROOT:
            raise AssertionError(f"{case['case_id']} runtime root mismatch")
        if decision["admitted"] is not case["expected_admitted"]:
            raise AssertionError(f"{case['case_id']} admitted mismatch: {decision}")
        fields = [violation["field"] for violation in decision["violations"]]
        if fields != case["expected_violation_fields"]:
            raise AssertionError(f"{case['case_id']} violation fields mismatch: {fields}")
        if decision["admitted"]:
            admitted_count += 1
            module.require_job_admission(job, budget)
        else:
            rejected_count += 1
            try:
                module.require_job_admission(job, budget)
            except module.ResourceGuardrailError:
                pass
            else:
                raise AssertionError(f"{case['case_id']} require_job_admission did not reject")

    if admitted_count != 1 or rejected_count < 5:
        raise AssertionError("15.4 fixture must include one admitted case and multiple rejected cases")

    accepted = deepcopy(fixture["cases"][0]["job_snapshot"])
    accepted["status"] = "running"
    try:
        module.evaluate_job_admission(accepted, budget)
    except module.ResourceGuardrailError:
        pass
    else:
        raise AssertionError("non-queued job must fail admission contract")

    accepted = deepcopy(fixture["cases"][0]["job_snapshot"])
    accepted["cache_policy"]["mmap"] = False
    try:
        module.evaluate_job_admission(accepted, budget)
    except module.ResourceGuardrailError:
        pass
    else:
        raise AssertionError("non-mmap job must fail admission contract")

    accepted = deepcopy(fixture["cases"][0]["job_snapshot"])
    accepted["cache_policy"]["max_active_adapter_bytes"] = budget["max_adapter_cache_bytes"] + 1
    decision = module.evaluate_job_admission(accepted, budget)
    fields = [violation["field"] for violation in decision["violations"]]
    if fields != ["cache_policy.max_active_adapter_bytes"]:
        raise AssertionError(f"cache policy bytes must reject deterministically: {fields}")

    accepted = deepcopy(fixture["cases"][0]["job_snapshot"])
    accepted["adapter_ids"] = ["a", "b", "c"]
    decision = module.evaluate_job_admission(accepted, budget)
    fields = [violation["field"] for violation in decision["violations"]]
    if fields != ["adapter_ids"]:
        raise AssertionError(f"adapter id count must reject deterministically: {fields}")


def validate_gate_registration() -> None:
    required = "validate_runtime_resource_guardrails.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.4 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.4 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    fixture = load_json(FIXTURE)
    module = load_guardrail_module()
    validate_doc()
    validate_fixture(fixture)
    validate_module_contract(module, fixture)
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.4 validator mutated runtime-server fixtures")
    print("runtime resource guardrail validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime resource guardrail validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
