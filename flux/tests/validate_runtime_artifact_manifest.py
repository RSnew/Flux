#!/usr/bin/env python3
"""Validate Phase 15.14 runtime artifact manifests."""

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

MODULE = ROOT / "flux" / "runtime_artifact_manifest.py"
RESULT_MODULE = ROOT / "flux" / "runtime_invocation_result_capture.py"
BACKEND_MODULE = ROOT / "flux" / "runtime_backend_invocation_plan.py"
CLAIM_MODULE = ROOT / "flux" / "runtime_job_claim_plan.py"
PROMPT_MODULE = ROOT / "flux" / "runtime_prompt_envelope.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
RESULT_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_invocation_result_capture.py"
INVOCATION_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_backend_invocation_plan.py"
DOC = ROOT / "docs" / "runtime-artifact-manifest.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_artifact_manifest.fixture.json"
RESULT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_invocation_result_capture.fixture.json"
INVOCATION_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_backend_invocation_plan.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.14 Runtime Artifact Manifest Contract"
RECORD_TYPE = "runtime_artifact_manifest"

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
    "artifact_writer",
    "artifact_file_creation",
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


def build_result_capture(
    result_module: Any,
    backend_module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    result_validator: Any,
    invocation_validator: Any,
    result_fixture: dict[str, Any],
    invocation_fixture: dict[str, Any],
    job_key: str,
    status: str,
) -> dict[str, Any]:
    invocation_plan = result_validator.build_invocation_plan(
        backend_module,
        claim_module,
        prompt_module,
        readback_module,
        invocation_validator,
        invocation_fixture,
        job_key,
    )
    backend_result = result_validator.backend_result_for_case(
        result_fixture,
        invocation_plan,
        {"status": status},
    )
    capture = result_module.plan_runtime_invocation_result_capture(invocation_plan, backend_result)
    if not capture["would_capture"]:
        raise AssertionError(f"source 15.13 capture is invalid: {capture['blocked_reasons']}")
    return capture


def manifest_for_capture(fixture: dict[str, Any], capture: dict[str, Any]) -> dict[str, Any]:
    metadata = capture["completion_input_metadata"]
    artifact_paths = copy.deepcopy(metadata["artifact_paths"])
    items = []
    for artifact_kind, path_ref in artifact_paths.items():
        if path_ref is None:
            continue
        template = copy.deepcopy(fixture["item_templates"][artifact_kind])
        template["path_ref"] = copy.deepcopy(path_ref)
        items.append(template)
    return {
        "job_id": metadata["job_id"],
        "result_capture_hash": capture["result_capture_hash"],
        "invocation_plan_hash": metadata["invocation_plan_hash"],
        "backend": metadata["backend"],
        "status": metadata["terminal_status"],
        "runtime_state_root": RUNTIME_ROOT,
        "artifact_paths": artifact_paths,
        "items": items,
    }


def item_by_kind(manifest: dict[str, Any], artifact_kind: str) -> dict[str, Any]:
    for item in manifest["items"]:
        if item.get("artifact_kind") == artifact_kind:
            return item
    raise AssertionError(f"manifest missing item kind: {artifact_kind}")


