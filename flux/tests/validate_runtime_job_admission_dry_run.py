#!/usr/bin/env python3
"""Validate Phase 15.6 runtime job admission dry-run."""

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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODULE = ROOT / "flux" / "runtime_job_admission.py"
DOC = ROOT / "docs" / "runtime-job-admission-dry-run.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_admission_dry_run.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
STATE_ROOT = RUNTIME_FIXTURE_ROOT / "state"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.6 Runtime Job Admission Dry-Run Contract"
RECORD_TYPE = "runtime_job_admission_dry_run"

MODEL_PAYLOAD_SUFFIXES = {".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".mlx", ".adpt"}
SCOPE_FALSE_FIELDS = (
    "gui",
    "os_shell",
    "daemon_supervisor",
    "app_runtime",
    "training",
    "downloads",
    "generation",
    "ledger_append",
    "artifact_directory_creation",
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


def load_admission_module() -> Any:
    spec = importlib.util.spec_from_file_location("runtime_job_admission_under_test", MODULE)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load runtime job admission module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(RUNTIME_FIXTURE_ROOT.rglob("*")):
        if path.is_file():
            hashes[str(path.relative_to(RUNTIME_FIXTURE_ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def canonical_snapshot_hash(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def base_documents() -> dict[str, Any]:
    return {
        "status": load_json(STATE_ROOT / "status.json"),
        "ledger_rows": load_jsonl(STATE_ROOT / "ledger" / "jobs.jsonl"),
        "adapters": load_json(STATE_ROOT / "adapters" / "index.json"),
        "backends": load_json(STATE_ROOT / "backends" / "index.json"),
    }


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local",
        RUNTIME_ROOT,
        "15.5 bootstrap preflight",
        "15.4 resource guardrail",
        "`runtime_job_admission_dry_run`",
        "`would_admit`",
        "`blocked_reasons`",
        "zero ledger appends",
        "zero artifact directories",
        "zero external state mutations",
        "no GUI",
        "daemon supervisor",
        "app runtime",
        "never appends the job ledger",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.6 admission dry-run doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.6 Runtime Job Admission Dry-Run" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.6 admission dry-run")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.5 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.6 after 15.5 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.6 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.6 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.6 fixture runtime root mismatch")
    if ROOT / fixture.get("fixture_state_root", "") != STATE_ROOT:
        raise AssertionError("15.6 fixture must use the tiny runtime-server state fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.6 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.6 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.6 scope must keep {field}=false")

    budget = fixture.get("budget")
    if not isinstance(budget, dict):
        raise AssertionError("15.6 fixture budget must be an object")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 5:
        raise AssertionError("15.6 fixture needs admitted and rejected cases")
    seen = set()
    admitted = 0
    rejected = 0
    for case in cases:
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise AssertionError(f"invalid or duplicate 15.6 case id: {case_id}")
        seen.add(case_id)
        if not isinstance(case.get("expected_would_admit"), bool):
            raise AssertionError(f"{case_id} expected_would_admit must be boolean")
        if not isinstance(case.get("expected_blocked_codes"), list):
            raise AssertionError(f"{case_id} expected_blocked_codes must be a list")
        if not isinstance(case.get("job_snapshot"), dict):
            raise AssertionError(f"{case_id} job_snapshot must be an object")
        if case["expected_would_admit"]:
            admitted += 1
        else:
            rejected += 1
    if admitted != 1 or rejected < 4:
        raise AssertionError("15.6 fixture must include one admitted case and multiple rejected cases")


def documents_for_case(case: dict[str, Any]) -> dict[str, Any]:
    documents = base_documents()
    for document_name in case.get("remove_documents", []):
        documents[document_name] = None
    return documents


def validate_case(module: Any, fixture: dict[str, Any], case: dict[str, Any]) -> None:
    job = copy.deepcopy(case["job_snapshot"])
    budget = copy.deepcopy(fixture["budget"])
    documents = documents_for_case(case)
    before_job = copy.deepcopy(job)
    before_budget = copy.deepcopy(budget)
    before_documents = copy.deepcopy(documents)

    decision = module.dry_run_runtime_job_admission(
        job,
        budget,
        documents,
        checked_state_root_path=str(STATE_ROOT),
    )
    if job != before_job:
        raise AssertionError(f"{case['case_id']} mutated job snapshot")
    if budget != before_budget:
        raise AssertionError(f"{case['case_id']} mutated budget")
    if documents != before_documents:
        raise AssertionError(f"{case['case_id']} mutated runtime state documents")

    if decision["schema_version"] != 1 or decision["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} decision marker mismatch")
    if decision["task_id"] != TASK_ID:
        raise AssertionError(f"{case['case_id']} task id mismatch")
    if decision["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} runtime root mismatch")
    if decision["read_only"] is not True or decision["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} must be read-only dry-run")
    if decision["side_effects"] != fixture["expected_side_effects"]:
        raise AssertionError(f"{case['case_id']} side effects mismatch")
    if decision["would_admit"] is not case["expected_would_admit"]:
        raise AssertionError(f"{case['case_id']} would_admit mismatch: {decision}")

    codes = [reason["code"] for reason in decision["blocked_reasons"]]
    if codes != case["expected_blocked_codes"]:
        raise AssertionError(f"{case['case_id']} blocked code mismatch: {codes}")

    if decision["would_admit"]:
        if decision["job_snapshot_hash"] != canonical_snapshot_hash(job):
            raise AssertionError(f"{case['case_id']} admitted job snapshot hash mismatch")
        if not decision["job_snapshot_hash"].startswith("sha256:") or len(decision["job_snapshot_hash"]) != 71:
            raise AssertionError(f"{case['case_id']} admitted job snapshot hash format mismatch")
        if decision["status_on_admit"] != "queued":
            raise AssertionError(f"{case['case_id']} admitted status mismatch")
        if decision["preflight"]["ready_for_job_admission"] is not True:
            raise AssertionError(f"{case['case_id']} admitted preflight must pass")
        if decision["resource_guardrail"]["admitted"] is not True:
            raise AssertionError(f"{case['case_id']} admitted guardrail must pass")
        module.require_runtime_job_admission_dry_run(
            job,
            budget,
            documents,
            checked_state_root_path=str(STATE_ROOT),
        )
    else:
        if decision["job_snapshot_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected decision must not expose job_snapshot_hash")
        try:
            module.require_runtime_job_admission_dry_run(
                job,
                budget,
                documents,
                checked_state_root_path=str(STATE_ROOT),
            )
        except module.RuntimeJobAdmissionError as exc:
            if exc.decision["blocked_reasons"] != decision["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception decision mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")

    if case["case_id"] == "reject_low_disk":
        fields = [reason["field"] for reason in decision["blocked_reasons"]]
        if fields != ["disk_free_bytes"]:
            raise AssertionError(f"low disk case must reject disk_free_bytes: {fields}")
    if case["case_id"] == "reject_failed_bootstrap_preflight":
        details = decision["blocked_reasons"][0]["details"]
        if "missing_state_document" not in details["failure_codes"]:
            raise AssertionError(f"preflight case failure codes mismatch: {details}")
        if details["failure_count"] < 1:
            raise AssertionError(f"preflight case must report at least one failure: {details}")


def validate_module_contract(module: Any, fixture: dict[str, Any]) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_job_admission.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_job_admission.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_job_admission.RECORD_TYPE mismatch")
    for case in fixture["cases"]:
        validate_case(module, fixture, case)

    decision = module.dry_run_runtime_job_admission(
        "not-a-job-object",
        fixture["budget"],
        base_documents(),
        checked_state_root_path=str(STATE_ROOT),
    )
    codes = [reason["code"] for reason in decision["blocked_reasons"]]
    if codes != ["request_contract_violation"]:
        raise AssertionError(f"non-object job must fail deterministically: {codes}")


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
        raise AssertionError(f"15.6 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_admission_dry_run.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.6 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.6 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_admission_module()
    fixture = load_json(FIXTURE)
    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(module, fixture)
    validate_no_runtime_payload_fixtures()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.6 validator mutated runtime-server fixtures")
    print("runtime job admission dry-run validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job admission dry-run validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
