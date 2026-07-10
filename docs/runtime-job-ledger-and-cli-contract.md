# Runtime Job Ledger And CLI Contract

Task: 15.1 Runtime Job Ledger And CLI Contract.

This contract defines the first control surface for the single-user local
runtime server. It is scoped to read-only inspection and append-only job state
for the disk-resident adapter runtime. It does not define a GUI, OS shell,
daemon supervisor, app runtime, training runner, downloader, or long generation
workflow.

## Runtime State Root

The runtime state root is fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this phase are limited to docs, JSON schema, tiny JSON
fixtures, and validators. Model files and large adapter payloads must stay out
of the repository.

The external state layout is:

```text
runtime-server/
  status.json
  ledger/jobs.jsonl
  adapters/index.json
  backends/index.json
  artifacts/<job_id>/
```

Paths stored in repo fixtures are references into that external root. They are
not proof that a model or artifact exists in the repository. Every external
reference must keep `root`, `relative_path`, and `uri` aligned: `uri` must be
the canonical `runtime-state://<relative_path>` form for the same
`relative_path`.

## Job Ledger

The job ledger is JSON Lines at `ledger/jobs.jsonl`. Each line is a complete job
snapshot. Runtime writers append new snapshots and must not edit, truncate, or
rewrite existing lines. A status update appends another line with the same
`job_id` and a higher `ledger_seq`; read-only clients treat the highest
`ledger_seq` for a `job_id` as the latest state. `ledger_seq` must strictly
increase in ledger file order across the entire append-only JSONL stream.

Required job snapshot fields:

| Field | Contract |
| --- | --- |
| `job_id` | Stable runtime job id. |
| `created_at` | UTC creation timestamp for the job, unchanged across snapshots. |
| `prompt_hash` | SHA-256 hash of the prompt, never raw prompt text. |
| `requested_domains` | User/request domains that entered routing. |
| `router_decision` | Router strategy, selected domain, decision id, and scores. |
| `adapter_ids` | Adapter ids selected for the active working set. |
| `backend` | Runtime backend id, such as `llama.cpp-c-api` or `flux-mlx-direct`. |
| `base_model_id` | Logical base model id. |
| `base_model_path_ref` | External-root reference to the base model path. |
| `cache_policy` | Adapter mmap/cache mode and eviction policy requested for the job. |
| `status` | Current snapshot status. |
| `timings` | Queue, route, load, attach, first-token, generate, detach, and total timings. |
| `resource_snapshot` | RSS, mapped bytes, adapter cache bytes, base model mapped bytes, and disk-free bytes. |
| `artifact_paths` | External-root references to generated text, logs, and metrics, or `null`. |
| `error` | `null` for non-failed jobs or structured code/message/stage/retryable data. |

The canonical JSON schema is
`docs/runtime-job-ledger.schema.json`. A tiny JSONL fixture is
`flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl`. The negative
fixture
`flux/tests/fixtures/runtime_server/job_ledger_invalid_external_ref.fixture.jsonl`
guards against mismatched external reference `uri` and `relative_path` values.

## Read-Only CLI

The `fluxctl` contract is read-only. Commands emit deterministic JSON to stdout
and must not create, modify, delete, download, train, or generate anything.

| Command | Reads | Output |
| --- | --- | --- |
| `fluxctl status` | `status.json`, `ledger/jobs.jsonl`, `adapters/index.json`, `backends/index.json` | Runtime root, state file refs, job counts, cache summary, and backend summary. |
| `fluxctl jobs list` | `ledger/jobs.jsonl` | Latest snapshot summary for each `job_id`. |
| `fluxctl jobs show <job_id>` | `ledger/jobs.jsonl` | Latest snapshot and append history for one job. |
| `fluxctl adapters list` | `adapters/index.json` | Adapter ids, domains, tiers, and cache metadata refs. |
| `fluxctl backends list` | `backends/index.json` | Backend ids, availability flags, and capability metadata. |

The canonical CLI fixture is
`flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json`.

## 15.2 CLI Skeleton

