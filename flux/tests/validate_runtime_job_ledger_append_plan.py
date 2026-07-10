#!/usr/bin/env python3
"""Validate Phase 15.7 runtime job ledger append plans."""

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

MODULE = ROOT / "flux" / "runtime_job_ledger_append_plan.py"
ADMISSION_MODULE = ROOT / "flux" / "runtime_job_admission.py"
DOC = ROOT / "docs" / "runtime-job-ledger-append-plan.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_ledger_append_plan.fixture.json"
ADMISSION_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_admission_dry_run.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
STATE_ROOT = RUNTIME_FIXTURE_ROOT / "state"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.7 Runtime Job Ledger Append Plan Contract"
RECORD_TYPE = "runtime_job_ledger_append_plan"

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


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(RUNTIME_FIXTURE_ROOT.rglob("*")):
        if path.is_file():
            hashes[str(path.relative_to(RUNTIME_FIXTURE_ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def base_documents() -> dict[str, Any]:
    return {
        "status": load_json(STATE_ROOT / "status.json"),
        "ledger_rows": load_jsonl(STATE_ROOT / "ledger" / "jobs.jsonl"),
        "adapters": load_json(STATE_ROOT / "adapters" / "index.json"),
        "backends": load_json(STATE_ROOT / "backends" / "index.json"),
    }


def admission_recheck_context() -> dict[str, Any]:
    admission_fixture = load_json(ADMISSION_FIXTURE)
    return {
        "budget": copy.deepcopy(admission_fixture["budget"]),
        "runtime_state_documents": base_documents(),
        "checked_state_root_path": str(STATE_ROOT),
    }


def canonical_snapshot_hash(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def source_admission_cases(admission_module: Any) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    fixture = load_json(ADMISSION_FIXTURE)
    documents = base_documents()
    cases: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for case in fixture["cases"]:
        case_documents = copy.deepcopy(documents)
        for document_name in case.get("remove_documents", []):
            case_documents[document_name] = None
        job = copy.deepcopy(case["job_snapshot"])
        decision = admission_module.dry_run_runtime_job_admission(
            job,
            copy.deepcopy(fixture["budget"]),
            case_documents,
            checked_state_root_path=str(STATE_ROOT),
        )
        cases[case["case_id"]] = (job, decision)
    return cases


def updated_metadata(fixture: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    metadata = copy.deepcopy(fixture["base_ledger_metadata"])
    metadata.update(case.get("ledger_metadata_updates", {}))
    path_updates = case.get("ledger_path_ref_updates", {})
    if path_updates:
        path_ref = copy.deepcopy(metadata["ledger_path_ref"])
        path_ref.update(path_updates)
        metadata["ledger_path_ref"] = path_ref
    return metadata


def updated_job_snapshot(source_job: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    job = copy.deepcopy(source_job)
    job.update(case.get("job_snapshot_updates", {}))
    base_ref_updates = case.get("base_model_path_ref_updates", {})
    if base_ref_updates:
        base_ref = copy.deepcopy(job["base_model_path_ref"])
        base_ref.update(base_ref_updates)
        job["base_model_path_ref"] = base_ref
    cache_policy_updates = case.get("cache_policy_updates", {})
    if cache_policy_updates:
        cache_policy = copy.deepcopy(job["cache_policy"])
        cache_policy.update(cache_policy_updates)
        job["cache_policy"] = cache_policy
    return job


def admission_decision_for_case(
    source_decision: dict[str, Any],
    job: dict[str, Any],
    case: dict[str, Any],
) -> dict[str, Any]:
    mode = case.get("admission_decision_mode")
    if mode is None:
        return copy.deepcopy(source_decision)
    if mode == "forged_minimal_without_15_6_markers":
        return {
            "runtime_state_root": RUNTIME_ROOT,
            "read_only": True,
            "dry_run_only": True,
            "job_id": job["job_id"],
            "would_admit": True,
            "job_snapshot_hash": canonical_snapshot_hash(job),
        }
    if mode == "forged_full_passing_15_6_shape":
        forged = copy.deepcopy(source_decision)
        forged["job_id"] = job["job_id"]
        forged["job_snapshot_hash"] = canonical_snapshot_hash(job)
        forged["would_admit"] = True
        forged["status_on_admit"] = "queued"
        forged["blocked_reasons"] = []
        resource_guardrail = copy.deepcopy(forged["resource_guardrail"])
        resource_guardrail["job_id"] = job["job_id"]
        resource_guardrail["admitted"] = True
        resource_guardrail["violations"] = []
        resource_guardrail["resource_snapshot"] = {
            field: job["resource_snapshot"][field]
            for field in module_guardrail_resource_fields()
        }
        forged["resource_guardrail"] = resource_guardrail
        return forged
    raise AssertionError(f"{case['case_id']} unknown admission_decision_mode: {mode}")


def module_guardrail_resource_fields() -> tuple[str, ...]:
    return (
        "disk_free_bytes",
        "rss_bytes",
        "swap_used_bytes",
        "mapped_bytes",
        "adapter_cache_bytes",
        "adapter_cache_items",
    )


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local",
        RUNTIME_ROOT,
        "15.6 admission dry-run",
        "`schema_version: 1`",
        "`record_type: runtime_job_admission_dry_run`",
        "`status_on_admit: queued`",
        "`job_snapshot_hash`",
        "`runtime_job_ledger_append_plan`",
        "`next_ledger_seq`",
        "`snapshot_hash`",
        "`would_append`",
        "`blocked_reasons`",
        "resource guardrail result",
        "forged minimal admission",
        "full forged admission",
        "recomputes the 15.6 dry-run",
        "`admission_contract_violation`",
        "`admission_recheck_failed`",
        "zero ledger appends",
        "zero artifact directories",
        "zero external state mutations",
        "no generation",
        "daemon",
        "GUI",
        "OS shell",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.7 append-plan doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.7 Runtime Job Ledger Append Plan" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.7 append plan")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.6 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.7 after 15.6 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.7 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.7 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.7 fixture runtime root mismatch")
    if ROOT / fixture.get("fixture_state_root", "") != STATE_ROOT:
        raise AssertionError("15.7 fixture must use the tiny runtime-server state fixture")
    if fixture.get("source_admission_fixture") != "flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json":
        raise AssertionError("15.7 fixture must source 15.6 admission cases")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.7 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.7 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.7 scope must keep {field}=false")

    metadata = fixture.get("base_ledger_metadata")
    if not isinstance(metadata, dict):
        raise AssertionError("15.7 base ledger metadata must be an object")
    if metadata.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.7 base ledger metadata root mismatch")
    if metadata.get("append_only") is not True:
        raise AssertionError("15.7 base ledger metadata must be append-only")
    if metadata.get("ledger_path_ref") != module.LEDGER_PATH_REF:
        raise AssertionError("15.7 base ledger path ref mismatch")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 5:
        raise AssertionError("15.7 fixture needs accepted and rejected cases")
    if sum(1 for case in cases if case.get("expected_would_append") is True) != 1:
        raise AssertionError("15.7 fixture must include exactly one accepted append plan")
    for case in cases:
        if not isinstance(case.get("case_id"), str) or not case["case_id"]:
            raise AssertionError(f"15.7 case has invalid case_id: {case}")
        if not isinstance(case.get("source_admission_case_id"), str):
            raise AssertionError(f"{case['case_id']} missing source admission case id")
        if not isinstance(case.get("expected_would_append"), bool):
            raise AssertionError(f"{case['case_id']} expected_would_append must be boolean")
        if not isinstance(case.get("expected_blocked_codes"), list):
            raise AssertionError(f"{case['case_id']} expected_blocked_codes must be a list")
    if "reject_forged_admission_decision_without_15_6_markers" not in {
        case["case_id"] for case in cases
    }:
        raise AssertionError("15.7 fixture must include forged minimal admission decision rejection")
    if "reject_full_forged_admission_decision_with_unindexed_adapter" not in {
        case["case_id"] for case in cases
    }:
        raise AssertionError("15.7 fixture must include full forged admission decision rejection")


def validate_case(
    module: Any,
    fixture: dict[str, Any],
    source_cases: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    case: dict[str, Any],
) -> None:
    source_id = case["source_admission_case_id"]
    if source_id not in source_cases:
        raise AssertionError(f"{case['case_id']} unknown source admission case: {source_id}")
    source_job, source_decision = source_cases[source_id]
    if source_decision["would_admit"] and source_decision["job_snapshot_hash"] != canonical_snapshot_hash(source_job):
        raise AssertionError(f"{case['case_id']} source admission hash does not bind source job")
    job = updated_job_snapshot(source_job, case)
    decision = admission_decision_for_case(source_decision, job, case)
    metadata = updated_metadata(fixture, case)
    recheck = admission_recheck_context()

    before_job = copy.deepcopy(job)
    before_decision = copy.deepcopy(decision)
    before_metadata = copy.deepcopy(metadata)
    before_recheck = copy.deepcopy(recheck)
    plan = module.plan_runtime_job_ledger_append(job, decision, metadata, recheck)
    plan_again = module.plan_runtime_job_ledger_append(job, decision, metadata, recheck)

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} append plan is not deterministic")
    if job != before_job:
        raise AssertionError(f"{case['case_id']} mutated job snapshot")
    if decision != before_decision:
        raise AssertionError(f"{case['case_id']} mutated admission decision")
    if metadata != before_metadata:
        raise AssertionError(f"{case['case_id']} mutated ledger metadata")
    if recheck != before_recheck:
        raise AssertionError(f"{case['case_id']} mutated admission recheck context")

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} plan marker mismatch")
    if plan["task_id"] != TASK_ID:
        raise AssertionError(f"{case['case_id']} task id mismatch")
    if plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} runtime root mismatch")
    if plan["ledger_path_ref"] != module.LEDGER_PATH_REF:
        raise AssertionError(f"{case['case_id']} ledger path ref mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} must be read-only dry-run")
    if plan["side_effects"] != fixture["expected_side_effects"]:
        raise AssertionError(f"{case['case_id']} side effects mismatch")
    if plan["would_append"] is not case["expected_would_append"]:
        raise AssertionError(f"{case['case_id']} would_append mismatch: {plan}")
    if plan["next_ledger_seq"] != case["expected_next_ledger_seq"]:
        raise AssertionError(f"{case['case_id']} next ledger_seq mismatch: {plan}")

    codes = [reason["code"] for reason in plan["blocked_reasons"]]
    if codes != case["expected_blocked_codes"]:
        raise AssertionError(f"{case['case_id']} blocked code mismatch: {codes}")

    if plan["would_append"]:
        snapshot = plan["snapshot_to_append"]
        if not isinstance(snapshot, dict):
            raise AssertionError(f"{case['case_id']} accepted plan must include snapshot_to_append")
        if snapshot["ledger_seq"] != fixture["base_ledger_metadata"]["current_max_ledger_seq"] + 1:
            raise AssertionError(f"{case['case_id']} snapshot ledger_seq mismatch")
        if snapshot["job_id"] != job["job_id"] or snapshot["status"] != "queued":
            raise AssertionError(f"{case['case_id']} snapshot job/status mismatch")
        if plan["snapshot_hash"] != canonical_snapshot_hash(snapshot):
            raise AssertionError(f"{case['case_id']} snapshot hash mismatch")
        if not plan["snapshot_hash"].startswith("sha256:") or len(plan["snapshot_hash"]) != 71:
            raise AssertionError(f"{case['case_id']} snapshot hash format mismatch")
        module.require_runtime_job_ledger_append_plan(job, decision, metadata, recheck)
    else:
        if plan["snapshot_to_append"] is not None or plan["snapshot_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected plan must not expose append snapshot/hash")
        try:
            module.require_runtime_job_ledger_append_plan(job, decision, metadata, recheck)
        except module.RuntimeJobLedgerAppendPlanError as exc:
            if exc.plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")

    if case["case_id"] == "reject_failed_admission_decision":
        details = plan["blocked_reasons"][0]["details"]
        if details["admission_blocked_codes"] != ["adapter_not_indexed"]:
            raise AssertionError(f"failed admission details mismatch: {details}")
    if case["case_id"] == "reject_duplicate_job_id":
        details = plan["blocked_reasons"][0]["details"]
        if details["job_id"] != "job_20260710T093000Z_15a6ok":
            raise AssertionError(f"duplicate job details mismatch: {details}")
    if case["case_id"] == "reject_forged_admission_decision_without_15_6_markers":
        fields = [reason["field"] for reason in plan["blocked_reasons"]]
        expected_fields = [
            "15.6_markers",
            "status_on_admit",
            "blocked_reasons",
            "side_effects",
            "preflight",
            "resource_guardrail",
        ]
        if fields != expected_fields:
            raise AssertionError(f"forged admission decision fields mismatch: {fields}")
    if case["case_id"] == "reject_full_forged_admission_decision_with_unindexed_adapter":
        details = plan["blocked_reasons"][0]["details"]
        if details["admission_blocked_codes"] != ["adapter_not_indexed"]:
            raise AssertionError(f"full forged admission recheck details mismatch: {details}")


def validate_module_contract(module: Any, fixture: dict[str, Any], admission_module: Any) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_job_ledger_append_plan.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_job_ledger_append_plan.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_job_ledger_append_plan.RECORD_TYPE mismatch")
    if module.LEDGER_RELATIVE_PATH != "ledger/jobs.jsonl":
        raise AssertionError("15.7 ledger relative path mismatch")
    source_cases = source_admission_cases(admission_module)
    for case in fixture["cases"]:
        validate_case(module, fixture, source_cases, case)

    source_job, source_decision = source_cases["admit_indexed_mmap_job"]
    no_recheck = module.plan_runtime_job_ledger_append(
        source_job,
        source_decision,
        fixture["base_ledger_metadata"],
    )
    codes = [reason["code"] for reason in no_recheck["blocked_reasons"]]
    if codes != ["admission_recheck_missing"]:
        raise AssertionError(f"accepted append plan without 15.6 recheck must fail: {codes}")

    well_formed_null_job_admission = {
        "schema_version": 1,
        "record_type": "runtime_job_admission_dry_run",
        "task_id": "15.6 Runtime Job Admission Dry-Run Contract",
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": None,
        "job_snapshot_hash": None,
        "would_admit": True,
        "status_on_admit": "queued",
        "side_effects": module.ADMISSION_SIDE_EFFECTS,
        "preflight": {
            "schema_version": 1,
            "record_type": "runtime_state_bootstrap_preflight",
            "task_id": "15.5 Runtime State Bootstrap Preflight Contract",
            "runtime_state_root": RUNTIME_ROOT,
            "read_only": True,
            "ready_for_job_admission": True,
            "failures": [],
        },
        "resource_guardrail": {
            "job_id": None,
            "runtime_state_root": RUNTIME_ROOT,
            "admitted": True,
            "resource_snapshot": {},
            "violations": [],
        },
        "blocked_reasons": [],
    }
    malformed = module.plan_runtime_job_ledger_append(
        "not-a-job-object",
        well_formed_null_job_admission,
        fixture["base_ledger_metadata"],
    )
    codes = [reason["code"] for reason in malformed["blocked_reasons"]]
    if codes != ["job_snapshot_contract_violation"]:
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
        raise AssertionError(f"15.7 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_ledger_append_plan.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.7 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.7 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_job_ledger_append_plan_under_test")
    admission_module = load_module(ADMISSION_MODULE, "runtime_job_admission_under_test_for_append_plan")
    fixture = load_json(FIXTURE)
    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(module, fixture, admission_module)
    validate_no_runtime_payload_fixtures()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.7 validator mutated runtime-server fixtures")
    print("runtime job ledger append plan validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job ledger append plan validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
