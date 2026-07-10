#!/usr/bin/env python3
"""No-side-effect prompt envelope plan for local runtime backend calls."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_job_readback import _validate_snapshot
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.11 Runtime Prompt Envelope Contract"
RECORD_TYPE = "runtime_prompt_envelope_plan"
MAX_PROMPT_BYTES = 8192
ABSOLUTE_MAX_PROMPT_BYTES = 262144
MATERIALIZABLE_STATUSES = frozenset(("queued", "running"))
SCOPE_SIDE_EFFECTS = {
    "ledger_appends": 0,
    "prompt_files_written": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "generation_started": False,
}


class RuntimePromptEnvelopeError(ValueError):
    """Raised when a runtime prompt envelope would not materialize."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.plan = plan
        codes = ", ".join(reason["code"] for reason in plan.get("blocked_reasons", []))
        super().__init__(f"runtime prompt envelope rejected: {codes}")


def _blocked_reason(
    code: str,
    stage: str,
    field: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reason: dict[str, Any] = {
        "code": code,
        "stage": stage,
        "field": field,
        "message": message,
    }
    if details is not None:
        reason["details"] = details
    return reason


def _canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _sha256_bytes(value: bytes) -> str:
    return f"sha256:{hashlib.sha256(value).hexdigest()}"


def _is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith("sha256:"):
        return False
    digest = value.removeprefix("sha256:")
    return len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)


def _validate_max_prompt_bytes(value: Any, blocked: list[dict[str, Any]]) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value > ABSOLUTE_MAX_PROMPT_BYTES:
        blocked.append(
            _blocked_reason(
                "prompt_size_bound_invalid",
                "prompt_bounds",
                "max_prompt_bytes",
                "max_prompt_bytes must be a positive integer under the absolute prompt bound",
                details={"absolute_max_prompt_bytes": ABSOLUTE_MAX_PROMPT_BYTES},
            )
        )
        return None
    return value


def _validate_job_snapshot(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "job_snapshot",
                "prompt envelope planning requires one 15.1 runtime job snapshot object",
            )
        )
        return None

    snapshot = deepcopy(value)
    snapshot_blockers: list[dict[str, Any]] = []
    _validate_snapshot(snapshot, row_index=0, blocked=snapshot_blockers)
    if snapshot_blockers:
        blocked.append(
            _blocked_reason(
                "job_snapshot_contract_violation",
                "job_snapshot",
                "job_snapshot",
                "prompt envelope planning requires a schema-valid 15.1 runtime job snapshot",
                details={"blocked_codes": [reason["code"] for reason in snapshot_blockers]},
            )
        )
        return None

    if snapshot["status"] not in MATERIALIZABLE_STATUSES:
        blocked.append(
            _blocked_reason(
                "job_status_not_materializable",
                "job_snapshot",
                "status",
                "prompt envelopes may only be materialized for queued or running jobs",
                details={"job_id": snapshot["job_id"], "status": snapshot["status"]},
            )
        )
    return snapshot


def _validate_prompt_path_ref(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "prompt_source_ref_invalid",
                "prompt_source",
                "path_ref",
                "external prompt source requires an external runtime-state path reference",
            )
        )
        return None

    ref = deepcopy(value)
    relative_path = ref.get("relative_path")
    if ref.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "prompt_source_ref_invalid",
                "prompt_source",
                "path_ref.kind",
                "prompt path reference kind must be external_runtime_state_ref",
            )
        )
    if ref.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "prompt_source",
                "path_ref.root",
                "prompt path reference must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "prompt_source_ref_invalid",
                "prompt_source",
                "path_ref.relative_path",
                "prompt path relative_path must be non-empty and non-absolute",
            )
        )
        return None
    if ".." in Path(relative_path).parts:
        blocked.append(
            _blocked_reason(
                "prompt_source_ref_invalid",
                "prompt_source",
                "path_ref.relative_path",
                "prompt path relative_path must not traverse directories",
            )
        )
    if not relative_path.startswith("prompts/"):
        blocked.append(
            _blocked_reason(
                "prompt_source_ref_invalid",
                "prompt_source",
                "path_ref.relative_path",
                "external prompt references must live under prompts/",
            )
        )
    if ref.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "prompt_source_ref_invalid",
                "prompt_source",
                "path_ref.uri",
                "prompt path URI must match relative_path",
            )
        )
    if ref.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "prompt_source",
                "path_ref.payload_present_in_repo",
                "external prompt payloads must remain outside the repository",
            )
        )

    return ref


