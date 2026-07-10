#!/usr/bin/env python3
"""Validate the Phase 15.3 runtime job queue state machine."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "flux" / "runtime_job_state.py"
DOC = ROOT / "docs" / "runtime-job-queue-state-machine.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_queue_state_machine.fixture.json"
LEDGER_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_ledger.fixture.jsonl"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"

EXPECTED_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
EXPECTED_TERMINAL = ("succeeded", "failed", "cancelled")
EXPECTED_TRANSITIONS = {
    "queued": ("running", "failed", "cancelled"),
    "running": ("succeeded", "failed", "cancelled"),
    "succeeded": (),
    "failed": (),
    "cancelled": (),
}
SCOPE_FALSE_FIELDS = (
    "gui",
    "os_shell",
    "daemon_supervisor",
    "app_runtime",
    "training",
    "downloads",
    "generation",
)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                raise AssertionError(f"blank JSONL row in {path}:{line_number}")
            value = json.loads(stripped)
            if not isinstance(value, dict):
                raise AssertionError(f"JSONL row must be an object in {path}:{line_number}")
            rows.append(value)
    return rows


def load_state_module() -> Any:
    spec = importlib.util.spec_from_file_location("runtime_job_state_under_test", MODULE)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load runtime job state module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(RUNTIME_FIXTURE_ROOT.rglob("*")):
        if path.is_file():
            hashes[str(path.relative_to(RUNTIME_FIXTURE_ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def fixture_transition_map(fixture: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    transitions = {status: [] for status in EXPECTED_STATUSES}
    for item in fixture.get("allowed_transitions", []):
        current = item.get("from")
        next_status = item.get("to")
        if current not in transitions:
            raise AssertionError(f"fixture transition has unknown from state: {current}")
        if next_status not in EXPECTED_STATUSES:
            raise AssertionError(f"fixture transition has unknown to state: {next_status}")
        transitions[current].append(next_status)
    return {status: tuple(values) for status, values in transitions.items()}


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "15.3 Local Runtime Queue State Machine",
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "`queued`",
        "`running`",
        "`succeeded`",
        "`failed`",
        "`cancelled`",
        "`queued` | `running`",
        "`running` | `succeeded`",
        "append-only job ledger",
        "JobStateTransitionError",
        "no GUI",
        "daemon supervisor",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.3 state-machine doc missing terms: {missing}")


def validate_fixture(fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.3 fixture schema_version mismatch")
    if fixture.get("task_id") != "15.3 Local Runtime Queue State Machine":
        raise AssertionError("15.3 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.3 fixture runtime root mismatch")
    if tuple(fixture.get("states", [])) != EXPECTED_STATUSES:
        raise AssertionError("15.3 fixture state order mismatch")
    if fixture.get("initial_state") != "queued":
        raise AssertionError("15.3 fixture initial state must be queued")
    if tuple(fixture.get("terminal_states", [])) != EXPECTED_TERMINAL:
        raise AssertionError("15.3 terminal states mismatch")
    if fixture_transition_map(fixture) != EXPECTED_TRANSITIONS:
        raise AssertionError("15.3 allowed transition map mismatch")
    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.3 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.3 scope must keep {field}=false")
    append_contract = fixture.get("ledger_append_contract", {})
    if append_contract.get("status_update") != "append_new_snapshot":
        raise AssertionError("15.3 ledger updates must append snapshots")
    if append_contract.get("monotonic_field") != "ledger_seq":
        raise AssertionError("15.3 ledger monotonic field must be ledger_seq")


def validate_module_contract(module: Any, fixture: dict[str, Any]) -> None:
    if tuple(module.STATUSES) != EXPECTED_STATUSES:
        raise AssertionError("runtime_job_state.STATUSES mismatch")
    if tuple(sorted(module.TERMINAL_STATUSES)) != tuple(sorted(EXPECTED_TERMINAL)):
        raise AssertionError("runtime_job_state.TERMINAL_STATUSES mismatch")
    for status, expected_next in EXPECTED_TRANSITIONS.items():
        if module.allowed_next(status) != expected_next:
            raise AssertionError(f"allowed_next mismatch for {status}")
        if module.is_terminal(status) != (status in EXPECTED_TERMINAL):
            raise AssertionError(f"is_terminal mismatch for {status}")
    for current, next_values in EXPECTED_TRANSITIONS.items():
        for next_status in next_values:
            if not module.can_transition(current, next_status):
                raise AssertionError(f"can_transition rejected allowed {current} -> {next_status}")
            module.require_transition(current, next_status)
    for item in fixture.get("rejected_transitions", []):
        current = item.get("from")
        next_status = item.get("to")
        if module.can_transition(current, next_status):
            raise AssertionError(f"can_transition accepted illegal {current} -> {next_status}")
        try:
            module.require_transition(current, next_status)
        except module.JobStateTransitionError:
            pass
        else:
            raise AssertionError(f"illegal transition did not raise: {current} -> {next_status}")
    for status in EXPECTED_STATUSES:
        try:
            module.require_transition(status, status)
        except module.JobStateTransitionError:
            pass
        else:
            raise AssertionError(f"self-transition must fail for {status}")


def validate_deterministic_paths(module: Any, fixture: dict[str, Any]) -> None:
    rows = load_jsonl(LEDGER_FIXTURE)
    base_snapshot = rows[0]
    if base_snapshot.get("status") != "queued":
        raise AssertionError("15.3 base ledger fixture must begin queued")

    seen_names = set()
    for path in fixture.get("deterministic_paths", []):
        name = path.get("name")
        statuses = path.get("statuses")
        if not isinstance(name, str) or not isinstance(statuses, list):
            raise AssertionError("15.3 deterministic path entries need name and statuses")
        if name in seen_names:
            raise AssertionError(f"duplicate deterministic path name: {name}")
        seen_names.add(name)
        module.validate_status_history(statuses)
        snapshot = dict(base_snapshot)
        original = dict(snapshot)
        for next_status in statuses[1:]:
            previous_seq = snapshot["ledger_seq"]
            snapshot = module.transition_snapshot(snapshot, next_status)
            if snapshot["ledger_seq"] != previous_seq + 1:
                raise AssertionError(f"{name} did not increment ledger_seq")
        if snapshot["status"] != statuses[-1]:
            raise AssertionError(f"{name} final status mismatch")
        if original["status"] != "queued" or original["ledger_seq"] != base_snapshot["ledger_seq"]:
            raise AssertionError("transition_snapshot mutated the source snapshot")

    invalid_histories = (
        ["queued", "succeeded"],
        ["queued", "running", "queued"],
        ["queued", "cancelled", "running"],
    )
    for statuses in invalid_histories:
        try:
            module.validate_status_history(statuses)
        except module.JobStateTransitionError:
            pass
        else:
            raise AssertionError(f"invalid history did not raise: {statuses}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_state_machine.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.3 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.3 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    fixture = load_json(FIXTURE)
    module = load_state_module()
    validate_doc()
    validate_fixture(fixture)
    validate_module_contract(module, fixture)
    validate_deterministic_paths(module, fixture)
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.3 validator mutated runtime-server fixtures")
    print("runtime job state machine validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job state machine validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
