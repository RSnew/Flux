#!/usr/bin/env python3
"""Validate Phase 15.10 runtime job completion plans."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODULE = ROOT / "flux" / "runtime_job_completion_plan.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
DOC = ROOT / "docs" / "runtime-job-completion-plan.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_completion_plan.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.10 Runtime Job Completion Plan Contract"
RECORD_TYPE = "runtime_job_completion_plan"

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
OUT_OF_SCOPE_WORKTREE_RE = re.compile(r"(native|fluxos|apps|gui|daemon|supervisor)", re.IGNORECASE)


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


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def build_completion_rows(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    source_path = ROOT / fixture["source_ledger_fixture"]
    base_rows = load_jsonl(source_path)
    rows = [copy.deepcopy(row) for row in base_rows]
    running_job = fixture["running_job"]

    for snapshot in running_job["snapshots"]:
        row = copy.deepcopy(base_rows[snapshot["source_row"]])
        row["job_id"] = running_job["job_id"]
        row["created_at"] = running_job["created_at"]
        row["prompt_hash"] = running_job["prompt_hash"]
        row["ledger_seq"] = snapshot["ledger_seq"]
        row["status"] = snapshot["status"]
        row["router_decision"] = copy.deepcopy(row["router_decision"])
        row["router_decision"]["decision_id"] = running_job["decision_id"]
        row["artifact_paths"] = {"generated_text": None, "log": None, "metrics": None}
        row["error"] = None
        if "timings" in snapshot:
            row["timings"] = copy.deepcopy(snapshot["timings"])
        if "resource_snapshot" in snapshot:
            row["resource_snapshot"] = copy.deepcopy(snapshot["resource_snapshot"])
        rows.append(row)

    return rows


def build_projection(readback_module: Any, fixture: dict[str, Any]) -> dict[str, Any]:
    rows = build_completion_rows(fixture)
    projection = readback_module.project_runtime_job_ledger(rows)
    if projection["blocked_reasons"]:
        raise AssertionError(f"completion-plan source projection is invalid: {projection['blocked_reasons']}")
    return projection


def mutate_projection(projection: dict[str, Any], mutation: str, fixture: dict[str, Any]) -> dict[str, Any]:
    mutated = copy.deepcopy(projection)
    running_job_id = fixture["running_job"]["job_id"]
    if mutation == "record_type_mismatch":
        mutated["record_type"] = "not_runtime_job_ledger_readback_projection"
        return mutated
    if mutation == "mark_running_job_succeeded":
        for summary in mutated["latest_jobs"]:
            if summary["job_id"] == running_job_id:
                summary["status"] = "succeeded"
        latest = mutated["history_by_job"][running_job_id][-1]
        latest["status"] = "succeeded"
        mutated["fluxctl_inputs"]["jobs_show"][running_job_id]["latest"]["status"] = "succeeded"
        mutated["fluxctl_inputs"]["jobs_list"] = mutated["latest_jobs"]
        return mutated
    raise AssertionError(f"unknown 15.10 projection mutation: {mutation}")


def updated_metadata(fixture: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    metadata = copy.deepcopy(fixture["base_ledger_metadata"])
    metadata.update(case.get("ledger_metadata_updates", {}))
    path_updates = case.get("ledger_path_ref_updates", {})
    if path_updates:
        path_ref = copy.deepcopy(metadata["ledger_path_ref"])
        path_ref.update(path_updates)
        metadata["ledger_path_ref"] = path_ref
    return metadata


def completion_inputs(fixture: dict[str, Any], case: dict[str, Any], module: Any) -> dict[str, Any]:
    source = fixture["completion_inputs"]
    inputs = {
        "timings": copy.deepcopy(source["timings_by_status"][case["timings_key"]]),
        "resource_snapshot": copy.deepcopy(source["resource_snapshots"][case["resource_snapshot_key"]]),
        "artifact_paths": copy.deepcopy(source["artifact_paths_by_status"][case["artifact_paths_key"]]),
        "error": copy.deepcopy(source["errors"][case["error_key"]]) if case.get("error_key") is not None else None,
    }

    mutation = case.get("completion_input_mutation")
    if mutation is None:
        return inputs
    if mutation == "artifact_root_mismatch":
        inputs["artifact_paths"]["log"]["root"] = "/tmp/not-runtime-server"
        return inputs
    if mutation == "artifact_payload_present_in_repo":
        inputs["artifact_paths"]["metrics"]["payload_present_in_repo"] = True
        return inputs
    if mutation == "unbounded_timing":
        inputs["timings"]["total_ms"] = module.MAX_TIMING_MS + 1
        return inputs
    if mutation == "negative_resource":
        inputs["resource_snapshot"]["rss_bytes"] = -1
        return inputs
    raise AssertionError(f"unknown 15.10 completion input mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.8 readback projection",
        "`running` -> `succeeded`",
        "`running` -> `failed`",
        "`running` -> `cancelled`",
        "`runtime_job_completion_plan`",
        "`would_complete`",
        "`completion_token`",
        "`snapshot_hash`",
        "`snapshot_to_append`",
        "`ledger_metadata_stale`",
        "`readback_projection_stale`",
        "`job_not_running`",
        "`terminal_error_required`",
        "`completion_timing_out_of_bounds`",
        "`resource_snapshot_out_of_bounds`",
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
        raise AssertionError(f"15.10 completion-plan doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.10 Runtime Job Completion Plan" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.10 completion plan")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.9 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.10 after 15.9 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.10 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.10 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.10 fixture runtime root mismatch")
    if fixture.get("source_ledger_fixture") != "flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl":
        raise AssertionError("15.10 fixture must source the tiny 15.1 ledger fixture")
    if fixture.get("source_readback_fixture") != "flux/tests/fixtures/runtime_server/job_ledger_readback_projection.fixture.json":
        raise AssertionError("15.10 fixture must reference the 15.8 readback fixture")
    if fixture.get("source_claim_fixture") != "flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json":
        raise AssertionError("15.10 fixture must reference the 15.9 claim fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.10 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.10 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.10 scope must keep {field}=false")

    metadata = fixture.get("base_ledger_metadata")
    if not isinstance(metadata, dict):
        raise AssertionError("15.10 base ledger metadata must be an object")
    if metadata.get("runtime_state_root") != RUNTIME_ROOT or metadata.get("append_only") is not True:
        raise AssertionError("15.10 base ledger metadata root/append-only mismatch")
    if metadata.get("ledger_path_ref") != module.LEDGER_PATH_REF:
        raise AssertionError("15.10 base ledger path ref mismatch")
    if metadata.get("current_max_ledger_seq") != 4:
        raise AssertionError("15.10 base ledger metadata must match the fixture projection max seq")

    running_job = fixture.get("running_job", {})
    if running_job.get("job_id") != "job_20260710T104000Z_15a10run":
        raise AssertionError("15.10 running job id mismatch")
    snapshots = running_job.get("snapshots")
    if not isinstance(snapshots, list) or [item["status"] for item in snapshots] != ["queued", "running"]:
        raise AssertionError("15.10 fixture must define a queued -> running source history")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 12:
        raise AssertionError("15.10 fixture needs accepted and rejected completion cases")
    if sum(1 for case in cases if case.get("expected_would_complete") is True) != 3:
        raise AssertionError("15.10 fixture must include succeeded, failed, and cancelled accepted plans")
    case_ids = {case.get("case_id") for case in cases}
    required_case_ids = {
        "complete_succeeded_running_job",
        "complete_failed_running_job",
        "complete_cancelled_running_job",
        "reject_missing_failed_error",
        "reject_stale_ledger_metadata",
        "reject_stale_readback_projection_with_newer_ledger_metadata",
    }
    missing_case_ids = sorted(required_case_ids - case_ids)
    if missing_case_ids:
        raise AssertionError(f"15.10 fixture missing required cases: {missing_case_ids}")
    for case in cases:
        if not isinstance(case.get("case_id"), str) or not case["case_id"]:
            raise AssertionError(f"15.10 case has invalid case_id: {case}")
        if case.get("terminal_status") not in ("succeeded", "failed", "cancelled", "running"):
            raise AssertionError(f"{case['case_id']} has invalid fixture terminal status")
        if not isinstance(case.get("expected_would_complete"), bool):
            raise AssertionError(f"{case['case_id']} expected_would_complete must be boolean")
        if not isinstance(case.get("expected_blocked_codes"), list):
            raise AssertionError(f"{case['case_id']} expected_blocked_codes must be a list")


def validate_case(
    module: Any,
    fixture: dict[str, Any],
    base_projection: dict[str, Any],
    case: dict[str, Any],
) -> None:
    projection = copy.deepcopy(base_projection)
    if "projection_mutation" in case:
        projection = mutate_projection(projection, case["projection_mutation"], fixture)
    metadata = updated_metadata(fixture, case)
    inputs = completion_inputs(fixture, case, module)

    before_projection = copy.deepcopy(projection)
    before_metadata = copy.deepcopy(metadata)
    before_inputs = copy.deepcopy(inputs)
    plan = module.plan_runtime_job_completion(
        projection,
        metadata,
        job_id=case["job_id"],
        terminal_status=case["terminal_status"],
        timings=inputs["timings"],
        resource_snapshot=inputs["resource_snapshot"],
        artifact_paths=inputs["artifact_paths"],
        error=inputs["error"],
    )
    plan_again = module.plan_runtime_job_completion(
        projection,
        metadata,
        job_id=case["job_id"],
        terminal_status=case["terminal_status"],
        timings=inputs["timings"],
        resource_snapshot=inputs["resource_snapshot"],
        artifact_paths=inputs["artifact_paths"],
        error=inputs["error"],
    )

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} completion plan is not deterministic")
    if projection != before_projection:
        raise AssertionError(f"{case['case_id']} mutated readback projection")
    if metadata != before_metadata:
        raise AssertionError(f"{case['case_id']} mutated ledger metadata")
    if inputs != before_inputs:
        raise AssertionError(f"{case['case_id']} mutated completion inputs")

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} plan marker mismatch")
    if plan["task_id"] != TASK_ID or plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} task/root mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} must be read-only dry-run")
    if plan["ledger_path_ref"] != module.LEDGER_PATH_REF:
        raise AssertionError(f"{case['case_id']} ledger path ref mismatch")
    if plan["side_effects"] != fixture["expected_side_effects"]:
        raise AssertionError(f"{case['case_id']} side effects mismatch")
    if plan["would_complete"] is not case["expected_would_complete"]:
        raise AssertionError(f"{case['case_id']} would_complete mismatch: {plan}")
    if plan["job_id"] != case["expected_job_id"]:
        raise AssertionError(f"{case['case_id']} job_id mismatch: {plan}")
    if plan["next_ledger_seq"] != case["expected_next_ledger_seq"]:
        raise AssertionError(f"{case['case_id']} next ledger_seq mismatch: {plan}")

    codes = [reason["code"] for reason in plan["blocked_reasons"]]
    if codes != case["expected_blocked_codes"]:
        raise AssertionError(f"{case['case_id']} blocked code mismatch: {codes}")

    if plan["would_complete"]:
        snapshot = plan["snapshot_to_append"]
        if not isinstance(snapshot, dict):
            raise AssertionError(f"{case['case_id']} accepted plan must include snapshot_to_append")
        if snapshot["job_id"] != case["expected_job_id"]:
            raise AssertionError(f"{case['case_id']} snapshot job_id mismatch")
        if snapshot["status"] != case["terminal_status"] or plan["status_on_completion"] != case["terminal_status"]:
            raise AssertionError(f"{case['case_id']} accepted completion status mismatch")
        if plan["status_transition"] != {"from": "running", "to": case["terminal_status"]}:
            raise AssertionError(f"{case['case_id']} status transition mismatch")
        if snapshot["ledger_seq"] != case["expected_next_ledger_seq"]:
            raise AssertionError(f"{case['case_id']} snapshot ledger_seq mismatch")
        if snapshot["timings"] != inputs["timings"]:
            raise AssertionError(f"{case['case_id']} timings update mismatch")
        if snapshot["resource_snapshot"] != inputs["resource_snapshot"]:
            raise AssertionError(f"{case['case_id']} resource snapshot update mismatch")
        if snapshot["artifact_paths"] != inputs["artifact_paths"]:
            raise AssertionError(f"{case['case_id']} artifact paths update mismatch")
        if snapshot["error"] != inputs["error"]:
            raise AssertionError(f"{case['case_id']} error update mismatch")
        if plan["source_ledger_seq"] >= plan["next_ledger_seq"]:
            raise AssertionError(f"{case['case_id']} source seq must precede append seq")
        if not isinstance(plan["completion_token"], str) or not plan["completion_token"].startswith("sha256:"):
            raise AssertionError(f"{case['case_id']} completion token format mismatch")
        if plan["snapshot_hash"] != canonical_hash(snapshot):
            raise AssertionError(f"{case['case_id']} snapshot hash mismatch")
        if case["terminal_status"] == "succeeded" and snapshot["error"] is not None:
            raise AssertionError(f"{case['case_id']} succeeded snapshot must keep error null")
        if case["terminal_status"] == "failed" and not isinstance(snapshot["error"], dict):
            raise AssertionError(f"{case['case_id']} failed snapshot must include structured error")
        required_plan = module.require_runtime_job_completion_plan(
            projection,
            metadata,
            job_id=case["job_id"],
            terminal_status=case["terminal_status"],
            timings=inputs["timings"],
            resource_snapshot=inputs["resource_snapshot"],
            artifact_paths=inputs["artifact_paths"],
            error=inputs["error"],
        )
        if required_plan != plan:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if plan["snapshot_to_append"] is not None or plan["snapshot_hash"] is not None or plan["completion_token"] is not None:
            raise AssertionError(f"{case['case_id']} rejected plan must not expose completion payloads")
        try:
            module.require_runtime_job_completion_plan(
                projection,
                metadata,
                job_id=case["job_id"],
                terminal_status=case["terminal_status"],
                timings=inputs["timings"],
                resource_snapshot=inputs["resource_snapshot"],
                artifact_paths=inputs["artifact_paths"],
                error=inputs["error"],
            )
        except module.RuntimeJobCompletionPlanError as exc:
            if exc.plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")

    if case["case_id"] == "reject_nonrunning_job":
        details = plan["blocked_reasons"][0]["details"]
        if details["status"] != "succeeded":
            raise AssertionError(f"15.10 nonrunning rejection details mismatch: {details}")
    if case["case_id"] == "reject_stale_readback_projection_with_newer_ledger_metadata":
        details = plan["blocked_reasons"][0]["details"]
        if details != {"current_max_ledger_seq": 5, "projection_max_ledger_seq": 4}:
            raise AssertionError(f"15.10 stale readback projection details mismatch: {details}")


def validate_module_contract(module: Any, readback_module: Any, fixture: dict[str, Any]) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_job_completion_plan.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_job_completion_plan.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_job_completion_plan.RECORD_TYPE mismatch")
    if module.LEDGER_RELATIVE_PATH != "ledger/jobs.jsonl":
        raise AssertionError("15.10 ledger relative path mismatch")

    base_projection = build_projection(readback_module, fixture)
    latest_status = {row["job_id"]: row["status"] for row in base_projection["latest_jobs"]}
    if latest_status.get(fixture["running_job"]["job_id"]) != "running":
        raise AssertionError(f"15.10 source projection must expose a running job: {latest_status}")
    if base_projection["status_counts"] != {"running": 1, "succeeded": 1}:
        raise AssertionError(f"15.10 source projection status counts mismatch: {base_projection['status_counts']}")

    for case in fixture["cases"]:
        validate_case(module, fixture, base_projection, case)

    base_inputs = completion_inputs(fixture, fixture["cases"][0], module)
    malformed_projection = module.plan_runtime_job_completion(
        "not-a-projection",
        fixture["base_ledger_metadata"],
        job_id=fixture["running_job"]["job_id"],
        terminal_status="succeeded",
        timings=base_inputs["timings"],
        resource_snapshot=base_inputs["resource_snapshot"],
        artifact_paths=base_inputs["artifact_paths"],
        error=None,
    )
    codes = [reason["code"] for reason in malformed_projection["blocked_reasons"]]
    if codes != ["readback_projection_contract_violation"]:
        raise AssertionError(f"non-object projection must fail deterministically: {codes}")

    malformed_selector = module.plan_runtime_job_completion(
        base_projection,
        fixture["base_ledger_metadata"],
        job_id="",
        terminal_status="succeeded",
        timings=base_inputs["timings"],
        resource_snapshot=base_inputs["resource_snapshot"],
        artifact_paths=base_inputs["artifact_paths"],
        error=None,
    )
    codes = [reason["code"] for reason in malformed_selector["blocked_reasons"]]
    if codes != ["selection_contract_violation"]:
        raise AssertionError(f"empty explicit job_id must fail deterministically: {codes}")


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
        raise AssertionError(f"15.10 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_active_worktree_scope() -> None:
    result = subprocess.run(
        ["git", "status", "--short", "--untracked-files=all"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    blocked = [line for line in result.stdout.splitlines() if OUT_OF_SCOPE_WORKTREE_RE.search(line)]
    if blocked:
        raise AssertionError(f"out-of-scope active worktree paths for 15.10: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_completion_plan.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.10 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.10 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_job_completion_plan_under_test")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_under_test_for_completion_plan")
    fixture = load_json(FIXTURE)
    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(module, readback_module, fixture)
    validate_no_runtime_payload_fixtures()
    validate_active_worktree_scope()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.10 validator mutated runtime-server fixtures")
    print("runtime job completion plan validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job completion plan validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
