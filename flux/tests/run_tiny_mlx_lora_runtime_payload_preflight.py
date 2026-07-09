#!/usr/bin/env python3
"""Build the Phase 14.4 tiny MLX LoRA runtime-compatible payload preflight."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_candidate_runtime_bridge as bridge_runner
import run_tiny_mlx_lora_training_smoke as training_smoke


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "tiny_mlx_lora_runtime_payload_preflight.json"
BRIDGE_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_candidate_runtime_bridge.json"
DOC = ROOT / "docs" / "tiny-mlx-lora-runtime-compatible-payload-preflight.md"
TASK_ID = "14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight"
REPORT_DATE = "2026-07-09"

EXTERNAL_RUNTIME_ROOT = Path("/Volumes/Mac/2T训练ai计划/adapter-runtime")
EXTERNAL_TOOLS_ROOT = EXTERNAL_RUNTIME_ROOT / "tools"
EXTERNAL_MLX_PYTHON = EXTERNAL_RUNTIME_ROOT / ".venv-mlx" / "bin" / "python"
LLAMA_CPP_ROOT = Path("/Volumes/Mac/2T训练ai计划/llama.cpp")

REQUIRED_MLX_GENERATE_FLAGS = (
    "--model",
    "--adapter-path",
    "--prompt",
    "--max-tokens",
    "--temp",
    "--seed",
    "--max-kv-size",
)
OFFLINE_ENV = {
    "HF_HUB_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "TOKENIZERS_PARALLELISM": "false",
    "HF_HUB_DISABLE_XET": "1",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge-report", type=Path, default=BRIDGE_REPORT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def sha256_text(text: str) -> str:
    return f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"


def require_external_path(path_text: str, label: str) -> Path:
    path = Path(path_text).resolve()
    training_smoke.require_external_path(path, label)
    return path


def run_capture(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(OFFLINE_ENV)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["HF_HOME"] = str(EXTERNAL_RUNTIME_ROOT / "runtime_payload_preflight_hf_cache")
    env["HF_HUB_CACHE"] = str(EXTERNAL_RUNTIME_ROOT / "runtime_payload_preflight_hf_cache" / "hub")
    return subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )


def package_versions(python: Path) -> dict[str, Any]:
    if not python.exists():
        return {"available": False, "missing": str(python)}
    code = """
import importlib.metadata as im
import json
names = {"mlx": "mlx", "mlx-lm": "mlx-lm"}
out = {}
for key, package in names.items():
    try:
        out[key] = {"installed": True, "version": im.version(package)}
    except Exception as exc:
        out[key] = {"installed": False, "error": str(exc)}
