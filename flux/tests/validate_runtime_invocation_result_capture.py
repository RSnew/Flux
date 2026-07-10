#!/usr/bin/env python3
"""Validate Phase 15.13 runtime invocation result capture plans."""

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

MODULE = ROOT / "flux" / "runtime_invocation_result_capture.py"
BACKEND_MODULE = ROOT / "flux" / "runtime_backend_invocation_plan.py"
CLAIM_MODULE = ROOT / "flux" / "runtime_job_claim_plan.py"
PROMPT_MODULE = ROOT / "flux" / "runtime_prompt_envelope.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
INVOCATION_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_backend_invocation_plan.py"
DOC = ROOT / "docs" / "runtime-invocation-result-capture.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_invocation_result_capture.fixture.json"
INVOCATION_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_backend_invocation_plan.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.13 Runtime Invocation Result Capture Contract"
RECORD_TYPE = "runtime_invocation_result_capture"

MODEL_PAYLOAD_SUFFIXES = {".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".mlx", ".adpt"}
SCOPE_FALSE_FIELDS = (
    "gui",
    "os_shell",
    "daemon_supervisor",
    "app_runtime",
    "training",
    "downloads",
    "generation",
    "backend_invocation",
    "ledger_append",
    "artifact_directory_creation",
    "external_state_mutation",
    "model_file_copy",
)
OUT_OF_SCOPE_WORKTREE_RE = re.compile(r"(native|fluxos|apps|gui|daemon|supervisor)", re.IGNORECASE)
NO_EXECUTION_RE = re.compile(
    r"write_text|write_bytes|mkdir|rmdir|unlink|rename|replace\(|shutil|"
    r"open\([^)]*,\s*['\"]w|curl|wget|hf_hub_download|snapshot_download|"
    r"from_pretrained|mlx_lm|llama-cli|generate\("
)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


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


def build_invocation_plan(
    backend_module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    invocation_validator: Any,
    invocation_fixture: dict[str, Any],
    job_key: str,
) -> dict[str, Any]:
    claim_plan = invocation_validator.build_claim_plan(claim_module, readback_module, invocation_fixture, job_key)
    job_snapshot = copy.deepcopy(claim_plan["snapshot_to_append"])
    prompt_plan = invocation_validator.build_prompt_plan(prompt_module, invocation_fixture, job_snapshot)
    settings = copy.deepcopy(invocation_fixture["generation_settings"])
    artifact_paths = invocation_validator.artifact_paths(job_snapshot["job_id"])
    plan = backend_module.plan_runtime_backend_invocation(
        job_snapshot,
        claim_plan,
        prompt_plan,
        settings,
        artifact_paths,
    )
    if not plan["would_invoke"]:
        raise AssertionError(f"source 15.12 invocation plan is invalid: {plan['blocked_reasons']}")
    return plan


def mutate_invocation_plan(plan: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "invocation_plan_hash_mismatch":
        plan["invocation_plan_hash"] = "sha256:" + "0" * 64
        return
    raise AssertionError(f"unknown 15.13 invocation-plan mutation: {mutation}")


def backend_result_for_case(fixture: dict[str, Any], invocation_plan: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    status = case["status"]
    template = fixture["backend_result_templates"][status]
    error_key = template["error_key"]
    result = {
        "job_id": invocation_plan["job_id"],
        "invocation_token": invocation_plan["invocation_token"],
        "invocation_plan_hash": invocation_plan["invocation_plan_hash"],
        "backend": invocation_plan["backend"],
        "status": status,
        "timings": copy.deepcopy(template["timings"]),
        "resource_snapshot": copy.deepcopy(template["resource_snapshot"]),
        "artifact_paths": copy.deepcopy(invocation_plan["artifact_paths"]),
        "error": copy.deepcopy(fixture["errors"][error_key]) if error_key is not None else None,
    }
    if status in {"failed", "cancelled"}:
        result["artifact_paths"]["generated_text"] = None
    mutate_backend_result(fixture, result, case.get("backend_result_mutation"))
    return result


def mutate_backend_result(fixture: dict[str, Any], result: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "invocation_token_mismatch":
        result["invocation_token"] = "sha256:" + "1" * 64
        return
    if mutation == "backend_mismatch":
        result["backend"] = "not-the-planned-backend"
        return
    if mutation == "invalid_status":
        result["status"] = "running"
        return
    if mutation == "missing_failed_error":
        result["error"] = None
        return
    if mutation == "missing_log_artifact":
        result["artifact_paths"]["log"] = None
        return
    if mutation == "succeeded_with_error":
        result["error"] = copy.deepcopy(fixture["errors"]["backend_generation_failed"])
        return
    if mutation == "unbounded_timing":
        result["timings"]["total_ms"] = 86_400_001
        return
    if mutation == "negative_resource":
        result["resource_snapshot"]["rss_bytes"] = -1
        return
    if mutation == "artifact_root_mismatch":
        result["artifact_paths"]["log"]["root"] = "/tmp/not-runtime-server"
        return
    if mutation == "artifact_payload_present_in_repo":
        result["artifact_paths"]["metrics"]["payload_present_in_repo"] = True
        return
    if mutation == "artifact_outside_job":
        result["artifact_paths"]["metrics"]["relative_path"] = "artifacts/job_20260710T000000Z_other/metrics.json"
        result["artifact_paths"]["metrics"]["uri"] = "runtime-state://artifacts/job_20260710T000000Z_other/metrics.json"
        return
    if mutation == "artifact_path_not_planned":
        job_id = result["job_id"]
        result["artifact_paths"]["log"]["relative_path"] = f"artifacts/{job_id}/alternate.log"
        result["artifact_paths"]["log"]["uri"] = f"runtime-state://artifacts/{job_id}/alternate.log"
        return
    if mutation == "raw_generated_text_field":
        result["output_text"] = "metadata-must-use-artifact-ref"
        return
    raise AssertionError(f"unknown 15.13 backend-result mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.12 backend invocation plan",
        "15.10 completion plan",
        "`runtime_invocation_result_capture`",
        "`would_capture`",
        "`result_capture_hash`",
        "`result_capture_token`",
        "`completion_input_metadata`",
        "`succeeded`",
        "`failed`",
        "`cancelled`",
        "`invocation_plan_hash_mismatch`",
        "`result_invocation_mismatch`",
        "`raw_text_forbidden`",
        "`artifact_path_mismatch`",
        "artifacts/<job_id>/",
        "zero backend invocations",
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
        raise AssertionError(f"15.13 result-capture doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.13 Runtime Invocation Result Capture" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.13 result capture contract")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.12 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.13 after 15.12 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.13 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.13 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.13 fixture runtime root mismatch")
    if fixture.get("source_backend_invocation_fixture") != "flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json":
        raise AssertionError("15.13 fixture must reference the 15.12 invocation fixture")
    if fixture.get("source_completion_fixture") != "flux/tests/fixtures/runtime_server/job_completion_plan.fixture.json":
        raise AssertionError("15.13 fixture must reference the 15.10 completion fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.13 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.13 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.13 scope must keep {field}=false")

    templates = fixture.get("backend_result_templates")
    if not isinstance(templates, dict) or set(templates) != {"succeeded", "failed", "cancelled"}:
        raise AssertionError("15.13 fixture must define terminal result templates")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 12:
        raise AssertionError("15.13 fixture needs accepted and rejected result-capture cases")
    if sum(1 for case in cases if case.get("expected_would_capture") is True) != 3:
        raise AssertionError("15.13 fixture must include succeeded, failed, and cancelled accepted captures")
    required_case_ids = {
        "capture_flux_mlx_direct_succeeded",
        "capture_llama_cpp_failed",
        "capture_flux_mlx_direct_cancelled",
        "reject_invocation_plan_hash_mismatch",
        "reject_invocation_token_mismatch",
        "reject_backend_mismatch",
        "reject_invalid_terminal_status",
        "reject_missing_failed_error",
        "reject_missing_failed_log_artifact",
        "reject_succeeded_with_error",
        "reject_unbounded_timing",
        "reject_negative_resource",
        "reject_artifact_root_mismatch",
        "reject_artifact_payload_in_repo",
        "reject_artifact_outside_job",
        "reject_artifact_not_planned",
        "reject_raw_generated_text_field",
    }
    missing_case_ids = sorted(required_case_ids - {case.get("case_id") for case in cases})
    if missing_case_ids:
        raise AssertionError(f"15.13 fixture missing required cases: {missing_case_ids}")


def validate_case(
    module: Any,
    backend_module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    invocation_validator: Any,
    fixture: dict[str, Any],
    invocation_fixture: dict[str, Any],
    case: dict[str, Any],
) -> None:
    invocation_plan = build_invocation_plan(
        backend_module,
        claim_module,
        prompt_module,
        readback_module,
        invocation_validator,
        invocation_fixture,
        case["job_key"],
    )
    mutate_invocation_plan(invocation_plan, case.get("invocation_plan_mutation"))
    backend_result = backend_result_for_case(fixture, invocation_plan, case)

    before_plan = copy.deepcopy(invocation_plan)
    before_result = copy.deepcopy(backend_result)
    capture = module.plan_runtime_invocation_result_capture(invocation_plan, backend_result)
    capture_again = module.plan_runtime_invocation_result_capture(invocation_plan, backend_result)

    if capture != capture_again:
        raise AssertionError(f"{case['case_id']} capture is not deterministic")
    if invocation_plan != before_plan:
        raise AssertionError(f"{case['case_id']} mutated invocation plan input")
    if backend_result != before_result:
        raise AssertionError(f"{case['case_id']} mutated backend result input")

    if capture["schema_version"] != 1 or capture["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} capture marker mismatch")
    if capture["task_id"] != TASK_ID or capture["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} task/root mismatch")
    if capture["read_only"] is not True or capture["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} capture must be read-only dry-run")
    if capture["side_effects"] != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError(f"{case['case_id']} side-effect counters mismatch")
    if capture["would_capture"] is not case["expected_would_capture"]:
        raise AssertionError(f"{case['case_id']} would_capture mismatch: {capture['blocked_reasons']}")
    if capture["backend"] != case["expected_backend"]:
        raise AssertionError(f"{case['case_id']} backend mismatch")

    blocked_codes = sorted({reason["code"] for reason in capture["blocked_reasons"]})
    if blocked_codes != sorted(case["expected_blocked_codes"]):
        raise AssertionError(f"{case['case_id']} blocked codes mismatch: {blocked_codes}")

    if capture["would_capture"]:
        metadata = capture["completion_input_metadata"]
        if not isinstance(metadata, dict):
            raise AssertionError(f"{case['case_id']} accepted capture missing completion metadata")
        if capture["result_capture_hash"] != canonical_hash(metadata):
            raise AssertionError(f"{case['case_id']} result_capture_hash mismatch")
        expected_token = canonical_hash(
            {
                "job_id": metadata["job_id"],
                "invocation_token": metadata["invocation_token"],
                "invocation_plan_hash": metadata["invocation_plan_hash"],
                "backend": metadata["backend"],
                "status": metadata["terminal_status"],
                "result_capture_hash": capture["result_capture_hash"],
                "runtime_state_root": RUNTIME_ROOT,
            }
        )
        if capture["result_capture_token"] != expected_token:
            raise AssertionError(f"{case['case_id']} result_capture_token mismatch")
        if metadata["completion_task_id"] != module.COMPLETION_TASK_ID:
            raise AssertionError(f"{case['case_id']} completion task binding mismatch")
        if metadata["job_id"] != backend_result["job_id"]:
            raise AssertionError(f"{case['case_id']} completion metadata job mismatch")
        if metadata["terminal_status"] != backend_result["status"]:
            raise AssertionError(f"{case['case_id']} completion metadata status mismatch")
        if metadata["timings"] != backend_result["timings"]:
            raise AssertionError(f"{case['case_id']} completion metadata timings mismatch")
        if metadata["resource_snapshot"] != backend_result["resource_snapshot"]:
            raise AssertionError(f"{case['case_id']} completion metadata resource mismatch")
        if metadata["artifact_paths"] != backend_result["artifact_paths"]:
            raise AssertionError(f"{case['case_id']} completion metadata artifacts mismatch")
        if metadata["error"] != backend_result["error"]:
            raise AssertionError(f"{case['case_id']} completion metadata error mismatch")
        if any(field in metadata for field in module.FORBIDDEN_RESULT_TEXT_FIELDS):
            raise AssertionError(f"{case['case_id']} leaked raw text fields into completion metadata")
        if metadata["terminal_status"] == "succeeded" and metadata["error"] is not None:
            raise AssertionError(f"{case['case_id']} succeeded capture must keep error null")
        if metadata["terminal_status"] == "failed" and not isinstance(metadata["error"], dict):
            raise AssertionError(f"{case['case_id']} failed capture must include structured error")
        required_capture = module.require_runtime_invocation_result_capture(invocation_plan, backend_result)
        if required_capture != capture:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if (
            capture["completion_input_metadata"] is not None
            or capture["result_capture_hash"] is not None
            or capture["result_capture_token"] is not None
        ):
            raise AssertionError(f"{case['case_id']} rejected capture must not expose completion metadata")
        try:
            module.require_runtime_invocation_result_capture(invocation_plan, backend_result)
        except module.RuntimeInvocationResultCaptureError as exc:
            if exc.capture["blocked_reasons"] != capture["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception capture mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")


def validate_module_contract(
    module: Any,
    backend_module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    invocation_validator: Any,
    fixture: dict[str, Any],
    invocation_fixture: dict[str, Any],
) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_invocation_result_capture.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_invocation_result_capture.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_invocation_result_capture.RECORD_TYPE mismatch")

    for case in fixture["cases"]:
        validate_case(
            module,
            backend_module,
            claim_module,
            prompt_module,
            readback_module,
            invocation_validator,
            fixture,
            invocation_fixture,
            case,
        )

    malformed_plan = module.plan_runtime_invocation_result_capture(
        "not-a-plan",
        {
            "job_id": "job_20260710T112000Z_15a12mlx",
            "invocation_token": "sha256:" + "0" * 64,
            "invocation_plan_hash": "sha256:" + "0" * 64,
            "backend": "flux-mlx-direct",
            "status": "succeeded",
            "timings": fixture["backend_result_templates"]["succeeded"]["timings"],
            "resource_snapshot": fixture["backend_result_templates"]["succeeded"]["resource_snapshot"],
            "artifact_paths": {"generated_text": None, "log": None, "metrics": None},
            "error": None,
        },
    )
    codes = sorted({reason["code"] for reason in malformed_plan["blocked_reasons"]})
    if "invocation_plan_contract_violation" not in codes:
        raise AssertionError(f"non-object invocation plan must fail deterministically: {codes}")

    malformed_result = module.plan_runtime_invocation_result_capture(
        build_invocation_plan(
            backend_module,
            claim_module,
            prompt_module,
            readback_module,
            invocation_validator,
            invocation_fixture,
            "flux_mlx_running",
        ),
        "not-a-result",
    )
    codes = [reason["code"] for reason in malformed_result["blocked_reasons"]]
    if codes != ["backend_result_invalid"]:
        raise AssertionError(f"non-object backend result must fail deterministically: {codes}")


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
        raise AssertionError(f"15.13 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_no_execution_calls() -> None:
    text = MODULE.read_text(encoding="utf-8")
    matches = sorted({match.group(0) for match in NO_EXECUTION_RE.finditer(text)})
    if matches:
        raise AssertionError(f"15.13 helper must not write, download, load models, or generate: {matches}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.13: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_invocation_result_capture.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.13 result-capture validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.13 result-capture validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_invocation_result_capture_under_test")
    backend_module = load_module(BACKEND_MODULE, "runtime_backend_invocation_plan_for_result_capture")
    claim_module = load_module(CLAIM_MODULE, "runtime_job_claim_plan_for_result_capture")
    prompt_module = load_module(PROMPT_MODULE, "runtime_prompt_envelope_for_result_capture")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_for_result_capture")
    invocation_validator = load_module(INVOCATION_VALIDATOR, "runtime_backend_invocation_validator_helpers")
    fixture = load_json(FIXTURE)
    invocation_fixture = load_json(INVOCATION_FIXTURE)

    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(
        module,
        backend_module,
        claim_module,
        prompt_module,
        readback_module,
        invocation_validator,
        fixture,
        invocation_fixture,
    )
    validate_no_runtime_payload_fixtures()
    validate_no_execution_calls()
    validate_active_worktree_scope()
    validate_gate_registration()
    if before != fixture_hashes():
        raise AssertionError("15.13 validator mutated runtime-server fixtures")
    print("runtime invocation result capture validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"runtime invocation result capture validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
