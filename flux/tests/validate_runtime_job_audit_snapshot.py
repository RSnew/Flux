#!/usr/bin/env python3
"""Validate Phase 15.15 runtime job audit snapshots."""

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

MODULE = ROOT / "flux" / "runtime_job_audit_snapshot.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
COMPLETION_MODULE = ROOT / "flux" / "runtime_job_completion_plan.py"
PROMPT_MODULE = ROOT / "flux" / "runtime_prompt_envelope.py"
BACKEND_MODULE = ROOT / "flux" / "runtime_backend_invocation_plan.py"
CLAIM_MODULE = ROOT / "flux" / "runtime_job_claim_plan.py"
RESULT_MODULE = ROOT / "flux" / "runtime_invocation_result_capture.py"
ARTIFACT_MODULE = ROOT / "flux" / "runtime_artifact_manifest.py"
INVOCATION_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_backend_invocation_plan.py"
RESULT_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_invocation_result_capture.py"
ARTIFACT_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_artifact_manifest.py"
DOC = ROOT / "docs" / "runtime-job-audit-snapshot.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_audit_snapshot.fixture.json"
INVOCATION_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_backend_invocation_plan.fixture.json"
RESULT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_invocation_result_capture.fixture.json"
ARTIFACT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_artifact_manifest.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.15 Runtime Job Audit Snapshot Contract"
RECORD_TYPE = "runtime_job_audit_snapshot"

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
    "artifact_reader",
    "ledger_append",
    "artifact_file_open",
    "artifact_file_read",
    "artifact_file_creation",
    "artifact_directory_creation",
    "external_state_mutation",
    "prompt_body_read",
    "model_weight_load",
    "adapter_payload_load",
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


def completion_plan_hash(completion_plan: dict[str, Any]) -> str:
    metadata = {
        "record_type": completion_plan.get("record_type"),
        "task_id": completion_plan.get("task_id"),
        "runtime_state_root": RUNTIME_ROOT,
        "job_id": completion_plan.get("job_id"),
        "source_ledger_seq": completion_plan.get("source_ledger_seq"),
        "next_ledger_seq": completion_plan.get("next_ledger_seq"),
        "status_transition": copy.deepcopy(completion_plan.get("status_transition")),
        "completion_token": completion_plan.get("completion_token"),
        "snapshot_hash": completion_plan.get("snapshot_hash"),
        "snapshot_to_append": copy.deepcopy(completion_plan.get("snapshot_to_append")),
    }
    return canonical_hash(metadata)


def ledger_metadata(claim_module: Any, running_snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "runtime_state_root": RUNTIME_ROOT,
        "append_only": True,
        "current_max_ledger_seq": running_snapshot["ledger_seq"],
        "known_job_ids": [running_snapshot["job_id"]],
        "ledger_path_ref": copy.deepcopy(claim_module.LEDGER_PATH_REF),
    }


