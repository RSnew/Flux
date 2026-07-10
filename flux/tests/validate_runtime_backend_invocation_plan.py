#!/usr/bin/env python3
"""Validate Phase 15.12 runtime backend invocation plans."""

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

MODULE = ROOT / "flux" / "runtime_backend_invocation_plan.py"
CLAIM_MODULE = ROOT / "flux" / "runtime_job_claim_plan.py"
PROMPT_MODULE = ROOT / "flux" / "runtime_prompt_envelope.py"
READBACK_MODULE = ROOT / "flux" / "runtime_job_readback.py"
DOC = ROOT / "docs" / "runtime-backend-invocation-plan.md"
CONTRACT_DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_backend_invocation_plan.fixture.json"
RUNTIME_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.12 Runtime Backend Invocation Plan Contract"
RECORD_TYPE = "runtime_backend_invocation_plan"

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


def artifact_ref(job_id: str, name: str, filename: str) -> dict[str, Any]:
    relative_path = f"artifacts/{job_id}/{filename}"
    return {
        "kind": "external_runtime_state_ref",
        "root": RUNTIME_ROOT,
        "relative_path": relative_path,
        "uri": f"runtime-state://{relative_path}",
        "payload_present_in_repo": False,
    }


def artifact_paths(job_id: str) -> dict[str, Any]:
    return {
        "generated_text": artifact_ref(job_id, "generated_text", "generated_text.txt"),
        "log": artifact_ref(job_id, "log", "run.log"),
        "metrics": artifact_ref(job_id, "metrics", "metrics.json"),
    }


def build_queued_rows(fixture: dict[str, Any], job_key: str) -> list[dict[str, Any]]:
    source_path = ROOT / fixture["source_ledger_fixture"]
    base_rows = load_jsonl(source_path)
    rows = [copy.deepcopy(row) for row in base_rows]
    job = fixture["runtime_jobs"][job_key]

    row = copy.deepcopy(base_rows[job["source_row"]])
    row["job_id"] = job["job_id"]
    row["created_at"] = job["created_at"]
    row["prompt_hash"] = job["prompt_hash"]
    row["ledger_seq"] = job["ledger_seq"]
    row["status"] = "queued"
    row["router_decision"] = copy.deepcopy(row["router_decision"])
    row["router_decision"]["decision_id"] = job["decision_id"]
    row["adapter_ids"] = copy.deepcopy(job["adapter_ids"])
    row["backend"] = job["backend"]
    row["base_model_id"] = job["base_model_id"]
    row["base_model_path_ref"] = copy.deepcopy(job["base_model_path_ref"])
    row["cache_policy"] = {
        "adapter_cache_mode": "mmap_lru",
        "mmap": True,
        "max_active_adapter_bytes": 1048576,
        "eviction": "lru",
    }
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


def ledger_metadata(claim_module: Any, fixture: dict[str, Any], job_key: str) -> dict[str, Any]:
    job = fixture["runtime_jobs"][job_key]
    return {
        "runtime_state_root": RUNTIME_ROOT,
        "append_only": True,
        "current_max_ledger_seq": job["ledger_seq"],
        "known_job_ids": [
            "job_20260709T142000Z_15a1smoke",
            job["job_id"],
        ],
        "ledger_path_ref": copy.deepcopy(claim_module.LEDGER_PATH_REF),
    }


def build_claim_plan(claim_module: Any, readback_module: Any, fixture: dict[str, Any], job_key: str) -> dict[str, Any]:
    rows = build_queued_rows(fixture, job_key)
    projection = readback_module.project_runtime_job_ledger(rows)
    if projection["blocked_reasons"]:
        raise AssertionError(f"15.12 source projection is invalid: {projection['blocked_reasons']}")
    job_id = fixture["runtime_jobs"][job_key]["job_id"]
    plan = claim_module.plan_runtime_job_claim(projection, ledger_metadata(claim_module, fixture, job_key), job_id=job_id)
    if not plan["would_claim"]:
        raise AssertionError(f"15.12 source claim plan is invalid: {plan['blocked_reasons']}")
    return plan


