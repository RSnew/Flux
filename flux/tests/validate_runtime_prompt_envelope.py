#!/usr/bin/env python3
"""Validate Phase 15.11 runtime prompt envelope plans."""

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

MODULE = ROOT / "flux" / "runtime_prompt_envelope.py"
DOC = ROOT / "docs" / "runtime-prompt-envelope-contract.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_prompt_envelope.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.11 Runtime Prompt Envelope Contract"
RECORD_TYPE = "runtime_prompt_envelope_plan"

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
    "prompt_file_write",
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


def build_job_snapshot(fixture: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    source_path = ROOT / fixture["source_ledger_fixture"]
    base_rows = load_jsonl(source_path)
    job = fixture["jobs"][case["job_key"]]
    row = copy.deepcopy(base_rows[job["source_row"]])
    row["ledger_seq"] = 1
    row["job_id"] = job["job_id"]
    row["created_at"] = job["created_at"]
    row["prompt_hash"] = job["prompt_hash"]
    row["status"] = job["status"]
    row["router_decision"] = copy.deepcopy(row["router_decision"])
    row["router_decision"]["decision_id"] = job["decision_id"]

    mutation = case.get("job_snapshot_mutation")
    if mutation is None:
        return row
    if mutation == "remove_router_decision_id":
        del row["router_decision"]["decision_id"]
        return row
    raise AssertionError(f"unknown 15.11 job snapshot mutation: {mutation}")


def build_prompt_source(fixture: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    source = copy.deepcopy(fixture["prompt_sources"][case["prompt_source_key"]])
    mutation = case.get("prompt_source_mutation")
    if mutation is None:
        return source
    if mutation == "external_root_mismatch":
        source["path_ref"]["root"] = "/tmp/not-runtime-server"
        return source
    if mutation == "external_payload_present_in_repo":
        source["path_ref"]["payload_present_in_repo"] = True
        return source
    if mutation == "unknown_source_type":
        source["source_type"] = "clipboard_magic"
        return source
    raise AssertionError(f"unknown 15.11 prompt source mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "ledger keeps only `prompt_hash`",
        "existing queued or running 15.1 job snapshot",
        "inline tiny test prompts",
        "external runtime-state prompt references",
        "`runtime_prompt_envelope_plan`",
        "`would_materialize`",
        "`prompt_envelope_hash`",
        "`prompt_hash_mismatch`",
        "`prompt_size_exceeded`",
        "`job_status_not_materializable`",
        "`prompt_source_ref_invalid`",
        "`non_external_payload_ref`",
        "zero ledger appends",
        "zero prompt files",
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
        raise AssertionError(f"15.11 prompt envelope doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.11 Runtime Prompt Envelope" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.11 prompt envelope")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.10 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.11 after 15.10 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.11 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.11 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.11 fixture runtime root mismatch")
    if fixture.get("source_ledger_fixture") != "flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl":
        raise AssertionError("15.11 fixture must source the tiny 15.1 ledger fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.11 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.11 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.11 scope must keep {field}=false")

    jobs = fixture.get("jobs")
    if not isinstance(jobs, dict) or len(jobs) < 4:
        raise AssertionError("15.11 fixture must define queued, running, and terminal job snapshots")
    sources = fixture.get("prompt_sources")
    if not isinstance(sources, dict) or len(sources) < 4:
        raise AssertionError("15.11 fixture must define inline and external prompt sources")
    for source_id, source in sources.items():
        if source.get("contains_private_prompt") is not False and source.get("source_type") != "external_runtime_state_ref":
            raise AssertionError(f"15.11 inline fixture prompt must be marked non-private: {source_id}")
        if isinstance(source.get("text"), str) and len(source["text"].encode("utf-8")) > 512:
            raise AssertionError(f"15.11 inline fixture prompt is too large: {source_id}")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 10:
        raise AssertionError("15.11 fixture needs accepted and rejected prompt envelope cases")
    if sum(1 for case in cases if case.get("expected_would_materialize") is True) != 3:
        raise AssertionError("15.11 fixture must include three accepted materialization cases")
    required_case_ids = {
        "materialize_inline_text_queued_job",
        "materialize_inline_bytes_running_job",
        "materialize_external_prompt_ref_running_job",
        "reject_terminal_snapshot",
        "reject_prompt_hash_mismatch",
        "reject_inline_prompt_too_large",
        "reject_external_root_mismatch",
        "reject_external_payload_in_repo",
        "reject_unknown_source_type",
        "reject_malformed_job_snapshot",
    }
    case_ids = {case.get("case_id") for case in cases}
    missing_case_ids = sorted(required_case_ids - case_ids)
    if missing_case_ids:
        raise AssertionError(f"15.11 fixture missing required cases: {missing_case_ids}")


def assert_no_raw_prompt_leak(plan: dict[str, Any], fixture: dict[str, Any]) -> None:
    encoded = json.dumps(plan, ensure_ascii=False, sort_keys=True)
    for source in fixture["prompt_sources"].values():
        text = source.get("text")
        if isinstance(text, str) and text and text in encoded:
            raise AssertionError("15.11 plan output leaked inline prompt text")
        bytes_hex = source.get("bytes_hex")
        if isinstance(bytes_hex, str) and bytes_hex and bytes_hex in encoded:
            raise AssertionError("15.11 plan output leaked inline prompt bytes")


def validate_case(module: Any, fixture: dict[str, Any], case: dict[str, Any]) -> None:
    snapshot = build_job_snapshot(fixture, case)
    source = build_prompt_source(fixture, case)
    snapshot_before = copy.deepcopy(snapshot)
    source_before = copy.deepcopy(source)

    plan = module.plan_runtime_prompt_envelope(snapshot, source, max_prompt_bytes=case["max_prompt_bytes"])
    plan_again = module.plan_runtime_prompt_envelope(snapshot, source, max_prompt_bytes=case["max_prompt_bytes"])

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} prompt envelope plan is not deterministic")
    if snapshot != snapshot_before:
        raise AssertionError(f"{case['case_id']} mutated job snapshot")
    if source != source_before:
        raise AssertionError(f"{case['case_id']} mutated prompt source")
    assert_no_raw_prompt_leak(plan, fixture)

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} plan marker mismatch")
    if plan["task_id"] != TASK_ID or plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} task/root mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} must be read-only dry-run")
    if plan["side_effects"] != fixture["expected_side_effects"]:
        raise AssertionError(f"{case['case_id']} side effects mismatch")
    if plan["would_materialize"] is not case["expected_would_materialize"]:
        raise AssertionError(f"{case['case_id']} would_materialize mismatch: {plan}")
    if plan["job_id"] != case["expected_job_id"]:
        raise AssertionError(f"{case['case_id']} job_id mismatch: {plan}")
    if plan["prompt_source_type"] != case["expected_prompt_source_type"]:
        raise AssertionError(f"{case['case_id']} source type mismatch: {plan}")
    if plan["prompt_byte_length"] != case["expected_prompt_byte_length"]:
        raise AssertionError(f"{case['case_id']} prompt byte length mismatch: {plan}")

    codes = [reason["code"] for reason in plan["blocked_reasons"]]
    if codes != case["expected_blocked_codes"]:
        raise AssertionError(f"{case['case_id']} blocked code mismatch: {codes}")

    if plan["would_materialize"]:
        envelope = plan["prompt_envelope"]
        if not isinstance(envelope, dict):
            raise AssertionError(f"{case['case_id']} accepted plan must include prompt_envelope")
        if plan["prompt_envelope_hash"] != canonical_hash(envelope):
            raise AssertionError(f"{case['case_id']} prompt_envelope_hash mismatch")
        if envelope["job_id"] != snapshot["job_id"] or envelope["prompt_hash"] != snapshot["prompt_hash"]:
            raise AssertionError(f"{case['case_id']} envelope job/hash mismatch")
        if envelope["requested_domains"] != snapshot["requested_domains"]:
            raise AssertionError(f"{case['case_id']} requested_domains binding mismatch")
        if envelope["router_decision_id"] != snapshot["router_decision"]["decision_id"]:
            raise AssertionError(f"{case['case_id']} router decision binding mismatch")
        if envelope["job_status"] not in ("queued", "running"):
            raise AssertionError(f"{case['case_id']} accepted status must be queued or running")
        if envelope["prompt_source"]["source_type"] == "external_runtime_state_ref":
            path_ref = envelope["prompt_source"]["path_ref"]
            if path_ref["root"] != RUNTIME_ROOT or path_ref["payload_present_in_repo"] is not False:
                raise AssertionError(f"{case['case_id']} external prompt ref escaped runtime root")
        required_plan = module.require_runtime_prompt_envelope(
            snapshot,
            source,
            max_prompt_bytes=case["max_prompt_bytes"],
        )
        if required_plan != plan:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if plan["prompt_envelope"] is not None or plan["prompt_envelope_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected plan must not expose prompt envelope payloads")
        try:
            module.require_runtime_prompt_envelope(snapshot, source, max_prompt_bytes=case["max_prompt_bytes"])
        except module.RuntimePromptEnvelopeError as exc:
            if exc.plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")


