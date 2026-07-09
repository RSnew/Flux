#!/usr/bin/env python3
"""Build the Phase 14.3 tiny MLX LoRA candidate runtime bridge report."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_training_smoke as training_smoke


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "tiny_mlx_lora_candidate_runtime_bridge.json"
TRAINING_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_training_smoke.json"
DOC = ROOT / "docs" / "tiny-mlx-lora-candidate-runtime-bridge.md"
TASK_ID = "14.3 Tiny MLX LoRA Candidate Runtime Bridge"
REPORT_DATE = "2026-07-09"
LAYER_RE = re.compile(r"^model\.layers\.(\d+)\.")
MODULE_RE = re.compile(r"^model\.layers\.\d+\.(.+)\.lora_[ab]$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-report", type=Path, default=TRAINING_REPORT)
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


def sha256_bytes(payload: bytes) -> str:
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def require_external_path(path_text: str, label: str) -> Path:
    path = Path(path_text).resolve()
    training_smoke.require_external_path(path, label)
    return path


def read_safetensors_header(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        prefix = handle.read(8)
        if len(prefix) != 8:
            raise AssertionError(f"{path} is too small to be safetensors")
        header_len = struct.unpack("<Q", prefix)[0]
        header_bytes = handle.read(header_len)
        if len(header_bytes) != header_len:
            raise AssertionError(f"{path} safetensors header is truncated")
    try:
        header = json.loads(header_bytes)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"{path} safetensors header is not JSON: {exc}") from exc
    if not isinstance(header, dict):
        raise AssertionError(f"{path} safetensors header must be an object")
    return header


def summarize_safetensors(path: Path) -> dict[str, Any]:
    header = read_safetensors_header(path)
    stat_size = path.stat().st_size
    header_len = struct.unpack("<Q", path.read_bytes()[:8])[0]
    tensor_items: list[dict[str, Any]] = []
    dtypes: set[str] = set()
    tuned_layers: set[int] = set()
    tuned_modules: set[str] = set()
    max_data_end = 0

    for name in sorted(key for key in header if key != "__metadata__"):
        raw = header[name]
        if not isinstance(raw, dict):
            raise AssertionError(f"safetensors tensor record must be an object: {name}")
        dtype = raw.get("dtype")
        shape = raw.get("shape")
        offsets = raw.get("data_offsets")
        if not isinstance(dtype, str) or not isinstance(shape, list) or not isinstance(offsets, list):
            raise AssertionError(f"safetensors tensor record is malformed: {name}")
        if len(offsets) != 2 or not all(isinstance(item, int) for item in offsets):
            raise AssertionError(f"safetensors tensor offsets are malformed: {name}")
        start, end = offsets
        if start < 0 or end <= start:
            raise AssertionError(f"safetensors tensor offsets are invalid: {name}")
        max_data_end = max(max_data_end, end)
        dtypes.add(dtype)
        layer_match = LAYER_RE.match(name)
        if layer_match:
            tuned_layers.add(int(layer_match.group(1)))
        module_match = MODULE_RE.match(name)
        if module_match:
            tuned_modules.add(module_match.group(1))
        tensor_items.append(
            {
                "name": name,
                "dtype": dtype,
                "shape": shape,
                "data_offsets": offsets,
                "byte_len": end - start,
            }
        )

    expected_size = 8 + header_len + max_data_end
    if expected_size != stat_size:
        raise AssertionError(
            f"safetensors data offsets imply {expected_size} bytes, file has {stat_size}"
        )

    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "bytes": stat_size,
        "format": "safetensors",
        "header_len": header_len,
        "header_sha256": sha256_bytes(canonical_json_bytes(header)),
        "metadata": header.get("__metadata__"),
        "tensor_count": len(tensor_items),
        "tensor_dtypes": sorted(dtypes),
        "tuned_layers": sorted(tuned_layers),
        "tuned_modules": sorted(tuned_modules),
        "tensors": tensor_items,
    }


def primary_adapter_from_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    output = manifest.get("output_artifact")
    if not isinstance(output, dict):
        raise AssertionError("candidate manifest output_artifact must be an object")
    primary = output.get("primary_adapter")
    if not isinstance(primary, dict):
        raise AssertionError("candidate manifest output_artifact.primary_adapter must be an object")
    return primary


def artifact_by_name(manifest: dict[str, Any], filename: str) -> dict[str, Any]:
    output = manifest.get("output_artifact")
    if not isinstance(output, dict):
        raise AssertionError("candidate manifest output_artifact must be an object")
    files = output.get("adapter_files")
    if not isinstance(files, list):
        raise AssertionError("candidate manifest output_artifact.adapter_files must be an array")
    for item in files:
        if isinstance(item, dict) and Path(str(item.get("path", ""))).name == filename:
            return item
    raise AssertionError(f"candidate manifest missing adapter file: {filename}")


def validate_training_report(report: dict[str, Any]) -> None:
    if report.get("task_id") != training_smoke.TASK_ID:
        raise AssertionError("14.3 input must be the canonical 14.2 training report")
    if report.get("result", {}).get("status") != "passed":
        raise AssertionError("14.3 cannot bridge a failed 14.2 candidate")
    if report.get("safety", {}).get("packages_installed") is not False:
        raise AssertionError("14.2 report safety flags must show no package install")


def build_report(training_report_path: Path) -> dict[str, Any]:
    training_report = load_json(training_report_path)
    validate_training_report(training_report)

    candidate_ref = training_report["candidate_manifest"]
    candidate_path = require_external_path(candidate_ref["path"], "14.2 candidate manifest")
    candidate_manifest = load_json(candidate_path)
    if sha256_file(candidate_path) != candidate_ref["sha256"]:
        raise AssertionError("14.2 candidate manifest hash mismatch")

    primary_ref = primary_adapter_from_manifest(candidate_manifest)
    primary_path = require_external_path(primary_ref["path"], "MLX primary adapter")
    if sha256_file(primary_path) != primary_ref["sha256"]:
        raise AssertionError("MLX primary adapter hash mismatch")
    if primary_path.stat().st_size != primary_ref["bytes"]:
        raise AssertionError("MLX primary adapter byte size mismatch")

    config_ref = artifact_by_name(candidate_manifest, "adapter_config.json")
    config_path = require_external_path(config_ref["path"], "MLX adapter config")
    adapter_config = load_json(config_path)
    if sha256_file(config_path) != config_ref["sha256"]:
        raise AssertionError("MLX adapter config hash mismatch")

    safetensors = summarize_safetensors(primary_path)
    lora_parameters = adapter_config.get("lora_parameters")
    if not isinstance(lora_parameters, dict):
        raise AssertionError("adapter_config.lora_parameters must be an object")

    rank = int(lora_parameters["rank"])
    tuned_layers = safetensors["tuned_layers"]
    input_summary = {
        "training_report": {
            "path": rel_path(training_report_path),
            "sha256": sha256_file(training_report_path),
        },
        "candidate_manifest": {
            "path": str(candidate_path),
            "sha256": sha256_file(candidate_path),
            "candidate_id": candidate_manifest["candidate_id"],
            "run_id": candidate_manifest["run_id"],
            "status": candidate_manifest["status"],
            "task_id": candidate_manifest["task_id"],
        },
        "source_gated_pack": candidate_manifest["source_gated_pack"],
        "base_model": candidate_manifest["base_model"],
        "adapter_config": {
            "path": str(config_path),
            "sha256": sha256_file(config_path),
            "fine_tune_type": adapter_config["fine_tune_type"],
            "rank": rank,
            "scale": lora_parameters.get("scale"),
            "dropout": lora_parameters.get("dropout"),
            "num_layers": adapter_config["num_layers"],
            "iters": adapter_config["iters"],
            "batch_size": adapter_config["batch_size"],
            "max_seq_length": adapter_config["max_seq_length"],
            "model": adapter_config["model"],
        },
        "primary_adapter": safetensors,
    }

    return {
        "schema_version": 1,
        "task_id": TASK_ID,
        "report_date": REPORT_DATE,
        "policy_doc": rel_path(DOC),
        "input": input_summary,
        "base_model_compatibility": {
            "train_base_format": candidate_manifest["base_model"]["format"],
            "train_base_path": candidate_manifest["base_model"]["path"],
            "model_id_hint": candidate_manifest["base_model"]["model_id_hint"],
            "adapter_base_path": adapter_config["model"],
            "base_path_matches_training_manifest": adapter_config["model"] == candidate_manifest["base_model"]["path"],
            "runtime_generation_backend": "llama.cpp-c-api",
            "runtime_base_payload_required": "gguf_base",
            "compatibility_status": "not_attachable_without_conversion_or_mlx_backend",
        },
        "adapter_summary": {
            "format": "mlx_lora_safetensors",
            "rank": rank,
            "scale": lora_parameters.get("scale"),
            "tensor_dtype": safetensors["tensor_dtypes"],
            "tensor_count": safetensors["tensor_count"],
            "tuned_layers": tuned_layers,
            "tuned_layer_count": len(tuned_layers),
            "tuned_modules": safetensors["tuned_modules"],
        },
        "bridge_decision": {
            "status": "blocked",
            "decision": "runtime_compatible_payload_required",
            "smallest_safe_bridge_path": (
                "Produce an offline runtime-compatible adapter payload, preferably a "
                "llama.cpp GGUF LoRA that can be referenced by the existing ADPT "
                "external_gguf_lora bridge, or add an MLX runtime backend that can "
                "attach the existing safetensors adapter directly."
            ),
            "can_reference_mlx_safetensors_directly_in_current_adpt_runtime": False,
            "adpt_reference_package_created": False,
            "repository_only_metadata_written": True,
            "missing_prerequisites": [
                "current ADPT runtime_bridge schema accepts external_gguf_lora only",
                "current llama.cpp C API backend expects a GGUF base and GGUF LoRA payload for attach/generate",
                "no local offline MLX LoRA safetensors to llama.cpp GGUF LoRA converter is validated in this repo",
                "no Flux MLX generation backend exists that can attach the 14.2 safetensors adapter directly",
            ],
            "next_repair_task": "14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight",
        },
        "safety": {
            "training_rerun": False,
            "packages_installed": False,
            "model_downloads_attempted": False,
            "dataset_downloads_attempted": False,
            "network_access_attempted": False,
            "system_disk_model_writes_attempted": False,
            "system_disk_model_write_targets": [],
            "large_adapter_artifacts_copied_to_repo": False,
        },
        "next_unblocked_task": "run the read-only test agent for 14.3 Tiny MLX LoRA Candidate Runtime Bridge",
    }


def main() -> int:
    args = parse_args()
    report = build_report(args.training_report)
    write_json(args.output, report)
    print(json.dumps({"output": rel_path(args.output), "task_id": TASK_ID}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"tiny MLX LoRA candidate runtime bridge failed: {exc}", file=__import__("sys").stderr)
        raise SystemExit(1)
