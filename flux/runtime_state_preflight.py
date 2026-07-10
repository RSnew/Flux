#!/usr/bin/env python3
"""Read-only bootstrap preflight for the local runtime-server state root."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
TASK_ID = "15.5 Runtime State Bootstrap Preflight Contract"

REQUIRED_STATE_PATHS = {
    "status": "status.json",
    "job_ledger": "ledger/jobs.jsonl",
    "adapters": "adapters/index.json",
    "backends": "backends/index.json",
    "artifacts": "artifacts/<job_id>/",
}

DOCUMENT_KEYS = ("status", "ledger_rows", "adapters", "backends")
STATUS_SCOPE_FALSE_FIELDS = (
    "gui",
    "os_shell",
    "daemon_supervisor",
    "app_runtime",
    "training",
    "downloads",
    "long_generation",
)


class RuntimeStatePreflightError(Exception):
    """Raised when callers require a passing bootstrap preflight."""

    def __init__(self, failures: list[dict[str, Any]]) -> None:
        super().__init__("runtime state bootstrap preflight failed")
        self.failures = failures


def _failure(
    code: str,
    document: str,
    field: str,
    message: str,
    *,
    path: str | None = None,
    retryable: bool = False,
) -> dict[str, Any]:
    return {
        "code": code,
        "document": document,
        "field": field,
        "path": path,
        "message": message,
        "retryable": retryable,
    }


def _load_json(path: Path, document: str, failures: list[dict[str, Any]]) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except FileNotFoundError:
        failures.append(
            _failure(
                "missing_state_document",
                document,
                document,
                f"required runtime state document is missing: {document}",
                path=str(path),
            )
        )
        return None
    except json.JSONDecodeError as exc:
        failures.append(
            _failure(
                "malformed_state_document",
                document,
                document,
                f"runtime state document is not valid JSON: {exc}",
                path=str(path),
            )
        )
        return None
    if not isinstance(value, dict):
        failures.append(
            _failure(
                "malformed_state_document",
                document,
                document,
                "runtime state document must contain a JSON object",
                path=str(path),
            )
        )
        return None
    return value


def _load_jsonl(path: Path, document: str, failures: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                stripped = line.strip()
                if not stripped:
                    failures.append(
                        _failure(
                            "malformed_state_document",
                            document,
                            f"{document}[{line_number}]",
                            "append-only ledger JSONL rows must not be blank",
                            path=str(path),
                        )
                    )
                    return None
                value = json.loads(stripped)
                if not isinstance(value, dict):
                    failures.append(
                        _failure(
                            "malformed_state_document",
                            document,
                            f"{document}[{line_number}]",
                            "append-only ledger JSONL rows must be objects",
                            path=str(path),
                        )
                    )
                    return None
                rows.append(value)
    except FileNotFoundError:
        failures.append(
            _failure(
                "missing_state_document",
                document,
                document,
                f"required runtime state document is missing: {document}",
                path=str(path),
            )
        )
        return None
    except json.JSONDecodeError as exc:
        failures.append(
            _failure(
                "malformed_state_document",
                document,
                document,
                f"append-only ledger is not valid JSONL: {exc}",
                path=str(path),
            )
        )
        return None
    return rows


def load_runtime_state_documents(state_root: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load runtime-server state documents without creating or repairing paths."""

    root = Path(state_root)
    failures: list[dict[str, Any]] = []
    documents: dict[str, Any] = {
        "status": _load_json(root / REQUIRED_STATE_PATHS["status"], "status", failures),
        "ledger_rows": _load_jsonl(root / REQUIRED_STATE_PATHS["job_ledger"], "ledger_rows", failures),
        "adapters": _load_json(root / REQUIRED_STATE_PATHS["adapters"], "adapters", failures),
        "backends": _load_json(root / REQUIRED_STATE_PATHS["backends"], "backends", failures),
    }
    return documents, failures


def _validate_fixed_root(value: Any, document: str, field: str, failures: list[dict[str, Any]]) -> None:
    if value != RUNTIME_ROOT:
        failures.append(
            _failure(
                "fixed_root_mismatch",
                document,
                field,
                "runtime state documents must declare the fixed external runtime root",
            )
        )


