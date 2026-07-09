#!/usr/bin/env python3
"""Validate Phase 12.1 router/registry/cache native generate E2E trace."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner
import run_router_registry_cache_native_generate_e2e as runner


ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "flux" / "tests" / "run_router_registry_cache_native_generate_e2e.py"
BENCHMARK = ROOT / "benchmarks" / "router_registry_cache_native_generate_e2e.json"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
REGRESSION_GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

EXPECTED_CLEANUP_ORDER = [
    "llama_sampler_free",
    "llama_batch_free_generation",
    "llama_batch_free_prompt",
    "llama_set_adapters_lora_NULL",
    "llama_adapter_lora_free",
    "llama_free",
    "llama_model_free",
    "llama_backend_free",
]


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing 12.1 E2E trace JSON: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("12.1 E2E trace must be a JSON object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def require_numeric(value: dict[str, Any], field: str, *, positive: bool = False) -> None:
    item = value.get(field)
    if not isinstance(item, (int, float)) or isinstance(item, bool):
        raise AssertionError(f"{field} must be numeric: {item!r}")
    if positive and item <= 0:
        raise AssertionError(f"{field} must be positive: {item!r}")
    if not positive and item < 0:
        raise AssertionError(f"{field} must be non-negative: {item!r}")


def assert_close(actual: float, expected: float, label: str, tolerance: float = 0.000001) -> None:
    if abs(float(actual) - float(expected)) > tolerance:
        raise AssertionError(f"{label} mismatch: {actual} != {expected}")


def scan_payload_for_cli_markers(value: Any, path: str = "$") -> None:
    forbidden = ("llama-cli", "llama_cpp_cli", "LLAMACPP_CLI_BACKEND")
    if isinstance(value, str):
        present = [item for item in forbidden if item in value]
        if present:
            raise AssertionError(f"payload field {path} contains forbidden CLI marker: {present}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            scan_payload_for_cli_markers(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            scan_payload_for_cli_markers(item, f"{path}.{key}")


def path_is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_approved_model_path(path: Path) -> None:
    resolved = path.resolve()
    if str(resolved).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"model fixture path is on system data volume: {resolved}")
    approved_roots = [
        root.resolve() for root in adpt_v1.APPROVED_MODEL_FIXTURE_ROOTS if root.exists()
    ]
    if not any(path_is_within(resolved, root) or resolved == root for root in approved_roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {resolved}")


def validate_source_markers() -> None:
    text = RUNNER.read_text(encoding="utf-8")
    required = (
        "12.1 Router/Registry/Cache Native Generate E2E",
        "LAW_ROUTER_RULES",
        "adpt_v1.KeywordRouter",
        "adpt_v1.AdapterRegistry.scan",
        "cache.get_with_accounting",
        "adpt_v1.Adapter.from_mmap",
        "adpt_v1.Model.open",
        "backend=adpt_v1.LLAMACPP_C_API_BACKEND",
        "model.attach_adapter",
        "model.generate",
        "model.detach_adapter",
        "fallback_backend=null",
        "trace_schema",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"12.1 runner missing required source markers: {missing}")
    forbidden = (
        "import subprocess",
        "subprocess.",
        "LLAMACPP_CLI_BACKEND",
        "run_llamacpp_c_api_backend_comparison",
        "shutil.which",
    )
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"12.1 runner contains forbidden CLI/process markers: {present}")


def validate_gate_entry() -> None:
    required = "validate_router_registry_cache_native_generate_e2e.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 12.1 validator")
    if required not in REGRESSION_GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 12.1 validator")


def validate_schema(payload: dict[str, Any]) -> None:
    if set(payload) != set(runner.TRACE_FIELDS):
        raise AssertionError(
            "12.1 trace field schema drifted: "
            f"missing={sorted(set(runner.TRACE_FIELDS) - set(payload))} "
            f"extra={sorted(set(payload) - set(runner.TRACE_FIELDS))}"
        )
    trace_schema = payload["trace_schema"]
    if trace_schema["fields"] != list(runner.TRACE_FIELDS):
        raise AssertionError("trace_schema.fields mismatch")
    if trace_schema["benchmark_fields"] != list(adpt_v1.BENCHMARK_V1_FIELDS):
        raise AssertionError("trace_schema.benchmark_fields mismatch")


def validate_top_level(payload: dict[str, Any]) -> None:
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != runner.TASK_ID:
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("12.1 trace ok must be true")
    if payload["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("12.1 backend must be llama.cpp-c-api")
    if payload["prompt_hash"] != adpt_v1.prompt_sha256(payload["prompt"]):
        raise AssertionError("prompt_hash mismatch")
    if payload["max_tokens"] <= 0 or payload["max_tokens"] > runner.NATIVE_MAX_SUPPORTED_TOKENS:
        raise AssertionError("bounded token budget violated")
    limits = payload["limits"]
    require_fields(
        limits,
        (
            "native_max_supported_tokens",
            "requested_threads",
            "requested_ctx_size",
            "timeout_s",
            "unbounded_token_stream",
        ),
        "limits",
    )
    if limits["native_max_supported_tokens"] != runner.NATIVE_MAX_SUPPORTED_TOKENS:
        raise AssertionError("native max token limit mismatch")
    if limits["unbounded_token_stream"] is not False:
        raise AssertionError("12.1 trace must explicitly reject unbounded token streams")
    for field in ("requested_threads", "requested_ctx_size", "timeout_s"):
        require_numeric(limits, field, positive=True)


def validate_registry_and_router(payload: dict[str, Any]) -> None:
    registry = payload["registry"]
    require_fields(
        registry,
        (
            "root",
            "entry_count",
            "registry_ms",
            "count_by_status",
            "count_by_domain",
            "selected",
        ),
        "registry",
    )
    if registry["entry_count"] < 1:
        raise AssertionError("registry must contain at least one adapter")
    if registry["count_by_domain"].get("law") != 1:
        raise AssertionError(f"registry must expose exactly one Law adapter: {registry}")
    selected = registry["selected"]
    expected_selected = {
        "adapter_id": lora_runner.LORA_ADAPTER_ID,
        "domain": "law",
        "status": "candidate",
        "version": "v1",
        "base_model_id": lora_runner.BASE_MODEL_ID,
        "valid_from": "2026-07-08",
    }
    for field, expected in expected_selected.items():
        if selected[field] != expected:
            raise AssertionError(f"registry selected {field} mismatch: {selected[field]} != {expected}")
    if Path(selected["path"]).resolve() != lora_runner.REAL_ADPT.resolve():
        raise AssertionError("registry selected path must be the Law LoRA ADPT fixture")

    decision = payload["router_decision"]
    require_fields(
        decision,
        (
            "router",
            "ruleset",
            "base_model_id",
            "as_of",
            "top_k",
            "route_ms",
            "domain_candidates",
            "selected_adapters",
            "selected_adapter_id",
        ),
        "router_decision",
    )
    if decision["router"] != "v0_keyword" or decision["ruleset"] != "phase12_law_native_e2e":
        raise AssertionError("12.1 must use the explicit Law keyword router ruleset")
    if decision["base_model_id"] != lora_runner.BASE_MODEL_ID:
        raise AssertionError("router base_model_id mismatch")
    if decision["selected_adapter_id"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("router did not select the Law LoRA adapter")
    if len(decision["selected_adapters"]) != 1:
        raise AssertionError("12.1 trace must select exactly one adapter")
    selected_candidate = decision["selected_adapters"][0]
    expected_candidate_fields = {
        "adapter_id",
        "base_model_id",
        "domain",
        "rationale",
        "score",
        "status",
        "version",
    }
    if set(selected_candidate) != expected_candidate_fields:
        raise AssertionError(f"router candidate field mismatch: {selected_candidate}")
    if selected_candidate["adapter_id"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("selected router candidate adapter id mismatch")
    if selected_candidate["domain"] != "law" or selected_candidate["status"] != "candidate":
        raise AssertionError("selected router candidate domain/status mismatch")
    if selected_candidate["base_model_id"] != lora_runner.BASE_MODEL_ID:
        raise AssertionError("selected router candidate base mismatch")
    if not isinstance(selected_candidate["score"], (int, float)) or selected_candidate["score"] <= 0:
        raise AssertionError("selected router candidate score must be positive")
    if not isinstance(selected_candidate["rationale"], list) or not selected_candidate["rationale"]:
        raise AssertionError("selected router candidate rationale must be non-empty")
    if not decision["domain_candidates"]:
        raise AssertionError("router_decision must include domain candidates")
    domain = decision["domain_candidates"][0]
    adpt_v1._validate_router_domain_json(domain, "router_decision.domain_candidates[0]")
    if domain["domain"] != "law":
        raise AssertionError("top routed domain must be law")


def validate_selected_adapter(payload: dict[str, Any]) -> tuple[Path, Path, Path]:
    selected = payload["selected_adapter"]
    require_fields(
        selected,
        (
            "adapter_id",
            "path",
            "relative_path",
            "bytes",
            "sha256",
            "metadata",
            "registry_status",
            "registry_domain",
            "registry_version",
            "registry_valid_from",
            "base_model_id",
            "rank",
            "dtype",
            "runtime_bridge",
            "approved_real_lora_bridge",
        ),
        "selected_adapter",
    )
    adapter_path = Path(selected["path"]).resolve()
    if adapter_path != lora_runner.REAL_ADPT.resolve():
        raise AssertionError("selected adapter path mismatch")
    if selected["adapter_id"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("selected adapter id mismatch")
    if selected["registry_domain"] != "law" or selected["registry_status"] != "candidate":
        raise AssertionError("selected adapter registry domain/status mismatch")
    if selected["registry_version"] != "v1" or selected["base_model_id"] != lora_runner.BASE_MODEL_ID:
        raise AssertionError("selected adapter version/base mismatch")
    if selected["bytes"] != adapter_path.stat().st_size:
        raise AssertionError("selected adapter byte count mismatch")
    if selected["sha256"] != adpt_v1.sha256_file(adapter_path):
        raise AssertionError("selected adapter sha256 mismatch")
    if selected["metadata"]["adapter_id"] != selected["adapter_id"]:
        raise AssertionError("selected adapter metadata id mismatch")
    bridge = selected["runtime_bridge"]
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    approved = selected["approved_real_lora_bridge"]
    if not all(approved[field] is True for field in ("adapter_id", "domain", "status")):
        raise AssertionError(f"selected ADPT did not resolve to approved Law LoRA bridge: {approved}")
    base_path = Path(approved["base_path"]).resolve()
    lora_path = Path(approved["lora_path"]).resolve()
    validate_approved_model_path(base_path)
    validate_approved_model_path(lora_path)
    if base_path.stat().st_size != lora_runner.BASE_EXPECTED_BYTES:
        raise AssertionError("base fixture byte count mismatch")
    if lora_path.stat().st_size != lora_runner.LORA_EXPECTED_BYTES:
        raise AssertionError("LoRA fixture byte count mismatch")
    if approved["base_sha256"] != lora_runner.BASE_EXPECTED_SHA256:
        raise AssertionError("base fixture sha256 mismatch")
    if approved["lora_sha256"] != lora_runner.LORA_EXPECTED_SHA256:
        raise AssertionError("LoRA fixture sha256 mismatch")
    if Path(bridge["uri"]).resolve() != lora_path:
        raise AssertionError("runtime_bridge LoRA path mismatch")
    if Path(bridge["base_model"]["uri"]).resolve() != base_path:
        raise AssertionError("runtime_bridge base path mismatch")
    return adapter_path, base_path, lora_path


def validate_cache(payload: dict[str, Any], adapter_path: Path) -> None:
    cache = payload["cache"]
    require_fields(cache, ("policy", "before", "lookup", "after_lookup", "after_close"), "cache")
    if cache["policy"] != {
        "max_items": 1,
        "max_memory_bytes": adapter_path.stat().st_size,
    }:
        raise AssertionError(f"cache policy mismatch: {cache['policy']}")
    before = cache["before"]
    if before["cache_items"] != 0 or before["mapped_bytes"] != 0:
        raise AssertionError("cache must be empty before lookup")
    if before["hits"] != 0 or before["misses"] != 0 or before["evictions"] != 0:
        raise AssertionError("cache counters must start at zero")
    lookup = cache["lookup"]
    if lookup["adapter_id"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("cache lookup adapter id mismatch")
    if lookup["cache_hit"] is not False or lookup["cache_miss"] is not True:
        raise AssertionError("first 12.1 cache lookup must be a miss")
    accounting = lookup["resident_item_accounting"]
    if accounting["cache_items_after_lookup"] != 1:
        raise AssertionError("cache resident item count after lookup must be 1")
    if accounting["mapped_bytes"] != adapter_path.stat().st_size:
        raise AssertionError("cache mapped bytes must equal selected ADPT size")
    if accounting["logical_adapter_bytes"] <= 0 or accounting["estimated_resident_bytes"] <= 0:
        raise AssertionError("cache logical/resident accounting must be positive")
    if accounting["mmap_open"] is not True:
        raise AssertionError("selected adapter mmap must be open before cache close")
    after_lookup = cache["after_lookup"]
    if after_lookup["cache_items"] != 1:
        raise AssertionError("cache after_lookup cache_items mismatch")
    if after_lookup["mapped_bytes"] != accounting["mapped_bytes"]:
        raise AssertionError("cache after_lookup mapped_bytes mismatch")
    if after_lookup["hits"] != 0 or after_lookup["misses"] != 1 or after_lookup["evictions"] != 0:
        raise AssertionError("cache hit/miss/eviction counters inconsistent after lookup")
    after_close = cache["after_close"]
    if after_close["cache_items"] != 0 or after_close["mapped_bytes"] != 0:
        raise AssertionError("cache must be empty after close")
    if after_close["hits"] != 0 or after_close["misses"] != 1 or after_close["evictions"] != 0:
        raise AssertionError("cache counters changed unexpectedly after close")


def validate_model_api_and_native(
    payload: dict[str, Any],
    *,
    base_path: Path,
    lora_path: Path,
) -> None:
    model_api = payload["model_api"]
    require_fields(model_api, ("open", "attach", "generate", "detach"), "model_api")
    if model_api["open"]["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("Model.open backend mismatch")
    if Path(model_api["open"]["base_path"]).resolve() != base_path:
        raise AssertionError("Model.open base path mismatch")
    adpt_v1.validate_runtime_success_response(model_api["attach"])
    adpt_v1.validate_runtime_generate_response(model_api["generate"])
    adpt_v1.validate_runtime_success_response(model_api["detach"])
    if not model_api["attach"]["attached_adapters"]:
        raise AssertionError("attach response must include the Law adapter")
    if not model_api["generate"]["attached_adapters"]:
        raise AssertionError("generate response must preserve attached adapter state")
    if model_api["detach"]["attached_adapters"]:
        raise AssertionError("detach must leave no attached adapters")
    if "llama_cpp_cli" in model_api["generate"]:
        raise AssertionError("C API generate response must not include CLI detail")

    detail = payload["native_generate_detail"]
    if model_api["generate"]["llama_cpp_c_api"] != detail:
        raise AssertionError("native_generate_detail must match Model.generate detail")
    if detail["native_generate_enabled"] is not True:
        raise AssertionError("native generation must be enabled")
    if detail["fallback_backend"] is not None or detail["fallback_reason"] is not None:
        raise AssertionError("native generation fallback_backend/fallback_reason must be null")
    native_command = detail["native_command"]
    if not isinstance(native_command, list) or any("llama-cli" in item for item in native_command):
        raise AssertionError(f"native command must not call CLI fallback: {native_command}")
    if Path(detail["base_model_path"]).resolve() != base_path:
        raise AssertionError("native detail base model path mismatch")
    if Path(detail["lora_path"]).resolve() != lora_path:
        raise AssertionError("native detail LoRA path mismatch")
    if detail["adapter_id"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("native detail adapter id mismatch")
    if detail["generated_tokens"] <= 0 or detail["generated_tokens"] > payload["max_tokens"]:
        raise AssertionError("native generated token count must be positive and bounded")
    if detail["model_use_mmap"] is not True or detail["model_use_mlock"] is not False:
        raise AssertionError("native mmap/mlock flags drifted")
    if detail["model_n_gpu_layers"] != 0:
        raise AssertionError("native generation must keep n_gpu_layers=0")
    if detail["cleanup_order"] != EXPECTED_CLEANUP_ORDER:
        raise AssertionError(f"native cleanup order mismatch: {detail['cleanup_order']}")
    metrics = detail["metrics"]
    for field in (
        "first_token_ms",
        "generate_ms",
        "prompt_decode_ms",
        "wall_ms",
        "rss_mib",
        "mapped_mib",
        "generation_tps",
    ):
        require_numeric(metrics, field, positive=True)


def validate_benchmark(payload: dict[str, Any]) -> None:
    benchmark = payload["benchmark"]
    adpt_v1.validate_benchmark_v1_record(benchmark)
    if benchmark["adapter"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("benchmark adapter mismatch")
    if benchmark["domain"] != "law" or benchmark["status"] != "candidate":
        raise AssertionError("benchmark domain/status mismatch")
    if benchmark["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("benchmark backend mismatch")
    if benchmark["base_model_id"] != lora_runner.BASE_MODEL_ID:
        raise AssertionError("benchmark base model mismatch")
    if benchmark["prompt_hash"] != payload["prompt_hash"]:
        raise AssertionError("benchmark prompt hash mismatch")
    if benchmark["cache_hit"] is not False or benchmark["cache_items"] != 1:
        raise AssertionError("benchmark cache fields must reflect first cache miss")
    if benchmark["ok"] is not True:
        raise AssertionError("benchmark ok must be true")
    for field in ("load_ms", "mmap_ms", "attach_ms", "first_token_ms", "generate_ms", "rss_mib", "mapped_mib"):
        require_numeric(benchmark, field, positive=True)
    require_numeric(benchmark, "detach_ms")
    native_metrics = payload["native_generate_detail"]["metrics"]
    assert_close(benchmark["first_token_ms"], native_metrics["first_token_ms"], "benchmark first_token_ms")
    assert_close(benchmark["generate_ms"], native_metrics["generate_ms"], "benchmark generate_ms")


def validate_cleanup(payload: dict[str, Any]) -> None:
    cleanup = payload["cleanup"]
    require_fields(
        cleanup,
        (
            "detach_called",
            "detach_empty",
            "adapter_mmap_open_before_cache_close",
            "cache_empty_after_close",
            "cache_mapped_bytes_after_close",
            "fallback_backend",
            "native_cleanup_order",
            "active_lora_count_after_detach",
        ),
        "cleanup",
    )
    if cleanup["detach_called"] is not True or cleanup["detach_empty"] is not True:
        raise AssertionError("cleanup must report successful empty detach")
    if cleanup["adapter_mmap_open_before_cache_close"] is not True:
        raise AssertionError("cleanup must prove selected mmap stayed open through generation")
    if cleanup["cache_empty_after_close"] is not True or cleanup["cache_mapped_bytes_after_close"] != 0:
        raise AssertionError("cleanup must close cache resident items")
    if cleanup["fallback_backend"] is not None:
        raise AssertionError("cleanup fallback_backend must be null")
    if cleanup["native_cleanup_order"] != EXPECTED_CLEANUP_ORDER:
        raise AssertionError("cleanup native order mismatch")
    if cleanup["active_lora_count_after_detach"] != 0:
        raise AssertionError("native active LoRA count after detach must be 0")


def validate_payload(payload: dict[str, Any]) -> None:
    validate_schema(payload)
    validate_top_level(payload)
    validate_registry_and_router(payload)
    adapter_path, base_path, lora_path = validate_selected_adapter(payload)
    validate_cache(payload, adapter_path)
    validate_model_api_and_native(payload, base_path=base_path, lora_path=lora_path)
    validate_benchmark(payload)
    validate_cleanup(payload)
    scan_payload_for_cli_markers(payload)


def validate_ephemeral_rerun(payload: dict[str, Any]) -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-router-native-e2e-") as temp_dir:
        output = Path(temp_dir) / "router_native_e2e.json"
        subprocess.check_call(
            [
                sys.executable,
                "flux/tests/run_router_registry_cache_native_generate_e2e.py",
                "--output",
                str(output),
                "--registry-root",
                payload["registry"]["root"],
                "--prompt",
                payload["prompt"],
                "--tokens",
                str(payload["max_tokens"]),
                "--ctx-size",
                str(payload["limits"]["requested_ctx_size"]),
                "--threads",
                str(payload["limits"]["requested_threads"]),
                "--timeout",
                str(payload["limits"]["timeout_s"]),
                "--top-k",
                str(payload["router_decision"]["top_k"]),
                "--as-of",
                payload["router_decision"]["as_of"],
            ],
            cwd=ROOT,
            env=env,
            timeout=240,
        )
        validate_payload(load_json(output))
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("12.1 validator changed repo status during ephemeral rerun")


def main() -> int:
    validate_source_markers()
    validate_gate_entry()
    payload = load_json(BENCHMARK)
    validate_payload(payload)
    validate_ephemeral_rerun(payload)
    print("router/registry/cache native generate E2E validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        json.JSONDecodeError,
        subprocess.SubprocessError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"router/registry/cache native generate E2E validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