def validate_module_contract(module: Any, fixture: dict[str, Any]) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_prompt_envelope.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_prompt_envelope.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_prompt_envelope.RECORD_TYPE mismatch")
    if module.MAX_PROMPT_BYTES <= 0 or module.ABSOLUTE_MAX_PROMPT_BYTES < module.MAX_PROMPT_BYTES:
        raise AssertionError("15.11 prompt size bounds are invalid")

    for case in fixture["cases"]:
        validate_case(module, fixture, case)

    non_object_snapshot = module.plan_runtime_prompt_envelope(
        "not-a-job-snapshot",
        fixture["prompt_sources"]["inline_text"],
    )
    codes = [reason["code"] for reason in non_object_snapshot["blocked_reasons"]]
    if codes != ["job_snapshot_contract_violation"]:
        raise AssertionError(f"non-object job snapshot must fail deterministically: {codes}")

    snapshot = build_job_snapshot(fixture, fixture["cases"][0])
    non_object_source = module.plan_runtime_prompt_envelope(snapshot, "not-a-prompt-source")
    codes = [reason["code"] for reason in non_object_source["blocked_reasons"]]
    if codes != ["prompt_source_invalid"]:
        raise AssertionError(f"non-object prompt source must fail deterministically: {codes}")

    invalid_bound = module.plan_runtime_prompt_envelope(
        snapshot,
        fixture["prompt_sources"]["inline_text"],
        max_prompt_bytes=0,
    )
    codes = [reason["code"] for reason in invalid_bound["blocked_reasons"]]
    if codes != ["prompt_size_bound_invalid"]:
        raise AssertionError(f"invalid prompt size bound must fail deterministically: {codes}")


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
        raise AssertionError(f"15.11 runtime-server fixtures must stay tiny and payload-free: {blocked}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.11: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_prompt_envelope.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.11 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.11 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_prompt_envelope_under_test")
    fixture = load_json(FIXTURE)
    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(module, fixture)
    validate_no_runtime_payload_fixtures()
    validate_active_worktree_scope()
    validate_gate_registration()
    after = fixture_hashes()
    if before != after:
        raise AssertionError("15.11 validator mutated runtime-server fixtures")
    print("runtime prompt envelope validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime prompt envelope validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