def build_prompt_plan(prompt_module: Any, fixture: dict[str, Any], running_snapshot: dict[str, Any]) -> dict[str, Any]:
    prompt_source = copy.deepcopy(fixture["prompt_source"])
    plan = prompt_module.plan_runtime_prompt_envelope(running_snapshot, prompt_source, max_prompt_bytes=256)
    if not plan["would_materialize"]:
        raise AssertionError(f"15.12 source prompt envelope is invalid: {plan['blocked_reasons']}")
    return plan


def rehash_claim_plan(module: Any, claim_plan: dict[str, Any]) -> None:
    snapshot = claim_plan["snapshot_to_append"]
    claim_plan["job_id"] = snapshot["job_id"]
    claim_plan["snapshot_hash"] = canonical_hash(snapshot)
    claim_plan["claim_token"] = canonical_hash(
        {
            "job_id": snapshot["job_id"],
            "runtime_state_root": RUNTIME_ROOT,
            "ledger_relative_path": module.LEDGER_RELATIVE_PATH,
            "selection_mode": claim_plan["selection_mode"],
            "source_ledger_seq": claim_plan["source_ledger_seq"],
            "next_ledger_seq": claim_plan["next_ledger_seq"],
            "status_transition": module.STATUS_TRANSITION,
            "snapshot_hash": claim_plan["snapshot_hash"],
        }
    )


