#!/usr/bin/env python3
"""Validate Phase 15.16 runtime active working-set plans."""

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

MODULE = ROOT / "flux" / "runtime_active_working_set_plan.py"
AUDIT_MODULE = ROOT / "flux" / "runtime_job_audit_snapshot.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
COMPLETION_MODULE = ROOT / "flux" / "runtime_job_completion_plan.py"
PROMPT_MODULE = ROOT / "flux" / "runtime_prompt_envelope.py"
BACKEND_MODULE = ROOT / "flux" / "runtime_backend_invocation_plan.py"
CLAIM_MODULE = ROOT / "flux" / "runtime_job_claim_plan.py"
RESULT_MODULE = ROOT / "flux" / "runtime_invocation_result_capture.py"
ARTIFACT_MODULE = ROOT / "flux" / "runtime_artifact_manifest.py"
AUDIT_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_job_audit_snapshot.py"
INVOCATION_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_backend_invocation_plan.py"
RESULT_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_invocation_result_capture.py"
ARTIFACT_VALIDATOR = ROOT / "flux" / "tests" / "validate_runtime_artifact_manifest.py"
DOC = ROOT / "docs" / "runtime-active-working-set-plan.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_active_working_set_plan.fixture.json"
AUDIT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_audit_snapshot.fixture.json"
INVOCATION_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_backend_invocation_plan.fixture.json"
RESULT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_invocation_result_capture.fixture.json"
ARTIFACT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_artifact_manifest.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.16 Runtime Active Working Set Plan Contract"
RECORD_TYPE = "runtime_active_working_set_plan"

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
    "mmap_open",
    "payload_byte_read",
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


