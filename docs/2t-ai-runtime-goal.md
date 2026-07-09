# 2T Disk-Resident AI Runtime Goal

## Final Goal

Build a stable AI system with roughly 2T total parameter capacity where most
parameters live on disk, not in resident memory. At runtime, the system should
load, mmap, attach, and compose only the small subset of adapters, experts, or
small models required for the current request.

The practical target is bounded resident memory:

- keep the base execution kernel small enough to run locally;
- keep the 2T-scale knowledge/model pool on disk;
- route each prompt to a small active working set;
- load active weights on demand with mmap/cache semantics;
- evict unused adapters predictably;
- measure load latency, attach latency, first-token latency, total latency,
  cache hit rate, and RSS.

## Role Of Flux And OS Work

Flux, native AOT, app runtime, and the OS prototype are infrastructure for this
goal. They are not the final product by themselves.

Their job is to provide:

- a control plane for adapter lifecycle, routing, registry, cache, and
  benchmarks;
- native binary execution for stable tooling and test harnesses;
- eventually, an operating-system-like runtime for hot-pluggable knowledge and
  on-demand neural allocation.

## Near-Term Milestones

1. Define and validate the `.adpt` adapter package format.
2. Implement mmap-backed adapter open/close and metadata parsing.
3. Implement `AdapterRegistry`, `AdapterCache`, and LRU memory accounting.
4. Connect Flux control APIs to llama.cpp LoRA attach/detach.
5. Add benchmark JSON for load, attach, first token, total generation, cache
   hit/miss, and RSS.
6. Build the monthly training pipeline: stable, candidate, archive, eval,
   promote, and supersede.
