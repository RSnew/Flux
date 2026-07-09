# Training Pipeline Dataset Layout

This document defines the v0 dataset layout for the 2T disk-resident adapter
runtime training pipeline. The layout is rooted at a configurable
`<train-root>` so local runs can point at a large external volume without
checking raw datasets into the repository.

## Required Layout

```text
<train-root>/
  data/
    domains/
      <domain>/
        raw/
          *.jsonl
  golden/
    <domain>/
      *.jsonl
  runs/
    <date>/
      <domain>/
        run_config.json
```

Required path patterns:

- `data/domains/<domain>/raw`
- `golden/<domain>`
- `runs/<date>/<domain>`

`<domain>` must match the adapter metadata domain that will later be packaged
into ADPT, for example `security`, `code`, `flux`, or `training`. `<date>` is
an ISO calendar date such as `2026-07-08`.

## File Roles

Raw domain data in `data/domains/<domain>/raw` is append-only input. The v0
fixture format is JSONL with one object per example:

```json
{"source_id":"security-smoke-001","prompt":"...","response":"..."}
```

Golden data in `golden/<domain>` is the stable eval set for promotion gates.
The v0 fixture format is JSONL with deterministic expected answers or labels:

```json
{"case_id":"security-golden-001","input":"...","expected":"...","domain":"security"}
```

Run directories in `runs/<date>/<domain>` are generated per training attempt.
`run_config.json` records the base model, raw dataset path, golden set path,
and planned output directory. Later tasks add the candidate manifest, eval
report, conversion output, and promotion records under this run directory.

## Repository Fixture

The checked-in smoke fixture lives under:

```text
flux/tests/fixtures/training_pipeline/dataset_layout/
```

It mirrors the required layout with tiny `security` and `code` examples. The
fixture is for validation only; production monthly training runs should set
`<train-root>` to an external data volume.
