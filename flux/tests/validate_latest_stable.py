#!/usr/bin/env python3
"""Validate AdapterRegistry latest stable selection rules."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import adpt_v1
import make_adpt_fixtures


ROOT = Path(__file__).resolve().parents[2]
BASE = "qwen2.5-1.5b"


def write_fixture(
    root: Path,
    *,
    status: str,
    adapter_id: str,
    domain: str,
    version: str,
    valid_from: str,
    supersedes: list[str] | None = None,
) -> Path:
    metadata = make_adpt_fixtures.metadata(
        name=adapter_id.replace("_", " ").title(),
        adapter_id=adapter_id,
        domain=domain,
        base=BASE,
        status=status,
        version=version,
        valid_from=valid_from,
        rank=4,
        dtype="f16",
        confidence=0.8,
        dataset_name=f"{adapter_id}-dataset",
        dataset_rows=3,
        eval_name=f"{adapter_id}-eval",
        eval_score=0.9,
        eval_threshold=0.8,
        supersedes=supersedes,
    )
    spec = make_adpt_fixtures.FixtureSpec(
        status_dir=status,
        filename=f"{adapter_id}.adpt",
        metadata=metadata,
        tensors=(
            make_adpt_fixtures.TensorSpec(f"lora.{domain}.{adapter_id}.a", (4, 4), "lora_a"),
            make_adpt_fixtures.TensorSpec(f"lora.{domain}.{adapter_id}.b", (4, 4), "lora_b"),
        ),
    )
    path = root / status / spec.filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(make_adpt_fixtures.build_adpt_bytes(spec))
    return path


def build_registry(root: Path) -> adpt_v1.AdapterRegistry:
    write_fixture(
        root,
        status="stable",
        adapter_id="security_stable_v1",
        domain="security",
        version="v1",
        valid_from="2026-07-01",
    )
    write_fixture(
        root,
        status="stable",
        adapter_id="security_stable_v2",
        domain="security",
        version="v2",
        valid_from="2026-07-02",
        supersedes=["security_stable_v1"],
    )
    write_fixture(
        root,
        status="stable",
        adapter_id="security_stable_v10",
        domain="security",
        version="v10",
        valid_from="2026-07-03",
        supersedes=["security_stable_v2"],
    )
    write_fixture(
        root,
        status="stable",
        adapter_id="security_stable_v99_future",
        domain="security",
        version="v99",
        valid_from="2026-08-01",
    )
    write_fixture(
        root,
        status="candidate",
        adapter_id="security_candidate_v100",
        domain="security",
        version="v100",
        valid_from="2026-07-01",
    )
    write_fixture(
        root,
        status="deprecated",
        adapter_id="security_deprecated_v101",
        domain="security",
        version="v101",
        valid_from="2026-07-01",
    )
    write_fixture(
        root,
        status="stable",
        adapter_id="code_stable_v1",
        domain="code",
        version="v1",
        valid_from="2026-07-01",
    )
    return adpt_v1.AdapterRegistry.scan(root)


def validate_latest_selection() -> None:
    with tempfile.TemporaryDirectory(prefix="adpt-latest-stable-") as temp_dir:
        registry = build_registry(Path(temp_dir))

        if registry.latest_stable("security", BASE, as_of="2026-07-01").adapter_id != "security_stable_v1":
            raise AssertionError("as_of should exclude stable adapters before valid_from")
        if registry.latest_stable("security", BASE, as_of="2026-07-02").adapter_id != "security_stable_v2":
            raise AssertionError("v2 should win after its valid_from date")
        latest = registry.latest_stable("security", BASE, as_of="2026-07-31")
        if latest.adapter_id != "security_stable_v10":
            raise AssertionError(f"newer numeric version should win: {latest.adapter_id}")
        if registry.latestStable("security", BASE, as_of="2026-07-31") is not latest:
            raise AssertionError("latestStable alias should return the same entry")
        if registry.latest_stable("code", BASE, as_of="2026-07-31").adapter_id != "code_stable_v1":
            raise AssertionError("domain filter should select code stable adapter")

        deprecated_ids = [entry.adapter_id for entry in registry.query(status="deprecated")]
        if deprecated_ids != ["security_deprecated_v101"]:
            raise AssertionError(f"unexpected deprecated registry entries: {deprecated_ids}")


def validate_errors() -> None:
    with tempfile.TemporaryDirectory(prefix="adpt-latest-stable-") as temp_dir:
        registry = build_registry(Path(temp_dir))
        try:
            registry.latest_stable("security", BASE, as_of="2026-06-30")
        except adpt_v1.ADPTParseError as exc:
            if "latest stable adapter not found" not in str(exc):
                raise AssertionError(f"unexpected no-stable error: {exc}") from exc
        else:
            raise AssertionError("valid_from should exclude all future stable adapters")

        try:
            registry.latest_stable("missing", BASE, as_of="2026-07-31")
        except adpt_v1.ADPTParseError as exc:
            if "domain=missing" not in str(exc):
                raise AssertionError(f"unexpected missing-domain error: {exc}") from exc
        else:
            raise AssertionError("missing domain should fail")


def main() -> int:
    validate_latest_selection()
    validate_errors()
    print("latest stable selection validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, adpt_v1.ADPTParseError) as exc:
        print(f"latest stable validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