def _validate_state_paths(status: dict[str, Any], failures: list[dict[str, Any]]) -> None:
    state_files = status.get("state_files")
    if not isinstance(state_files, dict):
        failures.append(
            _failure(
                "missing_required_state_path",
                "status",
                "state_files",
                "status document must declare required runtime state paths",
            )
        )
        return
    for field, expected in REQUIRED_STATE_PATHS.items():
        actual = state_files.get(field)
        if actual is None:
            failures.append(
                _failure(
                    "missing_required_state_path",
                    "status",
                    f"state_files.{field}",
                    f"status document must declare {field} path",
                )
            )
        elif actual != expected:
            failures.append(
                _failure(
                    "state_path_mismatch",
                    "status",
                    f"state_files.{field}",
                    f"status path must be {expected}",
                )
            )


def _validate_external_ref(
    value: Any,
    *,
    document: str,
    field: str,
    failures: list[dict[str, Any]],
    expected_prefix: str | None = None,
    allow_null: bool = False,
) -> None:
    if value is None:
        if not allow_null:
            failures.append(
                _failure("missing_external_ref", document, field, "external runtime reference is required")
            )
        return
    if not isinstance(value, dict):
        failures.append(
            _failure("malformed_external_ref", document, field, "external runtime reference must be an object")
        )
        return
    if value.get("kind") != "external_runtime_state_ref":
        failures.append(
            _failure("malformed_external_ref", document, f"{field}.kind", "external reference kind mismatch")
        )
    _validate_fixed_root(value.get("root"), document, f"{field}.root", failures)
    relative_path = value.get("relative_path")
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        failures.append(
            _failure(
                "external_ref_path_invalid",
                document,
                f"{field}.relative_path",
                "external reference relative_path must be non-absolute",
            )
        )
        return
    if ".." in Path(relative_path).parts:
        failures.append(
            _failure(
                "external_ref_path_invalid",
                document,
                f"{field}.relative_path",
                "external reference relative_path must not traverse directories",
            )
        )
    if expected_prefix is not None and not relative_path.startswith(expected_prefix):
        failures.append(
            _failure(
                "external_ref_path_invalid",
                document,
                f"{field}.relative_path",
                f"external reference must stay under {expected_prefix}",
            )
        )
    if value.get("uri") != f"runtime-state://{relative_path}":
        failures.append(
            _failure("external_ref_uri_mismatch", document, f"{field}.uri", "runtime-state URI mismatch")
        )
    if value.get("payload_present_in_repo") is not False:
        failures.append(
            _failure(
                "non_external_payload_ref",
                document,
                f"{field}.payload_present_in_repo",
                "model, adapter, and artifact payload refs must remain external-only",
            )
        )


def _validate_status(status: dict[str, Any], failures: list[dict[str, Any]]) -> None:
    if status.get("schema_version") != 1 or status.get("record_type") != "runtime_server_status":
        failures.append(
            _failure("malformed_state_document", "status", "record_type", "status document marker mismatch")
        )
    _validate_fixed_root(status.get("runtime_state_root"), "status", "runtime_state_root", failures)
    if status.get("server_mode") != "single_user_local":
        failures.append(
            _failure("malformed_state_document", "status", "server_mode", "server mode must be single_user_local")
        )
    if status.get("read_only_control_surface") is not True:
        failures.append(
            _failure(
                "malformed_state_document",
                "status",
                "read_only_control_surface",
                "status must mark the control surface as read-only",
            )
        )
    _validate_state_paths(status, failures)
    scope = status.get("scope")
    if not isinstance(scope, dict):
        failures.append(_failure("malformed_state_document", "status", "scope", "status scope is required"))
        return
    for field in STATUS_SCOPE_FALSE_FIELDS:
        if scope.get(field) is not False:
            failures.append(
                _failure("scope_violation", "status", f"scope.{field}", f"scope must keep {field}=false")
            )


