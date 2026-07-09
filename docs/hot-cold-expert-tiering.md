# Hot/Cold Expert Tiering

Task 7.5 is a future track for expert pools after the ADPT adapter runtime is
stable. It borrows ideas from PowerInfer and MoE-Infinity, but it does not add
an expert runtime implementation in this task.

## Goal

The long-term 2T system may contain dense adapters, LoRA packages, sparse
experts, and small specialist models. The adapter path is the first stable
surface because it has a bounded file format, mmap lifecycle, registry, router,
cache, and benchmark gate. Expert tiering should reuse that control plane
instead of replacing it.

## Tier Model

| Tier | Residency | Contents | Trigger |
| --- | --- | --- | --- |
| Hot expert | GPU/Metal or unified-memory resident | high-frequency experts needed across many requests | measured reuse, low load cost, stable quality |
| Warm expert | RAM/page-cache and mmap metadata resident | experts likely to be activated soon | router prediction, recent use, prefetch hint |
| Cold expert | SSD-backed package only | long-tail experts and archived specialists | rare route, low confidence, superseded status |

The hot expert residency budget should be separate from adapter mmap bytes and
from KV cache bytes. The cold expert offload path keeps rare or low-confidence
experts on SSD until routing evidence justifies activation. A request can have
a warm adapter set, a KV reuse hit, and a cold expert miss at the same time;
telemetry must represent those as distinct latency sources.

## Routing Contract

Future expert routing should emit:

- selected expert ids and scores;
- active expert count and per-layer activation hints;
- expected hot/warm/cold tier for each expert;
- estimated activation bytes;
- fallback adapter or dense path when expert selection is uncertain.

The router must keep the current adapter contract intact. Adapter selection
continues to return adapter ids, domains, scores, and rationale. Expert
selection can be added as another section of routing telemetry only after the
adapter v1 path remains green under the regression gate.

## Influence From Prior Systems

- PowerInfer motivates keeping frequently activated experts resident while
  offloading cold experts.
- MoE-Infinity motivates explicit CPU/SSD offload planning and predictable
  movement between memory tiers.
- The existing ADPT cache work motivates measurable attach/load boundaries
  before implementing new runtime residency policies.

## Cost Model Inputs

An expert tiering policy should eventually consider:

- `expert_activation_probability`
- `expert_hot_bytes`
- `expert_cold_bytes`
- `expected_load_ms`
- `expected_transfer_ms`
- `reuse_window_ms`
- `quality_delta`
- adapter compatibility with base model, dtype, and route domain

The policy should favor hot residency only when reuse probability and quality
justify the memory cost. Low-confidence or rarely used experts stay cold on
SSD.

## Implementation Guardrail

No implementation until adapter v1 is stable. For this task, "stable" means
the regression gate covers ADPT parsing, mmap lifecycle, AdapterCache,
AdapterRegistry, Router, runtime contract, llama.cpp mock LoRA lifecycle,
benchmark JSON, training conversion, promotion, SSD layout, prefetch hints,
adapter-aware scheduling, and KV cache telemetry.

Task 7.5 therefore produces this design note and a validation guard. It does
not add:

- `ExpertCache`
- an expert router implementation;
- an expert runtime worker;
- expert binary package parsing;
- GPU/Metal expert residency code.

Those pieces should be introduced only after real adapter workloads and local
llama.cpp LoRA fixtures establish the adapter baseline.
