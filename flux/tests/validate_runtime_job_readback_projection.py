#!/usr/bin/env python3
"""Validate Phase 15.8 runtime job ledger readback projection."""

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

MODULE = ROOT / "flux" / "runtime_job_readback.py"
DOC = ROOT / "docs" / "runtime-job-ledger-readback-projection.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_ledger_readback_projection.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.8 Runtime Job Ledger Readback Projection Contract"
RECORD_TYPE = "runtime_job_ledger_readback_projection"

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


def build_accepted_rows(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    source_path = ROOT / fixture["source_ledger_fixture"]
    base_rows = load_jsonl(source_path)
    rows = [copy.deepcopy(row) for row in base_rows]

    for job in fixture["synthetic_jobs"]:
        for snapshot in job["snapshots"]:
            row = copy.deepcopy(base_rows[snapshot["source_row"]])
            row["job_id"] = job["job_id"]
            row["created_at"] = job["created_at"]
            row["prompt_hash"] = job["prompt_hash"]
            row["ledger_seq"] = snapshot["ledger_seq"]
            row["status"] = snapshot["status"]
            row["router_decision"] = copy.deepcopy(row["router_decision"])
            row["router_decision"]["decision_id"] = job["decision_id"]
            if "timings" in snapshot:
                row["timings"] = copy.deepcopy(snapshot["timings"])
            if "resource_snapshot" in snapshot:
                row["resource_snapshot"] = copy.deepcopy(snapshot["resource_snapshot"])
            if "error" in snapshot:
                row["error"] = copy.deepcopy(snapshot["error"])
            rows.append(row)

    return rows


def mutate_rows(rows: list[dict[str, Any]], mutation: str) -> list[dict[str, Any]]:
    mutated = copy.deepcopy(rows)
    if mutation == "swap_last_two_rows":
        mutated[-1], mutated[-2] = mutated[-2], mutated[-1]
        return mutated
    if mutation == "change_second_snapshot_prompt_hash":
        mutated[1]["prompt_hash"] = "sha256:3333333333333333333333333333333333333333333333333333333333333333"
        return mutated
    if mutation == "set_latest_status_paused":
        mutated[-1]["status"] = "paused"
        return mutated
    if mutation == "remove_prompt_hash":
        del mutated[0]["prompt_hash"]
        return mutated
    if mutation == "base_model_payload_present_in_repo":
        mutated[0]["base_model_path_ref"]["payload_present_in_repo"] = True
        return mutated
    if mutation == "artifact_root_mismatch":
        for artifact in mutated[1]["artifact_paths"].values():
            artifact["root"] = "/tmp/not-runtime-server"
        return mutated
    raise AssertionError(f"unknown 15.8 fixture mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "append-only JSONL job snapshots",
        "does not trust",
        "`runtime_job_ledger_readback_projection`",
        "`latest_jobs`",
        "`history_by_job`",
        "`status_counts`",
        "`fluxctl status`",
        "`fluxctl jobs list`",
        "`fluxctl jobs show <job_id>`",
        "`ledger_seq_not_monotonic`",
        "`stable_job_field_mismatch`",
        "`unknown_status`",
        "`non_external_payload_ref`",
        "zero ledger appends",
        "zero artifact directories",
        "zero external state mutations",
        "daemon",
        "GUI",
        "OS shell",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.8 readback projection doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.8 Runtime Job Ledger Readback Projection" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.8 readback projection")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.7 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.8 after 15.7 test pass")


def validate_fixture(fixture: dict[str, Any], module: Any) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.8 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.8 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.8 fixture runtime root mismatch")
    if fixture.get("source_ledger_fixture") != "flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl":
        raise AssertionError("15.8 fixture must source the tiny 15.1 ledger fixture")
    if fixture.get("expected_side_effects") != module.SIDE_EFFECTS:
        raise AssertionError("15.8 fixture side-effect expectation mismatch")
    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.8 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.8 scope must keep {field}=false")
    if not isinstance(fixture.get("synthetic_jobs"), list) or len(fixture["synthetic_jobs"]) != 2:
        raise AssertionError("15.8 fixture must define two synthetic jobs")
    malformed = fixture.get("malformed_cases")
    if not isinstance(malformed, list) or len(malformed) < 6:
        raise AssertionError("15.8 fixture must include malformed ledger cases")


def validate_accepted_projection(module: Any, fixture: dict[str, Any]) -> None:
    rows = build_accepted_rows(fixture)
    rows_before = copy.deepcopy(rows)
    projection = module.project_runtime_job_ledger(rows)
    projection_again = module.project_runtime_job_ledger(rows)
    required_projection = module.require_runtime_job_ledger_projection(rows)

    if rows != rows_before:
        raise AssertionError("15.8 projection mutated source rows")
    if projection != projection_again:
        raise AssertionError("15.8 projection is not deterministic")
    if projection != required_projection:
        raise AssertionError("15.8 require helper must return the same accepted projection")

    if projection["schema_version"] != 1 or projection["record_type"] != RECORD_TYPE:
        raise AssertionError("15.8 projection marker mismatch")
    if projection["task_id"] != TASK_ID or projection["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError("15.8 projection task/root mismatch")
    if projection["read_only"] is not True or projection["side_effects"] != fixture["expected_side_effects"]:
        raise AssertionError("15.8 projection must be read-only with zero side effects")
    if projection["ledger_path_ref"] != module.LEDGER_PATH_REF:
        raise AssertionError("15.8 ledger path ref mismatch")
    if projection["blocked_reasons"] != [] or projection["ledger_valid"] is not True:
        raise AssertionError(f"15.8 accepted projection unexpectedly blocked: {projection['blocked_reasons']}")

    expected = fixture["accepted_case"]
    if projection["snapshot_count"] != expected["expected_snapshot_count"]:
        raise AssertionError("15.8 projection snapshot_count mismatch")
    if projection["latest_count"] != expected["expected_latest_count"]:
        raise AssertionError("15.8 projection latest_count mismatch")
    if projection["status_counts"] != expected["expected_status_counts"]:
        raise AssertionError(f"15.8 status counts mismatch: {projection['status_counts']}")

    latest_order = [row["job_id"] for row in projection["latest_jobs"]]
    if latest_order != expected["expected_latest_order"]:
        raise AssertionError(f"15.8 latest job order mismatch: {latest_order}")
    if projection["fluxctl_inputs"]["jobs_list"] != projection["latest_jobs"]:
        raise AssertionError("15.8 fluxctl jobs list input must reuse latest job summaries")
    if projection["fluxctl_inputs"]["status"] != {
        "snapshot_count": expected["expected_snapshot_count"],
        "latest_count": expected["expected_latest_count"],
        "by_status": expected["expected_status_counts"],
    }:
        raise AssertionError("15.8 fluxctl status input mismatch")

    for job_id, expected_length in expected["expected_history_lengths"].items():
        history = projection["history_by_job"].get(job_id)
        if not isinstance(history, list) or len(history) != expected_length:
            raise AssertionError(f"15.8 history length mismatch for {job_id}")
        seqs = [row["ledger_seq"] for row in history]
        if seqs != sorted(seqs):
            raise AssertionError(f"15.8 history seq order mismatch for {job_id}: {seqs}")
        show = projection["fluxctl_inputs"]["jobs_show"].get(job_id)
        if show["latest"] != history[-1]:
            raise AssertionError(f"15.8 jobs show latest mismatch for {job_id}")
        if len(show["history"]) != expected_length:
            raise AssertionError(f"15.8 jobs show history mismatch for {job_id}")

    latest_status_by_job = {row["job_id"]: row["status"] for row in projection["latest_jobs"]}
    if latest_status_by_job != {
        "job_20260709T142000Z_15a1smoke": "succeeded",
        "job_20260710T101500Z_15a8run": "running",
        "job_20260710T101800Z_15a8fail": "failed",
    }:
        raise AssertionError(f"15.8 latest status derivation mismatch: {latest_status_by_job}")


def validate_malformed_cases(module: Any, fixture: dict[str, Any]) -> None:
    rows = build_accepted_rows(fixture)
    for case in fixture["malformed_cases"]:
        mutated = mutate_rows(rows, case["mutation"])
        mutated_before = copy.deepcopy(mutated)
        projection = module.project_runtime_job_ledger(mutated)
        if mutated != mutated_before:
            raise AssertionError(f"{case['case_id']} mutated malformed input rows")
        if projection["ledger_valid"] is not False:
            raise AssertionError(f"{case['case_id']} malformed ledger unexpectedly passed")
        codes = [reason["code"] for reason in projection["blocked_reasons"]]
        for expected_code in case["expected_blocked_codes"]:
            if expected_code not in codes:
                raise AssertionError(f"{case['case_id']} missing blocker {expected_code}: {codes}")
        if projection["latest_jobs"] or projection["history_by_job"]:
            raise AssertionError(f"{case['case_id']} rejected projection must not expose latest/history")
        try:
            module.require_runtime_job_ledger_projection(mutated)
        except module.RuntimeJobReadbackProjectionError as exc:
            if exc.projection["blocked_reasons"] != projection["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception projection mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")


def validate_module_contract(module: Any, fixture: dict[str, Any]) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_job_readback.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_job_readback.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_job_readback.RECORD_TYPE mismatch")
    if module.LEDGER_RELATIVE_PATH != "ledger/jobs.jsonl":
        raise AssertionError("15.8 ledger relative path mismatch")
    validate_accepted_projection(module, fixture)
    validate_malformed_cases(module, fixture)

    non_list_projection = module.project_runtime_job_ledger({"summary": "not trusted"})
    codes = [reason["code"] for reason in non_list_projection["blocked_reasons"]]
    if codes != ["ledger_input_contract_violation"]:
        raise AssertionError(f"15.8 non-list caller summary must be rejected, got {codes}")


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
        raise AssertionError(f"15.8 runtime-server fixtures must stay tiny and payload-free: {blocked}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.8: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_readback_projection.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.8 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.8 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_job_readback_under_test")
    fixture = load_json(FIXTURE)
    validate_doc()
    validate_fixture(fixture, module)
    validate_module_contract(module, fixture)
    validate_no_runtime_payload_fixtures()
    validate_active_worktree_scope()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.8 validator mutated runtime-server fixtures")
    print("runtime job ledger readback projection validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job ledger readback projection validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
