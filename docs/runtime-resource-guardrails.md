# Runtime Resource Guardrails

Task: 15.4 Runtime Resource Guardrail Integration.

This document defines admission checks for queued jobs in the single-user local
2T adapter runtime. It is only a control-plane contract and deterministic
validator surface. It does not define a GUI, OS shell, daemon supervisor, app
runtime, training runner, downloader, model copier, external state writer, or
long generation workflow.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. The guardrail consumes a caller-provided queued job
snapshot and budget; it does not sample the machine directly and does not write
to the external runtime state root.

## Admission Inputs

The admission helper accepts:

- a queued runtime job snapshot with `adapter_ids`, `cache_policy`, and
  `resource_snapshot`;
- a budget object with disk, RSS, swap, mmap, and cache limits.

The 15.4 `resource_snapshot` fields are:

| Field | Meaning |
| --- | --- |
| `disk_free_bytes` | Free bytes on the runtime disk at admission time. |
| `rss_bytes` | Current process resident memory bytes. |
| `swap_used_bytes` | Swap bytes attributed to the local runtime context or preflight sample. |
| `mapped_bytes` | Total mmap-backed bytes, including base model and selected adapters. |
| `adapter_cache_bytes` | Bytes currently retained by the active adapter cache. |
| `adapter_cache_items` | Count of active cached adapter items. |

`mapped_bytes` is the mmap byte field used by the existing adapter runtime
fixtures. It is the 15.4 mmap budget check.

The budget fields are:

| Field | Admission rule |
| --- | --- |
| `min_disk_free_bytes` | Reject when `disk_free_bytes` is below this value. |
| `max_rss_bytes` | Reject when `rss_bytes` exceeds this value. |
| `max_swap_used_bytes` | Reject when `swap_used_bytes` exceeds this value. |
| `max_mapped_bytes` | Reject when `mapped_bytes` exceeds this value. |
| `max_adapter_cache_bytes` | Reject when `adapter_cache_bytes` exceeds this value. |
| `max_adapter_cache_items` | Reject when `adapter_cache_items` exceeds this value. |

The job `cache_policy.max_active_adapter_bytes` must also fit within
`max_adapter_cache_bytes`, and the selected `adapter_ids` count must fit within
`max_adapter_cache_items`.

## Deterministic Helper

The executable helper is `flux/runtime_resource_guardrail.py`.

`evaluate_job_admission(job_snapshot, budget)` returns deterministic JSON-like
data:

- `admitted`: `true` when there are no violations;
- `resource_snapshot`: normalized non-negative integer fields;
- `violations`: stable objects containing `field`, `actual`, `limit`,
  `operator`, and `message`;
- `runtime_state_root`: the fixed external runtime state root.

`require_job_admission(job_snapshot, budget)` raises
`ResourceGuardrailError` when the job is over budget.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/resource_guardrails.fixture.json`.

## Validation Boundary

The 15.4 validator checks that:

- the fixture root is the fixed external runtime state root;
- scope remains a single-user local runtime control plane with no GUI, OS
  shell, daemon supervisor, app runtime, training, download, generation, or
  external state mutation;
- admitted jobs contain disk, RSS, swap, mmap byte, and cache item snapshots;
- configured over-budget cases are rejected deterministically;
- rejected cases name the expected resource field;
- invalid queued-job contracts raise `ResourceGuardrailError`;
- runtime-server fixtures are not mutated by validation;
- the regression gate includes the 15.4 validator.
