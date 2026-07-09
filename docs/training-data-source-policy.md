# Training Data Source Policy

Task id: 13.1 Source Manifest and License Gate.

This policy is the provenance boundary for the local 2T disk-resident adapter
runtime training pipeline. It covers the small repository fixtures and local
runtime artifacts that exist today. It does not approve web scraping, model
downloads, production fine-tuning, or new third-party datasets.

## Source Classes

- `smoke_training_fixture`: tiny repository-authored JSONL rows used only to
  test the candidate training contract. These rows may be `trainable=true` when
  each row's `source_id` is listed in the source manifest with an explicit
  license, permission status, and allowed uses.
- `golden_regression_fixture`: deterministic eval rows used by promotion
  gates. They are eval-only and must remain `trainable=false`.
- `runtime_only_model_fixture`: approved local base model, LoRA, or runtime
  bridge fixtures used for mmap/open/attach/generate smoke tests. A local copy
  with unknown or model-card-unknown licensing is runtime-only and must remain
  `trainable=false`.
- `runtime_only_adapter_fixture`: generated ADPT parser/router/cache fixtures.
  These are runtime/control-plane fixtures, not approved training data.
- `historical_experiment_artifact`: old local adapter outputs, such as MLX
  safetensors LoRA experiments. They are inventory-only unless a later task
  adds a separate source review with explicit permission.

## Gate Rules

1. Every trainable JSONL row under
   `flux/tests/fixtures/training_pipeline/dataset_layout/data/domains/*/raw/`
   must have a `source_id` present in the source manifest.
2. Every `trainable=true` source must have non-empty `license`,
   `permission_status`, `allowed_uses`, and `permission_evidence` fields.
3. A source whose license or permission status is unknown, unknown-license, or
   model-card-unknown must be `trainable=false` and must not list training uses.
4. Golden regression rows must be present in the manifest by `case_id`, but
   their allowed uses are limited to regression and promotion evaluation.
5. Runtime model fixtures may be used for runtime smoke and integration tests
   only. They cannot be used as training datasets or promoted as training
   sources.
6. Historical LoRA artifacts are recorded for audit and debugging only. They
   cannot be attached, promoted, redistributed, or used for training by this
   gate.
7. Model fixtures must not be written to the system disk. Approved runtime
   fixture paths stay under the external model fixture root recorded in the
   manifest.
8. A source-gated tiny training pack may include only repo-authored
   `smoke_training_fixture` rows whose manifest entry is `trainable=true` and
   whose `allowed_uses` explicitly includes both `train_smoke` and `training`.
   The pack remains a local smoke/candidate-training fixture and does not allow
   production training.

## Current Local Inventory

The initial manifest covers:

- 4 smoke training rows: `security-smoke-001`, `security-smoke-002`,
  `code-smoke-001`, and `code-smoke-002`.
- 4 golden regression rows: `security-golden-001`, `security-golden-002`,
  `code-golden-001`, and `code-golden-002`.
- Approved runtime fixtures for TinyLlama base GGUF, TinyLlama Law LoRA GGUF,
  and the Law ADPT bridge.
- Generated ADPT parser/router fixtures for security, code, and flux.
- One historical local MLX LoRA inventory summary with 30 safetensors adapter
  files and 7 adapter config files under the existing local experiment tree.