def build_chain(
    readback_module: Any,
    completion_module: Any,
    prompt_module: Any,
    backend_module: Any,
    claim_module: Any,
    result_module: Any,
    artifact_module: Any,
    invocation_validator: Any,
    result_validator: Any,
    artifact_validator: Any,
    invocation_fixture: dict[str, Any],
    result_fixture: dict[str, Any],
    artifact_fixture: dict[str, Any],
    *,
    job_key: str,
    status: str,
) -> dict[str, Any]:
    claim_plan = invocation_validator.build_claim_plan(claim_module, readback_module, invocation_fixture, job_key)
    running_snapshot = copy.deepcopy(claim_plan["snapshot_to_append"])
    prompt_plan = invocation_validator.build_prompt_plan(prompt_module, invocation_fixture, running_snapshot)
    settings = copy.deepcopy(invocation_fixture["generation_settings"])
    planned_artifacts = invocation_validator.artifact_paths(running_snapshot["job_id"])
    invocation_plan = backend_module.plan_runtime_backend_invocation(
        running_snapshot,
        claim_plan,
        prompt_plan,
        settings,
        planned_artifacts,
    )
    if not invocation_plan["would_invoke"]:
        raise AssertionError(f"source 15.12 invocation plan is invalid: {invocation_plan['blocked_reasons']}")

    backend_result = result_validator.backend_result_for_case(result_fixture, invocation_plan, {"status": status})
    result_capture = result_module.plan_runtime_invocation_result_capture(invocation_plan, backend_result)
    if not result_capture["would_capture"]:
        raise AssertionError(f"source 15.13 capture is invalid: {result_capture['blocked_reasons']}")

    manifest = artifact_validator.manifest_for_capture(artifact_fixture, result_capture)
    artifact_manifest = artifact_module.plan_runtime_artifact_manifest(result_capture, manifest)
    if not artifact_manifest["would_accept_manifest"]:
        raise AssertionError(f"source 15.14 manifest is invalid: {artifact_manifest['blocked_reasons']}")

    completion_metadata = result_capture["completion_input_metadata"]
    pre_projection = readback_module.project_runtime_job_ledger([running_snapshot])
    if pre_projection["blocked_reasons"]:
        raise AssertionError(f"source pre-completion projection is invalid: {pre_projection['blocked_reasons']}")
    completion_plan = completion_module.plan_runtime_job_completion(
        pre_projection,
        ledger_metadata(claim_module, running_snapshot),
        job_id=running_snapshot["job_id"],
        terminal_status=status,
        timings=completion_metadata["timings"],
        resource_snapshot=completion_metadata["resource_snapshot"],
        artifact_paths=completion_metadata["artifact_paths"],
        error=completion_metadata["error"],
    )
    if not completion_plan["would_complete"]:
        raise AssertionError(f"source 15.10 completion plan is invalid: {completion_plan['blocked_reasons']}")

    terminal_snapshot = copy.deepcopy(completion_plan["snapshot_to_append"])
    final_projection = readback_module.project_runtime_job_ledger([running_snapshot, terminal_snapshot])
    if final_projection["blocked_reasons"]:
        raise AssertionError(f"source final projection is invalid: {final_projection['blocked_reasons']}")

    audit_snapshot = audit_snapshot_for_chain(completion_plan, prompt_plan, invocation_plan, result_capture, artifact_manifest)
    return {
        "running_snapshot": running_snapshot,
        "terminal_snapshot": terminal_snapshot,
        "readback_projection": final_projection,
        "completion_plan": completion_plan,
        "prompt_envelope_plan": prompt_plan,
        "backend_invocation_plan": invocation_plan,
        "result_capture": result_capture,
        "artifact_manifest_plan": artifact_manifest,
        "audit_snapshot": audit_snapshot,
    }


def audit_snapshot_for_chain(
    completion_plan: dict[str, Any],
    prompt_plan: dict[str, Any],
    invocation_plan: dict[str, Any],
    result_capture: dict[str, Any],
    artifact_manifest: dict[str, Any],
) -> dict[str, Any]:
    snapshot = completion_plan["snapshot_to_append"]
    return {
        "job_id": snapshot["job_id"],
        "ledger_seq": snapshot["ledger_seq"],
        "prompt_hash": snapshot["prompt_hash"],
        "requested_domains": copy.deepcopy(snapshot["requested_domains"]),
        "router_decision": copy.deepcopy(snapshot["router_decision"]),
        "adapter_ids": copy.deepcopy(snapshot["adapter_ids"]),
        "backend": snapshot["backend"],
        "base_model_id": snapshot["base_model_id"],
        "base_model_path_ref": copy.deepcopy(snapshot["base_model_path_ref"]),
        "cache_policy": copy.deepcopy(snapshot["cache_policy"]),
        "status": snapshot["status"],
        "runtime_state_root": RUNTIME_ROOT,
        "timings": copy.deepcopy(snapshot["timings"]),
        "resource_snapshot": copy.deepcopy(snapshot["resource_snapshot"]),
        "artifact_paths": copy.deepcopy(snapshot["artifact_paths"]),
        "claim_token": invocation_plan["claim_token"],
        "completion_plan_hash": completion_plan_hash(completion_plan),
        "prompt_envelope_hash": prompt_plan["prompt_envelope_hash"],
        "invocation_plan_hash": invocation_plan["invocation_plan_hash"],
        "result_capture_hash": result_capture["result_capture_hash"],
        "artifact_manifest_hash": artifact_manifest["artifact_manifest_hash"],
        "artifact_manifest_metadata": copy.deepcopy(artifact_manifest["artifact_manifest_metadata"]),
    }


