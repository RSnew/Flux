# Golden Regression Contract

This document defines the v0 golden regression gate between candidate ADPT
conversion and stable promotion.

## Input Format

The evaluator reads the `candidate_manifest.json` from a training run and uses
the manifest `dataset.golden_set` JSONL file as the eval input.

Each JSONL row must be an object with exactly these fields:

- `case_id`: stable unique case id within the golden set.
- `input`: prompt text.
- `expected`: expected contract-level answer text.
- `domain`: adapter domain.

The v0 evaluator is deterministic and mock-backed. It does not download a base
model. Real llama.cpp generation can replace the mock output path later without
changing the report shape.

## Report Format

The canonical report schema is `docs/golden_regression_report.schema.json`.

The report records:

- `candidate`: candidate adapter id, path, status, version, score, matched case
  count, and total case count.
- `stable`: current stable adapter id, path, status, version, score, matched
  case count, and total case count.
- `eval`: eval name, metric, golden set path, threshold, candidate score,
  stable score, score delta, pass state, promotion block state, decision, and
  block reasons.
- `cases`: per-case prompt hash, expected hash, candidate output, stable output,
  match booleans, and regression boolean.

Promotion is blocked when the candidate score is below the manifest
`eval_config.min_score`, or when the candidate score is lower than the current
stable score. A report with `eval.promotion_blocked: true` must not be consumed
by a promote-stable command.
