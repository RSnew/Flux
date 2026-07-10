# Runtime Job Admission Dry-Run

Task: 15.6 Runtime Job Admission Dry-Run Contract.

This document defines a read-only admission dry-run for queued jobs in the
single-user local 2T adapter runtime. It combines the 15.5 bootstrap preflight
with the 15.4 resource guardrail and request-level index checks before a job is
allowed to enter execution. It does not define a GUI, OS shell, daemon
supervisor, app runtime, training runner, downloader, model copier, ledger
writer, artifact directory creator, external state mutation step, or generation
workflow.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. The dry-run consumes already-loaded runtime-state
documents, a queued job snapshot, and a caller-provided resource budget. It
returns a deterministic admission decision and structured blocked reasons. It
never appends the job ledger, creates artifact directories, repairs runtime
state, writes external files, starts a daemon, downloads data, trains, or
generates text.

## Admission Inputs

The dry-run accepts:

- a queued runtime job snapshot with the 15.1 ledger fields;
- the fixed-root runtime-state documents validated by the 15.5 preflight;
- a 15.4 resource budget with disk, RSS, swap, mmap, and adapter-cache limits.

The queued job snapshot must keep prompt content hashed in `prompt_hash`, select
only indexed `adapter_ids`, name an indexed and available `backend`, use an
external-only `base_model_path_ref` under `models/base/`, request the backend
default mmap cache policy, and leave `artifact_paths` empty. The dry-run keeps
artifact references empty because it is not the runtime writer and must not
pre-create generated-text, log, or metrics paths.

## Dry-Run Result

`flux/runtime_job_admission.py` returns a JSON-like result:

- `record_type`: `runtime_job_admission_dry_run`;
- `task_id`: `15.6 Runtime Job Admission Dry-Run Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `dry_run_only`: `true`;
- `job_snapshot_hash`: canonical SHA-256 of the exact admitted job snapshot,
  present only when `would_admit` is `true`;
- `would_admit`: `true` only when preflight, request checks, and resource
  guardrails all pass;
- `status_on_admit`: `queued` for an admitted dry-run;
- `side_effects`: zero ledger appends, zero artifact directories, zero external
  state mutations, and no generation;
- `preflight`: the embedded 15.5 bootstrap preflight result;
- `resource_guardrail`: the embedded 15.4 resource guardrail result, or `null`
  for malformed resource contracts;
- `blocked_reasons`: stable objects with `code`, `stage`, `field`, `message`,
  and optional `details`.

Blocked reason codes are deliberately control-plane level:
`state_preflight_failed`, `request_contract_violation`,
`router_domain_mismatch`, `adapter_not_indexed`, `backend_not_indexed`,
`backend_unavailable`, `cache_policy_mismatch`, `fixed_root_mismatch`,
`non_external_payload_ref`, `artifact_path_not_empty`,
`resource_guardrail_rejected`, and `resource_guardrail_contract_error`.

The side-effect contract is explicit: zero ledger appends, zero artifact
directories, zero external state mutations, and no generation.

## Validation Boundary

The 15.6 validator checks that:

- the helper, docs, and fixtures keep the fixed external runtime root;
- scope stays limited to a single-user local runtime control plane with no GUI,
  OS shell, daemon supervisor, app runtime, training, downloads, generation,
  ledger append, artifact directory creation, or external state mutation;
- an indexed queued mmap job passes the dry-run without mutating fixtures;
- unindexed adapters, unindexed backends, over-budget resources, and failed
  bootstrap preflight state return structured blocked reasons;
- admitted results embed passing 15.5 preflight and 15.4 guardrail decisions;
- admitted results include a canonical `job_snapshot_hash` that later append
  planning can match against the exact snapshot that passed admission;
- rejected results raise `RuntimeJobAdmissionError` through the require helper;
- runtime-server fixtures remain tiny and payload-free;
- the regression gate includes the 15.6 validator.
