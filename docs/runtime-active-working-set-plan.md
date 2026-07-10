# Runtime Active Working Set Plan

Task: 15.16 Runtime Active Working Set Plan Contract.

This document defines a no-side-effect active-working-set plan contract for one
audited job in the single-user local 2T adapter runtime. It turns the accepted
15.15 audit snapshot and indexed runtime metadata into a deterministic list of
external disk-resident parameter refs that a later runner may open through
mmap/cache policy. It is not a model loader, backend runner, artifact reader,
ledger appender, daemon, GUI, OS shell, app runtime, or supervisor.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, a tiny JSON
fixture, and validators. Runtime ledgers, generated artifacts, model weights,
large adapter payloads, raw prompt text, generated response text, private
prompt bodies, and copied external runtime state remain outside the repository.

## Inputs

`flux/runtime_active_working_set_plan.py` consumes caller-provided metadata
records only:

- one accepted 15.15 `runtime_job_audit_snapshot` plan with
  `would_accept_snapshot: true`, `snapshot_metadata`, and
  `audit_snapshot_hash`;
- indexed runtime metadata for base models, adapters, optional experts,
  optional small models, backends, and cache eviction candidates;
- one candidate active-working-set plan for the same job.

The helper does not open artifact files, read generated response text, read raw
prompt text, mmap/load model weights, mmap/load adapter payloads, inspect
private prompt bodies, copy external runtime state into the repository, append
the ledger, invoke a backend, create files or directories, or mutate the
external runtime root.

## Plan Binding

The active-working-set plan metadata must bind:

- `working_set_plan_id`;
- `job_id`;
- `created_at`;
- `audit_snapshot_hash`;
- `prompt_hash`;
- `requested_domains`;
- `router_decision`;
- `adapter_ids`;
- `backend`;
- `base_model_id`;
- `base_model_path_ref`;
- `cache_policy`;
- fixed `runtime_state_root`;
- `mmap_policy`;
- `resident_memory_budget_bytes`;
- `planned_mmap_bytes`;
- `planned_resident_bytes`;
- `load_order`;
- `working_set_items`;
- `eviction_candidates`;
- structured `blocked_reasons`.

The `audit_snapshot_hash`, job ids, prompt hash, requested domains, router
decision, selected adapters, backend, base model id, base model path ref, and
cache policy must exactly match the accepted 15.15 snapshot metadata. The
backend must be present and available in the backend index, and the cache
policy must be a known local mmap policy such as `mmap_lru`.

## Working Set Items

Each `working_set_items` entry describes only external path refs and bounded
metadata for a disk-resident parameter item:

- `item_id`;
- `item_kind` of `base_model`, `adapter`, `expert`, or `small_model`;
- `source_index`;
- external `path_ref`;
- `expected_byte_count`;
- `resident_byte_count`;
- `mmap_read_mode`;
- `attach_order`;
- `cache_key`;
- `compatibility_hash`.

All parameter refs must use `external_runtime_state_ref`, the fixed root,
canonical `runtime-state://<relative_path>` URI form, non-absolute
`relative_path`, and `payload_present_in_repo: false`. Base model refs must
stay under `models/base/`; adapter refs must stay under `adapters/`; expert
refs must stay under `experts/`; small model refs must stay under
`small_models/`.

The initial validator exercises base-model and selected-adapter items. The
contract reserves the same item shape for future expert and small-model rows
without loading or copying those payloads.

## Rejections

The working-set contract rejects:

- missing or malformed accepted 15.15 audit plans;
- mismatched `audit_snapshot_hash`;
- mismatched `job_id`;
- mismatched `prompt_hash`;
- mismatched requested domains or router decision;
- mismatched adapter ids;
- mismatched backend;
- mismatched base model refs;
- mismatched cache policy;
- base models or selected adapters missing from runtime indexes;
- unknown, unavailable, or non-mmap-capable backends;
- unknown cache policy ids;
- repo-local payload refs;
- system-disk absolute payload refs;
- non-external model or adapter refs;
- duplicate cache keys;
- out-of-order attach plans;
- unbounded `planned_mmap_bytes`;
- mismatched mmap or resident byte totals;
- resident-memory budget overflows;
- raw prompt text, generated response text, model weights, adapter payloads,
  payload bytes, or copied external runtime state in plan metadata.

Common rejection codes include `audit_snapshot_contract_violation`,
`audit_snapshot_hash_mismatch`, `job_id_mismatch`, `prompt_hash_mismatch`,
`requested_domains_mismatch`, `router_decision_mismatch`,
`adapter_ids_mismatch`, `backend_mismatch`, `base_model_ref_mismatch`,
`cache_policy_mismatch`, `base_model_not_indexed`, `adapter_not_indexed`,
`unknown_backend_id`, `backend_unavailable`, `backend_no_mmap`,
`unknown_cache_policy`, `non_external_payload_ref`, `repo_local_payload_ref`,
`system_disk_payload_ref`, `fixed_root_mismatch`, `external_ref_path_invalid`,
`duplicate_cache_key`, `out_of_order_attach_plan`,
`working_set_items_mismatch`, `unbounded_mmap_bytes`,
`planned_mmap_bytes_mismatch`, `planned_resident_bytes_mismatch`,
`resident_memory_budget_overflow`, and `raw_text_forbidden`.

## Plan Result

The output record type is `runtime_active_working_set_plan`.

Accepted plans report:

- deterministic `would_accept_working_set_plan`;
- deterministic `working_set_plan_hash`;
- compact `working_set_metadata`;
- structured `blocked_reasons`.

The accepted `working_set_metadata` contains only ids, hashes, bounded byte
counts, external path refs, cache policy, router metadata, mmap policy, load
order, and eviction-candidate metadata. It does not inline raw prompt text,
generated response text, model weights, adapter payloads, payload bytes, or
copied external runtime state.

Side effects are always zero: zero backend invocations, zero generation, zero
ledger appends, zero artifact files opened, zero artifact files read, zero
artifact files created, zero artifact directories, zero external state
mutations, zero prompt bodies read, zero model weights loaded, zero adapter
payloads loaded, zero model file copies, zero mmap opens, zero payload bytes read,
zero downloads, and zero training runs.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_active_working_set_plan.fixture.json`.

## Validation Boundary

`flux/tests/validate_runtime_active_working_set_plan.py` confirms:

- accepted working-set plans for `flux-mlx-direct` and `llama.cpp-c-api`;
- exact 15.15 audit-snapshot binding;
- fixed external runtime root and external-only parameter path refs;
- deterministic `working_set_plan_hash`;
- bounded mmap and resident memory budgets;
- selected base model and adapter rows are resolved from runtime indexes;
- known backend and cache policy checks;
- duplicate cache-key rejection;
- out-of-order attach-plan rejection;
- repo-local, system-disk, and non-external payload-ref rejection;
- raw prompt text, generated response text, model weights, adapter payloads,
  payload bytes, and copied external runtime state exclusion;
- input and tiny fixture immutability;
- zero side effects;
- regression-gate registration.
