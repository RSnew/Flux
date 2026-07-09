#!/usr/bin/env python3
"""Validate Runtime API Contract multi-adapter attach v0 behavior."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "adapter-runtime-api-contract.md"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
CODE = FIXTURE_ROOT / "candidate" / "code_candidate_v1.adpt"
FLUX = FIXTURE_ROOT / "archive" / "flux_archive_v1.adpt"
BASE_PATH = Path("/models/qwen2.5-1.5b.gguf")
BASE_MODEL_ID = "qwen2.5-1.5b"
PROMPT = "Explain safe password hashing and include a short code example."


def validate_doc_terms() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "Multi-Adapter Attach v0",
        "at most two adapters",
        "adapter_limit_exceeded",
        "adapter dtype",
        "lifecycle JSON lists both adapters",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"runtime contract doc missing multi-adapter terms: {missing}")


def open_model() -> adpt_v1.Model:
    return adpt_v1.Model.open(
        BASE_PATH,
        base_model_id=BASE_MODEL_ID,
        backend="mock-adapter-runtime",
    )


def attached_ids(response: dict[str, object]) -> list[str]:
    return [item["adapter_id"] for item in response["attached_adapters"]]  # type: ignore[index]


def validate_two_adapter_lifecycle() -> None:
    model = open_model()
    with adpt_v1.Adapter.open(SECURITY) as security, adpt_v1.Adapter.open(CODE) as code:
        first = model.attach_adapter(security, scale=0.75)
        adpt_v1.validate_runtime_success_response(first)
        if attached_ids(first) != ["security_stable_v1"]:
            raise AssertionError(f"unexpected first attach state: {first}")

        second = model.attach_adapter(code, scale=0.5)
        adpt_v1.validate_runtime_success_response(second)
        if attached_ids(second) != ["security_stable_v1", "code_candidate_v1"]:
            raise AssertionError(f"lifecycle JSON should list both adapters: {second}")
        if [item["scale"] for item in second["attached_adapters"]] != [0.75, 0.5]:
            raise AssertionError(f"unexpected adapter scales: {second}")

        generated = model.generate(PROMPT, max_tokens=12)
        adpt_v1.validate_runtime_generate_response(generated)
        if attached_ids(generated) != ["security_stable_v1", "code_candidate_v1"]:
            raise AssertionError(f"generate should preserve both adapters: {generated}")
        if "security_stable_v1,code_candidate_v1" not in generated["text"]:
            raise AssertionError(f"generation text should include both adapter ids: {generated}")

        detached = model.detach_adapter("security_stable_v1")
        adpt_v1.validate_runtime_success_response(detached)
        if attached_ids(detached) != ["code_candidate_v1"]:
            raise AssertionError(f"detach should leave the other adapter active: {detached}")


def validate_limit_and_replace() -> None:
    model = open_model()
    with (
        adpt_v1.Adapter.open(SECURITY) as security,
        adpt_v1.Adapter.open(CODE) as code,
        adpt_v1.Adapter.open(FLUX) as flux,
    ):
        model.attach_adapter(security, scale=0.75)
        model.attach_adapter(code, scale=0.5)

        replaced = model.attach_adapter(security, scale=1.25)
        adpt_v1.validate_runtime_success_response(replaced)
        if attached_ids(replaced) != ["code_candidate_v1", "security_stable_v1"]:
            raise AssertionError(f"reattach should move adapter to newest position: {replaced}")
        if [item["scale"] for item in replaced["attached_adapters"]] != [0.5, 1.25]:
            raise AssertionError(f"reattach should replace scale: {replaced}")

        try:
            model.attach_adapter(flux, scale=0.25)
        except adpt_v1.RuntimeAPIError as exc:
            response = exc.to_json()
            adpt_v1.validate_runtime_error_response(response)
            if response["error"]["code"] != "adapter_limit_exceeded":
                raise AssertionError(f"unexpected adapter limit error: {response}")
            if response["error"]["details"]["max_attached_adapters"] != 2:
                raise AssertionError(f"limit error should include max adapters: {response}")
        else:
            raise AssertionError("attaching a third adapter should fail")


def validate_conflict_policy() -> None:
    model = open_model()
    with adpt_v1.Adapter.open(SECURITY) as security, adpt_v1.Adapter.open(CODE) as code:
        model.attach_adapter(security)

        wrong_base = replace(code, base_model_id="other-base")
        try:
            model.attach_adapter(wrong_base)
        except adpt_v1.RuntimeAPIError as exc:
            response = exc.to_json()
            if response["error"]["code"] != "incompatible_adapter":
                raise AssertionError(f"unexpected base conflict error: {response}")
            if response["error"]["details"]["adapter_base_model_id"] != "other-base":
                raise AssertionError(f"base conflict should identify adapter base: {response}")
        else:
            raise AssertionError("adapter with different base should fail")

        wrong_dtype = replace(code, dtype="bf16")
        try:
            model.attach_adapter(wrong_dtype)
        except adpt_v1.RuntimeAPIError as exc:
            response = exc.to_json()
            if response["error"]["code"] != "incompatible_adapter":
                raise AssertionError(f"unexpected dtype conflict error: {response}")
            if response["error"]["details"]["adapter_dtype"] != "bf16":
                raise AssertionError(f"dtype conflict should identify adapter dtype: {response}")
            if response["error"]["details"]["attached_dtype"] != "f16":
                raise AssertionError(f"dtype conflict should identify attached dtype: {response}")
        else:
            raise AssertionError("adapter with different dtype should fail")


def main() -> int:
    validate_doc_terms()
    validate_two_adapter_lifecycle()
    validate_limit_and_replace()
    validate_conflict_policy()
    print("multi-adapter attach validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"multi-adapter attach validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
