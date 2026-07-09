#!/usr/bin/env python3
"""Run the Phase 14.1 tiny LoRA training preflight."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from validate_source_gated_training_pack import (
    PACK_MANIFEST,
    SOURCE_MANIFEST,
    load_json,
    resolve_path,
    sha256_file as sha256_prefixed_file,
    validate_pack_payload,
)
from validate_training_data_source_manifest import validate_manifest_payload


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "tiny_lora_training_preflight.json"
POLICY_DOC = ROOT / "docs" / "tiny-lora-training-preflight.md"
REPORT_DATE = "2026-07-08"

PLAN_ROOTS = (
    Path("/Volumes/Mac/2T\u8bad\u7ec3ai\u8ba1\u5212"),
    Path("/Volumes/RSnew_HardDisk/2T\u8bad\u7ec3ai\u8ba1\u5212"),
)
SYSTEM_DISK_PREFIXES = (
    Path("/System/Volumes/Data"),
    Path("/Users"),
)
EXTERNAL_MLX_VENV = PLAN_ROOTS[0] / "adapter-runtime" / ".venv-mlx"
EXTERNAL_MLX_PYTHON = EXTERNAL_MLX_VENV / "bin" / "python"
EXTERNAL_MLX_LORA = EXTERNAL_MLX_VENV / "bin" / "mlx_lm.lora"
ACTIVE_PYTHON_PROBE = Path("/Volumes/Mac/Applications/Xcode.app/Contents/Developer/usr/bin/python3")
HISTORICAL_LORA_ROOT = (
    PLAN_ROOTS[0]
    / "adapter-runtime"
    / "training"
    / "flux_code_candidate_v1"
    / "candidate"
)
SELECTED_RUN_ROOT = PLAN_ROOTS[0] / "adapter-runtime" / "training" / "tiny_lora_smoke_14_2"

SCAN_MAX_DEPTH = 10
SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    ".venv-mlx",
    "__pycache__",
    "build",
    "CMakeFiles",
    "node_modules",
}
TRAINABLE_WEIGHT_NAMES = {
    "model.safetensors",
    "pytorch_model.bin",
    "tf_model.h5",
    "flax_model.msgpack",
}
TOKENIZER_NAMES = {
    "tokenizer.json",
    "tokenizer.model",
    "vocab.json",
}
PACKAGE_NAMES = ("mlx", "mlx-lm", "transformers", "torch", "peft", "datasets", "accelerate")
REQUIRED_MLX_HELP_FLAGS = ("--model", "--train", "--data", "--adapter-path", "--iters")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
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


def is_under_system_disk(path: Path) -> bool:
    resolved = path.resolve()
    return any(path_under(resolved, prefix) for prefix in SYSTEM_DISK_PREFIXES if prefix.exists())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_capture(args: list[str], timeout: float = 15.0) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            args,
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return {"ok": False, "returncode": None, "stdout": "", "error": "not_found"}
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": None,
            "stdout": exc.stdout or "",
            "error": f"timeout:{timeout}",
        }
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "error": None,
    }


def package_versions(python_path: Path) -> dict[str, dict[str, Any]]:
    if not python_path.exists():
        return {
            name: {"installed": False, "version": None, "missing_reason": "python_missing"}
            for name in PACKAGE_NAMES
        }
    code = (
        "import importlib.metadata as m, json\n"
        f"names={list(PACKAGE_NAMES)!r}\n"
        "out={}\n"
        "for name in names:\n"
        "    try:\n"
        "        out[name]={'installed': True, 'version': m.version(name), 'missing_reason': None}\n"
        "    except Exception:\n"
        "        out[name]={'installed': False, 'version': None, 'missing_reason': 'not_installed'}\n"
        "print(json.dumps(out, sort_keys=True))\n"
    )
    result = run_capture([str(python_path), "-c", code], timeout=10)
    if not result["ok"]:
        return {
            name: {
                "installed": False,
                "version": None,
                "missing_reason": "metadata_probe_failed",
            }
            for name in PACKAGE_NAMES
        }
    return json.loads(result["stdout"])


def command_version(command: str) -> dict[str, Any]:
    command_path = shutil.which(command)
    if command_path is None:
        return {"present": False, "path": None, "version": None}
    result = run_capture([command_path, "--version"], timeout=12)
    version_line = None
    for line in result["stdout"].splitlines():
        if line.startswith("version:") or re.match(r"^[A-Za-z0-9_.-]+ [0-9]", line):
            version_line = line.strip()
            break
    return {
        "present": True,
        "path": command_path,
        "version": version_line,
        "version_probe_ok": result["ok"],
    }


def help_has_flags(command: Path | str, flags: tuple[str, ...], timeout: float = 20.0) -> dict[str, Any]:
    result = run_capture([str(command), "--help"], timeout=timeout)
    text = result["stdout"]
    return {
        "probe_ok": result["ok"],
        "flags_present": {flag: flag in text for flag in flags},
    }


def detect_backends() -> dict[str, Any]:
    active_python = ACTIVE_PYTHON_PROBE if ACTIVE_PYTHON_PROBE.exists() else Path(sys.executable)
    active_versions = package_versions(active_python)
    external_versions = package_versions(EXTERNAL_MLX_PYTHON)
    external_help = help_has_flags(EXTERNAL_MLX_LORA, REQUIRED_MLX_HELP_FLAGS) if EXTERNAL_MLX_LORA.exists() else {
        "probe_ok": False,
        "flags_present": {flag: False for flag in REQUIRED_MLX_HELP_FLAGS},
    }

    mlx_external_missing = []
    if not EXTERNAL_MLX_PYTHON.exists():
        mlx_external_missing.append("external_venv_python")
    if not EXTERNAL_MLX_LORA.exists():
        mlx_external_missing.append("mlx_lm.lora_command")
    for package in ("mlx", "mlx-lm"):
        if not external_versions.get(package, {}).get("installed"):
            mlx_external_missing.append(package)
    for flag, present in external_help["flags_present"].items():
        if not present:
            mlx_external_missing.append(f"mlx_lm.lora_help:{flag}")

    peft_missing = [
        package
        for package in ("transformers", "torch", "peft", "datasets", "accelerate")
        if not active_versions.get(package, {}).get("installed")
    ]

    llama_finetune = command_version("llama-finetune")
    llama_cli = command_version("llama-cli")
    llama_help = help_has_flags(
        Path(llama_finetune["path"]) if llama_finetune["path"] else "llama-finetune",
        ("--model", "--file", "--lora", "--offline"),
    ) if llama_finetune["present"] else {"probe_ok": False, "flags_present": {}}

    return {
        "active_python": {
            "path": str(active_python),
            "packages": active_versions,
        },
        "mlx_external_venv": {
            "available": not mlx_external_missing,
            "path": str(EXTERNAL_MLX_VENV),
            "python": str(EXTERNAL_MLX_PYTHON),
            "command": str(EXTERNAL_MLX_LORA),
            "packages": external_versions,
            "help_flags": external_help["flags_present"],
            "missing": mlx_external_missing,
        },
        "peft_transformers_active_python": {
            "available": not peft_missing,
            "python": str(active_python),
            "packages": active_versions,
            "missing": peft_missing,
        },
        "llamacpp_finetune": {
            "available": llama_finetune["present"],
            "path": llama_finetune["path"],
            "version": llama_finetune["version"],
            "llama_cli_version": llama_cli["version"],
            "help_flags": llama_help["flags_present"],
            "missing": [] if llama_finetune["present"] else ["llama-finetune"],
            "selected_for_next_training": False,
            "not_selected_reason": (
                "current approved GGUF fixture is inference/runtime-only; first trainable "
                "path uses local MLX/HF safetensors format"
            ),
        },
    }


def iter_scan_paths(root: Path, max_depth: int = SCAN_MAX_DEPTH) -> list[Path]:
    if not root.exists():
        return []
    found: list[Path] = []
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda item: item.name)
        except (OSError, PermissionError):
            continue
        for entry in entries:
            name = entry.name
            if entry.is_dir() and not entry.is_symlink():
                if name in SKIP_DIR_NAMES:
                    continue
                if depth < max_depth:
                    stack.append((entry, depth + 1))
            else:
                found.append(entry)
    return sorted(found, key=lambda item: str(item))


def trainable_candidate_from_dir(directory: Path) -> dict[str, Any] | None:
    try:
        entries = {entry.name: entry for entry in directory.iterdir()}
    except (OSError, PermissionError):
        return None
    if "config.json" not in entries:
        return None
    weight_files = [
        entry
        for name, entry in entries.items()
        if name in TRAINABLE_WEIGHT_NAMES
        or name.startswith("model-") and name.endswith(".safetensors")
        or name.startswith("pytorch_model-") and name.endswith(".bin")
    ]
    tokenizer_files = [entry for name, entry in entries.items() if name in TOKENIZER_NAMES]
    if not weight_files or not tokenizer_files:
        return None

    config_path = entries["config.json"]
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        config = {}

    weight_records = [
        {
            "name": weight.name,
            "path": str(weight.resolve()),
            "bytes": weight.stat().st_size,
            "is_symlink": weight.is_symlink(),
        }
        for weight in sorted(weight_files, key=lambda item: item.name)
    ]
    tokenizer_records = [
        {
            "name": tokenizer.name,
            "bytes": tokenizer.stat().st_size,
            "is_symlink": tokenizer.is_symlink(),
        }
        for tokenizer in sorted(tokenizer_files, key=lambda item: item.name)
    ]
    return {
        "path": str(directory.resolve()),
        "format": "mlx_hf_safetensors_snapshot",
        "trainable_base_format": True,
        "inference_only": False,
        "local_cache_snapshot": "hf_cache" in directory.parts,
        "model_id_hint": "mlx-community/Qwen2.5-3B-Instruct-4bit"
        if "models--mlx-community--Qwen2.5-3B-Instruct-4bit" in str(directory)
        else directory.name,
        "model_type": config.get("model_type"),
        "architectures": config.get("architectures", []),
        "quantization": config.get("quantization"),
        "config_path": str(config_path.resolve()),
        "config_sha256": sha256_file(config_path),
        "tokenizer_files": tokenizer_records,
        "weight_files": weight_records,
        "total_weight_bytes": sum(record["bytes"] for record in weight_records),
        "source_manifest_entry": None,
        "usable_for_next_tiny_lora_smoke": True,
    }


def source_manifest_runtime_map() -> dict[str, dict[str, Any]]:
    manifest = load_json(SOURCE_MANIFEST)
    by_path: dict[str, dict[str, Any]] = {}
    for source in manifest["sources"]:
        location = source.get("location", {})
        path_text = location.get("path")
        if not isinstance(path_text, str):
            continue
        try:
            path = resolve_path(path_text).resolve()
        except OSError:
            continue
        by_path[str(path)] = source
    return by_path


def scan_model_candidates() -> dict[str, Any]:
    runtime_sources_by_path = source_manifest_runtime_map()
    all_files: list[Path] = []
    for root in PLAN_ROOTS:
        all_files.extend(iter_scan_paths(root))

    files_by_dir: dict[Path, list[Path]] = {}
    inference_only: list[dict[str, Any]] = []
    for path in all_files:
        files_by_dir.setdefault(path.parent, []).append(path)
        if path.name.endswith(".gguf"):
            source = runtime_sources_by_path.get(str(path.resolve()))
            lower = str(path).lower()
            kind = "gguf_lora_runtime_fixture" if "lora" in lower else "gguf_base_runtime_fixture"
            inference_only.append(
                {
                    "path": str(path.resolve()),
                    "format": kind,
                    "bytes": path.stat().st_size,
                    "trainable_base_format": False,
                    "inference_only": True,
                    "source_id": source.get("source_id") if source else None,
                    "trainable_in_source_manifest": source.get("trainable") if source else None,
                    "blocked_for_training_reason": (
                        "GGUF fixture is approved for runtime smoke/inference only"
                        if source
                        else "GGUF is not a trainable base format for the selected MLX path"
                    ),
                }
            )

    trainable_dirs = sorted(files_by_dir, key=lambda item: str(item))
    trainable_candidates = [
        candidate
        for directory in trainable_dirs
        if (candidate := trainable_candidate_from_dir(directory)) is not None
    ]

    return {
        "scan_roots": [
            {"path": str(root), "exists": root.exists(), "under_system_disk": is_under_system_disk(root)}
            for root in PLAN_ROOTS
        ],
        "trainable_base_candidates": trainable_candidates,
        "inference_only_gguf_fixtures": sorted(inference_only, key=lambda item: item["path"]),
        "summary": {
            "trainable_base_candidate_count": len(trainable_candidates),
            "inference_only_gguf_count": len(inference_only),
        },
    }


def historical_adapter_artifacts() -> dict[str, Any]:
    if not HISTORICAL_LORA_ROOT.exists():
        return {
            "root": str(HISTORICAL_LORA_ROOT),
            "exists": False,
            "adapter_safetensors_count": 0,
            "adapter_config_count": 0,
            "experiments": [],
        }
    adapter_files = sorted(HISTORICAL_LORA_ROOT.rglob("*adapters.safetensors"), key=lambda item: str(item))
    config_files = sorted(HISTORICAL_LORA_ROOT.rglob("adapter_config.json"), key=lambda item: str(item))
    experiments: list[dict[str, Any]] = []
    for config_path in config_files:
        config = load_json(config_path)
        safetensors = sorted(config_path.parent.glob("*adapters.safetensors"), key=lambda item: item.name)
        experiments.append(
            {
                "path": str(config_path.parent.resolve()),
                "adapter_config": str(config_path.resolve()),
                "model": config.get("model"),
                "fine_tune_type": config.get("fine_tune_type"),
                "rank": config.get("lora_parameters", {}).get("rank"),
                "num_layers": config.get("num_layers"),
                "iters": config.get("iters"),
                "safetensors_count": len(safetensors),
                "latest_adapter_file": str(safetensors[-1].resolve()) if safetensors else None,
            }
        )
    return {
        "root": str(HISTORICAL_LORA_ROOT.resolve()),
        "exists": True,
        "adapter_safetensors_count": len(adapter_files),
        "adapter_config_count": len(config_files),
        "total_adapter_safetensors_bytes": sum(path.stat().st_size for path in adapter_files),
        "trainable_for_14_1": False,
        "blocked_for_training_reason": "historical inventory-only artifacts are not reused as new training input",
        "experiments": experiments,
    }


def training_scripts() -> list[dict[str, Any]]:
    patterns = ("train", "lora", "finetune", "mlx")
    scripts: dict[str, dict[str, Any]] = {}
    for root in PLAN_ROOTS:
        for path in iter_scan_paths(root, max_depth=6):
            if path.suffix not in {".py", ".sh"}:
                continue
            lower = path.name.lower()
            if not any(pattern in lower for pattern in patterns):
                continue
            if "validate_" in lower or "__pycache__" in str(path):
                continue
            if "runtime_bridge" in lower:
                continue
            if "runtime_payload" in lower:
                continue
            if "direct_generate" in lower:
                continue
            if "flux_backend" in lower or "backend_adapter" in lower:
                continue
            role = "unknown"
            if "run_mlx_lora_guarded" in lower:
                role = "historical_guarded_mlx_lora_runner"
            elif "run_llama_finetune_guarded" in lower:
                role = "historical_guarded_llama_finetune_runner"
            elif "prepare" in lower and "dataset" in lower:
                role = "historical_dataset_preparer"
            elif "candidate_to_adpt" in lower:
                role = "candidate_output_converter"
            scripts[str(path.resolve())] = {
                "path": str(path.resolve()),
                "role": role,
                "under_plan_root": any(path_under(path, plan_root) for plan_root in PLAN_ROOTS),
            }
    return [scripts[key] for key in sorted(scripts)]


def dataset_pack_status() -> dict[str, Any]:
    source_manifest = load_json(SOURCE_MANIFEST)
    source_by_id = validate_manifest_payload(source_manifest, require_current_inventory=True)
    pack = load_json(PACK_MANIFEST)
    validate_pack_payload(pack, source_by_id)
    train_path = resolve_path(pack["train"]["path"])
    eval_path = resolve_path(pack["eval"]["path"])
    total_bytes = train_path.stat().st_size + eval_path.stat().st_size
    return {
        "pack_manifest": rel_path(PACK_MANIFEST),
        "source_manifest": rel_path(SOURCE_MANIFEST),
        "source_manifest_sha256": sha256_prefixed_file(SOURCE_MANIFEST),
        "pack_id": pack["pack_id"],
        "version": pack["version"],
        "domains": pack["domains"],
        "readable": True,
        "source_gated": True,
        "hash_stable": True,
        "tiny": total_bytes <= pack["limits"]["max_total_pack_bytes"] <= 8192,
        "train": {
            "path": rel_path(train_path),
            "row_count": pack["train"]["row_count"],
            "byte_count": pack["train"]["byte_count"],
            "sha256": pack["train"]["sha256"],
        },
        "eval": {
            "path": rel_path(eval_path),
            "row_count": pack["eval"]["row_count"],
            "byte_count": pack["eval"]["byte_count"],
            "sha256": pack["eval"]["sha256"],
        },
        "total_materialized_bytes": total_bytes,
        "downstream_intended_use": pack["downstream_intended_use"],
    }


def choose_training_path(
    *,
    backends: dict[str, Any],
    model_inventory: dict[str, Any],
    dataset: dict[str, Any],
) -> dict[str, Any]:
    blocked: list[str] = []
    mlx_backend = backends["mlx_external_venv"]
    if not mlx_backend["available"]:
        blocked.append("mlx_external_venv_missing:" + ",".join(mlx_backend["missing"]))
    if not dataset["source_gated"] or not dataset["hash_stable"] or not dataset["tiny"]:
        blocked.append("source_gated_tiny_pack_invalid")
    trainable_candidates = model_inventory["trainable_base_candidates"]
    if not trainable_candidates:
        blocked.append("no_local_trainable_base_format_candidate")

    selected_base = trainable_candidates[0] if trainable_candidates else None
    if blocked:
        return {
            "status": "blocked",
            "can_train_without_install_or_download": False,
            "selected_path_id": None,
            "blocked_prerequisites": blocked,
            "next_unblocked_task": None,
        }

    output_root = SELECTED_RUN_ROOT
    mlx_data_dir = output_root / "mlx_data"
    adapter_dir = output_root / "candidate" / "mlx_qwen2_5_3b_source_gated_smoke"
    command_template = [
        str(EXTERNAL_MLX_PYTHON),
        "-m",
        "mlx_lm",
        "lora",
        "--model",
        selected_base["path"],
        "--train",
        "--data",
        str(mlx_data_dir),
        "--fine-tune-type",
        "lora",
        "--adapter-path",
        str(adapter_dir),
        "--iters",
        "1",
        "--batch-size",
        "1",
        "--max-seq-length",
        "128",
        "--num-layers",
        "1",
        "--learning-rate",
        "1e-5",
        "--val-batches",
        "1",
        "--steps-per-report",
        "1",
        "--steps-per-eval",
        "1",
        "--save-every",
        "1",
        "--grad-checkpoint",
        "--mask-prompt",
    ]
    return {
        "status": "selected_next_path",
        "can_train_without_install_or_download": True,
        "selected_path_id": "mlx_lm_lora_external_venv_local_qwen2_5_3b_4bit",
        "backend_id": "mlx_external_venv",
        "base_model_path": selected_base["path"],
        "dataset_pack_manifest": dataset["pack_manifest"],
        "requires_dataset_materialization": True,
        "dataset_materialization": {
            "source_pack_train": dataset["train"]["path"],
            "source_pack_eval": dataset["eval"]["path"],
            "target_data_dir": str(mlx_data_dir),
            "train_target": str(mlx_data_dir / "train.jsonl"),
            "valid_target": str(mlx_data_dir / "valid.jsonl"),
            "test_target": str(mlx_data_dir / "test.jsonl"),
            "policy": "derive train/valid/test JSONL only from the 13.2 source-gated pack",
        },
        "output_root": str(output_root),
        "adapter_output_dir": str(adapter_dir),
        "command_template": command_template,
        "environment_template": {
            "HF_HOME": str(output_root / "hf_cache"),
            "HF_HUB_CACHE": str(output_root / "hf_cache" / "hub"),
            "HF_HUB_OFFLINE": "1",
            "HF_DATASETS_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "TOKENIZERS_PARALLELISM": "false",
        },
        "bounded_training": {
            "iters": 1,
            "batch_size": 1,
            "max_seq_length": 128,
            "num_layers": 1,
            "save_every": 1,
        },
        "blocked_prerequisites": [],
        "next_unblocked_task": "14.2 Tiny MLX LoRA Training Smoke",
        "why_selected": [
            "MLX/MLX-LM is present in the external adapter-runtime venv",
            "a local MLX/HF safetensors base snapshot exists on an approved 2T plan volume",
            "the required dataset input is the 13.2 source-gated tiny pack",
            "the selected command uses a local model path and offline cache settings",
        ],
    }


def build_preflight_report() -> dict[str, Any]:
    backends = detect_backends()
    model_inventory = scan_model_candidates()
    dataset = dataset_pack_status()
    historical = historical_adapter_artifacts()
    scripts = training_scripts()
    decision = choose_training_path(
        backends=backends,
        model_inventory=model_inventory,
        dataset=dataset,
    )
    return {
        "schema_version": 1,
        "task_id": "14.1 Tiny LoRA Training Preflight",
        "report_date": REPORT_DATE,
        "policy_doc": rel_path(POLICY_DOC),
        "storage_rule": "future training outputs must stay under external 2T plan volumes",
        "safety": {
            "packages_installed": False,
            "model_downloads_attempted": False,
            "dataset_downloads_attempted": False,
            "network_access_attempted": False,
            "training_started": False,
            "large_scale_training_started": False,
            "system_disk_model_writes_attempted": False,
            "system_disk_model_write_targets": [],
        },
        "training_backends": backends,
        "dataset_input": dataset,
        "model_inventory": model_inventory,
        "historical_adapter_training_artifacts": historical,
        "training_scripts": scripts,
        "decision": decision,
    }


def main() -> int:
    args = parse_args()
    report = build_preflight_report()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"tiny LoRA training preflight wrote {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError) as exc:
        print(f"tiny LoRA training preflight failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
