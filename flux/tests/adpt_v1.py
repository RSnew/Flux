#!/usr/bin/env python3
"""Strict ADPT v1 parser used by adapter runtime smoke tests."""

from __future__ import annotations

import hashlib
import json
import math
import mmap
import os
import re
import select
import shlex
import shutil
import subprocess
import struct
import tempfile
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import unquote, urlparse


MAGIC = b"ADPTv1\x00\x00"
VERSION = 1
HEADER_LEN = 128
CHECKSUM_OFFSET = 0x50
CHECKSUM_LEN = 32
RESERVED_LEN = 16
MIB = 1024 * 1024
LLAMACPP_CLI_BACKEND = "llama.cpp-cli"
LLAMACPP_C_API_BACKEND = "llama.cpp-c-api"
FLUX_MLX_DIRECT_BACKEND = "flux-mlx-direct"
LLAMACPP_CLI_DEFAULT_THREADS = 4
LLAMACPP_CLI_DEFAULT_CTX_SIZE = 128
LLAMACPP_CLI_DEFAULT_TIMEOUT_S = 20.0
LLAMACPP_CLI_MAX_CAPTURE_BYTES = 2 * 1024 * 1024
LLAMACPP_C_API_GENERATE_FALLBACK_REASON = (
    "native llama.cpp C API token generation is not enabled in Phase 10.5; "
    "the in-process backend is exposed for open/attach/detach and delegates "
    "generation to llama.cpp-cli for deterministic comparison"
)
LLAMACPP_C_API_GENERATE_FAILURE_ENV = "FLUX_LLAMA_CPP_C_API_GENERATE_FAILURE_CASE"
APPROVED_MODEL_FIXTURE_ROOTS = (
    Path("/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures"),
    Path("/Volumes/Mac/2T训练ai计划/model-fixtures"),
)
APPROVED_ADAPTER_RUNTIME_ROOTS = (
    Path("/Volumes/Mac/2T训练ai计划/adapter-runtime"),
    Path("/Volumes/RSnew_HardDisk/2T训练ai计划/adapter-runtime"),
)
FLUX_MLX_DIRECT_DEFAULT_PYTHON = (
    Path("/Volumes/Mac/2T训练ai计划/adapter-runtime") / ".venv-mlx" / "bin" / "python"
)
FLUX_MLX_DIRECT_DEFAULT_RUN_ROOT = (
    Path("/Volumes/Mac/2T训练ai计划/adapter-runtime")
    / "generation"
    / "flux_mlx_direct_backend_14_6"
)
FLUX_MLX_DIRECT_DEFAULT_MAX_TOKENS = 8
FLUX_MLX_DIRECT_DEFAULT_TEMP = "0"
FLUX_MLX_DIRECT_DEFAULT_SEED = 1
FLUX_MLX_DIRECT_DEFAULT_MAX_KV_SIZE = 128
FLUX_MLX_DIRECT_MAX_CAPTURE_BYTES = 2 * 1024 * 1024
FLUX_MLX_DIRECT_OFFLINE_ENV = {
    "HF_HUB_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "TOKENIZERS_PARALLELISM": "false",
    "HF_HUB_DISABLE_XET": "1",
}

DTYPE_CODES = {
    1: "f16",
    2: "bf16",
    3: "f32",
    4: "q4_0",
    5: "q5_0",
    6: "q8_0",
}

HEADER_STRUCT = struct.Struct("<8sHHIHHHHIIQQQQQQ32s16s")
REQUIRED_METADATA_FIELDS = {
    "name",
    "adapter_id",
    "domain",
    "base",
    "status",
    "version",
    "valid_from",
    "rank",
    "dtype",
    "confidence",
    "supersedes",
    "source_dataset",
    "eval_score",
    "created_at",
}

BENCHMARK_V1_FIELDS = (
    "adapter",
    "domain",
    "status",
    "size_mib",
    "load_ms",
    "mmap_ms",
    "prefetch_bytes",
    "prefetch_ms",
    "attach_ms",
    "first_token_ms",
    "generate_ms",
    "detach_ms",
    "kv_cache_bytes",
    "kv_reuse_hit",
    "kv_reuse_tokens",
    "cache_hit",
    "cache_items",
    "mapped_mib",
    "rss_mib",
    "backend",
    "base_model_id",
    "prompt_hash",
    "ok",
)

ROUTER_BENCHMARK_V1_FIELDS = (
    "case",
    "prompt_hash",
    "selected_adapter_ids",
    "selected_domains",
    "cache_hits",
    "telemetry",
    "adapter_benchmarks",
)

CACHE_PRESSURE_BENCHMARK_V1_FIELDS = (
    "backend",
    "prompt_hash",
    "max_items",
    "max_memory_bytes",
    "events",
    "final",
)

CACHE_PRESSURE_EVENT_V1_FIELDS = (
    "sequence",
    "adapter",
    "cache_hit",
    "cache_items",
    "mapped_bytes",
    "mapped_mib",
    "rss_mib",
    "hits",
    "misses",
    "evictions",
    "evicted_adapters",
    "benchmark",
)

CACHE_PRESSURE_FINAL_V1_FIELDS = (
    "cache_items",
    "mapped_bytes",
    "mapped_mib",
    "rss_mib",
    "hits",
    "misses",
    "evictions",
    "active_adapters",
    "within_max_items",
    "within_max_memory",
)

ADAPTER_SCHEDULER_REPORT_V1_FIELDS = (
    "schema_version",
    "workload",
    "baseline",
    "adapter_aware",
    "improvement",
)

ADAPTER_SCHEDULER_WORKLOAD_V1_FIELDS = (
    "request_count",
    "adapter_sets",
    "initial_cached_adapter_sets",
    "cache_capacity",
    "cold_load_ms_by_adapter",
    "batch_window_ms",
    "max_deferral_ms",
)

ADAPTER_SCHEDULER_POLICY_REPORT_V1_FIELDS = (
    "policy",
    "metrics",
    "timeline",
)

ADAPTER_SCHEDULER_METRICS_V1_FIELDS = (
    "policy",
    "request_count",
    "batches",
    "cache_hits",
    "cache_misses",
    "cold_load_events",
    "total_cold_load_ms",
    "makespan_ms",
    "avg_wait_ms",
    "p50_wait_ms",
    "p95_wait_ms",
    "p99_wait_ms",
    "max_wait_ms",
)

ADAPTER_SCHEDULER_TIMELINE_V1_FIELDS = (
    "request_id",
    "adapter_set",
    "arrival_ms",
    "batch_id",
    "batch_position",
    "dispatch_ms",
    "load_ms",
    "first_token_ms",
    "finish_ms",
    "wait_ms",
    "service_ms",
    "cache_hit",
    "policy",
)

ADAPTER_SCHEDULER_IMPROVEMENT_V1_FIELDS = (
    "avg_wait_ms_delta",
    "p95_wait_ms_delta",
    "p99_wait_ms_delta",
    "max_wait_ms_delta",
    "makespan_ms_delta",
    "lower_p95",
    "lower_p99",
)

SSD_LAYOUT_REPORT_V1_FIELDS = (
    "schema_version",
    "adapter",
    "domain",
    "status",
    "base_model_id",
    "tensor_count",
    "tensor_data_len",
    "max_gap_bytes",
    "current",
    "proposed",
    "improvement",
    "repack_plan",
)

SSD_LAYOUT_METRICS_V1_FIELDS = (
    "storage_order",
    "access_order",
    "random_reads",
    "seek_bytes",
    "estimated_cold_load_ms",
    "tensor_data_len",
)

SSD_LAYOUT_IMPROVEMENT_V1_FIELDS = (
    "needs_repack",
    "random_reads_delta",
    "seek_bytes_delta",
    "estimated_cold_load_ms_delta",
)

SSD_REPACK_STEP_V1_FIELDS = (
    "name",
    "role",
    "layer",
    "old_data_offset",
    "new_data_offset",
    "byte_len",
    "access_rank",
    "storage_rank",
)

ADPT_PREFETCH_RANGE_FIELDS = (
    "label",
    "section",
    "offset",
    "length",
)

ROUTING_TELEMETRY_V1_FIELDS = (
    "event_type",
    "schema_version",
    "request_id",
    "created_at",
    "router",
    "backend",
    "base_model_id",
    "prompt_hash",
    "top_k",
    "domain_candidates",
    "selected_adapters",
    "cache",
    "latency_ms",
    "user_outcome",
    "eval",
)

RUNTIME_ERROR_RESPONSE_FIELDS = (
    "ok",
    "operation",
    "backend",
    "error",
)

RUNTIME_ERROR_OBJECT_FIELDS = (
    "code",
    "message",
    "retryable",
    "details",
)

RUNTIME_SUCCESS_RESPONSE_FIELDS = (
    "ok",
    "operation",
    "backend",
    "base_model_id",
    "attached_adapters",
)

RUNTIME_GENERATE_RESPONSE_FIELDS = (
    "ok",
    "operation",
    "backend",
    "base_model_id",
    "prompt_hash",
    "max_tokens",
    "attached_adapters",
    "text",
)

RUNTIME_GENERATE_RESPONSE_OPTIONAL_FIELDS = (
    "llama_cpp_cli",
    "llama_cpp_c_api",
    "mlx_lm",
)

ADAPTER_RUNTIME_BRIDGE_FIELDS = (
    "kind",
    "backend",
    "uri",
    "sha256",
    "payload",
)

ADAPTER_RUNTIME_BRIDGE_OPTIONAL_FIELDS = (
    "bytes",
    "base_model",
)

ADAPTER_RUNTIME_BRIDGE_ALL_FIELDS = (
    *ADAPTER_RUNTIME_BRIDGE_FIELDS,
    *ADAPTER_RUNTIME_BRIDGE_OPTIONAL_FIELDS,
)

RUNTIME_BRIDGE_BASE_MODEL_FIELDS = (
    "model_id",
    "uri",
    "sha256",
    "bytes",
    "payload",
)

LORA_ATTACH_PROTOTYPE_V1_FIELDS = (
    "schema_version",
    "backend",
    "backend_marker",
    "base_model_id",
    "adapter_id",
    "runtime_bridge",
    "lifecycle",
    "benchmark",
)

MAX_ATTACHED_ADAPTERS = 2
DEFAULT_LAYOUT_MAX_GAP_BYTES = 4096
DEFAULT_SSD_RANDOM_READ_PENALTY_MS = 0.08
DEFAULT_SSD_SEQUENTIAL_MIB_PER_SEC = 1200.0


class ADPTParseError(Exception):
    """Raised when an ADPT package violates the v1 format."""