def _validate_prompt_bytes(
    *,
    prompt_bytes: bytes,
    job_prompt_hash: str,
    max_prompt_bytes: int | None,
    blocked: list[dict[str, Any]],
) -> tuple[str, int] | tuple[None, None]:
    byte_length = len(prompt_bytes)
    prompt_hash = _sha256_bytes(prompt_bytes)
    if byte_length == 0:
        blocked.append(
            _blocked_reason(
                "prompt_empty",
                "prompt_source",
                "prompt_bytes",
                "prompt materialization requires at least one byte",
            )
        )
    elif max_prompt_bytes is not None and byte_length > max_prompt_bytes:
        blocked.append(
            _blocked_reason(
                "prompt_size_exceeded",
                "prompt_source",
                "prompt_bytes",
                "prompt byte length exceeds the bounded materialization limit",
                details={"prompt_byte_length": byte_length, "max_prompt_bytes": max_prompt_bytes},
            )
        )
    if prompt_hash != job_prompt_hash:
        blocked.append(
            _blocked_reason(
                "prompt_hash_mismatch",
                "prompt_source",
                "prompt_hash",
                "prompt bytes must hash to the 15.1 job snapshot prompt_hash",
                details={"job_prompt_hash": job_prompt_hash, "source_prompt_hash": prompt_hash},
            )
        )
    return prompt_hash, byte_length