def _validate_adapters(adapters: dict[str, Any], failures: list[dict[str, Any]]) -> set[str]:
    if adapters.get("schema_version") != 1 or adapters.get("record_type") != "runtime_adapter_index":
        failures.append(
            _failure("malformed_state_document", "adapters", "record_type", "adapter index marker mismatch")
        )
    _validate_fixed_root(adapters.get("runtime_state_root"), "adapters", "runtime_state_root", failures)
    rows = adapters.get("adapters")
    if not isinstance(rows, list) or not rows:
        failures.append(_failure("malformed_state_document", "adapters", "adapters", "adapter index is empty"))
        return set()
    adapter_ids: set[str] = set()
    for index, adapter in enumerate(rows):
        field = f"adapters[{index}]"
        if not isinstance(adapter, dict):
            failures.append(_failure("malformed_state_document", "adapters", field, "adapter row must be object"))
            continue
        adapter_id = adapter.get("adapter_id")
        if not isinstance(adapter_id, str) or not adapter_id:
            failures.append(_failure("malformed_state_document", "adapters", f"{field}.adapter_id", "missing adapter_id"))
        elif adapter_id in adapter_ids:
            failures.append(_failure("malformed_state_document", "adapters", f"{field}.adapter_id", "duplicate adapter_id"))
        else:
            adapter_ids.add(adapter_id)
        _validate_external_ref(
            adapter.get("adapter_path_ref"),
            document="adapters",
            field=f"{field}.adapter_path_ref",
            failures=failures,
            expected_prefix="adapters/",
        )
        _validate_external_ref(
            adapter.get("cache_metadata_ref"),
            document="adapters",
            field=f"{field}.cache_metadata_ref",
            failures=failures,
            expected_prefix="adapters/",
        )
    return adapter_ids


def _validate_backends(backends: dict[str, Any], failures: list[dict[str, Any]]) -> set[str]:
    if backends.get("schema_version") != 1 or backends.get("record_type") != "runtime_backend_index":
        failures.append(
            _failure("malformed_state_document", "backends", "record_type", "backend index marker mismatch")
        )
    _validate_fixed_root(backends.get("runtime_state_root"), "backends", "runtime_state_root", failures)
    rows = backends.get("backends")
    if not isinstance(rows, list) or not rows:
        failures.append(_failure("malformed_state_document", "backends", "backends", "backend index is empty"))
        return set()
    backend_ids: set[str] = set()
    for index, backend in enumerate(rows):
        field = f"backends[{index}]"
        if not isinstance(backend, dict):
            failures.append(_failure("malformed_state_document", "backends", field, "backend row must be object"))
            continue
        backend_id = backend.get("backend_id")
        if not isinstance(backend_id, str) or not backend_id:
            failures.append(_failure("malformed_state_document", "backends", f"{field}.backend_id", "missing backend_id"))
        elif backend_id in backend_ids:
            failures.append(_failure("malformed_state_document", "backends", f"{field}.backend_id", "duplicate backend_id"))
        else:
            backend_ids.add(backend_id)
        if not isinstance(backend.get("available"), bool):
            failures.append(_failure("malformed_state_document", "backends", f"{field}.available", "available must be boolean"))
        if not isinstance(backend.get("capabilities"), dict):
            failures.append(
                _failure("malformed_state_document", "backends", f"{field}.capabilities", "capabilities must be object")
            )
    return backend_ids


