#!/usr/bin/env python3
"""Run the Phase 14.2 tiny MLX LoRA training smoke."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from validate_source_gated_training_pack import (
    PACK_MANIFEST,
    SOURCE_MANIFEST,
    load_json as load_pack_json,
    resolve_path,
    sha256_file as sha256_prefixed_file,
    validate_pack_payload,
)
from validate_training_data_source_manifest import validate_manifest_payload


ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT_REPORT = ROOT / "benchmarks" / "tiny_lora_training_preflight.json"
DEFAULT_OUTPUT = ROOT / "benchmarks" / "tiny_mlx_lora_training_smoke.json"
DOC = ROOT / "docs" / "tiny-mlx-lora-training-smoke.md"
REPORT_DATE = "2026-07-08"
TASK_ID = "14.2 Tiny MLX LoRA Training Smoke"
CANDIDATE_ID = "tiny_mlx_qwen2_5_3b_lora_smoke_14_2"
RUN_ID = "2026-07-08/tiny_lora_smoke_14_2"

PLAN_ROOTS = (
    Path("/Volumes/Mac/2T\u8bad\u7ec3ai\u8ba1\u5212"),
    Path("/Volumes/RSnew_HardDisk/2T\u8bad\u7ec3ai\u8ba1\u5212"),
)
SYSTEM_DISK_PREFIXES = (
    Path("/System/Volumes/Data"),
    Path("/Users"),
)
REQUIRED_BOUNDS = {
    "--iters": "1",
    "--batch-size": "1",
    "--max-seq-length": "128",
    "--num-layers": "1",
    "--val-batches": "1",
    "--save-every": "1",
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
    parser.add_argument("--timeout-seconds", type=int, default=1800)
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


def require_external_path(path: Path, label: str) -> Path:
    resolved = path.resolve()
    if not any(path_under(resolved, root) for root in PLAN_ROOTS):
        raise AssertionError(f"{label} must be under an approved 2T plan volume: {resolved}")
    if is_under_system_disk(resolved):
        raise AssertionError(f"{label} must not be under the system disk: {resolved}")
    return resolved


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_prefixed_bytes(payload: bytes) -> str:
    return f"sha256:{sha256_bytes(payload)}"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number} must be a JSON object")
            rows.append(value)
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for row in rows
    ]
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    path.write_bytes(payload)
    return {
        "path": str(path.resolve()),
        "relative_path": rel_path(path),
        "row_count": len(rows),
        "byte_count": len(payload),
        "sha256": f"sha256:{sha256_bytes(payload)}",
    }


def argv_value(argv: list[str], flag: str) -> str | None:
    try:
        return argv[argv.index(flag) + 1]
    except (ValueError, IndexError):
        return None


def validate_preflight(preflight: dict[str, Any]) -> dict[str, Any]:
    if preflight.get("task_id") != "14.1 Tiny LoRA Training Preflight":
        raise AssertionError("canonical preflight report has the wrong task_id")
    decision = preflight.get("decision")
    if not isinstance(decision, dict):
        raise AssertionError("preflight decision missing")
    if decision.get("status") != "selected_next_path":
        raise AssertionError(f"preflight did not select a training path: {decision}")
    if decision.get("selected_path_id") != "mlx_lm_lora_external_venv_local_qwen2_5_3b_4bit":
        raise AssertionError("14.2 must use the MLX path selected by 14.1")
    if decision.get("blocked_prerequisites") != []:
        raise AssertionError("14.2 must not run when 14.1 reports blocked prerequisites")

    command = decision.get("command_template")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("preflight command_template must be a string array")
    for flag, expected in REQUIRED_BOUNDS.items():
        if argv_value(command, flag) != expected:
            raise AssertionError(f"preflight command must keep {flag}={expected}")
    if "--train" not in command or "--mask-prompt" not in command:
        raise AssertionError("preflight command must be a training command with prompt masking")
    model_path = Path(str(argv_value(command, "--model") or ""))
    if not model_path.exists() or model_path.suffix == ".gguf":
        raise AssertionError("14.2 requires a local trainable base path, not a GGUF fixture")
    require_external_path(model_path, "selected base model")
    require_external_path(Path(decision["output_root"]), "run root")
    require_external_path(Path(decision["adapter_output_dir"]), "adapter output dir")
    require_external_path(Path(decision["dataset_materialization"]["target_data_dir"]), "MLX data dir")
    return decision


def validate_pack() -> dict[str, Any]:
    source_manifest = load_pack_json(SOURCE_MANIFEST)
    source_by_id = validate_manifest_payload(source_manifest, require_current_inventory=True)
    pack = load_pack_json(PACK_MANIFEST)
    validate_pack_payload(pack, source_by_id)
    return pack


def materialize_mlx_data(decision: dict[str, Any], pack: dict[str, Any]) -> dict[str, Any]:
    materialization = decision["dataset_materialization"]
    data_dir = require_external_path(Path(materialization["target_data_dir"]), "MLX data dir")
    train_target = require_external_path(Path(materialization["train_target"]), "train target")
    valid_target = require_external_path(Path(materialization["valid_target"]), "valid target")
    test_target = require_external_path(Path(materialization["test_target"]), "test target")

    if not path_under(train_target, data_dir) or not path_under(valid_target, data_dir) or not path_under(test_target, data_dir):
        raise AssertionError("all materialized MLX splits must stay under the MLX data dir")

    train_source = resolve_path(pack["train"]["path"])
    eval_source = resolve_path(pack["eval"]["path"])
    train_rows = load_jsonl(train_source)
    eval_rows = load_jsonl(eval_source)
    train_entries = pack["train"]["rows"]
    eval_entries = pack["eval"]["rows"]
    if len(train_rows) != len(train_entries) or len(eval_rows) != len(eval_entries):
        raise AssertionError("source-gated pack row count mismatch")

    materialized_train = []
    for entry, row in zip(train_entries, train_rows):
        materialized_train.append(
            {
                "completion": row["response"],
                "domain": row["domain"],
                "prompt": row["prompt"],
                "row_id": entry["row_id"],
                "source_id": row["source_id"],
                "source_pack_split": "train",
            }
        )

    materialized_eval = []
    for entry, row in zip(eval_entries, eval_rows):
        materialized_eval.append(
            {
                "completion": row["expected"],
                "domain": row["domain"],
                "prompt": row["input"],
                "row_id": entry["row_id"],
                "source_id": row["source_id"],
                "source_pack_split": "eval",
            }
        )

    train_record = write_jsonl(train_target, materialized_train)
    valid_record = write_jsonl(valid_target, materialized_eval)
    test_record = write_jsonl(test_target, materialized_eval)
    manifest_payload = {
        "schema_version": 1,
        "manifest_kind": "tiny_mlx_lora_materialized_dataset",
        "task_id": TASK_ID,
        "source_pack_manifest": rel_path(PACK_MANIFEST),
        "source_pack_sha256": sha256_prefixed_file(PACK_MANIFEST),
        "source_manifest": rel_path(SOURCE_MANIFEST),
        "source_manifest_sha256": sha256_prefixed_file(SOURCE_MANIFEST),
        "format": "jsonl:prompt_completion",
        "policy": "train derives only from the 13.2 train pack; valid/test derive only from the 13.2 eval pack",
        "splits": {
            "train": train_record,
            "valid": valid_record,
            "test": test_record,
        },
    }
    manifest_path = data_dir / "manifest.json"
    write_json(manifest_path, manifest_payload)
    manifest_payload["path"] = str(manifest_path.resolve())
    manifest_payload["sha256"] = f"sha256:{sha256_file(manifest_path)}"
    return manifest_payload


def clean_training_outputs(output_root: Path, adapter_dir: Path, log_dir: Path) -> None:
    output_root = require_external_path(output_root, "run root")
    adapter_dir = require_external_path(adapter_dir, "adapter output dir")
    log_dir = require_external_path(log_dir, "log dir")
    if not path_under(adapter_dir, output_root) or not path_under(log_dir, output_root):
        raise AssertionError("training output paths must stay under the selected run root")
    shutil.rmtree(adapter_dir, ignore_errors=True)
    shutil.rmtree(log_dir, ignore_errors=True)
    adapter_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)


def build_training_env(decision: dict[str, Any]) -> dict[str, str]:
    output_root = Path(decision["output_root"])
    env = os.environ.copy()
    env.update({key: str(value) for key, value in decision["environment_template"].items()})
    env.update(OFFLINE_ENV)
    env["TRANSFORMERS_CACHE"] = str(output_root / "hf_cache" / "transformers")
    for key in ("HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE"):
        require_external_path(Path(env[key]), key)
    return env


def run_training(decision: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
    output_root = require_external_path(Path(decision["output_root"]), "run root")
    adapter_dir = require_external_path(Path(decision["adapter_output_dir"]), "adapter output dir")
    log_dir = output_root / "logs"
    clean_training_outputs(output_root, adapter_dir, log_dir)

    command = [str(item) for item in decision["command_template"]]
    env = build_training_env(decision)
    log_path = log_dir / "mlx_lora_training_smoke.log"
    started = time.time()
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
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
            timeout = False
        except subprocess.TimeoutExpired as exc:
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "replace")
            returncode = None
            timeout = True
        log.write(stdout)
        if timeout:
            log.write(f"\nTIMEOUT after {timeout_seconds} seconds\n")

    elapsed = time.time() - started
    print(stdout)
    return {
        "argv": command,
        "cwd": str(ROOT),
        "returncode": returncode,
        "timed_out": timeout,
        "timeout_seconds": timeout_seconds,
        "elapsed_seconds": round(elapsed, 3),
        "started_at": started_at,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "log_file": str(log_path.resolve()),
        "log_sha256": f"sha256:{sha256_file(log_path)}",
    }


def collect_files(root: Path) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    files = []
    for path in sorted((item for item in root.rglob("*") if item.is_file()), key=lambda item: str(item)):
        resolved = require_external_path(path, "output artifact")
        files.append(
            {
                "path": str(resolved),
                "bytes": path.stat().st_size,
                "sha256": f"sha256:{sha256_file(path)}",
            }
        )
    return files


def collect_artifacts(adapter_dir: Path, data_manifest: dict[str, Any], command_result: dict[str, Any]) -> dict[str, Any]:
    adapter_files = collect_files(adapter_dir)
    config_path = adapter_dir / "adapter_config.json"
    adapter_config = load_json(config_path) if config_path.exists() else None
    output_root = require_external_path(Path(command_result["log_file"]).parents[1], "run root")
    for item in adapter_files:
        item_path = Path(item["path"])
        item["relative_to_run_root"] = str(item_path.relative_to(output_root))

    log_path = Path(command_result["log_file"])
    log_record = {
        "path": str(log_path.resolve()),
        "relative_to_run_root": str(log_path.resolve().relative_to(output_root)),
        "bytes": log_path.stat().st_size,
        "sha256": f"sha256:{sha256_file(log_path)}",
    }
    return {
        "adapter_dir": str(adapter_dir.resolve()),
        "adapter_files": adapter_files,
        "adapter_config": adapter_config,
        "data_manifest": data_manifest,
        "log_file": log_record,
    }


def package_versions(python_path: str) -> dict[str, str | None]:
    code = (
        "import importlib.metadata as m, json\n"
        "names=['mlx','mlx-lm','transformers']\n"
        "out={}\n"
        "for name in names:\n"
        "    try: out[name]=m.version(name)\n"
        "    except Exception: out[name]=None\n"
        "print(json.dumps(out, sort_keys=True))\n"
    )
    completed = subprocess.run(
        [python_path, "-c", code],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=20,
        check=False,
    )
    if completed.returncode != 0:
        return {"mlx": None, "mlx-lm": None, "transformers": None}
    return json.loads(completed.stdout)


def build_candidate_manifest(
    *,
    preflight_path: Path,
    decision: dict[str, Any],
    pack: dict[str, Any],
    data_manifest: dict[str, Any],
    command_result: dict[str, Any],
    artifacts: dict[str, Any],
    status: str,
) -> dict[str, Any]:
    base_path = Path(decision["base_model_path"])
    adapter_files = artifacts["adapter_files"]
    adapter_safetensors = [
        item for item in adapter_files if Path(item["path"]).name.endswith("adapters.safetensors")
    ]
    return {
        "schema_version": 1,
        "manifest_kind": "tiny_mlx_lora_candidate_training_manifest",
        "task_id": TASK_ID,
        "candidate_id": CANDIDATE_ID,
        "run_id": RUN_ID,
        "status": status,
        "created_at": REPORT_DATE + "T00:00:00Z",
        "preflight_report": {
            "path": rel_path(preflight_path),
            "sha256": f"sha256:{sha256_file(preflight_path)}",
        },
        "source_gated_pack": {
            "path": rel_path(PACK_MANIFEST),
            "sha256": sha256_prefixed_file(PACK_MANIFEST),
            "train_sha256": pack["train"]["sha256"],
            "eval_sha256": pack["eval"]["sha256"],
        },
        "base_model": {
            "path": str(base_path.resolve()),
            "format": "mlx_hf_safetensors_snapshot",
            "model_id_hint": "mlx-community/Qwen2.5-3B-Instruct-4bit",
            "config_sha256": decision_base_config_sha(decision),
        },
        "dataset": {
            "materialized_manifest": data_manifest["path"],
            "materialized_manifest_sha256": data_manifest["sha256"],
            "splits": data_manifest["splits"],
        },
        "train_config": {
            "trainer": "mlx_lm.lora",
            "fine_tune_type": "lora",
            "iters": 1,
            "batch_size": 1,
            "max_seq_length": 128,
            "num_layers": 1,
            "val_batches": 1,
            "save_every": 1,
            "mask_prompt": True,
            "offline": True,
        },
        "command": command_result["argv"],
        "offline_environment": offline_env_record(decision),
        "output_artifact": {
            "kind": "mlx_lora_adapter",
            "adapter_dir": str(Path(decision["adapter_output_dir"]).resolve()),
            "adapter_files": adapter_files,
            "primary_adapter": adapter_safetensors[-1] if adapter_safetensors else None,
        },
    }


def decision_base_config_sha(decision: dict[str, Any]) -> str | None:
    base_path = Path(decision["base_model_path"])
    config_path = base_path / "config.json"
    return f"sha256:{sha256_file(config_path)}" if config_path.exists() else None


def offline_env_record(decision: dict[str, Any]) -> dict[str, str]:
    record = {key: str(value) for key, value in decision["environment_template"].items()}
    record.update(OFFLINE_ENV)
    record["TRANSFORMERS_CACHE"] = str(Path(decision["output_root"]) / "hf_cache" / "transformers")
    return {key: record[key] for key in sorted(record)}


def build_report(
    *,
    preflight_path: Path,
    preflight: dict[str, Any],
    decision: dict[str, Any],
    pack: dict[str, Any],
    data_manifest: dict[str, Any],
    command_result: dict[str, Any],
    artifacts: dict[str, Any],
    candidate_manifest_path: Path,
    status: str,
) -> dict[str, Any]:
    python_path = command_result["argv"][0]
    adapter_config = artifacts.get("adapter_config") or {}
    return {
        "schema_version": 1,
        "task_id": TASK_ID,
        "report_date": REPORT_DATE,
        "policy_doc": rel_path(DOC),
        "preflight_report": {
            "path": rel_path(preflight_path),
            "sha256": f"sha256:{sha256_file(preflight_path)}",
            "selected_path_id": decision["selected_path_id"],
            "decision_status": decision["status"],
        },
        "safety": {
            "packages_installed": False,
            "model_downloads_attempted": False,
            "dataset_downloads_attempted": False,
            "network_access_attempted": False,
            "inference_only_gguf_used_as_trainable_base": False,
            "system_disk_model_writes_attempted": False,
            "system_disk_model_write_targets": [],
            "large_scale_training_started": False,
        },
        "training_backend": {
            "backend_id": decision["backend_id"],
            "python": python_path,
            "versions": package_versions(python_path),
        },
        "base_model": {
            "path": decision["base_model_path"],
            "format": "mlx_hf_safetensors_snapshot",
            "source": "14.1 selected local trainable base candidate",
            "config_sha256": decision_base_config_sha(decision),
        },
        "source_gated_pack": {
            "manifest": rel_path(PACK_MANIFEST),
            "manifest_sha256": sha256_prefixed_file(PACK_MANIFEST),
            "source_manifest": rel_path(SOURCE_MANIFEST),
            "source_manifest_sha256": sha256_prefixed_file(SOURCE_MANIFEST),
            "train_sha256": pack["train"]["sha256"],
            "eval_sha256": pack["eval"]["sha256"],
        },
        "dataset_materialization": data_manifest,
        "command": command_result,
        "offline_environment": offline_env_record(decision),
        "bounded_training": {
            "iters": 1,
            "batch_size": 1,
            "max_seq_length": 128,
            "num_layers": 1,
            "val_batches": 1,
            "save_every": 1,
        },
        "result": {
            "status": status,
            "returncode": command_result["returncode"],
            "timed_out": command_result["timed_out"],
            "adapter_config_summary": {
                "model": adapter_config.get("model"),
                "fine_tune_type": adapter_config.get("fine_tune_type"),
                "iters": adapter_config.get("iters"),
                "batch_size": adapter_config.get("batch_size"),
                "max_seq_length": adapter_config.get("max_seq_length"),
                "num_layers": adapter_config.get("num_layers"),
                "save_every": adapter_config.get("save_every"),
                "mask_prompt": adapter_config.get("mask_prompt"),
                "rank": adapter_config.get("lora_parameters", {}).get("rank")
                if isinstance(adapter_config.get("lora_parameters"), dict)
                else None,
            },
        },
        "artifacts": artifacts,
        "candidate_manifest": {
            "path": str(candidate_manifest_path.resolve()),
            "sha256": f"sha256:{sha256_file(candidate_manifest_path)}",
        },
        "next_unblocked_task": "run the read-only test agent for 14.2 Tiny MLX LoRA Training Smoke",
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    preflight_path = args.preflight.resolve()
    preflight = load_json(preflight_path)
    decision = validate_preflight(preflight)
    pack = validate_pack()
    data_manifest = materialize_mlx_data(decision, pack)
    command_result = run_training(decision, args.timeout_seconds)
    adapter_dir = Path(decision["adapter_output_dir"])
    artifacts = collect_artifacts(adapter_dir, data_manifest, command_result)
    adapter_has_output = any(Path(item["path"]).name == "adapters.safetensors" for item in artifacts["adapter_files"])
    status = "passed" if command_result["returncode"] == 0 and adapter_has_output else "failed"

    candidate_manifest_path = Path(decision["output_root"]) / "candidate_training_manifest.json"
    candidate_manifest = build_candidate_manifest(
        preflight_path=preflight_path,
        decision=decision,
        pack=pack,
        data_manifest=data_manifest,
        command_result=command_result,
        artifacts=artifacts,
        status="candidate" if status == "passed" else "failed",
    )
    write_json(candidate_manifest_path, candidate_manifest)
    report = build_report(
        preflight_path=preflight_path,
        preflight=preflight,
        decision=decision,
        pack=pack,
        data_manifest=data_manifest,
        command_result=command_result,
        artifacts=artifacts,
        candidate_manifest_path=candidate_manifest_path,
        status=status,
    )
    write_json(Path(args.output), report)
    return report


def main() -> int:
    args = parse_args()
    report = run(args)
    print(json.dumps({"status": report["result"]["status"], "report": str(Path(args.output).resolve())}, sort_keys=True))
    return 0 if report["result"]["status"] == "passed" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"tiny MLX LoRA training smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