def mutate_manifest(module: Any, manifest: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "result_capture_hash_mismatch":
        manifest["result_capture_hash"] = "sha256:" + "0" * 64
        return
    if mutation == "invocation_plan_hash_mismatch":
        manifest["invocation_plan_hash"] = "sha256:" + "1" * 64
        return
    if mutation == "backend_mismatch":
        manifest["backend"] = "not-the-captured-backend"
        return
    if mutation == "status_mismatch":
        manifest["status"] = "failed"
        return
    if mutation == "artifact_paths_mismatch":
        job_id = manifest["job_id"]
        manifest["artifact_paths"]["log"]["relative_path"] = f"artifacts/{job_id}/alternate.log"
        manifest["artifact_paths"]["log"]["uri"] = f"runtime-state://artifacts/{job_id}/alternate.log"
        return
    if mutation == "missing_manifest_item":
        manifest["items"] = [item for item in manifest["items"] if item["artifact_kind"] != "metrics"]
        return
    if mutation == "extra_manifest_item":
        job_id = manifest["job_id"]
        manifest["items"].append(
            {
                "artifact_kind": "debug_dump",
                "content_type": "application/json",
                "byte_count": 64,
                "sha256": "sha256:" + "d" * 64,
                "created_at": "2026-07-10T11:30:03Z",
                "path_ref": {
                    "kind": "external_runtime_state_ref",
                    "root": RUNTIME_ROOT,
                    "relative_path": f"artifacts/{job_id}/debug.json",
                    "uri": f"runtime-state://artifacts/{job_id}/debug.json",
                    "payload_present_in_repo": False,
                },
            }
        )
        return
    if mutation == "path_ref_root_mismatch":
        item_by_kind(manifest, "log")["path_ref"]["root"] = "/tmp/not-runtime-server"
        return
    if mutation == "path_ref_outside_job":
        ref = item_by_kind(manifest, "log")["path_ref"]
        ref["relative_path"] = "artifacts/job_20260710T000000Z_other/run.log"
        ref["uri"] = "runtime-state://artifacts/job_20260710T000000Z_other/run.log"
        return
    if mutation == "payload_present_in_repo":
        item_by_kind(manifest, "metrics")["path_ref"]["payload_present_in_repo"] = True
        return
    if mutation == "model_payload_suffix":
        job_id = manifest["job_id"]
        ref = item_by_kind(manifest, "log")["path_ref"]
        ref["relative_path"] = f"artifacts/{job_id}/copied_adapter.adpt"
        ref["uri"] = f"runtime-state://artifacts/{job_id}/copied_adapter.adpt"
        return
    if mutation == "invalid_sha256":
        item_by_kind(manifest, "metrics")["sha256"] = "sha256:not-a-digest"
        return
    if mutation == "unbounded_byte_count":
        item_by_kind(manifest, "metrics")["byte_count"] = module.MAX_ARTIFACT_BYTE_COUNT + 1
        return
    if mutation == "total_bytes_exceeded":
        per_item = module.MAX_ARTIFACT_TOTAL_BYTES // len(manifest["items"]) + 1
        for item in manifest["items"]:
            item["byte_count"] = per_item
        return
    if mutation == "invalid_created_at":
        item_by_kind(manifest, "log")["created_at"] = "2026-07-10 11:30:01"
        return
    if mutation == "raw_text_field":
        item_by_kind(manifest, "generated_text")["text"] = "generated response text must stay external"
        return
    raise AssertionError(f"unknown 15.14 manifest mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.13 invocation result capture",
        "artifact metadata validation",
        "`runtime_artifact_manifest`",
        "`would_accept_manifest`",
        "`artifact_manifest_hash`",
        "`artifact_manifest_metadata`",
        "`result_capture_hash`",
        "`invocation_plan_hash`",
        "exact `artifact_paths` accepted by 15.13",
        "artifacts/<job_id>/",
        "`artifact_kind`",
        "`content_type`",
        "bounded `byte_count`",
        "`sha256`",
        "`created_at`",
        "`manifest_entries_mismatch`",
        "`model_or_adapter_payload_ref`",
        "`raw_text_forbidden`",
        "zero artifact files",
        "zero artifact directories",
        "zero external state mutations",
        "no-side-effect",
        "not an artifact writer",
        "backend runner",
        "ledger appender",
        "daemon",
        "GUI",
        "OS shell",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.14 artifact-manifest doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.14 Runtime Artifact Manifest" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.14 artifact manifest contract")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.13 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.14 after 15.13 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.14 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.14 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.14 fixture runtime root mismatch")
    if fixture.get("source_invocation_result_capture_fixture") != (
        "flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json"
    ):
        raise AssertionError("15.14 fixture must reference the 15.13 result-capture fixture")
    if fixture.get("source_backend_invocation_fixture") != (
        "flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json"
    ):
        raise AssertionError("15.14 fixture must reference the 15.12 invocation fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.14 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.14 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.14 scope must keep {field}=false")

    templates = fixture.get("item_templates")
    if not isinstance(templates, dict) or set(templates) != set(module.ARTIFACT_FIELDS):
        raise AssertionError("15.14 fixture must define item templates for each artifact field")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 16:
        raise AssertionError("15.14 fixture needs accepted and rejected manifest cases")
    if sum(1 for case in cases if case.get("expected_would_accept_manifest") is True) != 3:
        raise AssertionError("15.14 fixture must include succeeded, failed, and cancelled accepted manifests")
    required_case_ids = {
        "manifest_flux_mlx_direct_succeeded",
        "manifest_llama_cpp_failed",
        "manifest_flux_mlx_direct_cancelled",
        "reject_manifest_result_capture_hash_mismatch",
        "reject_manifest_invocation_plan_hash_mismatch",
        "reject_manifest_backend_mismatch",
        "reject_manifest_status_mismatch",
        "reject_artifact_paths_mismatch",
        "reject_missing_manifest_item",
        "reject_extra_manifest_item",
        "reject_manifest_path_root_mismatch",
        "reject_manifest_path_outside_job",
        "reject_manifest_payload_present_in_repo",
        "reject_manifest_model_payload_suffix",
        "reject_manifest_invalid_sha256",
        "reject_manifest_unbounded_byte_count",
        "reject_manifest_total_bytes_exceeded",
        "reject_manifest_invalid_created_at",
        "reject_manifest_raw_text_field",
    }
    missing_case_ids = sorted(required_case_ids - {case.get("case_id") for case in cases})
    if missing_case_ids:
        raise AssertionError(f"15.14 fixture missing required cases: {missing_case_ids}")


def validate_case(
    module: Any,
    result_module: Any,
    backend_module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    result_validator: Any,
    invocation_validator: Any,
    fixture: dict[str, Any],
    result_fixture: dict[str, Any],
    invocation_fixture: dict[str, Any],
    case: dict[str, Any],
) -> None:
    capture = build_result_capture(
        result_module,
        backend_module,
        claim_module,
        prompt_module,
        readback_module,
        result_validator,
        invocation_validator,
        result_fixture,
        invocation_fixture,
        case["job_key"],
        case["status"],
    )
    manifest = manifest_for_capture(fixture, capture)
    mutate_manifest(module, manifest, case.get("manifest_mutation"))

    before_capture = copy.deepcopy(capture)
    before_manifest = copy.deepcopy(manifest)
    plan = module.plan_runtime_artifact_manifest(capture, manifest)
    plan_again = module.plan_runtime_artifact_manifest(capture, manifest)

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} manifest plan is not deterministic")
    if capture != before_capture:
        raise AssertionError(f"{case['case_id']} mutated result capture input")
    if manifest != before_manifest:
        raise AssertionError(f"{case['case_id']} mutated manifest input")

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} manifest marker mismatch")
    if plan["task_id"] != TASK_ID or plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} task/root mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} manifest plan must be read-only dry-run")
    if plan["side_effects"] != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError(f"{case['case_id']} side-effect counters mismatch")
    if plan["would_accept_manifest"] is not case["expected_would_accept_manifest"]:
        raise AssertionError(f"{case['case_id']} would_accept_manifest mismatch: {plan['blocked_reasons']}")
    if plan["backend"] != case["expected_backend"]:
        raise AssertionError(f"{case['case_id']} backend mismatch")

    blocked_codes = sorted({reason["code"] for reason in plan["blocked_reasons"]})
    if blocked_codes != sorted(case["expected_blocked_codes"]):
        raise AssertionError(f"{case['case_id']} blocked codes mismatch: {blocked_codes}")

    if plan["would_accept_manifest"]:
        metadata = plan["artifact_manifest_metadata"]
        if not isinstance(metadata, dict):
            raise AssertionError(f"{case['case_id']} accepted manifest missing metadata")
        if plan["artifact_manifest_hash"] != canonical_hash(metadata):
            raise AssertionError(f"{case['case_id']} artifact_manifest_hash mismatch")
        if metadata["job_id"] != capture["job_id"]:
            raise AssertionError(f"{case['case_id']} metadata job mismatch")
        if metadata["result_capture_hash"] != capture["result_capture_hash"]:
            raise AssertionError(f"{case['case_id']} metadata result capture hash mismatch")
        if metadata["invocation_plan_hash"] != capture["invocation_plan_hash"]:
            raise AssertionError(f"{case['case_id']} metadata invocation plan hash mismatch")
        if metadata["backend"] != capture["backend"]:
            raise AssertionError(f"{case['case_id']} metadata backend mismatch")
        if metadata["terminal_status"] != capture["status"]:
            raise AssertionError(f"{case['case_id']} metadata status mismatch")
        if metadata["runtime_state_root"] != RUNTIME_ROOT:
            raise AssertionError(f"{case['case_id']} metadata root mismatch")
        if metadata["artifact_paths"] != capture["completion_input_metadata"]["artifact_paths"]:
            raise AssertionError(f"{case['case_id']} metadata artifact paths mismatch")
        expected_kinds = sorted(
            kind for kind, ref in capture["completion_input_metadata"]["artifact_paths"].items() if ref is not None
        )
        actual_kinds = sorted(item["artifact_kind"] for item in metadata["items"])
        if actual_kinds != expected_kinds:
            raise AssertionError(f"{case['case_id']} manifest item coverage mismatch")
        if metadata["artifact_count"] != len(expected_kinds):
            raise AssertionError(f"{case['case_id']} artifact_count mismatch")
        if metadata["total_byte_count"] != sum(item["byte_count"] for item in metadata["items"]):
            raise AssertionError(f"{case['case_id']} total_byte_count mismatch")
        for item in metadata["items"]:
            expected_ref = capture["completion_input_metadata"]["artifact_paths"][item["artifact_kind"]]
            if item["path_ref"] != expected_ref:
                raise AssertionError(f"{case['case_id']} item path_ref mismatch")
            if Path(item["path_ref"]["relative_path"]).suffix.lower() in MODEL_PAYLOAD_SUFFIXES:
                raise AssertionError(f"{case['case_id']} accepted manifest references model payload suffix")
        required_plan = module.require_runtime_artifact_manifest(capture, manifest)
        if required_plan != plan:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if plan["artifact_manifest_metadata"] is not None or plan["artifact_manifest_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected manifest must not expose accepted metadata")
        try:
            module.require_runtime_artifact_manifest(capture, manifest)
        except module.RuntimeArtifactManifestError as exc:
            if exc.manifest_plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception manifest plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")