class RuntimeAPIError(Exception):
    """Structured runtime contract error for backend and lifecycle stubs."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        operation: str,
        backend: str,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.operation = operation
        self.backend = backend
        self.retryable = retryable
        self.details = details or {}

    def to_json(self) -> dict[str, Any]:
        return runtime_error_response(
            operation=self.operation,
            backend=self.backend,
            code=self.code,
            message=self.message,
            retryable=self.retryable,
            details=self.details,
        )


def bytes_to_mib(value: int) -> float:
    return round(value / MIB, 6)


def current_rss_bytes() -> int:
    """Return current process RSS in bytes, or 0 when the platform hides it."""

    statm = Path("/proc/self/statm")
    if statm.exists():
        try:
            parts = statm.read_text(encoding="utf-8").split()
            if len(parts) >= 2:
                return int(parts[1]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, ValueError):
            pass

    try:
        output = subprocess.check_output(
            ["ps", "-o", "rss=", "-p", str(os.getpid())],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return int(output.strip()) * 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def llamacpp_c_api_backend_available() -> bool:
    """Return whether local llama.cpp/ggml C API libraries are discoverable."""

    if shutil.which("pkg-config") is None:
        return False
    try:
        subprocess.run(
            ["pkg-config", "--exists", "llama", "ggml"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def parse_adpt_valid_from(value: str) -> date:
    """Parse ADPT valid_from as an inclusive ISO date.

    YYYY-MM values become the first day of that month. This keeps month-scoped
    adapter releases deterministic without requiring wall-clock parsing.
    """

    if not isinstance(value, str):
        raise ADPTParseError(f"invalid valid_from date: {value!r}")
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        value = f"{value}-01"
    elif not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ADPTParseError(f"invalid valid_from date: {value}")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ADPTParseError(f"invalid valid_from date: {value}") from exc


def _coerce_as_of_date(as_of: str | date | datetime | None) -> date:
    if as_of is None:
        return date.today()
    if isinstance(as_of, datetime):
        return as_of.date()
    if isinstance(as_of, date):
        return as_of
    return parse_adpt_valid_from(as_of)


def adpt_version_key(version: str) -> tuple[tuple[tuple[int, int | str], ...], str]:
    """Return a sortable key where v10 sorts after v2."""

    if not isinstance(version, str) or not version:
        raise ADPTParseError(f"invalid adapter version: {version!r}")
    body = version[1:] if version.startswith("v") else version
    pieces: list[tuple[int, int | str]] = []
    for piece in re.findall(r"[0-9]+|[A-Za-z]+|[^A-Za-z0-9]+", body):
        if piece.isdigit():
            pieces.append((1, int(piece)))
        else:
            pieces.append((0, piece))
    return tuple(pieces), version


def prompt_sha256(prompt: str) -> str:
    if not isinstance(prompt, str):
        raise TypeError("prompt must be a string")
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _non_negative_ms(name: str, value: float | int) -> float:
    try:
        milliseconds = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number of milliseconds") from exc
    if milliseconds < 0:
        raise ValueError(f"{name} must be non-negative")
    return round(milliseconds, 6)


def _page_size() -> int:
    try:
        value = os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        return 4096
    return value if value > 0 else 4096


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        if start >= end:
            continue
        if not merged or start > merged[-1][1]:
            merged.append((start, end))
            continue
        previous_start, previous_end = merged[-1]
        merged[-1] = (previous_start, max(previous_end, end))
    return merged


@dataclass(frozen=True)
class ADPTHeader:
    magic: bytes
    version: int
    header_len: int
    flags: int
    adapter_id_len: int
    domain_len: int
    base_model_id_len: int
    dtype_code: int
    rank: int
    tensor_count: int
    metadata_len: int
    tensor_index_len: int
    tensor_data_len: int
    metadata_offset: int
    tensor_index_offset: int
    tensor_data_offset: int
    checksum: bytes
    reserved: bytes

    @property
    def dtype(self) -> str:
        try:
            return DTYPE_CODES[self.dtype_code]
        except KeyError as exc:
            raise ADPTParseError(f"unsupported dtype code: {self.dtype_code}") from exc


@dataclass(frozen=True)
class TensorRecord:
    name: str
    dtype: str
    shape: tuple[int, ...]
    data_offset: int
    byte_len: int
    role: str | None


@dataclass(frozen=True)
class PrefetchRange:
    label: str
    section: str
    offset: int
    length: int
    file_offset: int

    def to_json(self) -> dict[str, Any]:
        return {
            "file_offset": self.file_offset,
            "label": self.label,
            "length": self.length,
            "offset": self.offset,
            "section": self.section,
        }


@dataclass(frozen=True)
class PrefetchResult:
    bytes: int
    elapsed_ms: float
    range_count: int
    method: str

    @classmethod
    def empty(cls) -> "PrefetchResult":
        return cls(bytes=0, elapsed_ms=0.0, range_count=0, method="none")


@dataclass(frozen=True)
class ADPTPackage:
    path: Path
    file_size: int
    header: ADPTHeader
    metadata: dict[str, Any]
    tensor_index: tuple[TensorRecord, ...]
    prefetch_ranges: tuple[PrefetchRange, ...]
    checksum_ok: bool


@dataclass(frozen=True)
class AdapterRegistryEntry:
    path: Path
    adapter_id: str
    domain: str
    status: str
    base_model_id: str
    version: str
    valid_from: str
    rank: int
    dtype: str
    metadata: dict[str, Any]
    package: ADPTPackage


@dataclass(frozen=True)
class RouterDomainCandidate:
    domain: str
    score: float
    matched_keywords: tuple[str, ...]
    rationale: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "matched_keywords": list(self.matched_keywords),
            "rationale": list(self.rationale),
            "score": self.score,
        }


@dataclass(frozen=True)
class RouterAdapterCandidate:
    adapter_id: str
    domain: str
    status: str
    base_model_id: str
    version: str
    score: float
    rationale: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "base_model_id": self.base_model_id,
            "domain": self.domain,
            "rationale": list(self.rationale),
            "score": self.score,
            "status": self.status,
            "version": self.version,
        }


@dataclass(frozen=True)
class SchedulerRequest:
    request_id: str
    arrival_ms: float
    adapter_ids: tuple[str, ...]
    service_ms: float

    def adapter_set(self) -> tuple[str, ...]:
        return _normalize_adapter_set(self.adapter_ids)

    def to_json(self) -> dict[str, Any]:
        return {
            "adapter_ids": list(self.adapter_set()),
            "arrival_ms": self.arrival_ms,
            "request_id": self.request_id,
            "service_ms": self.service_ms,
        }


@dataclass(frozen=True)
class SchedulerTimelineEntry:
    request_id: str
    adapter_set: tuple[str, ...]
    arrival_ms: float
    batch_id: int
    batch_position: int
    dispatch_ms: float
    load_ms: float
    first_token_ms: float
    finish_ms: float
    wait_ms: float
    service_ms: float
    cache_hit: bool
    policy: str

    def to_json(self) -> dict[str, Any]:
        return {
            "adapter_set": list(self.adapter_set),
            "arrival_ms": self.arrival_ms,
            "batch_id": self.batch_id,
            "batch_position": self.batch_position,
            "cache_hit": self.cache_hit,
            "dispatch_ms": self.dispatch_ms,
            "finish_ms": self.finish_ms,
            "first_token_ms": self.first_token_ms,
            "load_ms": self.load_ms,
            "policy": self.policy,
            "request_id": self.request_id,
            "service_ms": self.service_ms,
            "wait_ms": self.wait_ms,
        }


@dataclass(frozen=True)
class TaskEmbedding:
    backend: str
    dimensions: int
    vector: tuple[float, ...]
    source_terms: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "dimensions": self.dimensions,
            "source_terms": list(self.source_terms),
        }


class TaskEmbeddingBackend:
    """Interface for task embedding retrieval without a local model download."""

    name = "task-embedding-backend"

    def embed(self, text: str) -> TaskEmbedding:
        raise NotImplementedError("task embedding backend must implement embed(text)")


ROUTER_V0_KEYWORD_RULES: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = (
    (
        "security",
        (
            ("password", 1.0),
            ("hashing", 0.9),
            ("cve", 1.0),
            ("vulnerability", 1.0),
            ("exploit", 0.9),
            ("audit", 0.8),
            ("auth", 0.8),
            ("authentication", 0.9),
            ("secret", 0.8),
            ("permission", 0.7),
            ("threat", 0.7),
        ),
    ),
    (
        "code",
        (
            ("code", 1.0),
            ("python", 1.0),
            ("javascript", 1.0),
            ("json", 0.7),
            ("function", 0.7),
            ("api", 0.7),
            ("debug", 0.7),
            ("exception", 0.6),
            ("test", 0.6),
            ("refactor", 0.6),
        ),
    ),
    (
        "flux",
        (
            ("flux", 1.2),
            ("fluxos", 1.2),
            ("native app", 0.9),
            ("runtime bridge", 0.9),
            ("apc", 0.8),
            ("mir", 0.8),
            ("aot", 0.8),
            ("compiler", 0.7),
        ),
    ),
    (
        "training",
        (
            ("training", 1.0),
            ("train", 0.7),
            ("fine tuning", 1.1),
            ("fine-tuning", 1.1),
            ("dataset", 0.8),
            ("eval", 0.8),
            ("evaluation", 0.8),
            ("promote", 0.7),
            ("promotion", 0.7),
            ("checkpoint", 0.7),
            ("lora", 0.6),
        ),
    ),
)

ROUTER_V0_STATUS_BOOSTS = {
    "stable": 0.30,
    "candidate": 0.15,
    "archive": 0.00,
}

DEFAULT_TASK_EMBEDDING_PROFILES: tuple[tuple[str, tuple[str, ...]], ...] = tuple(
    (domain, tuple(keyword for keyword, _weight in keyword_weights))
    for domain, keyword_weights in ROUTER_V0_KEYWORD_RULES
)

DEFAULT_TASK_EMBEDDING_VOCABULARY: tuple[str, ...] = tuple(
    dict.fromkeys(
        keyword
        for _domain, keywords in DEFAULT_TASK_EMBEDDING_PROFILES
        for keyword in keywords
    )
)


class FakeTaskEmbeddingBackend(TaskEmbeddingBackend):
    """Deterministic sparse task embedding stub for router tests."""

    name = "fake-task-embedding-v1"

    def __init__(self, vocabulary: tuple[str, ...] = DEFAULT_TASK_EMBEDDING_VOCABULARY):
        if not vocabulary:
            raise ValueError("embedding vocabulary must be non-empty")
        deduped = tuple(dict.fromkeys(vocabulary))
        if any(not isinstance(term, str) or not term.strip() for term in deduped):
            raise ValueError("embedding vocabulary terms must be non-empty strings")
        self.vocabulary = deduped

    def embed(self, text: str) -> TaskEmbedding:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be a non-empty string")

        vector: list[float] = []
        source_terms: list[str] = []
        for term in self.vocabulary:
            if _prompt_has_keyword(text, term):
                vector.append(1.0)
                source_terms.append(term)
            else:
                vector.append(0.0)
        return TaskEmbedding(
            backend=self.name,
            dimensions=len(vector),
            vector=tuple(vector),
            source_terms=tuple(source_terms),
        )


def estimate_adapter_resident_bytes(
    header: ADPTHeader,
    file_size: int,
    *,
    page_size: int | None = None,
) -> int:
    """Estimate resident bytes needed for header, metadata, and tensor index pages."""

    if file_size <= 0:
        return 0
    page = page_size or _page_size()
    spans = (
        (0, HEADER_LEN),
        (header.metadata_offset, header.metadata_len),
        (header.tensor_index_offset, header.tensor_index_len),
    )
    page_intervals: list[tuple[int, int]] = []
    for start, length in spans:
        if length <= 0 or start >= file_size:
            continue
        end = min(file_size, start + length)
        page_start = start // page * page
        page_end = min(file_size, align(end, page))
        page_intervals.append((page_start, page_end))
    return sum(end - start for start, end in _merge_intervals(page_intervals))


@dataclass
class MMapAdapter:
    """mmap-backed ADPT package with an explicit close lifecycle."""

    path: Path
    file_size: int
    mapped_size: int
    metadata: dict[str, Any]
    opened_at: float
    package: ADPTPackage
    _file: BinaryIO | None
    _mmap: mmap.mmap | None

    @classmethod
    def open(cls, path: str | Path) -> "MMapAdapter":
        adapter_path = Path(path)
        if not adapter_path.exists():
            raise ADPTParseError(f"adapter file not found: {adapter_path}")
        if not adapter_path.is_file():
            raise ADPTParseError(f"adapter path is not a file: {adapter_path}")
        if not os.access(adapter_path, os.R_OK):
            raise ADPTParseError(f"adapter file permission denied: {adapter_path}")

        try:
            handle = adapter_path.open("rb")
        except PermissionError as exc:
            raise ADPTParseError(f"adapter file permission denied: {adapter_path}") from exc
        except OSError as exc:
            raise ADPTParseError(f"adapter file open failed: {adapter_path}: {exc.strerror}") from exc

        try:
            file_size = adapter_path.stat().st_size
            if file_size == 0:
                raise ADPTParseError(f"cannot mmap zero-byte adapter: {adapter_path}")

            mapping = mmap.mmap(handle.fileno(), length=0, access=mmap.ACCESS_READ)
            try:
                package = parse_adpt_buffer(mapping, adapter_path)
            except Exception:
                mapping.close()
                raise

            return cls(
                path=adapter_path,
                file_size=file_size,
                mapped_size=len(mapping),
                metadata=dict(package.metadata),
                opened_at=time.time(),
                package=package,
                _file=handle,
                _mmap=mapping,
            )
        except Exception:
            handle.close()
            raise

    @property
    def is_open(self) -> bool:
        return self._file is not None and self._mmap is not None and not self._file.closed

    @property
    def file_descriptor(self) -> int | None:
        if self._file is None or self._file.closed:
            return None
        return self._file.fileno()

    @property
    def mapping(self) -> mmap.mmap:
        if self._mmap is None:
            raise RuntimeError("adapter mmap is closed")
        return self._mmap

    @property
    def logical_adapter_bytes(self) -> int:
        return self.package.header.tensor_data_len

    @property
    def estimated_resident_bytes(self) -> int:
        return estimate_adapter_resident_bytes(self.package.header, self.file_size)

    @property
    def prefetch_ranges(self) -> tuple[PrefetchRange, ...]:
        return self.package.prefetch_ranges

    def prefetch(self) -> PrefetchResult:
        if not self.is_open:
            raise RuntimeError(f"adapter mmap is closed: {self.path}")
        if not self.prefetch_ranges:
            return PrefetchResult.empty()

        started = time.perf_counter()
        bytes_requested = sum(item.length for item in self.prefetch_ranges)
        method = self._prefetch_with_madvise()
        return PrefetchResult(
            bytes=bytes_requested,
            elapsed_ms=_non_negative_ms(
                "prefetch_ms",
                (time.perf_counter() - started) * 1000.0,
            ),
            range_count=len(self.prefetch_ranges),
            method=method,
        )

    def _prefetch_with_madvise(self) -> str:
        advice = getattr(mmap, "MADV_WILLNEED", None)
        madvise = getattr(self.mapping, "madvise", None)
        if advice is None or madvise is None:
            return "unavailable"

        page = _page_size()
        used = False
        failed = False
        for item in self.prefetch_ranges:
            start = item.file_offset // page * page
            end = min(self.mapped_size, align(item.file_offset + item.length, page))
            if end <= start:
                continue
            try:
                madvise(advice, start, end - start)
                used = True
            except (OSError, TypeError, ValueError):
                failed = True
        if used and not failed:
            return "madvise"
        if used:
            return "madvise_partial"
        return "madvise_failed" if failed else "none"

    def close(self) -> None:
        if self._mmap is not None:
            self._mmap.close()
            self._mmap = None
        if self._file is not None:
            self._file.close()
            self._file = None

    def __enter__(self) -> "MMapAdapter":
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()


@dataclass(frozen=True)
class AdapterCacheStats:
    max_items: int
    max_memory_bytes: int
    cache_items: int
    mapped_bytes: int
    logical_adapter_bytes: int
    estimated_resident_bytes: int
    rss_bytes: int
    hits: int
    misses: int
    evictions: int

    @property
    def mapped_mib(self) -> float:
        return bytes_to_mib(self.mapped_bytes)

    @property
    def logical_adapter_mib(self) -> float:
        return bytes_to_mib(self.logical_adapter_bytes)

    @property
    def estimated_resident_mib(self) -> float:
        return bytes_to_mib(self.estimated_resident_bytes)

    @property
    def rss_mib(self) -> float:
        return bytes_to_mib(self.rss_bytes)

    def to_benchmark_fields(self, *, cache_hit: bool) -> dict[str, Any]:
        return {
            "cache_hit": cache_hit,
            "cache_items": self.cache_items,
            "estimated_resident_bytes": self.estimated_resident_bytes,
            "estimated_resident_mib": self.estimated_resident_mib,
            "logical_adapter_bytes": self.logical_adapter_bytes,
            "logical_adapter_mib": self.logical_adapter_mib,
            "mapped_bytes": self.mapped_bytes,
            "mapped_mib": self.mapped_mib,
            "rss_bytes": self.rss_bytes,
            "rss_mib": self.rss_mib,
        }


@dataclass(frozen=True)
class AdapterCacheLookup:
    adapter: MMapAdapter
    cache_hit: bool
    stats: AdapterCacheStats
    prefetch_result: PrefetchResult = PrefetchResult.empty()

    def to_benchmark_fields(self) -> dict[str, Any]:
        fields = self.stats.to_benchmark_fields(cache_hit=self.cache_hit)
        fields.update(
            {
                "adapter_id": self.adapter.metadata["adapter_id"],
                "domain": self.adapter.metadata["domain"],
                "prefetch_bytes": self.prefetch_result.bytes,
                "prefetch_ms": self.prefetch_result.elapsed_ms,
                "status": self.adapter.metadata["status"],
                "size_mib": bytes_to_mib(self.adapter.file_size),
            }
        )
        return fields


class AdapterCache:
    """Small LRU cache for mmap-backed ADPT packages."""

    def __init__(self, *, max_items: int, max_memory_bytes: int):
        if max_items <= 0:
            raise ValueError(f"max_items must be positive, got {max_items}")
        if max_memory_bytes <= 0:
            raise ValueError(f"max_memory_bytes must be positive, got {max_memory_bytes}")
        self.max_items = max_items
        self.max_memory_bytes = max_memory_bytes
        self._items: OrderedDict[Path, MMapAdapter] = OrderedDict()
        self._mapped_bytes = 0
        self._logical_adapter_bytes = 0
        self._estimated_resident_bytes = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    @staticmethod
    def _key(path: str | Path) -> Path:
        return Path(path).expanduser().resolve(strict=False)

    @property
    def mapped_bytes(self) -> int:
        return self._mapped_bytes

    @property
    def logical_adapter_bytes(self) -> int:
        return self._logical_adapter_bytes

    @property
    def estimated_resident_bytes(self) -> int:
        return self._estimated_resident_bytes

    @property
    def cache_items(self) -> int:
        return len(self._items)

    def adapter_ids(self) -> tuple[str, ...]:
        return tuple(adapter.metadata["adapter_id"] for adapter in self._items.values())

    def get(self, path: str | Path) -> MMapAdapter:
        adapter, _cache_hit, _prefetch_result = self._get(path)
        return adapter

    def get_with_accounting(self, path: str | Path) -> AdapterCacheLookup:
        adapter, cache_hit, prefetch_result = self._get(path)
        return AdapterCacheLookup(
            adapter=adapter,
            cache_hit=cache_hit,
            stats=self.stats(),
            prefetch_result=prefetch_result,
        )

    def _get(self, path: str | Path) -> tuple[MMapAdapter, bool, PrefetchResult]:
        key = self._key(path)
        cached = self._items.get(key)
        if cached is not None:
            if cached.is_open:
                self.hits += 1
                self._items.move_to_end(key)
                return cached, True, PrefetchResult.empty()
            self._remove(key, count_eviction=False)

        self.misses += 1
        adapter = MMapAdapter.open(key)
        if adapter.mapped_size > self.max_memory_bytes:
            mapped_size = adapter.mapped_size
            adapter.close()
            raise ADPTParseError(
                "adapter exceeds cache max_memory_bytes: "
                f"mapped_size={mapped_size} max_memory_bytes={self.max_memory_bytes}"
            )
        prefetch_result = adapter.prefetch()

        self._items[key] = adapter
        self._mapped_bytes += adapter.mapped_size
        self._logical_adapter_bytes += adapter.logical_adapter_bytes
        self._estimated_resident_bytes += adapter.estimated_resident_bytes
        self._evict_until_within_budget()
        return adapter, False, prefetch_result

    def close(self) -> None:
        while self._items:
            key = next(iter(self._items))
            self._remove(key, count_eviction=False)

    def stats(self) -> AdapterCacheStats:
        return AdapterCacheStats(
            max_items=self.max_items,
            max_memory_bytes=self.max_memory_bytes,
            cache_items=self.cache_items,
            mapped_bytes=self.mapped_bytes,
            logical_adapter_bytes=self.logical_adapter_bytes,
            estimated_resident_bytes=self.estimated_resident_bytes,
            rss_bytes=current_rss_bytes(),
            hits=self.hits,
            misses=self.misses,
            evictions=self.evictions,
        )

    def _evict_until_within_budget(self) -> None:
        while self.cache_items > self.max_items or self.mapped_bytes > self.max_memory_bytes:
            key = next(iter(self._items))
            self._remove(key, count_eviction=True)

    def _remove(self, key: Path, *, count_eviction: bool) -> None:
        adapter = self._items.pop(key)
        self._mapped_bytes -= adapter.mapped_size
        self._logical_adapter_bytes -= adapter.logical_adapter_bytes
        self._estimated_resident_bytes -= adapter.estimated_resident_bytes
        adapter.close()
        if count_eviction:
            self.evictions += 1

    def __enter__(self) -> "AdapterCache":
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()


@dataclass
class Adapter:
    """Flux-facing adapter handle backed by one mmap ADPT package."""

    path: Path
    adapter_id: str
    domain: str
    status: str
    base_model_id: str
    rank: int
    dtype: str
    metadata: dict[str, Any]
    runtime_bridge: dict[str, Any] | None
    mmap_adapter: MMapAdapter

    @classmethod
    def open(cls, path: str | Path) -> "Adapter":
        mmap_adapter = MMapAdapter.open(path)
        try:
            return cls.from_mmap(mmap_adapter)
        except Exception:
            mmap_adapter.close()
            raise

    @classmethod
    def from_mmap(cls, mmap_adapter: MMapAdapter) -> "Adapter":
        if not mmap_adapter.is_open:
            raise ADPTParseError(f"adapter mmap is closed: {mmap_adapter.path}")
        metadata = mmap_adapter.metadata
        return cls(
            path=mmap_adapter.path,
            adapter_id=metadata["adapter_id"],
            domain=metadata["domain"],
            status=metadata["status"],
            base_model_id=metadata["base"],
            rank=mmap_adapter.package.header.rank,
            dtype=mmap_adapter.package.header.dtype,
            metadata=dict(metadata),
            runtime_bridge=adapter_runtime_bridge_from_metadata(metadata),
            mmap_adapter=mmap_adapter,
        )

    @property
    def is_open(self) -> bool:
        return self.mmap_adapter.is_open

    def to_runtime_json(self, *, scale: float | None = None) -> dict[str, Any]:
        item: dict[str, Any] = {
            "adapter_id": self.adapter_id,
            "base_model_id": self.base_model_id,
            "domain": self.domain,
            "dtype": self.dtype,
            "rank": self.rank,
            "status": self.status,
        }
        if scale is not None:
            item["scale"] = round(float(scale), 6)
        if self.runtime_bridge is not None:
            item["runtime_bridge"] = dict(self.runtime_bridge)
        return item

    def close(self) -> dict[str, Any]:
        self.mmap_adapter.close()
        return {
            "ok": True,
            "operation": "Adapter.close",
            "backend": "adpt-mmap",
            "adapter": self.to_runtime_json(),
        }

    def __enter__(self) -> "Adapter":
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()


@dataclass
class MLXDirectAdapter:
    """Flux-facing handle for an external MLX LoRA safetensors adapter directory."""

    adapter_id: str
    domain: str
    status: str
    base_model_id: str
    rank: int
    dtype: str
    adapter_dir: Path
    adapter_path: Path
    adapter_config_path: Path
    metadata: dict[str, Any]
    _open: bool = True

    @classmethod
    def from_external(
        cls,
        *,
        adapter_dir: str | Path,
        adapter_path: str | Path,
        adapter_config_path: str | Path,
        adapter_id: str,
        base_model_id: str,
        domain: str = "training",
        status: str = "candidate",
        rank: int = 0,
        dtype: str = "f32",
        adapter_sha256: str | None = None,
        adapter_config_sha256: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> "MLXDirectAdapter":
        operation = "Adapter.open"
        backend = FLUX_MLX_DIRECT_BACKEND
        resolved_dir = validate_approved_adapter_runtime_path(
            adapter_dir,
            label="MLX adapter directory",
            operation=operation,
            backend=backend,
            must_exist=True,
        )
        resolved_adapter = validate_approved_adapter_runtime_path(
            adapter_path,
            label="MLX adapter safetensors",
            operation=operation,
            backend=backend,
            must_exist=True,
        )
        resolved_config = validate_approved_adapter_runtime_path(
            adapter_config_path,
            label="MLX adapter config",
            operation=operation,
            backend=backend,
            must_exist=True,
        )
        if not resolved_dir.is_dir():
            raise RuntimeAPIError(
                code="artifact_not_found",
                message="MLX adapter directory is not a directory",
                operation=operation,
                backend=backend,
                details={"path": str(resolved_dir)},
            )
        if resolved_adapter.parent != resolved_dir or resolved_config.parent != resolved_dir:
            raise RuntimeAPIError(
                code="artifact_location_disallowed",
                message="MLX adapter artifacts must be direct children of adapter_dir",
                operation=operation,
                backend=backend,
                details={
                    "adapter_dir": str(resolved_dir),
                    "adapter_path": str(resolved_adapter),
                    "adapter_config_path": str(resolved_config),
                },
            )
        if adapter_sha256 is not None and sha256_file(resolved_adapter) != _sha256_hex(adapter_sha256):
            raise RuntimeAPIError(
                code="artifact_hash_mismatch",
                message="MLX adapter safetensors SHA-256 mismatch",
                operation=operation,
                backend=backend,
                details={"path": str(resolved_adapter), "expected_sha256": adapter_sha256},
            )
        if adapter_config_sha256 is not None and sha256_file(resolved_config) != _sha256_hex(adapter_config_sha256):
            raise RuntimeAPIError(
                code="artifact_hash_mismatch",
                message="MLX adapter config SHA-256 mismatch",
                operation=operation,
                backend=backend,
                details={"path": str(resolved_config), "expected_sha256": adapter_config_sha256},
            )
        if not adapter_id.strip() or not base_model_id.strip():
            raise RuntimeAPIError(
                code="invalid_request",
                message="adapter_id and base_model_id must be non-empty",
                operation=operation,
                backend=backend,
            )
        if not isinstance(rank, int) or isinstance(rank, bool) or rank < 0:
            raise RuntimeAPIError(
                code="invalid_request",
                message="rank must be a non-negative integer",
                operation=operation,
                backend=backend,
                details={"field": "rank"},
            )
        return cls(
            adapter_id=adapter_id,
            domain=domain,
            status=status,
            base_model_id=base_model_id,
            rank=rank,
            dtype=dtype,
            adapter_dir=resolved_dir,
            adapter_path=resolved_adapter,
            adapter_config_path=resolved_config,
            metadata=dict(metadata or {}),
        )

    @property
    def is_open(self) -> bool:
        return self._open

    def to_runtime_json(self, *, scale: float | None = None) -> dict[str, Any]:
        item: dict[str, Any] = {
            "adapter_id": self.adapter_id,
            "base_model_id": self.base_model_id,
            "domain": self.domain,
            "dtype": self.dtype,
            "rank": self.rank,
            "status": self.status,
        }
        if scale is not None:
            item["scale"] = round(float(scale), 6)
        return item

    def close(self) -> dict[str, Any]:
        self._open = False
        return {
            "ok": True,
            "operation": "Adapter.close",
            "backend": FLUX_MLX_DIRECT_BACKEND,
            "adapter": self.to_runtime_json(),
        }


@dataclass
class Model:
    """Flux-facing model handle for adapter lifecycle contract tests."""

    base_path: Path
    base_model_id: str
    backend: str
    backend_available: bool
    _attached_adapters: OrderedDict[str, tuple[Any, float]]

    @classmethod
    def open(
        cls,
        base_path: str | Path,
        *,
        base_model_id: str | None = None,
        backend: str = "llama.cpp",
        backend_available: bool | None = None,
    ) -> "Model":
        operation = "Model.open"
        if not isinstance(backend, str) or not backend.strip():
            raise RuntimeAPIError(
                code="invalid_request",
                message="backend must be a non-empty string",
                operation=operation,
                backend=str(backend),
                details={"field": "backend"},
            )

        model_path = Path(base_path)
        if not str(model_path):
            raise RuntimeAPIError(
                code="invalid_request",
                message="base_path must be non-empty",
                operation=operation,
                backend=backend,
                details={"field": "base_path"},
            )

        model_id = base_model_id or model_path.stem
        if not isinstance(model_id, str) or not model_id.strip():
            raise RuntimeAPIError(
                code="invalid_request",
                message="base_model_id must be a non-empty string",
                operation=operation,
                backend=backend,
                details={"field": "base_model_id"},
            )

        available = backend_available
        if available is None:
            available = backend in {"mock", "mock-adapter-runtime"} or (
                backend == LLAMACPP_CLI_BACKEND and shutil.which("llama-cli") is not None
            ) or (
                backend == LLAMACPP_C_API_BACKEND and llamacpp_c_api_backend_available()
            ) or (
                backend == FLUX_MLX_DIRECT_BACKEND and FLUX_MLX_DIRECT_DEFAULT_PYTHON.exists()
            )
        if not available:
            raise RuntimeAPIError(
                code="backend_unavailable",
                message=f"{backend} backend is unavailable in this runtime contract stub",
                operation=operation,
                backend=backend,
                retryable=False,
                details={
                    "base_model_id": model_id,
                    "base_path": str(model_path),
                    "required_backend": backend,
                },
            )

        return cls(
            base_path=model_path,
            base_model_id=model_id,
            backend=backend,
            backend_available=available,
            _attached_adapters=OrderedDict(),
        )

    def attach_adapter(self, adapter: Any, *, scale: float = 1.0) -> dict[str, Any]:
        operation = "Model.attach_adapter"
        self._require_backend(operation)
        if not isinstance(adapter, (Adapter, MLXDirectAdapter)):
            raise self._error(
                operation,
                "invalid_request",
                "adapter must be an Adapter or MLXDirectAdapter handle",
                details={"field": "adapter"},
            )
        if not adapter.is_open:
            raise self._error(
                operation,
                "adapter_closed",
                f"adapter is closed: {adapter.adapter_id}",
                details={"adapter_id": adapter.adapter_id},
            )
        adapter_scale = self._validate_scale(scale, operation)
        if adapter.base_model_id != self.base_model_id:
            raise self._error(
                operation,
                "incompatible_adapter",
                "adapter base_model_id does not match model base_model_id",
                details={
                    "adapter_id": adapter.adapter_id,
                    "adapter_base_model_id": adapter.base_model_id,
                    "model_base_model_id": self.base_model_id,
                },
            )
        if self.backend == FLUX_MLX_DIRECT_BACKEND:
            resolve_and_verify_mlx_direct_adapter(adapter, self, operation=operation)
        else:
            if isinstance(adapter, MLXDirectAdapter):
                raise self._error(
                    operation,
                    "unsupported_bridge_kind",
                    "MLXDirectAdapter is only supported by backend=flux-mlx-direct",
                    details={"adapter_id": adapter.adapter_id, "backend": self.backend},
                )
            resolve_and_verify_adapter_runtime_bridge(adapter, self, operation=operation)

        other_attached = [
            attached
            for adapter_id, (attached, _attached_scale) in self._attached_adapters.items()
            if adapter_id != adapter.adapter_id
        ]
        for attached in other_attached:
            if attached.dtype != adapter.dtype:
                raise self._error(
                    operation,
                    "incompatible_adapter",
                    "adapter dtype does not match attached adapter dtype",
                    details={
                        "adapter_id": adapter.adapter_id,
                        "adapter_dtype": adapter.dtype,
                        "attached_adapter_id": attached.adapter_id,
                        "attached_dtype": attached.dtype,
                    },
                )

        if (
            adapter.adapter_id not in self._attached_adapters
            and len(self._attached_adapters) >= MAX_ATTACHED_ADAPTERS
        ):
            raise self._error(
                operation,
                "adapter_limit_exceeded",
                f"at most {MAX_ATTACHED_ADAPTERS} adapters can be attached",
                details={
                    "adapter_id": adapter.adapter_id,
                    "max_attached_adapters": MAX_ATTACHED_ADAPTERS,
                    "attached_adapter_ids": list(self._attached_adapters),
                },
            )

        self._attached_adapters[adapter.adapter_id] = (adapter, adapter_scale)
        self._attached_adapters.move_to_end(adapter.adapter_id)
        return self._success(operation)

    def detach_adapter(self, adapter_id: str) -> dict[str, Any]:
        operation = "Model.detach_adapter"
        self._require_backend(operation)
        if not isinstance(adapter_id, str) or not adapter_id.strip():
            raise self._error(
                operation,
                "invalid_request",
                "adapter_id must be a non-empty string",
                details={"field": "adapter_id"},
            )
        if adapter_id not in self._attached_adapters:
            raise self._error(
                operation,
                "adapter_not_attached",
                f"adapter is not attached: {adapter_id}",
                details={"adapter_id": adapter_id},
            )
        self._attached_adapters.pop(adapter_id)
        return self._success(operation)

    def generate(
        self,
        prompt: str,
        *,
        max_tokens: int = 16,
        threads: int = LLAMACPP_CLI_DEFAULT_THREADS,
        ctx_size: int = LLAMACPP_CLI_DEFAULT_CTX_SIZE,
        timeout: float = LLAMACPP_CLI_DEFAULT_TIMEOUT_S,
        temperature: float = 0.0,
        seed: int = FLUX_MLX_DIRECT_DEFAULT_SEED,
        max_kv_size: int = FLUX_MLX_DIRECT_DEFAULT_MAX_KV_SIZE,
    ) -> dict[str, Any]:
        operation = "Model.generate"
        self._require_backend(operation)
        if not isinstance(prompt, str) or not prompt.strip():
            raise self._error(
                operation,
                "invalid_request",
                "prompt must be a non-empty string",
                details={"field": "prompt"},
            )
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens <= 0:
            raise self._error(
                operation,
                "invalid_request",
                "max_tokens must be a positive integer",
                details={"field": "max_tokens"},
            )

        if self.backend == LLAMACPP_CLI_BACKEND:
            return run_llamacpp_cli_generate(
                self,
                prompt=prompt,
                max_tokens=max_tokens,
                threads=threads,
                ctx_size=ctx_size,
                timeout=timeout,
            )
        if self.backend == LLAMACPP_C_API_BACKEND:
            return run_llamacpp_c_api_generate(
                self,
                prompt=prompt,
                max_tokens=max_tokens,
                threads=threads,
                ctx_size=ctx_size,
                timeout=timeout,
            )
        if self.backend == FLUX_MLX_DIRECT_BACKEND:
            return run_flux_mlx_direct_generate(
                self,
                prompt=prompt,
                max_tokens=max_tokens,
                timeout=timeout,
                temperature=temperature,
                seed=seed,
                max_kv_size=max_kv_size,
            )

        adapter_ids = ",".join(self._attached_adapters) or "none"
        response = {
            "ok": True,
            "operation": operation,
            "backend": self.backend,
            "base_model_id": self.base_model_id,
            "prompt_hash": prompt_sha256(prompt),
            "max_tokens": max_tokens,
            "attached_adapters": self._attached_runtime_json(),
            "text": (
                f"[{self.backend}] base={self.base_model_id} "
                f"adapters={adapter_ids} prompt_sha256={prompt_sha256(prompt)[:12]}"
            ),
        }
        validate_runtime_generate_response(response)
        return response

    def build_llamacpp_cli_command(
        self,
        prompt: str,
        *,
        max_tokens: int = 16,
        threads: int = LLAMACPP_CLI_DEFAULT_THREADS,
        ctx_size: int = LLAMACPP_CLI_DEFAULT_CTX_SIZE,
        llama_cli: str | Path | None = None,
    ) -> dict[str, Any]:
        return build_llamacpp_cli_command(
            self,
            prompt=prompt,
            max_tokens=max_tokens,
            threads=threads,
            ctx_size=ctx_size,
            llama_cli=llama_cli,
        )

    def build_flux_mlx_direct_command(
        self,
        prompt: str,
        *,
        max_tokens: int = FLUX_MLX_DIRECT_DEFAULT_MAX_TOKENS,
        timeout: float = LLAMACPP_CLI_DEFAULT_TIMEOUT_S,
        mlx_python: str | Path | None = None,
        temperature: float = 0.0,
        seed: int = FLUX_MLX_DIRECT_DEFAULT_SEED,
        max_kv_size: int = FLUX_MLX_DIRECT_DEFAULT_MAX_KV_SIZE,
    ) -> dict[str, Any]:
        return build_flux_mlx_direct_command(
            self,
            prompt=prompt,
            max_tokens=max_tokens,
            timeout=timeout,
            mlx_python=mlx_python,
            temperature=temperature,
            seed=seed,
            max_kv_size=max_kv_size,
        )

    def _success(self, operation: str) -> dict[str, Any]:
        response = {
            "ok": True,
            "operation": operation,
            "backend": self.backend,
            "base_model_id": self.base_model_id,
            "attached_adapters": self._attached_runtime_json(),
        }
        validate_runtime_success_response(response)
        return response

    def _attached_runtime_json(self) -> list[dict[str, Any]]:
        return [
            adapter.to_runtime_json(scale=scale)
            for adapter, scale in self._attached_adapters.values()
        ]

    def _require_backend(self, operation: str) -> None:
        if not self.backend_available:
            raise self._error(
                operation,
                "backend_unavailable",
                f"{self.backend} backend is unavailable in this runtime contract stub",
                details={
                    "base_model_id": self.base_model_id,
                    "base_path": str(self.base_path),
                    "required_backend": self.backend,
                },
            )

    def _error(
        self,
        operation: str,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> RuntimeAPIError:
        return RuntimeAPIError(
            code=code,
            message=message,
            operation=operation,
            backend=self.backend,
            retryable=retryable,
            details=details,
        )

    def _validate_scale(self, scale: float | int, operation: str) -> float:
        if not isinstance(scale, (int, float)) or isinstance(scale, bool):
            raise self._error(
                operation,
                "invalid_request",
                "scale must be numeric",
                details={"field": "scale"},
            )
        value = float(scale)
        if value <= 0:
            raise self._error(
                operation,
                "invalid_request",
                "scale must be positive",
                details={"field": "scale"},
            )
        return value


def runtime_error_response(
    *,
    operation: str,
    backend: str,
    code: str,
    message: str,
    retryable: bool = False,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = {
        "ok": False,
        "operation": operation,
        "backend": backend,
        "error": {
            "code": code,
            "message": message,
            "retryable": retryable,
            "details": details or {},
        },
    }
    validate_runtime_error_response(response)
    return response


def validate_adapter_runtime_bridge(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("runtime_bridge must be an object")
    missing = sorted(set(ADAPTER_RUNTIME_BRIDGE_FIELDS) - set(value))
    if missing:
        raise ValueError(f"runtime_bridge missing field: {missing[0]}")
    extra = sorted(set(value) - set(ADAPTER_RUNTIME_BRIDGE_ALL_FIELDS))
    if extra:
        raise ValueError(f"runtime_bridge has unexpected field: {extra[0]}")
    if value["kind"] != "external_gguf_lora":
        raise ValueError("runtime_bridge.kind must be external_gguf_lora")
    if value["backend"] != "llama.cpp":
        raise ValueError("runtime_bridge.backend must be llama.cpp")
    if value["payload"] != "gguf_lora":
        raise ValueError("runtime_bridge.payload must be gguf_lora")
    if not isinstance(value["uri"], str) or not value["uri"]:
        raise ValueError("runtime_bridge.uri must be a non-empty string")
    if not isinstance(value["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["sha256"]):
        raise ValueError("runtime_bridge.sha256 must be a 64-char sha256 hex string")
    if "bytes" in value:
        if not isinstance(value["bytes"], int) or isinstance(value["bytes"], bool) or value["bytes"] <= 0:
            raise ValueError("runtime_bridge.bytes must be a positive integer")
    if "base_model" in value:
        validate_runtime_bridge_base_model(value["base_model"])


def validate_runtime_bridge_base_model(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("runtime_bridge.base_model must be an object")
    missing = sorted(set(RUNTIME_BRIDGE_BASE_MODEL_FIELDS) - set(value))
    if missing:
        raise ValueError(f"runtime_bridge.base_model missing field: {missing[0]}")
    extra = sorted(set(value) - set(RUNTIME_BRIDGE_BASE_MODEL_FIELDS))
    if extra:
        raise ValueError(f"runtime_bridge.base_model has unexpected field: {extra[0]}")
    if not isinstance(value["model_id"], str) or not value["model_id"]:
        raise ValueError("runtime_bridge.base_model.model_id must be a non-empty string")
    if not isinstance(value["uri"], str) or not value["uri"]:
        raise ValueError("runtime_bridge.base_model.uri must be a non-empty string")
    if not isinstance(value["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["sha256"]):
        raise ValueError("runtime_bridge.base_model.sha256 must be a 64-char sha256 hex string")
    if not isinstance(value["bytes"], int) or isinstance(value["bytes"], bool) or value["bytes"] <= 0:
        raise ValueError("runtime_bridge.base_model.bytes must be a positive integer")
    if value["payload"] != "gguf_base":
        raise ValueError("runtime_bridge.base_model.payload must be gguf_base")


def normalize_adapter_runtime_bridge(value: Any) -> dict[str, Any]:
    validate_adapter_runtime_bridge(value)
    normalized = {field: value[field] for field in ADAPTER_RUNTIME_BRIDGE_FIELDS}
    if "bytes" in value:
        normalized["bytes"] = value["bytes"]
    if "base_model" in value:
        normalized["base_model"] = {
            field: value["base_model"][field] for field in RUNTIME_BRIDGE_BASE_MODEL_FIELDS
        }
    return normalized


def adapter_runtime_bridge_from_metadata(metadata: dict[str, Any]) -> dict[str, Any] | None:
    value = metadata.get("runtime_bridge")
    if value is None:
        return None
    return normalize_adapter_runtime_bridge(value)


def runtime_bridge_uri_to_path(uri: str, *, base_dir: str | Path | None = None) -> Path | None:
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        if parsed.netloc not in {"", "localhost"}:
            raise ValueError(f"unsupported file URI host: {parsed.netloc}")
        return Path(unquote(parsed.path)).expanduser()
    if parsed.scheme:
        return None

    path = Path(uri).expanduser()
    if path.is_absolute() or base_dir is None:
        return path
    return Path(base_dir) / path


def sha256_file(path: str | Path, *, chunk_bytes: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_bytes), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _approved_model_fixture_roots() -> tuple[Path, ...]:
    return tuple(root.resolve() for root in APPROVED_MODEL_FIXTURE_ROOTS if root.exists())


def _approved_adapter_runtime_roots() -> tuple[Path, ...]:
    return tuple(root.resolve() for root in APPROVED_ADAPTER_RUNTIME_ROOTS if root.exists())


def _sha256_hex(value: str) -> str:
    if value.startswith("sha256:"):
        value = value.split(":", 1)[1]
    return value


def validate_approved_model_fixture_path(
    path: str | Path,
    *,
    label: str,
    operation: str,
    backend: str,
) -> Path:
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
    except OSError as exc:
        raise RuntimeAPIError(
            code="artifact_not_found",
            message=f"{label} file not found",
            operation=operation,
            backend=backend,
            details={"path": str(path)},
        ) from exc

    if str(resolved).startswith("/System/Volumes/Data/"):
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must not be on the system data volume",
            operation=operation,
            backend=backend,
            details={"path": str(resolved)},
        )

    roots = _approved_model_fixture_roots()
    if not roots or not any(_path_is_within(resolved, root) for root in roots):
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must be under an approved model-fixtures root",
            operation=operation,
            backend=backend,
            details={
                "path": str(resolved),
                "approved_roots": [str(root) for root in APPROVED_MODEL_FIXTURE_ROOTS],
            },
        )
    return resolved


def validate_approved_adapter_runtime_path(
    path: str | Path,
    *,
    label: str,
    operation: str,
    backend: str,
    must_exist: bool = True,
) -> Path:
    try:
        resolved = Path(path).expanduser().resolve(strict=must_exist)
    except OSError as exc:
        raise RuntimeAPIError(
            code="artifact_not_found",
            message=f"{label} not found",
            operation=operation,
            backend=backend,
            details={"path": str(path)},
        ) from exc

    if str(resolved).startswith("/System/Volumes/Data/") or str(resolved).startswith("/Users/"):
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must not be on the system disk",
            operation=operation,
            backend=backend,
            details={"path": str(resolved)},
        )

    roots = _approved_adapter_runtime_roots()
    if not roots or not any(_path_is_within(resolved, root) for root in roots):
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must be under an approved adapter-runtime root",
            operation=operation,
            backend=backend,
            details={
                "path": str(resolved),
                "approved_roots": [str(root) for root in APPROVED_ADAPTER_RUNTIME_ROOTS],
            },
        )
    return resolved


def validate_declared_adapter_runtime_path(
    path: str | Path,
    *,
    label: str,
    operation: str,
    backend: str,
    must_exist: bool = True,
) -> Path:
    declared = Path(path).expanduser()
    if not declared.is_absolute():
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must be an absolute path under adapter-runtime",
            operation=operation,
            backend=backend,
            details={"path": str(declared)},
        )
    if str(declared).startswith("/System/Volumes/Data/") or str(declared).startswith("/Users/"):
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must not be declared on the system disk",
            operation=operation,
            backend=backend,
            details={"path": str(declared)},
        )
    roots = tuple(root for root in APPROVED_ADAPTER_RUNTIME_ROOTS if root.exists())
    if not roots or not any(declared == root or root in declared.parents for root in roots):
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message=f"{label} must be declared under an approved adapter-runtime root",
            operation=operation,
            backend=backend,
            details={
                "path": str(declared),
                "approved_roots": [str(root) for root in APPROVED_ADAPTER_RUNTIME_ROOTS],
            },
        )
    if must_exist and not declared.exists():
        raise RuntimeAPIError(
            code="artifact_not_found",
            message=f"{label} not found",
            operation=operation,
            backend=backend,
            details={"path": str(declared)},
        )
    return declared


def _verify_runtime_bridge_file(
    *,
    uri: str,
    sha256: str,
    expected_bytes: int | None,
    label: str,
    operation: str,
    backend: str,
    base_dir: Path | None,
) -> Path:
    try:
        path = runtime_bridge_uri_to_path(uri, base_dir=base_dir)
    except ValueError as exc:
        raise RuntimeAPIError(
            code="artifact_uri_invalid",
            message=f"{label} URI is invalid",
            operation=operation,
            backend=backend,
            details={"uri": uri, "error": str(exc)},
        ) from exc
    if path is None:
        raise RuntimeAPIError(
            code="artifact_unresolved",
            message=f"{label} URI is not a local file path",
            operation=operation,
            backend=backend,
            details={"uri": uri},
        )

    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise RuntimeAPIError(
            code="artifact_not_found",
            message=f"{label} file not found",
            operation=operation,
            backend=backend,
            details={"path": str(path)},
        ) from exc

    actual_bytes = resolved.stat().st_size
    if expected_bytes is not None and actual_bytes != expected_bytes:
        raise RuntimeAPIError(
            code="artifact_size_mismatch",
            message=f"{label} byte size does not match runtime_bridge metadata",
            operation=operation,
            backend=backend,
            details={
                "path": str(resolved),
                "expected_bytes": expected_bytes,
                "actual_bytes": actual_bytes,
            },
        )

    actual_sha256 = sha256_file(resolved)
    if actual_sha256 != sha256:
        raise RuntimeAPIError(
            code="artifact_hash_mismatch",
            message=f"{label} SHA-256 does not match runtime_bridge metadata",
            operation=operation,
            backend=backend,
            details={
                "path": str(resolved),
                "expected_sha256": sha256,
                "actual_sha256": actual_sha256,
            },
        )
    return resolved


def resolve_and_verify_adapter_runtime_bridge(
    adapter: "Adapter",
    model: "Model",
    *,
    operation: str,
) -> dict[str, Any] | None:
    bridge = adapter.runtime_bridge
    if bridge is None:
        return None
    try:
        validate_adapter_runtime_bridge(bridge)
    except ValueError as exc:
        message = str(exc)
        code = "unsupported_bridge_kind" if "runtime_bridge.kind" in message else "invalid_runtime_bridge"
        raise RuntimeAPIError(
            code=code,
            message=message,
            operation=operation,
            backend=model.backend,
            details={"adapter_id": adapter.adapter_id},
        ) from exc

    base_dir = adapter.path.parent
    lora_path = runtime_bridge_uri_to_path(bridge["uri"], base_dir=base_dir)
    if lora_path is None and "base_model" not in bridge:
        return {
            "resolved": False,
            "reason": "non_local_adapter_uri",
            "uri": bridge["uri"],
        }

    resolved_lora_path = _verify_runtime_bridge_file(
        uri=bridge["uri"],
        sha256=bridge["sha256"],
        expected_bytes=bridge.get("bytes"),
        label="runtime_bridge LoRA",
        operation=operation,
        backend=model.backend,
        base_dir=base_dir,
    )

    resolution: dict[str, Any] = {
        "resolved": True,
        "lora_path": str(resolved_lora_path),
    }
    base_model = bridge.get("base_model")
    if base_model is None:
        return resolution

    if base_model["model_id"] != model.base_model_id:
        raise RuntimeAPIError(
            code="base_model_mismatch",
            message="runtime_bridge base model id does not match open model id",
            operation=operation,
            backend=model.backend,
            details={
                "adapter_id": adapter.adapter_id,
                "bridge_base_model_id": base_model["model_id"],
                "model_base_model_id": model.base_model_id,
            },
        )

    try:
        base_path = runtime_bridge_uri_to_path(base_model["uri"], base_dir=base_dir)
    except ValueError as exc:
        raise RuntimeAPIError(
            code="artifact_uri_invalid",
            message="runtime_bridge base model URI is invalid",
            operation=operation,
            backend=model.backend,
            details={"uri": base_model["uri"], "error": str(exc)},
        ) from exc
    if base_path is None:
        raise RuntimeAPIError(
            code="artifact_unresolved",
            message="runtime_bridge base model URI is not a local file path",
            operation=operation,
            backend=model.backend,
            details={"uri": base_model["uri"]},
        )
    try:
        expected_base_path = base_path.resolve(strict=True)
    except OSError as exc:
        raise RuntimeAPIError(
            code="artifact_not_found",
            message="runtime_bridge base model file not found",
            operation=operation,
            backend=model.backend,
            details={"path": str(base_path)},
        ) from exc

    model_base_path = model.base_path.expanduser().resolve(strict=False)
    if model_base_path != expected_base_path:
        raise RuntimeAPIError(
            code="base_model_path_mismatch",
            message="open model path does not match runtime_bridge base model path",
            operation=operation,
            backend=model.backend,
            details={
                "adapter_id": adapter.adapter_id,
                "model_base_path": str(model_base_path),
                "bridge_base_path": str(expected_base_path),
            },
        )

    resolved_base_path = _verify_runtime_bridge_file(
        uri=base_model["uri"],
        sha256=base_model["sha256"],
        expected_bytes=base_model["bytes"],
        label="runtime_bridge base model",
        operation=operation,
        backend=model.backend,
        base_dir=base_dir,
    )

    resolution["base_model_path"] = str(resolved_base_path)
    return resolution


def resolve_and_verify_mlx_direct_adapter(
    adapter: Any,
    model: "Model",
    *,
    operation: str,
) -> dict[str, Any]:
    if not isinstance(adapter, MLXDirectAdapter):
        raise RuntimeAPIError(
            code="unsupported_bridge_kind",
            message="backend=flux-mlx-direct requires an MLXDirectAdapter handle",
            operation=operation,
            backend=model.backend,
            details={"adapter_type": type(adapter).__name__},
        )
    base_path = validate_approved_adapter_runtime_path(
        model.base_path,
        label="MLX base model snapshot",
        operation=operation,
        backend=model.backend,
        must_exist=True,
    )
    if base_path.suffix == ".gguf" or not base_path.is_dir():
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message="flux-mlx-direct requires a local MLX/HF safetensors base snapshot directory",
            operation=operation,
            backend=model.backend,
            details={"base_path": str(base_path)},
        )
    config_path = base_path / "config.json"
    if not config_path.exists():
        raise RuntimeAPIError(
            code="artifact_not_found",
            message="MLX base model config.json is missing",
            operation=operation,
            backend=model.backend,
            details={"base_path": str(base_path), "expected_config": str(config_path)},
        )
    adapter_dir = validate_approved_adapter_runtime_path(
        adapter.adapter_dir,
        label="MLX adapter directory",
        operation=operation,
        backend=model.backend,
        must_exist=True,
    )
    adapter_path = validate_approved_adapter_runtime_path(
        adapter.adapter_path,
        label="MLX adapter safetensors",
        operation=operation,
        backend=model.backend,
        must_exist=True,
    )
    adapter_config_path = validate_approved_adapter_runtime_path(
        adapter.adapter_config_path,
        label="MLX adapter config",
        operation=operation,
        backend=model.backend,
        must_exist=True,
    )
    if adapter_path.parent != adapter_dir or adapter_config_path.parent != adapter_dir:
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message="MLX adapter files must remain under adapter_dir",
            operation=operation,
            backend=model.backend,
            details={
                "adapter_dir": str(adapter_dir),
                "adapter_path": str(adapter_path),
                "adapter_config_path": str(adapter_config_path),
            },
        )
    expected_adapter_sha = adapter.metadata.get("adapter_sha256")
    if isinstance(expected_adapter_sha, str) and sha256_file(adapter_path) != _sha256_hex(expected_adapter_sha):
        raise RuntimeAPIError(
            code="artifact_hash_mismatch",
            message="MLX adapter safetensors SHA-256 mismatch",
            operation=operation,
            backend=model.backend,
            details={"adapter_path": str(adapter_path), "expected_sha256": expected_adapter_sha},
        )
    expected_config_sha = adapter.metadata.get("adapter_config_sha256")
    if isinstance(expected_config_sha, str) and sha256_file(adapter_config_path) != _sha256_hex(expected_config_sha):
        raise RuntimeAPIError(
            code="artifact_hash_mismatch",
            message="MLX adapter config SHA-256 mismatch",
            operation=operation,
            backend=model.backend,
            details={"adapter_config_path": str(adapter_config_path), "expected_sha256": expected_config_sha},
        )
    return {
        "resolved": True,
        "base_model_path": str(base_path),
        "adapter_dir": str(adapter_dir),
        "adapter_path": str(adapter_path),
        "adapter_config_path": str(adapter_config_path),
    }


def _validate_positive_int(value: int, *, field: str, operation: str, backend: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise RuntimeAPIError(
            code="invalid_request",
            message=f"{field} must be a positive integer",
            operation=operation,
            backend=backend,
            details={"field": field},
        )
    return value


def build_llamacpp_cli_command(
    model: Model,
    *,
    prompt: str,
    max_tokens: int = 16,
    threads: int = LLAMACPP_CLI_DEFAULT_THREADS,
    ctx_size: int = LLAMACPP_CLI_DEFAULT_CTX_SIZE,
    llama_cli: str | Path | None = None,
) -> dict[str, Any]:
    operation = "Model.generate"
    if not isinstance(model, Model):
        raise RuntimeAPIError(
            code="invalid_request",
            message="model must be a Model handle",
            operation=operation,
            backend=LLAMACPP_CLI_BACKEND,
            details={"field": "model"},
        )
    model._require_backend(operation)
    if model.backend != LLAMACPP_CLI_BACKEND:
        raise model._error(
            operation,
            "invalid_request",
            "llama-cli command construction requires backend=llama.cpp-cli",
            details={"backend": model.backend},
        )
    if not isinstance(prompt, str) or not prompt.strip():
        raise model._error(
            operation,
            "invalid_request",
            "prompt must be a non-empty string",
            details={"field": "prompt"},
        )
    token_count = _validate_positive_int(
        max_tokens,
        field="max_tokens",
        operation=operation,
        backend=model.backend,
    )
    thread_count = _validate_positive_int(
        threads,
        field="threads",
        operation=operation,
        backend=model.backend,
    )
    context_size = _validate_positive_int(
        ctx_size,
        field="ctx_size",
        operation=operation,
        backend=model.backend,
    )
    if len(model._attached_adapters) != 1:
        raise model._error(
            operation,
            "invalid_request",
            "llama.cpp-cli backend requires exactly one attached adapter for v0",
            details={"attached_adapter_ids": list(model._attached_adapters)},
        )

    adapter, scale = next(iter(model._attached_adapters.values()))
    resolution = resolve_and_verify_adapter_runtime_bridge(adapter, model, operation=operation)
    if not resolution or "base_model_path" not in resolution:
        raise model._error(
            operation,
            "invalid_runtime_bridge",
            "llama.cpp-cli backend requires a local LoRA and base GGUF bridge",
            details={"adapter_id": adapter.adapter_id},
        )

    lora_path = validate_approved_model_fixture_path(
        resolution["lora_path"],
        label="runtime_bridge LoRA",
        operation=operation,
        backend=model.backend,
    )
    base_path = validate_approved_model_fixture_path(
        resolution["base_model_path"],
        label="runtime_bridge base model",
        operation=operation,
        backend=model.backend,
    )
    cli_path = str(llama_cli) if llama_cli is not None else shutil.which("llama-cli")
    if not cli_path:
        raise model._error(
            operation,
            "backend_unavailable",
            "llama-cli executable was not found on PATH",
            details={"executable": "llama-cli"},
        )

    command = [
        str(cli_path),
        "-m",
        str(base_path),
    ]
    if scale == 1.0:
        command.extend(["--lora", str(lora_path)])
    else:
        command.extend(["--lora-scaled", f"{lora_path}:{scale:.6g}"])
    command.extend(
        [
            "-p",
            prompt,
            "-n",
            str(token_count),
            "--no-warmup",
            "--mmap",
            "--single-turn",
            "--simple-io",
            "--no-display-prompt",
            "--seed",
            "1",
            "--temp",
            "0",
            "-t",
            str(thread_count),
            "-c",
            str(context_size),
            "--offline",
        ]
    )
    return {
        "backend": model.backend,
        "operation": operation,
        "llama_cli_path": str(cli_path),
        "command": command,
        "base_model_id": model.base_model_id,
        "base_model_path": str(base_path),
        "adapter_id": adapter.adapter_id,
        "lora_path": str(lora_path),
        "lora_scale": round(float(scale), 6),
        "prompt_hash": prompt_sha256(prompt),
        "max_tokens": token_count,
        "threads": thread_count,
        "ctx_size": context_size,
        "launches_process": False,
    }


def _llamacpp_cli_external_env(base_path: str | Path, lora_path: str | Path) -> dict[str, str]:
    base = Path(base_path).resolve(strict=True)
    lora = Path(lora_path).resolve(strict=True)
    roots = _approved_model_fixture_roots()
    fixture_root: Path | None = None
    for root in roots:
        if _path_is_within(base, root) and _path_is_within(lora, root):
            fixture_root = root
            break
    if fixture_root is None:
        raise RuntimeAPIError(
            code="artifact_location_disallowed",
            message="llama.cpp-cli artifacts must share an approved model-fixtures root",
            operation="Model.generate",
            backend=LLAMACPP_CLI_BACKEND,
            details={
                "base_model_path": str(base),
                "lora_path": str(lora),
                "approved_roots": [str(root) for root in APPROVED_MODEL_FIXTURE_ROOTS],
            },
        )

    env = dict(os.environ)
    for key, dirname in (
        ("LLAMA_CACHE", "llama-cache"),
        ("HF_HOME", "hf-home"),
        ("HF_HUB_CACHE", "hf-cache"),
    ):
        path = fixture_root / dirname
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    return env


def _decode_llamacpp_output(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").replace("\r", "")


def _generated_text_from_llamacpp_output(output: str, prompt: str) -> str:
    marker = f"> {prompt}\n\n"
    start = output.find(marker)
    if start >= 0:
        tail = output[start + len(marker) :]
    else:
        prompt_at = output.find(prompt)
        tail = output[prompt_at + len(prompt) :] if prompt_at >= 0 else output

    stops = (
        "common_memory_breakdown_print:",
        "\n\n[ Prompt:",
        "\nggml_metal_free:",
        "\nExiting...",
    )
    stop_positions = [tail.find(stop) for stop in stops if tail.find(stop) >= 0]
    if stop_positions:
        tail = tail[: min(stop_positions)]
    return tail.strip()


def _parse_llamacpp_time_l(output: str) -> dict[str, float | int]:
    metrics: dict[str, float | int] = {}
    real_match = re.search(
        r"^\s*([0-9.]+)\s+real\s+([0-9.]+)\s+user\s+([0-9.]+)\s+sys",
        output,
        re.M,
    )
    if real_match:
        metrics["real_s"] = float(real_match.group(1))
        metrics["user_s"] = float(real_match.group(2))
        metrics["sys_s"] = float(real_match.group(3))

    integer_fields = {
        "maximum resident set size": "max_rss_bytes",
        "page faults": "page_faults",
        "swaps": "swaps",
        "block input operations": "block_input_operations",
        "block output operations": "block_output_operations",
        "peak memory footprint": "peak_memory_footprint_bytes",
    }
    for label, field in integer_fields.items():
        match = re.search(rf"^\s*(\d+)\s+{re.escape(label)}", output, re.M)
        if match:
            metrics[field] = int(match.group(1))

    tps_match = re.search(
        r"\[\s*Prompt:\s*([0-9.]+)\s*t/s\s*\|\s*Generation:\s*([0-9.]+)\s*t/s\s*\]",
        output,
    )
    if tps_match:
        metrics["prompt_tps"] = float(tps_match.group(1))
        metrics["generation_tps"] = float(tps_match.group(2))
    return metrics


def _run_timed_llamacpp_cli_command(
    command: list[str],
    *,
    env: dict[str, str],
    prompt: str,
    timeout: float,
) -> tuple[int, str, float | None, float, list[str]]:
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise RuntimeAPIError(
            code="invalid_request",
            message="timeout must be a positive number of seconds",
            operation="Model.generate",
            backend=LLAMACPP_CLI_BACKEND,
            details={"field": "timeout"},
        )

    timed_command = ["/usr/bin/time", "-l", *command]
    started = time.perf_counter()
    process = subprocess.Popen(
        timed_command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )
    if process.stdout is None:
        raise RuntimeAPIError(
            code="generation_failed",
            message="failed to capture llama-cli output",
            operation="Model.generate",
            backend=LLAMACPP_CLI_BACKEND,
        )

    fd = process.stdout.fileno()
    os.set_blocking(fd, False)
    captured = bytearray()
    first_generation_seen_at: float | None = None
    marker = f"> {prompt}\n\n"

    while True:
        now = time.perf_counter()
        if now - started > float(timeout):
            process.kill()
            process.wait(timeout=5)
            raise RuntimeAPIError(
                code="generation_timeout",
                message=f"llama-cli timed out after {float(timeout):.1f}s",
                operation="Model.generate",
                backend=LLAMACPP_CLI_BACKEND,
                details={"timeout_s": float(timeout), "command": command},
            )

        ready, _, _ = select.select([fd], [], [], 0.05)
        if ready:
            while True:
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                captured.extend(chunk)
                if len(captured) > LLAMACPP_CLI_MAX_CAPTURE_BYTES:
                    process.kill()
                    process.wait(timeout=5)
                    raise RuntimeAPIError(
                        code="generation_output_too_large",
                        message="llama-cli output exceeded capture limit",
                        operation="Model.generate",
                        backend=LLAMACPP_CLI_BACKEND,
                        details={"capture_limit_bytes": LLAMACPP_CLI_MAX_CAPTURE_BYTES},
                    )
                if first_generation_seen_at is None:
                    text = _decode_llamacpp_output(bytes(captured))
                    marker_at = text.find(marker)
                    if marker_at >= 0 and text[marker_at + len(marker) :].strip():
                        first_generation_seen_at = time.perf_counter()

        if process.poll() is not None:
            while True:
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                captured.extend(chunk)
            break

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    first_token_ms = (
        (first_generation_seen_at - started) * 1000.0
        if first_generation_seen_at is not None
        else None
    )
    return process.returncode, _decode_llamacpp_output(bytes(captured)), first_token_ms, elapsed_ms, timed_command


def run_llamacpp_cli_generate(
    model: Model,
    *,
    prompt: str,
    max_tokens: int,
    threads: int = LLAMACPP_CLI_DEFAULT_THREADS,
    ctx_size: int = LLAMACPP_CLI_DEFAULT_CTX_SIZE,
    timeout: float = LLAMACPP_CLI_DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    request = build_llamacpp_cli_command(
        model,
        prompt=prompt,
        max_tokens=max_tokens,
        threads=threads,
        ctx_size=ctx_size,
    )
    env = _llamacpp_cli_external_env(
        request["base_model_path"],
        request["lora_path"],
    )
    returncode, output, first_token_ms, elapsed_ms, timed_command = _run_timed_llamacpp_cli_command(
        request["command"],
        env=env,
        prompt=prompt,
        timeout=timeout,
    )
    generated_text = _generated_text_from_llamacpp_output(output, prompt)
    if returncode != 0:
        raise model._error(
            "Model.generate",
            "generation_failed",
            "llama-cli exited with a non-zero status",
            details={
                "returncode": returncode,
                "command": request["command"],
                "output_excerpt": output[-2000:],
            },
        )
    if not generated_text:
        raise model._error(
            "Model.generate",
            "empty_generation",
            "llama-cli exited successfully but produced no generated text",
            details={
                "command": request["command"],
                "output_excerpt": output[-2000:],
            },
        )

    parsed = _parse_llamacpp_time_l(output)
    wall_ms = float(parsed.get("real_s", elapsed_ms / 1000.0)) * 1000.0
    generation_tps = parsed.get("generation_tps")
    generate_ms = (
        (max_tokens / float(generation_tps)) * 1000.0
        if isinstance(generation_tps, float) and generation_tps > 0
        else max(0.0, wall_ms - (first_token_ms or 0.0))
    )
    if first_token_ms is None:
        first_token_ms = max(0.0, wall_ms - generate_ms)

    base_path = Path(request["base_model_path"])
    lora_path = Path(request["lora_path"])
    mapped_bytes = base_path.stat().st_size + lora_path.stat().st_size
    max_rss_bytes = int(parsed.get("max_rss_bytes", 0))
    metrics = {
        "elapsed_ms": _non_negative_ms("elapsed_ms", elapsed_ms),
        "wall_ms": _non_negative_ms("wall_ms", wall_ms),
        "first_token_ms": _non_negative_ms("first_token_ms", first_token_ms),
        "generate_ms": _non_negative_ms("generate_ms", generate_ms),
        "max_rss_bytes": max_rss_bytes,
        "rss_mib": bytes_to_mib(max_rss_bytes) if max_rss_bytes else 0.0,
        "mapped_bytes": mapped_bytes,
        "mapped_mib": bytes_to_mib(mapped_bytes),
        "prompt_tps": parsed.get("prompt_tps"),
        "generation_tps": parsed.get("generation_tps"),
        "page_faults": parsed.get("page_faults"),
        "swaps": parsed.get("swaps"),
        "block_input_operations": parsed.get("block_input_operations"),
        "block_output_operations": parsed.get("block_output_operations"),
        "peak_memory_footprint_bytes": parsed.get("peak_memory_footprint_bytes"),
        "output_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest(),
    }
    detail = {
        "llama_cli_path": request["llama_cli_path"],
        "command": request["command"],
        "timed_command": timed_command,
        "environment": {
            "LLAMA_CACHE": env["LLAMA_CACHE"],
            "HF_HOME": env["HF_HOME"],
            "HF_HUB_CACHE": env["HF_HUB_CACHE"],
        },
        "base_model_path": request["base_model_path"],
        "lora_path": request["lora_path"],
        "adapter_id": request["adapter_id"],
        "lora_scale": request["lora_scale"],
        "returncode": returncode,
        "metrics": metrics,
        "output_excerpt": output[-2000:],
    }
    response = {
        "ok": True,
        "operation": "Model.generate",
        "backend": model.backend,
        "base_model_id": model.base_model_id,
        "prompt_hash": prompt_sha256(prompt),
        "max_tokens": max_tokens,
        "attached_adapters": model._attached_runtime_json(),
        "text": generated_text,
        "llama_cpp_cli": detail,
    }
    validate_runtime_generate_response(response)
    return response


def build_llamacpp_c_api_native_generate_request(
    model: Model,
    prompt: str,
    *,
    max_tokens: int = 8,
    threads: int = LLAMACPP_CLI_DEFAULT_THREADS,
    ctx_size: int = LLAMACPP_CLI_DEFAULT_CTX_SIZE,
) -> dict[str, Any]:
    operation = "Model.generate"
    token_count = _validate_positive_int(
        max_tokens,
        field="max_tokens",
        operation=operation,
        backend=model.backend,
    )
    if token_count > 8:
        raise model._error(
            operation,
            "invalid_request",
            "llama.cpp-c-api native generation v0 requires max_tokens <= 8",
            details={"field": "max_tokens", "max_supported": 8, "requested": token_count},
        )
    thread_count = _validate_positive_int(
        threads,
        field="threads",
        operation=operation,
        backend=model.backend,
    )
    context_size = _validate_positive_int(
        ctx_size,
        field="ctx_size",
        operation=operation,
        backend=model.backend,
    )
    if len(model._attached_adapters) != 1:
        raise model._error(
            operation,
            "invalid_request",
            "llama.cpp-c-api native backend requires exactly one attached adapter for v0",
            details={"attached_adapter_ids": list(model._attached_adapters)},
        )

    adapter, scale = next(iter(model._attached_adapters.values()))
    resolution = resolve_and_verify_adapter_runtime_bridge(adapter, model, operation=operation)
    if not resolution or "base_model_path" not in resolution:
        raise model._error(
            operation,
            "invalid_runtime_bridge",
            "llama.cpp-c-api native backend requires a local LoRA and base GGUF bridge",
            details={"adapter_id": adapter.adapter_id},
        )

    lora_path = validate_approved_model_fixture_path(
        resolution["lora_path"],
        label="runtime_bridge LoRA",
        operation=operation,
        backend=model.backend,
    )
    base_path = validate_approved_model_fixture_path(
        resolution["base_model_path"],
        label="runtime_bridge base model",
        operation=operation,
        backend=model.backend,
    )
    return {
        "backend": model.backend,
        "operation": operation,
        "base_model_id": model.base_model_id,
        "base_model_path": str(base_path),
        "adapter_id": adapter.adapter_id,
        "lora_path": str(lora_path),
        "lora_scale": round(float(scale), 6),
        "prompt": prompt,
        "prompt_hash": prompt_sha256(prompt),
        "max_tokens": token_count,
        "threads": thread_count,
        "ctx_size": context_size,
        "launches_process": False,
    }


def _flux_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _llamacpp_c_api_generate_source() -> Path:
    return _flux_repo_root() / "flux" / "runtime" / "llamacpp_c_api_generate_smoke.c"


def _check_llamacpp_pkg_config(model: Model) -> dict[str, str]:
    try:
        return {
            "flags": subprocess.check_output(
                ["pkg-config", "--cflags", "--libs", "llama", "ggml"],
                cwd=_flux_repo_root(),
                text=True,
                stderr=subprocess.STDOUT,
            ).strip(),
            "llama_version": subprocess.check_output(
                ["pkg-config", "--modversion", "llama"],
                cwd=_flux_repo_root(),
                text=True,
                stderr=subprocess.STDOUT,
            ).strip(),
            "ggml_version": subprocess.check_output(
                ["pkg-config", "--modversion", "ggml"],
                cwd=_flux_repo_root(),
                text=True,
                stderr=subprocess.STDOUT,
            ).strip(),
            "llama_prefix": subprocess.check_output(
                ["pkg-config", "--variable=prefix", "llama"],
                cwd=_flux_repo_root(),
                text=True,
                stderr=subprocess.STDOUT,
            ).strip(),
            "ggml_prefix": subprocess.check_output(
                ["pkg-config", "--variable=prefix", "ggml"],
                cwd=_flux_repo_root(),
                text=True,
                stderr=subprocess.STDOUT,
            ).strip(),
        }
    except (OSError, subprocess.SubprocessError) as exc:
        raise model._error(
            "Model.generate",
            "backend_unavailable",
            "llama.cpp C API pkg-config metadata is unavailable",
            details={"pkg_config_modules": "llama ggml"},
        ) from exc


def _compile_llamacpp_c_api_generate_harness(
    model: Model,
    *,
    flags: str,
    build_dir: Path,
) -> Path:
    source = _llamacpp_c_api_generate_source()
    if not source.exists():
        raise model._error(
            "Model.generate",
            "backend_unavailable",
            "llama.cpp C API native generate harness source is missing",
            details={"source": str(source)},
        )
    binary = build_dir / "llamacpp_c_api_generate_smoke"
    command = [
        os.environ.get("CC", "cc"),
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        str(source),
        *shlex.split(flags),
        "-o",
        str(binary),
    ]
    try:
        subprocess.check_call(command, cwd=_flux_repo_root())
    except (OSError, subprocess.SubprocessError) as exc:
        raise model._error(
            "Model.generate",
            "backend_unavailable",
            "failed to compile llama.cpp C API native generate harness",
            details={"command": command},
        ) from exc
    return binary


def _llamacpp_c_api_native_env(pkg: dict[str, str]) -> dict[str, str]:
    env = dict(os.environ)
    lib_dirs = [
        str(Path(pkg["llama_prefix"]) / "lib"),
        str(Path(pkg["ggml_prefix"]) / "lib"),
    ]
    existing = env.get("DYLD_LIBRARY_PATH")
    env["DYLD_LIBRARY_PATH"] = ":".join(lib_dirs + ([existing] if existing else []))
    return env


def _parse_llamacpp_c_api_native_output(
    output: str,
    *,
    expected_header: str = "llamacpp_c_api_generate_smoke ok",
) -> dict[str, str]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines or lines[0] != expected_header:
        raise RuntimeAPIError(
            code="generation_failed",
            message="unexpected llama.cpp C API native generate output",
            operation="Model.generate",
            backend=LLAMACPP_C_API_BACKEND,
            details={"expected_header": expected_header, "output_excerpt": output[-2000:]},
        )
    parsed: dict[str, str] = {}
    for line in lines[1:]:
        if "=" not in line:
            raise RuntimeAPIError(
                code="generation_failed",
                message="malformed llama.cpp C API native generate output line",
                operation="Model.generate",
                backend=LLAMACPP_C_API_BACKEND,
                details={"line": line},
            )
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def _native_optional_int(parsed: dict[str, str], key: str, default: int = 0) -> int:
    if key not in parsed or parsed[key] == "":
        return default
    return int(parsed[key])


def _native_require_int(parsed: dict[str, str], key: str) -> int:
    if key not in parsed:
        raise RuntimeAPIError(
            code="generation_failed",
            message="llama.cpp C API native generate output is missing a field",
            operation="Model.generate",
            backend=LLAMACPP_C_API_BACKEND,
            details={"field": key},
        )
    return int(parsed[key])


def _native_require_bool(parsed: dict[str, str], key: str) -> bool:
    return _native_require_int(parsed, key) == 1


def _native_optional_bool(parsed: dict[str, str], key: str, default: bool = False) -> bool:
    if key not in parsed or parsed[key] == "":
        return default
    return int(parsed[key]) == 1


def _native_us_to_ms(value_us: int) -> float:
    return round(value_us / 1000.0, 6)


def _native_text_from_hex(value: str) -> str:
    return bytes.fromhex(value).decode("utf-8", errors="replace")


def _native_token_ids(value: str) -> list[int]:
    if not value:
        return []
    return [int(item) for item in value.split(",") if item]


def _native_peak_rss_bytes(parsed: dict[str, str]) -> int:
    keys = (
        "max_rss_bytes",
        "rss_after_model_load_bytes",
        "rss_after_context_init_bytes",
        "rss_after_lora_load_bytes",
        "rss_after_lora_attach_bytes",
        "rss_after_prompt_decode_bytes",
        "rss_after_generate_bytes",
        "rss_after_lora_detach_bytes",
    )
    return max(_native_require_int(parsed, key) for key in keys)


def _native_generate_failure_details(
    *,
    parsed: dict[str, str],
    completed_returncode: int,
    request: dict[str, Any],
    wall_ms: float,
    stdout: str,
    stderr: str,
) -> dict[str, Any]:
    cleanup_order = [item for item in parsed.get("cleanup_order", "").split(",") if item]
    lifecycle_bool_fields = (
        "backend_initialized",
        "backend_freed",
        "model_loaded",
        "model_freed",
        "context_created",
        "context_freed",
        "lora_loaded",
        "lora_attach_succeeded",
        "lora_detach_attempted",
        "lora_detached",
        "lora_freed",
        "sampler_created",
        "sampler_freed",
        "prompt_tokenized",
        "prompt_tokens_freed",
        "prompt_decoded",
        "prompt_batch_created",
        "prompt_batch_freed",
        "generation_batch_created",
        "generation_batch_freed",
        "all_acquired_handles_released",
        "token_budget_bounded",
        "failure_injection",
    )
    lifecycle_int_fields = (
        "attach_result",
        "detach_result",
        "prompt_decode_result",
        "last_decode_result",
        "active_lora_count_after_detach",
        "prompt_token_count",
        "prompt_token_capacity",
        "generated_decode_count",
        "tokens_generated",
        "requested_max_tokens",
        "max_supported_tokens",
        "requested_n_ctx",
        "actual_n_ctx",
        "requested_n_threads",
        "actual_n_threads",
    )
    lifecycle: dict[str, Any] = {
        field: _native_optional_bool(parsed, field) for field in lifecycle_bool_fields
    }
    lifecycle.update({field: _native_optional_int(parsed, field, -1) for field in lifecycle_int_fields})

    return {
        "source": parsed.get("source", "flux/runtime/llamacpp_c_api_generate_smoke.c"),
        "returncode": completed_returncode,
        "native_return_code": _native_optional_int(parsed, "return_code", completed_returncode),
        "failure_case": parsed.get("failure_case", "none"),
        "failure_injection": _native_optional_bool(parsed, "failure_injection"),
        "failure_stage": parsed.get("failure_stage", "none"),
        "token_budget_bounded": _native_optional_bool(parsed, "token_budget_bounded"),
        "requested_max_tokens": _native_optional_int(parsed, "requested_max_tokens", request["max_tokens"]),
        "max_supported_tokens": _native_optional_int(parsed, "max_supported_tokens", 8),
        "prompt_token_count": _native_optional_int(parsed, "prompt_token_count"),
        "actual_n_ctx": _native_optional_int(parsed, "actual_n_ctx"),
        "tokens_generated": _native_optional_int(parsed, "tokens_generated"),
        "generated_decode_count": _native_optional_int(parsed, "generated_decode_count"),
        "cleanup_order": cleanup_order,
        "all_acquired_handles_released": _native_optional_bool(parsed, "all_acquired_handles_released"),
        "active_lora_count_after_detach": _native_optional_int(parsed, "active_lora_count_after_detach"),
        "lifecycle": lifecycle,
        "timing_ms": {
            "elapsed_ms": _non_negative_ms("elapsed_ms", wall_ms),
            "tokenize_ms": _native_us_to_ms(_native_optional_int(parsed, "tokenize_us")),
            "prompt_decode_ms": _native_us_to_ms(_native_optional_int(parsed, "prompt_decode_us")),
            "sampling_ms": _native_us_to_ms(_native_optional_int(parsed, "sampling_us")),
            "generated_decode_ms": _native_us_to_ms(_native_optional_int(parsed, "generated_decode_us")),
            "total_ms": _native_us_to_ms(_native_optional_int(parsed, "total_us")),
        },
        "stdout_excerpt": stdout[-2000:],
        "stderr_excerpt": stderr[-2000:],
    }


def _run_llamacpp_c_api_native_generate(
    model: Model,
    request: dict[str, Any],
    *,
    timeout: float,
) -> dict[str, Any]:
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise model._error(
            "Model.generate",
            "invalid_request",
            "timeout must be a positive number of seconds",
            details={"field": "timeout"},
        )
    pkg = _check_llamacpp_pkg_config(model)
    with tempfile.TemporaryDirectory(prefix="flux-llamacpp-c-api-native-generate-") as temp_dir:
        binary = _compile_llamacpp_c_api_generate_harness(
            model,
            flags=pkg["flags"],
            build_dir=Path(temp_dir),
        )
        command = [
            str(binary),
            request["base_model_path"],
            request["lora_path"],
            request["prompt"],
            str(request["max_tokens"]),
            str(request["ctx_size"]),
            str(request["threads"]),
            f"{request['lora_scale']:.6f}",
        ]
        failure_case = os.environ.get(LLAMACPP_C_API_GENERATE_FAILURE_ENV, "").strip()
        if failure_case and failure_case != "none":
            command.append(failure_case)
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=_flux_repo_root(),
                env=_llamacpp_c_api_native_env(pkg),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=float(timeout),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise model._error(
                "Model.generate",
                "generation_timeout",
                f"llama.cpp C API native generate timed out after {float(timeout):.1f}s",
                details={"timeout_s": float(timeout), "native_command": command},
            ) from exc
        wall_ms = (time.perf_counter() - started) * 1000.0

    if completed.returncode != 0:
        try:
            parsed_error = _parse_llamacpp_c_api_native_output(
                completed.stdout,
                expected_header="llamacpp_c_api_generate_smoke failed",
            )
        except RuntimeAPIError:
            parsed_error = {}
        if parsed_error:
            error_code = parsed_error.get("error_code") or "generation_failed"
            message = parsed_error.get("message") or "llama.cpp C API native generate failed"
            operation = parsed_error.get("operation") or "Model.generate"
            retryable = _native_optional_bool(parsed_error, "retryable")
            details = _native_generate_failure_details(
                parsed=parsed_error,
                completed_returncode=completed.returncode,
                request=request,
                wall_ms=wall_ms,
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
            raise model._error(
                operation,
                error_code,
                message,
                retryable=retryable,
                details=details,
            )
        raise model._error(
            "Model.generate",
            "generation_failed",
            "llama.cpp C API native generate exited with a non-zero status",
            details={
                "returncode": completed.returncode,
                "stdout_excerpt": completed.stdout[-2000:],
                "stderr_excerpt": completed.stderr[-2000:],
            },
        )

    try:
        parsed = _parse_llamacpp_c_api_native_output(completed.stdout)
    except RuntimeAPIError as exc:
        raise model._error(
            "Model.generate",
            "generation_failed",
            "failed to parse llama.cpp C API native generate output",
            details=exc.to_json()["error"]["details"],
        ) from exc

    generated_text = _native_text_from_hex(parsed["generated_text_hex"])
    generated_tokens = _native_require_int(parsed, "tokens_generated")
    if generated_tokens <= 0 or generated_tokens > request["max_tokens"]:
        raise model._error(
            "Model.generate",
            "generation_failed",
            "llama.cpp C API native generate returned an invalid token count",
            details={
                "tokens_generated": generated_tokens,
                "max_tokens": request["max_tokens"],
            },
        )
    if not generated_text:
        raise model._error(
            "Model.generate",
            "empty_generation",
            "llama.cpp C API native generate produced no text",
            details={"generated_tokens": generated_tokens},
        )

    mapped_bytes = Path(request["base_model_path"]).stat().st_size + Path(request["lora_path"]).stat().st_size
    max_rss_bytes = _native_peak_rss_bytes(parsed)
    metrics = {
        "elapsed_ms": _non_negative_ms("elapsed_ms", wall_ms),
        "wall_ms": _non_negative_ms("wall_ms", wall_ms),
        "first_token_ms": _native_us_to_ms(_native_require_int(parsed, "first_token_us")),
        "generate_ms": _native_us_to_ms(_native_require_int(parsed, "generate_us")),
        "max_rss_bytes": max_rss_bytes,
        "rss_mib": bytes_to_mib(max_rss_bytes),
        "mapped_bytes": mapped_bytes,
        "mapped_mib": bytes_to_mib(mapped_bytes),
        "prompt_tps": None,
        "generation_tps": round(generated_tokens / (_native_us_to_ms(_native_require_int(parsed, "generate_us")) / 1000.0), 6)
        if _native_require_int(parsed, "generate_us") > 0
        else None,
        "page_faults": None,
        "swaps": None,
        "block_input_operations": None,
        "block_output_operations": None,
        "peak_memory_footprint_bytes": None,
        "output_sha256": hashlib.sha256(completed.stdout.encode("utf-8")).hexdigest(),
        "prompt_decode_ms": _native_us_to_ms(_native_require_int(parsed, "prompt_decode_us")),
        "generated_decode_ms": _native_us_to_ms(_native_require_int(parsed, "generated_decode_us")),
        "sampling_ms": _native_us_to_ms(_native_require_int(parsed, "sampling_us")),
    }
    return {
        "native_generate_enabled": True,
        "fallback_backend": None,
        "fallback_reason": None,
        "native_command": command,
        "source": "flux/runtime/llamacpp_c_api_generate_smoke.c",
        "base_model_path": request["base_model_path"],
        "lora_path": request["lora_path"],
        "adapter_id": request["adapter_id"],
        "lora_scale": request["lora_scale"],
        "model_use_mmap": _native_require_bool(parsed, "model_use_mmap"),
        "model_use_mlock": _native_require_bool(parsed, "model_use_mlock"),
        "model_n_gpu_layers": _native_require_int(parsed, "model_n_gpu_layers"),
        "returncode": completed.returncode,
        "tokenizer": "llama_tokenize",
        "prompt_decode": "llama_decode",
        "sampler": "llama_sampler_init_greedy",
        "generated_token_decode": "llama_decode",
        "prompt_token_count": _native_require_int(parsed, "prompt_token_count"),
        "generated_tokens": generated_tokens,
        "generated_decode_count": _native_require_int(parsed, "generated_decode_count"),
        "generated_token_ids": _native_token_ids(parsed["generated_token_ids"]),
        "generated_text": generated_text,
        "generated_text_hex": parsed["generated_text_hex"],
        "generated_text_sha256": hashlib.sha256(bytes.fromhex(parsed["generated_text_hex"])).hexdigest(),
        "generated_text_preview": parsed["generated_text_preview"],
        "generated_text_truncated": _native_require_bool(parsed, "generated_text_truncated"),
        "stopped_on_eog": _native_require_bool(parsed, "stopped_on_eog"),
        "metrics": metrics,
        "cleanup_order": parsed["cleanup_order"].split(","),
        "stdout_excerpt": completed.stdout[-2000:],
        "stderr_excerpt": completed.stderr[-2000:],
        "build_metadata": {
            "cc": os.environ.get("CC", "cc"),
            "pkg_config_modules": "llama ggml",
            "pkg_config_cflags_libs": pkg["flags"],
            "llama_pkg_config_version": pkg["llama_version"],
            "ggml_pkg_config_version": pkg["ggml_version"],
        },
    }


def run_llamacpp_c_api_generate(
    model: Model,
    *,
    prompt: str,
    max_tokens: int,
    threads: int = LLAMACPP_CLI_DEFAULT_THREADS,
    ctx_size: int = LLAMACPP_CLI_DEFAULT_CTX_SIZE,
    timeout: float = LLAMACPP_CLI_DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    if model.backend != LLAMACPP_C_API_BACKEND:
        raise model._error(
            "Model.generate",
            "invalid_request",
            "llama.cpp C API generation requires backend=llama.cpp-c-api",
            details={"backend": model.backend},
        )

    request = build_llamacpp_c_api_native_generate_request(
        model,
        prompt=prompt,
        max_tokens=max_tokens,
        threads=threads,
        ctx_size=ctx_size,
    )
    detail = _run_llamacpp_c_api_native_generate(model, request, timeout=timeout)
    detail = {
        **detail,
        "attach_detach_capable": True,
    }
    response = {
        "ok": True,
        "operation": "Model.generate",
        "backend": model.backend,
        "base_model_id": model.base_model_id,
        "prompt_hash": prompt_sha256(prompt),
        "max_tokens": max_tokens,
        "attached_adapters": model._attached_runtime_json(),
        "text": detail["generated_text"],
        "llama_cpp_c_api": detail,
    }
    validate_runtime_generate_response(response)
    return response


def _flux_mlx_temperature_string(value: float | int) -> str:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
        raise RuntimeAPIError(
            code="invalid_request",
            message="temperature must be a non-negative number",
            operation="Model.generate",
            backend=FLUX_MLX_DIRECT_BACKEND,
            details={"field": "temperature"},
        )
    if float(value) == 0.0:
        return "0"
    return f"{float(value):.6g}"


def _validate_flux_mlx_seed(value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise RuntimeAPIError(
            code="invalid_request",
            message="seed must be a non-negative integer",
            operation="Model.generate",
            backend=FLUX_MLX_DIRECT_BACKEND,
            details={"field": "seed"},
        )
    return value


def build_flux_mlx_direct_command(
    model: Model,
    *,
    prompt: str,
    max_tokens: int = FLUX_MLX_DIRECT_DEFAULT_MAX_TOKENS,
    timeout: float = LLAMACPP_CLI_DEFAULT_TIMEOUT_S,
    mlx_python: str | Path | None = None,
    temperature: float = 0.0,
    seed: int = FLUX_MLX_DIRECT_DEFAULT_SEED,
    max_kv_size: int = FLUX_MLX_DIRECT_DEFAULT_MAX_KV_SIZE,
) -> dict[str, Any]:
    operation = "Model.generate"
    if not isinstance(model, Model):
        raise RuntimeAPIError(
            code="invalid_request",
            message="model must be a Model handle",
            operation=operation,
            backend=FLUX_MLX_DIRECT_BACKEND,
            details={"field": "model"},
        )
    model._require_backend(operation)
    if model.backend != FLUX_MLX_DIRECT_BACKEND:
        raise model._error(
            operation,
            "invalid_request",
            "MLX direct command construction requires backend=flux-mlx-direct",
            details={"backend": model.backend},
        )
    if not isinstance(prompt, str) or not prompt.strip():
        raise model._error(
            operation,
            "invalid_request",
            "prompt must be a non-empty string",
            details={"field": "prompt"},
        )
    token_count = _validate_positive_int(
        max_tokens,
        field="max_tokens",
        operation=operation,
        backend=model.backend,
    )
    if token_count > FLUX_MLX_DIRECT_DEFAULT_MAX_TOKENS:
        raise model._error(
            operation,
            "invalid_request",
            "flux-mlx-direct v0 requires max_tokens <= 8",
            details={
                "field": "max_tokens",
                "max_supported": FLUX_MLX_DIRECT_DEFAULT_MAX_TOKENS,
                "requested": token_count,
            },
        )
    kv_size = _validate_positive_int(
        max_kv_size,
        field="max_kv_size",
        operation=operation,
        backend=model.backend,
    )
    seed_value = _validate_flux_mlx_seed(seed)
    temp_value = _flux_mlx_temperature_string(temperature)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise model._error(
            operation,
            "invalid_request",
            "timeout must be a positive number of seconds",
            details={"field": "timeout"},
        )
    if len(model._attached_adapters) != 1:
        raise model._error(
            operation,
            "invalid_request",
            "flux-mlx-direct backend requires exactly one attached adapter for v0",
            details={"attached_adapter_ids": list(model._attached_adapters)},
        )

    adapter, scale = next(iter(model._attached_adapters.values()))
    resolution = resolve_and_verify_mlx_direct_adapter(adapter, model, operation=operation)
    python_path = validate_declared_adapter_runtime_path(
        mlx_python or FLUX_MLX_DIRECT_DEFAULT_PYTHON,
        label="MLX Python executable",
        operation=operation,
        backend=model.backend,
        must_exist=True,
    )
    if not python_path.is_file():
        raise model._error(
            operation,
            "backend_unavailable",
            "MLX Python executable is not a file",
            details={"python": str(python_path)},
        )
    command = [
        str(python_path),
        "-m",
        "mlx_lm",
        "generate",
        "--model",
        resolution["base_model_path"],
        "--adapter-path",
        resolution["adapter_dir"],
        "--prompt",
        prompt,
        "--max-tokens",
        str(token_count),
        "--temp",
        temp_value,
        "--seed",
        str(seed_value),
        "--max-kv-size",
        str(kv_size),
        "--verbose",
        "False",
    ]
    return {
        "backend": model.backend,
        "operation": operation,
        "backend_id": "mlx_lm.generate",
        "process_backend": True,
        "native_generate_enabled": False,
        "python": str(python_path),
        "command": command,
        "base_model_id": model.base_model_id,
        "base_model_path": resolution["base_model_path"],
        "adapter_id": adapter.adapter_id,
        "adapter_dir": resolution["adapter_dir"],
        "adapter_path": resolution["adapter_path"],
        "adapter_config_path": resolution["adapter_config_path"],
        "lora_scale": round(float(scale), 6),
        "prompt_hash": prompt_sha256(prompt),
        "max_tokens": token_count,
        "temperature": temp_value,
        "seed": seed_value,
        "max_kv_size": kv_size,
        "timeout_seconds": float(timeout),
        "launches_process": False,
    }


def _flux_mlx_direct_env(run_root: str | Path) -> dict[str, str]:
    root = validate_approved_adapter_runtime_path(
        run_root,
        label="MLX direct run root",
        operation="Model.generate",
        backend=FLUX_MLX_DIRECT_BACKEND,
        must_exist=False,
    )
    root.mkdir(parents=True, exist_ok=True)
    hf_home = root / "hf_cache"
    env = os.environ.copy()
    env.update(FLUX_MLX_DIRECT_OFFLINE_ENV)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["HF_HOME"] = str(hf_home)
    env["HF_HUB_CACHE"] = str(hf_home / "hub")
    env["TRANSFORMERS_CACHE"] = str(hf_home / "transformers")
    env["XDG_CACHE_HOME"] = str(root / "xdg_cache")
    env["TMPDIR"] = str(root / "tmp")
    env["HOME"] = str(root / "home")
    env["NO_COLOR"] = "1"
    for key in ("HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE", "XDG_CACHE_HOME", "TMPDIR", "HOME"):
        validate_approved_adapter_runtime_path(
            env[key],
            label=key,
            operation="Model.generate",
            backend=FLUX_MLX_DIRECT_BACKEND,
            must_exist=False,
        ).mkdir(parents=True, exist_ok=True)
    return env


def _flux_mlx_env_record(env: dict[str, str]) -> dict[str, str]:
    keys = (
        "HF_HUB_OFFLINE",
        "HF_DATASETS_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "TOKENIZERS_PARALLELISM",
        "HF_HUB_DISABLE_XET",
        "HF_HOME",
        "HF_HUB_CACHE",
        "TRANSFORMERS_CACHE",
        "XDG_CACHE_HOME",
        "TMPDIR",
        "HOME",
        "NO_COLOR",
    )
    return {key: env[key] for key in keys}


def _run_flux_mlx_direct_command(
    model: Model,
    request: dict[str, Any],
    *,
    run_root: str | Path = FLUX_MLX_DIRECT_DEFAULT_RUN_ROOT,
) -> dict[str, Any]:
    env = _flux_mlx_direct_env(run_root)
    root = validate_approved_adapter_runtime_path(
        run_root,
        label="MLX direct run root",
        operation="Model.generate",
        backend=model.backend,
        must_exist=True,
    )
    logs_dir = root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "flux_mlx_direct_generate_backend.log"

    started = time.perf_counter()
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    try:
        completed = subprocess.run(
            request["command"],
            cwd=_flux_repo_root(),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=float(request["timeout_seconds"]),
            check=False,
        )
        stdout = completed.stdout or ""
        returncode: int | None = completed.returncode
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "replace")
        returncode = None
        timed_out = True

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if len(stdout.encode("utf-8", errors="replace")) > FLUX_MLX_DIRECT_MAX_CAPTURE_BYTES:
        raise model._error(
            "Model.generate",
            "generation_output_too_large",
            "mlx_lm.generate output exceeded capture limit",
            details={"capture_limit_bytes": FLUX_MLX_DIRECT_MAX_CAPTURE_BYTES},
        )

    log_text = "$ " + " ".join(request["command"]) + "\n\n" + stdout
    if timed_out:
        log_text += f"\nTIMEOUT after {request['timeout_seconds']} seconds\n"
    log_path.write_text(log_text, encoding="utf-8", errors="replace")

    generated_text = stdout.strip()
    if timed_out:
        raise model._error(
            "Model.generate",
            "generation_timeout",
            f"mlx_lm.generate timed out after {request['timeout_seconds']:.1f}s",
            details={"command": request["command"], "output_excerpt": stdout[-2000:]},
        )
    if returncode != 0:
        raise model._error(
            "Model.generate",
            "generation_failed",
            "mlx_lm.generate exited with a non-zero status",
            details={
                "returncode": returncode,
                "command": request["command"],
                "output_excerpt": stdout[-2000:],
            },
        )
    if not generated_text:
        raise model._error(
            "Model.generate",
            "empty_generation",
            "mlx_lm.generate exited successfully but produced no generated text",
            details={"command": request["command"]},
        )

    model_bytes = sum(path.stat().st_size for path in Path(request["base_model_path"]).rglob("*.safetensors"))
    adapter_bytes = Path(request["adapter_path"]).stat().st_size
    stdout_sha = hashlib.sha256(stdout.encode("utf-8")).hexdigest()
    generated_sha = hashlib.sha256(generated_text.encode("utf-8")).hexdigest()
    metrics = {
        "elapsed_ms": _non_negative_ms("elapsed_ms", elapsed_ms),
        "wall_ms": _non_negative_ms("wall_ms", elapsed_ms),
        "first_token_ms": _non_negative_ms("first_token_ms", elapsed_ms),
        "generate_ms": _non_negative_ms("generate_ms", elapsed_ms),
        "max_rss_bytes": 0,
        "rss_mib": 0.0,
        "mapped_bytes": model_bytes + adapter_bytes,
        "mapped_mib": bytes_to_mib(model_bytes + adapter_bytes),
        "prompt_tps": None,
        "generation_tps": None,
        "page_faults": None,
        "swaps": None,
        "block_input_operations": None,
        "block_output_operations": None,
        "peak_memory_footprint_bytes": None,
        "output_sha256": stdout_sha,
    }
    return {
        "backend_id": request["backend_id"],
        "process_backend": True,
        "native_generate_enabled": False,
        "python": request["python"],
        "command": request["command"],
        "environment": _flux_mlx_env_record(env),
        "base_model_path": request["base_model_path"],
        "adapter_dir": request["adapter_dir"],
        "adapter_path": request["adapter_path"],
        "adapter_config_path": request["adapter_config_path"],
        "adapter_id": request["adapter_id"],
        "lora_scale": request["lora_scale"],
        "returncode": returncode,
        "timed_out": timed_out,
        "max_tokens": request["max_tokens"],
        "temperature": request["temperature"],
        "seed": request["seed"],
        "max_kv_size": request["max_kv_size"],
        "timeout_seconds": request["timeout_seconds"],
        "generated_text": generated_text,
        "generated_text_sha256": generated_sha,
        "generated_text_chars": len(generated_text),
        "metrics": metrics,
        "log_file": str(log_path),
        "log_sha256": sha256_file(log_path),
        "stdout_excerpt": stdout[-2000:],
        "started_at": started_at,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "bounded_generation": {
            "max_tokens": request["max_tokens"],
            "temperature": request["temperature"],
            "seed": request["seed"],
            "max_kv_size": request["max_kv_size"],
        },
    }


def run_flux_mlx_direct_generate(
    model: Model,
    *,
    prompt: str,
    max_tokens: int,
    timeout: float = LLAMACPP_CLI_DEFAULT_TIMEOUT_S,
    temperature: float = 0.0,
    seed: int = FLUX_MLX_DIRECT_DEFAULT_SEED,
    max_kv_size: int = FLUX_MLX_DIRECT_DEFAULT_MAX_KV_SIZE,
) -> dict[str, Any]:
    if model.backend != FLUX_MLX_DIRECT_BACKEND:
        raise model._error(
            "Model.generate",
            "invalid_request",
            "MLX direct generation requires backend=flux-mlx-direct",
            details={"backend": model.backend},
        )
    request = build_flux_mlx_direct_command(
        model,
        prompt=prompt,
        max_tokens=max_tokens,
        timeout=timeout,
        temperature=temperature,
        seed=seed,
        max_kv_size=max_kv_size,
    )
    detail = _run_flux_mlx_direct_command(model, request)
    response = {
        "ok": True,
        "operation": "Model.generate",
        "backend": model.backend,
        "base_model_id": model.base_model_id,
        "prompt_hash": prompt_sha256(prompt),
        "max_tokens": max_tokens,
        "attached_adapters": model._attached_runtime_json(),
        "text": detail["generated_text"],
        "mlx_lm": detail,
    }
    validate_runtime_generate_response(response)
    return response


def validate_runtime_error_response(response: dict[str, Any]) -> None:
    missing = sorted(set(RUNTIME_ERROR_RESPONSE_FIELDS) - set(response))
    if missing:
        raise ValueError(f"runtime error response missing field: {missing[0]}")
    extra = sorted(set(response) - set(RUNTIME_ERROR_RESPONSE_FIELDS))
    if extra:
        raise ValueError(f"runtime error response has unexpected field: {extra[0]}")
    if response["ok"] is not False:
        raise ValueError("runtime error response ok must be false")
    for field in ("operation", "backend"):
        if not isinstance(response[field], str) or not response[field]:
            raise ValueError(f"runtime error response {field} must be a non-empty string")

    error = response["error"]
    if not isinstance(error, dict):
        raise ValueError("runtime error response error must be an object")
    missing_error = sorted(set(RUNTIME_ERROR_OBJECT_FIELDS) - set(error))
    if missing_error:
        raise ValueError(f"runtime error response error missing field: {missing_error[0]}")
    extra_error = sorted(set(error) - set(RUNTIME_ERROR_OBJECT_FIELDS))
    if extra_error:
        raise ValueError(f"runtime error response error has unexpected field: {extra_error[0]}")
    for field in ("code", "message"):
        if not isinstance(error[field], str) or not error[field]:
            raise ValueError(f"runtime error response error.{field} must be non-empty")
    if not isinstance(error["retryable"], bool):
        raise ValueError("runtime error response error.retryable must be boolean")
    if not isinstance(error["details"], dict):
        raise ValueError("runtime error response error.details must be an object")


def validate_runtime_success_response(response: dict[str, Any]) -> None:
    missing = sorted(set(RUNTIME_SUCCESS_RESPONSE_FIELDS) - set(response))
    if missing:
        raise ValueError(f"runtime success response missing field: {missing[0]}")
    extra = sorted(set(response) - set(RUNTIME_SUCCESS_RESPONSE_FIELDS))
    if extra:
        raise ValueError(f"runtime success response has unexpected field: {extra[0]}")
    if response["ok"] is not True:
        raise ValueError("runtime success response ok must be true")
    for field in ("operation", "backend", "base_model_id"):
        if not isinstance(response[field], str) or not response[field]:
            raise ValueError(f"runtime success response {field} must be a non-empty string")
    _validate_runtime_attached_adapters(response["attached_adapters"])


def validate_runtime_generate_response(response: dict[str, Any]) -> None:
    missing = sorted(set(RUNTIME_GENERATE_RESPONSE_FIELDS) - set(response))
    if missing:
        raise ValueError(f"runtime generate response missing field: {missing[0]}")
    allowed = set(RUNTIME_GENERATE_RESPONSE_FIELDS) | set(RUNTIME_GENERATE_RESPONSE_OPTIONAL_FIELDS)
    extra = sorted(set(response) - allowed)
    if extra:
        raise ValueError(f"runtime generate response has unexpected field: {extra[0]}")
    if response["ok"] is not True:
        raise ValueError("runtime generate response ok must be true")
    for field in ("operation", "backend", "base_model_id", "prompt_hash", "text"):
        if not isinstance(response[field], str) or not response[field]:
            raise ValueError(f"runtime generate response {field} must be a non-empty string")
    if not re.fullmatch(r"[a-f0-9]{64}", response["prompt_hash"]):
        raise ValueError("runtime generate response prompt_hash must be a 64-char sha256 hex string")
    if (
        not isinstance(response["max_tokens"], int)
        or isinstance(response["max_tokens"], bool)
        or response["max_tokens"] <= 0
    ):
            raise ValueError("runtime generate response max_tokens must be a positive integer")
    _validate_runtime_attached_adapters(response["attached_adapters"])
    if "llama_cpp_cli" in response:
        _validate_runtime_llamacpp_cli_generate_detail(response["llama_cpp_cli"])
    if "llama_cpp_c_api" in response:
        _validate_runtime_llamacpp_c_api_generate_detail(response["llama_cpp_c_api"])
    if "mlx_lm" in response:
        _validate_runtime_mlx_lm_generate_detail(response["mlx_lm"])


def _validate_runtime_llamacpp_cli_generate_detail(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("runtime generate llama_cpp_cli must be an object")
    required = {
        "llama_cli_path",
        "command",
        "timed_command",
        "environment",
        "base_model_path",
        "lora_path",
        "adapter_id",
        "lora_scale",
        "returncode",
        "metrics",
        "output_excerpt",
    }
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"runtime generate llama_cpp_cli missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"runtime generate llama_cpp_cli has unexpected field: {extra[0]}")
    for field in ("llama_cli_path", "base_model_path", "lora_path", "adapter_id"):
        if not isinstance(value[field], str) or not value[field]:
            raise ValueError(f"runtime generate llama_cpp_cli.{field} must be non-empty")
    for field in ("command", "timed_command"):
        command = value[field]
        if not isinstance(command, list) or not command:
            raise ValueError(f"runtime generate llama_cpp_cli.{field} must be a non-empty array")
        if not all(isinstance(item, str) and item for item in command):
            raise ValueError(f"runtime generate llama_cpp_cli.{field} items must be non-empty strings")
    if value["returncode"] != 0:
        raise ValueError("runtime generate llama_cpp_cli.returncode must be 0")
    if not isinstance(value["lora_scale"], (int, float)) or isinstance(value["lora_scale"], bool):
        raise ValueError("runtime generate llama_cpp_cli.lora_scale must be numeric")
    if value["lora_scale"] <= 0:
        raise ValueError("runtime generate llama_cpp_cli.lora_scale must be positive")
    if not isinstance(value["output_excerpt"], str):
        raise ValueError("runtime generate llama_cpp_cli.output_excerpt must be a string")

    environment = value["environment"]
    if not isinstance(environment, dict):
        raise ValueError("runtime generate llama_cpp_cli.environment must be an object")
    missing_env = sorted({"LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"} - set(environment))
    if missing_env:
        raise ValueError(f"runtime generate llama_cpp_cli.environment missing field: {missing_env[0]}")
    extra_env = sorted(set(environment) - {"LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"})
    if extra_env:
        raise ValueError(f"runtime generate llama_cpp_cli.environment has unexpected field: {extra_env[0]}")
    for field in ("LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"):
        if not isinstance(environment[field], str) or not environment[field]:
            raise ValueError(f"runtime generate llama_cpp_cli.environment.{field} must be non-empty")

    metrics = value["metrics"]
    if not isinstance(metrics, dict):
        raise ValueError("runtime generate llama_cpp_cli.metrics must be an object")
    required_metrics = {
        "elapsed_ms",
        "wall_ms",
        "first_token_ms",
        "generate_ms",
        "max_rss_bytes",
        "rss_mib",
        "mapped_bytes",
        "mapped_mib",
        "prompt_tps",
        "generation_tps",
        "page_faults",
        "swaps",
        "block_input_operations",
        "block_output_operations",
        "peak_memory_footprint_bytes",
        "output_sha256",
    }
    missing_metrics = sorted(required_metrics - set(metrics))
    if missing_metrics:
        raise ValueError(f"runtime generate llama_cpp_cli.metrics missing field: {missing_metrics[0]}")
    extra_metrics = sorted(set(metrics) - required_metrics)
    if extra_metrics:
        raise ValueError(f"runtime generate llama_cpp_cli.metrics has unexpected field: {extra_metrics[0]}")
    for field in ("elapsed_ms", "wall_ms", "first_token_ms", "generate_ms", "rss_mib", "mapped_mib"):
        if not isinstance(metrics[field], (int, float)) or isinstance(metrics[field], bool):
            raise ValueError(f"runtime generate llama_cpp_cli.metrics.{field} must be numeric")
        if metrics[field] < 0:
            raise ValueError(f"runtime generate llama_cpp_cli.metrics.{field} must be non-negative")
    for field in ("max_rss_bytes", "mapped_bytes"):
        if not isinstance(metrics[field], int) or isinstance(metrics[field], bool):
            raise ValueError(f"runtime generate llama_cpp_cli.metrics.{field} must be an integer")
        if metrics[field] < 0:
            raise ValueError(f"runtime generate llama_cpp_cli.metrics.{field} must be non-negative")
    if not isinstance(metrics["output_sha256"], str) or not re.fullmatch(
        r"[a-f0-9]{64}",
        metrics["output_sha256"],
    ):
        raise ValueError("runtime generate llama_cpp_cli.metrics.output_sha256 must be a sha256 hex string")


def _validate_runtime_llamacpp_c_api_generate_detail(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("runtime generate llama_cpp_c_api must be an object")
    required = {
        "native_generate_enabled",
        "attach_detach_capable",
        "fallback_backend",
        "fallback_reason",
        "native_command",
        "source",
        "base_model_path",
        "lora_path",
        "adapter_id",
        "lora_scale",
        "model_use_mmap",
        "model_use_mlock",
        "model_n_gpu_layers",
        "returncode",
        "tokenizer",
        "prompt_decode",
        "sampler",
        "generated_token_decode",
        "prompt_token_count",
        "generated_tokens",
        "generated_decode_count",
        "generated_token_ids",
        "generated_text",
        "generated_text_hex",
        "generated_text_sha256",
        "generated_text_preview",
        "generated_text_truncated",
        "stopped_on_eog",
        "metrics",
        "cleanup_order",
        "stdout_excerpt",
        "stderr_excerpt",
        "build_metadata",
    }
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"runtime generate llama_cpp_c_api missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"runtime generate llama_cpp_c_api has unexpected field: {extra[0]}")
    if value["native_generate_enabled"] is not True:
        raise ValueError("runtime generate llama_cpp_c_api.native_generate_enabled must be true")
    if value["attach_detach_capable"] is not True:
        raise ValueError("runtime generate llama_cpp_c_api.attach_detach_capable must be true")
    if value["fallback_backend"] is not None:
        raise ValueError("runtime generate llama_cpp_c_api.fallback_backend must be null")
    if value["fallback_reason"] is not None:
        raise ValueError("runtime generate llama_cpp_c_api.fallback_reason must be null")
    if "fallback_generate" in value:
        raise ValueError("runtime generate llama_cpp_c_api must not include fallback_generate")
    command = value["native_command"]
    if not isinstance(command, list) or not command:
        raise ValueError("runtime generate llama_cpp_c_api.native_command must be a non-empty array")
    if not all(isinstance(item, str) and item for item in command):
        raise ValueError("runtime generate llama_cpp_c_api.native_command items must be non-empty strings")
    if any("llama-cli" in item for item in command):
        raise ValueError("runtime generate llama_cpp_c_api.native_command must not call llama-cli")
    for field in ("source", "base_model_path", "lora_path", "adapter_id", "tokenizer", "prompt_decode", "sampler", "generated_token_decode"):
        if not isinstance(value[field], str) or not value[field]:
            raise ValueError(f"runtime generate llama_cpp_c_api.{field} must be non-empty")
    if value["returncode"] != 0:
        raise ValueError("runtime generate llama_cpp_c_api.returncode must be 0")
    if not isinstance(value["lora_scale"], (int, float)) or isinstance(value["lora_scale"], bool) or value["lora_scale"] <= 0:
        raise ValueError("runtime generate llama_cpp_c_api.lora_scale must be positive")
    for field in ("model_use_mmap", "model_use_mlock"):
        if not isinstance(value[field], bool):
            raise ValueError(f"runtime generate llama_cpp_c_api.{field} must be boolean")
    if value["model_use_mmap"] is not True:
        raise ValueError("runtime generate llama_cpp_c_api.model_use_mmap must be true")
    if value["model_use_mlock"] is not False:
        raise ValueError("runtime generate llama_cpp_c_api.model_use_mlock must be false")
    if not isinstance(value["model_n_gpu_layers"], int) or isinstance(value["model_n_gpu_layers"], bool):
        raise ValueError("runtime generate llama_cpp_c_api.model_n_gpu_layers must be an integer")
    if value["model_n_gpu_layers"] != 0:
        raise ValueError("runtime generate llama_cpp_c_api.model_n_gpu_layers must be 0")
    for field in ("prompt_token_count", "generated_tokens", "generated_decode_count"):
        if not isinstance(value[field], int) or isinstance(value[field], bool) or value[field] <= 0:
            raise ValueError(f"runtime generate llama_cpp_c_api.{field} must be a positive integer")
    if value["generated_tokens"] > 8:
        raise ValueError("runtime generate llama_cpp_c_api.generated_tokens must be <= 8")
    token_ids = value["generated_token_ids"]
    if not isinstance(token_ids, list) or len(token_ids) != value["generated_tokens"]:
        raise ValueError("runtime generate llama_cpp_c_api.generated_token_ids length mismatch")
    if not all(isinstance(token_id, int) and token_id >= 0 for token_id in token_ids):
        raise ValueError("runtime generate llama_cpp_c_api.generated_token_ids must be non-negative integers")
    if not isinstance(value["generated_text"], str) or not value["generated_text"]:
        raise ValueError("runtime generate llama_cpp_c_api.generated_text must be non-empty")
    if not isinstance(value["generated_text_hex"], str):
        raise ValueError("runtime generate llama_cpp_c_api.generated_text_hex must be a string")
    if _native_text_from_hex(value["generated_text_hex"]) != value["generated_text"]:
        raise ValueError("runtime generate llama_cpp_c_api.generated_text_hex mismatch")
    if not isinstance(value["generated_text_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["generated_text_sha256"]):
        raise ValueError("runtime generate llama_cpp_c_api.generated_text_sha256 must be a sha256 hex string")
    for field in ("generated_text_preview", "stdout_excerpt", "stderr_excerpt"):
        if not isinstance(value[field], str):
            raise ValueError(f"runtime generate llama_cpp_c_api.{field} must be a string")
    for field in ("generated_text_truncated", "stopped_on_eog"):
        if not isinstance(value[field], bool):
            raise ValueError(f"runtime generate llama_cpp_c_api.{field} must be boolean")
    cleanup_order = value["cleanup_order"]
    if not isinstance(cleanup_order, list) or not all(isinstance(item, str) and item for item in cleanup_order):
        raise ValueError("runtime generate llama_cpp_c_api.cleanup_order must be a non-empty string array")

    metrics = value["metrics"]
    if not isinstance(metrics, dict):
        raise ValueError("runtime generate llama_cpp_c_api.metrics must be an object")
    required_metrics = {
        "elapsed_ms",
        "wall_ms",
        "first_token_ms",
        "generate_ms",
        "max_rss_bytes",
        "rss_mib",
        "mapped_bytes",
        "mapped_mib",
        "prompt_tps",
        "generation_tps",
        "page_faults",
        "swaps",
        "block_input_operations",
        "block_output_operations",
        "peak_memory_footprint_bytes",
        "output_sha256",
        "prompt_decode_ms",
        "generated_decode_ms",
        "sampling_ms",
    }
    missing_metrics = sorted(required_metrics - set(metrics))
    if missing_metrics:
        raise ValueError(f"runtime generate llama_cpp_c_api.metrics missing field: {missing_metrics[0]}")
    extra_metrics = sorted(set(metrics) - required_metrics)
    if extra_metrics:
        raise ValueError(f"runtime generate llama_cpp_c_api.metrics has unexpected field: {extra_metrics[0]}")
    for field in ("elapsed_ms", "wall_ms", "first_token_ms", "generate_ms", "rss_mib", "mapped_mib", "prompt_decode_ms", "generated_decode_ms", "sampling_ms"):
        if not isinstance(metrics[field], (int, float)) or isinstance(metrics[field], bool) or metrics[field] < 0:
            raise ValueError(f"runtime generate llama_cpp_c_api.metrics.{field} must be non-negative numeric")
    for field in ("max_rss_bytes", "mapped_bytes"):
        if not isinstance(metrics[field], int) or isinstance(metrics[field], bool) or metrics[field] < 0:
            raise ValueError(f"runtime generate llama_cpp_c_api.metrics.{field} must be a non-negative integer")
    if not isinstance(metrics["output_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", metrics["output_sha256"]):
        raise ValueError("runtime generate llama_cpp_c_api.metrics.output_sha256 must be a sha256 hex string")
    build_metadata = value["build_metadata"]
    if not isinstance(build_metadata, dict):
        raise ValueError("runtime generate llama_cpp_c_api.build_metadata must be an object")
    for field in ("cc", "pkg_config_modules", "pkg_config_cflags_libs", "llama_pkg_config_version", "ggml_pkg_config_version"):
        if not isinstance(build_metadata.get(field), str) or not build_metadata[field]:
            raise ValueError(f"runtime generate llama_cpp_c_api.build_metadata.{field} must be non-empty")


def _validate_runtime_mlx_lm_generate_detail(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("runtime generate mlx_lm must be an object")
    required = {
        "backend_id",
        "process_backend",
        "native_generate_enabled",
        "python",
        "command",
        "environment",
        "base_model_path",
        "adapter_dir",
        "adapter_path",
        "adapter_config_path",
        "adapter_id",
        "lora_scale",
        "returncode",
        "timed_out",
        "max_tokens",
        "temperature",
        "seed",
        "max_kv_size",
        "timeout_seconds",
        "generated_text",
        "generated_text_sha256",
        "generated_text_chars",
        "metrics",
        "log_file",
        "log_sha256",
        "stdout_excerpt",
        "started_at",
        "finished_at",
        "bounded_generation",
    }
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"runtime generate mlx_lm missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"runtime generate mlx_lm has unexpected field: {extra[0]}")
    if value["backend_id"] != "mlx_lm.generate":
        raise ValueError("runtime generate mlx_lm.backend_id must be mlx_lm.generate")
    if value["process_backend"] is not True:
        raise ValueError("runtime generate mlx_lm.process_backend must be true")
    if value["native_generate_enabled"] is not False:
        raise ValueError("runtime generate mlx_lm.native_generate_enabled must be false")
    for field in ("python", "base_model_path", "adapter_dir", "adapter_path", "adapter_config_path", "adapter_id", "log_file"):
        if not isinstance(value[field], str) or not value[field]:
            raise ValueError(f"runtime generate mlx_lm.{field} must be non-empty")
    command = value["command"]
    if not isinstance(command, list) or not command:
        raise ValueError("runtime generate mlx_lm.command must be a non-empty array")
    if not all(isinstance(item, str) and item for item in command):
        raise ValueError("runtime generate mlx_lm.command items must be non-empty strings")
    if command[:4] != [value["python"], "-m", "mlx_lm", "generate"]:
        raise ValueError("runtime generate mlx_lm.command must call mlx_lm.generate")
    for flag, expected in (
        ("--max-tokens", str(value["max_tokens"])),
        ("--temp", str(value["temperature"])),
        ("--seed", str(value["seed"])),
        ("--max-kv-size", str(value["max_kv_size"])),
    ):
        try:
            actual = command[command.index(flag) + 1]
        except (ValueError, IndexError) as exc:
            raise ValueError(f"runtime generate mlx_lm.command missing {flag}") from exc
        if actual != expected:
            raise ValueError(f"runtime generate mlx_lm.command {flag} mismatch")
    if "--train" in command or "--prompt-cache-file" in command:
        raise ValueError("runtime generate mlx_lm.command must not train or write prompt cache")
    if value["returncode"] != 0:
        raise ValueError("runtime generate mlx_lm.returncode must be 0")
    if value["timed_out"] is not False:
        raise ValueError("runtime generate mlx_lm.timed_out must be false")
    if not isinstance(value["lora_scale"], (int, float)) or isinstance(value["lora_scale"], bool) or value["lora_scale"] <= 0:
        raise ValueError("runtime generate mlx_lm.lora_scale must be positive")
    if not isinstance(value["max_tokens"], int) or isinstance(value["max_tokens"], bool) or value["max_tokens"] <= 0:
        raise ValueError("runtime generate mlx_lm.max_tokens must be a positive integer")
    if value["max_tokens"] > FLUX_MLX_DIRECT_DEFAULT_MAX_TOKENS:
        raise ValueError("runtime generate mlx_lm.max_tokens must be <= 8")
    if str(value["temperature"]) != FLUX_MLX_DIRECT_DEFAULT_TEMP:
        raise ValueError("runtime generate mlx_lm.temperature must be 0")
    if value["seed"] != FLUX_MLX_DIRECT_DEFAULT_SEED:
        raise ValueError("runtime generate mlx_lm.seed must be 1")
    if value["max_kv_size"] != FLUX_MLX_DIRECT_DEFAULT_MAX_KV_SIZE:
        raise ValueError("runtime generate mlx_lm.max_kv_size must be 128")
    if not isinstance(value["generated_text"], str) or not value["generated_text"]:
        raise ValueError("runtime generate mlx_lm.generated_text must be non-empty")
    if not isinstance(value["generated_text_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["generated_text_sha256"]):
        raise ValueError("runtime generate mlx_lm.generated_text_sha256 must be a sha256 hex string")
    if hashlib.sha256(value["generated_text"].encode("utf-8")).hexdigest() != value["generated_text_sha256"]:
        raise ValueError("runtime generate mlx_lm.generated_text_sha256 mismatch")
    if value["generated_text_chars"] != len(value["generated_text"]):
        raise ValueError("runtime generate mlx_lm.generated_text_chars mismatch")

    environment = value["environment"]
    if not isinstance(environment, dict):
        raise ValueError("runtime generate mlx_lm.environment must be an object")
    required_env = {
        "HF_HUB_OFFLINE",
        "HF_DATASETS_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "TOKENIZERS_PARALLELISM",
        "HF_HUB_DISABLE_XET",
        "HF_HOME",
        "HF_HUB_CACHE",
        "TRANSFORMERS_CACHE",
        "XDG_CACHE_HOME",
        "TMPDIR",
        "HOME",
        "NO_COLOR",
    }
    missing_env = sorted(required_env - set(environment))
    if missing_env:
        raise ValueError(f"runtime generate mlx_lm.environment missing field: {missing_env[0]}")
    for key in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if environment[key] != "1":
            raise ValueError(f"runtime generate mlx_lm.environment.{key} must be 1")

    metrics = value["metrics"]
    if not isinstance(metrics, dict):
        raise ValueError("runtime generate mlx_lm.metrics must be an object")
    required_metrics = {
        "elapsed_ms",
        "wall_ms",
        "first_token_ms",
        "generate_ms",
        "max_rss_bytes",
        "rss_mib",
        "mapped_bytes",
        "mapped_mib",
        "prompt_tps",
        "generation_tps",
        "page_faults",
        "swaps",
        "block_input_operations",
        "block_output_operations",
        "peak_memory_footprint_bytes",
        "output_sha256",
    }
    missing_metrics = sorted(required_metrics - set(metrics))
    if missing_metrics:
        raise ValueError(f"runtime generate mlx_lm.metrics missing field: {missing_metrics[0]}")
    extra_metrics = sorted(set(metrics) - required_metrics)
    if extra_metrics:
        raise ValueError(f"runtime generate mlx_lm.metrics has unexpected field: {extra_metrics[0]}")
    for field in ("elapsed_ms", "wall_ms", "first_token_ms", "generate_ms", "rss_mib", "mapped_mib"):
        if not isinstance(metrics[field], (int, float)) or isinstance(metrics[field], bool) or metrics[field] < 0:
            raise ValueError(f"runtime generate mlx_lm.metrics.{field} must be non-negative numeric")
    for field in ("max_rss_bytes", "mapped_bytes"):
        if not isinstance(metrics[field], int) or isinstance(metrics[field], bool) or metrics[field] < 0:
            raise ValueError(f"runtime generate mlx_lm.metrics.{field} must be a non-negative integer")
    if not isinstance(metrics["output_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", metrics["output_sha256"]):
        raise ValueError("runtime generate mlx_lm.metrics.output_sha256 must be a sha256 hex string")

    bounded = value["bounded_generation"]
    if bounded != {
        "max_tokens": value["max_tokens"],
        "temperature": value["temperature"],
        "seed": value["seed"],
        "max_kv_size": value["max_kv_size"],
    }:
        raise ValueError("runtime generate mlx_lm.bounded_generation mismatch")


def _validate_runtime_attached_adapters(value: Any) -> None:
    if not isinstance(value, list):
        raise ValueError("runtime attached_adapters must be an array")
    seen: set[str] = set()
    required = {
        "adapter_id",
        "base_model_id",
        "domain",
        "dtype",
        "rank",
        "scale",
        "status",
    }
    optional = {"runtime_bridge"}
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"runtime attached_adapters[{index}] must be an object")
        missing = sorted(required - set(item))
        if missing:
            raise ValueError(f"runtime attached_adapters[{index}] missing field: {missing[0]}")
        extra = sorted(set(item) - required - optional)
        if extra:
            raise ValueError(
                f"runtime attached_adapters[{index}] has unexpected field: {extra[0]}"
            )
        adapter_id = item["adapter_id"]
        if not isinstance(adapter_id, str) or not adapter_id:
            raise ValueError(f"runtime attached_adapters[{index}].adapter_id must be non-empty")
        if adapter_id in seen:
            raise ValueError(f"runtime attached_adapters[{index}] duplicate adapter_id")
        seen.add(adapter_id)
        for field in ("base_model_id", "domain", "dtype", "status"):
            if not isinstance(item[field], str) or not item[field]:
                raise ValueError(f"runtime attached_adapters[{index}].{field} must be non-empty")
        if not isinstance(item["rank"], int) or isinstance(item["rank"], bool) or item["rank"] < 0:
            raise ValueError(f"runtime attached_adapters[{index}].rank must be non-negative")
        if not isinstance(item["scale"], (int, float)) or isinstance(item["scale"], bool):
            raise ValueError(f"runtime attached_adapters[{index}].scale must be numeric")
        if item["scale"] <= 0:
            raise ValueError(f"runtime attached_adapters[{index}].scale must be positive")
        if "runtime_bridge" in item:
            try:
                validate_adapter_runtime_bridge(item["runtime_bridge"])
            except ValueError as exc:
                raise ValueError(
                    f"runtime attached_adapters[{index}].runtime_bridge invalid: {exc}"
                ) from exc


class AdapterRegistry:
    """Directory-backed ADPT registry for stable/candidate/archive/deprecated adapters."""

    STATUS_DIRS = ("stable", "candidate", "archive", "deprecated")
    _STATUS_ORDER = {status: index for index, status in enumerate(STATUS_DIRS)}

    def __init__(self, root: str | Path, entries: tuple[AdapterRegistryEntry, ...]):
        self.root = Path(root)
        self.entries = entries
        self._by_id = {entry.adapter_id: entry for entry in entries}

    @classmethod
    def scan(cls, root: str | Path) -> "AdapterRegistry":
        registry_root = Path(root)
        if not registry_root.exists():
            raise ADPTParseError(f"adapter registry root not found: {registry_root}")
        if not registry_root.is_dir():
            raise ADPTParseError(f"adapter registry root is not a directory: {registry_root}")

        entries: list[AdapterRegistryEntry] = []
        seen_ids: dict[str, Path] = {}
        for status in cls.STATUS_DIRS:
            status_dir = registry_root / status
            if not status_dir.exists():
                continue
            if not status_dir.is_dir():
                raise ADPTParseError(f"adapter status path is not a directory: {status_dir}")
            for path in sorted(status_dir.glob("*.adpt")):
                package = parse_adpt(path)
                entry = cls._entry_from_package(path, status, package)
                previous = seen_ids.get(entry.adapter_id)
                if previous is not None:
                    raise ADPTParseError(
                        "duplicate adapter_id in registry: "
                        f"{entry.adapter_id} at {previous} and {path}"
                    )
                seen_ids[entry.adapter_id] = path
                entries.append(entry)

        return cls(registry_root, tuple(sorted(entries, key=cls._sort_key)))

    @classmethod
    def _entry_from_package(
        cls,
        path: Path,
        status_dir: str,
        package: ADPTPackage,
    ) -> AdapterRegistryEntry:
        metadata = package.metadata
        status = metadata["status"]
        if status not in cls._STATUS_ORDER:
            raise ADPTParseError(f"unsupported adapter status in registry: {status}")
        if status != status_dir:
            raise ADPTParseError(
                "adapter status does not match registry directory: "
                f"path={path} metadata.status={status} directory={status_dir}"
            )

        return AdapterRegistryEntry(
            path=path,
            adapter_id=metadata["adapter_id"],
            domain=metadata["domain"],
            status=status,
            base_model_id=metadata["base"],
            version=metadata["version"],
            valid_from=metadata["valid_from"],
            rank=package.header.rank,
            dtype=package.header.dtype,
            metadata=dict(metadata),
            package=package,
        )

    @classmethod
    def _sort_key(cls, entry: AdapterRegistryEntry) -> tuple[int, str, str, str, str]:
        return (
            cls._STATUS_ORDER[entry.status],
            entry.domain,
            entry.base_model_id,
            entry.version,
            entry.adapter_id,
        )

    def get(self, adapter_id: str) -> AdapterRegistryEntry:
        try:
            return self._by_id[adapter_id]
        except KeyError as exc:
            raise ADPTParseError(f"adapter_id not found in registry: {adapter_id}") from exc

    def query(
        self,
        *,
        domain: str | None = None,
        status: str | None = None,
        base_model_id: str | None = None,
        version: str | None = None,
    ) -> tuple[AdapterRegistryEntry, ...]:
        entries = self.entries
        if domain is not None:
            entries = tuple(entry for entry in entries if entry.domain == domain)
        if status is not None:
            entries = tuple(entry for entry in entries if entry.status == status)
        if base_model_id is not None:
            entries = tuple(entry for entry in entries if entry.base_model_id == base_model_id)
        if version is not None:
            entries = tuple(entry for entry in entries if entry.version == version)
        return entries

    def latest_stable(
        self,
        domain: str,
        base_model_id: str,
        *,
        as_of: str | date | datetime | None = None,
    ) -> AdapterRegistryEntry:
        as_of_date = _coerce_as_of_date(as_of)
        candidates = [
            entry
            for entry in self.entries
            if entry.domain == domain
            and entry.base_model_id == base_model_id
            and entry.status == "stable"
            and parse_adpt_valid_from(entry.valid_from) <= as_of_date
        ]
        if not candidates:
            raise ADPTParseError(
                "latest stable adapter not found: "
                f"domain={domain} base_model_id={base_model_id} as_of={as_of_date.isoformat()}"
            )
        return max(
            candidates,
            key=lambda entry: (
                adpt_version_key(entry.version),
                parse_adpt_valid_from(entry.valid_from),
                entry.adapter_id,
            ),
        )

    def latestStable(
        self,
        domain: str,
        base_model_id: str,
        *,
        as_of: str | date | datetime | None = None,
    ) -> AdapterRegistryEntry:
        return self.latest_stable(domain, base_model_id, as_of=as_of)


class KeywordRouter:
    """Deterministic keyword router for ADPT registry smoke tests."""

    def __init__(
        self,
        registry: AdapterRegistry,
        *,
        base_model_id: str,
        rules: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = ROUTER_V0_KEYWORD_RULES,
        status_boosts: dict[str, float] | None = None,
        as_of: str | date | datetime | None = None,
    ):
        self.registry = registry
        self.base_model_id = base_model_id
        self.rules = rules
        self.status_boosts = status_boosts or ROUTER_V0_STATUS_BOOSTS
        self.as_of = _coerce_as_of_date(as_of)

    def route(
        self,
        prompt: str,
        *,
        top_k: int = 3,
    ) -> tuple[RouterAdapterCandidate, ...]:
        if top_k <= 0:
            raise ValueError(f"top_k must be positive, got {top_k}")
        candidates: list[RouterAdapterCandidate] = []
        for domain_candidate in self.score_domains(prompt):
            for entry in self._registry_entries_for_domain(domain_candidate.domain):
                confidence = float(entry.metadata.get("confidence", 0.0))
                status_boost = self.status_boosts.get(entry.status, 0.0)
                score = round(domain_candidate.score + status_boost + confidence * 0.1, 6)
                rationale = (
                    *domain_candidate.rationale,
                    f"adapter={entry.adapter_id}",
                    f"status={entry.status} boost={status_boost:.2f}",
                    f"confidence={confidence:.2f}",
                )
                candidates.append(
                    RouterAdapterCandidate(
                        adapter_id=entry.adapter_id,
                        domain=entry.domain,
                        status=entry.status,
                        base_model_id=entry.base_model_id,
                        version=entry.version,
                        score=score,
                        rationale=rationale,
                    )
                )
        return tuple(sorted(candidates, key=self._candidate_sort_key)[:top_k])

    def score_domains(self, prompt: str) -> tuple[RouterDomainCandidate, ...]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")

        domain_candidates: list[RouterDomainCandidate] = []
        for domain, keyword_weights in self.rules:
            matched: list[str] = []
            score = 0.0
            for keyword, weight in keyword_weights:
                if _prompt_has_keyword(prompt, keyword):
                    matched.append(keyword)
                    score += weight
            if matched:
                rounded_score = round(score, 6)
                domain_candidates.append(
                    RouterDomainCandidate(
                        domain=domain,
                        score=rounded_score,
                        matched_keywords=tuple(matched),
                        rationale=(
                            f"domain={domain}",
                            "matched_keywords=" + ",".join(matched),
                            f"keyword_score={rounded_score:.6f}",
                        ),
                    )
                )
        return tuple(
            sorted(
                domain_candidates,
                key=lambda candidate: (-candidate.score, candidate.domain),
            )
        )

    def _registry_entries_for_domain(self, domain: str) -> tuple[AdapterRegistryEntry, ...]:
        entries = self.registry.query(domain=domain, base_model_id=self.base_model_id)
        return tuple(
            entry
            for entry in entries
            if entry.status in self.status_boosts
            and parse_adpt_valid_from(entry.valid_from) <= self.as_of
        )

    @staticmethod
    def _candidate_sort_key(
        candidate: RouterAdapterCandidate,
    ) -> tuple[float, int, tuple[tuple[int, int | str], ...], str, str]:
        version_key, _version = adpt_version_key(candidate.version)
        descending_version_key = tuple(
            (kind, -value if isinstance(value, int) else value)
            for kind, value in version_key
        )
        status_order = AdapterRegistry._STATUS_ORDER.get(candidate.status, 99)
        return (
            -candidate.score,
            status_order,
            descending_version_key,
            candidate.domain,
            candidate.adapter_id,
        )


class EmbeddingRouter:
    """Router v1 stub backed by a pluggable task embedding interface."""

    def __init__(
        self,
        registry: AdapterRegistry,
        *,
        base_model_id: str,
        embedding_backend: TaskEmbeddingBackend | None = None,
        domain_profiles: tuple[
            tuple[str, tuple[str, ...]], ...
        ] = DEFAULT_TASK_EMBEDDING_PROFILES,
        status_boosts: dict[str, float] | None = None,
        min_score: float = 0.000001,
        as_of: str | date | datetime | None = None,
    ):
        if min_score < 0:
            raise ValueError(f"min_score must be non-negative, got {min_score}")
        self.registry = registry
        self.base_model_id = base_model_id
        self.embedding_backend = embedding_backend or FakeTaskEmbeddingBackend()
        self.domain_profiles = self._validate_domain_profiles(domain_profiles)
        self.status_boosts = status_boosts or ROUTER_V0_STATUS_BOOSTS
        self.min_score = min_score
        self.as_of = _coerce_as_of_date(as_of)

    def route(
        self,
        prompt: str,
        *,
        top_k: int = 3,
    ) -> tuple[RouterAdapterCandidate, ...]:
        if top_k <= 0:
            raise ValueError(f"top_k must be positive, got {top_k}")
        candidates: list[RouterAdapterCandidate] = []
        for domain_candidate in self.score_domains(prompt):
            for entry in self._registry_entries_for_domain(domain_candidate.domain):
                confidence = float(entry.metadata.get("confidence", 0.0))
                status_boost = self.status_boosts.get(entry.status, 0.0)
                score = round(domain_candidate.score + status_boost + confidence * 0.1, 6)
                rationale = (
                    *domain_candidate.rationale,
                    f"adapter={entry.adapter_id}",
                    f"status={entry.status} boost={status_boost:.2f}",
                    f"confidence={confidence:.2f}",
                )
                candidates.append(
                    RouterAdapterCandidate(
                        adapter_id=entry.adapter_id,
                        domain=entry.domain,
                        status=entry.status,
                        base_model_id=entry.base_model_id,
                        version=entry.version,
                        score=score,
                        rationale=rationale,
                    )
                )
        return tuple(sorted(candidates, key=KeywordRouter._candidate_sort_key)[:top_k])

    def score_domains(self, prompt: str) -> tuple[RouterDomainCandidate, ...]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")

        prompt_embedding = self.embedding_backend.embed(prompt)
        domain_candidates: list[RouterDomainCandidate] = []
        for domain, profile_terms in self.domain_profiles:
            profile_text = " ".join(profile_terms)
            domain_embedding = self.embedding_backend.embed(profile_text)
            similarity = round(
                _cosine_similarity(prompt_embedding.vector, domain_embedding.vector),
                6,
            )
            if similarity < self.min_score:
                continue

            matched_terms = tuple(
                term for term in profile_terms if term in prompt_embedding.source_terms
            )
            matched_text = ",".join(matched_terms) if matched_terms else "none"
            domain_candidates.append(
                RouterDomainCandidate(
                    domain=domain,
                    score=similarity,
                    matched_keywords=matched_terms,
                    rationale=(
                        "router=v1_embedding_stub",
                        f"embedding_backend={prompt_embedding.backend}",
                        f"domain={domain}",
                        f"similarity={similarity:.6f}",
                        f"matched_terms={matched_text}",
                    ),
                )
            )
        return tuple(
            sorted(
                domain_candidates,
                key=lambda candidate: (-candidate.score, candidate.domain),
            )
        )

    def _registry_entries_for_domain(self, domain: str) -> tuple[AdapterRegistryEntry, ...]:
        entries = self.registry.query(domain=domain, base_model_id=self.base_model_id)
        return tuple(
            entry
            for entry in entries
            if entry.status in self.status_boosts
            and parse_adpt_valid_from(entry.valid_from) <= self.as_of
        )

    @staticmethod
    def _validate_domain_profiles(
        domain_profiles: tuple[tuple[str, tuple[str, ...]], ...],
    ) -> tuple[tuple[str, tuple[str, ...]], ...]:
        if not domain_profiles:
            raise ValueError("domain_profiles must be non-empty")
        normalized: list[tuple[str, tuple[str, ...]]] = []
        seen_domains: set[str] = set()
        for domain, terms in domain_profiles:
            if not isinstance(domain, str) or not domain.strip():
                raise ValueError("domain profile domain must be a non-empty string")
            if domain in seen_domains:
                raise ValueError(f"duplicate domain profile: {domain}")
            seen_domains.add(domain)
            normalized_terms = tuple(dict.fromkeys(terms))
            if not normalized_terms:
                raise ValueError(f"domain profile has no terms: {domain}")
            if any(
                not isinstance(term, str) or not term.strip()
                for term in normalized_terms
            ):
                raise ValueError(f"domain profile has an empty term: {domain}")
            normalized.append((domain, normalized_terms))
        return tuple(normalized)


def _prompt_has_keyword(prompt: str, keyword: str) -> bool:
    keyword_pattern = r"\s+".join(re.escape(part) for part in keyword.lower().split())
    return re.search(rf"(?<!\w){keyword_pattern}(?!\w)", prompt.lower()) is not None


def _cosine_similarity(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    if len(left) != len(right):
        raise ValueError(
            f"embedding dimension mismatch: left={len(left)} right={len(right)}"
        )
    dot = sum(left_value * right_value for left_value, right_value in zip(left, right))
    left_norm = sum(value * value for value in left) ** 0.5
    right_norm = sum(value * value for value in right) ** 0.5
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / (left_norm * right_norm)


def route_prompt_keywords_v0(
    registry: AdapterRegistry,
    prompt: str,
    *,
    base_model_id: str,
    top_k: int = 3,
    as_of: str | date | datetime | None = None,
) -> tuple[RouterAdapterCandidate, ...]:
    router = KeywordRouter(registry, base_model_id=base_model_id, as_of=as_of)
    return router.route(prompt, top_k=top_k)


def route_prompt_embeddings_v1(
    registry: AdapterRegistry,
    prompt: str,
    *,
    base_model_id: str,
    top_k: int = 3,
    embedding_backend: TaskEmbeddingBackend | None = None,
    as_of: str | date | datetime | None = None,
) -> tuple[RouterAdapterCandidate, ...]:
    router = EmbeddingRouter(
        registry,
        base_model_id=base_model_id,
        embedding_backend=embedding_backend,
        as_of=as_of,
    )
    return router.route(prompt, top_k=top_k)


def router_v0_json(candidates: tuple[RouterAdapterCandidate, ...]) -> str:
    return json.dumps(
        [candidate.to_json() for candidate in candidates],
        indent=2,
        sort_keys=True,
    ) + "\n"


def router_v1_json(candidates: tuple[RouterAdapterCandidate, ...]) -> str:
    return json.dumps(
        [candidate.to_json() for candidate in candidates],
        indent=2,
        sort_keys=True,
    ) + "\n"


def align(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def _section(data: bytes, start: int, length: int, name: str) -> bytes:
    end = start + length
    if start < 0 or length < 0 or end < start or end > len(data):
        raise ADPTParseError(
            f"{name} range outside file: offset={start} length={length} file_size={len(data)}"
        )
    return data[start:end]


def _sha256_with_zeroed_checksum(data: bytes | mmap.mmap) -> bytes:
    digest = hashlib.sha256()
    view = memoryview(data)
    try:
        digest.update(view[:CHECKSUM_OFFSET])
        digest.update(b"\x00" * CHECKSUM_LEN)
        digest.update(view[CHECKSUM_OFFSET + CHECKSUM_LEN :])
        return digest.digest()
    finally:
        view.release()


def _load_json_object(raw: bytes, name: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ADPTParseError(f"invalid {name} JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ADPTParseError(f"invalid {name} JSON: expected object")
    return value


def _load_json_array(raw: bytes, name: str) -> list[Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ADPTParseError(f"invalid {name} JSON: {exc}") from exc
    if not isinstance(value, list):
        raise ADPTParseError(f"invalid {name} JSON: expected array")
    return value


def _parse_header(data: bytes) -> ADPTHeader:
    if len(data) < HEADER_LEN:
        raise ADPTParseError(
            f"truncated file: expected at least {HEADER_LEN}-byte header, got {len(data)}"
        )

    try:
        return ADPTHeader(*HEADER_STRUCT.unpack(data[:HEADER_LEN]))
    except struct.error as exc:
        raise ADPTParseError(f"truncated file: cannot unpack ADPT header: {exc}") from exc


def _validate_header(header: ADPTHeader, file_size: int) -> None:
    if header.magic != MAGIC:
        raise ADPTParseError(f"bad magic: {header.magic!r}")
    if header.version != VERSION:
        raise ADPTParseError(f"unsupported version: {header.version}")
    if header.header_len != HEADER_LEN:
        raise ADPTParseError(f"invalid header_len: expected {HEADER_LEN}, got {header.header_len}")
    if header.header_len % 64 != 0:
        raise ADPTParseError(f"invalid header_len alignment: {header.header_len}")
    if header.flags != 0:
        raise ADPTParseError(f"unsupported flags: 0x{header.flags:08x}")
    if header.reserved != b"\x00" * RESERVED_LEN:
        raise ADPTParseError("reserved bytes must be zero")
    if header.metadata_len == 0:
        raise ADPTParseError("invalid metadata length: must be non-zero")
    if header.tensor_index_len == 0:
        raise ADPTParseError("invalid tensor index length: must be non-zero")
    if header.dtype_code not in DTYPE_CODES:
        raise ADPTParseError(f"unsupported dtype code: {header.dtype_code}")
    if header.metadata_offset != header.header_len:
        raise ADPTParseError(
            "invalid metadata offset: "
            f"expected {header.header_len}, got {header.metadata_offset}"
        )
    if header.metadata_offset % 64 != 0:
        raise ADPTParseError(f"invalid metadata alignment: {header.metadata_offset}")

    expected_tensor_index_offset = align(header.metadata_offset + header.metadata_len, 8)
    if header.tensor_index_offset != expected_tensor_index_offset:
        raise ADPTParseError(
            "invalid tensor index offset: "
            f"expected {expected_tensor_index_offset}, got {header.tensor_index_offset}"
        )
    if header.tensor_index_offset % 8 != 0:
        raise ADPTParseError(f"invalid tensor index alignment: {header.tensor_index_offset}")

    expected_tensor_data_offset = align(header.tensor_index_offset + header.tensor_index_len, 64)
    if header.tensor_data_offset != expected_tensor_data_offset:
        raise ADPTParseError(
            "invalid tensor data offset: "
            f"expected {expected_tensor_data_offset}, got {header.tensor_data_offset}"
        )
    if header.tensor_data_offset % 64 != 0:
        raise ADPTParseError(f"invalid tensor data alignment: {header.tensor_data_offset}")

    expected_file_size = header.tensor_data_offset + header.tensor_data_len
    if expected_file_size != file_size:
        raise ADPTParseError(
            f"invalid file size: expected {expected_file_size}, got {file_size}"
        )


def _validate_padding(data: bytes, header: ADPTHeader) -> None:
    metadata_padding = data[
        header.metadata_offset + header.metadata_len : header.tensor_index_offset
    ]
    if any(metadata_padding):
        raise ADPTParseError("metadata padding must be zero-filled")

    index_padding = data[
        header.tensor_index_offset + header.tensor_index_len : header.tensor_data_offset
    ]
    if any(index_padding):
        raise ADPTParseError("tensor index padding must be zero-filled")


def _validate_metadata(header: ADPTHeader, metadata: dict[str, Any]) -> None:
    missing = sorted(REQUIRED_METADATA_FIELDS - set(metadata))
    if missing:
        raise ADPTParseError(f"metadata missing required field: {missing[0]}")

    expected_lengths = {
        "adapter_id": header.adapter_id_len,
        "domain": header.domain_len,
        "base": header.base_model_id_len,
    }
    for key, expected_len in expected_lengths.items():
        value = metadata[key]
        if not isinstance(value, str):
            raise ADPTParseError(f"metadata.{key} must be a string")
        actual_len = len(value.encode("utf-8"))
        if actual_len != expected_len:
            raise ADPTParseError(
                f"metadata.{key} length mismatch: expected {expected_len}, got {actual_len}"
            )

    if metadata["rank"] != header.rank:
        raise ADPTParseError(
            f"metadata.rank mismatch: expected {header.rank}, got {metadata['rank']}"
        )
    if metadata["dtype"] != header.dtype:
        raise ADPTParseError(
            f"metadata.dtype mismatch: expected {header.dtype}, got {metadata['dtype']}"
        )
    if "runtime_bridge" in metadata:
        try:
            validate_adapter_runtime_bridge(metadata["runtime_bridge"])
        except ValueError as exc:
            raise ADPTParseError(f"metadata.runtime_bridge invalid: {exc}") from exc
    if "prefetch" in metadata:
        try:
            validate_metadata_prefetch_hints(metadata["prefetch"], header=header)
        except ValueError as exc:
            raise ADPTParseError(f"metadata.prefetch invalid: {exc}") from exc


def validate_metadata_prefetch_hints(value: Any, *, header: ADPTHeader) -> None:
    if not isinstance(value, dict):
        raise ValueError("prefetch must be an object")
    required = {"ranges"}
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"prefetch missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"prefetch has unexpected field: {extra[0]}")

    ranges = value["ranges"]
    if not isinstance(ranges, list):
        raise ValueError("prefetch.ranges must be an array")

    seen: list[tuple[int, int, str]] = []
    for index, item in enumerate(ranges):
        if not isinstance(item, dict):
            raise ValueError(f"prefetch.ranges[{index}] must be an object")
        missing_range = sorted(set(ADPT_PREFETCH_RANGE_FIELDS) - set(item))
        if missing_range:
            raise ValueError(f"prefetch.ranges[{index}] missing field: {missing_range[0]}")
        extra_range = sorted(set(item) - set(ADPT_PREFETCH_RANGE_FIELDS))
        if extra_range:
            raise ValueError(f"prefetch.ranges[{index}] has unexpected field: {extra_range[0]}")

        label = item["label"]
        section = item["section"]
        offset = item["offset"]
        length = item["length"]
        if not isinstance(label, str) or not label:
            raise ValueError(f"prefetch.ranges[{index}].label must be a non-empty string")
        if section != "tensor_data":
            raise ValueError(f"prefetch.ranges[{index}].section must be tensor_data")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ValueError(f"prefetch.ranges[{index}].offset must be a non-negative integer")
        if not isinstance(length, int) or isinstance(length, bool) or length <= 0:
            raise ValueError(f"prefetch.ranges[{index}].length must be a positive integer")
        end = offset + length
        if end > header.tensor_data_len:
            raise ValueError(
                f"prefetch.ranges[{index}] outside tensor_data: "
                f"offset={offset} length={length} tensor_data_len={header.tensor_data_len}"
            )
        seen.append((offset, end, label))

    for previous, current in zip(sorted(seen), sorted(seen)[1:]):
        previous_start, previous_end, previous_label = previous
        current_start, current_end, current_label = current
        if current_start < previous_end:
            raise ValueError(
                "prefetch ranges overlap: "
                f"{current_label} [{current_start},{current_end}) overlaps "
                f"{previous_label} [{previous_start},{previous_end})"
            )


def _parse_tensor_record(index: int, value: Any, package_dtype: str) -> TensorRecord:
    if not isinstance(value, dict):
        raise ADPTParseError(f"tensor[{index}] must be an object")

    for key in ("name", "dtype", "shape", "data_offset", "byte_len"):
        if key not in value:
            raise ADPTParseError(f"tensor[{index}] missing required field: {key}")

    name = value["name"]
    dtype = value["dtype"]
    shape = value["shape"]
    data_offset = value["data_offset"]
    byte_len = value["byte_len"]
    role = value.get("role")

    if not isinstance(name, str) or not name:
        raise ADPTParseError(f"tensor[{index}].name must be a non-empty string")
    if dtype != package_dtype:
        raise ADPTParseError(
            f"tensor[{index}].dtype mismatch: expected {package_dtype}, got {dtype}"
        )
    if not isinstance(shape, list) or not shape:
        raise ADPTParseError(f"tensor[{index}].shape must be a non-empty array")
    if any(not isinstance(dimension, int) or dimension <= 0 for dimension in shape):
        raise ADPTParseError(f"tensor[{index}].shape must contain positive integers")
    if not isinstance(data_offset, int) or data_offset < 0:
        raise ADPTParseError(f"tensor[{index}].data_offset must be a non-negative integer")
    if not isinstance(byte_len, int) or byte_len < 0:
        raise ADPTParseError(f"tensor[{index}].byte_len must be a non-negative integer")
    if role is not None and not isinstance(role, str):
        raise ADPTParseError(f"tensor[{index}].role must be a string")

    return TensorRecord(
        name=name,
        dtype=dtype,
        shape=tuple(shape),
        data_offset=data_offset,
        byte_len=byte_len,
        role=role,
    )


def _validate_tensor_index(header: ADPTHeader, raw_records: list[Any]) -> tuple[TensorRecord, ...]:
    if len(raw_records) != header.tensor_count:
        raise ADPTParseError(
            f"tensor_count mismatch: expected {header.tensor_count}, got {len(raw_records)}"
        )

    records = tuple(
        _parse_tensor_record(index, value, header.dtype)
        for index, value in enumerate(raw_records)
    )

    seen_names: set[str] = set()
    ranges: list[tuple[int, int, str]] = []
    for index, record in enumerate(records):
        if record.name in seen_names:
            raise ADPTParseError(f"tensor[{index}] duplicate name: {record.name}")
        seen_names.add(record.name)

        end = record.data_offset + record.byte_len
        if end < record.data_offset or end > header.tensor_data_len:
            raise ADPTParseError(
                "invalid tensor range: "
                f"tensor[{index}] offset={record.data_offset} byte_len={record.byte_len} "
                f"tensor_data_len={header.tensor_data_len}"
            )
        ranges.append((record.data_offset, end, record.name))

    for previous, current in zip(sorted(ranges), sorted(ranges)[1:]):
        previous_start, previous_end, previous_name = previous
        current_start, current_end, current_name = current
        if current_start < previous_end:
            raise ADPTParseError(
                "invalid tensor range: "
                f"{current_name} [{current_start},{current_end}) overlaps "
                f"{previous_name} [{previous_start},{previous_end})"
            )

    return records


def _metadata_prefetch_ranges(
    header: ADPTHeader,
    metadata: dict[str, Any],
) -> tuple[PrefetchRange, ...] | None:
    prefetch = metadata.get("prefetch")
    if prefetch is None:
        return None
    validate_metadata_prefetch_hints(prefetch, header=header)
    ranges = []
    for item in prefetch["ranges"]:
        offset = item["offset"]
        length = item["length"]
        ranges.append(
            PrefetchRange(
                label=item["label"],
                section=item["section"],
                offset=offset,
                length=length,
                file_offset=header.tensor_data_offset + offset,
            )
        )
    return tuple(sorted(ranges, key=lambda item: (item.file_offset, item.label)))


def _derived_prefetch_ranges(
    header: ADPTHeader,
    tensor_index: tuple[TensorRecord, ...],
) -> tuple[PrefetchRange, ...]:
    intervals = _merge_intervals(
        [
            (record.data_offset, record.data_offset + record.byte_len)
            for record in tensor_index
            if record.byte_len > 0
        ]
    )
    return tuple(
        PrefetchRange(
            label=f"tensor_data:{index}",
            section="tensor_data",
            offset=start,
            length=end - start,
            file_offset=header.tensor_data_offset + start,
        )
        for index, (start, end) in enumerate(intervals)
    )


def adpt_prefetch_ranges(
    header: ADPTHeader,
    metadata: dict[str, Any],
    tensor_index: tuple[TensorRecord, ...],
) -> tuple[PrefetchRange, ...]:
    """Return explicit metadata hints or deterministic tensor-index defaults."""

    explicit = _metadata_prefetch_ranges(header, metadata)
    if explicit is not None:
        return explicit
    return _derived_prefetch_ranges(header, tensor_index)


def parse_adpt_buffer(data: bytes | mmap.mmap, path: str | Path) -> ADPTPackage:
    adapter_path = Path(path)
    header = _parse_header(data)
    _validate_header(header, len(data))
    _validate_padding(data, header)

    expected_checksum = _sha256_with_zeroed_checksum(data)
    if expected_checksum != header.checksum:
        raise ADPTParseError("bad checksum")

    metadata = _load_json_object(
        _section(data, header.metadata_offset, header.metadata_len, "metadata"),
        "metadata",
    )
    _validate_metadata(header, metadata)

    raw_tensor_index = _load_json_array(
        _section(data, header.tensor_index_offset, header.tensor_index_len, "tensor index"),
        "tensor index",
    )
    tensor_index = _validate_tensor_index(header, raw_tensor_index)
    prefetch_ranges = adpt_prefetch_ranges(header, metadata, tensor_index)

    return ADPTPackage(
        path=adapter_path,
        file_size=len(data),
        header=header,
        metadata=metadata,
        tensor_index=tensor_index,
        prefetch_ranges=prefetch_ranges,
        checksum_ok=True,
    )


def parse_adpt(path: str | Path) -> ADPTPackage:
    adapter_path = Path(path)
    return parse_adpt_buffer(adapter_path.read_bytes(), adapter_path)


def inspect_adpt(path: str | Path) -> dict[str, Any]:
    package = parse_adpt(path)
    metadata = package.metadata
    return {
        "adapter_id": metadata["adapter_id"],
        "base_model_id": metadata["base"],
        "checksum_ok": package.checksum_ok,
        "domain": metadata["domain"],
        "dtype": package.header.dtype,
        "rank": package.header.rank,
        "size_mib": round(package.file_size / (1024 * 1024), 6),
        "status": metadata["status"],
        "tensor_count": package.header.tensor_count,
    }


def adapter_benchmark_v1_record(
    lookup: AdapterCacheLookup,
    *,
    prompt: str,
    backend: str,
    load_ms: float | int,
    mmap_ms: float | int,
    attach_ms: float | int,
    first_token_ms: float | int,
    generate_ms: float | int,
    detach_ms: float | int,
    ok: bool,
    kv_cache_bytes: int = 0,
    kv_reuse_hit: bool = False,
    kv_reuse_tokens: int = 0,
) -> dict[str, Any]:
    if not backend:
        raise ValueError("backend must be non-empty")
    if not isinstance(ok, bool):
        raise ValueError("ok must be a boolean")
    if not isinstance(kv_cache_bytes, int) or isinstance(kv_cache_bytes, bool):
        raise ValueError("kv_cache_bytes must be an integer")
    if kv_cache_bytes < 0:
        raise ValueError("kv_cache_bytes must be non-negative")
    if not isinstance(kv_reuse_hit, bool):
        raise ValueError("kv_reuse_hit must be a boolean")
    if not isinstance(kv_reuse_tokens, int) or isinstance(kv_reuse_tokens, bool):
        raise ValueError("kv_reuse_tokens must be an integer")
    if kv_reuse_tokens < 0:
        raise ValueError("kv_reuse_tokens must be non-negative")
    if kv_reuse_hit and kv_reuse_tokens == 0:
        raise ValueError("kv_reuse_tokens must be positive when kv_reuse_hit is true")

    adapter = lookup.adapter
    metadata = adapter.metadata
    fields: dict[str, Any] = {
        "adapter": metadata["adapter_id"],
        "domain": metadata["domain"],
        "status": metadata["status"],
        "size_mib": bytes_to_mib(adapter.file_size),
        "load_ms": _non_negative_ms("load_ms", load_ms),
        "mmap_ms": _non_negative_ms("mmap_ms", mmap_ms),
        "prefetch_bytes": lookup.prefetch_result.bytes,
        "prefetch_ms": lookup.prefetch_result.elapsed_ms,
        "attach_ms": _non_negative_ms("attach_ms", attach_ms),
        "first_token_ms": _non_negative_ms("first_token_ms", first_token_ms),
        "generate_ms": _non_negative_ms("generate_ms", generate_ms),
        "detach_ms": _non_negative_ms("detach_ms", detach_ms),
        "kv_cache_bytes": kv_cache_bytes,
        "kv_reuse_hit": kv_reuse_hit,
        "kv_reuse_tokens": kv_reuse_tokens,
        "cache_hit": lookup.cache_hit,
        "cache_items": lookup.stats.cache_items,
        "mapped_mib": lookup.stats.mapped_mib,
        "rss_mib": lookup.stats.rss_mib,
        "backend": backend,
        "base_model_id": metadata["base"],
        "prompt_hash": prompt_sha256(prompt),
        "ok": ok,
    }
    return {field: fields[field] for field in BENCHMARK_V1_FIELDS}


def run_cold_warm_adapter_benchmark(
    adapter_path: str | Path,
    *,
    prompt: str,
    backend: str = "mock-adapter-runtime",
    max_items: int = 1,
    max_memory_bytes: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Benchmark one cold cache lookup followed by one warm lookup."""

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")

    path = Path(adapter_path)
    memory_budget = max_memory_bytes
    if memory_budget is None:
        try:
            memory_budget = path.stat().st_size
        except OSError as exc:
            raise ADPTParseError(f"adapter file not found: {path}") from exc

    records: list[dict[str, Any]] = []
    with AdapterCache(max_items=max_items, max_memory_bytes=memory_budget) as cache:
        for _run_index in range(2):
            started = time.perf_counter()
            lookup = cache.get_with_accounting(path)
            elapsed_ms = _non_negative_ms(
                "load_ms",
                (time.perf_counter() - started) * 1000.0,
            )
            record = adapter_benchmark_v1_record(
                lookup,
                prompt=prompt,
                backend=backend,
                load_ms=elapsed_ms,
                mmap_ms=elapsed_ms if not lookup.cache_hit else 0.0,
                attach_ms=0.0,
                first_token_ms=0.0,
                generate_ms=0.0,
                detach_ms=0.0,
                ok=True,
            )
            validate_benchmark_v1_record(record)
            records.append(record)

    if (
        len(records) != 2
        or records[0]["cache_hit"] is not False
        or records[1]["cache_hit"] is not True
    ):
        raise ADPTParseError("cold/warm benchmark expected first lookup miss and second lookup hit")
    return tuple(records)


