#!/usr/bin/env python3
"""Inventory local real llama.cpp base and adapter artifacts.

The scanner is intentionally read-only. It searches external/project fixture
roots for GGUF base models, GGUF LoRA adapters, local safetensors adapters, and
nearby tokenizer/config metadata while pruning build and cache directories.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCAN_ROOTS = (
    Path("/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures"),
    Path("/Volumes/Mac/2T训练ai计划/model-fixtures"),
    Path("/Volumes/RSnew_HardDisk/2T训练ai计划"),
    Path("/Volumes/Mac/2T训练ai计划"),
)
PRUNE_DIR_NAMES = {
    ".cache",
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".svn",
    ".venv",
    "__pycache__",
    "build",
    "cache",
    "Cache",
    "caches",
    "CMakeFiles",
    "DerivedData",
    "dist",
    "hf_cache",
    "node_modules",
    "target",
    "venv",
}
HASH_CHUNK_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class ArtifactRecord:
    path: str
    kind: str
    size_bytes: int
    sha256: str
    model_family: str
    likely_base_model: str
    direct_llamacpp: bool
    note: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "roots",
        nargs="*",
        type=Path,
        help="Override scan roots; defaults to external/project model fixture roots",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format",
    )
    parser.add_argument("--output", type=Path, help="Optional output path")
    return parser.parse_args()


def unique_existing_roots(roots: Iterable[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            resolved = root
        key = str(resolved)
        if key in seen or not root.exists():
            continue
        seen.add(key)
        result.append(root)
    return result


def is_candidate_file(path: Path) -> bool:
    name = path.name
    lower = name.lower()
    if lower.endswith(".gguf"):
        return True
    if lower in {"adapter_model.safetensors", "adapters.safetensors"}:
        return True
    if lower.endswith("_adapters.safetensors"):
        return True
    return lower in {
        "adapter_config.json",
        "config.json",
        "tokenizer.json",
        "tokenizer.model",
    }


def classify(path: Path) -> tuple[str, bool, str]:
    lower = path.name.lower()
    if lower.endswith(".gguf"):
        if "lora" in lower or "adapter" in lower:
            return ("lora_gguf", True, "Direct llama.cpp LoRA candidate.")
        return ("base_gguf", True, "Direct llama.cpp base model candidate.")
    if lower == "adapter_model.safetensors":
        return (
            "peft_adapter_safetensors",
            False,
            "PEFT adapter weights; requires conversion to GGUF before llama.cpp CLI attach.",
        )
    if lower == "adapters.safetensors" or lower.endswith("_adapters.safetensors"):
        return (
            "local_lora_safetensors",
            False,
            "Local LoRA-style safetensors; current file naming suggests MLX/local training output, not direct llama.cpp attach.",
        )
    if lower == "adapter_config.json":
        return ("adapter_config", False, "Adapter metadata; useful for base-model matching.")
    if lower.startswith("tokenizer."):
        return ("tokenizer_metadata", False, "Tokenizer metadata; not an attachable weight artifact.")
    return ("model_config", False, "Model metadata; not an attachable weight artifact.")


def has_pruned_component(path: Path) -> bool:
    return any(part in PRUNE_DIR_NAMES for part in path.parts)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def nearby_adapter_config(path: Path) -> dict[str, Any]:
    if path.name == "adapter_config.json":
        return read_json(path)
    candidate = path.parent / "adapter_config.json"
    if candidate.exists():
        return read_json(candidate)
    return {}


def infer_likely_base(path: Path) -> str:
    config = nearby_adapter_config(path)
    for key in ("base_model_name_or_path", "base_model", "model"):
        value = config.get(key)
        if isinstance(value, str) and value:
            return value
    lower = str(path).lower()
    if "tinyllama" in lower:
        return "TinyLlama/TinyLlama-1.1B-Chat-v1.0"
    if "qwen2.5" in lower or "qwen2_5" in lower:
        return "mlx-community/Qwen2.5-3B-Instruct-4bit"
    return "unknown"


def infer_family(path: Path, likely_base: str) -> str:
    combined = f"{path} {likely_base}".lower()
    if "tinyllama" in combined or "llama" in combined:
        return "llama"
    if "qwen2.5" in combined or "qwen2_5" in combined:
        return "qwen2.5"
    if "qwen" in combined:
        return "qwen"
    return "unknown"


def scan_roots(roots: Iterable[Path]) -> tuple[list[ArtifactRecord], list[str]]:
    existing_roots = unique_existing_roots(roots)
    seen_paths: set[str] = set()
    records: list[ArtifactRecord] = []
    for root in existing_roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(name for name in dirnames if name not in PRUNE_DIR_NAMES)
            base = Path(dirpath)
            for filename in sorted(filenames):
                path = base / filename
                if not is_candidate_file(path):
                    continue
                try:
                    dedupe_key = str(path.resolve())
                except OSError:
                    dedupe_key = str(path)
                if dedupe_key in seen_paths:
                    continue
                seen_paths.add(dedupe_key)
                kind, direct_llamacpp, note = classify(path)
                likely_base = infer_likely_base(path)
                records.append(
                    ArtifactRecord(
                        path=str(path),
                        kind=kind,
                        size_bytes=path.stat().st_size,
                        sha256=sha256_file(path),
                        model_family=infer_family(path, likely_base),
                        likely_base_model=likely_base,
                        direct_llamacpp=direct_llamacpp,
                        note=note,
                    )
                )
    records.sort(key=lambda item: (item.kind, item.path))
    return records, [str(root) for root in existing_roots]


def summary(records: list[ArtifactRecord], roots: list[str]) -> dict[str, Any]:
    base_gguf = sum(1 for item in records if item.kind == "base_gguf")
    lora_gguf = sum(1 for item in records if item.kind == "lora_gguf")
    safetensors = sum(1 for item in records if item.kind.endswith("safetensors"))
    metadata = len(records) - base_gguf - lora_gguf - safetensors
    false_positive_build_cache_matches = sum(
        1 for item in records if has_pruned_component(Path(item.path))
    )
    return {
        "scan_roots": roots,
        "pruned_directory_names": sorted(PRUNE_DIR_NAMES),
        "artifact_count": len(records),
        "base_gguf_count": base_gguf,
        "lora_gguf_count": lora_gguf,
        "safetensors_adapter_count": safetensors,
        "metadata_count": metadata,
        "compatible_local_gguf_pair_found": bool(base_gguf and lora_gguf),
        "false_positive_build_cache_matches": false_positive_build_cache_matches,
    }


def markdown_table(records: list[ArtifactRecord]) -> str:
    if not records:
        return "_No candidate artifacts found under the scanned roots._\n"
    lines = [
        "| kind | direct llama.cpp | size MiB | sha256 | family | likely base | path | note |",
        "| --- | --- | ---: | --- | --- | --- | --- | --- |",
    ]
    for item in records:
        size_mib = item.size_bytes / (1024 * 1024)
        lines.append(
            "| {kind} | {direct} | {size:.2f} | `{sha}` | {family} | {base} | `{path}` | {note} |".format(
                kind=item.kind,
                direct="yes" if item.direct_llamacpp else "no",
                size=size_mib,
                sha=item.sha256,
                family=item.model_family,
                base=item.likely_base_model,
                path=item.path,
                note=item.note,
            )
        )
    return "\n".join(lines) + "\n"


def render_markdown(records: list[ArtifactRecord], roots: list[str]) -> str:
    data = summary(records, roots)
    roots_text = "\n".join(f"- `{root}`" for root in data["scan_roots"])
    pruned_text = ", ".join(f"`{name}`" for name in data["pruned_directory_names"])
    pair_status = (
        "found"
        if data["compatible_local_gguf_pair_found"]
        else "not found; real LoRA smoke remains blocked until fixture acquisition"
    )
    return f"""# Real llama.cpp Artifact Inventory

