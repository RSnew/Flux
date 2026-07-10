#!/usr/bin/env python3
"""Validate Phase 15.5 runtime-state bootstrap preflight."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "flux" / "runtime_state_preflight.py"
DOC = ROOT / "docs" / "runtime-state-bootstrap-preflight.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
VALID_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "runtime_state_bootstrap_preflight.valid.fixture.json"
INVALID_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "runtime_state_bootstrap_preflight.invalid.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
STATE_ROOT = RUNTIME_FIXTURE_ROOT / "state"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.5 Runtime State Bootstrap Preflight Contract"

MODEL_PAYLOAD_SUFFIXES = {".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".mlx", ".adpt"}
SCOPE_FALSE_FIELDS = (
    "gui",
    "os_shell",
    "daemon_supervisor",
    "app_runtime",
    "training",
    "downloads",
    "generation",
    "directory_creation",
    "external_state_mutation",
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
        for line in handle:
            rows.append(json.loads(line))
    if not rows:
        raise AssertionError(f"{path} must contain at least one JSONL row")
    return rows


def load_preflight_module() -> Any:
    spec = importlib.util.spec_from_file_location("runtime_state_preflight_under_test", MODULE)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load runtime_state_preflight module")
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
        TASK_ID,
        "single-user local",
        RUNTIME_ROOT,
        "`status.json`",
        "`ledger/jobs.jsonl`",
        "`adapters/index.json`",
        "`backends/index.json`",
        "`artifacts/<job_id>/`",
        "append-only ledger",
        "external-only",
        "structured failures",
        "never creates directories",
        "does not define a GUI",
        "daemon supervisor",
        "app runtime",
        "external state mutation",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.5 preflight doc missing terms: {missing}")
    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.5 Runtime State Bootstrap Preflight" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.5 preflight contract")


def validate_valid_fixture(module: Any) -> dict[str, Any]:
    fixture = load_json(VALID_FIXTURE)
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.5 valid fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.5 valid fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.5 valid fixture runtime root mismatch")
    if fixture.get("required_state_paths") != module.REQUIRED_STATE_PATHS:
        raise AssertionError("15.5 valid fixture required state paths mismatch")
    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.5 valid fixture scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.5 valid fixture scope must keep {field}=false")

    fixture_root = ROOT / fixture["fixture_state_root"]
    if fixture_root != STATE_ROOT:
        raise AssertionError("15.5 valid fixture must use the tiny runtime-server state fixture")
    result = module.preflight_runtime_state_root(fixture_root)
    expected = fixture.get("expected", {})
    if result["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError("15.5 preflight result root mismatch")
    if result["required_state_paths"] != module.REQUIRED_STATE_PATHS:
        raise AssertionError("15.5 preflight required paths mismatch")
    if result["ready_for_job_admission"] is not expected.get("ready_for_job_admission"):
        raise AssertionError(f"15.5 valid preflight readiness mismatch: {result}")
    codes = [failure["code"] for failure in result["failures"]]
    if codes != expected.get("failure_codes"):
        raise AssertionError(f"15.5 valid preflight failure code mismatch: {codes}")
    module.require_runtime_state_preflight(fixture_root)
    return fixture


def base_documents() -> dict[str, Any]:
    return {
        "status": load_json(STATE_ROOT / "status.json"),
        "ledger_rows": load_jsonl(STATE_ROOT / "ledger" / "jobs.jsonl"),
        "adapters": load_json(STATE_ROOT / "adapters" / "index.json"),
        "backends": load_json(STATE_ROOT / "backends" / "index.json"),
    }


def apply_mutation(documents: dict[str, Any], mutation: dict[str, Any]) -> None:
    document_name = mutation["document"]
    target = documents[document_name]
    if document_name == "ledger_rows":
        target = target[mutation["index"]]
    path = mutation["path"]
    for key in path[:-1]:
        target = target[key]
    final_key = path[-1]
    if mutation.get("delete") is True:
        del target[final_key]
    else:
        target[final_key] = mutation["value"]


def validate_invalid_fixture(module: Any) -> None:
    fixture = load_json(INVALID_FIXTURE)
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.5 invalid fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.5 invalid fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.5 invalid fixture runtime root mismatch")
    if ROOT / fixture["base_fixture_state_root"] != STATE_ROOT:
        raise AssertionError("15.5 invalid fixture must derive from the tiny runtime-server state fixture")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 5:
        raise AssertionError("15.5 invalid fixture must contain multiple structured failure cases")

    seen = set()
    for case in cases:
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise AssertionError(f"invalid 15.5 case id: {case_id}")
        seen.add(case_id)
        documents = copy.deepcopy(base_documents())
        for document_name in case.get("remove_documents", []):
            documents[document_name] = None
        for mutation in case.get("mutations", []):
            apply_mutation(documents, mutation)
        result = module.preflight_runtime_state_documents(documents, checked_state_root_path=str(STATE_ROOT))
        if result["ready_for_job_admission"] is not case.get("expected_ready_for_job_admission"):
            raise AssertionError(f"{case_id} readiness mismatch: {result}")
        codes = [failure["code"] for failure in result["failures"]]
        expected_codes = case.get("expected_failure_codes")
        if codes != expected_codes:
            raise AssertionError(f"{case_id} failure codes mismatch: {codes}")
        try:
            if result["ready_for_job_admission"]:
                module.require_runtime_state_preflight(STATE_ROOT)
            else:
                raise module.RuntimeStatePreflightError(result["failures"])
        except module.RuntimeStatePreflightError:
            pass
        else:
            raise AssertionError(f"{case_id} did not expose structured preflight failure")


def validate_no_runtime_payload_fixtures() -> None:
    blocked = []
    for path in sorted(RUNTIME_FIXTURE_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in MODEL_PAYLOAD_SUFFIXES:
            blocked.append(str(path.relative_to(ROOT)))
        if path.stat().st_size > 256 * 1024:
            blocked.append(f"{path.relative_to(ROOT)} exceeds tiny fixture limit")
    if blocked:
        raise AssertionError(f"15.5 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_state_preflight.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.5 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.5 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_preflight_module()
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_state_preflight.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_state_preflight.TASK_ID mismatch")
    validate_doc()
    validate_valid_fixture(module)
    validate_invalid_fixture(module)
    validate_no_runtime_payload_fixtures()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.5 validator mutated runtime-server fixtures")
    print("runtime state bootstrap preflight validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime state bootstrap preflight validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
