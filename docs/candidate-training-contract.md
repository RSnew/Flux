# Candidate Training Contract

This document defines the v0 trainer-independent output contract for monthly
adapter training runs. A trainer can use any implementation, but it must write
one `candidate_manifest.json` into the run directory before conversion to ADPT.

## Location

The manifest lives beside `run_config.json`:

```text
<train-root>/runs/<date>/<domain>/candidate_manifest.json
```

The repository smoke fixtures live under:

```text
flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/<domain>/
```

## Required Fields

The canonical schema is `docs/candidate_manifest.schema.json`.

The required top-level fields are:

- `schema_version`
- `manifest_kind`
- `candidate_id`
- `run_id`
- `status`
- `created_at`
- `domain`
- `base_model_id`
- `dataset_hash`
- `dataset`
- `rank`
- `dtype`
- `train_config`
- `eval_config`
- `output_artifact`

`base_model_id`, `rank`, and `dtype` become compatibility inputs for ADPT
packaging and runtime attach checks. `dataset_hash` is a trainer-independent
fingerprint over the dataset descriptor, including raw and golden file hashes.
`train_config` and `eval_config` are intentionally opaque JSON objects so a
future local, remote, or llama.cpp-side trainer can record its own settings
without changing the control-plane contract.

## Dataset Hash

For v0, `dataset_hash` is:

```text
sha256(canonical-json({
  "domain": <domain>,
  "raw_dataset": <relative raw path>,
  "raw_dataset_sha256": <sha256 of raw JSONL>,
  "golden_set": <relative golden path>,
  "golden_set_sha256": <sha256 of golden JSONL>,
  "example_count": <raw JSONL object count>,
  "golden_case_count": <golden JSONL object count>
}))
```

Canonical JSON means UTF-8 JSON with sorted keys and compact separators. The
hash string is encoded as `sha256:<64 lowercase hex characters>`.

## Promotion Boundary

The manifest does not promote anything by itself. It only proves that a
candidate trainer output has a stable base model, dataset fingerprint, rank,
dtype, train config, eval config, and expected conversion output. Later stages
convert the output to `.adpt`, run golden regression, then promote or reject it.
