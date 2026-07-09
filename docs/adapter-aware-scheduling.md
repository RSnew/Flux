# Adapter-Aware Scheduling v0

## Purpose

Adapter-aware scheduling is the control-plane policy that decides which routed
requests should enter the runtime next when some selected adapter sets are warm
and others are cold. It is not a replacement for `AdapterCache`, mmap loading,
or llama.cpp LoRA attach. It sits above those pieces and uses their telemetry to
reduce avoidable tail latency.

The v0 rule is intentionally small: group requests by selected adapter set when
it is useful, prefer work whose adapters are already warm, and avoid
head-of-line blocking behind cold adapters when ready warm work can make
progress.

## Scheduling Model

Each request carries:

- `request_id`
- arrival time in milliseconds
- selected adapter set, after router and registry selection
- expected service time for the synthetic workload

The scheduler tracks a tiny active adapter-set cache. A request whose selected
adapter set is already active is treated as warm. A request whose selected set
is not active pays a deterministic cold-load cost before first token. In the
real runtime this cost maps to mmap/page-cache work, prefetch, adapter attach,
and any backend-specific preparation.

## v0 Policy

FIFO baseline:

- run the oldest ready request;
- load its selected adapter set if it is cold;
- do not reorder or batch non-consecutive requests.

Adapter-aware policy:

- gather ready requests by selected adapter set;
- if any ready group is warm, run the largest warm group first;
- if all ready work is cold, run the largest cold group first to amortize one
  load across multiple requests;
- enforce fairness with `max_deferral_ms`, so the oldest request cannot be
  skipped forever;
- record one timeline event per request and one cold-load event per cold batch.

This policy protects already-warm interactive work from a cold adapter at the
front of the queue, while still eventually serving the cold request.

## Synthetic Workload

`flux/tests/adapter_aware_scheduler.py` runs a deterministic synthetic workload
with interleaved security, code, flux, and training requests. Security starts
warm. Code, flux, and training are cold adapters with larger load costs.

The checked metrics fixture records:

- FIFO P95 wait: `911.0ms`
- adapter-aware P95 wait: `366.0ms`
- FIFO P99 wait: `911.0ms`
- adapter-aware P99 wait: `366.0ms`
- FIFO cold-load events: `14`
- adapter-aware cold-load events: `4`

The goal is not to claim a production SLO from this fixture. The goal is to keep
the scheduler contract executable and prevent regressions in the property we
need: lower P95 and P99 wait on workloads where adapter grouping can reduce
repeated cold loads and avoid head-of-line blocking.

## Runtime Integration Notes

The production scheduler should consume:

- router output: selected adapters and scores;
- cache state: active adapter set, hit/miss, mapped bytes, prefetch bytes;
- runtime state: attach queue depth, backend, and current adapter set;
- fairness inputs: request age, priority class, cancellation, and deadline.

The scheduler should emit:

- selected queue policy;
- batch id;
- selected adapter set;
- wait time before first-token work;
- cold-load or warm-hit state;
- deferral count and reason.

The v0 simulation deliberately keeps KV cache and expert tiering out of scope.
Those belong to the later KV cache integration and hot/cold expert tiering
tracks.