def run_llamacpp_lora_attach_prototype(
    adapter_path: str | Path,
    *,
    prompt: str,
    base_path: str | Path = "/models/qwen2.5-1.5b.gguf",
    base_model_id: str = "qwen2.5-1.5b",
    backend: str = "mock-adapter-runtime",
    scale: float = 0.75,
    max_tokens: int = 8,
    max_memory_bytes: int | None = None,
) -> dict[str, Any]:
    """Run the llama.cpp LoRA lifecycle through the contract boundary.

    v0 intentionally uses the mock backend unless the caller supplies a real
    backend. The returned lifecycle shape is the same attach/generate/detach
    envelope that a real llama.cpp LoRA binding must preserve.
    """

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")

    path = Path(adapter_path)
    memory_budget = max_memory_bytes
    if memory_budget is None:
        try:
            memory_budget = path.stat().st_size
        except OSError as exc:
            raise ADPTParseError(f"adapter file not found: {path}") from exc

    model_started = time.perf_counter()
    model = Model.open(
        base_path,
        base_model_id=base_model_id,
        backend=backend,
    )
    model_open_ms = _non_negative_ms(
        "model_open_ms",
        (time.perf_counter() - model_started) * 1000.0,
    )

    with AdapterCache(max_items=1, max_memory_bytes=memory_budget) as cache:
        mmap_started = time.perf_counter()
        lookup = cache.get_with_accounting(path)
        mmap_ms = _non_negative_ms(
            "mmap_ms",
            (time.perf_counter() - mmap_started) * 1000.0,
        )
        adapter = Adapter.from_mmap(lookup.adapter)
        if adapter.runtime_bridge is None:
            raise ADPTParseError(
                f"adapter metadata missing runtime_bridge for llama.cpp LoRA: {adapter.adapter_id}"
            )

        attach_started = time.perf_counter()
        attach = model.attach_adapter(adapter, scale=scale)
        attach_ms = _non_negative_ms(
            "attach_ms",
            (time.perf_counter() - attach_started) * 1000.0,
        )

        generate_started = time.perf_counter()
        generate = model.generate(prompt, max_tokens=max_tokens)
        generate_ms = _non_negative_ms(
            "generate_ms",
            (time.perf_counter() - generate_started) * 1000.0,
        )

        detach_started = time.perf_counter()
        detach = model.detach_adapter(adapter.adapter_id)
        detach_ms = _non_negative_ms(
            "detach_ms",
            (time.perf_counter() - detach_started) * 1000.0,
        )

        benchmark = adapter_benchmark_v1_record(
            lookup,
            prompt=prompt,
            backend=model.backend,
            load_ms=model_open_ms + mmap_ms,
            mmap_ms=mmap_ms,
            attach_ms=attach_ms,
            first_token_ms=0.0,
            generate_ms=generate_ms,
            detach_ms=detach_ms,
            ok=True,
        )

        record = {
            "schema_version": 1,
            "backend": model.backend,
            "backend_marker": (
                "mock_llama_cpp_lora"
                if model.backend in {"mock", "mock-adapter-runtime"}
                else "llama_cpp_lora"
            ),
            "base_model_id": model.base_model_id,
            "adapter_id": adapter.adapter_id,
            "runtime_bridge": adapter.runtime_bridge,
            "lifecycle": {
                "attach": attach,
                "generate": generate,
                "detach": detach,
            },
            "benchmark": benchmark,
        }
        validate_lora_attach_prototype_v1_record(record)
        return record


