# Adapter Cache Design

This note defines the v1 cache tiers for the disk-resident adapter runtime.
The implementation can start with the existing mmap LRU cache, but the policy
must preserve the same accounting inputs as the system grows toward a 2T
adapter pool.

## Tier Model

| Tier | Name | Residency | Expected Contents | Eviction Trigger |
| --- | --- | --- | --- | --- |
| 0 | GPU/Metal hot | VRAM or unified-memory GPU working set | currently attached LoRA/adapters and fused runtime buffers | adapter detach, incompatible base/dtype, VRAM pressure, request end |
| 1 | RAM/page-cache warm | process metadata, mapped pages already faulted by the OS page cache | `MMapAdapter` handles, parsed metadata, tensor index pages, recently used tensor pages | LRU pressure, RSS budget, file descriptor budget |
| 2 | SSD mmap cold | disk-resident `.adpt` files with no active resident payload requirement | stable/candidate/archive adapter pool | registry supersede, corrupt package, missing base compatibility |

The cache promotes by demand:

1. Router selects candidate adapters from the registry.
2. Tier 2 opens through mmap and becomes a Tier 1 cache entry.
3. Runtime attach faults only the tensor ranges needed by llama.cpp/Metal.
4. A successful attach promotes the active adapter data to Tier 0.
5. Detach demotes Tier 0 buffers while leaving the mmap entry warm if budget
   allows.

## Accounting Inputs

Eviction policy must use these inputs, all observable in benchmark JSON or
cache stats:

- `mapped_bytes`: total file bytes currently mmapped by the process.
- `logical_adapter_bytes`: tensor payload bytes represented by cached entries.
- `estimated_resident_bytes`: header, metadata, and tensor-index pages expected
  to be resident after parse.
- `rss_bytes`: process resident set size at benchmark/event write time.
- `cache_items`: open mmap adapter count.
- `cache_hit`, `hits`, `misses`, and `evictions`: reuse and churn counters.
- `attach_ms`, `first_token_ms`, `generate_ms`, and `detach_ms`: measured cost
  of moving from warm mmap state to active generation.
- Adapter metadata: `adapter_id`, `domain`, `status`, `base_model_id`,
  `version`, `rank`, `dtype`, `confidence`, and `valid_from`.
- Runtime compatibility: base model id, dtype, adapter rank, requested scale,
  and multi-adapter conflict policy.

The initial v0 implementation may evict by LRU with `max_items` and
`max_memory_bytes`. The v1 policy should add cost weighting:

```text
eviction_cost =
  expected_reopen_ms
  + expected_attach_ms
  + first_token_penalty_ms
  + reuse_probability * miss_penalty_ms
  - stale_status_penalty
```

Lower cost entries are evicted first, subject to hard constraints for memory,
file descriptors, incompatible base model, incompatible dtype, and superseded
or deprecated status.

## Influence From Prior Systems

- Chameleon-style composition motivates routing a request to a small active
  adapter set instead of materializing the whole pool.
- S-LoRA-style serving motivates batching and adapter multiplexing, but the
  near-term runtime keeps the attach contract explicit and measurable.
- FASTLIBRA-style latency accounting motivates separating load, mmap, attach,
  first-token, generation, detach, cache-hit, and RSS fields.

## Explicit Non-Goals For v1

- Do not build a new GPU memory manager before the mmap registry/cache path is
  stable.
- Do not assume all 2T parameters can be resident in RAM or VRAM.
- Do not require model downloads for router tests; deterministic fake
  embeddings remain valid for control-plane tests.
- Do not fuse or rewrite llama.cpp tensor kernels in the cache layer.
- Do not promote candidate adapters automatically without eval and registry
  status changes.

## Operational SLO Hooks

Before large benchmark or training runs, execute:

```bash
bash scripts/check_resource_budget.sh
```

Record the output next to benchmark JSON when comparing cold vs warm runs. A
run should be considered noisy when swap usage is growing, memory pressure is
high, or the SSD volume containing `/Volumes/Mac` has insufficient free space
for the planned adapter set.
