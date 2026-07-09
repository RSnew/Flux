#!/usr/bin/env python3
"""Validate Router v1 embedding stub routing against the ADPT registry."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import make_adpt_fixtures


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
EXPECTED = FIXTURE_ROOT / "expected_router_v1_embedding.json"
BASE = "qwen2.5-1.5b"
AS_OF = "2026-07-31"

ROUTER_CASES = (
    (
        "security",
        "password hashing audit",
        "security_stable_v1",
        "security",
        ("password", "hashing", "audit"),
    ),
    (
        "code",
        "python code json exception",
        "code_candidate_v1",
        "code",
        ("code", "python", "json", "exception"),
    ),
    (
        "flux",
        "flux native app runtime bridge apc",
        "flux_archive_v1",
        "flux",
        ("flux", "native app", "runtime bridge", "apc"),
    ),
    (
        "training",
        "training fine tuning dataset eval promote",
        "training_stable_v1",
        "training",
        ("training", "fine tuning", "dataset", "eval", "promote"),
    ),
)


def copy_fixture_registry(root: Path) -> None:
    for status in ("stable", "candidate", "archive"):
        source = FIXTURE_ROOT / status
        if source.exists():
            shutil.copytree(source, root / status)


def write_training_fixture(root: Path) -> None:
    metadata = make_adpt_fixtures.metadata(
        name="Training Stable v1",
        adapter_id="training_stable_v1",
        domain="training",
        base=BASE,
        status="stable",
        version="v1",
        valid_from="2026-07-01",
        rank=4,
        dtype="f16",
        confidence=0.84,
        dataset_name="training-synthetic-smoke",
        dataset_rows=8,
        eval_name="training-golden-smoke",
        eval_score=0.88,
        eval_threshold=0.8,
    )
    spec = make_adpt_fixtures.FixtureSpec(
        status_dir="stable",
        filename="training_stable_v1.adpt",
        metadata=metadata,
        tensors=(
            make_adpt_fixtures.TensorSpec("lora.training.layers.0.attention.wq.a", (4, 4), "lora_a"),
            make_adpt_fixtures.TensorSpec("lora.training.layers.0.attention.wq.b", (4, 4), "lora_b"),
        ),
    )
    path = root / spec.status_dir / spec.filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(make_adpt_fixtures.build_adpt_bytes(spec))


def candidate_json(candidates: tuple[adpt_v1.RouterAdapterCandidate, ...]) -> list[dict[str, Any]]:
    return [candidate.to_json() for candidate in candidates]


def domain_json(candidates: tuple[adpt_v1.RouterDomainCandidate, ...]) -> list[dict[str, Any]]:
    return [candidate.to_json() for candidate in candidates]


def build_records() -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="adapter-router-v1-") as temp_dir:
        registry_root = Path(temp_dir)
        copy_fixture_registry(registry_root)
        write_training_fixture(registry_root)

        registry = adpt_v1.AdapterRegistry.scan(registry_root)
        backend = adpt_v1.FakeTaskEmbeddingBackend()
        router = adpt_v1.EmbeddingRouter(
            registry,
            base_model_id=BASE,
            embedding_backend=backend,
            as_of=AS_OF,
        )

        records: list[dict[str, Any]] = []
        for (
            case_name,
            prompt,
            expected_adapter_id,
            expected_domain,
            expected_terms,
        ) in ROUTER_CASES:
            prompt_embedding = backend.embed(prompt)
            domain_candidates = router.score_domains(prompt)
            adapter_candidates = router.route(prompt, top_k=2)
            helper_candidates = adpt_v1.route_prompt_embeddings_v1(
                registry,
                prompt,
                base_model_id=BASE,
                top_k=2,
                embedding_backend=backend,
                as_of=AS_OF,
            )
            if [candidate.to_json() for candidate in adapter_candidates] != [
                candidate.to_json() for candidate in helper_candidates
            ]:
                raise AssertionError(f"{case_name} helper route differs from router.route")
            if not adapter_candidates:
                raise AssertionError(f"{case_name} prompt returned no adapter candidates")

            selected = adapter_candidates[0]
            if selected.adapter_id != expected_adapter_id:
                raise AssertionError(
                    f"{case_name} prompt expected {expected_adapter_id}, got {selected.adapter_id}"
                )
            if selected.domain != expected_domain:
                raise AssertionError(
                    f"{case_name} prompt expected domain {expected_domain}, got {selected.domain}"
                )
            if domain_candidates[0].domain != expected_domain:
                raise AssertionError(
                    f"{case_name} expected top domain {expected_domain}, got {domain_candidates[0].domain}"
                )
            for term in expected_terms:
                if term not in domain_candidates[0].matched_keywords:
                    raise AssertionError(f"{case_name} missing matched term: {term}")
            if not any(
                item == "embedding_backend=fake-task-embedding-v1"
                for item in selected.rationale
            ):
                raise AssertionError(f"{case_name} candidate lacks embedding backend rationale")
            if not any(item.startswith("similarity=") for item in selected.rationale):
                raise AssertionError(f"{case_name} candidate lacks similarity rationale")

            records.append(
                {
                    "case": case_name,
                    "domain_scores": domain_json(domain_candidates),
                    "prompt": prompt,
                    "prompt_embedding": prompt_embedding.to_json(),
                    "selected": candidate_json(adapter_candidates),
                }
            )

        if router.route("make a grocery list", top_k=3) != ():
            raise AssertionError("unmatched prompt should not select adapters")

        records.append(
            {
                "case": "unmatched",
                "domain_scores": domain_json(router.score_domains("make a grocery list")),
                "prompt": "make a grocery list",
                "prompt_embedding": backend.embed("make a grocery list").to_json(),
                "selected": [],
            }
        )

        return records


def golden_text() -> str:
    return json.dumps(build_records(), indent=2, sort_keys=True) + "\n"


def validate_golden() -> None:
    generated = golden_text()
    expected = EXPECTED.read_text(encoding="utf-8")
    if generated != expected:
        raise AssertionError("router v1 embedding golden JSON differs from generated output")


def validate_errors() -> None:
    backend = adpt_v1.FakeTaskEmbeddingBackend()
    try:
        backend.embed("")
    except ValueError as exc:
        if "text must be a non-empty string" not in str(exc):
            raise AssertionError(f"unexpected empty embedding error: {exc}") from exc
    else:
        raise AssertionError("empty embedding text should fail")

    try:
        adpt_v1.FakeTaskEmbeddingBackend(())
    except ValueError as exc:
        if "embedding vocabulary must be non-empty" not in str(exc):
            raise AssertionError(f"unexpected vocabulary error: {exc}") from exc
    else:
        raise AssertionError("empty embedding vocabulary should fail")

    with tempfile.TemporaryDirectory(prefix="adapter-router-v1-") as temp_dir:
        registry_root = Path(temp_dir)
        copy_fixture_registry(registry_root)
        registry = adpt_v1.AdapterRegistry.scan(registry_root)

        router = adpt_v1.EmbeddingRouter(
            registry,
            base_model_id=BASE,
            embedding_backend=backend,
            as_of=AS_OF,
        )
        try:
            router.route("password", top_k=0)
        except ValueError as exc:
            if "top_k must be positive" not in str(exc):
                raise AssertionError(f"unexpected top_k error: {exc}") from exc
        else:
            raise AssertionError("top_k=0 should fail")

        try:
            router.score_domains("   ")
        except ValueError as exc:
            if "prompt must be a non-empty string" not in str(exc):
                raise AssertionError(f"unexpected prompt error: {exc}") from exc
        else:
            raise AssertionError("empty prompt should fail")

        try:
            adpt_v1.EmbeddingRouter(
                registry,
                base_model_id=BASE,
                domain_profiles=(("security", ("password",)), ("security", ("cve",))),
            )
        except ValueError as exc:
            if "duplicate domain profile: security" not in str(exc):
                raise AssertionError(f"unexpected duplicate profile error: {exc}") from exc
        else:
            raise AssertionError("duplicate domain profiles should fail")

        try:
            adpt_v1.EmbeddingRouter(registry, base_model_id=BASE, min_score=-0.1)
        except ValueError as exc:
            if "min_score must be non-negative" not in str(exc):
                raise AssertionError(f"unexpected min_score error: {exc}") from exc
        else:
            raise AssertionError("negative min_score should fail")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-golden", action="store_true")
    args = parser.parse_args(argv)
    if args.print_golden:
        sys.stdout.write(golden_text())
        return 0

    validate_golden()
    validate_errors()
    print("adapter router v1 embedding validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter embedding router validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