def mutate_job_and_claim(module: Any, job_snapshot: dict[str, Any], claim_plan: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "mark_queued_after_claim":
        job_snapshot["status"] = "queued"
        claim_plan["snapshot_to_append"]["status"] = "queued"
        rehash_claim_plan(module, claim_plan)
        return
    if mutation == "unsupported_backend_rehashed_claim":
        job_snapshot["backend"] = "not-a-local-backend"
        claim_plan["snapshot_to_append"]["backend"] = "not-a-local-backend"
        rehash_claim_plan(module, claim_plan)
        return
    if mutation == "non_mmap_cache_rehashed_claim":
        job_snapshot["cache_policy"]["mmap"] = False
        claim_plan["snapshot_to_append"]["cache_policy"]["mmap"] = False
        rehash_claim_plan(module, claim_plan)
        return
    if mutation == "repo_local_base_model_ref_rehashed_claim":
        ref = copy.deepcopy(job_snapshot["base_model_path_ref"])
        ref["kind"] = "repo_local_path"
        ref["payload_present_in_repo"] = True
        job_snapshot["base_model_path_ref"] = ref
        claim_plan["snapshot_to_append"]["base_model_path_ref"] = copy.deepcopy(ref)
        rehash_claim_plan(module, claim_plan)
        return
    raise AssertionError(f"unknown 15.12 job mutation: {mutation}")


def mutate_claim_plan(claim_plan: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "claim_token_mismatch":
        claim_plan["claim_token"] = "sha256:" + "0" * 64
        return
    raise AssertionError(f"unknown 15.12 claim-plan mutation: {mutation}")


def mutate_prompt_plan(prompt_plan: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "prompt_envelope_hash_mismatch":
        prompt_plan["prompt_envelope_hash"] = "sha256:" + "0" * 64
        return
    if mutation == "prompt_job_mismatch_rehashed":
        prompt_plan["job_id"] = "job_20260710T113000Z_15a12mismatch"
        prompt_plan["prompt_envelope"]["job_id"] = "job_20260710T113000Z_15a12mismatch"
        prompt_plan["prompt_envelope_hash"] = canonical_hash(prompt_plan["prompt_envelope"])
        return
    raise AssertionError(f"unknown 15.12 prompt-plan mutation: {mutation}")


def mutate_generation_settings(module: Any, settings: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "max_new_tokens_too_large":
        settings["max_new_tokens"] = module.MAX_NEW_TOKENS + 1
        return
    raise AssertionError(f"unknown 15.12 generation settings mutation: {mutation}")


def mutate_artifact_paths(paths: dict[str, Any], mutation: str | None) -> None:
    if mutation is None:
        return
    if mutation == "artifact_root_mismatch":
        paths["log"]["root"] = "/tmp/not-runtime-server"
        return
    if mutation == "artifact_payload_present_in_repo":
        paths["metrics"]["payload_present_in_repo"] = True
        return
    raise AssertionError(f"unknown 15.12 artifact path mutation: {mutation}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        TASK_ID,
        "single-user local 2T adapter runtime",
        RUNTIME_ROOT,
        "15.9 claim plan",
        "15.11 prompt envelope plan",
        "`runtime_backend_invocation_plan`",
        "`would_invoke`",
        "`invocation_token`",
        "`invocation_plan_hash`",
        "`llama.cpp-c-api`",
        "`flux-mlx-direct`",
        "`cache_policy_no_mmap_intent`",
        "`claim_token_mismatch`",
        "`prompt_envelope_hash_mismatch`",
        "`unsupported_backend`",
        "`generation_settings_out_of_bounds`",
        "zero backend invocations",
        "zero ledger appends",
        "zero artifact directories",
        "zero external state mutations",
        "zero model file",
        "no generation",
        "daemon",
        "GUI",
        "OS shell",
        "app runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.12 backend invocation doc missing terms: {missing}")

    contract_text = CONTRACT_DOC.read_text(encoding="utf-8")
    if "15.12 Runtime Backend Invocation Plan" not in contract_text:
        raise AssertionError("15.1 contract doc must link the 15.12 invocation plan")

    task_tree_text = TASK_TREE.read_text(encoding="utf-8")
    if TASK_ID not in task_tree_text or "After 15.11 completes" not in task_tree_text:
        raise AssertionError("Phase 15 task tree must expose 15.12 after 15.11 test pass")


def validate_fixture(module: Any, fixture: dict[str, Any]) -> None:
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.12 fixture schema_version mismatch")
    if fixture.get("task_id") != TASK_ID:
        raise AssertionError("15.12 fixture task id mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.12 fixture runtime root mismatch")
    if fixture.get("source_ledger_fixture") != "flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl":
        raise AssertionError("15.12 fixture must source the tiny 15.1 ledger fixture")
    if fixture.get("source_claim_fixture") != "flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json":
        raise AssertionError("15.12 fixture must reference the 15.9 claim fixture")
    if fixture.get("source_prompt_envelope_fixture") != "flux/tests/fixtures/runtime_server/job_prompt_envelope.fixture.json":
        raise AssertionError("15.12 fixture must reference the 15.11 prompt fixture")
    if fixture.get("expected_side_effects") != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError("15.12 fixture side-effect expectation mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.12 scope must be single-user local server")
    for field in SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            raise AssertionError(f"15.12 scope must keep {field}=false")

    jobs = fixture.get("runtime_jobs")
    if not isinstance(jobs, dict) or set(jobs) != {"flux_mlx_running", "llama_cpp_running"}:
        raise AssertionError("15.12 fixture must define both supported backend job shapes")
    seen_backends = {job.get("backend") for job in jobs.values()}
    if seen_backends != set(module.SUPPORTED_BACKENDS):
        raise AssertionError("15.12 fixture backend coverage mismatch")

    settings = fixture.get("generation_settings")
    if not isinstance(settings, dict) or settings.get("max_new_tokens", module.MAX_NEW_TOKENS + 1) > module.MAX_NEW_TOKENS:
        raise AssertionError("15.12 fixture generation settings must be bounded")

    cases = fixture.get("cases")
    if not isinstance(cases, list) or len(cases) < 10:
        raise AssertionError("15.12 fixture needs accepted and rejected cases")
    if sum(1 for case in cases if case.get("expected_would_invoke") is True) != 2:
        raise AssertionError("15.12 fixture must include two accepted backend plans")
    required_case_ids = {
        "invoke_flux_mlx_direct_running_job",
        "invoke_llama_cpp_c_api_running_job",
        "reject_claim_token_mismatch",
        "reject_prompt_envelope_hash_mismatch",
        "reject_unsupported_backend",
        "reject_non_mmap_cache_policy",
        "reject_repo_local_base_model_ref",
        "reject_generation_too_long",
        "reject_artifact_root_mismatch",
        "reject_artifact_payload_in_repo",
    }
    missing_case_ids = sorted(required_case_ids - {case.get("case_id") for case in cases})
    if missing_case_ids:
        raise AssertionError(f"15.12 fixture missing required cases: {missing_case_ids}")


def validate_case(
    module: Any,
    claim_module: Any,
    prompt_module: Any,
    readback_module: Any,
    fixture: dict[str, Any],
    case: dict[str, Any],
) -> None:
    claim_plan = build_claim_plan(claim_module, readback_module, fixture, case["job_key"])
    job_snapshot = copy.deepcopy(claim_plan["snapshot_to_append"])
    prompt_plan = build_prompt_plan(prompt_module, fixture, job_snapshot)
    settings = copy.deepcopy(fixture["generation_settings"])
    paths = artifact_paths(job_snapshot["job_id"])

    mutate_job_and_claim(claim_module, job_snapshot, claim_plan, case.get("job_mutation"))
    mutate_claim_plan(claim_plan, case.get("claim_plan_mutation"))
    mutate_prompt_plan(prompt_plan, case.get("prompt_plan_mutation"))
    mutate_generation_settings(module, settings, case.get("generation_settings_mutation"))
    mutate_artifact_paths(paths, case.get("artifact_paths_mutation"))

    inputs_before = {
        "job_snapshot": copy.deepcopy(job_snapshot),
        "claim_plan": copy.deepcopy(claim_plan),
        "prompt_plan": copy.deepcopy(prompt_plan),
        "settings": copy.deepcopy(settings),
        "paths": copy.deepcopy(paths),
    }

    plan = module.plan_runtime_backend_invocation(job_snapshot, claim_plan, prompt_plan, settings, paths)
    plan_again = module.plan_runtime_backend_invocation(job_snapshot, claim_plan, prompt_plan, settings, paths)

    if plan != plan_again:
        raise AssertionError(f"{case['case_id']} invocation plan is not deterministic")
    if inputs_before != {
        "job_snapshot": job_snapshot,
        "claim_plan": claim_plan,
        "prompt_plan": prompt_plan,
        "settings": settings,
        "paths": paths,
    }:
        raise AssertionError(f"{case['case_id']} mutated invocation inputs")

    if plan["schema_version"] != 1 or plan["record_type"] != RECORD_TYPE:
        raise AssertionError(f"{case['case_id']} plan marker mismatch")
    if plan["task_id"] != TASK_ID or plan["runtime_state_root"] != RUNTIME_ROOT:
        raise AssertionError(f"{case['case_id']} plan root/task mismatch")
    if plan["read_only"] is not True or plan["dry_run_only"] is not True:
        raise AssertionError(f"{case['case_id']} plan must be read-only dry-run")
    if plan["side_effects"] != module.SCOPE_SIDE_EFFECTS:
        raise AssertionError(f"{case['case_id']} side-effect counters mismatch")
    if plan["would_invoke"] is not case["expected_would_invoke"]:
        raise AssertionError(f"{case['case_id']} would_invoke mismatch: {plan['blocked_reasons']}")
    if plan["backend"] != case["expected_backend"]:
        raise AssertionError(f"{case['case_id']} backend mismatch")

    blocked_codes = sorted({reason["code"] for reason in plan["blocked_reasons"]})
    if blocked_codes != sorted(case["expected_blocked_codes"]):
        raise AssertionError(f"{case['case_id']} blocked codes mismatch: {blocked_codes}")

    if plan["would_invoke"]:
        invocation = plan["invocation_plan"]
        if not isinstance(invocation, dict):
            raise AssertionError(f"{case['case_id']} accepted plan missing invocation_plan")
        if plan["invocation_plan_hash"] != canonical_hash(invocation):
            raise AssertionError(f"{case['case_id']} invocation_plan_hash mismatch")
        expected_token = canonical_hash(
            {
                "job_id": invocation["job_id"],
                "claim_token": invocation["claim_token"],
                "prompt_envelope_hash": invocation["prompt_envelope_hash"],
                "backend": invocation["backend"],
                "base_model_id": invocation["base_model_id"],
                "adapter_ids": invocation["adapter_ids"],
                "invocation_plan_hash": plan["invocation_plan_hash"],
                "runtime_state_root": RUNTIME_ROOT,
            }
        )
        if plan["invocation_token"] != expected_token:
            raise AssertionError(f"{case['case_id']} invocation_token mismatch")
        expected_adapter = module.SUPPORTED_BACKENDS[case["expected_backend"]]["backend_adapter"]
        if invocation["backend_adapter"] != expected_adapter:
            raise AssertionError(f"{case['case_id']} backend adapter mismatch")
        if invocation["cache_policy"]["mmap"] is not True or invocation["cache_policy"]["adapter_cache_mode"] != "mmap_lru":
            raise AssertionError(f"{case['case_id']} accepted plan lost mmap cache intent")
        if invocation["prompt_envelope_hash"] != prompt_plan["prompt_envelope_hash"]:
            raise AssertionError(f"{case['case_id']} prompt envelope binding mismatch")
        if invocation["claim_token"] != claim_plan["claim_token"]:
            raise AssertionError(f"{case['case_id']} claim token binding mismatch")
    else:
        if plan["invocation_plan"] is not None or plan["invocation_token"] is not None or plan["invocation_plan_hash"] is not None:
            raise AssertionError(f"{case['case_id']} rejected plan must not expose invocation hashes")


def validate_regression_gate() -> None:
    gate_text = GATE.read_text(encoding="utf-8")
    validator_name = "validate_runtime_backend_invocation_plan.py"
    if validator_name not in gate_text:
        raise AssertionError("regression gate script must include the 15.12 validator")
    gate_validator_text = GATE_VALIDATOR.read_text(encoding="utf-8")
    if validator_name not in gate_validator_text:
        raise AssertionError("regression gate self-check must include the 15.12 validator")


def validate_no_fixture_payloads() -> None:
    payloads = [
        path
        for path in RUNTIME_FIXTURE_ROOT.rglob("*")
        if path.is_file() and path.suffix.lower() in MODEL_PAYLOAD_SUFFIXES
    ]
    if payloads:
        raise AssertionError(f"runtime_server fixtures must not contain model payloads: {payloads}")


def validate_worktree_scope() -> None:
    result = subprocess.run(
        ["git", "status", "--short", "--untracked-files=all"],
        cwd=ROOT,
        text=True,
        check=True,
        stdout=subprocess.PIPE,
    )
    matches = [line for line in result.stdout.splitlines() if OUT_OF_SCOPE_WORKTREE_RE.search(line)]
    if matches:
        raise AssertionError(f"15.12 worktree contains out-of-scope path names: {matches}")


def main() -> int:
    module = load_module(MODULE, "runtime_backend_invocation_plan")
    claim_module = load_module(CLAIM_MODULE, "runtime_job_claim_plan_for_invocation_validator")
    prompt_module = load_module(PROMPT_MODULE, "runtime_prompt_envelope_for_invocation_validator")
    readback_module = load_module(READBACK_MODULE, "runtime_job_readback_for_invocation_validator")
    fixture = load_json(FIXTURE)

    before = fixture_hashes()
    validate_doc()
    validate_fixture(module, fixture)
    for case in fixture["cases"]:
        validate_case(module, claim_module, prompt_module, readback_module, fixture, case)
    if before != fixture_hashes():
        raise AssertionError("15.12 validator mutated runtime-server fixtures")
    validate_regression_gate()
    validate_no_fixture_payloads()
    validate_worktree_scope()
    print("runtime backend invocation plan validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"runtime backend invocation plan validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