def mutate_chain(readback_module: Any, chain: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "readback_missing_terminal_snapshot":
        chain["readback_projection"] = readback_module.project_runtime_job_ledger([chain["running_snapshot"]])
        return
    if mutation == "completion_snapshot_mismatch":
        chain["completion_plan"]["snapshot_to_append"]["ledger_seq"] += 10
        return
    raise AssertionError(f"unknown 15.15 chain mutation: {mutation}")


def mutate_audit_snapshot(audit: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "job_id_mismatch":
        audit["job_id"] = "job_20260710T235959Z_15a15other"
        return
    if mutation == "completion_plan_hash_mismatch":
        audit["completion_plan_hash"] = "sha256:" + "0" * 64
        return
    if mutation == "claim_token_mismatch":
        audit["claim_token"] = "sha256:" + "1" * 64
        return
    if mutation == "prompt_envelope_hash_mismatch":
        audit["prompt_envelope_hash"] = "sha256:" + "2" * 64
        return
    if mutation == "invocation_plan_hash_mismatch":
        audit["invocation_plan_hash"] = "sha256:" + "3" * 64
        return
    if mutation == "result_capture_hash_mismatch":
        audit["result_capture_hash"] = "sha256:" + "4" * 64
        return
    if mutation == "artifact_manifest_hash_mismatch":
        audit["artifact_manifest_hash"] = "sha256:" + "5" * 64
        return
    if mutation == "backend_mismatch":
        audit["backend"] = "not-the-audited-backend"
        return
    if mutation == "adapter_ids_mismatch":
        audit["adapter_ids"] = [*audit["adapter_ids"], "unexpected_adapter"]
        return
    if mutation == "base_model_payload_present_in_repo":
        audit["base_model_path_ref"]["payload_present_in_repo"] = True
        return
    if mutation == "artifact_ref_outside_job":
        audit["artifact_paths"]["log"]["relative_path"] = "artifacts/job_20260710T235959Z_other/run.log"
        audit["artifact_paths"]["log"]["uri"] = "runtime-state://artifacts/job_20260710T235959Z_other/run.log"
        return
    if mutation == "artifact_model_payload_suffix":
        job_id = audit["job_id"]
        audit["artifact_paths"]["log"]["relative_path"] = f"artifacts/{job_id}/copied-model.gguf"
        audit["artifact_paths"]["log"]["uri"] = f"runtime-state://artifacts/{job_id}/copied-model.gguf"
        return
    if mutation == "raw_text_field":
        audit["prompt_text"] = "raw prompt text must not enter audit snapshots"
        return
    raise AssertionError(f"unknown 15.15 audit mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.1 append-only ledger contract",
        "15.8 readback projection",
        "15.10 completion plan",
        "15.11 prompt envelope",
        "15.12 backend invocation plan",
        "15.13 invocation result capture",
        "15.14 artifact manifest",
        "`runtime_job_audit_snapshot`",
        "`would_accept_snapshot`",
        "`audit_snapshot_hash`",
        "`snapshot_metadata`",
        "`claim_token`",
        "`completion_plan_hash`",
        "`prompt_envelope_hash`",
        "`invocation_plan_hash`",
        "`result_capture_hash`",
        "`artifact_manifest_hash`",
        "artifacts/<job_id>/",
        "`readback_terminal_snapshot_mismatch`",
        "`completion_plan_hash_mismatch`",
        "`artifact_manifest_hash_mismatch`",
        "`raw_text_forbidden`",
        "zero artifact files opened",
        "zero artifact files read",
        "zero model weights loaded",
        "zero adapter payloads loaded",
        "no-side-effect",
        "not a backend runner",
        "artifact reader",
        "ledger appender",
        "daemon",
        "GUI",
        "OS shell",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.15 audit-snapshot doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.15 Runtime Job Audit Snapshot" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.15 audit snapshot contract")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.14 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.15 after 15.14 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.15 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.15 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.15 fixture runtime root mismatch")
    if fixture.get("source_backend_invocation_fixture") != (
        "flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json"
    ):
        raise AssertionError("15.15 fixture must reference the 15.12 invocation fixture")
    if fixture.get("source_invocation_result_capture_fixture") != (
        "flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json"
    ):
        raise AssertionError("15.15 fixture must reference the 15.13 result-capture fixture")
    if fixture.get("source_artifact_manifest_fixture") != (
        "flux/tests/fixtures/runtime_server/job_artifact_manifest.fixture.json"
    ):
        raise AssertionError("15.15 fixture must reference the 15.14 artifact-manifest fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.15 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.15 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.15 scope must keep {field}=false")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 16:
        raise AssertionError("15.15 fixture needs accepted and rejected audit cases")
    if sum(1 for case in cases if case.get("expected_would_accept_snapshot") is True) != 3:
        raise AssertionError("15.15 fixture must include succeeded, failed, and cancelled accepted audits")
    required_case_ids = {
        "audit_flux_mlx_direct_succeeded",
        "audit_llama_cpp_failed",
        "audit_flux_mlx_direct_cancelled",
        "reject_audit_job_id_mismatch",
        "reject_readback_missing_terminal_snapshot",
        "reject_completion_snapshot_mismatch",
        "reject_completion_plan_hash_mismatch",
        "reject_claim_token_mismatch",
        "reject_prompt_envelope_hash_mismatch",
        "reject_invocation_plan_hash_mismatch",
        "reject_result_capture_hash_mismatch",
        "reject_artifact_manifest_hash_mismatch",
        "reject_backend_mismatch",
        "reject_adapter_ids_mismatch",
        "reject_base_model_payload_present_in_repo",
        "reject_artifact_ref_outside_job",
        "reject_artifact_model_payload_suffix",
        "reject_raw_text_field",
    }
    missing_case_ids = sorted(required_case_ids - {case.get("case_id") for case in cases})
    if missing_case_ids:
        raise AssertionError(f"15.15 fixture missing required cases: {missing_case_ids}")


def validate_case(
    module: Any,
    readback_module: Any,
    completion_module: Any,
    prompt_module: Any,
    backend_module: Any,
    claim_module: Any,
    result_module: Any,
    artifact_module: Any,
    invocation_validator: Any,
    result_validator: Any,
    artifact_validator: Any,
    invocation_fixture: dict[str, Any],
    result_fixture: dict[str, Any],
    artifact_fixture: dict[str, Any],
    case: dict[str, Any],
) -> None:
    chain = build_chain(
        readback_module,
        completion_module,
        prompt_module,
        backend_module,
        claim_module,
        result_module,
        artifact_module,
        invocation_validator,
        result_validator,
        artifact_validator,
        invocation_fixture,
        result_fixture,
        artifact_fixture,
        job_key=case["job_key"],
        status=case["status"],
    )
    mutate_chain(readback_module, chain, case.get("chain_mutation"))
    mutate_audit_snapshot(chain["audit_snapshot"], case.get("audit_mutation"))

    inputs_before = copy.deepcopy(chain)
    plan = module.plan_runtime_job_audit_snapshot(
        chain["terminal_snapshot"],
        chain["readback_projection"],
        chain["completion_plan"],
        chain["prompt_envelope_plan"],
        chain["backend_invocation_plan"],
        chain["result_capture"],
        chain["artifact_manifest_plan"],
        chain["audit_snapshot"],
    )
    plan_again = module.plan_runtime_job_audit_snapshot(
        chain["terminal_snapshot"],
        chain["readback_projection"],
        chain["completion_plan"],
        chain["prompt_envelope_plan"],
        chain["backend_invocation_plan"],
        chain["result_capture"],
        chain["artifact_manifest_plan"],
        chain["audit_snapshot"],
    )

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} audit plan is not deterministic")
    if chain != inputs_before:
        raise AssertionError(f"{case['case_id']} mutated audit inputs")

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} audit marker mismatch")
    if plan["task_id"] != TASK_ID or plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} task/root mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} audit plan must be read-only dry-run")
    if plan["side_effects"] != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError(f"{case['case_id']} side-effect counters mismatch")
    if plan["would_accept_snapshot"] is not case["expected_would_accept_snapshot"]:
        raise AssertionError(f"{case['case_id']} would_accept_snapshot mismatch: {plan['blocked_reasons']}")
    if plan["backend"] != case["expected_backend"]:
        raise AssertionError(f"{case['case_id']} backend mismatch")

    blocked_codes = sorted({reason["code"] for reason in plan["blocked_reasons"]})
    if blocked_codes != sorted(case["expected_blocked_codes"]):
        raise AssertionError(f"{case['case_id']} blocked codes mismatch: {blocked_codes}")

    if plan["would_accept_snapshot"]:
        metadata = plan["snapshot_metadata"]
        if not isinstance(metadata, dict):
            raise AssertionError(f"{case['case_id']} accepted audit missing snapshot_metadata")
        if plan["audit_snapshot_hash"] != canonical_hash(metadata):
            raise AssertionError(f"{case['case_id']} audit_snapshot_hash mismatch")
        if metadata["job_id"] != chain["terminal_snapshot"]["job_id"]:
            raise AssertionError(f"{case['case_id']} metadata job mismatch")
        if metadata["ledger_seq"] != chain["terminal_snapshot"]["ledger_seq"]:
            raise AssertionError(f"{case['case_id']} metadata ledger_seq mismatch")
        if metadata["prompt_hash"] != chain["terminal_snapshot"]["prompt_hash"]:
            raise AssertionError(f"{case['case_id']} metadata prompt_hash mismatch")
        if metadata["terminal_status"] != chain["terminal_snapshot"]["status"]:
            raise AssertionError(f"{case['case_id']} metadata status mismatch")
        if metadata["timings"] != chain["terminal_snapshot"]["timings"]:
            raise AssertionError(f"{case['case_id']} metadata timings mismatch")
        if metadata["resource_snapshot"] != chain["terminal_snapshot"]["resource_snapshot"]:
            raise AssertionError(f"{case['case_id']} metadata resource mismatch")
        if metadata["artifact_paths"] != chain["terminal_snapshot"]["artifact_paths"]:
            raise AssertionError(f"{case['case_id']} metadata artifact paths mismatch")
        hashes = metadata["chain_hashes"]
        expected_hashes = {
            "claim_token": chain["backend_invocation_plan"]["claim_token"],
            "completion_plan_hash": completion_plan_hash(chain["completion_plan"]),
            "prompt_envelope_hash": chain["prompt_envelope_plan"]["prompt_envelope_hash"],
            "invocation_plan_hash": chain["backend_invocation_plan"]["invocation_plan_hash"],
            "result_capture_hash": chain["result_capture"]["result_capture_hash"],
            "artifact_manifest_hash": chain["artifact_manifest_plan"]["artifact_manifest_hash"],
        }
        if hashes != expected_hashes:
            raise AssertionError(f"{case['case_id']} chain hashes mismatch")
        if metadata["artifact_manifest_metadata"] != chain["artifact_manifest_plan"]["artifact_manifest_metadata"]:
            raise AssertionError(f"{case['case_id']} artifact manifest metadata mismatch")
        if any(field in json.dumps(metadata, ensure_ascii=False) for field in ("raw prompt text", "generated response text")):
            raise AssertionError(f"{case['case_id']} leaked raw text into metadata")
        required_plan = module.require_runtime_job_audit_snapshot(
            chain["terminal_snapshot"],
            chain["readback_projection"],
            chain["completion_plan"],
            chain["prompt_envelope_plan"],
            chain["backend_invocation_plan"],
            chain["result_capture"],
            chain["artifact_manifest_plan"],
            chain["audit_snapshot"],
        )
        if required_plan != plan:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if plan["snapshot_metadata"] is not None or plan["audit_snapshot_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected audit must not expose accepted metadata")
        try:
            module.require_runtime_job_audit_snapshot(
                chain["terminal_snapshot"],
                chain["readback_projection"],
                chain["completion_plan"],
                chain["prompt_envelope_plan"],
                chain["backend_invocation_plan"],
                chain["result_capture"],
                chain["artifact_manifest_plan"],
                chain["audit_snapshot"],
            )
        except module.RuntimeJobAuditSnapshotError as exc:
            if exc.audit_plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception audit plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")