def build_audit_plan(
    audit_module: Any,
    audit_validator: Any,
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
    chain = audit_validator.build_chain(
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
        job_key=job_key,
        status=status,
    )
    audit_plan = audit_module.plan_runtime_job_audit_snapshot(
        chain["terminal_snapshot"],
        chain["readback_projection"],
        chain["completion_plan"],
        chain["prompt_envelope_plan"],
        chain["backend_invocation_plan"],
        chain["result_capture"],
        chain["artifact_manifest_plan"],
        chain["audit_snapshot"],
    )
    if not audit_plan["would_accept_snapshot"]:
        raise AssertionError(f"source 15.15 audit plan is invalid: {audit_plan['blocked_reasons']}")
    return audit_plan


def mutate_metadata(runtime_metadata: dict[str, Any], audit_plan: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    snapshot = audit_plan["snapshot_metadata"]
    if mutation == "remove_selected_adapter":
        selected = set(snapshot["adapter_ids"])
        runtime_metadata["adapters"] = [
            adapter for adapter in runtime_metadata["adapters"] if adapter["adapter_id"] not in selected
        ]
        return
    if mutation == "remove_selected_backend":
        runtime_metadata["backends"] = [
            backend for backend in runtime_metadata["backends"] if backend["backend_id"] != snapshot["backend"]
        ]
        return
    raise AssertionError(f"unknown 15.16 metadata mutation: {mutation}")


def mutate_candidate(candidate: dict[str, Any], module: Any, mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "audit_snapshot_hash_mismatch":
        candidate["audit_snapshot_hash"] = "sha256:" + "0" * 64
        return
    if mutation == "job_id_mismatch":
        candidate["job_id"] = "job_20260710T235959Z_15a16other"
        return
    if mutation == "backend_mismatch":
        candidate["backend"] = "not-a-local-backend"
        return
    if mutation == "base_model_ref_mismatch":
        candidate["base_model_path_ref"]["relative_path"] = "models/base/not-the-audited-base"
        candidate["base_model_path_ref"]["uri"] = "runtime-state://models/base/not-the-audited-base"
        return
    if mutation == "unknown_cache_policy":
        candidate["cache_policy"]["adapter_cache_mode"] = "not-a-cache-policy"
        candidate["mmap_policy"]["mode"] = "not-a-cache-policy"
        return
    if mutation == "non_external_adapter_ref":
        adapter_item = next(item for item in candidate["working_set_items"] if item["item_kind"] == "adapter")
        adapter_item["path_ref"]["root"] = "/tmp"
        adapter_item["path_ref"]["payload_present_in_repo"] = true_value()
        return
    if mutation == "duplicate_cache_key":
        candidate["working_set_items"][1]["cache_key"] = candidate["working_set_items"][0]["cache_key"]
        return
    if mutation == "out_of_order_attach_plan":
        candidate["load_order"] = list(reversed(candidate["load_order"]))
        return
    if mutation == "planned_mmap_too_large":
        candidate["planned_mmap_bytes"] = module.MAX_PLANNED_MMAP_BYTES + 1
        return
    if mutation == "budget_too_low":
        candidate["resident_memory_budget_bytes"] = 1
        return
    if mutation == "raw_text_field":
        candidate["prompt_text"] = "raw prompt text must not enter working-set plans"
        return
    raise AssertionError(f"unknown 15.16 plan mutation: {mutation}")


def true_value() -> bool:
    return True


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.15 audit snapshot",
        "`runtime_active_working_set_plan`",
        "`would_accept_working_set_plan`",
        "`working_set_plan_hash`",
        "`working_set_metadata`",
        "`working_set_plan_id`",
        "`audit_snapshot_hash`",
        "`mmap_policy`",
        "`resident_memory_budget_bytes`",
        "`planned_mmap_bytes`",
        "`planned_resident_bytes`",
        "`load_order`",
        "`working_set_items`",
        "`eviction_candidates`",
        "`base_model`",
        "`adapter`",
        "`expert`",
        "`small_model`",
        "external `path_ref`",
        "`expected_byte_count`",
        "`resident_byte_count`",
        "`mmap_read_mode`",
        "`attach_order`",
        "`cache_key`",
        "`compatibility_hash`",
        "models/base/",
        "adapters/",
        "experts/",
        "small_models/",
        "`duplicate_cache_key`",
        "`out_of_order_attach_plan`",
        "`unbounded_mmap_bytes`",
        "`resident_memory_budget_overflow`",
        "zero mmap opens",
        "zero payload bytes read",
        "no-side-effect",
        "not a model loader",
        "backend runner",
        "artifact reader",
        "ledger appender",
        "daemon",
        "GUI",
        "OS shell",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.16 active-working-set doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.16 Runtime Active Working Set" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.16 active working-set contract")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.15 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.16 after 15.15 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.16 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.16 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.16 fixture runtime root mismatch")
    if fixture.get("source_audit_snapshot_fixture") != "flux/tests/fixtures/runtime_server/job_audit_snapshot.fixture.json":
        raise AssertionError("15.16 fixture must reference the 15.15 audit fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.16 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.16 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.16 scope must keep {field}=false")

    runtime_metadata = fixture.get("runtime_metadata")
    if not isinstance(runtime_metadata, dict) or runtime_metadata.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.16 fixture must include fixed-root runtime metadata")
    for key in ("base_models", "adapters", "backends"):
        if not isinstance(runtime_metadata.get(key), list) or not runtime_metadata[key]:
            raise AssertionError(f"15.16 runtime metadata missing {key}")
    if runtime_metadata.get("experts") != [] or runtime_metadata.get("small_models") != []:
        raise AssertionError("15.16 fixture should keep optional expert/small model indexes empty")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 14:
        raise AssertionError("15.16 fixture needs accepted and rejected working-set cases")
    if sum(1 for case in cases if case.get("expected_would_accept_working_set_plan") is True) != 2:
        raise AssertionError("15.16 fixture must include two accepted backend cases")
    required_case_ids = {
        "accept_flux_mlx_direct_working_set",
        "accept_llama_cpp_working_set",
        "reject_audit_snapshot_hash_mismatch",
        "reject_job_id_mismatch",
        "reject_backend_mismatch",
        "reject_base_model_ref_mismatch",
        "reject_adapter_not_indexed",
        "reject_unknown_backend_id",
        "reject_unknown_cache_policy",
        "reject_non_external_adapter_ref",
        "reject_duplicate_cache_keys",
        "reject_out_of_order_attach_plan",
        "reject_unbounded_mmap_bytes",
        "reject_resident_budget_overflow",
        "reject_raw_text_field",
    }
    missing_case_ids = sorted(required_case_ids - {case.get("case_id") for case in cases})
    if missing_case_ids:
        raise AssertionError(f"15.16 fixture missing required cases: {missing_case_ids}")


def validate_case(
    module: Any,
    audit_plan: dict[str, Any],
    runtime_metadata_fixture: dict[str, Any],
    case: dict[str, Any],
) -> None:
    runtime_metadata = copy.deepcopy(runtime_metadata_fixture)
    candidate = module.build_runtime_active_working_set_candidate(
        audit_plan,
        copy.deepcopy(runtime_metadata_fixture),
        working_set_plan_id=f"wsp_{case['case_id']}",
        created_at="2026-07-10T12:16:00Z",
    )
    mutate_metadata(runtime_metadata, audit_plan, case.get("metadata_mutation"))
    mutate_candidate(candidate, module, case.get("plan_mutation"))

    inputs_before = (copy.deepcopy(audit_plan), copy.deepcopy(runtime_metadata), copy.deepcopy(candidate))
    plan = module.plan_runtime_active_working_set(audit_plan, runtime_metadata, candidate)
    plan_again = module.plan_runtime_active_working_set(audit_plan, runtime_metadata, candidate)
    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} working-set plan is not deterministic")
    if inputs_before != (audit_plan, runtime_metadata, candidate):
        raise AssertionError(f"{case['case_id']} mutated working-set inputs")

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} working-set marker mismatch")
    if plan["task_id"] != TASK_ID or plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} task/root mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} working-set plan must be read-only dry-run")
    if plan["side_effects"] != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError(f"{case['case_id']} side-effect counters mismatch")
    if plan["would_accept_working_set_plan"] is not case["expected_would_accept_working_set_plan"]:
        raise AssertionError(f"{case['case_id']} acceptance mismatch: {plan['blocked_reasons']}")
    if plan["backend"] != case["expected_backend"]:
        raise AssertionError(f"{case['case_id']} backend mismatch")

    blocked_codes = sorted({reason["code"] for reason in plan["blocked_reasons"]})
    if blocked_codes != sorted(case["expected_blocked_codes"]):
        raise AssertionError(f"{case['case_id']} blocked codes mismatch: {blocked_codes}")

    if plan["would_accept_working_set_plan"]:
        metadata = plan["working_set_metadata"]
        if not isinstance(metadata, dict):
            raise AssertionError(f"{case['case_id']} accepted plan missing metadata")
        if plan["working_set_plan_hash"] != canonical_hash(metadata):
            raise AssertionError(f"{case['case_id']} working_set_plan_hash mismatch")
        snapshot = audit_plan["snapshot_metadata"]
        for field in (
            "job_id",
            "prompt_hash",
            "requested_domains",
            "router_decision",
            "adapter_ids",
            "backend",
            "base_model_id",
            "base_model_path_ref",
            "cache_policy",
        ):
            if metadata[field] != snapshot[field]:
                raise AssertionError(f"{case['case_id']} metadata field {field} failed audit binding")
        if metadata["audit_snapshot_hash"] != audit_plan["audit_snapshot_hash"]:
            raise AssertionError(f"{case['case_id']} audit hash mismatch")
        item_ids = [item["item_id"] for item in metadata["working_set_items"]]
        if item_ids != case["expected_item_ids"] or metadata["load_order"] != case["expected_item_ids"]:
            raise AssertionError(f"{case['case_id']} item/load order mismatch")
        planned_mmap = sum(item["expected_byte_count"] for item in metadata["working_set_items"])
        planned_resident = sum(item["resident_byte_count"] for item in metadata["working_set_items"])
        if metadata["planned_mmap_bytes"] != planned_mmap:
            raise AssertionError(f"{case['case_id']} planned mmap total mismatch")
        if metadata["planned_resident_bytes"] != planned_resident:
            raise AssertionError(f"{case['case_id']} planned resident total mismatch")
        if metadata["planned_resident_bytes"] > metadata["resident_memory_budget_bytes"]:
            raise AssertionError(f"{case['case_id']} accepted plan overflows resident budget")
        for item in metadata["working_set_items"]:
            ref = item["path_ref"]
            if ref["kind"] != "external_runtime_state_ref" or ref["root"] != RUNTIME_ROOT:
                raise AssertionError(f"{case['case_id']} non-external item ref accepted")
            if ref["relative_path"].startswith("/") or ref["payload_present_in_repo"] is not False:
                raise AssertionError(f"{case['case_id']} repo-local/system path accepted")
        serialized = json.dumps(metadata, ensure_ascii=False)
        forbidden_terms = ("raw prompt text", "generated response text", "model_weights", "adapter_payload")
        if any(term in serialized for term in forbidden_terms):
            raise AssertionError(f"{case['case_id']} leaked raw text or payload metadata")
        required_plan = module.require_runtime_active_working_set(audit_plan, runtime_metadata, candidate)
        if required_plan != plan:
            raise AssertionError(f"{case['case_id']} require helper result mismatch")
    else:
        if plan["working_set_metadata"] is not None or plan["working_set_plan_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected plan must not expose accepted metadata")
        try:
            module.require_runtime_active_working_set(audit_plan, runtime_metadata, candidate)
        except module.RuntimeActiveWorkingSetPlanError as exc:
            if exc.working_set_plan["blocked_reasons"] != plan["blocked_reasons"]:
                raise AssertionError(f"{case['case_id']} exception working-set plan mismatch")
        else:
            raise AssertionError(f"{case['case_id']} require helper did not reject")


