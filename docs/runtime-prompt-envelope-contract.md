# Runtime Prompt Envelope Contract

Task: 15.11 Runtime Prompt Envelope Contract.

This document defines a no-side-effect prompt envelope plan for the
single-user local 2T adapter runtime. It is the last control-plane check before
a future local backend invocation receives prompt bytes. The ledger keeps only
`prompt_hash`; it must not store raw prompt text.

In short: the ledger keeps only `prompt_hash`.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. The fixture uses only inline tiny test prompts and
metadata for external runtime-state prompt references. It does not contain
private prompts, model weights, generated artifacts, copied external runtime
state, or large adapter payloads.

## Prompt Envelope Inputs

`flux/runtime_prompt_envelope.py` consumes caller-provided control-plane
objects:

- an existing queued or running 15.1 job snapshot;
- a prompt source, either inline tiny fixture text/bytes or an external
  runtime-state prompt reference;
- a bounded `max_prompt_bytes` value.

The job snapshot must be schema-valid under the 15.1 runtime job ledger
contract. The planner requires status `queued` or `running`, reads the
snapshot's `job_id`, `prompt_hash`, `requested_domains`, and
`router_decision.decision_id`, and rejects terminal snapshots with
`job_status_not_materializable`.

Inline sources are test-only materialization inputs:

- `inline_text` hashes UTF-8 text bytes;
- `inline_bytes_hex` hashes exact bytes from lowercase hex.

External sources are metadata-only references under the fixed runtime root:

```json
{
  "source_type": "external_runtime_state_ref",
  "encoding": "utf-8",
  "prompt_hash": "sha256:...",
  "byte_length": 96,
  "path_ref": {
    "kind": "external_runtime_state_ref",
    "root": "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server",
    "relative_path": "prompts/<job_id>/prompt.txt",
    "uri": "runtime-state://prompts/<job_id>/prompt.txt",
    "payload_present_in_repo": false
  }
}
```

The planner never reads or writes that external prompt file. It only validates
that the prompt reference is external, under `prompts/`, fixed-root, non-repo
payload, bounded by `max_prompt_bytes`, and bound to the job snapshot's
`prompt_hash`.

## Prompt Envelope Result

The result has:

- `record_type`: `runtime_prompt_envelope_plan`;
- `task_id`: `15.11 Runtime Prompt Envelope Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `dry_run_only`: `true`;
- `job_id`;
- `status_on_materialize`;
- `prompt_hash`;
- `requested_domains`;
- `router_decision_id`;
- `prompt_source_type`;
- `prompt_byte_length`;
- `max_prompt_bytes`;
- `prompt_envelope_hash`: a deterministic canonical SHA-256 hash of the
  source-free envelope metadata;
- `prompt_envelope`: accepted-plan metadata binding the job, prompt hash,
  byte length, requested domains, router decision id, source descriptor, and
  fixed runtime root;
- `would_materialize`: `true` only when the job snapshot and prompt source are
  valid;
- `blocked_reasons`: stable structured objects with `code`, `stage`, `field`,
  `message`, and optional `details`;
- `side_effects`: zero ledger appends, zero prompt files, zero artifact directories,
  zero external state mutations, and no generation.

Accepted plans do not echo inline prompt text or inline prompt bytes in the
result. The result is a deterministic envelope, not a ledger update, prompt
file writer, daemon, GUI, OS shell, app runtime, training job, downloader, model
payload copier, or generation call.

Blocked reason codes are control-plane level:
`job_snapshot_contract_violation`, `job_status_not_materializable`,
`prompt_source_invalid`, `prompt_source_type_invalid`,
`prompt_source_ref_invalid`, `fixed_root_mismatch`,
`non_external_payload_ref`, `prompt_hash_invalid`, `prompt_hash_mismatch`,
`prompt_size_invalid`, `prompt_size_bound_invalid`, `prompt_size_exceeded`,
`prompt_empty`, and `prompt_encoding_invalid`.

## Validation Boundary

The 15.11 validator checks that:

- queued and running job snapshots can bind inline text, inline bytes, and
  external prompt references;
- prompt bytes or external prompt metadata match the 15.1 `prompt_hash`;
- the envelope binds requested domains, router decision id, job id, prompt
  hash, bounded prompt size, and fixed runtime root;
- terminal jobs, hash mismatches, oversize prompts, malformed job snapshots,
  unknown source types, fixed-root mismatches, and repo payload references
  return structured blocked reasons;
- accepted and rejected plans are deterministic and do not mutate inputs;
- plan output does not echo raw inline prompt text or inline bytes;
- runtime-server fixtures remain tiny and payload-free;
- no ledger append, prompt file write, artifact directory creation,
  external-state mutation, daemon, GUI, OS shell, app runtime, training,
  download, model payload copy, or generation behavior is introduced;
- the regression gate includes the 15.11 validator.
