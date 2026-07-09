#!/usr/bin/env python3
"""Validate candidate manifest to ADPT conversion fixtures."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import candidate_to_adpt


ROOT = Path(__file__).resolve().parents[2]
CONVERTER = ROOT / "flux" / "tests" / "candidate_to_adpt.py"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "training_pipeline"
DATASET_ROOT = FIXTURE_ROOT / "dataset_layout"
NEGATIVE = FIXTURE_ROOT / "candidate_contract" / "missing_dataset_hash.json"
DOMAINS = ("security", "code")
RUN_DATE = "2026-07-08"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def manifest_path(domain: str) -> Path:
    return DATASET_ROOT / "runs" / RUN_DATE / domain / "candidate_manifest.json"


def checked_in_output_path(manifest: Path) -> Path:
    value = load_json(manifest)
    if not isinstance(value, dict):
        raise AssertionError(f"{manifest} must contain a JSON object")
    return candidate_to_adpt.resolve_output_path(manifest, value)


def validate_package_metadata(package: adpt_v1.ADPTPackage, manifest: dict[str, Any]) -> None:
    metadata = package.metadata
    expected = {
        "adapter_id": manifest["candidate_id"],
        "domain": manifest["domain"],
        "base": manifest["base_model_id"],
        "status": "candidate",
        "version": f"v{RUN_DATE.replace('-', '')}",
        "valid_from": RUN_DATE,
        "rank": manifest["rank"],
        "dtype": manifest["dtype"],
    }
    for field, expected_value in expected.items():
        if metadata[field] != expected_value:
            raise AssertionError(f"metadata.{field} expected {expected_value!r}, got {metadata[field]!r}")

    if metadata["source_dataset"]["sha256"] != manifest["dataset_hash"].removeprefix("sha256:"):
        raise AssertionError("metadata source_dataset sha256 does not match manifest dataset_hash")
    if metadata["source_dataset"]["rows"] != manifest["dataset"]["example_count"]:
        raise AssertionError("metadata source_dataset rows does not match manifest example_count")
    if metadata["eval_score"]["threshold"] != manifest["eval_config"]["min_score"]:
        raise AssertionError("metadata eval threshold does not match manifest eval_config.min_score")
    if metadata["eval_score"]["passed"] is not False:
        raise AssertionError("candidate conversion should leave eval_score.passed false before regression")

    tensor_names = [record.name for record in package.tensor_index]
    expected_prefix = f"lora.{manifest['domain']}.candidate.layers.0.attention.wq."
    if tensor_names != [f"{expected_prefix}a", f"{expected_prefix}b"]:
        raise AssertionError(f"unexpected converted tensor names: {tensor_names}")
    if package.header.tensor_count != 2:
        raise AssertionError(f"expected two dummy tensor records, got {package.header.tensor_count}")


def run_converter(manifest: Path, output: Path) -> dict[str, Any]:
    raw = subprocess.check_output(
        [sys.executable, str(CONVERTER), str(manifest), "--output", str(output)],
        text=True,
    )
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise AssertionError("converter CLI should print a JSON object")
    return value


def validate_conversion_and_registry() -> None:
    with tempfile.TemporaryDirectory(prefix="candidate-to-adpt-") as temp_dir:
        temp_root = Path(temp_dir)
        registry_root = temp_root / "registry"
        candidate_dir = registry_root / "candidate"
        candidate_dir.mkdir(parents=True)

        expected_ids: list[str] = []
        for domain in DOMAINS:
            source_manifest = manifest_path(domain)
            manifest = load_json(source_manifest)
            if not isinstance(manifest, dict):
                raise AssertionError(f"{source_manifest} must contain a JSON object")

            checked_in = checked_in_output_path(source_manifest)
            if not checked_in.is_file():
                raise AssertionError(f"converted ADPT fixture missing: {checked_in.relative_to(ROOT)}")

            generated = temp_root / domain / "candidate.adpt"
            summary = run_converter(source_manifest, generated)
            if summary["adapter_id"] != manifest["candidate_id"]:
                raise AssertionError(f"converter summary adapter_id mismatch: {summary}")
            if summary["size_bytes"] != generated.stat().st_size:
                raise AssertionError(f"converter summary size mismatch: {summary}")

            if generated.read_bytes() != checked_in.read_bytes():
                raise AssertionError(
                    f"generated candidate ADPT differs from fixture: {checked_in.relative_to(ROOT)}"
                )

            package = adpt_v1.parse_adpt(generated)
            validate_package_metadata(package, manifest)
            expected_ids.append(manifest["candidate_id"])
            shutil.copy2(generated, candidate_dir / f"{manifest['candidate_id']}.adpt")

        registry = adpt_v1.AdapterRegistry.scan(registry_root)
        actual_ids = [entry.adapter_id for entry in registry.query(status="candidate")]
        if actual_ids != sorted(expected_ids):
            raise AssertionError(f"registry candidate ids expected {sorted(expected_ids)}, got {actual_ids}")
        for domain in DOMAINS:
            domain_ids = [entry.adapter_id for entry in registry.query(domain=domain, status="candidate")]
            if domain_ids != [load_json(manifest_path(domain))["candidate_id"]]:
                raise AssertionError(f"registry query for {domain} returned {domain_ids}")


def validate_negative_manifest() -> None:
    with tempfile.TemporaryDirectory(prefix="candidate-to-adpt-negative-") as temp_dir:
        proc = subprocess.run(
            [
                sys.executable,
                str(CONVERTER),
                str(NEGATIVE),
                "--output",
                str(Path(temp_dir) / "bad.adpt"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            raise AssertionError("missing dataset_hash manifest should fail conversion")
        if "missing manifest field: dataset_hash" not in proc.stderr:
            raise AssertionError(f"unexpected negative converter error: {proc.stderr}")


def main() -> int:
    validate_conversion_and_registry()
    validate_negative_manifest()
    print("candidate to ADPT conversion validation ok")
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
    ) as exc:
        print(f"candidate to ADPT validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