def validate_module_contract(
    module: Any,
    audit_module: Any,
    audit_validator: Any,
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
        raise AssertionError("runtime_active_working_set_plan.RUNTIME_ROOT mismatch")
    if module.TASK_ID != TASK_ID:
        raise AssertionError("runtime_active_working_set_plan.TASK_ID mismatch")
    if module.RECORD_TYPE != RECORD_TYPE:
        raise AssertionError("runtime_active_working_set_plan.RECORD_TYPE mismatch")

    audit_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for case in fixture["cases"]:
        key = (case["job_key"], case["status"])
        if key not in audit_cache:
            audit_cache[key] = build_audit_plan(
                audit_module,
                audit_validator,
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
        validate_case(module, audit_cache[key], fixture["runtime_metadata"], case)

    accepted_audit = audit_cache[("flux_mlx_running", "succeeded")]
    malformed_audit = copy.deepcopy(accepted_audit)
    malformed_audit["would_accept_snapshot"] = False
    candidate = module.build_runtime_active_working_set_candidate(
        accepted_audit,
        copy.deepcopy(fixture["runtime_metadata"]),
        working_set_plan_id="wsp_reject_malformed_audit",
        created_at="2026-07-10T12:16:00Z",
    )
    plan = module.plan_runtime_active_working_set(malformed_audit, fixture["runtime_metadata"], candidate)
    codes = sorted({reason["code"] for reason in plan["blocked_reasons"]})
    if codes != ["audit_snapshot_contract_violation"]:
        raise AssertionError(f"malformed audit marker rejection mismatch: {codes}")

    non_object_plan = module.plan_runtime_active_working_set(accepted_audit, fixture["runtime_metadata"], "not-a-plan")
    codes = sorted({reason["code"] for reason in non_object_plan["blocked_reasons"]})
    if "working_set_plan_invalid" not in codes:
        raise AssertionError(f"non-object candidate plan must fail deterministically: {codes}")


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
        raise AssertionError(f"15.16 runtime-server fixtures must stay tiny and payload-free: {blocked}")


def validate_no_execution_calls() -> None:
    text = MODULE.read_text(encoding="utf-8")
    matches = sorted({match.group(0) for match in NO_EXECUTION_RE.finditer(text)})
    if matches:
        raise AssertionError(f"15.16 helper must not write, download, load models, or generate: {matches}")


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
        raise AssertionError(f"out-of-scope active worktree paths for 15.16: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_active_working_set_plan.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.16 active-working-set validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.16 active-working-set validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    before = fixture_hashes()
    module = load_module(MODULE, "runtime_active_working_set_plan_under_test")
    audit_module = load_module(AUDIT_MODULE, "runtime_job_audit_snapshot_for_working_set")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_for_working_set")
    completion_module = load_module(COMPLETION_MODULE, "runtime_job_completion_plan_for_working_set")
    prompt_module = load_module(PROMPT_MODULE, "runtime_prompt_envelope_for_working_set")
    backend_module = load_module(BACKEND_MODULE, "runtime_backend_invocation_plan_for_working_set")
    claim_module = load_module(CLAIM_MODULE, "runtime_job_claim_plan_for_working_set")
    result_module = load_module(RESULT_MODULE, "runtime_invocation_result_capture_for_working_set")
    artifact_module = load_module(ARTIFACT_MODULE, "runtime_artifact_manifest_for_working_set")
    audit_validator = load_module(AUDIT_VALIDATOR, "runtime_job_audit_snapshot_validator_for_working_set")
    invocation_validator = load_module(INVOCATION_VALIDATOR, "runtime_backend_invocation_validator_for_working_set")
    result_validator = load_module(RESULT_VALIDATOR, "runtime_result_capture_validator_for_working_set")
    artifact_validator = load_module(ARTIFACT_VALIDATOR, "runtime_artifact_manifest_validator_for_working_set")
    fixture = load_json(FIXTURE)
    load_json(AUDIT_FIXTURE)
    invocation_fixture = load_json(INVOCATION_FIXTURE)
    result_fixture = load_json(RESULT_FIXTURE)
    artifact_fixture = load_json(ARTIFACT_FIXTURE)

    validate_doc()
    validate_fixture(module, fixture)
    validate_module_contract(
        module,
        audit_module,
        audit_validator,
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
        raise AssertionError("15.16 validator mutated runtime-server fixtures")
    print("runtime active working set plan validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"runtime active working set plan validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