The first implementation is `flux/fluxctl.py`. It is a read-only formatter over
the runtime state files and does not start a server, supervise a daemon, mutate
state, download data, train, or generate text. It accepts `--state-root` so
tests can point at a tiny repository fixture while the default remains the fixed
external runtime root.

The tiny fixture state for 15.2 is
`flux/tests/fixtures/runtime_server/state/`. Golden outputs for the five
contracted commands are in
`flux/tests/fixtures/runtime_server/fluxctl_expected_outputs.fixture.json`.

## 15.3 Queue State Machine

The local runtime queue state machine is defined in
`docs/runtime-job-queue-state-machine.md` and implemented by
`flux/runtime_job_state.py`. Jobs start at `queued`, may move to `running`, and
then terminate at `succeeded`, `failed`, or `cancelled`. A queued job may also
terminate directly as `failed` or `cancelled` before execution. Terminal states
have no outgoing transitions.

Every status update remains an append-only ledger snapshot with the same
`job_id` and a higher `ledger_seq`. The state machine does not start a server,
supervise a daemon, mutate runtime state, download data, train, copy model
payloads, or generate text.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_queue_state_machine.fixture.json`.

## 15.4 Resource Guardrails

Runtime job admission resource checks are defined in
`docs/runtime-resource-guardrails.md` and implemented by
`flux/runtime_resource_guardrail.py`. The guardrail consumes a queued job
snapshot and caller-provided budget, then admits or rejects the job before any
runtime execution begins.

The checks cover disk free bytes, RSS bytes, swap used bytes, mmap bytes through
the existing `mapped_bytes` field, adapter cache bytes, and adapter cache item
count. They also enforce that `cache_policy.max_active_adapter_bytes` and the
selected `adapter_ids` count fit the admission budget. The helper does not
sample the machine, start a server, mutate runtime state, download data, train,
copy model payloads, or generate text.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/resource_guardrails.fixture.json`.

## 15.5 Runtime State Bootstrap Preflight

The runtime-state bootstrap preflight is defined in
`docs/runtime-state-bootstrap-preflight.md` and implemented by
`flux/runtime_state_preflight.py`. It is a read-only shape check for the fixed
external runtime state root before a queued job can be admitted.

The preflight verifies the status document, append-only ledger path, adapter
index, backend index, artifact directory references, and external-only
base-model, adapter, and artifact refs. Missing or malformed state is returned
as structured preflight failures. The helper does not create directories,
repair files, start a server, supervise a daemon, mutate external runtime
state, download data, train, copy model payloads, or generate text.

The canonical tiny fixtures are
`flux/tests/fixtures/runtime_server/runtime_state_bootstrap_preflight.valid.fixture.json`
and
`flux/tests/fixtures/runtime_server/runtime_state_bootstrap_preflight.invalid.fixture.json`.

## 15.6 Runtime Job Admission Dry-Run

The runtime job admission dry-run is defined in
`docs/runtime-job-admission-dry-run.md` and implemented by
`flux/runtime_job_admission.py`. It combines the 15.5 bootstrap preflight, the
15.4 resource guardrail, and request-level adapter/backend/cache checks for a
queued job before runtime execution would begin.

The dry-run returns `would_admit`, a canonical `job_snapshot_hash` for admitted
snapshots, and structured `blocked_reasons` while keeping side effects at zero:
no ledger append, no artifact directory creation, no external runtime-state
mutation, no daemon startup, no download, no training, no model payload copy,
and no generation.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json`.

## 15.7 Runtime Job Ledger Append Plan

The runtime job ledger append plan is defined in
`docs/runtime-job-ledger-append-plan.md` and implemented by
`flux/runtime_job_ledger_append_plan.py`. It consumes a queued job snapshot that
has already passed the 15.6 admission dry-run, caller-provided append-only
ledger metadata, and a 15.6 admission recheck context. The planner requires the
15.6 schema/task/record markers, passing `status_on_admit`, empty blockers,
embedded passing preflight and guardrail results, and `job_snapshot_hash` to
match the exact snapshot being planned. It then recomputes the 15.6 dry-run
from the append snapshot, resource budget, and runtime-state documents before
`would_append` can become true, so a full forged admission object cannot bypass
the adapter/backend/cache index gate. It computes the fixed external
`ledger/jobs.jsonl` reference, the next `ledger_seq`, and the deterministic
hash of the exact snapshot that would be appended.

The append plan returns `would_append` and structured `blocked_reasons` while
keeping side effects at zero: no ledger append, no artifact directory creation,
no external runtime-state mutation, no daemon startup, no download, no
training, no model payload copy, and no generation.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json`.