Task id: 8.1 Local Real Artifact Inventory.

## Reproducible Command

```sh
python3 flux/tests/llama_real_artifact_inventory.py --output docs/real-llama-artifact-inventory.md
```

## Scan Roots

{roots_text if roots_text else "_No configured roots exist on this machine._"}

Pruned directory names: {pruned_text}.

## Summary

- Artifact candidates: {data["artifact_count"]}
- Base GGUF candidates: {data["base_gguf_count"]}
- GGUF LoRA candidates: {data["lora_gguf_count"]}
- Safetensors adapter candidates: {data["safetensors_adapter_count"]}
- Metadata candidates: {data["metadata_count"]}
- Compatible local base GGUF + GGUF LoRA pair: {pair_status}
- false_positive_build_cache_matches: {data["false_positive_build_cache_matches"]}

## Candidates

{markdown_table(records)}"""


def payload(records: list[ArtifactRecord], roots: list[str]) -> dict[str, Any]:
    return {
        "summary": summary(records, roots),
        "artifacts": [asdict(item) for item in records],
    }


def main() -> int:
    args = parse_args()
    roots = args.roots if args.roots else list(DEFAULT_SCAN_ROOTS)
    records, existing_roots = scan_roots(roots)
    if args.format == "json":
        output = json.dumps(payload(records, existing_roots), indent=2, sort_keys=True)
    else:
        output = render_markdown(records, existing_roots)
    if args.output:
        args.output.write_text(output + ("\n" if not output.endswith("\n") else ""), encoding="utf-8")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        print(f"llama real artifact inventory failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