def _validate_ledger(
    rows: list[dict[str, Any]],
    adapter_ids: set[str],
    backend_ids: set[str],
    failures: list[dict[str, Any]],
) -> None:
    if not rows:
        failures.append(_failure("malformed_state_document", "ledger_rows", "ledger_rows", "ledger must not be empty"))
        return
    per_job_seq: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        field = f"ledger_rows[{index}]"
        if row.get("schema_version") != 1 or row.get("record_type") != "runtime_job_snapshot":
            failures.append(_failure("malformed_state_document", "ledger_rows", f"{field}.record_type", "ledger row marker mismatch"))
        job_id = row.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            failures.append(_failure("malformed_state_document", "ledger_rows", f"{field}.job_id", "missing job_id"))
            job_id = "<missing>"
        ledger_seq = row.get("ledger_seq")
        if not isinstance(ledger_seq, int) or ledger_seq < 1:
            failures.append(_failure("malformed_state_document", "ledger_rows", f"{field}.ledger_seq", "invalid ledger_seq"))
        else:
            per_job_seq.setdefault(job_id, []).append(ledger_seq)
        prompt_hash = row.get("prompt_hash")
        if not isinstance(prompt_hash, str) or not prompt_hash.startswith("sha256:"):
            failures.append(_failure("malformed_state_document", "ledger_rows", f"{field}.prompt_hash", "prompt_hash must be sha256"))
        _validate_external_ref(
            row.get("base_model_path_ref"),
            document="ledger_rows",
            field=f"{field}.base_model_path_ref",
            failures=failures,
            expected_prefix="models/base/",
        )
        row_adapter_ids = row.get("adapter_ids")
        if not isinstance(row_adapter_ids, list) or not row_adapter_ids:
            failures.append(_failure("malformed_state_document", "ledger_rows", f"{field}.adapter_ids", "adapter_ids must be non-empty"))
        else:
            for adapter_id in row_adapter_ids:
                if adapter_id not in adapter_ids:
                    failures.append(
                        _failure("adapter_not_indexed", "ledger_rows", f"{field}.adapter_ids", "ledger adapter id is not in adapter index")
                    )
        if row.get("backend") not in backend_ids:
            failures.append(_failure("backend_not_indexed", "ledger_rows", f"{field}.backend", "ledger backend is not in backend index"))
        artifact_paths = row.get("artifact_paths")
        if not isinstance(artifact_paths, dict):
            failures.append(_failure("malformed_state_document", "ledger_rows", f"{field}.artifact_paths", "artifact_paths must be object"))
        else:
            for artifact_field in ("generated_text", "log", "metrics"):
                artifact = artifact_paths.get(artifact_field)
                _validate_external_ref(
                    artifact,
                    document="ledger_rows",
                    field=f"{field}.artifact_paths.{artifact_field}",
                    failures=failures,
                    expected_prefix="artifacts/",
                    allow_null=True,
                )
                if artifact is not None:
                    relative_path = artifact.get("relative_path") if isinstance(artifact, dict) else None
                    expected_prefix = f"artifacts/{job_id}/"
                    if isinstance(relative_path, str) and not relative_path.startswith(expected_prefix):
                        failures.append(
                            _failure(
                                "artifact_ref_mismatch",
                                "ledger_rows",
                                f"{field}.artifact_paths.{artifact_field}.relative_path",
                                "artifact refs must stay under artifacts/<job_id>/",
                            )
                        )
    for job_id, seqs in per_job_seq.items():
        if seqs != sorted(seqs) or len(seqs) != len(set(seqs)):
            failures.append(
                _failure("ledger_not_append_only", "ledger_rows", job_id, "ledger_seq must increase per job")
            )


def preflight_runtime_state_documents(
    documents: dict[str, Any],
    *,
    checked_state_root_path: str | None = None,
    initial_failures: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate already-loaded runtime state documents and return structured failures."""

    failures = list(initial_failures or [])
    for key in DOCUMENT_KEYS:
        if documents.get(key) is None and not any(failure["document"] == key for failure in failures):
            failures.append(
                _failure(
                    "missing_state_document",
                    key,
                    key,
                    "required runtime state document was not provided",
                )
            )

    status = documents.get("status")
    ledger_rows = documents.get("ledger_rows")
    adapters = documents.get("adapters")
    backends = documents.get("backends")

    adapter_ids: set[str] = set()
    backend_ids: set[str] = set()
    if isinstance(status, dict):
        _validate_status(status, failures)
    if isinstance(adapters, dict):
        adapter_ids = _validate_adapters(adapters, failures)
    if isinstance(backends, dict):
        backend_ids = _validate_backends(backends, failures)
    if isinstance(ledger_rows, list):
        _validate_ledger(ledger_rows, adapter_ids, backend_ids, failures)

    return {
        "schema_version": 1,
        "record_type": "runtime_state_bootstrap_preflight",
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "checked_state_root_path": checked_state_root_path,
        "read_only": True,
        "required_state_paths": dict(REQUIRED_STATE_PATHS),
        "ready_for_job_admission": not failures,
        "failures": failures,
    }


def preflight_runtime_state_root(state_root: str | Path) -> dict[str, Any]:
    """Read and validate a runtime-server state root without mutating it."""

    documents, failures = load_runtime_state_documents(state_root)
    return preflight_runtime_state_documents(
        documents,
        checked_state_root_path=str(Path(state_root)),
        initial_failures=failures,
    )


def require_runtime_state_preflight(state_root: str | Path) -> dict[str, Any]:
    result = preflight_runtime_state_root(state_root)
    if not result["ready_for_job_admission"]:
        raise RuntimeStatePreflightError(result["failures"])
    return result