def validate_lora_attach_prototype_v1_record(record: dict[str, Any]) -> None:
    missing = sorted(set(LORA_ATTACH_PROTOTYPE_V1_FIELDS) - set(record))
    if missing:
        raise ValueError(f"lora attach prototype missing field: {missing[0]}")
    extra = sorted(set(record) - set(LORA_ATTACH_PROTOTYPE_V1_FIELDS))
    if extra:
        raise ValueError(f"lora attach prototype has unexpected field: {extra[0]}")
    if record["schema_version"] != 1:
        raise ValueError("lora attach prototype schema_version must be 1")
    for field in ("backend", "backend_marker", "base_model_id", "adapter_id"):
        if not isinstance(record[field], str) or not record[field]:
            raise ValueError(f"lora attach prototype {field} must be a non-empty string")
    validate_adapter_runtime_bridge(record["runtime_bridge"])

    lifecycle = record["lifecycle"]
    if not isinstance(lifecycle, dict):
        raise ValueError("lora attach prototype lifecycle must be an object")
    missing_lifecycle = sorted({"attach", "generate", "detach"} - set(lifecycle))
    if missing_lifecycle:
        raise ValueError(f"lora attach prototype lifecycle missing field: {missing_lifecycle[0]}")
    extra_lifecycle = sorted(set(lifecycle) - {"attach", "generate", "detach"})
    if extra_lifecycle:
        raise ValueError(
            f"lora attach prototype lifecycle has unexpected field: {extra_lifecycle[0]}"
        )
    validate_runtime_success_response(lifecycle["attach"])
    validate_runtime_generate_response(lifecycle["generate"])
    validate_runtime_success_response(lifecycle["detach"])
    if lifecycle["attach"]["operation"] != "Model.attach_adapter":
        raise ValueError("lora attach prototype attach operation mismatch")
    if lifecycle["generate"]["operation"] != "Model.generate":
        raise ValueError("lora attach prototype generate operation mismatch")
    if lifecycle["detach"]["operation"] != "Model.detach_adapter":
        raise ValueError("lora attach prototype detach operation mismatch")
    if lifecycle["detach"]["attached_adapters"]:
        raise ValueError("lora attach prototype detach must leave no attached adapters")

    benchmark = record["benchmark"]
    validate_benchmark_v1_record(benchmark)
    if benchmark["backend"] != record["backend"]:
        raise ValueError("lora attach prototype benchmark backend mismatch")
    if benchmark["adapter"] != record["adapter_id"]:
        raise ValueError("lora attach prototype benchmark adapter mismatch")
    if benchmark["base_model_id"] != record["base_model_id"]:
        raise ValueError("lora attach prototype benchmark base_model_id mismatch")


