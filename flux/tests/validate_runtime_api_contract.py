#!/usr/bin/env python3
"""Validate Runtime API Contract v0 stubs and structured errors."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "adapter-runtime-api-contract.md"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
EXPECTED_UNAVAILABLE = FIXTURE_ROOT / "expected_runtime_llamacpp_unavailable.json"
BASE_PATH = Path("/models/qwen2.5-1.5b.gguf")
BASE_MODEL_ID = "qwen2.5-1.5b"
PROMPT = "Explain safe password hashing."


def normalized_json(value: dict[str, Any]) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_contract_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "Model.open(base_path)",
        "Adapter.open(path)",
        "Model.attach_adapter(adapter)",
        "Model.detach_adapter(adapter_id)",
        "Model.generate(prompt)",
        "Adapter.close()",
        "backend_unavailable",
        "mock-adapter-runtime",
        "RuntimeAPIError.to_json()",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"runtime contract doc missing terms: {missing}")


def validate_llamacpp_unavailable_error() -> None:
    try:
        adpt_v1.Model.open(BASE_PATH, base_model_id=BASE_MODEL_ID)
    except adpt_v1.RuntimeAPIError as exc:
        response = exc.to_json()
    else:
        raise AssertionError("default llama.cpp backend should be unavailable")

    adpt_v1.validate_runtime_error_response(response)
    expected = normalized_json(load_json(EXPECTED_UNAVAILABLE))
    if normalized_json(response) != expected:
        raise AssertionError("llama.cpp unavailable error differs from golden fixture")


def validate_mock_lifecycle() -> None:
    model = adpt_v1.Model.open(
        BASE_PATH,
        base_model_id=BASE_MODEL_ID,
        backend="mock-adapter-runtime",
    )
    with adpt_v1.Adapter.open(SECURITY) as adapter:
        attached = model.attach_adapter(adapter, scale=0.75)
        adpt_v1.validate_runtime_success_response(attached)
        if attached["attached_adapters"][0]["adapter_id"] != "security_stable_v1":
            raise AssertionError(f"unexpected attached adapter: {attached}")
        if attached["attached_adapters"][0]["scale"] != 0.75:
            raise AssertionError(f"unexpected adapter scale: {attached}")

        generated = model.generate(PROMPT, max_tokens=8)
        adpt_v1.validate_runtime_generate_response(generated)
        if generated["prompt_hash"] != adpt_v1.prompt_sha256(PROMPT):
            raise AssertionError(f"unexpected prompt hash: {generated}")
        if generated["attached_adapters"][0]["adapter_id"] != adapter.adapter_id:
            raise AssertionError(f"generate did not preserve attached adapter: {generated}")
        if "mock-adapter-runtime" not in generated["text"]:
            raise AssertionError(f"mock generation text should identify backend: {generated}")

        detached = model.detach_adapter(adapter.adapter_id)
        adpt_v1.validate_runtime_success_response(detached)
        if detached["attached_adapters"]:
            raise AssertionError(f"detach should clear active adapters: {detached}")

    if adapter.is_open:
        raise AssertionError("Adapter context manager should close mmap handle")


def validate_runtime_error_negatives() -> None:
    valid = load_json(EXPECTED_UNAVAILABLE)
    missing = dict(valid)
    missing.pop("backend")
    try:
        adpt_v1.validate_runtime_error_response(missing)
    except ValueError as exc:
        if "missing field: backend" not in str(exc):
            raise AssertionError(f"unexpected missing backend error: {exc}") from exc
    else:
        raise AssertionError("runtime error without backend should fail")

    extra = dict(valid)
    extra["schema_version"] = 1
    try:
        adpt_v1.validate_runtime_error_response(extra)
    except ValueError as exc:
        if "unexpected field: schema_version" not in str(exc):
            raise AssertionError(f"unexpected extra field error: {exc}") from exc
    else:
        raise AssertionError("runtime error with extra field should fail")


def validate_mock_lifecycle_errors() -> None:
    model = adpt_v1.Model.open(
        BASE_PATH,
        base_model_id=BASE_MODEL_ID,
        backend="mock-adapter-runtime",
    )
    with adpt_v1.Adapter.open(SECURITY) as adapter:
        try:
            model.attach_adapter(adapter, scale=0.0)
        except adpt_v1.RuntimeAPIError as exc:
            response = exc.to_json()
            adpt_v1.validate_runtime_error_response(response)
            if response["error"]["code"] != "invalid_request":
                raise AssertionError(f"unexpected scale error: {response}")
            if response["backend"] != "mock-adapter-runtime":
                raise AssertionError(f"scale error should preserve backend: {response}")
        else:
            raise AssertionError("attach with scale=0 should fail")

        model.attach_adapter(adapter)
        try:
            model.detach_adapter("missing_adapter")
        except adpt_v1.RuntimeAPIError as exc:
            response = exc.to_json()
            if response["error"]["code"] != "adapter_not_attached":
                raise AssertionError(f"unexpected detach error: {response}")
        else:
            raise AssertionError("detach of missing adapter should fail")

        try:
            model.generate("", max_tokens=8)
        except adpt_v1.RuntimeAPIError as exc:
            response = exc.to_json()
            if response["error"]["code"] != "invalid_request":
                raise AssertionError(f"unexpected generate error: {response}")
        else:
            raise AssertionError("empty prompt should fail")


def main() -> int:
    validate_contract_doc()
    validate_llamacpp_unavailable_error()
    validate_mock_lifecycle()
    validate_runtime_error_negatives()
    validate_mock_lifecycle_errors()
    print("runtime API contract validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"runtime API contract validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
