#!/usr/bin/env python3
"""Run the Phase 14.5 tiny MLX LoRA direct generate smoke."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_runtime_payload_preflight as payload_preflight
import run_tiny_mlx_lora_training_smoke as training_smoke


ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_runtime_payload_preflight.json"
DEFAULT_OUTPUT = ROOT / "benchmarks" / "tiny_mlx_lora_direct_generate_smoke.json"
DOC = ROOT / "docs" / "tiny-mlx-lora-direct-generate-smoke.md"
TASK_ID = "14.5 Tiny MLX LoRA Direct Generate Smoke"
REPORT_DATE = "2026-07-09"

EXTERNAL_RUNTIME_ROOT = Path("/Volumes/Mac/2T\u8bad\u7ec3ai\u8ba1\u5212/adapter-runtime")
DEFAULT_RUN_ROOT = EXTERNAL_RUNTIME_ROOT / "generation" / "tiny_mlx_lora_direct_generate_14_5"
RUN_MANIFEST_NAME = "runtime_run_manifest.json"
REQUIRED_BOUNDS = {
    "--max-tokens": "8",
    "--temp": "0",
    "--seed": "1",
    "--max-kv-size": "128",
}
OFFLINE_ENV = {
    "HF_HUB_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "TOKENIZERS_PARALLELISM": "false",
    "HF_HUB_DISABLE_XET": "1",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", type=Path, default=PREFLIGHT_REPORT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--external-run-root", type=Path, default=DEFAULT_RUN_ROOT)
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument(
        "--force-run",
        action="store_true",
        help="rerun generation even when a completed external run manifest exists",
    )
    return parser.parse_args()


def rel_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def path_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def require_external_path(path: Path | str, label: str) -> Path:
    resolved = Path(path).resolve()
    training_smoke.require_external_path(resolved, label)
    return resolved


def require_declared_external_path(path: Path | str, label: str) -> Path:
    declared = Path(path)
    if not declared.is_absolute():
        raise AssertionError(f"{label} must be absolute: {declared}")
    if not any(declared == root or root in declared.parents for root in training_smoke.PLAN_ROOTS):
        raise AssertionError(f"{label} must be declared under an approved 2T plan volume: {declared}")
    if not declared.exists():
        raise AssertionError(f"{label} does not exist: {declared}")
    return declared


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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def sha256_text(text: str) -> str:
    return f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"


def argv_value(argv: list[str], flag: str) -> str | None:
    try:
        return argv[argv.index(flag) + 1]
    except (ValueError, IndexError):
        return None


def validate_preflight(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("task_id") != payload_preflight.TASK_ID:
        raise AssertionError("14.5 input must be the canonical 14.4 preflight report")
    decision = payload.get("preflight_decision")
    if not isinstance(decision, dict):
        raise AssertionError("14.4 preflight_decision missing")
    if decision.get("status") != "selected_next_path":
        raise AssertionError(f"14.4 did not select a next path: {decision}")
    if decision.get("selected_option_id") != "flux_mlx_direct_safetensors_generate_backend":
        raise AssertionError("14.5 must use the MLX direct safetensors backend selected by 14.4")
    if decision.get("next_implementation_task") != TASK_ID:
        raise AssertionError("14.4 preflight does not point at 14.5")

    options = payload.get("options")
    if not isinstance(options, dict):
        raise AssertionError("14.4 options missing")
    mlx_option = options.get("mlx_direct_backend")
    if not isinstance(mlx_option, dict) or mlx_option.get("status") != "selected_next_path":
        raise AssertionError("14.4 MLX direct backend option is not selected")

    command = mlx_option.get("bounded_generate_command_template")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("14.4 bounded_generate_command_template must be a string array")
    if command[:4] != [mlx_option["external_mlx_python"], "-m", "mlx_lm", "generate"]:
        raise AssertionError("14.5 command must use mlx_lm.generate from the selected external venv")
    for flag, expected in REQUIRED_BOUNDS.items():
        if argv_value(command, flag) != expected:
            raise AssertionError(f"14.5 command must keep {flag}={expected}")
    if "--adapter-path" not in command or "--model" not in command or "--prompt" not in command:
        raise AssertionError("14.5 command must bind model, adapter, and prompt")
    if "--prompt-cache-file" in command:
        raise AssertionError("14.5 must not write a prompt cache file")
    if "--train" in command or "lora" == command[3]:
        raise AssertionError("14.5 must be a generate command, not training")

    require_declared_external_path(mlx_option["external_mlx_python"], "external MLX python")
    base_path = require_external_path(argv_value(command, "--model") or "", "14.5 base model")
    adapter_dir = require_external_path(argv_value(command, "--adapter-path") or "", "14.5 adapter dir")
    adapter_path = require_external_path(mlx_option["adapter_path"], "14.5 primary adapter")
    adapter_config = require_external_path(payload["input"]["adapter_config"]["path"], "14.5 adapter config")
    if not adapter_path.exists() or not adapter_config.exists():
        raise AssertionError("14.5 adapter artifacts are missing")
    if adapter_path.parent != adapter_dir or adapter_config.parent != adapter_dir:
        raise AssertionError("14.5 adapter dir must contain the selected adapter artifacts")
    if sha256_file(adapter_path) != payload["input"]["primary_adapter"]["sha256"]:
        raise AssertionError("14.5 primary adapter hash mismatch")
    if sha256_file(adapter_config) != payload["input"]["adapter_config"]["sha256"]:
        raise AssertionError("14.5 adapter config hash mismatch")
    if not base_path.exists() or base_path.suffix == ".gguf":
        raise AssertionError("14.5 requires the local MLX/HF safetensors base, not GGUF")
    if "mlx-community/Qwen2.5-3B-Instruct-4bit" in command:
        raise AssertionError("14.5 command must use a local snapshot path, not a remote model id")
    return mlx_option


def build_environment(run_root: Path) -> dict[str, str]:
    run_root = require_external_path(run_root, "14.5 run root")
    hf_home = run_root / "hf_cache"
    env = os.environ.copy()
    env.update(OFFLINE_ENV)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["HF_HOME"] = str(hf_home)
    env["HF_HUB_CACHE"] = str(hf_home / "hub")
    env["TRANSFORMERS_CACHE"] = str(hf_home / "transformers")
    env["XDG_CACHE_HOME"] = str(run_root / "xdg_cache")
    env["TMPDIR"] = str(run_root / "tmp")
    env["HOME"] = str(run_root / "home")
    env["NO_COLOR"] = "1"
    for key in ("HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE", "XDG_CACHE_HOME", "TMPDIR", "HOME"):
        require_external_path(env[key], key)
        Path(env[key]).mkdir(parents=True, exist_ok=True)
    return env


def offline_env_record(env: dict[str, str]) -> dict[str, str]:
    keys = (
        "HF_HUB_OFFLINE",
        "HF_DATASETS_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "TOKENIZERS_PARALLELISM",
        "HF_HUB_DISABLE_XET",
        "HF_HOME",
        "HF_HUB_CACHE",
        "TRANSFORMERS_CACHE",
        "XDG_CACHE_HOME",
        "TMPDIR",
        "HOME",
        "NO_COLOR",
    )
    return {key: env[key] for key in keys}


def command_result_from_existing(manifest: dict[str, Any], preflight_hash: str, command: list[str]) -> dict[str, Any] | None:
    if manifest.get("preflight_report", {}).get("sha256") != preflight_hash:
        return None
    if manifest.get("command", {}).get("argv") != command:
        return None
    command_result = manifest.get("command")
    generation = manifest.get("generation")
    if not isinstance(command_result, dict) or not isinstance(generation, dict):
        return None
    log_path = Path(command_result.get("log_file", ""))
    if not log_path.exists() or sha256_file(log_path) != command_result.get("log_sha256"):
        return None
    return {
        "mode": "executed_mlx_generate",
        "command": command_result,
        "generation": generation,
    }


def ensure_run_root(run_root: Path, force_run: bool) -> tuple[Path, Path, Path]:
    run_root = require_external_path(run_root, "14.5 run root")
    manifest_path = run_root / RUN_MANIFEST_NAME
    if run_root.exists() and any(run_root.iterdir()) and not manifest_path.exists() and not force_run:
        raise AssertionError(
            f"14.5 external run root is non-empty but has no reusable manifest: {run_root}"
        )
    logs_dir = run_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return run_root, logs_dir, manifest_path


def run_generate(command: list[str], env: dict[str, str], logs_dir: Path, timeout_seconds: int) -> dict[str, Any]:
    log_path = logs_dir / "mlx_lora_direct_generate_smoke.log"
    started = time.time()
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    stdout = ""
    returncode: int | None
    timed_out = False
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        log.write("$ " + " ".join(command) + "\n\n")
        log.flush()
        try:
            completed = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout_seconds,
                check=False,
            )
            stdout = completed.stdout or ""
            returncode = completed.returncode
        except subprocess.TimeoutExpired as exc:
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "replace")
            returncode = None
            timed_out = True
        log.write(stdout)
        if timed_out:
            log.write(f"\nTIMEOUT after {timeout_seconds} seconds\n")

    elapsed = time.time() - started
    print(stdout)
    return {
        "argv": command,
        "cwd": str(ROOT),
        "returncode": returncode,
        "timed_out": timed_out,
        "timeout_seconds": timeout_seconds,
        "elapsed_seconds": round(elapsed, 3),
        "started_at": started_at,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "log_file": str(log_path.resolve()),
        "log_sha256": sha256_file(log_path),
        "stdout_sha256": sha256_text(stdout),
        "stdout_line_count": len(stdout.splitlines()),
        "stdout_tail": stdout[-4000:],
    }


def generation_result(command_result: dict[str, Any]) -> dict[str, Any]:
    output = str(command_result.get("stdout_tail", "")).strip()
    passed = command_result.get("returncode") == 0 and command_result.get("timed_out") is False and bool(output)
    result: dict[str, Any] = {
        "status": "passed" if passed else "failed",
        "generated_text": output,
        "generated_text_sha256": sha256_text(output),
        "generated_text_chars": len(output),
        "adapter_attached": passed,
        "backend": "mlx_lm.generate",
    }
    if not passed:
        reasons: list[str] = []
        if command_result.get("timed_out") is True:
            reasons.append("mlx_lm.generate timed out")
        if command_result.get("returncode") != 0:
            reasons.append(f"mlx_lm.generate returned {command_result.get('returncode')}")
        if not output:
            reasons.append("mlx_lm.generate produced empty output")
        result["failure_report"] = {
            "reasons": reasons,
            "next_repair_task": "investigate 14.5 MLX direct generate failure before adding a Flux MLX backend adapter",
        }
    else:
        result["failure_report"] = None
    return result


def build_run_manifest(
    *,
    preflight_path: Path,
    preflight_hash: str,
    command_result: dict[str, Any],
    generation: dict[str, Any],
    env_record: dict[str, str],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "manifest_kind": "tiny_mlx_lora_direct_generate_runtime_run",
        "task_id": TASK_ID,
        "created_at": REPORT_DATE + "T00:00:00Z",
        "preflight_report": {
            "path": rel_path(preflight_path),
            "sha256": preflight_hash,
        },
        "command": command_result,
        "generation": generation,
        "offline_environment": env_record,
    }


def build_report(
    *,
    preflight_path: Path,
    preflight: dict[str, Any],
    mlx_option: dict[str, Any],
    run_root: Path,
    manifest_path: Path,
    manifest: dict[str, Any],
    execution_mode: str,
) -> dict[str, Any]:
    command_result = manifest["command"]
    generation = manifest["generation"]
    status = generation["status"]
    return {
        "schema_version": 1,
        "task_id": TASK_ID,
        "report_date": REPORT_DATE,
        "policy_doc": rel_path(DOC),
        "input": {
            "runtime_payload_preflight": {
                "path": rel_path(preflight_path),
                "sha256": sha256_file(preflight_path),
                "task_id": preflight["task_id"],
                "selected_option_id": preflight["preflight_decision"]["selected_option_id"],
            },
            "candidate_manifest": preflight["input"]["candidate_manifest"],
            "base_model": preflight["input"]["base_model"],
            "adapter_config": preflight["input"]["adapter_config"],
            "primary_adapter": preflight["input"]["primary_adapter"],
        },
        "generation_backend": {
            "backend_id": "mlx_lm.generate",
            "python": mlx_option["external_mlx_python"],
            "package_versions": mlx_option["package_versions"],
            "local_base_path": mlx_option["local_base_path"],
            "adapter_dir": mlx_option["adapter_dir"],
        },
        "bounded_generation": {
            "max_tokens": 8,
            "temperature": 0,
            "seed": 1,
            "max_kv_size": 128,
            "timeout_seconds": command_result["timeout_seconds"],
        },
        "command": command_result,
        "offline_environment": manifest["offline_environment"],
        "artifacts": {
            "external_run_root": str(run_root.resolve()),
            "run_manifest": {
                "path": str(manifest_path.resolve()),
                "sha256": sha256_file(manifest_path),
            },
            "log_file": {
                "path": command_result["log_file"],
                "sha256": command_result["log_sha256"],
                "bytes": Path(command_result["log_file"]).stat().st_size,
            },
        },
        "result": {
            "status": status,
            "returncode": command_result["returncode"],
            "timed_out": command_result["timed_out"],
            "generation": generation,
            "execution_mode": execution_mode,
        },
        "safety": {
            "training_rerun": False,
            "generation_run": execution_mode == "executed_mlx_generate",
            "packages_installed": False,
            "model_downloads_attempted": False,
            "dataset_downloads_attempted": False,
            "network_access_attempted": False,
            "adapter_payload_converted": False,
            "gguf_payload_created": False,
            "large_adapter_artifacts_copied_to_repo": False,
            "system_disk_model_writes_attempted": False,
            "system_disk_model_write_targets": [],
        },
        "next_unblocked_task": "run the read-only test agent for 14.5 Tiny MLX LoRA Direct Generate Smoke"
        if status == "passed"
        else "repair 14.5 Tiny MLX LoRA Direct Generate Smoke",
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    preflight_path = args.preflight.resolve()
    preflight = load_json(preflight_path)
    mlx_option = validate_preflight(preflight)
    command = [str(item) for item in mlx_option["bounded_generate_command_template"]]
    preflight_hash = sha256_file(preflight_path)
    run_root, logs_dir, manifest_path = ensure_run_root(args.external_run_root, args.force_run)

    existing: dict[str, Any] | None = None
    if manifest_path.exists() and not args.force_run:
        existing_manifest = load_json(manifest_path)
        existing = command_result_from_existing(existing_manifest, preflight_hash, command)
    if existing is not None:
        manifest = load_json(manifest_path)
        execution_mode = existing["mode"]
    else:
        env = build_environment(run_root)
        command_result = run_generate(command, env, logs_dir, args.timeout_seconds)
        generation = generation_result(command_result)
        manifest = build_run_manifest(
            preflight_path=preflight_path,
            preflight_hash=preflight_hash,
            command_result=command_result,
            generation=generation,
            env_record=offline_env_record(env),
        )
        write_json(manifest_path, manifest)
        execution_mode = "executed_mlx_generate"

    report = build_report(
        preflight_path=preflight_path,
        preflight=preflight,
        mlx_option=mlx_option,
        run_root=run_root,
        manifest_path=manifest_path,
        manifest=manifest,
        execution_mode=execution_mode,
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
        print(f"tiny MLX LoRA direct generate smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