def run_cache_pressure_benchmark(
    adapter_paths: tuple[str | Path, ...] | list[str | Path],
    *,
    prompt: str,
    backend: str = "mock-adapter-runtime",
    max_items: int,
    max_memory_bytes: int,
) -> dict[str, Any]:
    """Load a sequence of adapters and report cache pressure eviction events."""

    paths = tuple(Path(path) for path in adapter_paths)
    if not paths:
        raise ValueError("cache pressure benchmark requires at least one adapter path")
    if len({path.resolve(strict=False) for path in paths}) < 2:
        raise ValueError("cache pressure benchmark requires at least two distinct adapters")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    if not isinstance(backend, str) or not backend:
        raise ValueError("backend must be non-empty")

    events: list[dict[str, Any]] = []
    with AdapterCache(max_items=max_items, max_memory_bytes=max_memory_bytes) as cache:
        for sequence, path in enumerate(paths):
            before_ids = set(cache.adapter_ids())
            started = time.perf_counter()
            lookup = cache.get_with_accounting(path)
            lookup_ms = _non_negative_ms(
                "load_ms",
                (time.perf_counter() - started) * 1000.0,
            )
            after_ids = set(cache.adapter_ids())
            evicted = tuple(sorted(before_ids - after_ids))
            benchmark = adapter_benchmark_v1_record(
                lookup,
                prompt=prompt,
                backend=backend,
                load_ms=lookup_ms,
                mmap_ms=0.0 if lookup.cache_hit else lookup_ms,
                attach_ms=0.0,
                first_token_ms=0.0,
                generate_ms=0.0,
                detach_ms=0.0,
                ok=True,
            )
            stats = lookup.stats
            event = {
                "sequence": sequence,
                "adapter": lookup.adapter.metadata["adapter_id"],
                "cache_hit": lookup.cache_hit,
                "cache_items": stats.cache_items,
                "mapped_bytes": stats.mapped_bytes,
                "mapped_mib": stats.mapped_mib,
                "rss_mib": stats.rss_mib,
                "hits": stats.hits,
                "misses": stats.misses,
                "evictions": stats.evictions,
                "evicted_adapters": list(evicted),
                "benchmark": benchmark,
            }
            _validate_cache_pressure_event_v1(event)
            events.append(event)

        final_stats = cache.stats()
        final = {
            "cache_items": final_stats.cache_items,
            "mapped_bytes": final_stats.mapped_bytes,
            "mapped_mib": final_stats.mapped_mib,
            "rss_mib": final_stats.rss_mib,
            "hits": final_stats.hits,
            "misses": final_stats.misses,
            "evictions": final_stats.evictions,
            "active_adapters": list(cache.adapter_ids()),
            "within_max_items": final_stats.cache_items <= max_items,
            "within_max_memory": final_stats.mapped_bytes <= max_memory_bytes,
        }

    record = {
        "backend": backend,
        "prompt_hash": prompt_sha256(prompt),
        "max_items": max_items,
        "max_memory_bytes": max_memory_bytes,
        "events": events,
        "final": final,
    }
    validate_cache_pressure_benchmark_v1_record(record)
    return record