def validate_module_contract(
    module: Any,
    readback_module: Any,
    completion_module: Any,
    prompt_module: Any,
    backend_module: Any,
    claim_module: Any,
    result_module: Any,
    artifact_module: Any,
    invocation_validator: Any,
    result_validator: Any,
    artifact_validator: Any,
    fixture: dict[str, Any],
    invocation_fixture: dict[str, Any],
    result_fixture: dict[str, Any],
    artifact_fixture: dict[str, Any],
) -> None:
    if module.RUNTIME_ROOT != RUNTIME_ROOT:
        raise AssertionError("runtime_job_audit_snapshot.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_job_audit_snapshot.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_job_audit_snapshot.RECORD_TYPE mismatch")

    for case in fixture["cases"]:
        validate_case(
            module,
            readback_module,
            completion_module,
            prompt_module,
            backend_module,
            claim_module,
            result_module,
            artifact_module,
            invocation_validator,
            result_validator,
            artifact_validator,
            invocation_fixture,
            result_fixture,
            artifact_fixture,
            case,
        )

    chain = build_chain(
        readback_module,
        completion_module,
        prompt_module,
        backend_module,
        claim_module,
        result_module,
        artifact_module,
        invocation_validator,
        result_validator,
        artifact_validator,
        invocation_fixture,
        result_fixture,
        artifact_fixture,
        job_key="flux_mlx_running",
        status="succeeded",
    )
    malformed_snapshot = module.plan_runtime_job_audit_snapshot(
        "not-a-snapshot",
        chain["readback_projection"],
        chain["completion_plan"],
        chain["prompt_envelope_plan"],
        chain["backend_invocation_plan"],
        chain["result_capture"],
        chain["artifact_manifest_plan"],
        chain["audit_snapshot"],
    )
    codes = sorted({reason["code"] for reason in malformed_snapshot["blocked_reasons"]})
    if "ledger_snapshot_contract_violation" not in codes:
        raise AssertionError(f"non-object terminal snapshot must fail deterministically: {codes}")

    malformed_audit = module.plan_runtime_job_audit_snapshot(
        chain["terminal_snapshot"],
        chain["readback_projection"],
        chain["completion_plan"],
        chain["prompt_envelope_plan"],
        chain["backend_invocation_plan"],
        chain["result_capture"],
        chain["artifact_manifest_plan"],
        "not-an-audit",
    )
    codes = sorted({reason["code"] for reason in malformed_audit["blocked_reasons"]})
    if codes != ["audit_snapshot_invalid"]:
        raise AssertionError(f"non-object audit snapshot must fail deterministically: {codes}")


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
        raise AssertionError(f"15.15 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_no_execution_calls() -> None:
    text = MODULE.read_text(encoding="utf-8")
    matches = sorted({match.group(0) for match in NO_EXECUTION_RE.finditer(text)})
    if matches:
        raise AssertionError(f"15.15 helper must not write, download, load models, or generate: {matches}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.15: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_audit_snapshot.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.15 audit-snapshot validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.15 audit-snapshot validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_job_audit_snapshot_under_test")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_for_audit")
    completion_module = load_module(COMPLETION_MODULE, "runtime_job_completion_plan_for_audit")
    prompt_module = load_module(PROMPT_MODULE, "runtime_prompt_envelope_for_audit")
    backend_module = load_module(BACKEND_MODULE, "runtime_backend_invocation_plan_for_audit")
    claim_module = load_module(CLAIM_MODULE, "runtime_job_claim_plan_for_audit")
    result_module = load_module(RESULT_MODULE, "runtime_invocation_result_capture_for_audit")
    artifact_module = load_module(ARTIFACT_MODULE, "runtime_artifact_manifest_for_audit")
    invocation_validator = load_module(INVOCATION_VALIDATOR, "runtime_backend_invocation_validator_for_audit")
    result_validator = load_module(RESULT_VALIDATOR, "runtime_result_capture_validator_for_audit")
    artifact_validator = load_module(ARTIFACT_VALIDATOR, "runtime_artifact_manifest_validator_for_audit")
    fixture = load_json(FIXTURE)
    invocation_fixture = load_json(INVOCATION_FIXTURE)
    result_fixture = load_json(RESULT_FIXTURE)
    artifact_fixture = load_json(ARTIFACT_FIXTURE)

    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(
        module,
        readback_module,
        completion_module,
        prompt_module,
        backend_module,
        claim_module,
        result_module,
        artifact_module,
        invocation_validator,
        result_validator,
        artifact_validator,
        fixture,
        invocation_fixture,
        result_fixture,
        artifact_fixture,
    )
    validate_no_runtime_payload_fixtures()
    validate_no_execution_calls()
    validate_active_worktree_scope()
    validate_gate_registration()
    if before != fixture_hashes():
        raise AssertionError("15.15 validator mutated runtime-server fixtures")
    print("runtime job audit snapshot validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"runtime job audit snapshot validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
