# Adapter KV Cache Integration

Task 7.4 keeps adapter cache and KV cache separate but telemetry-linked. The
adapter cache owns disk-resident `.adpt` mmap lifecycle, parsed metadata,
prefetch, and LoRA attach state. The KV cache owns prompt/session attention
state created after tokens have been evaluated by the base model plus attached
adapters.

## Separation Boundary

Adapter cache responsibilities:

- select, mmap, prefetch, and evict adapter packages;
- report `cache_hit`, `cache_items`, `mapped_mib`, `rss_mib`,
  `prefetch_bytes`, and adapter attach timing;
- reject incompatible base model, dtype, or multi-adapter sets.

KV cache responsibilities:

- track reusable prompt tokens and per-session KV bytes;
- evict token blocks independently from adapter mmap entries;
- expose KV reuse as benchmark and routing telemetry inputs;
- never keep an adapter alive only because a KV block exists.

The two caches meet through request telemetry. A routed request can say "the
adapter set was warm but the prompt prefix was cold", or "the adapter set was
cold but the prompt prefix reused KV blocks". Scheduling can use both signals,
but eviction remains owned by the relevant cache.

## Benchmark Fields

Adapter benchmark JSON v1 includes these KV fields:

- `kv_cache_bytes`: bytes of KV cache associated with the request after
  generation or replay;
- `kv_reuse_hit`: true when the request reused an existing KV prefix;
- `kv_reuse_tokens`: number of prompt tokens reused from KV cache.

The fields are required even when the runtime has no KV reuse yet. Mock and
adapter-only tests write zero bytes, false reuse, and zero tokens. A real
backend should report non-zero `kv_cache_bytes` for generated state and
positive `kv_reuse_tokens` when `kv_reuse_hit` is true.

## Runtime Accounting

Do not add KV bytes to `mapped_mib`. Mapped bytes represent adapter package file
mappings and remain the signal for disk-resident weight pressure. KV bytes
represent generated activation state and belong to a separate memory budget.

Use this accounting split:

| Signal | Owner | Meaning |
| --- | --- | --- |
| `mapped_mib` | Adapter cache | `.adpt` file mappings currently open |
| `rss_mib` | Process | total resident memory at event write time |
| `kv_cache_bytes` | KV cache | KV state retained or created for this request |
| `kv_reuse_hit` | KV cache | request reused an existing prefix state |
| `kv_reuse_tokens` | KV cache | number of reused prompt tokens |
| `cache_hit` | Adapter cache | selected adapter package was already warm |

## Scheduling Use

Adapter-aware scheduling should treat adapter warmth and KV reuse as distinct
benefits:

```text
request_affinity_score =
  adapter_set_warm_bonus
  + kv_reuse_tokens * per_token_reuse_value
  - cold_adapter_load_penalty
  - fairness_age_penalty
```

This lets the scheduler prefer a request that can reuse a long prompt prefix,
without confusing that reuse with adapter residency. A long KV reuse hit may be
worth serving before a small warm-adapter request, but it must still obey the
same `max_deferral_ms` fairness guard used by adapter-aware scheduling.

## Influence From Prior Systems

- PagedAttention motivates page/block-level KV allocation and eviction instead
  of monolithic per-request KV buffers.
- SGLang motivates explicit prefix reuse tracking so repeated prompts can share
  KV state across requests.
- FASTLIBRA motivates keeping load, attach, first-token, generation, RSS, and
  cache-hit telemetry separate enough to diagnose latency sources.

## Non-Goals

- Do not implement a KV allocator in task 7.4.
- Do not merge KV cache eviction into `AdapterCache`.
- Do not count KV bytes as adapter mapped bytes.
- Do not keep a closed adapter alive only because KV state references a prompt
  produced while it was attached.
- Do not require a real model backend for KV telemetry validation.

The near-term implementation surface is the benchmark schema and validation
guardrails. Real KV block management belongs behind the runtime backend once
the adapter mmap, registry, router, and llama.cpp bridge are stable.