def validate_cache_pressure_benchmark_v1_record(record: dict[str, Any]) -> None:
    missing = sorted(set(CACHE_PRESSURE_BENCHMARK_V1_FIELDS) - set(record))
    if missing:
        raise ValueError(f"cache pressure benchmark v1 record missing field: {missing[0]}")
    extra = sorted(set(record) - set(CACHE_PRESSURE_BENCHMARK_V1_FIELDS))
    if extra:
        raise ValueError(f"cache pressure benchmark v1 record has unexpected field: {extra[0]}")

    if not isinstance(record["backend"], str) or not record["backend"]:
        raise ValueError("cache pressure benchmark v1 backend must be non-empty")
    if not isinstance(record["prompt_hash"], str) or not re.fullmatch(
        r"[a-f0-9]{64}",
        record["prompt_hash"],
    ):
        raise ValueError("cache pressure benchmark v1 prompt_hash must be a 64-char sha256 hex string")
    if not isinstance(record["max_items"], int) or isinstance(record["max_items"], bool):
        raise ValueError("cache pressure benchmark v1 max_items must be an integer")
    if record["max_items"] <= 0:
        raise ValueError("cache pressure benchmark v1 max_items must be positive")
    if not isinstance(record["max_memory_bytes"], int) or isinstance(
        record["max_memory_bytes"],
        bool,
    ):
        raise ValueError("cache pressure benchmark v1 max_memory_bytes must be an integer")
    if record["max_memory_bytes"] <= 0:
        raise ValueError("cache pressure benchmark v1 max_memory_bytes must be positive")

    events = record["events"]
    if not isinstance(events, list) or not events:
        raise ValueError("cache pressure benchmark v1 events must be a non-empty array")
    for event in events:
        _validate_cache_pressure_event_v1(event)
    if not any(event["evicted_adapters"] for event in events):
        raise ValueError("cache pressure benchmark v1 must include at least one eviction event")

    final = record["final"]
    if not isinstance(final, dict):
        raise ValueError("cache pressure benchmark v1 final must be an object")
    _validate_cache_pressure_final_v1(final)
    if final["cache_items"] > record["max_items"]:
        raise ValueError("cache pressure benchmark v1 final cache_items exceed max_items")
    if final["mapped_bytes"] > record["max_memory_bytes"]:
        raise ValueError("cache pressure benchmark v1 final mapped_bytes exceed max_memory_bytes")
    if final["within_max_items"] is not True or final["within_max_memory"] is not True:
        raise ValueError("cache pressure benchmark v1 final state must be within budget")


def _validate_cache_pressure_event_v1(event: dict[str, Any]) -> None:
    missing = sorted(set(CACHE_PRESSURE_EVENT_V1_FIELDS) - set(event))
    if missing:
        raise ValueError(f"cache pressure benchmark v1 event missing field: {missing[0]}")
    extra = sorted(set(event) - set(CACHE_PRESSURE_EVENT_V1_FIELDS))
    if extra:
        raise ValueError(f"cache pressure benchmark v1 event has unexpected field: {extra[0]}")
    if not isinstance(event["sequence"], int) or isinstance(event["sequence"], bool):
        raise ValueError("cache pressure benchmark v1 event sequence must be an integer")
    if event["sequence"] < 0:
        raise ValueError("cache pressure benchmark v1 event sequence must be non-negative")
    if not isinstance(event["adapter"], str) or not event["adapter"]:
        raise ValueError("cache pressure benchmark v1 event adapter must be non-empty")
    if not isinstance(event["cache_hit"], bool):
        raise ValueError("cache pressure benchmark v1 event cache_hit must be boolean")
    for field in ("cache_items", "mapped_bytes", "hits", "misses", "evictions"):
        if not isinstance(event[field], int) or isinstance(event[field], bool):
            raise ValueError(f"cache pressure benchmark v1 event {field} must be an integer")
        if event[field] < 0:
            raise ValueError(f"cache pressure benchmark v1 event {field} must be non-negative")
    for field in ("mapped_mib", "rss_mib"):
        if not isinstance(event[field], (int, float)) or isinstance(event[field], bool):
            raise ValueError(f"cache pressure benchmark v1 event {field} must be numeric")
        if event[field] < 0:
            raise ValueError(f"cache pressure benchmark v1 event {field} must be non-negative")
    _validate_string_array(event["evicted_adapters"], "event.evicted_adapters")
    if not isinstance(event["benchmark"], dict):
        raise ValueError("cache pressure benchmark v1 event benchmark must be an object")
    validate_benchmark_v1_record(event["benchmark"])
    if event["benchmark"]["adapter"] != event["adapter"]:
        raise ValueError("cache pressure benchmark v1 event benchmark adapter differs")
    if event["benchmark"]["cache_hit"] != event["cache_hit"]:
        raise ValueError("cache pressure benchmark v1 event benchmark cache_hit differs")


def _validate_cache_pressure_final_v1(final: dict[str, Any]) -> None:
    missing = sorted(set(CACHE_PRESSURE_FINAL_V1_FIELDS) - set(final))
    if missing:
        raise ValueError(f"cache pressure benchmark v1 final missing field: {missing[0]}")
    extra = sorted(set(final) - set(CACHE_PRESSURE_FINAL_V1_FIELDS))
    if extra:
        raise ValueError(f"cache pressure benchmark v1 final has unexpected field: {extra[0]}")
    for field in ("cache_items", "mapped_bytes", "hits", "misses", "evictions"):
        if not isinstance(final[field], int) or isinstance(final[field], bool):
            raise ValueError(f"cache pressure benchmark v1 final {field} must be an integer")
        if final[field] < 0:
            raise ValueError(f"cache pressure benchmark v1 final {field} must be non-negative")
    for field in ("mapped_mib", "rss_mib"):
        if not isinstance(final[field], (int, float)) or isinstance(final[field], bool):
            raise ValueError(f"cache pressure benchmark v1 final {field} must be numeric")
        if final[field] < 0:
            raise ValueError(f"cache pressure benchmark v1 final {field} must be non-negative")
    _validate_string_array(final["active_adapters"], "final.active_adapters")
    for field in ("within_max_items", "within_max_memory"):
        if not isinstance(final[field], bool):
            raise ValueError(f"cache pressure benchmark v1 final {field} must be boolean")


def cache_pressure_benchmark_v1_json(record: dict[str, Any]) -> str:
    validate_cache_pressure_benchmark_v1_record(record)
    return json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def _tensor_layer_index(name: str) -> int:
    match = re.search(r"(?:^|\.)(?:layers?|blocks?)\.(\d+)(?:\.|$)", name)
    if match is None:
        return 1_000_000
    return int(match.group(1))


def _tensor_module_order(name: str) -> int:
    lowered = name.lower()
    ordered_terms = (
        ("embed", 0),
        ("attention", 10),
        ("attn", 10),
        ("self_attn", 10),
        ("wq", 11),
        ("q_proj", 11),
        ("wk", 12),
        ("k_proj", 12),
        ("wv", 13),
        ("v_proj", 13),
        ("wo", 14),
        ("o_proj", 14),
        ("mlp", 20),
        ("ffn", 20),
        ("gate", 21),
        ("up", 22),
        ("down", 23),
        ("norm", 30),
        ("lm_head", 40),
    )
    for term, rank in ordered_terms:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", lowered):
            return rank
    return 99


def _tensor_role_order(record: TensorRecord) -> int:
    role = (record.role or "").lower()
    if role == "lora_a" or record.name.lower().endswith(".a"):
        return 0
    if role == "lora_b" or record.name.lower().endswith(".b"):
        return 1
    return 9