print(json.dumps(out, sort_keys=True))
""".strip()
    proc = run_capture([str(python), "-c", code], timeout=20)
    if proc.returncode != 0:
        return {
            "available": False,
            "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-2000:],
        }
    payload = json.loads(proc.stdout)
    payload["available"] = True
    return payload


def inspect_mlx_generate(python: Path) -> dict[str, Any]:
    command = [str(python), "-m", "mlx_lm", "generate", "--help"]
    if not python.exists():
        return {
            "available": False,
            "command": command,
            "missing": str(python),
            "required_flags": {flag: False for flag in REQUIRED_MLX_GENERATE_FLAGS},
        }
    proc = run_capture(command, timeout=30)
    help_text = proc.stdout
    return {
        "available": proc.returncode == 0,
        "command": command,
        "returncode": proc.returncode,
        "help_sha256": sha256_text(help_text),
        "help_line_count": len(help_text.splitlines()),
        "required_flags": {flag: flag in help_text for flag in REQUIRED_MLX_GENERATE_FLAGS},
        "stdout_tail": help_text[-4000:],
    }


def inspect_known_local_tools() -> list[dict[str, Any]]:
    known = (
        (
            EXTERNAL_TOOLS_ROOT / "safetensors_to_adpt_manifest.py",
            "metadata_raw_tensor_adpt_manifest",
            "extracts safetensors tensors for ADPT manifest tooling; it does not emit llama.cpp GGUF LoRA",
        ),
        (
            EXTERNAL_TOOLS_ROOT / "llama_lora_smoke.py",
            "llama_cpp_gguf_lora_smoke",
            "smokes an already existing GGUF LoRA; it is not a safetensors to GGUF converter",
        ),
        (
            EXTERNAL_TOOLS_ROOT / "adpt_pack.cpp",
            "adpt_package_builder",
            "packages declared payloads; it does not convert MLX LoRA safetensors into a runtime GGUF LoRA",
        ),
    )
    tools: list[dict[str, Any]] = []
    for path, role, reason in known:
        item = {
            "path": str(path),
            "exists": path.exists(),
            "role": role,
            "runtime_compatible_converter": False,
            "reason": reason,
        }
        if path.exists() and path.is_file():
            item["bytes"] = path.stat().st_size
            item["sha256"] = sha256_file(path)
        tools.append(item)
    return tools


def inspect_llama_cpp_converter_candidates() -> dict[str, Any]:
    patterns = (
        "convert_lora_to_gguf.py",
        "convert-lora-to-gguf.py",
        "lora_to_gguf.py",
        "mlx_lora_to_gguf.py",
        "safetensors_to_gguf_lora.py",
    )
    candidates: list[dict[str, Any]] = []
    searched_roots = [str(LLAMA_CPP_ROOT), str(EXTERNAL_TOOLS_ROOT), rel_path(ROOT)]
    for root in (LLAMA_CPP_ROOT, EXTERNAL_TOOLS_ROOT, ROOT):
        if not root.exists():
            continue
        for pattern in patterns:
            for path in sorted(root.glob(pattern)):
                if path.is_file():
                    candidates.append(
                        {
                            "path": str(path.resolve()),
                            "bytes": path.stat().st_size,
                            "sha256": sha256_file(path),
                            "validated_for_14_2_candidate": False,
                        }
                    )
    return {
        "option_id": "offline_mlx_lora_safetensors_to_llamacpp_gguf_lora_converter",
        "status": "not_available",
        "searched_roots": searched_roots,
        "candidate_files": candidates,
        "validated_converter_found": False,
        "required_capability": (
            "convert the exact 14.2 MLX LoRA safetensors adapter into a llama.cpp "
            "GGUF LoRA compatible with the current external_gguf_lora ADPT bridge"
        ),
        "missing_prerequisites": [
            "no local validated safetensors-to-GGUF-LoRA converter was found",
            "no conversion smoke has proved the converted payload can attach to the current llama.cpp C API backend",
        ],
    }


def validate_bridge_report(payload: dict[str, Any]) -> None:
    if payload.get("task_id") != bridge_runner.TASK_ID:
        raise AssertionError("14.4 input must be the canonical 14.3 bridge report")
    decision = payload.get("bridge_decision")
    if not isinstance(decision, dict):
        raise AssertionError("14.3 bridge_decision missing")
    if decision.get("status") != "blocked":
        raise AssertionError("14.4 should start from the blocked 14.3 bridge decision")
    if decision.get("next_repair_task") != TASK_ID:
        raise AssertionError("14.3 bridge report does not point at 14.4")
    if decision.get("adpt_reference_package_created") is not False:
        raise AssertionError("14.3 must not have created an unsupported ADPT package")


def build_report(bridge_report_path: Path) -> dict[str, Any]:
    bridge_report = load_json(bridge_report_path)
    validate_bridge_report(bridge_report)

    adapter_path = require_external_path(
        bridge_report["input"]["primary_adapter"]["path"],
        "14.2 MLX primary adapter",
    )
    if sha256_file(adapter_path) != bridge_report["input"]["primary_adapter"]["sha256"]:
        raise AssertionError("14.2 primary adapter hash mismatch")

    adapter_config_path = require_external_path(
        bridge_report["input"]["adapter_config"]["path"],
        "14.2 MLX adapter config",
    )
    if sha256_file(adapter_config_path) != bridge_report["input"]["adapter_config"]["sha256"]:
        raise AssertionError("14.2 adapter config hash mismatch")

    base_path = require_external_path(
        bridge_report["base_model_compatibility"]["train_base_path"],
        "14.1 selected MLX/HF base",
    )
    adapter_dir = adapter_config_path.parent

    versions = package_versions(EXTERNAL_MLX_PYTHON)
    generate_probe = inspect_mlx_generate(EXTERNAL_MLX_PYTHON)
    flags_ok = all(generate_probe["required_flags"].values())
    mlx_backend_available = (
        EXTERNAL_MLX_PYTHON.exists()
        and versions.get("available") is True
        and versions.get("mlx", {}).get("installed") is True
        and versions.get("mlx-lm", {}).get("installed") is True
        and generate_probe["available"] is True
        and flags_ok
    )

    bounded_generate_command = [
        str(EXTERNAL_MLX_PYTHON),
        "-m",
        "mlx_lm",
        "generate",
        "--model",
        str(base_path),
        "--adapter-path",
        str(adapter_dir),
        "--prompt",
        "Return one short confirmation.",
        "--max-tokens",
        "8",
        "--temp",
        "0",
        "--seed",
        "1",
        "--max-kv-size",
        "128",
        "--verbose",
        "False",
    ]

    converter_option = inspect_llama_cpp_converter_candidates()
    mlx_option = {
        "option_id": "flux_mlx_direct_safetensors_generate_backend",
        "status": "selected_next_path" if mlx_backend_available else "blocked",
        "external_mlx_python": str(EXTERNAL_MLX_PYTHON),
        "package_versions": versions,
        "generate_help_probe": generate_probe,
        "local_base_path": str(base_path),
        "adapter_path": str(adapter_path),
        "adapter_dir": str(adapter_dir),
        "bounded_generate_command_template": bounded_generate_command,
        "offline_environment": {
            **OFFLINE_ENV,
            "HF_HOME": str(EXTERNAL_RUNTIME_ROOT / "runtime_payload_preflight_hf_cache"),
            "HF_HUB_CACHE": str(EXTERNAL_RUNTIME_ROOT / "runtime_payload_preflight_hf_cache" / "hub"),
        },
        "required_runtime_work": [
            "add a minimal Flux MLX generate backend adapter or smoke runner",
            "open the local MLX/HF safetensors base from the external volume",
            "attach the 14.2 adapter via mlx_lm.generate --adapter-path",
            "bound max tokens, seed, KV cache, timeout, and log/report paths",
        ],
        "missing_prerequisites": []
        if mlx_backend_available
        else ["external MLX generate command or required adapter flags are unavailable"],
    }

    decision_status = "selected_next_path" if mlx_backend_available else "blocked"
    selected_option = mlx_option["option_id"] if mlx_backend_available else None
    blocked = [] if mlx_backend_available else mlx_option["missing_prerequisites"]

    return {
        "schema_version": 1,
        "task_id": TASK_ID,
        "report_date": REPORT_DATE,
        "policy_doc": rel_path(DOC),
        "input": {
            "bridge_report": {
                "path": rel_path(bridge_report_path),
                "sha256": sha256_file(bridge_report_path),
                "task_id": bridge_report["task_id"],
            },
            "candidate_manifest": bridge_report["input"]["candidate_manifest"],
            "base_model": bridge_report["input"]["base_model"],
            "adapter_config": bridge_report["input"]["adapter_config"],
            "primary_adapter": {
                "path": str(adapter_path),
                "sha256": sha256_file(adapter_path),
                "bytes": adapter_path.stat().st_size,
                "format": bridge_report["adapter_summary"]["format"],
                "rank": bridge_report["adapter_summary"]["rank"],
                "tuned_layers": bridge_report["adapter_summary"]["tuned_layers"],
            },
        },
        "local_tool_inventory": {
            "known_tools": inspect_known_local_tools(),
            "llama_cpp_root": {
                "path": str(LLAMA_CPP_ROOT),
                "exists": LLAMA_CPP_ROOT.exists(),
            },
        },
        "options": {
            "converter": converter_option,
            "mlx_direct_backend": mlx_option,
        },
        "preflight_decision": {
            "status": decision_status,
            "selected_option_id": selected_option,
            "decision": "use_mlx_direct_safetensors_backend" if mlx_backend_available else "blocked",
            "why_selected": [
                "14.3 proved the 14.2 artifact is MLX LoRA safetensors and not current llama.cpp attachable",
                "no local validated safetensors-to-GGUF-LoRA converter is available",
                "the 14.1 external MLX venv is local and has mlx_lm.generate --adapter-path",
                "the selected base and adapter artifacts remain on approved external 2T plan paths",
            ]
            if mlx_backend_available
            else [],
            "why_converter_not_selected": converter_option["missing_prerequisites"],
            "blocked_prerequisites": blocked,
            "unsupported_adpt_package_created": False,
            "runtime_compatible_payload_created": False,
            "large_artifacts_copied_to_repo": False,
            "next_implementation_task": "14.5 Tiny MLX LoRA Direct Generate Smoke"
            if mlx_backend_available
            else None,
        },
        "safety": {
            "training_rerun": False,
            "generation_run": False,
            "packages_installed": False,
            "model_downloads_attempted": False,
            "dataset_downloads_attempted": False,
            "network_access_attempted": False,
            "system_disk_model_writes_attempted": False,
            "system_disk_model_write_targets": [],
            "large_adapter_artifacts_copied_to_repo": False,
            "unsupported_adpt_package_created": False,
            "gguf_payload_created": False,
        },
        "next_unblocked_task": "run the read-only test agent for 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight",
    }


def main() -> int:
    args = parse_args()
    report = build_report(args.bridge_report)
    write_json(args.output, report)
    print(json.dumps({"output": rel_path(args.output), "task_id": TASK_ID}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"tiny MLX LoRA runtime payload preflight failed: {exc}", file=__import__("sys").stderr)
        raise SystemExit(1)