def validate_module_contract(
    module: Any,
    result_module: Any,
    backend_module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    result_validator: Any,
    invocation_validator: Any,
    fixture: dict[str, Any],
    result_fixture: dict[str, Any],
    invocation_fixture: dict[str, Any],
) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_artifact_manifest.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_artifact_manifest.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_artifact_manifest.RECORD_TYPE mismatch")

    for case in fixture["cases"]:
        validate_case(
            module,
            result_module,
            backend_module,
            claim_module,
            prompt_module,
            readback_module,
            result_validator,
            invocation_validator,
            fixture,
            result_fixture,
            invocation_fixture,
            case,
        )

    capture = build_result_capture(
        result_module,
        backend_module,
        claim_module,
        prompt_module,
        readback_module,
        result_validator,
        invocation_validator,
        result_fixture,
        invocation_fixture,
        "flux_mlx_running",
        "succeeded",
    )
    manifest = manifest_for_capture(fixture, capture)
    malformed_capture_plan = module.plan_runtime_artifact_manifest("not-a-capture", manifest)
    codes = sorted({reason["code"] for reason in malformed_capture_plan["blocked_reasons"]})
    if "result_capture_contract_violation" not in codes:
        raise AssertionError(f"non-object capture must fail deterministically: {codes}")

    malformed_manifest_plan = module.plan_runtime_artifact_manifest(capture, "not-a-manifest")
    codes = [reason["code"] for reason in malformed_manifest_plan["blocked_reasons"]]
    if codes != ["manifest_invalid"]:
        raise AssertionError(f"non-object manifest must fail deterministically: {codes}")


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
        raise AssertionError(f"15.14 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_no_execution_calls() -> None:
    text = MODULE.read_text(encoding="utf-8")
    matches = sorted({match.group(0) for match in NO_EXECUTION_RE.finditer(text)})
    if matches:
        raise AssertionError(f"15.14 helper must not write, download, load models, or generate: {matches}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.14: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_artifact_manifest.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.14 artifact-manifest validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.14 artifact-manifest validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_artifact_manifest_under_test")
    result_module = load_module(RESULT_MODULE, "runtime_invocation_result_capture_for_artifacts")
    backend_module = load_module(BACKEND_MODULE, "runtime_backend_invocation_plan_for_artifacts")
    claim_module = load_module(CLAIM_MODULE, "runtime_job_claim_plan_for_artifacts")
    prompt_module = load_module(PROMPT_MODULE, "runtime_prompt_envelope_for_artifacts")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_for_artifacts")
    result_validator = load_module(RESULT_VALIDATOR, "runtime_invocation_result_capture_validator_helpers")
    invocation_validator = load_module(INVOCATION_VALIDATOR, "runtime_backend_invocation_validator_helpers_for_artifacts")
    fixture = load_json(FIXTURE)
    result_fixture = load_json(RESULT_FIXTURE)
    invocation_fixture = load_json(INVOCATION_FIXTURE)

    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(
        module,
        result_module,
        backend_module,
        claim_module,
        prompt_module,
        readback_module,
        result_validator,
        invocation_validator,
        fixture,
        result_fixture,
        invocation_fixture,
    )
    validate_no_runtime_payload_fixtures()
    validate_no_execution_calls()
    validate_active_worktree_scope()
    validate_gate_registration()
    if before != fixture_hashes():
        raise AssertionError("15.14 validator mutated runtime-server fixtures")
    print("runtime artifact manifest validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"runtime artifact manifest validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
