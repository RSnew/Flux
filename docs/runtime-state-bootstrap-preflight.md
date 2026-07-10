# Runtime State Bootstrap Preflight

Task: 15.5 Runtime State Bootstrap Preflight Contract.

This document defines the smallest read-only bootstrap preflight for the
single-user local 2T adapter runtime. It validates the local runtime-state shape
before a job is admitted. It does not define a GUI, OS shell, daemon
supervisor, app runtime, training runner, downloader, model copier, directory
creator, external state repair step, or generation workflow.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. The preflight reads runtime-state documents and
returns structured failures. Missing or malformed state is reported to the
caller; the preflight never creates directories, repairs files, writes to the
external runtime root, starts a daemon, downloads data, trains, or generates.

## Required Runtime State Shape

The fixed runtime-server root must expose these state references:

| Key | Relative path |
| --- | --- |
| `status` | `status.json` |
| `job_ledger` | `ledger/jobs.jsonl` |
| `adapters` | `adapters/index.json` |
| `backends` | `backends/index.json` |
| `artifacts` | `artifacts/<job_id>/` |

The `status.json` document declares `server_mode: "single_user_local"`,
`read_only_control_surface: true`, the fixed external runtime root, and the
required state path map above.

The append-only ledger at `ledger/jobs.jsonl` must contain JSON Lines runtime
job snapshots. For each job, `ledger_seq` increases monotonically. Each snapshot
keeps prompt content hashed, uses an external-only `base_model_path_ref`, names
indexed adapters and backends, and stores generated-text/log/metrics artifact
references under `artifacts/<job_id>/`.

The adapter index at `adapters/index.json` names available adapter ids and keeps
adapter payload and cache metadata as `external_runtime_state_ref` objects with
`payload_present_in_repo: false`.

The backend index at `backends/index.json` names available backend ids and their
capabilities. Ledger snapshots must reference one of these backend ids.

## Structured Failure Contract

`flux/runtime_state_preflight.py` returns a JSON-like result:

- `record_type`: `runtime_state_bootstrap_preflight`;
- `task_id`: `15.5 Runtime State Bootstrap Preflight Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `required_state_paths`: the required status, ledger, adapter, backend, and
  artifact references;
- `ready_for_job_admission`: `true` only when no failures were found;
- `failures`: stable objects with `code`, `document`, `field`, `path`,
  `message`, and `retryable`.

Failure codes are deliberately control-plane level: `missing_state_document`,
`malformed_state_document`, `missing_required_state_path`,
`state_path_mismatch`, `fixed_root_mismatch`, `scope_violation`,
`missing_external_ref`, `malformed_external_ref`,
`external_ref_path_invalid`, `external_ref_uri_mismatch`,
`non_external_payload_ref`, `adapter_not_indexed`, `backend_not_indexed`,
`artifact_ref_mismatch`, and `ledger_not_append_only`.

## Validation Boundary

The 15.5 validator checks that:

- the preflight helper and fixtures keep the fixed external runtime root;
- the valid tiny runtime-server fixture passes without mutation;
- invalid fixture cases report structured missing, malformed, root, artifact,
  backend, and external-only payload failures;
- required state paths include status, append-only ledger, adapter index,
  backend index, and artifact directory references;
- base model, adapter, and artifact refs are external-only and are not copied
  into repository runtime-server fixtures;
- scope stays limited to the single-user local runtime control plane with no
  GUI, OS shell, daemon supervisor, app runtime, training, downloads,
  generation, directory creation, external state mutation, or repair behavior;
- the regression gate includes the 15.5 validator.
