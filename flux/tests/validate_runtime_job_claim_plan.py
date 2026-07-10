#!/usr/bin/env python3
"""Validate Phase 15.9 runtime job claim plans."""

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

MODULE = ROOT / "flux" / "runtime_job_claim_plan.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
DOC = ROOT / "docs" / "runtime-job-claim-plan.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_claim_plan.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.9 Runtime Job Claim Plan Contract"
RECORD_TYPE = "runtime_job_claim_plan"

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


def build_claim_rows(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    source_path = ROOT / fixture["source_ledger_fixture"]
    base_rows = load_jsonl(source_path)
    rows = [copy.deepcopy(row) for row in base_rows]

    for job in fixture["synthetic_jobs"]:
        row = copy.deepcopy(base_rows[0])
        row["job_id"] = job["job_id"]
        row["created_at"] = job["created_at"]
        row["prompt_hash"] = job["prompt_hash"]
        row["ledger_seq"] = job["ledger_seq"]
        row["status"] = job["status"]
        row["router_decision"] = copy.deepcopy(row["router_decision"])
        row["router_decision"]["decision_id"] = job["decision_id"]
        row["timings"] = {
            "queue_ms": 0.0,
            "route_ms": 1.2,
            "adapter_load_ms": None,
            "adapter_attach_ms": None,
            "first_token_ms": None,
            "generate_ms": None,
            "adapter_detach_ms": None,
            "total_ms": None,
        }
        row["resource_snapshot"] = {
            "rss_bytes": 0,
            "mapped_bytes": 0,
            "adapter_cache_bytes": 0,
            "base_model_mapped_bytes": 0,
            "disk_free_bytes": 1099511627776,
        }
        row["artifact_paths"] = {"generated_text": None, "log": None, "metrics": None}
        row["error"] = None
        rows.append(row)

    return rows


def build_projection(readback_module: Any, fixture: dict[str, Any]) -> dict[str, Any]:
    rows = build_claim_rows(fixture)
    projection = readback_module.project_runtime_job_ledger(rows)
    if projection["blocked_reasons"]:
        raise AssertionError(f"claim-plan source projection is invalid: {projection['blocked_reasons']}")
    return projection


def mutate_projection(projection: dict[str, Any], mutation: str) -> dict[str, Any]:
    mutated = copy.deepcopy(projection)
    if mutation == "record_type_mismatch":
        mutated["record_type"] = "not_runtime_job_ledger_readback_projection"
        return mutated
    if mutation == "mark_queued_jobs_running":
        for summary in mutated["latest_jobs"]:
            if summary["status"] == "queued":
                summary["status"] = "running"
        for job_id, history in mutated["history_by_job"].items():
            latest = history[-1]
            if latest["status"] == "queued":
                latest["status"] = "running"
                mutated["fluxctl_inputs"]["jobs_show"][job_id]["latest"]["status"] = "running"
        return mutated
    raise AssertionError(f"unknown 15.9 projection mutation: {mutation}")


def updated_metadata(fixture: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    metadata = copy.deepcopy(fixture["base_ledger_metadata"])
    metadata.update(case.get("ledger_metadata_updates", {}))
    path_updates = case.get("ledger_path_ref_updates", {})
    if path_updates:
        path_ref = copy.deepcopy(metadata["ledger_path_ref"])
        path_ref.update(path_updates)
        metadata["ledger_path_ref"] = path_ref
    return metadata


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.8 readback projection",
        "oldest queued",
        "explicit `job_id`",
        "`queued` -> `running`",
        "`runtime_job_claim_plan`",
        "`would_claim`",
        "`claim_token`",
        "`snapshot_hash`",
        "`snapshot_to_append`",
        "`ledger_metadata_stale`",
        "`readback_projection_stale`",
        "`job_not_queued`",
        "`no_queued_jobs`",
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
        raise AssertionError(f"15.9 claim-plan doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.9 Runtime Job Claim Plan" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.9 claim plan")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.8 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.9 after 15.8 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.9 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.9 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.9 fixture runtime root mismatch")
    if fixture.get("source_ledger_fixture") != "flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl":
        raise AssertionError("15.9 fixture must source the tiny 15.1 ledger fixture")
    if fixture.get("source_readback_fixture") != "flux/tests/fixtures/runtime_server/job_ledger_readback_projection.fixture.json":
        raise AssertionError("15.9 fixture must reference the 15.8 readback fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.9 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.9 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.9 scope must keep {field}=false")

    metadata = fixture.get("base_ledger_metadata")
    if not isinstance(metadata, dict):
        raise AssertionError("15.9 base ledger metadata must be an object")
    if metadata.get("runtime_state_root") != RUNTIME_ROOT or metadata.get("append_only") is not True:
        raise AssertionError("15.9 base ledger metadata root/append-only mismatch")
    if metadata.get("ledger_path_ref") != module.LEDGER_PATH_REF:
        raise AssertionError("15.9 base ledger path ref mismatch")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 6:
        raise AssertionError("15.9 fixture needs accepted and rejected cases")
    if sum(1 for case in cases if case.get("expected_would_claim") is True) != 2:
        raise AssertionError("15.9 fixture must include oldest and explicit accepted claim plans")
    case_ids = {case.get("case_id") for case in cases}
    required_case_ids = {
        "reject_stale_ledger_metadata",
        "reject_stale_readback_projection_with_newer_ledger_metadata",
    }
    missing_case_ids = sorted(required_case_ids - case_ids)
    if missing_case_ids:
        raise AssertionError(f"15.9 fixture missing stale projection/metadata cases: {missing_case_ids}")
    for case in cases:
        if not isinstance(case.get("case_id"), str) or not case["case_id"]:
            raise AssertionError(f"15.9 case has invalid case_id: {case}")
        if case.get("selection_mode") not in ("oldest_queued", "explicit_job_id"):
            raise AssertionError(f"{case['case_id']} has invalid selection mode")
        if case["selection_mode"] == "explicit_job_id" and not isinstance(case.get("explicit_job_id"), str):
            raise AssertionError(f"{case['case_id']} missing explicit job_id")
        if not isinstance(case.get("expected_would_claim"), bool):
            raise AssertionError(f"{case['case_id']} expected_would_claim must be boolean")
        if not isinstance(case.get("expected_blocked_codes"), list):
            raise AssertionError(f"{case['case_id']} expected_blocked_codes must be a list")


def validate_case(
    module: Any,
    readback_module: Any,
    fixture: dict[str, Any],
    base_projection: dict[str, Any],
    case: dict[str, Any],
) -> None:
    projection = copy.deepcopy(base_projection)
    if "projection_mutation" in case:
        projection = mutate_projection(projection, case["projection_mutation"])
    metadata = updated_metadata(fixture, case)
    explicit_job_id = case.get("explicit_job_id") if case["selection_mode"] == "explicit_job_id" else None

    before_projection = copy.deepcopy(projection)
    before_metadata = copy.deepcopy(metadata)
    plan = module.plan_runtime_job_claim(projection, metadata, job_id=explicit_job_id)
    plan_again = module.plan_runtime_job_claim(projection, metadata, job_id=explicit_job_id)

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} claim plan is not deterministic")
    if projection != before_projection:
        raise AssertionError(f"{case['case_id']} mutated readback projection")
    if metadata != before_metadata:
        raise AssertionError(f"{case['case_id']} mutated ledger metadata")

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
    if plan["would_claim"] is not case["expected_would_claim"]:
        raise AssertionError(f"{case['case_id']} would_claim mismatch: {plan}")
    if plan["job_id"] != case["expected_job_id"]:
        raise AssertionError(f"{case['case_id']} job_id mismatch: {plan}")
    if plan["next_ledger_seq"] != case["expected_next_ledger_seq"]:
        raise AssertionError(f"{case['case_id']} next ledger_seq mismatch: {plan}")

    codes = [reason["code"] for reason in plan["blocked_reasons"]]
    if codes != case["expected_blocked_codes"]:
        raise AssertionError(f"{case['case_id']} blocked code mismatch: {codes}")

    if plan["would_claim"]:
        snapshot = plan["snapshot_to_append"]
        if not isinstance(snapshot, dict):
            raise AssertionError(f"{case['case_id']} accepted plan must include snapshot_to_append")
        if snapshot["job_id"] != case["expected_job_id"]:
            raise AssertionError(f"{case['case_id']} snapshot job_id mismatch")
        if snapshot["status"] != "running" or plan["status_on_claim"] != "running":
            raise AssertionError(f"{case['case_id']} accepted claim must transition to running")
        if plan["status_transition"] != {"from": "queued", "to": "running"}:
            raise AssertionError(f"{case['case_id']} status transition mismatch")
        if snapshot["ledger_seq"] != case["expected_next_ledger_seq"]:
            raise AssertionError(f"{case['case_id']} snapshot ledger_seq mismatch")
        if plan["source_ledger_seq"] >= plan["next_ledger_seq"]:
            raise AssertionError(f"{case['case_id']} source seq must precede append seq")
        if not isinstance(plan["claim_token"], str) or not plan["claim_token"].startswith("sha256:"):
            raise AssertionError(f"{case['case_id']} claim token format mismatch")
        if plan["snapshot_hash"] != canonical_hash(snapshot):
            raise AssertionError(f"{case['case_id']} snapshot hash mismatch")
        if module.require_runtime_job_claim_plan(projection, metadata, job_id=explicit_job_id) != plan:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if plan["snapshot_to_append"] is not None or plan["snapshot_hash"] is not None or plan["claim_token"] is not None:
            raise AssertionError(f"{case['case_id']} rejected plan must not expose claim payloads")
        try:
            module.require_runtime_job_claim_plan(projection, metadata, job_id=explicit_job_id)
        except module.RuntimeJobClaimPlanError as exc:
            if exc.plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")

    if case["case_id"] == "claim_oldest_queued_job":
        latest_order = [item["job_id"] for item in base_projection["latest_jobs"] if item["status"] == "queued"]
        if latest_order[:2] != [
            "job_20260710T102000Z_15a9one",
            "job_20260710T102500Z_15a9two",
        ]:
            raise AssertionError(f"15.9 source projection queued order mismatch: {latest_order}")
    if case["case_id"] == "reject_nonqueued_explicit_job":
        details = plan["blocked_reasons"][0]["details"]
        if details["status"] != "succeeded":
            raise AssertionError(f"15.9 nonqueued rejection details mismatch: {details}")
    if case["case_id"] == "reject_stale_readback_projection_with_newer_ledger_metadata":
        details = plan["blocked_reasons"][0]["details"]
        if details != {"current_max_ledger_seq": 5, "projection_max_ledger_seq": 4}:
            raise AssertionError(f"15.9 stale readback projection details mismatch: {details}")


def validate_module_contract(module: Any, readback_module: Any, fixture: dict[str, Any]) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_job_claim_plan.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_job_claim_plan.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_job_claim_plan.RECORD_TYPE mismatch")
    if module.LEDGER_RELATIVE_PATH != "ledger/jobs.jsonl":
        raise AssertionError("15.9 ledger relative path mismatch")

    base_projection = build_projection(readback_module, fixture)
    for case in fixture["cases"]:
        validate_case(module, readback_module, fixture, base_projection, case)

    malformed_projection = module.plan_runtime_job_claim("not-a-projection", fixture["base_ledger_metadata"])
    codes = [reason["code"] for reason in malformed_projection["blocked_reasons"]]
    if codes != ["readback_projection_contract_violation"]:
        raise AssertionError(f"non-object projection must fail deterministically: {codes}")

    malformed_selector = module.plan_runtime_job_claim(base_projection, fixture["base_ledger_metadata"], job_id="")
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
        raise AssertionError(f"15.9 runtime-server fixtures must stay tiny and payload-free: {blocked}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.9: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_claim_plan.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.9 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.9 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_job_claim_plan_under_test")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_under_test_for_claim_plan")
    fixture = load_json(FIXTURE)
    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(module, readback_module, fixture)
    validate_no_runtime_payload_fixtures()
    validate_active_worktree_scope()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.9 validator mutated runtime-server fixtures")
    print("runtime job claim plan validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job claim plan validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