def tensor_access_sort_key(record: TensorRecord) -> tuple[int, int, int, str]:
    """Sort tensors by the near-term LoRA attach access pattern."""

    return (
        _tensor_layer_index(record.name),
        _tensor_module_order(record.name),
        _tensor_role_order(record),
        record.name,
    )


def _layout_read_metrics(
    spans: tuple[tuple[str, int, int], ...],
    *,
    max_gap_bytes: int,
) -> tuple[int, int]:
    random_reads = 0
    seek_bytes = 0
    last_end: int | None = None

    for _name, start, byte_len in spans:
        end = start + byte_len
        if last_end is None:
            random_reads = 1
            last_end = end
            continue

        if start >= last_end:
            gap = start - last_end
            if gap > max_gap_bytes:
                random_reads += 1
                seek_bytes += gap
            last_end = end
            continue

        random_reads += 1
        seek_bytes += last_end - start
        last_end = max(last_end, end)

    return random_reads, seek_bytes


def _estimated_ssd_cold_load_ms(
    *,
    tensor_bytes: int,
    random_reads: int,
    random_read_penalty_ms: float = DEFAULT_SSD_RANDOM_READ_PENALTY_MS,
    sequential_mib_per_sec: float = DEFAULT_SSD_SEQUENTIAL_MIB_PER_SEC,
) -> float:
    if tensor_bytes < 0:
        raise ValueError("tensor_bytes must be non-negative")
    if random_reads < 0:
        raise ValueError("random_reads must be non-negative")
    if random_read_penalty_ms < 0:
        raise ValueError("random_read_penalty_ms must be non-negative")
    if sequential_mib_per_sec <= 0:
        raise ValueError("sequential_mib_per_sec must be positive")

    sequential_ms = (tensor_bytes / MIB) / sequential_mib_per_sec * 1000.0
    return round(random_reads * random_read_penalty_ms + sequential_ms, 6)


def adapter_ssd_layout_report_v1(
    package: ADPTPackage,
    *,
    max_gap_bytes: int = DEFAULT_LAYOUT_MAX_GAP_BYTES,
) -> dict[str, Any]:
    """Profile current ADPT tensor layout and propose access-local repack offsets."""

    if max_gap_bytes < 0:
        raise ValueError(f"max_gap_bytes must be non-negative, got {max_gap_bytes}")

    records = package.tensor_index
    storage_order = tuple(sorted(records, key=lambda record: (record.data_offset, record.name)))
    access_order = tuple(sorted(records, key=tensor_access_sort_key))
    storage_ranks = {record.name: index for index, record in enumerate(storage_order)}

    current_spans = tuple(
        (record.name, record.data_offset, record.byte_len) for record in access_order
    )
    current_reads, current_seek_bytes = _layout_read_metrics(
        current_spans,
        max_gap_bytes=max_gap_bytes,
    )

    next_offset = 0
    proposed_offsets: dict[str, int] = {}
    for record in access_order:
        next_offset = align(next_offset, 64)
        proposed_offsets[record.name] = next_offset
        next_offset += record.byte_len

    proposed_spans = tuple(
        (record.name, proposed_offsets[record.name], record.byte_len)
        for record in access_order
    )
    proposed_reads, proposed_seek_bytes = _layout_read_metrics(
        proposed_spans,
        max_gap_bytes=max_gap_bytes,
    )

    tensor_bytes = sum(record.byte_len for record in records)
    current_metrics = {
        "storage_order": [record.name for record in storage_order],
        "access_order": [record.name for record in access_order],
        "random_reads": current_reads,
        "seek_bytes": current_seek_bytes,
        "estimated_cold_load_ms": _estimated_ssd_cold_load_ms(
            tensor_bytes=tensor_bytes,
            random_reads=current_reads,
        ),
        "tensor_data_len": package.header.tensor_data_len,
    }
    proposed_metrics = {
        "storage_order": [record.name for record in access_order],
        "access_order": [record.name for record in access_order],
        "random_reads": proposed_reads,
        "seek_bytes": proposed_seek_bytes,
        "estimated_cold_load_ms": _estimated_ssd_cold_load_ms(
            tensor_bytes=tensor_bytes,
            random_reads=proposed_reads,
        ),
        "tensor_data_len": next_offset,
    }

    repack_plan = [
        {
            "name": record.name,
            "role": record.role,
            "layer": _tensor_layer_index(record.name),
            "old_data_offset": record.data_offset,
            "new_data_offset": proposed_offsets[record.name],
            "byte_len": record.byte_len,
            "access_rank": access_rank,
            "storage_rank": storage_ranks[record.name],
        }
        for access_rank, record in enumerate(access_order)
    ]

    improvement = {
        "needs_repack": any(
            step["old_data_offset"] != step["new_data_offset"]
            for step in repack_plan
        ),
        "random_reads_delta": current_reads - proposed_reads,
        "seek_bytes_delta": current_seek_bytes - proposed_seek_bytes,
        "estimated_cold_load_ms_delta": round(
            current_metrics["estimated_cold_load_ms"]
            - proposed_metrics["estimated_cold_load_ms"],
            6,
        ),
    }

    metadata = package.metadata
    record = {
        "schema_version": 1,
        "adapter": metadata["adapter_id"],
        "domain": metadata["domain"],
        "status": metadata["status"],
        "base_model_id": metadata["base"],
        "tensor_count": len(records),
        "tensor_data_len": package.header.tensor_data_len,
        "max_gap_bytes": max_gap_bytes,
        "current": current_metrics,
        "proposed": proposed_metrics,
        "improvement": improvement,
        "repack_plan": repack_plan,
    }
    validate_ssd_layout_report_v1(record)
    return record


def inspect_adpt_ssd_layout(
    path: str | Path,
    *,
    max_gap_bytes: int = DEFAULT_LAYOUT_MAX_GAP_BYTES,
) -> dict[str, Any]:
    return adapter_ssd_layout_report_v1(parse_adpt(path), max_gap_bytes=max_gap_bytes)


def validate_ssd_layout_report_v1(record: dict[str, Any]) -> None:
    missing = sorted(set(SSD_LAYOUT_REPORT_V1_FIELDS) - set(record))
    if missing:
        raise ValueError(f"ssd layout report v1 missing field: {missing[0]}")
    extra = sorted(set(record) - set(SSD_LAYOUT_REPORT_V1_FIELDS))
    if extra:
        raise ValueError(f"ssd layout report v1 has unexpected field: {extra[0]}")
    if record["schema_version"] != 1:
        raise ValueError("ssd layout report v1 schema_version must be 1")
    for field in ("adapter", "domain", "status", "base_model_id"):
        if not isinstance(record[field], str) or not record[field]:
            raise ValueError(f"ssd layout report v1 {field} must be a non-empty string")
    if record["status"] not in AdapterRegistry._STATUS_ORDER:
        raise ValueError("ssd layout report v1 status is unsupported")
    for field in ("tensor_count", "tensor_data_len", "max_gap_bytes"):
        if not isinstance(record[field], int) or isinstance(record[field], bool):
            raise ValueError(f"ssd layout report v1 {field} must be an integer")
        if record[field] < 0:
            raise ValueError(f"ssd layout report v1 {field} must be non-negative")
    if record["tensor_count"] <= 0:
        raise ValueError("ssd layout report v1 tensor_count must be positive")

    _validate_ssd_layout_metrics(record["current"], context="current")
    _validate_ssd_layout_metrics(record["proposed"], context="proposed")
    _validate_ssd_layout_improvement(record["improvement"])
    repack_plan = record["repack_plan"]
    if not isinstance(repack_plan, list) or len(repack_plan) != record["tensor_count"]:
        raise ValueError("ssd layout report v1 repack_plan length must match tensor_count")
    for index, step in enumerate(repack_plan):
        _validate_ssd_repack_step(step, index=index)
    if [step["name"] for step in repack_plan] != record["current"]["access_order"]:
        raise ValueError("ssd layout report v1 repack plan must follow access_order")
    if record["proposed"]["storage_order"] != record["current"]["access_order"]:
        raise ValueError("ssd layout report v1 proposed storage_order must equal access_order")
    if record["improvement"]["random_reads_delta"] != (
        record["current"]["random_reads"] - record["proposed"]["random_reads"]
    ):
        raise ValueError("ssd layout report v1 random_reads_delta mismatch")
    if record["improvement"]["seek_bytes_delta"] != (
        record["current"]["seek_bytes"] - record["proposed"]["seek_bytes"]
    ):
        raise ValueError("ssd layout report v1 seek_bytes_delta mismatch")


