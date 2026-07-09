#!/usr/bin/env python3
"""Run the Phase 14.6 Flux MLX direct generate backend adapter smoke."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import adpt_v1
import run_tiny_mlx_lora_direct_generate_smoke as direct_runner
import validate_tiny_mlx_lora_direct_generate_smoke as direct_validator


ROOT = Path(__file__).resolve().parents[2]
DIRECT_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_direct_generate_smoke.json"
DEFAULT_OUTPUT = ROOT / "benchmarks" / "tiny_mlx_lora_flux_backend_adapter.json"
DOC = ROOT / "docs" / "tiny-mlx-lora-flux-backend-adapter.md"
TASK_ID = "14.6 Flux MLX Direct Generate Backend Adapter"
REPORT_DATE = "2026-07-09"
DEFAULT_RUN_ROOT = adpt_v1.FLUX_MLX_DIRECT_DEFAULT_RUN_ROOT
RUN_MANIFEST_NAME = "flux_mlx_backend_run_manifest.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct-report", type=Path, default=DIRECT_REPORT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--external-run-root", type=Path, default=DEFAULT_RUN_ROOT)
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument(
        "--force-run",
        action="store_true",
        help="rerun MLX generation even when a completed 14.6 manifest exists",
    )
    return parser.parse_args()


def rel_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def sha256_prefixed(path: Path) -> str:
    return f"sha256:{adpt_v1.sha256_file(path)}"


def argv_value(argv: list[str], flag: str) -> str:
    value = direct_runner.argv_value(argv, flag)
    if value is None:
        raise AssertionError(f"command missing {flag}: {argv}")
    return value


def ensure_run_root(run_root: Path, force_run: bool) -> tuple[Path, Path]:
    resolved = adpt_v1.validate_approved_adapter_runtime_path(
        run_root,
        label="14.6 run root",
        operation="Model.generate",
        backend=adpt_v1.FLUX_MLX_DIRECT_BACKEND,
        must_exist=False,
    )
    manifest_path = resolved / RUN_MANIFEST_NAME
    if resolved.exists() and any(resolved.iterdir()) and not manifest_path.exists() and not force_run:
        raise AssertionError(
            f"14.6 external run root is non-empty but has no reusable manifest: {resolved}"
        )
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved, manifest_path


def validate_direct_report(path: Path) -> dict[str, Any]:
    payload = load_json(path)
    direct_validator.validate_payload(payload)
    if payload["task_id"] != direct_runner.TASK_ID:
        raise AssertionError("14.6 input must be the canonical 14.5 direct-generate report")
    if payload["result"]["status"] != "passed":
        raise AssertionError("14.6 requires a passed 14.5 direct-generate smoke")
    if payload["next_unblocked_task"] != "run the read-only test agent for 14.5 Tiny MLX LoRA Direct Generate Smoke":
        raise AssertionError("14.5 report must be in the expected pre-test-agent state")
    return payload


def adapter_from_direct_report(payload: dict[str, Any]) -> adpt_v1.MLXDirectAdapter:
    candidate = payload["input"]["candidate_manifest"]
    adapter = payload["input"]["primary_adapter"]
    config = payload["input"]["adapter_config"]
    base = payload["input"]["base_model"]
    adapter_dir = payload["generation_backend"]["adapter_dir"]
    return adpt_v1.MLXDirectAdapter.from_external(
        adapter_dir=adapter_dir,
        adapter_path=adapter["path"],
        adapter_config_path=config["path"],
        adapter_id=candidate["candidate_id"],
        base_model_id=base["model_id_hint"],
        domain="training",
        status=candidate["status"],
        rank=adapter["rank"],
        dtype="f32",
        adapter_sha256=adapter["sha256"],
        adapter_config_sha256=config["sha256"],
        metadata={
            "source_task_id": payload["task_id"],
            "candidate_manifest_sha256": candidate["sha256"],
            "adapter_sha256": adapter["sha256"],
            "adapter_config_sha256": config["sha256"],
            "runtime_payload": adapter["format"],
        },
    )


def runtime_open_record(model: adpt_v1.Model, open_ms: float) -> dict[str, Any]:
    return {
        "ok": True,
        "operation": "Model.open",
        "backend": model.backend,
        "base_model_id": model.base_model_id,
        "base_path": str(model.base_path),
        "backend_available": model.backend_available,
        "open_ms": round(open_ms, 6),
    }


def benchmark_record(
    *,
    adapter: adpt_v1.MLXDirectAdapter,
    prompt: str,
    load_ms: float,
    attach_ms: float,
    generate: dict[str, Any],
    detach_ms: float,
) -> dict[str, Any]:
    detail = generate["mlx_lm"]
    metrics = detail["metrics"]
    fields = {
        "adapter": adapter.adapter_id,
        "domain": adapter.domain,
        "status": adapter.status,
        "size_mib": adpt_v1.bytes_to_mib(adapter.adapter_path.stat().st_size),
        "load_ms": round(load_ms, 6),
        "mmap_ms": 0.0,
        "prefetch_bytes": 0,
        "prefetch_ms": 0.0,
        "attach_ms": round(attach_ms, 6),
        "first_token_ms": metrics["first_token_ms"],
        "generate_ms": metrics["generate_ms"],
        "detach_ms": round(detach_ms, 6),
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "cache_hit": False,
        "cache_items": 0,
        "mapped_mib": metrics["mapped_mib"],
        "rss_mib": metrics["rss_mib"],
        "backend": adpt_v1.FLUX_MLX_DIRECT_BACKEND,
        "base_model_id": adapter.base_model_id,
        "prompt_hash": adpt_v1.prompt_sha256(prompt),
        "ok": True,
    }
    record = {field: fields[field] for field in adpt_v1.BENCHMARK_V1_FIELDS}
    adpt_v1.validate_benchmark_v1_record(record)
    return record


def reusable_manifest(
    manifest_path: Path,
    *,
    direct_report_hash: str,
    command: list[str],
) -> dict[str, Any] | None:
    if not manifest_path.exists():
        return None
    manifest = load_json(manifest_path)
    if manifest.get("task_id") != TASK_ID:
        return None
    if manifest.get("input", {}).get("direct_generate_report", {}).get("sha256") != direct_report_hash:
        return None
    model_api = manifest.get("model_api")
    if not isinstance(model_api, dict):
        return None
    generate = model_api.get("generate")
    if not isinstance(generate, dict) or generate.get("ok") is not True:
        return None
    detail = generate.get("mlx_lm")
    if not isinstance(detail, dict) or detail.get("command") != command:
        return None
    log_path = Path(detail.get("log_file", ""))
    if not log_path.exists() or adpt_v1.sha256_file(log_path) != detail.get("log_sha256"):
        return None
    return manifest


def run_model_api(
    *,
    direct_report_path: Path,
    direct_report_hash: str,
    direct_report: dict[str, Any],
    run_root: Path,
    manifest_path: Path,
    timeout_seconds: int,
    force_run: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    command_14_5 = direct_report["command"]["argv"]
    prompt = argv_value(command_14_5, "--prompt")
    base_model = direct_report["input"]["base_model"]
    adapter = adapter_from_direct_report(direct_report)

    opened_at = time.perf_counter()
    model = adpt_v1.Model.open(
        direct_report["generation_backend"]["local_base_path"],
        base_model_id=base_model["model_id_hint"],
        backend=adpt_v1.FLUX_MLX_DIRECT_BACKEND,
    )
    open_ms = (time.perf_counter() - opened_at) * 1000.0

    attach_started = time.perf_counter()
    attach = model.attach_adapter(adapter, scale=1.0)
    attach_ms = (time.perf_counter() - attach_started) * 1000.0

    command_request = model.build_flux_mlx_direct_command(
        prompt,
        max_tokens=int(argv_value(command_14_5, "--max-tokens")),
        timeout=timeout_seconds,
        temperature=0.0,
        seed=int(argv_value(command_14_5, "--seed")),
        max_kv_size=int(argv_value(command_14_5, "--max-kv-size")),
    )
    if command_request["command"] != command_14_5:
        raise AssertionError("14.6 backend command must match the 14.5 direct-generate command")

    execution_mode = "executed_flux_mlx_backend_generate"
    failure: dict[str, Any] | None = None
    cached = None if force_run else reusable_manifest(
        manifest_path,
        direct_report_hash=direct_report_hash,
        command=command_request["command"],
    )
    if cached is not None:
        generate = cached["model_api"]["generate"]
        execution_mode = "reused_existing_flux_mlx_backend_manifest"
    else:
        try:
            generate = model.generate(
                prompt,
                max_tokens=command_request["max_tokens"],
                timeout=timeout_seconds,
                temperature=0.0,
                seed=command_request["seed"],
                max_kv_size=command_request["max_kv_size"],
            )
        except adpt_v1.RuntimeAPIError as exc:
            generate = exc.to_json()
            failure = {
                "error": generate["error"],
                "next_repair_task": "repair 14.6 Flux MLX Direct Generate Backend Adapter before continuing",
            }

    detach_started = time.perf_counter()
    detach = model.detach_adapter(adapter.adapter_id)
    detach_ms = (time.perf_counter() - detach_started) * 1000.0
    close = adapter.close()

    model_api = {
        "open": runtime_open_record(model, open_ms),
        "attach": attach,
        "generate": generate,
        "detach": detach,
        "adapter_close": close,
    }
    status = "passed" if generate.get("ok") is True and failure is None else "failed"
    benchmark = (
        benchmark_record(
            adapter=adapter,
            prompt=prompt,
            load_ms=open_ms,
            attach_ms=attach_ms,
            generate=generate,
            detach_ms=detach_ms,
        )
        if status == "passed"
        else None
    )
    manifest = {
        "schema_version": 1,
        "manifest_kind": "flux_mlx_direct_backend_runtime_run",
        "task_id": TASK_ID,
        "created_at": REPORT_DATE + "T00:00:00Z",
        "input": {
            "direct_generate_report": {
                "path": rel_path(direct_report_path),
                "sha256": direct_report_hash,
                "task_id": direct_report["task_id"],
            },
        },
        "command_request": command_request,
        "model_api": model_api,
        "metrics": {
            "model_open_ms": round(open_ms, 6),
            "attach_ms": round(attach_ms, 6),
            "detach_ms": round(detach_ms, 6),
        },
        "result": {
            "status": status,
            "execution_mode": execution_mode,
            "failure_report": failure,
        },
        "benchmark": benchmark,
    }
    if cached is None:
        write_json(manifest_path, manifest)
    else:
        manifest = cached
    return manifest, {
        "prompt": prompt,
        "adapter": adapter,
        "execution_mode": execution_mode,
        "open_ms": open_ms,
        "attach_ms": attach_ms,
        "detach_ms": detach_ms,
    }


def build_report(
    *,
    direct_report_path: Path,
    direct_report_hash: str,
    direct_report: dict[str, Any],
    run_root: Path,
    manifest_path: Path,
    manifest: dict[str, Any],
    run_context: dict[str, Any],
) -> dict[str, Any]:
    result = manifest["result"]
    generate = manifest["model_api"]["generate"]
    artifacts: dict[str, Any] = {
        "external_run_root": str(run_root),
        "run_manifest": {
            "path": str(manifest_path),
            "sha256": sha256_prefixed(manifest_path),
        },
    }
    if generate.get("ok") is True:
        detail = generate["mlx_lm"]
        artifacts["log_file"] = {
            "path": detail["log_file"],
            "sha256": f"sha256:{detail['log_sha256']}",
            "bytes": Path(detail["log_file"]).stat().st_size,
        }

    return {
        "schema_version": 1,
        "task_id": TASK_ID,
        "report_date": REPORT_DATE,
        "policy_doc": rel_path(DOC),
        "input": {
            "direct_generate_report": {
                "path": rel_path(direct_report_path),
                "sha256": direct_report_hash,
                "task_id": direct_report["task_id"],
            },
            "base_model": direct_report["input"]["base_model"],
            "candidate_manifest": direct_report["input"]["candidate_manifest"],
            "primary_adapter": direct_report["input"]["primary_adapter"],
            "adapter_config": direct_report["input"]["adapter_config"],
        },
        "backend_adapter": {
            "backend": adpt_v1.FLUX_MLX_DIRECT_BACKEND,
            "backend_id": "mlx_lm.generate",
            "process_backend": True,
            "native_generate_enabled": False,
            "preserves_model_api_envelope": True,
            "open_attach_generate_detach": [
                "Model.open",
                "Model.attach_adapter",
                "Model.generate",
                "Model.detach_adapter",
            ],
        },
        "command_construction": {
            "matches_14_5_command": manifest["command_request"]["command"] == direct_report["command"]["argv"],
            "command": manifest["command_request"]["command"],
            "bounded_generation": manifest["command_request"]["max_tokens"] <= 8
            and manifest["command_request"]["temperature"] == "0"
            and manifest["command_request"]["seed"] == 1
            and manifest["command_request"]["max_kv_size"] == 128,
            "timeout_seconds": manifest["command_request"]["timeout_seconds"],
        },
        "model_api": manifest["model_api"],
        "metrics": manifest["metrics"],
        "benchmark": manifest["benchmark"],
        "artifacts": artifacts,
        "result": result,
        "safety": {
            "training_rerun": False,
            "packages_installed": False,
            "model_downloads_attempted": False,
            "dataset_downloads_attempted": False,
            "network_access_attempted": False,
            "adapter_payload_converted": False,
            "gguf_payload_created": False,
            "large_adapter_artifacts_copied_to_repo": False,
            "system_disk_model_writes_attempted": False,
            "system_disk_model_write_targets": [],
            "uses_existing_14_2_adapter": True,
            "uses_existing_14_1_base": True,
            "execution_mode": run_context["execution_mode"],
        },
        "next_unblocked_task": "run the read-only test agent for 14.6 Flux MLX Direct Generate Backend Adapter"
        if result["status"] == "passed"
        else "repair 14.6 Flux MLX Direct Generate Backend Adapter",
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    direct_report_path = args.direct_report.resolve()
    direct_report = validate_direct_report(direct_report_path)
    direct_report_hash = sha256_prefixed(direct_report_path)
    run_root, manifest_path = ensure_run_root(args.external_run_root, args.force_run)
    manifest, run_context = run_model_api(
        direct_report_path=direct_report_path,
        direct_report_hash=direct_report_hash,
        direct_report=direct_report,
        run_root=run_root,
        manifest_path=manifest_path,
        timeout_seconds=args.timeout_seconds,
        force_run=args.force_run,
    )
    report = build_report(
        direct_report_path=direct_report_path,
        direct_report_hash=direct_report_hash,
        direct_report=direct_report,
        run_root=run_root,
        manifest_path=manifest_path,
        manifest=manifest,
        run_context=run_context,
    )
    write_json(args.output, report)
    return report


def main() -> int:
    args = parse_args()
    report = run(args)
    print(json.dumps({"output": rel_path(args.output), "task_id": TASK_ID, "status": report["result"]["status"]}, sort_keys=True))
    return 0 if report["result"]["status"] == "passed" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"tiny MLX LoRA Flux backend adapter failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