## 15.8 Runtime Job Ledger Readback Projection

The runtime job ledger readback projection is defined in
`docs/runtime-job-ledger-readback-projection.md` and implemented by
`flux/runtime_job_readback.py`. It consumes append-only JSONL job snapshots and
derives latest-by-`job_id` state, per-job append history, and aggregate status
counts without trusting caller-provided summaries.

The projection enforces schema-valid 15.1 job fields, fixed external runtime
refs, global monotonic `ledger_seq`, stable `created_at` and `prompt_hash` per
`job_id`, known queue states, and deterministic sort order for the inputs used
by `fluxctl status`, `fluxctl jobs list`, and
`fluxctl jobs show <job_id>`.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_ledger_readback_projection.fixture.json`.

## 15.9 Runtime Job Claim Plan

The runtime job claim plan is defined in
`docs/runtime-job-claim-plan.md` and implemented by
`flux/runtime_job_claim_plan.py`. It consumes a valid 15.8 readback projection
and caller-provided append-only ledger metadata, then plans the exact future
`running` snapshot that would claim one queued job.

The planner supports deterministic oldest queued selection from the 15.8
latest-job order and explicit `job_id` selection. It requires the selected
latest state to be `queued`, enforces the known `queued` -> `running`
transition, computes the next `ledger_seq` from caller-provided ledger
metadata only after `current_max_ledger_seq` exactly matches the 15.8
projection's maximum `ledger_seq`, and emits deterministic `claim_token` and
`snapshot_hash` values without appending the ledger.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json`.

## 15.10 Runtime Job Completion Plan

The runtime job completion plan is defined in
`docs/runtime-job-completion-plan.md` and implemented by
`flux/runtime_job_completion_plan.py`. It consumes a valid 15.8 readback
projection, caller-provided append-only ledger metadata, an explicit
`job_id`, and terminal update fields, then plans the exact future `succeeded`,
`failed`, or `cancelled` snapshot that would complete one running job.

The planner requires the selected latest state to be `running`, enforces the
known `running` -> `succeeded`, `running` -> `failed`, or `running` ->
`cancelled` transition, computes the next `ledger_seq` from caller-provided
ledger metadata only after `current_max_ledger_seq` exactly matches the 15.8
projection's maximum `ledger_seq`, validates bounded `timings` and
`resource_snapshot` updates, requires external-only artifact path refs under
the fixed runtime root, requires structured `error` for failed jobs, and emits
deterministic `completion_token` and `snapshot_hash` values without appending
the ledger.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_completion_plan.fixture.json`.

## 15.11 Runtime Prompt Envelope

The runtime prompt envelope contract is defined in
`docs/runtime-prompt-envelope-contract.md` and implemented by
`flux/runtime_prompt_envelope.py`. It consumes an existing queued or running
15.1 job snapshot plus either inline tiny fixture prompt bytes/text or an
external runtime-state prompt reference, then binds that source to the
snapshot's `prompt_hash`, `requested_domains`, `router_decision.decision_id`,
`job_id`, bounded prompt size, and the fixed external runtime root.

The planner emits deterministic `would_materialize` and
`prompt_envelope_hash` values without appending the ledger, writing prompt
files, creating artifact directories, mutating external runtime state,
starting a daemon, downloading, training, copying model payloads, or generating
text. Accepted output does not echo raw inline prompt text or inline prompt
bytes.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_prompt_envelope.fixture.json`.

## 15.12 Runtime Backend Invocation Plan

The runtime backend invocation plan contract is defined in
`docs/runtime-backend-invocation-plan.md` and implemented by
`flux/runtime_backend_invocation_plan.py`. It consumes one running 15.1 job
snapshot, the successful 15.9 claim plan that produced exactly that snapshot,
one successful 15.11 prompt envelope plan for the same job and prompt hash,
bounded generation settings, and external-only artifact path refs.