def _validate_ssd_layout_metrics(value: Any, *, context: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"ssd layout report v1 {context} must be an object")
    missing = sorted(set(SSD_LAYOUT_METRICS_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"ssd layout report v1 {context} missing field: {missing[0]}")
    extra = sorted(set(value) - set(SSD_LAYOUT_METRICS_V1_FIELDS))
    if extra:
        raise ValueError(f"ssd layout report v1 {context} has unexpected field: {extra[0]}")
    _validate_string_array(value["storage_order"], f"ssd layout {context}.storage_order")
    _validate_string_array(value["access_order"], f"ssd layout {context}.access_order")
    for field in ("random_reads", "seek_bytes", "tensor_data_len"):
        if not isinstance(value[field], int) or isinstance(value[field], bool):
            raise ValueError(f"ssd layout report v1 {context}.{field} must be an integer")
        if value[field] < 0:
            raise ValueError(f"ssd layout report v1 {context}.{field} must be non-negative")
    if value["random_reads"] <= 0:
        raise ValueError(f"ssd layout report v1 {context}.random_reads must be positive")
    if not isinstance(value["estimated_cold_load_ms"], (int, float)) or isinstance(
        value["estimated_cold_load_ms"],
        bool,
    ):
        raise ValueError(
            f"ssd layout report v1 {context}.estimated_cold_load_ms must be numeric"
        )
    if value["estimated_cold_load_ms"] < 0:
        raise ValueError(
            f"ssd layout report v1 {context}.estimated_cold_load_ms must be non-negative"
        )


def _validate_ssd_layout_improvement(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("ssd layout report v1 improvement must be an object")
    missing = sorted(set(SSD_LAYOUT_IMPROVEMENT_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"ssd layout report v1 improvement missing field: {missing[0]}")
    extra = sorted(set(value) - set(SSD_LAYOUT_IMPROVEMENT_V1_FIELDS))
    if extra:
        raise ValueError(f"ssd layout report v1 improvement has unexpected field: {extra[0]}")
    if not isinstance(value["needs_repack"], bool):
        raise ValueError("ssd layout report v1 improvement.needs_repack must be boolean")
    for field in ("random_reads_delta", "seek_bytes_delta"):
        if not isinstance(value[field], int) or isinstance(value[field], bool):
            raise ValueError(f"ssd layout report v1 improvement.{field} must be an integer")
    if not isinstance(value["estimated_cold_load_ms_delta"], (int, float)) or isinstance(
        value["estimated_cold_load_ms_delta"],
        bool,
    ):
        raise ValueError(
            "ssd layout report v1 improvement.estimated_cold_load_ms_delta must be numeric"
        )


def _validate_ssd_repack_step(step: Any, *, index: int) -> None:
    if not isinstance(step, dict):
        raise ValueError(f"ssd layout report v1 repack_plan[{index}] must be an object")
    missing = sorted(set(SSD_REPACK_STEP_V1_FIELDS) - set(step))
    if missing:
        raise ValueError(
            f"ssd layout report v1 repack_plan[{index}] missing field: {missing[0]}"
        )
    extra = sorted(set(step) - set(SSD_REPACK_STEP_V1_FIELDS))
    if extra:
        raise ValueError(
            f"ssd layout report v1 repack_plan[{index}] has unexpected field: {extra[0]}"
        )
    if not isinstance(step["name"], str) or not step["name"]:
        raise ValueError(f"ssd layout report v1 repack_plan[{index}].name must be non-empty")
    if step["role"] is not None and (
        not isinstance(step["role"], str) or not step["role"]
    ):
        raise ValueError(
            f"ssd layout report v1 repack_plan[{index}].role must be string or null"
        )
    for field in (
        "layer",
        "old_data_offset",
        "new_data_offset",
        "byte_len",
        "access_rank",
        "storage_rank",
    ):
        if not isinstance(step[field], int) or isinstance(step[field], bool):
            raise ValueError(f"ssd layout report v1 repack_plan[{index}].{field} must be integer")
        if step[field] < 0:
            raise ValueError(
                f"ssd layout report v1 repack_plan[{index}].{field} must be non-negative"
            )
    if step["byte_len"] == 0:
        raise ValueError(f"ssd layout report v1 repack_plan[{index}].byte_len must be positive")
    if step["access_rank"] != index:
        raise ValueError(f"ssd layout report v1 repack_plan[{index}].access_rank mismatch")
    if step["new_data_offset"] % 64 != 0:
        raise ValueError(f"ssd layout report v1 repack_plan[{index}].new_data_offset not aligned")


def ssd_layout_report_v1_json(record: dict[str, Any]) -> str:
    validate_ssd_layout_report_v1(record)
    return json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def ssd_layout_report_v1_records_json(
    records: tuple[dict[str, Any], ...] | list[dict[str, Any]],
) -> str:
    for record in records:
        validate_ssd_layout_report_v1(record)
    return json.dumps(list(records), indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def load_router_benchmark_prompt_cases(path: str | Path) -> tuple[tuple[str, str], ...]:
    prompt_path = Path(path)
    try:
        raw = json.loads(prompt_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid router benchmark prompt JSON: {prompt_path}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise ValueError("router benchmark prompt file must contain a non-empty array")

    cases: list[tuple[str, str]] = []
    seen_names: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"router benchmark prompt[{index}] must be an object")
        required = {"case", "prompt"}
        missing = sorted(required - set(item))
        if missing:
            raise ValueError(f"router benchmark prompt[{index}] missing field: {missing[0]}")
        extra = sorted(set(item) - required)
        if extra:
            raise ValueError(f"router benchmark prompt[{index}] has unexpected field: {extra[0]}")
        case_name = item["case"]
        prompt = item["prompt"]
        if not isinstance(case_name, str) or not case_name.strip():
            raise ValueError(f"router benchmark prompt[{index}].case must be a non-empty string")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"router benchmark prompt[{index}].prompt must be a non-empty string")
        if case_name in seen_names:
            raise ValueError(f"duplicate router benchmark case: {case_name}")
        seen_names.add(case_name)
        cases.append((case_name, prompt))
    return tuple(cases)


def run_router_benchmark(
    registry_root: str | Path,
    prompt_cases: tuple[tuple[str, str], ...] | list[tuple[str, str]],
    *,
    base_model_id: str,
    top_k: int = 1,
    router_kind: str = "embedding",
    backend: str = "mock-adapter-runtime",
    max_items: int = 8,
    max_memory_bytes: int | None = None,
    as_of: str | date | datetime | None = None,
    created_at: str = "2026-07-08T00:00:00Z",
) -> tuple[dict[str, Any], ...]:
    """Run prompts through router, registry, cache, and benchmark JSON writers."""

    prompt_tuple = tuple(prompt_cases)
    if not prompt_tuple:
        raise ValueError("router benchmark requires at least one prompt case")
    if top_k <= 0:
        raise ValueError(f"top_k must be positive, got {top_k}")
    if not isinstance(base_model_id, str) or not base_model_id:
        raise ValueError("base_model_id must be non-empty")
    if not isinstance(backend, str) or not backend:
        raise ValueError("backend must be non-empty")

    registry_started = time.perf_counter()
    registry = AdapterRegistry.scan(registry_root)
    registry_ms = _non_negative_ms(
        "registry_ms",
        (time.perf_counter() - registry_started) * 1000.0,
    )

    router_backend = "keyword-rules-v0"
    if router_kind == "embedding":
        embedding_backend = FakeTaskEmbeddingBackend()
        router = EmbeddingRouter(
            registry,
            base_model_id=base_model_id,
            embedding_backend=embedding_backend,
            as_of=as_of,
        )
        router_name = "v1_embedding_stub"
        router_backend = embedding_backend.name
    elif router_kind == "keyword":
        router = KeywordRouter(registry, base_model_id=base_model_id, as_of=as_of)
        router_name = "v0_keyword"
    else:
        raise ValueError(f"unsupported router_kind: {router_kind}")

    memory_budget = max_memory_bytes
    if memory_budget is None:
        memory_budget = sum(entry.path.stat().st_size for entry in registry.entries)
        if memory_budget <= 0:
            raise ADPTParseError(f"adapter registry has no mmap budgetable adapters: {registry_root}")

    records: list[dict[str, Any]] = []
    with AdapterCache(max_items=max_items, max_memory_bytes=memory_budget) as cache:
        for index, (case_name, prompt) in enumerate(prompt_tuple):
            if not isinstance(case_name, str) or not case_name.strip():
                raise ValueError(f"router benchmark case[{index}] name must be non-empty")
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError(f"router benchmark case[{index}] prompt must be non-empty")

            route_started = time.perf_counter()
            domain_candidates = router.score_domains(prompt)
            selected_adapters = router.route(prompt, top_k=top_k)
            route_ms = _non_negative_ms(
                "route_ms",
                (time.perf_counter() - route_started) * 1000.0,
            )

            cache_hits: dict[str, bool] = {}
            adapter_benchmarks: list[dict[str, Any]] = []
            cache_ms = 0.0
            for candidate in selected_adapters:
                entry = registry.get(candidate.adapter_id)
                cache_started = time.perf_counter()
                lookup = cache.get_with_accounting(entry.path)
                lookup_ms = _non_negative_ms(
                    "cache_ms",
                    (time.perf_counter() - cache_started) * 1000.0,
                )
                cache_ms = round(cache_ms + lookup_ms, 6)
                cache_hits[candidate.adapter_id] = lookup.cache_hit
                adapter_record = adapter_benchmark_v1_record(
                    lookup,
                    prompt=prompt,
                    backend=backend,
                    load_ms=lookup_ms,
                    mmap_ms=0.0 if lookup.cache_hit else lookup_ms,
                    attach_ms=0.0,
                    first_token_ms=0.0,
                    generate_ms=0.0,
                    detach_ms=0.0,
                    ok=True,
                )
                validate_benchmark_v1_record(adapter_record)
                adapter_benchmarks.append(adapter_record)

            event = routing_telemetry_v1_event(
                request_id=f"router_benchmark_{index:03d}_{_safe_request_id(case_name)}",
                created_at=created_at,
                router=router_name,
                backend=router_backend,
                base_model_id=base_model_id,
                prompt=prompt,
                top_k=top_k,
                domain_candidates=domain_candidates,
                selected_adapters=selected_adapters,
                cache_hits=cache_hits,
                cache_stats=cache.stats(),
                route_ms=route_ms,
                registry_ms=registry_ms if index == 0 else 0.0,
                cache_ms=cache_ms,
                attach_ms=0.0,
            )
            record = {
                "case": case_name,
                "prompt_hash": prompt_sha256(prompt),
                "selected_adapter_ids": [
                    candidate.adapter_id for candidate in selected_adapters
                ],
                "selected_domains": [candidate.domain for candidate in selected_adapters],
                "cache_hits": [
                    cache_hits[candidate.adapter_id] for candidate in selected_adapters
                ],
                "telemetry": event,
                "adapter_benchmarks": adapter_benchmarks,
            }
            validate_router_benchmark_v1_record(record)
            records.append(record)

    return tuple(records)


def validate_router_benchmark_v1_record(record: dict[str, Any]) -> None:
    missing = sorted(set(ROUTER_BENCHMARK_V1_FIELDS) - set(record))
    if missing:
        raise ValueError(f"router benchmark v1 record missing field: {missing[0]}")
    extra = sorted(set(record) - set(ROUTER_BENCHMARK_V1_FIELDS))
    if extra:
        raise ValueError(f"router benchmark v1 record has unexpected field: {extra[0]}")

    if not isinstance(record["case"], str) or not record["case"]:
        raise ValueError("router benchmark v1 case must be a non-empty string")
    if not isinstance(record["prompt_hash"], str) or not re.fullmatch(
        r"[a-f0-9]{64}",
        record["prompt_hash"],
    ):
        raise ValueError("router benchmark v1 prompt_hash must be a 64-char sha256 hex string")

    selected_adapter_ids = record["selected_adapter_ids"]
    selected_domains = record["selected_domains"]
    cache_hits = record["cache_hits"]
    adapter_benchmarks = record["adapter_benchmarks"]
    if not isinstance(selected_adapter_ids, list):
        raise ValueError("router benchmark v1 selected_adapter_ids must be an array")
    if not isinstance(selected_domains, list):
        raise ValueError("router benchmark v1 selected_domains must be an array")
    if not isinstance(cache_hits, list):
        raise ValueError("router benchmark v1 cache_hits must be an array")
    if not isinstance(adapter_benchmarks, list):
        raise ValueError("router benchmark v1 adapter_benchmarks must be an array")
    if not (
        len(selected_adapter_ids) == len(selected_domains) == len(cache_hits) == len(adapter_benchmarks)
    ):
        raise ValueError("router benchmark v1 selected adapter arrays must have equal length")
    for index, adapter_id in enumerate(selected_adapter_ids):
        if not isinstance(adapter_id, str) or not adapter_id:
            raise ValueError(f"router benchmark v1 selected_adapter_ids[{index}] must be non-empty")
    for index, domain in enumerate(selected_domains):
        if not isinstance(domain, str) or not domain:
            raise ValueError(f"router benchmark v1 selected_domains[{index}] must be non-empty")
    for index, cache_hit in enumerate(cache_hits):
        if not isinstance(cache_hit, bool):
            raise ValueError(f"router benchmark v1 cache_hits[{index}] must be boolean")

    telemetry = record["telemetry"]
    if not isinstance(telemetry, dict):
        raise ValueError("router benchmark v1 telemetry must be an object")
    validate_routing_telemetry_v1_event(telemetry)
    telemetry_ids = [
        adapter["adapter_id"] for adapter in telemetry["selected_adapters"]
    ]
    if telemetry_ids != selected_adapter_ids:
        raise ValueError("router benchmark v1 telemetry selected adapters differ")
    telemetry_hits = [adapter["cache_hit"] for adapter in telemetry["selected_adapters"]]
    if telemetry_hits != cache_hits:
        raise ValueError("router benchmark v1 telemetry cache hits differ")

    benchmark_ids: list[str] = []
    for benchmark in adapter_benchmarks:
        if not isinstance(benchmark, dict):
            raise ValueError("router benchmark v1 adapter benchmark must be an object")
        validate_benchmark_v1_record(benchmark)
        benchmark_ids.append(benchmark["adapter"])
        if benchmark["prompt_hash"] != record["prompt_hash"]:
            raise ValueError("router benchmark v1 adapter benchmark prompt hash differs")
    if benchmark_ids != selected_adapter_ids:
        raise ValueError("router benchmark v1 adapter benchmark adapters differ")


def router_benchmark_v1_records_json(
    records: tuple[dict[str, Any], ...] | list[dict[str, Any]],
) -> str:
    for record in records:
        validate_router_benchmark_v1_record(record)
    return json.dumps(list(records), indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def default_adapter_scheduler_workload() -> tuple[SchedulerRequest, ...]:
    """Synthetic workload with warm security requests interleaved with cold sets."""

    return (
        SchedulerRequest("security_000", 0.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("code_000", 1.0, ("code_candidate_v1",), 5.0),
        SchedulerRequest("security_001", 2.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("security_002", 3.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("code_001", 4.0, ("code_candidate_v1",), 5.0),
        SchedulerRequest("security_003", 5.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("flux_000", 6.0, ("flux_archive_v1",), 5.0),
        SchedulerRequest("security_004", 7.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("code_002", 8.0, ("code_candidate_v1",), 5.0),
        SchedulerRequest("security_005", 9.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("training_000", 10.0, ("training_stable_v1",), 5.0),
        SchedulerRequest("security_006", 11.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("code_003", 12.0, ("code_candidate_v1",), 5.0),
        SchedulerRequest("flux_001", 13.0, ("flux_archive_v1",), 5.0),
        SchedulerRequest("security_007", 14.0, ("security_stable_v1",), 6.0),
        SchedulerRequest("code_004", 15.0, ("code_candidate_v1",), 5.0),
    )


def default_adapter_scheduler_cold_load_ms() -> dict[str, float]:
    return {
        "code_candidate_v1": 85.0,
        "flux_archive_v1": 120.0,
        "security_stable_v1": 18.0,
        "training_stable_v1": 70.0,
    }


def run_adapter_scheduler_simulation(
    requests: tuple[SchedulerRequest, ...] | list[SchedulerRequest] | None = None,
    *,
    cold_load_ms_by_adapter: dict[str, float] | None = None,
    initial_cached_adapter_sets: tuple[tuple[str, ...], ...] | list[tuple[str, ...]] = (
        ("security_stable_v1",),
    ),
    cache_capacity: int = 1,
    batch_window_ms: float | int = 0.0,
    max_deferral_ms: float | int = 20.0,
) -> dict[str, Any]:
    """Compare FIFO against adapter-aware grouping for a deterministic workload."""

    request_tuple = _normalize_scheduler_requests(
        tuple(requests) if requests is not None else default_adapter_scheduler_workload()
    )
    cold_loads = _normalize_cold_load_ms(
        cold_load_ms_by_adapter or default_adapter_scheduler_cold_load_ms()
    )
    initial_sets = tuple(_normalize_adapter_set(item) for item in initial_cached_adapter_sets)
    if cache_capacity <= 0:
        raise ValueError(f"cache_capacity must be positive, got {cache_capacity}")
    window = _non_negative_ms("batch_window_ms", batch_window_ms)
    max_deferral = _non_negative_ms("max_deferral_ms", max_deferral_ms)

    baseline = _simulate_scheduler_policy(
        request_tuple,
        policy="fifo",
        cold_load_ms_by_adapter=cold_loads,
        initial_cached_adapter_sets=initial_sets,
        cache_capacity=cache_capacity,
        batch_window_ms=0.0,
        max_deferral_ms=max_deferral,
    )
    adapter_aware = _simulate_scheduler_policy(
        request_tuple,
        policy="adapter_aware",
        cold_load_ms_by_adapter=cold_loads,
        initial_cached_adapter_sets=initial_sets,
        cache_capacity=cache_capacity,
        batch_window_ms=window,
        max_deferral_ms=max_deferral,
    )

    workload = {
        "adapter_sets": [
            list(item)
            for item in sorted({request.adapter_set() for request in request_tuple})
        ],
        "batch_window_ms": window,
        "cache_capacity": cache_capacity,
        "cold_load_ms_by_adapter": dict(sorted(cold_loads.items())),
        "initial_cached_adapter_sets": [list(item) for item in initial_sets],
        "max_deferral_ms": max_deferral,
        "request_count": len(request_tuple),
    }
    report = {
        "schema_version": 1,
        "workload": workload,
        "baseline": baseline,
        "adapter_aware": adapter_aware,
        "improvement": _adapter_scheduler_improvement(
            baseline["metrics"],
            adapter_aware["metrics"],
        ),
    }
    validate_adapter_scheduler_report_v1(report)
    return report


def adapter_scheduler_report_v1_json(report: dict[str, Any]) -> str:
    validate_adapter_scheduler_report_v1(report)
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def load_adapter_scheduler_workload(path: str | Path) -> tuple[SchedulerRequest, ...]:
    with Path(path).open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, list) or not payload:
        raise ValueError("adapter scheduler workload must be a non-empty array")

    requests: list[SchedulerRequest] = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"adapter scheduler workload[{index}] must be an object")
        required = {"request_id", "arrival_ms", "adapter_ids", "service_ms"}
        missing = sorted(required - set(item))
        if missing:
            raise ValueError(f"adapter scheduler workload[{index}] missing field: {missing[0]}")
        extra = sorted(set(item) - required)
        if extra:
            raise ValueError(
                f"adapter scheduler workload[{index}] has unexpected field: {extra[0]}"
            )
        adapter_ids = item["adapter_ids"]
        if not isinstance(adapter_ids, list):
            raise ValueError(f"adapter scheduler workload[{index}].adapter_ids must be an array")
        requests.append(
            SchedulerRequest(
                request_id=item["request_id"],
                arrival_ms=item["arrival_ms"],
                adapter_ids=tuple(adapter_ids),
                service_ms=item["service_ms"],
            )
        )
    return _normalize_scheduler_requests(tuple(requests))


def validate_adapter_scheduler_report_v1(report: dict[str, Any]) -> None:
    missing = sorted(set(ADAPTER_SCHEDULER_REPORT_V1_FIELDS) - set(report))
    if missing:
        raise ValueError(f"adapter scheduler report missing field: {missing[0]}")
    extra = sorted(set(report) - set(ADAPTER_SCHEDULER_REPORT_V1_FIELDS))
    if extra:
        raise ValueError(f"adapter scheduler report has unexpected field: {extra[0]}")
    if report["schema_version"] != 1:
        raise ValueError("adapter scheduler schema_version must be 1")
    _validate_adapter_scheduler_workload(report["workload"])
    _validate_adapter_scheduler_policy_report(report["baseline"], expected_policy="fifo")
    _validate_adapter_scheduler_policy_report(
        report["adapter_aware"],
        expected_policy="adapter_aware",
    )
    _validate_adapter_scheduler_improvement(report["improvement"])
    baseline_metrics = report["baseline"]["metrics"]
    aware_metrics = report["adapter_aware"]["metrics"]
    if report["improvement"]["p95_wait_ms_delta"] != round(
        baseline_metrics["p95_wait_ms"] - aware_metrics["p95_wait_ms"],
        6,
    ):
        raise ValueError("adapter scheduler p95 delta is inconsistent")
    if report["improvement"]["p99_wait_ms_delta"] != round(
        baseline_metrics["p99_wait_ms"] - aware_metrics["p99_wait_ms"],
        6,
    ):
        raise ValueError("adapter scheduler p99 delta is inconsistent")


def _simulate_scheduler_policy(
    requests: tuple[SchedulerRequest, ...],
    *,
    policy: str,
    cold_load_ms_by_adapter: dict[str, float],
    initial_cached_adapter_sets: tuple[tuple[str, ...], ...],
    cache_capacity: int,
    batch_window_ms: float,
    max_deferral_ms: float,
) -> dict[str, Any]:
    pending = list(enumerate(requests))
    current_ms = requests[0].arrival_ms if requests else 0.0
    cache: OrderedDict[tuple[str, ...], None] = OrderedDict()
    for adapter_set in initial_cached_adapter_sets:
        if adapter_set:
            cache[adapter_set] = None
            cache.move_to_end(adapter_set)
            while len(cache) > cache_capacity:
                cache.popitem(last=False)

    timeline: list[SchedulerTimelineEntry] = []
    batch_id = 0
    while pending:
        ready_indexes = [
            index
            for index, (_original_index, request) in enumerate(pending)
            if request.arrival_ms <= current_ms
        ]
        if not ready_indexes:
            current_ms = min(request.arrival_ms for _original_index, request in pending)
            continue

        if policy == "fifo":
            batch_indexes = [ready_indexes[0]]
        elif policy == "adapter_aware":
            chosen_set = _choose_adapter_aware_set(
                [pending[index] for index in ready_indexes],
                current_ms=current_ms,
                cache=cache,
                cold_load_ms_by_adapter=cold_load_ms_by_adapter,
                max_deferral_ms=max_deferral_ms,
            )
            batch_indexes = [
                index
                for index in ready_indexes
                if pending[index][1].adapter_set() == chosen_set
                and pending[index][1].arrival_ms <= current_ms + batch_window_ms
            ]
        else:
            raise ValueError(f"unsupported adapter scheduler policy: {policy}")

        selected = [pending[index] for index in batch_indexes]
        selected.sort(key=lambda item: (item[1].arrival_ms, item[0]))
        adapter_set = selected[0][1].adapter_set()
        cache_hit = not adapter_set or adapter_set in cache
        load_ms = 0.0 if cache_hit else _adapter_set_cold_load_ms(
            adapter_set,
            cold_load_ms_by_adapter,
        )
        dispatch_ms = current_ms
        service_cursor_ms = dispatch_ms + load_ms

        if adapter_set:
            cache[adapter_set] = None
            cache.move_to_end(adapter_set)
            while len(cache) > cache_capacity:
                cache.popitem(last=False)

        remove_indexes = set(batch_indexes)
        pending = [item for index, item in enumerate(pending) if index not in remove_indexes]

        for batch_position, (_original_index, request) in enumerate(selected):
            first_token_ms = service_cursor_ms
            finish_ms = first_token_ms + request.service_ms
            timeline.append(
                SchedulerTimelineEntry(
                    request_id=request.request_id,
                    adapter_set=adapter_set,
                    arrival_ms=request.arrival_ms,
                    batch_id=batch_id,
                    batch_position=batch_position,
                    dispatch_ms=dispatch_ms,
                    load_ms=load_ms,
                    first_token_ms=_non_negative_ms("first_token_ms", first_token_ms),
                    finish_ms=_non_negative_ms("finish_ms", finish_ms),
                    wait_ms=_non_negative_ms("wait_ms", first_token_ms - request.arrival_ms),
                    service_ms=request.service_ms,
                    cache_hit=cache_hit,
                    policy=policy,
                )
            )
            service_cursor_ms = finish_ms

        current_ms = service_cursor_ms
        batch_id += 1

    policy_report = {
        "policy": policy,
        "metrics": _adapter_scheduler_metrics(policy, timeline),
        "timeline": [entry.to_json() for entry in timeline],
    }
    _validate_adapter_scheduler_policy_report(policy_report, expected_policy=policy)
    return policy_report


def _choose_adapter_aware_set(
    ready: list[tuple[int, SchedulerRequest]],
    *,
    current_ms: float,
    cache: OrderedDict[tuple[str, ...], None],
    cold_load_ms_by_adapter: dict[str, float],
    max_deferral_ms: float,
) -> tuple[str, ...]:
    oldest_original, oldest_request = min(ready, key=lambda item: (item[1].arrival_ms, item[0]))
    if current_ms - oldest_request.arrival_ms >= max_deferral_ms:
        return oldest_request.adapter_set()

    groups: dict[tuple[str, ...], list[tuple[int, SchedulerRequest]]] = {}
    for item in ready:
        groups.setdefault(item[1].adapter_set(), []).append(item)

    warm_groups = {
        adapter_set: items
        for adapter_set, items in groups.items()
        if not adapter_set or adapter_set in cache
    }
    if warm_groups:
        return min(
            warm_groups,
            key=lambda adapter_set: (
                -len(warm_groups[adapter_set]),
                min(item[1].arrival_ms for item in warm_groups[adapter_set]),
                list(adapter_set),
            ),
        )

    return min(
        groups,
        key=lambda adapter_set: (
            -len(groups[adapter_set]),
            _adapter_set_cold_load_ms(adapter_set, cold_load_ms_by_adapter),
            min(item[1].arrival_ms for item in groups[adapter_set]),
            list(adapter_set),
        ),
    )


def _adapter_scheduler_metrics(
    policy: str,
    timeline: list[SchedulerTimelineEntry],
) -> dict[str, Any]:
    waits = [entry.wait_ms for entry in timeline]
    request_count = len(timeline)
    batch_ids = {entry.batch_id for entry in timeline}
    cold_batch_ids = {
        entry.batch_id
        for entry in timeline
        if not entry.cache_hit and entry.batch_position == 0
    }
    load_by_batch = {
        entry.batch_id: entry.load_ms
        for entry in timeline
        if entry.batch_position == 0
    }
    metrics = {
        "policy": policy,
        "request_count": request_count,
        "batches": len(batch_ids),
        "cache_hits": sum(1 for entry in timeline if entry.cache_hit),
        "cache_misses": sum(1 for entry in timeline if not entry.cache_hit),
        "cold_load_events": len(cold_batch_ids),
        "total_cold_load_ms": round(sum(load_by_batch[batch_id] for batch_id in cold_batch_ids), 6),
        "makespan_ms": round(max((entry.finish_ms for entry in timeline), default=0.0), 6),
        "avg_wait_ms": round(sum(waits) / request_count, 6) if request_count else 0.0,
        "p50_wait_ms": _nearest_rank_percentile(waits, 50.0),
        "p95_wait_ms": _nearest_rank_percentile(waits, 95.0),
        "p99_wait_ms": _nearest_rank_percentile(waits, 99.0),
        "max_wait_ms": round(max(waits), 6) if waits else 0.0,
    }
    _validate_adapter_scheduler_metrics(metrics, expected_policy=policy)
    return metrics


def _adapter_scheduler_improvement(
    baseline_metrics: dict[str, Any],
    aware_metrics: dict[str, Any],
) -> dict[str, Any]:
    improvement = {
        "avg_wait_ms_delta": round(
            baseline_metrics["avg_wait_ms"] - aware_metrics["avg_wait_ms"],
            6,
        ),
        "p95_wait_ms_delta": round(
            baseline_metrics["p95_wait_ms"] - aware_metrics["p95_wait_ms"],
            6,
        ),
        "p99_wait_ms_delta": round(
            baseline_metrics["p99_wait_ms"] - aware_metrics["p99_wait_ms"],
            6,
        ),
        "max_wait_ms_delta": round(
            baseline_metrics["max_wait_ms"] - aware_metrics["max_wait_ms"],
            6,
        ),
        "makespan_ms_delta": round(
            baseline_metrics["makespan_ms"] - aware_metrics["makespan_ms"],
            6,
        ),
        "lower_p95": aware_metrics["p95_wait_ms"] < baseline_metrics["p95_wait_ms"],
        "lower_p99": aware_metrics["p99_wait_ms"] < baseline_metrics["p99_wait_ms"],
    }
    _validate_adapter_scheduler_improvement(improvement)
    return improvement


def _normalize_scheduler_requests(
    requests: tuple[SchedulerRequest, ...],
) -> tuple[SchedulerRequest, ...]:
    if not requests:
        raise ValueError("adapter scheduler requires at least one request")
    normalized: list[SchedulerRequest] = []
    seen: set[str] = set()
    for index, request in enumerate(requests):
        if not isinstance(request, SchedulerRequest):
            raise ValueError(f"adapter scheduler request[{index}] must be SchedulerRequest")
        if not isinstance(request.request_id, str) or not request.request_id.strip():
            raise ValueError(f"adapter scheduler request[{index}] request_id must be non-empty")
        if request.request_id in seen:
            raise ValueError(f"duplicate adapter scheduler request_id: {request.request_id}")
        seen.add(request.request_id)
        arrival_ms = _non_negative_ms(f"request[{index}].arrival_ms", request.arrival_ms)
        service_ms = _non_negative_ms(f"request[{index}].service_ms", request.service_ms)
        if service_ms <= 0:
            raise ValueError(f"request[{index}].service_ms must be positive")
        normalized.append(
            SchedulerRequest(
                request_id=request.request_id.strip(),
                arrival_ms=arrival_ms,
                adapter_ids=request.adapter_set(),
                service_ms=service_ms,
            )
        )
    return tuple(sorted(normalized, key=lambda item: (item.arrival_ms, item.request_id)))


def _normalize_adapter_set(adapter_ids: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    if not isinstance(adapter_ids, (tuple, list)):
        raise ValueError("adapter set must be an array or tuple")
    normalized: list[str] = []
    for adapter_id in adapter_ids:
        if not isinstance(adapter_id, str) or not adapter_id.strip():
            raise ValueError("adapter set entries must be non-empty strings")
        normalized.append(adapter_id.strip())
    return tuple(sorted(dict.fromkeys(normalized)))


def _normalize_cold_load_ms(cold_load_ms_by_adapter: dict[str, float]) -> dict[str, float]:
    if not isinstance(cold_load_ms_by_adapter, dict) or not cold_load_ms_by_adapter:
        raise ValueError("cold_load_ms_by_adapter must be a non-empty object")
    normalized: dict[str, float] = {}
    for adapter_id, load_ms in cold_load_ms_by_adapter.items():
        if not isinstance(adapter_id, str) or not adapter_id.strip():
            raise ValueError("cold_load_ms_by_adapter keys must be non-empty strings")
        normalized[adapter_id.strip()] = _non_negative_ms(
            f"cold_load_ms_by_adapter.{adapter_id}",
            load_ms,
        )
    return normalized


def _adapter_set_cold_load_ms(
    adapter_set: tuple[str, ...],
    cold_load_ms_by_adapter: dict[str, float],
) -> float:
    missing = [adapter_id for adapter_id in adapter_set if adapter_id not in cold_load_ms_by_adapter]
    if missing:
        raise ValueError(f"missing cold load cost for adapter: {missing[0]}")
    return round(sum(cold_load_ms_by_adapter[adapter_id] for adapter_id in adapter_set), 6)


def _nearest_rank_percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil((percentile / 100.0) * len(ordered)) - 1))
    return round(ordered[rank], 6)


def _validate_adapter_scheduler_workload(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("adapter scheduler workload must be an object")
    missing = sorted(set(ADAPTER_SCHEDULER_WORKLOAD_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"adapter scheduler workload missing field: {missing[0]}")
    extra = sorted(set(value) - set(ADAPTER_SCHEDULER_WORKLOAD_V1_FIELDS))
    if extra:
        raise ValueError(f"adapter scheduler workload has unexpected field: {extra[0]}")
    if not isinstance(value["request_count"], int) or value["request_count"] <= 0:
        raise ValueError("adapter scheduler workload request_count must be positive")
    if not isinstance(value["cache_capacity"], int) or value["cache_capacity"] <= 0:
        raise ValueError("adapter scheduler workload cache_capacity must be positive")
    for field in ("batch_window_ms", "max_deferral_ms"):
        if not isinstance(value[field], (int, float)) or isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler workload {field} must be numeric")
        if value[field] < 0:
            raise ValueError(f"adapter scheduler workload {field} must be non-negative")
    _validate_adapter_set_array(value["adapter_sets"], "workload.adapter_sets")
    _validate_adapter_set_array(
        value["initial_cached_adapter_sets"],
        "workload.initial_cached_adapter_sets",
    )
    _normalize_cold_load_ms(value["cold_load_ms_by_adapter"])


def _validate_adapter_scheduler_policy_report(value: Any, *, expected_policy: str) -> None:
    if not isinstance(value, dict):
        raise ValueError("adapter scheduler policy report must be an object")
    missing = sorted(set(ADAPTER_SCHEDULER_POLICY_REPORT_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"adapter scheduler policy report missing field: {missing[0]}")
    extra = sorted(set(value) - set(ADAPTER_SCHEDULER_POLICY_REPORT_V1_FIELDS))
    if extra:
        raise ValueError(f"adapter scheduler policy report has unexpected field: {extra[0]}")
    if value["policy"] != expected_policy:
        raise ValueError(f"adapter scheduler policy must be {expected_policy}")
    _validate_adapter_scheduler_metrics(value["metrics"], expected_policy=expected_policy)
    timeline = value["timeline"]
    if not isinstance(timeline, list) or not timeline:
        raise ValueError("adapter scheduler timeline must be a non-empty array")
    for index, event in enumerate(timeline):
        _validate_adapter_scheduler_timeline_entry(event, index=index, expected_policy=expected_policy)
    if value["metrics"]["request_count"] != len(timeline):
        raise ValueError("adapter scheduler metrics request_count differs from timeline")


def _validate_adapter_scheduler_metrics(value: Any, *, expected_policy: str) -> None:
    if not isinstance(value, dict):
        raise ValueError("adapter scheduler metrics must be an object")
    missing = sorted(set(ADAPTER_SCHEDULER_METRICS_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"adapter scheduler metrics missing field: {missing[0]}")
    extra = sorted(set(value) - set(ADAPTER_SCHEDULER_METRICS_V1_FIELDS))
    if extra:
        raise ValueError(f"adapter scheduler metrics has unexpected field: {extra[0]}")
    if value["policy"] != expected_policy:
        raise ValueError(f"adapter scheduler metrics policy must be {expected_policy}")
    for field in (
        "request_count",
        "batches",
        "cache_hits",
        "cache_misses",
        "cold_load_events",
    ):
        if not isinstance(value[field], int) or isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler metrics {field} must be an integer")
        if value[field] < 0:
            raise ValueError(f"adapter scheduler metrics {field} must be non-negative")
    for field in (
        "total_cold_load_ms",
        "makespan_ms",
        "avg_wait_ms",
        "p50_wait_ms",
        "p95_wait_ms",
        "p99_wait_ms",
        "max_wait_ms",
    ):
        if not isinstance(value[field], (int, float)) or isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler metrics {field} must be numeric")
        if value[field] < 0:
            raise ValueError(f"adapter scheduler metrics {field} must be non-negative")
    if value["request_count"] <= 0:
        raise ValueError("adapter scheduler metrics request_count must be positive")


def _validate_adapter_scheduler_timeline_entry(
    value: Any,
    *,
    index: int,
    expected_policy: str,
) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"adapter scheduler timeline[{index}] must be an object")
    missing = sorted(set(ADAPTER_SCHEDULER_TIMELINE_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"adapter scheduler timeline[{index}] missing field: {missing[0]}")
    extra = sorted(set(value) - set(ADAPTER_SCHEDULER_TIMELINE_V1_FIELDS))
    if extra:
        raise ValueError(f"adapter scheduler timeline[{index}] has unexpected field: {extra[0]}")
    if value["policy"] != expected_policy:
        raise ValueError(f"adapter scheduler timeline[{index}] policy must be {expected_policy}")
    if not isinstance(value["request_id"], str) or not value["request_id"]:
        raise ValueError(f"adapter scheduler timeline[{index}] request_id must be non-empty")
    _normalize_adapter_set(value["adapter_set"])
    for field in ("batch_id", "batch_position"):
        if not isinstance(value[field], int) or isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler timeline[{index}] {field} must be an integer")
        if value[field] < 0:
            raise ValueError(f"adapter scheduler timeline[{index}] {field} must be non-negative")
    for field in (
        "arrival_ms",
        "dispatch_ms",
        "load_ms",
        "first_token_ms",
        "finish_ms",
        "wait_ms",
        "service_ms",
    ):
        if not isinstance(value[field], (int, float)) or isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler timeline[{index}] {field} must be numeric")
        if value[field] < 0:
            raise ValueError(f"adapter scheduler timeline[{index}] {field} must be non-negative")
    if value["finish_ms"] < value["first_token_ms"]:
        raise ValueError(f"adapter scheduler timeline[{index}] finish precedes first token")
    if not isinstance(value["cache_hit"], bool):
        raise ValueError(f"adapter scheduler timeline[{index}] cache_hit must be boolean")


def _validate_adapter_scheduler_improvement(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("adapter scheduler improvement must be an object")
    missing = sorted(set(ADAPTER_SCHEDULER_IMPROVEMENT_V1_FIELDS) - set(value))
    if missing:
        raise ValueError(f"adapter scheduler improvement missing field: {missing[0]}")
    extra = sorted(set(value) - set(ADAPTER_SCHEDULER_IMPROVEMENT_V1_FIELDS))
    if extra:
        raise ValueError(f"adapter scheduler improvement has unexpected field: {extra[0]}")
    for field in (
        "avg_wait_ms_delta",
        "p95_wait_ms_delta",
        "p99_wait_ms_delta",
        "max_wait_ms_delta",
        "makespan_ms_delta",
    ):
        if not isinstance(value[field], (int, float)) or isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler improvement {field} must be numeric")
    for field in ("lower_p95", "lower_p99"):
        if not isinstance(value[field], bool):
            raise ValueError(f"adapter scheduler improvement {field} must be boolean")


def _validate_adapter_set_array(value: Any, context: str) -> None:
    if not isinstance(value, list):
        raise ValueError(f"adapter scheduler {context} must be an array")
    for index, adapter_set in enumerate(value):
        if not isinstance(adapter_set, list):
            raise ValueError(f"adapter scheduler {context}[{index}] must be an array")
        _normalize_adapter_set(adapter_set)


def _safe_request_id(value: str) -> str:
    candidate = re.sub(r"[^A-Za-z0-9_]+", "_", value.strip())
    candidate = candidate.strip("_").lower()
    return candidate or "case"


def validate_benchmark_v1_record(record: dict[str, Any]) -> None:
    missing = sorted(set(BENCHMARK_V1_FIELDS) - set(record))
    if missing:
        raise ValueError(f"benchmark v1 record missing field: {missing[0]}")
    extra = sorted(set(record) - set(BENCHMARK_V1_FIELDS))
    if extra:
        raise ValueError(f"benchmark v1 record has unexpected field: {extra[0]}")

    for field in (
        "adapter",
        "domain",
        "status",
        "backend",
        "base_model_id",
        "prompt_hash",
    ):
        if not isinstance(record[field], str) or not record[field]:
            raise ValueError(f"benchmark v1 {field} must be a non-empty string")
    if not re.fullmatch(r"[a-f0-9]{64}", record["prompt_hash"]):
        raise ValueError("benchmark v1 prompt_hash must be a 64-char sha256 hex string")
    for field in (
        "size_mib",
        "load_ms",
        "mmap_ms",
        "prefetch_ms",
        "attach_ms",
        "first_token_ms",
        "generate_ms",
        "detach_ms",
        "mapped_mib",
        "rss_mib",
    ):
        if not isinstance(record[field], (int, float)) or isinstance(record[field], bool):
            raise ValueError(f"benchmark v1 {field} must be numeric")
        if record[field] < 0:
            raise ValueError(f"benchmark v1 {field} must be non-negative")
    if not isinstance(record["cache_items"], int) or isinstance(record["cache_items"], bool):
        raise ValueError("benchmark v1 cache_items must be an integer")
    if record["cache_items"] < 0:
        raise ValueError("benchmark v1 cache_items must be non-negative")
    if not isinstance(record["prefetch_bytes"], int) or isinstance(
        record["prefetch_bytes"],
        bool,
    ):
        raise ValueError("benchmark v1 prefetch_bytes must be an integer")
    if record["prefetch_bytes"] < 0:
        raise ValueError("benchmark v1 prefetch_bytes must be non-negative")
    for field in ("cache_hit", "kv_reuse_hit", "ok"):
        if not isinstance(record[field], bool):
            raise ValueError(f"benchmark v1 {field} must be boolean")
    for field in ("kv_cache_bytes", "kv_reuse_tokens"):
        if not isinstance(record[field], int) or isinstance(record[field], bool):
            raise ValueError(f"benchmark v1 {field} must be an integer")
        if record[field] < 0:
            raise ValueError(f"benchmark v1 {field} must be non-negative")
    if record["kv_reuse_hit"] and record["kv_reuse_tokens"] == 0:
        raise ValueError("benchmark v1 kv_reuse_tokens must be positive on reuse hit")


def benchmark_v1_json(record: dict[str, Any]) -> str:
    validate_benchmark_v1_record(record)
    return json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def benchmark_v1_records_json(records: tuple[dict[str, Any], ...] | list[dict[str, Any]]) -> str:
    for record in records:
        validate_benchmark_v1_record(record)
    return json.dumps(list(records), indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def write_benchmark_v1_json(record: dict[str, Any], path: str | Path) -> None:
    output_path = Path(path)
    output_path.write_text(benchmark_v1_json(record), encoding="utf-8")


def routing_telemetry_v1_event(
    *,
    request_id: str,
    created_at: str,
    router: str,
    backend: str,
    base_model_id: str,
    prompt: str,
    top_k: int,
    domain_candidates: tuple[RouterDomainCandidate, ...],
    selected_adapters: tuple[RouterAdapterCandidate, ...],
    cache_hits: dict[str, bool],
    cache_stats: AdapterCacheStats | None,
    route_ms: float | int,
    registry_ms: float | int = 0.0,
    cache_ms: float | int = 0.0,
    attach_ms: float | int = 0.0,
    total_ms: float | int | None = None,
    user_outcome: dict[str, Any] | None = None,
    eval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one JSONL-ready routing telemetry event."""

    if top_k <= 0:
        raise ValueError(f"top_k must be positive, got {top_k}")

    selected_json: list[dict[str, Any]] = []
    for candidate in selected_adapters:
        if candidate.adapter_id not in cache_hits:
            raise ValueError(f"missing cache hit state for adapter: {candidate.adapter_id}")
        cache_hit = cache_hits[candidate.adapter_id]
        if not isinstance(cache_hit, bool):
            raise ValueError(f"cache hit state must be boolean for adapter: {candidate.adapter_id}")
        item = candidate.to_json()
        item["cache_hit"] = cache_hit
        selected_json.append(item)

    latency = {
        "route_ms": _non_negative_ms("route_ms", route_ms),
        "registry_ms": _non_negative_ms("registry_ms", registry_ms),
        "cache_ms": _non_negative_ms("cache_ms", cache_ms),
        "attach_ms": _non_negative_ms("attach_ms", attach_ms),
    }
    if total_ms is None:
        total_ms = sum(latency.values())
    latency["total_ms"] = _non_negative_ms("total_ms", total_ms)

    if cache_stats is None:
        cache = {
            "cache_items": 0,
            "evictions": 0,
            "hits": sum(1 for hit in cache_hits.values() if hit),
            "mapped_mib": 0.0,
            "misses": sum(1 for hit in cache_hits.values() if not hit),
            "rss_mib": 0.0,
        }
    else:
        cache = {
            "cache_items": cache_stats.cache_items,
            "evictions": cache_stats.evictions,
            "hits": cache_stats.hits,
            "mapped_mib": cache_stats.mapped_mib,
            "misses": cache_stats.misses,
            "rss_mib": cache_stats.rss_mib,
        }

    event: dict[str, Any] = {
        "event_type": "adapter_routing",
        "schema_version": 1,
        "request_id": request_id,
        "created_at": created_at,
        "router": router,
        "backend": backend,
        "base_model_id": base_model_id,
        "prompt_hash": prompt_sha256(prompt),
        "top_k": top_k,
        "domain_candidates": [candidate.to_json() for candidate in domain_candidates],
        "selected_adapters": selected_json,
        "cache": cache,
        "latency_ms": latency,
        "user_outcome": user_outcome
        if user_outcome is not None
        else {"accepted": None, "rating": None, "label": None},
        "eval": eval if eval is not None else {"eval_name": None, "eval_score": None, "passed": None},
    }
    ordered = {field: event[field] for field in ROUTING_TELEMETRY_V1_FIELDS}
    validate_routing_telemetry_v1_event(ordered)
    return ordered


def validate_routing_telemetry_v1_event(event: dict[str, Any]) -> None:
    missing = sorted(set(ROUTING_TELEMETRY_V1_FIELDS) - set(event))
    if missing:
        raise ValueError(f"routing telemetry v1 event missing field: {missing[0]}")
    extra = sorted(set(event) - set(ROUTING_TELEMETRY_V1_FIELDS))
    if extra:
        raise ValueError(f"routing telemetry v1 event has unexpected field: {extra[0]}")

    if event["event_type"] != "adapter_routing":
        raise ValueError("routing telemetry v1 event_type must be adapter_routing")
    if event["schema_version"] != 1:
        raise ValueError("routing telemetry v1 schema_version must be 1")

    for field in ("request_id", "created_at", "router", "backend", "base_model_id", "prompt_hash"):
        if not isinstance(event[field], str) or not event[field]:
            raise ValueError(f"routing telemetry v1 {field} must be a non-empty string")
    if not re.fullmatch(r"[a-f0-9]{64}", event["prompt_hash"]):
        raise ValueError("routing telemetry v1 prompt_hash must be a 64-char sha256 hex string")
    if not isinstance(event["top_k"], int) or isinstance(event["top_k"], bool):
        raise ValueError("routing telemetry v1 top_k must be an integer")
    if event["top_k"] <= 0:
        raise ValueError("routing telemetry v1 top_k must be positive")

    if not isinstance(event["domain_candidates"], list):
        raise ValueError("routing telemetry v1 domain_candidates must be an array")
    for index, candidate in enumerate(event["domain_candidates"]):
        _validate_router_domain_json(candidate, f"domain_candidates[{index}]")

    if not isinstance(event["selected_adapters"], list):
        raise ValueError("routing telemetry v1 selected_adapters must be an array")
    for index, candidate in enumerate(event["selected_adapters"]):
        _validate_router_adapter_json(candidate, f"selected_adapters[{index}]")
        if "cache_hit" not in candidate:
            raise ValueError(f"routing telemetry v1 selected_adapters[{index}] missing cache_hit")
        if not isinstance(candidate["cache_hit"], bool):
            raise ValueError(
                f"routing telemetry v1 selected_adapters[{index}].cache_hit must be boolean"
            )

    _validate_routing_cache_json(event["cache"])
    _validate_routing_latency_json(event["latency_ms"])
    _validate_routing_user_outcome_json(event["user_outcome"])
    _validate_routing_eval_json(event["eval"])


def routing_telemetry_v1_jsonl(
    events: tuple[dict[str, Any], ...] | list[dict[str, Any]],
) -> str:
    lines: list[str] = []
    for event in events:
        validate_routing_telemetry_v1_event(event)
        lines.append(json.dumps(event, sort_keys=True, ensure_ascii=True))
    return "\n".join(lines) + ("\n" if lines else "")


def write_routing_telemetry_jsonl(
    events: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    path: str | Path,
    *,
    append: bool = False,
) -> None:
    output_path = Path(path)
    mode = "a" if append else "w"
    with output_path.open(mode, encoding="utf-8") as handle:
        handle.write(routing_telemetry_v1_jsonl(events))


def _validate_router_domain_json(value: Any, context: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"routing telemetry v1 {context} must be an object")
    required = {"domain", "matched_keywords", "rationale", "score"}
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"routing telemetry v1 {context} missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"routing telemetry v1 {context} has unexpected field: {extra[0]}")
    if not isinstance(value["domain"], str) or not value["domain"]:
        raise ValueError(f"routing telemetry v1 {context}.domain must be a non-empty string")
    if not isinstance(value["score"], (int, float)) or isinstance(value["score"], bool):
        raise ValueError(f"routing telemetry v1 {context}.score must be numeric")
    if value["score"] < 0:
        raise ValueError(f"routing telemetry v1 {context}.score must be non-negative")
    _validate_string_array(value["matched_keywords"], f"{context}.matched_keywords")
    _validate_string_array(value["rationale"], f"{context}.rationale")


def _validate_router_adapter_json(value: Any, context: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"routing telemetry v1 {context} must be an object")
    required = {
        "adapter_id",
        "base_model_id",
        "cache_hit",
        "domain",
        "rationale",
        "score",
        "status",
        "version",
    }
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"routing telemetry v1 {context} missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"routing telemetry v1 {context} has unexpected field: {extra[0]}")
    for field in ("adapter_id", "base_model_id", "domain", "status", "version"):
        if not isinstance(value[field], str) or not value[field]:
            raise ValueError(f"routing telemetry v1 {context}.{field} must be a non-empty string")
    if value["status"] not in AdapterRegistry._STATUS_ORDER:
        raise ValueError(f"routing telemetry v1 {context}.status is unsupported")
    if not isinstance(value["score"], (int, float)) or isinstance(value["score"], bool):
        raise ValueError(f"routing telemetry v1 {context}.score must be numeric")
    if value["score"] < 0:
        raise ValueError(f"routing telemetry v1 {context}.score must be non-negative")
    _validate_string_array(value["rationale"], f"{context}.rationale")


def _validate_routing_cache_json(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("routing telemetry v1 cache must be an object")
    required = {"cache_items", "evictions", "hits", "mapped_mib", "misses", "rss_mib"}
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"routing telemetry v1 cache missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"routing telemetry v1 cache has unexpected field: {extra[0]}")
    for field in ("cache_items", "evictions", "hits", "misses"):
        if not isinstance(value[field], int) or isinstance(value[field], bool):
            raise ValueError(f"routing telemetry v1 cache.{field} must be an integer")
        if value[field] < 0:
            raise ValueError(f"routing telemetry v1 cache.{field} must be non-negative")
    for field in ("mapped_mib", "rss_mib"):
        if not isinstance(value[field], (int, float)) or isinstance(value[field], bool):
            raise ValueError(f"routing telemetry v1 cache.{field} must be numeric")
        if value[field] < 0:
            raise ValueError(f"routing telemetry v1 cache.{field} must be non-negative")


def _validate_routing_latency_json(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("routing telemetry v1 latency_ms must be an object")
    required = {"attach_ms", "cache_ms", "registry_ms", "route_ms", "total_ms"}
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"routing telemetry v1 latency_ms missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"routing telemetry v1 latency_ms has unexpected field: {extra[0]}")
    for field in required:
        if not isinstance(value[field], (int, float)) or isinstance(value[field], bool):
            raise ValueError(f"routing telemetry v1 latency_ms.{field} must be numeric")
        if value[field] < 0:
            raise ValueError(f"routing telemetry v1 latency_ms.{field} must be non-negative")


def _validate_routing_user_outcome_json(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("routing telemetry v1 user_outcome must be an object")
    required = {"accepted", "label", "rating"}
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"routing telemetry v1 user_outcome missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"routing telemetry v1 user_outcome has unexpected field: {extra[0]}")
    if value["accepted"] is not None and not isinstance(value["accepted"], bool):
        raise ValueError("routing telemetry v1 user_outcome.accepted must be boolean or null")
    if value["label"] is not None and (
        not isinstance(value["label"], str) or not value["label"]
    ):
        raise ValueError("routing telemetry v1 user_outcome.label must be non-empty string or null")
    if value["rating"] is not None:
        if not isinstance(value["rating"], int) or isinstance(value["rating"], bool):
            raise ValueError("routing telemetry v1 user_outcome.rating must be integer or null")
        if value["rating"] < 1 or value["rating"] > 5:
            raise ValueError("routing telemetry v1 user_outcome.rating must be in 1..5")


def _validate_routing_eval_json(value: Any) -> None:
    if not isinstance(value, dict):
        raise ValueError("routing telemetry v1 eval must be an object")
    required = {"eval_name", "eval_score", "passed"}
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(f"routing telemetry v1 eval missing field: {missing[0]}")
    extra = sorted(set(value) - required)
    if extra:
        raise ValueError(f"routing telemetry v1 eval has unexpected field: {extra[0]}")
    if value["eval_name"] is not None and (
        not isinstance(value["eval_name"], str) or not value["eval_name"]
    ):
        raise ValueError("routing telemetry v1 eval.eval_name must be non-empty string or null")
    if value["eval_score"] is not None:
        if not isinstance(value["eval_score"], (int, float)) or isinstance(value["eval_score"], bool):
            raise ValueError("routing telemetry v1 eval.eval_score must be numeric or null")
    if value["passed"] is not None and not isinstance(value["passed"], bool):
        raise ValueError("routing telemetry v1 eval.passed must be boolean or null")


def _validate_string_array(value: Any, context: str) -> None:
    if not isinstance(value, list):
        raise ValueError(f"routing telemetry v1 {context} must be an array")
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item:
            raise ValueError(
                f"routing telemetry v1 {context}[{index}] must be a non-empty string"
            )
