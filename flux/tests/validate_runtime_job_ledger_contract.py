#!/usr/bin/env python3
"""Validate the Phase 15.1 runtime job ledger and CLI contract."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "runtime-job-ledger-and-cli-contract.md"
SCHEMA = ROOT / "docs" / "runtime-job-ledger.schema.json"
LEDGER_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_ledger.fixture.jsonl"
INVALID_EXTERNAL_REF_FIXTURE = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "runtime_server"
    / "job_ledger_invalid_external_ref.fixture.jsonl"
)
CLI_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "fluxctl_cli_contract.fixture.json"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"

REQUIRED_LEDGER_FIELDS = (
    "job_id",
    "created_at",
    "prompt_hash",
    "requested_domains",
    "router_decision",
    "adapter_ids",
    "backend",
    "base_model_id",
    "base_model_path_ref",
    "cache_policy",
    "status",
    "timings",
    "resource_snapshot",
    "artifact_paths",
    "error",
)
REQUIRED_COMMANDS = (
    "fluxctl status",
    "fluxctl jobs list",
    "fluxctl jobs show <job_id>",
    "fluxctl adapters list",
    "fluxctl backends list",
)
STATUS_VALUES = {"queued", "running", "succeeded", "failed", "cancelled"}
TIMING_FIELDS = (
    "queue_ms",
    "route_ms",
    "adapter_load_ms",
    "adapter_attach_ms",
    "first_token_ms",
    "generate_ms",
    "adapter_detach_ms",
    "total_ms",
)
RESOURCE_FIELDS = (
    "rss_bytes",
    "mapped_bytes",
    "adapter_cache_bytes",
    "base_model_mapped_bytes",
    "disk_free_bytes",
)
MODEL_PAYLOAD_SUFFIXES = {
    ".gguf",
    ".safetensors",
    ".ckpt",
    ".pt",
    ".pth",
}
MODEL_BIN_MARKERS = ("model", "adapter", "adpt", "lora", "weight", "checkpoint")
OUT_OF_SCOPE_WORKTREE_RE = re.compile(r"(native|fluxos|apps|gui|daemon|supervisor)", re.IGNORECASE)
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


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
                raise AssertionError(f"{path}:{line_number} must not be blank")
            value = json.loads(stripped)
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number} must be a JSON object")
            rows.append(value)
    if not rows:
        raise AssertionError(f"{path} must contain at least one JSONL row")
    return rows


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "15.1 Runtime Job Ledger And CLI Contract",
        "single-user local",
        "append-only",
        "JSON Lines",
        "strictly",
        "increase in ledger file order",
        RUNTIME_ROOT,
        "does not define a GUI",
        "OS shell",
        "daemon supervisor",
        "app runtime",
        "Model files and large adapter payloads must stay",
        "of the repository",
        "docs/runtime-job-ledger.schema.json",
        "flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl",
        "flux/tests/fixtures/runtime_server/job_ledger_invalid_external_ref.fixture.jsonl",
        "flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json",
        "runtime-state://<relative_path>",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"15.1 contract doc missing terms: {missing}")
    for field in REQUIRED_LEDGER_FIELDS:
        if f"`{field}`" not in text:
            raise AssertionError(f"15.1 doc missing ledger field: {field}")
    for command in REQUIRED_COMMANDS:
        if f"`{command}`" not in text:
            raise AssertionError(f"15.1 doc missing command: {command}")


def validate_schema() -> None:
    schema = load_json(SCHEMA)
    if schema.get("title") != "2T Runtime Job Ledger Snapshot":
        raise AssertionError("15.1 schema title mismatch")
    if schema.get("additionalProperties") is not False:
        raise AssertionError("15.1 schema must reject top-level additional properties")
    required = schema.get("required")
    if not isinstance(required, list):
        raise AssertionError("15.1 schema required must be a list")
    for field in REQUIRED_LEDGER_FIELDS:
        if field not in required:
            raise AssertionError(f"15.1 schema missing required field: {field}")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise AssertionError("15.1 schema properties must be an object")
    for field in REQUIRED_LEDGER_FIELDS:
        if field not in properties:
            raise AssertionError(f"15.1 schema missing property: {field}")
    external_ref = schema.get("$defs", {}).get("external_runtime_ref", {})
    root_const = external_ref.get("properties", {}).get("root", {}).get("const")
    if root_const != RUNTIME_ROOT:
        raise AssertionError("15.1 schema external root mismatch")
    if external_ref.get("properties", {}).get("payload_present_in_repo", {}).get("const") is not False:
        raise AssertionError("15.1 schema must mark external refs as not present in repo")
    uri_description = external_ref.get("properties", {}).get("uri", {}).get("description", "")
    if "runtime-state://<relative_path>" not in uri_description:
        raise AssertionError("15.1 schema must document canonical runtime-state URI refs")
    if set(properties["status"].get("enum", [])) != STATUS_VALUES:
        raise AssertionError("15.1 status enum mismatch")


def validate_external_ref(value: Any, label: str) -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        raise AssertionError(f"{label} must be an object or null")
    require_fields(
        value,
        ("kind", "root", "relative_path", "uri", "payload_present_in_repo"),
        label,
    )
    if value["kind"] != "external_runtime_state_ref":
        raise AssertionError(f"{label} kind mismatch")
    if value["root"] != RUNTIME_ROOT:
        raise AssertionError(f"{label} root mismatch")
    relative_path = value["relative_path"]
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        raise AssertionError(f"{label} relative_path must be a non-absolute path")
    if ".." in Path(relative_path).parts:
        raise AssertionError(f"{label} relative_path must not traverse directories")
    if not isinstance(value["uri"], str) or not value["uri"].startswith("runtime-state://"):
        raise AssertionError(f"{label} uri must use runtime-state://")
    expected_uri = f"runtime-state://{relative_path}"
    if value["uri"] != expected_uri:
        raise AssertionError(f"{label} uri must equal {expected_uri}")
    if value["payload_present_in_repo"] is not False:
        raise AssertionError(f"{label} payload_present_in_repo must be false")


def validate_ledger_row(row: dict[str, Any], row_number: int) -> None:
    label = f"ledger row {row_number}"
    require_fields(row, ("schema_version", "record_type", "ledger_seq", *REQUIRED_LEDGER_FIELDS), label)
    if row["schema_version"] != 1 or row["record_type"] != "runtime_job_snapshot":
        raise AssertionError(f"{label} schema marker mismatch")
    if not isinstance(row["ledger_seq"], int) or row["ledger_seq"] < 1:
        raise AssertionError(f"{label} ledger_seq must be a positive integer")
    if not SHA256_RE.match(row["prompt_hash"]):
        raise AssertionError(f"{label} prompt_hash must be sha256-prefixed")
    if row["status"] not in STATUS_VALUES:
        raise AssertionError(f"{label} status is not allowed: {row['status']}")
    if not isinstance(row["requested_domains"], list) or not row["requested_domains"]:
        raise AssertionError(f"{label} requested_domains must be non-empty")
    if not isinstance(row["adapter_ids"], list) or not row["adapter_ids"]:
        raise AssertionError(f"{label} adapter_ids must be non-empty")

    router = row["router_decision"]
    if not isinstance(router, dict):
        raise AssertionError(f"{label} router_decision must be an object")
    require_fields(router, ("strategy", "decision_id", "selected_domain", "scores"), f"{label} router_decision")
    if router["selected_domain"] not in row["requested_domains"]:
        raise AssertionError(f"{label} selected_domain must come from requested_domains")
    if not isinstance(router["scores"], dict) or not router["scores"]:
        raise AssertionError(f"{label} router scores must be non-empty")

    validate_external_ref(row["base_model_path_ref"], f"{label} base_model_path_ref")
    cache = row["cache_policy"]
    require_fields(cache, ("adapter_cache_mode", "mmap", "max_active_adapter_bytes", "eviction"), f"{label} cache_policy")
    if cache["mmap"] is not True:
        raise AssertionError(f"{label} cache_policy must preserve mmap semantics")
    if not isinstance(cache["max_active_adapter_bytes"], int) or cache["max_active_adapter_bytes"] < 0:
        raise AssertionError(f"{label} max_active_adapter_bytes must be non-negative")

    timings = row["timings"]
    require_fields(timings, TIMING_FIELDS, f"{label} timings")
    for field in TIMING_FIELDS:
        value = timings[field]
        if value is not None and (not isinstance(value, (int, float)) or value < 0):
            raise AssertionError(f"{label} timing {field} must be null or non-negative")

    resources = row["resource_snapshot"]
    require_fields(resources, RESOURCE_FIELDS, f"{label} resource_snapshot")
    for field in RESOURCE_FIELDS:
        value = resources[field]
        if not isinstance(value, int) or value < 0:
            raise AssertionError(f"{label} resource {field} must be a non-negative integer")

    artifacts = row["artifact_paths"]
    require_fields(artifacts, ("generated_text", "log", "metrics"), f"{label} artifact_paths")
    for field in ("generated_text", "log", "metrics"):
        validate_external_ref(artifacts[field], f"{label} artifact_paths.{field}")

    error = row["error"]
    if error is not None:
        if not isinstance(error, dict):
            raise AssertionError(f"{label} error must be structured or null")
        require_fields(error, ("code", "message", "stage", "retryable"), f"{label} error")
        if not isinstance(error["retryable"], bool):
            raise AssertionError(f"{label} error.retryable must be boolean")


def validate_ledger_fixture() -> None:
    rows = load_jsonl(LEDGER_FIXTURE)
    if len(rows) < 2:
        raise AssertionError("15.1 fixture must show append-only history with multiple rows")
    for index, row in enumerate(rows, start=1):
        validate_ledger_row(row, index)

    global_seqs = [row["ledger_seq"] for row in rows]
    if global_seqs != sorted(global_seqs) or len(global_seqs) != len(set(global_seqs)):
        raise AssertionError("15.1 fixture ledger_seq values must strictly increase in file order")

    by_job: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_job.setdefault(row["job_id"], []).append(row)
    if len(by_job) != 1:
        raise AssertionError("15.1 fixture should keep one tiny job history")
    history = next(iter(by_job.values()))
    seqs = [row["ledger_seq"] for row in history]
    if seqs != sorted(seqs) or len(seqs) != len(set(seqs)):
        raise AssertionError("15.1 fixture ledger_seq values must be strictly increasing")
    stable_fields = ("created_at", "prompt_hash", "requested_domains", "router_decision", "adapter_ids")
    first = history[0]
    for row in history[1:]:
        for field in stable_fields:
            if row[field] != first[field]:
                raise AssertionError(f"15.1 append-only history changed stable field: {field}")
    if history[0]["status"] != "queued" or history[-1]["status"] != "succeeded":
        raise AssertionError("15.1 fixture should demonstrate queued -> succeeded snapshots")


def validate_invalid_external_ref_fixture() -> None:
    rows = load_jsonl(INVALID_EXTERNAL_REF_FIXTURE)
    if len(rows) != 1:
        raise AssertionError("15.1 invalid external-ref fixture must contain one row")
    try:
        validate_ledger_row(rows[0], 1)
    except AssertionError as exc:
        if "uri must equal runtime-state://" not in str(exc):
            raise AssertionError(
                "15.1 invalid external-ref fixture must fail on URI/path mismatch"
            ) from exc
    else:
        raise AssertionError("15.1 invalid external-ref fixture unexpectedly passed")


def validate_cli_fixture() -> None:
    fixture = load_json(CLI_FIXTURE)
    if fixture.get("schema_version") != 1:
        raise AssertionError("15.1 CLI fixture schema_version mismatch")
    if fixture.get("contract_kind") != "fluxctl_read_only_contract":
        raise AssertionError("15.1 CLI fixture kind mismatch")
    if fixture.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.1 CLI fixture root mismatch")

    scope = fixture.get("scope", {})
    if scope.get("single_user_local_server") is not True:
        raise AssertionError("15.1 CLI scope must be single-user local server")
    for field in ("gui", "os_shell", "daemon_supervisor", "app_runtime", "training", "downloads", "long_generation"):
        if scope.get(field) is not False:
            raise AssertionError(f"15.1 CLI scope must keep {field}=false")

    commands = fixture.get("commands")
    if not isinstance(commands, list):
        raise AssertionError("15.1 CLI commands must be a list")
    names = tuple(command.get("name") for command in commands)
    if names != REQUIRED_COMMANDS:
        raise AssertionError(f"15.1 CLI command order/name mismatch: {names}")
    for command in commands:
        if command.get("read_only") is not True:
            raise AssertionError(f"{command.get('name')} must be read-only")
        if command.get("writes") != []:
            raise AssertionError(f"{command.get('name')} must not declare writes")
        if command.get("output", {}).get("format") != "json":
            raise AssertionError(f"{command.get('name')} must emit JSON")
        argv = command.get("argv")
        if not isinstance(argv, list) or not argv or argv[0] != "fluxctl":
            raise AssertionError(f"{command.get('name')} argv must start with fluxctl")


def validate_no_model_payloads() -> None:
    blocked = []
    runtime_fixture_root = ROOT / "flux" / "tests" / "fixtures" / "runtime_server"
    for path in ROOT.rglob("*"):
        if ".git" in path.parts or not path.is_file():
            continue
        suffix = path.suffix.lower()
        rel = path.relative_to(ROOT)
        rel_text = str(rel).lower()
        if suffix in MODEL_PAYLOAD_SUFFIXES:
            blocked.append(str(path.relative_to(ROOT)))
        elif path.is_relative_to(runtime_fixture_root) and suffix in {".bin", ".mlx"}:
            blocked.append(str(rel))
        elif suffix == ".bin" and any(marker in rel_text for marker in MODEL_BIN_MARKERS):
            blocked.append(str(rel))
    if blocked:
        raise AssertionError(f"model payload files must not be in repo: {blocked}")

    adpt_paths = sorted(ROOT.rglob("*.adpt"))
    allowed_adpt_prefixes = (
        Path("flux/tests/fixtures/adapters"),
        Path("flux/tests/fixtures/training_pipeline"),
    )
    for path in adpt_paths:
        rel = path.relative_to(ROOT)
        if path.is_relative_to(runtime_fixture_root):
            raise AssertionError(f"15.1 runtime server fixtures must not add ADPT payloads: {rel}")
        if not any(str(rel).startswith(str(prefix)) for prefix in allowed_adpt_prefixes):
            raise AssertionError(f"unexpected ADPT payload outside tiny fixtures: {rel}")
        if path.stat().st_size > 2 * 1024 * 1024:
            raise AssertionError(f"ADPT fixture too large for repo: {rel}")


def validate_active_worktree_scope() -> None:
    result = subprocess.run(
        ["git", "status", "--short", "--untracked-files=all"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    blocked = [
        line
        for line in result.stdout.splitlines()
        if OUT_OF_SCOPE_WORKTREE_RE.search(line)
    ]
    if blocked:
        raise AssertionError(f"out-of-scope active worktree paths for 15.1: {blocked}")


def validate_gate_registration() -> None:
    required = "validate_runtime_job_ledger_contract.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.1 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.1 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    validate_doc()
    validate_schema()
    validate_ledger_fixture()
    validate_invalid_external_ref_fixture()
    validate_cli_fixture()
    validate_no_model_payloads()
    validate_active_worktree_scope()
    validate_gate_registration()
    print("runtime job ledger contract validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"runtime job ledger contract validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