The planner distinguishes the supported local backends `llama.cpp-c-api` and
`flux-mlx-direct`, requires mmap/cache intent for disk-resident parameters,
rejects repo-local model payload refs, and emits deterministic
`would_invoke`, `invocation_token`, and `invocation_plan_hash` values without
invoking a backend, appending the ledger, creating artifact directories,
mutating external runtime state, starting a daemon, downloading, training,
copying model payloads, or generating text.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json`.

## 15.13 Runtime Invocation Result Capture

The runtime invocation result capture contract is defined in
`docs/runtime-invocation-result-capture.md` and implemented by
`flux/runtime_invocation_result_capture.py`. It consumes one successful 15.12
backend invocation plan plus caller-provided future backend result metadata for
the same `job_id`, `invocation_token`, `invocation_plan_hash`, and backend.

The capture contract normalizes terminal `succeeded`, `failed`, or `cancelled`
metadata for a later 15.10 completion plan. It validates bounded timings,
bounded resource snapshots, structured errors, and external-only artifact refs
under `artifacts/<job_id>/` while keeping raw prompts, generated response text,
model payloads, adapter payloads, and copied runtime state out of the
repository and ledger-facing metadata.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json`.

## 15.14 Runtime Artifact Manifest

The runtime artifact manifest contract is defined in
`docs/runtime-artifact-manifest.md` and implemented by
`flux/runtime_artifact_manifest.py`. It consumes one successful 15.13
invocation result capture plus caller-provided artifact manifest metadata for
the same `job_id`, `result_capture_hash`, `invocation_plan_hash`, backend,
terminal status, fixed runtime root, and exact artifact paths.

The manifest validates external-only item metadata for non-null refs under
`artifacts/<job_id>/`, including `artifact_kind`, `content_type`, bounded
`byte_count`, `sha256`, and `created_at`. It rejects missing or extra manifest
entries, repo-local model or adapter payload refs, inline raw prompt text,
generated response text, copied runtime state, model weights, and adapter
payloads while emitting deterministic `would_accept_manifest` and
`artifact_manifest_hash` values without writing artifacts, invoking a backend,
appending the ledger, mutating external runtime state, starting a daemon,
downloading, training, copying model payloads, or generating text.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_artifact_manifest.fixture.json`.

## 15.15 Runtime Job Audit Snapshot

The runtime job audit snapshot contract is defined in
`docs/runtime-job-audit-snapshot.md` and implemented by
`flux/runtime_job_audit_snapshot.py`. It consumes one terminal 15.1 job
snapshot, one final 15.8 readback projection, one successful 15.10 completion
plan, one successful 15.11 prompt envelope plan, one successful 15.12 backend
invocation plan, one successful 15.13 invocation result capture, one
successful 15.14 artifact manifest plan, and a compact caller-provided audit
metadata object.

The audit snapshot binds `job_id`, `ledger_seq`, `prompt_hash`,
`requested_domains`, `router_decision`, `adapter_ids`, backend, base model
refs, cache policy, terminal status, timings, resource summary,
`claim_token`, `completion_plan_hash`, `prompt_envelope_hash`,
`invocation_plan_hash`, `result_capture_hash`, `artifact_manifest_hash`, the
fixed runtime root, and exact artifact refs. It emits deterministic
`would_accept_snapshot` and `audit_snapshot_hash` values without reading
artifact files, reading raw prompt text, reading generated response text,
loading model weights, loading adapter payloads, appending the ledger, invoking
a backend, mutating external runtime state, starting a daemon, downloading,
training, copying model payloads, or generating text.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_audit_snapshot.fixture.json`.

## 15.16 Runtime Active Working Set

The runtime active working-set plan contract is defined in
`docs/runtime-active-working-set-plan.md` and implemented by
`flux/runtime_active_working_set_plan.py`. It consumes one accepted 15.15 audit
snapshot plan, indexed runtime metadata for base models, adapters, optional
experts, optional small models, backends, and cache state, plus one
caller-provided candidate working-set plan for the same job.

