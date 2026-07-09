# Source-Gated Tiny Training Pack

Task id: 13.2 Source-Gated Tiny Training Pack.

This document defines the local, deterministic pack built from the 13.1 source
manifest. The pack is a tiny fixture for smoke training, candidate-training
contract validation, and golden regression references. It is not a production
dataset and it does not approve new sources, web scraping, model downloads, or
training from runtime-only model fixtures.

## Inputs

The pack may use only rows listed in:

```text
flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json
```

Training rows must be `smoke_training_fixture` sources with:

- known `source_id`
- `trainable=true`
- known license and permission status
- `allowed_uses` containing both `train_smoke` and `training`

Golden rows may be included only in the eval split as regression references.
They must stay `trainable=false` and must not be copied into the training split.

## Materialized Pack

The local fixture lives under:

```text
flux/tests/fixtures/training_pipeline/source_gated_pack/
```

The manifest is `tiny_2t_smoke_pack.v1.json`. It records `pack_id`, `version`,
`date`, `domains`, `source_manifest_ref`, downstream intended use, train and
eval row entries, source row hashes, materialized pack row hashes, byte counts,
and local size limits. The materialized JSONL files are deterministic: rows are
sorted by `row_id`, encoded as compact UTF-8 JSON, and terminated with a final
newline.

## Rejection Rules

The validator rejects:

- runtime-only model or adapter fixtures in train/eval pack entries
- historical inventory-only artifacts
- unknown-license or model-card-unknown sources
- duplicate pack `row_id` values
- missing `source_id`
- stale source row hashes or stale materialized row hashes
- golden rows in the training split
- a local pack whose materialized train/eval files exceed the recorded tiny
  pack limit or the hard local fixture limit