def _validate_inline_text_source(
    source: dict[str, Any],
    *,
    job_prompt_hash: str,
    max_prompt_bytes: int | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if source.get("encoding", "utf-8") != "utf-8":
        blocked.append(
            _blocked_reason(
                "prompt_encoding_invalid",
                "prompt_source",
                "encoding",
                "inline text prompt sources must use utf-8 encoding",
            )
        )
        return None
    text = source.get("text")
    if not isinstance(text, str):
        blocked.append(
            _blocked_reason(
                "prompt_source_invalid",
                "prompt_source",
                "text",
                "inline text prompt source requires a text string",
            )
        )
        return None
    prompt_hash, byte_length = _validate_prompt_bytes(
        prompt_bytes=text.encode("utf-8"),
        job_prompt_hash=job_prompt_hash,
        max_prompt_bytes=max_prompt_bytes,
        blocked=blocked,
    )
    return {
        "source_type": "inline_text",
        "encoding": "utf-8",
        "prompt_hash": prompt_hash,
        "byte_length": byte_length,
        "inline_fixture": source.get("fixture_prompt") is True,
    }


def _validate_inline_bytes_source(
    source: dict[str, Any],
    *,
    job_prompt_hash: str,
    max_prompt_bytes: int | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    value = source.get("bytes_hex")
    if (
        not isinstance(value, str)
        or len(value) % 2
        or any(char not in "0123456789abcdef" for char in value.lower())
    ):
        blocked.append(
            _blocked_reason(
                "prompt_source_invalid",
                "prompt_source",
                "bytes_hex",
                "inline byte prompt source requires even-length lowercase hex bytes",
            )
        )
        return None
    prompt_hash, byte_length = _validate_prompt_bytes(
        prompt_bytes=bytes.fromhex(value),
        job_prompt_hash=job_prompt_hash,
        max_prompt_bytes=max_prompt_bytes,
        blocked=blocked,
    )
    return {
        "source_type": "inline_bytes_hex",
        "prompt_hash": prompt_hash,
        "byte_length": byte_length,
        "inline_fixture": source.get("fixture_prompt") is True,
    }


def _validate_external_prompt_source(
    source: dict[str, Any],
    *,
    job_prompt_hash: str,
    max_prompt_bytes: int | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    path_ref = _validate_prompt_path_ref(source.get("path_ref"), blocked)
    source_hash = source.get("prompt_hash")
    byte_length = source.get("byte_length")
    if not _is_sha256(source_hash):
        blocked.append(
            _blocked_reason(
                "prompt_hash_invalid",
                "prompt_source",
                "prompt_hash",
                "external prompt source must provide a sha256 prompt_hash",
            )
        )
    elif source_hash != job_prompt_hash:
        blocked.append(
            _blocked_reason(
                "prompt_hash_mismatch",
                "prompt_source",
                "prompt_hash",
                "external prompt source hash must match the 15.1 job snapshot prompt_hash",
                details={"job_prompt_hash": job_prompt_hash, "source_prompt_hash": source_hash},
            )
        )

    if isinstance(byte_length, bool) or not isinstance(byte_length, int) or byte_length <= 0:
        blocked.append(
            _blocked_reason(
                "prompt_size_invalid",
                "prompt_source",
                "byte_length",
                "external prompt source must declare a positive byte_length",
            )
        )
    elif max_prompt_bytes is not None and byte_length > max_prompt_bytes:
        blocked.append(
            _blocked_reason(
                "prompt_size_exceeded",
                "prompt_source",
                "byte_length",
                "external prompt byte length exceeds the bounded materialization limit",
                details={"prompt_byte_length": byte_length, "max_prompt_bytes": max_prompt_bytes},
            )
        )

    if source.get("encoding", "utf-8") != "utf-8":
        blocked.append(
            _blocked_reason(
                "prompt_encoding_invalid",
                "prompt_source",
                "encoding",
                "external prompt references must declare utf-8 encoding for this contract",
            )
        )

    return {
        "source_type": "external_runtime_state_ref",
        "encoding": "utf-8",
        "prompt_hash": source_hash,
        "byte_length": byte_length,
        "path_ref": path_ref,
    }


def _validate_prompt_source(
    source: Any,
    *,
    job_prompt_hash: str,
    max_prompt_bytes: int | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(source, dict):
        blocked.append(
            _blocked_reason(
                "prompt_source_invalid",
                "prompt_source",
                "prompt_source",
                "prompt source must be an inline tiny prompt or external runtime-state reference object",
            )
        )
        return None

    source_copy = deepcopy(source)
    source_type = source_copy.get("source_type")
    if source_type == "inline_text":
        return _validate_inline_text_source(
            source_copy,
            job_prompt_hash=job_prompt_hash,
            max_prompt_bytes=max_prompt_bytes,
            blocked=blocked,
        )
    if source_type == "inline_bytes_hex":
        return _validate_inline_bytes_source(
            source_copy,
            job_prompt_hash=job_prompt_hash,
            max_prompt_bytes=max_prompt_bytes,
            blocked=blocked,
        )
    if source_type == "external_runtime_state_ref":
        return _validate_external_prompt_source(
            source_copy,
            job_prompt_hash=job_prompt_hash,
            max_prompt_bytes=max_prompt_bytes,
            blocked=blocked,
        )

    blocked.append(
        _blocked_reason(
            "prompt_source_type_invalid",
            "prompt_source",
            "source_type",
            "prompt source_type must be inline_text, inline_bytes_hex, or external_runtime_state_ref",
            details={"source_type": source_type},
        )
    )
    return None


def plan_runtime_prompt_envelope(
    job_snapshot: dict[str, Any],
    prompt_source: dict[str, Any],
    *,
    max_prompt_bytes: int = MAX_PROMPT_BYTES,
) -> dict[str, Any]:
    """Plan prompt materialization for a queued or running job without side effects."""

    snapshot_copy = deepcopy(job_snapshot)
    source_copy = deepcopy(prompt_source)

    blocked: list[dict[str, Any]] = []
    bound = _validate_max_prompt_bytes(max_prompt_bytes, blocked)
    snapshot = _validate_job_snapshot(snapshot_copy, blocked)
    source_descriptor: dict[str, Any] | None = None
    if snapshot is not None:
        source_descriptor = _validate_prompt_source(
            source_copy,
            job_prompt_hash=snapshot["prompt_hash"],
            max_prompt_bytes=bound,
            blocked=blocked,
        )

    prompt_envelope: dict[str, Any] | None = None
    prompt_envelope_hash: str | None = None
    if not blocked and snapshot is not None and source_descriptor is not None:
        router = snapshot["router_decision"]
        prompt_envelope = {
            "job_id": snapshot["job_id"],
            "job_status": snapshot["status"],
            "prompt_hash": snapshot["prompt_hash"],
            "prompt_byte_length": source_descriptor["byte_length"],
            "max_prompt_bytes": bound,
            "requested_domains": deepcopy(snapshot["requested_domains"]),
            "router_decision_id": router["decision_id"],
            "router_selected_domain": router["selected_domain"],
            "runtime_state_root": RUNTIME_ROOT,
            "prompt_source": source_descriptor,
        }
        prompt_envelope_hash = _canonical_hash(prompt_envelope)

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": snapshot.get("job_id") if snapshot else None,
        "status_on_materialize": snapshot.get("status") if snapshot and not blocked else None,
        "prompt_hash": snapshot.get("prompt_hash") if snapshot else None,
        "requested_domains": deepcopy(snapshot.get("requested_domains")) if snapshot else None,
        "router_decision_id": (
            snapshot.get("router_decision", {}).get("decision_id")
            if snapshot and isinstance(snapshot.get("router_decision"), dict)
            else None
        ),
        "prompt_source_type": source_descriptor.get("source_type") if source_descriptor else None,
        "prompt_byte_length": source_descriptor.get("byte_length") if source_descriptor else None,
        "max_prompt_bytes": bound,
        "prompt_envelope_hash": prompt_envelope_hash,
        "prompt_envelope": prompt_envelope,
        "would_materialize": not blocked,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_prompt_envelope(
    job_snapshot: dict[str, Any],
    prompt_source: dict[str, Any],
    *,
    max_prompt_bytes: int = MAX_PROMPT_BYTES,
) -> dict[str, Any]:
    """Return the prompt envelope plan or raise when materialization is blocked."""

    plan = plan_runtime_prompt_envelope(
        job_snapshot,
        prompt_source,
        max_prompt_bytes=max_prompt_bytes,
    )
    if not plan["would_materialize"]:
        raise RuntimePromptEnvelopeError(plan)
    return plan