The planner binds the 15.15 `audit_snapshot_hash`, job id, prompt hash,
requested domains, router decision, selected adapters, backend, base model ref,
cache policy, fixed runtime root, read-only mmap policy, load order, working
set items, resident-memory budget, planned mmap bytes, planned resident bytes,
and eviction candidates. It emits deterministic
`would_accept_working_set_plan` and `working_set_plan_hash` values without
opening artifact files, reading prompts or generated text, mmap/loading model
weights, mmap/loading adapter payloads, invoking a backend, appending the
ledger, creating files or directories, mutating external runtime state,
starting a daemon, downloading, training, copying model payloads, or generating
text.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_active_working_set_plan.fixture.json`.

## Validation Boundary

The 15.1 validator checks:

- required ledger fields and append-only fixture semantics;
- the fixed external runtime state root;
- the five read-only `fluxctl` command names;
- explicit exclusion of GUI, OS shell, daemon supervisor, and app runtime scope;
- absence of model payload files in the repository;
- absence of active worktree artifacts named for native, FluxOS, app, GUI,
  daemon, or supervisor scope;
- regression-gate registration for the 15.1 validator.

The 15.2 validator checks deterministic JSON output for `fluxctl status`,
`fluxctl jobs list`, `fluxctl jobs show <job_id>`, `fluxctl adapters list`, and
`fluxctl backends list`; confirms fixture reads do not mutate runtime state;
and confirms regression-gate registration for the CLI skeleton.

The 15.3 validator checks deterministic legal paths and illegal transitions for
`queued`, `running`, `succeeded`, `failed`, and `cancelled`; confirms transition
snapshots increase `ledger_seq` without mutating the source snapshot; confirms
scope stays limited to the single-user local runtime control plane; and confirms
regression-gate registration for the state-machine validator.

The 15.4 validator checks deterministic admission and rejection for disk, RSS,
swap, mmap byte, adapter cache byte, and adapter cache item limits; confirms
queued-only mmap job admission semantics; confirms fixture reads do not mutate
runtime-server fixture state; and confirms regression-gate registration for the
resource guardrail validator.

The 15.5 validator checks fixed-root runtime-state bootstrap preflight
semantics; confirms valid tiny runtime-server state passes without mutation;
confirms invalid fixture cases report structured failures for missing state,
malformed paths, fixed-root mismatch, backend index mismatch, artifact
directory mismatch, and non-external payload references; confirms repository
runtime-server fixtures stay tiny and payload-free; and confirms
regression-gate registration for the preflight validator.

The 15.6 validator checks read-only queued-job admission dry-run semantics;
confirms the helper composes the 15.5 preflight and 15.4 guardrail decisions;
confirms indexed adapter/backend, external base-model ref, cache policy,
resource budget, and bootstrap failure cases; confirms input fixtures are not
mutated; confirms side effects stay at zero; and confirms regression-gate
registration for the dry-run validator.

The 15.7 validator checks no-side-effect append-plan semantics; confirms the
helper requires a marker-valid passing 15.6 admission decision for the same
`job_id`; confirms forged minimal admission decisions are rejected; confirms
fixed external ledger path references, append-only sequence calculation,
deterministic planned snapshot hashing, duplicate job rejection,
failed-admission rejection, input fixture immutability, zero side effects, and
regression-gate registration for the append-plan validator.

The 15.8 validator checks read-only ledger readback projection semantics;
confirms latest job states, per-job histories, and aggregate status counts are
derived only from JSONL snapshots; confirms deterministic `fluxctl` readback
inputs; confirms malformed ledger rejection for sequence, stable field,
status, schema, fixed-root, and payload-reference violations; confirms fixture
immutability, zero side effects, and regression-gate registration for the
readback projection validator.

The 15.9 validator checks no-side-effect claim-plan semantics; confirms oldest
queued and explicit `job_id` selection; confirms `queued` -> `running`
transition enforcement, caller-metadata-derived `next_ledger_seq`,
deterministic `claim_token` and planned snapshot hashing, stale ledger metadata
rejection, stale readback projection rejection when ledger metadata is newer,
invalid projection rejection, fixture immutability, zero side effects, and
regression-gate registration for the claim-plan validator.

The 15.10 validator checks no-side-effect completion-plan semantics; confirms
terminal `running` -> `succeeded`, `running` -> `failed`, and `running` ->
`cancelled` transition enforcement, caller-metadata-derived `next_ledger_seq`,
bounded timing and resource updates, external-only artifact path references,
structured error requirements for failed jobs, deterministic
`completion_token` and planned snapshot hashing, stale ledger metadata
rejection, stale readback projection rejection when ledger metadata is newer,
invalid projection rejection, fixture immutability, zero side effects, and
regression-gate registration for the completion-plan validator.

The 15.11 validator checks no-side-effect prompt-envelope semantics; confirms
queued/running job snapshot acceptance, terminal snapshot rejection, hash
binding for inline text, inline bytes, and external prompt references, bounded
prompt size enforcement, requested-domain and router-decision binding,
fixed-root external prompt refs, raw inline prompt non-echo behavior, fixture
immutability, zero side effects, and regression-gate registration for the
prompt-envelope validator.

The 15.12 validator checks no-side-effect backend invocation planning;
confirms accepted plans for `llama.cpp-c-api` and `flux-mlx-direct`; confirms
exact binding to the 15.9 `claim_token` and claimed running snapshot; confirms
exact binding to the 15.11 `prompt_envelope_hash`; confirms supported backend
selection, mmap/cache intent, bounded generation settings, fixed-root
external base-model and artifact refs, repo-local payload rejection,
deterministic `invocation_token` and `invocation_plan_hash`, fixture
immutability, zero side effects, and regression-gate registration for the
backend invocation validator.

The 15.13 validator checks no-side-effect invocation-result capture semantics;
confirms accepted terminal captures for `succeeded`, `failed`, and
`cancelled`; confirms exact binding to the 15.12 `invocation_token` and
`invocation_plan_hash`; confirms bounded timing/resource metadata, fixed-root
artifact refs under `artifacts/<job_id>/`, structured error requirements, raw
prompt/generated-text exclusion, repo-local payload rejection, deterministic
`result_capture_hash` and `result_capture_token`, fixture immutability, zero
side effects, and regression-gate registration for the result-capture
validator.

The 15.14 validator checks no-side-effect artifact manifest semantics;
confirms accepted manifests for `succeeded`, `failed`, and `cancelled`
captures; confirms exact binding to the 15.13 `result_capture_hash`,
`invocation_plan_hash`, backend, terminal status, fixed runtime root, and
artifact paths; confirms exact non-null artifact item coverage, bounded count
and bytes, valid item hashes and timestamps, repo-local payload rejection,
raw prompt/generated-text exclusion, deterministic `artifact_manifest_hash`,
fixture immutability, zero side effects, and regression-gate registration for
the artifact-manifest validator.

The 15.15 validator checks no-side-effect audit-snapshot semantics; confirms
accepted snapshots for `succeeded`, `failed`, and `cancelled` terminal jobs;
confirms complete chain binding from 15.1 through 15.14, final readback
projection containment of the exact terminal snapshot, deterministic
`completion_plan_hash`, exact `claim_token`, exact prompt/invocation/result
capture/artifact manifest hashes, fixed-root external refs, bounded
timing/resource summaries, raw prompt/generated-text and payload exclusion,
deterministic `audit_snapshot_hash`, fixture immutability, zero side effects,
and regression-gate registration for the audit-snapshot validator.

The 15.16 validator checks no-side-effect active-working-set planning;
confirms accepted plans for `flux-mlx-direct` and `llama.cpp-c-api`; confirms
exact 15.15 audit-snapshot binding, fixed-root external parameter refs, base
model and selected adapter index resolution, known backend/cache policy ids,
bounded mmap and resident-memory budgets, deterministic
`working_set_plan_hash`, duplicate cache-key rejection, out-of-order attach
plan rejection, repo-local/system-disk/non-external payload rejection, raw
prompt/generated-text and payload exclusion, fixture immutability, zero side
effects, and regression-gate registration for the active-working-set
validator.
