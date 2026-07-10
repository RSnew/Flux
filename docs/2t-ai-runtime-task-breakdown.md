# 2T Disk-Resident AI Runtime Task Breakdown

This is the executable task tree for the 2T disk-resident AI runtime.

Final target: a stable AI system with a small resident base model and a large
disk-resident adapter/expert pool. Runtime loads only the active working set
through mmap/cache/router, then attaches it to llama.cpp/Metal for inference.

## Execution Rules

- Use at most 4 parallel lanes per round.
- Only parallelize tasks with no direct dependency edge.
- Each task must end with a concrete artifact: code, test, fixture, benchmark,
  or documentation update.
- Each completed task must record validation commands and results.
- Prefer small, reversible milestones over broad rewrites.
- Keep Flux native/app/OS work as infrastructure only; do not let it replace the
  adapter-runtime objective.
- Review/test agents must perform route-alignment review before ordinary test
  validation. A builder round that deviates from the current Ready Queue,
  expands into OS/app/GUI work, bypasses data provenance/license gates, writes
  model artifacts to the system disk, uses runtime-only/historical-only
  artifacts as training inputs, or masks direction errors with local fixes must
  be returned as `TEST_AGENT_FAIL` with `REWORK_REQUIRED`.
- Review/test agents are not allowed to repair or re-scope such failures and
  then pass the round. Directional failures must be handed back to the builder
  as concrete rework.

## Parallel Lane Map

Lane A: `.adpt` file format and parser.

Lane B: mmap loader, cache, and memory accounting.

Lane C: registry, router, metadata, and routing evaluation.

Lane D: benchmark, llama.cpp binding, and training pipeline integration.

Do not run more than one high-risk C++ runtime rewrite in the same round unless
the changes are isolated by file and test target.

## Phase 0 - Baseline And Guardrails

### 0.1 Repo State Snapshot

- Record current build/test commands that are already expected to pass.
- Record current adapter/runtime related files and binaries.
- Output: `docs/2t-ai-runtime-progress.md` initial baseline section.
- Validation: `git status --short`, current relevant smoke target.

### 0.2 Resource Budget Check

- Add a local script or documented command for disk, RSS, swap, and page cache
  checks before large runs.
- Output: repeatable command set in progress doc or scripts.
- Validation: command runs on this machine and prints `/Volumes/Mac`,
  `/System/Volumes/Data`, memory pressure, and swap usage.

### 0.3 Objective Guardrail

- Ensure auto-continue prompt points to this task tree.
- Ensure Telegram summary says "2T adapter runtime" rather than "Flux app".
- Output: updated `/Users/rsnew/scripts/codex-auto-continue.sh`.
- Validation: `bash -n /Users/rsnew/scripts/codex-auto-continue.sh`.

## Phase 1 - `.adpt` Package Format

### 1.1 ADPT v1 Binary Spec

- Define fixed header fields: magic, version, header_len, flags, adapter_id_len,
  domain_len, base_model_id_len, rank, dtype, tensor_count, metadata_len,
  tensor_index_len, tensor_data_len, checksum.
- Define endian, alignment, checksum coverage, and reserved bytes.
- Output: `docs/adpt-v1.md`.
- Validation: spec contains exact byte offsets and alignment rules.

### 1.2 Metadata JSON Schema

- Define required fields: name, adapter_id, domain, base, status, version,
  valid_from, rank, dtype, confidence, supersedes, source_dataset,
  eval_score, created_at.
- Define status enum: stable, candidate, archive, deprecated.
- Output: schema section in `docs/adpt-v1.md` plus fixture JSON.
- Validation: parser rejects missing required fields.

### 1.3 ADPT Fixture Builder

- Build a tiny deterministic `.adpt` fixture generator.
- Include at least 3 fixtures:
  - stable security adapter
  - candidate code adapter
  - archive flux adapter
- Output: fixture files under `flux/tests/fixtures/adapters/`.
- Validation: byte-for-byte reproducible fixture generation.

### 1.4 ADPT Header Parser

- Implement parser for header, metadata, tensor index offsets, and checksum.
- Reject bad magic, unsupported version, truncated file, bad checksum, invalid
  metadata length, and invalid tensor range.
- Output: parser code and unit/smoke test.
- Validation: positive fixture passes; each negative fixture fails with a clear
  error.

### 1.5 ADPT CLI Inspect

- Add a command to inspect `.adpt` and print normalized JSON.
- Output fields: adapter_id, domain, base_model_id, status, rank, dtype,
  tensor_count, size_mib, checksum_ok.
- Validation: golden JSON diff.

## Phase 2 - MMap Loader And Cache

### 2.1 MMapAdapter Object

- Implement open/close lifecycle with file descriptor and mapped pointer.
- Track path, file size, mapped size, metadata, open timestamp.
- Output: `MMapAdapter` implementation.
- Validation: open fixture, inspect metadata, close without leaks.

### 2.2 MMap Error Handling

- Cover missing file, zero byte file, permission denied, short mapping, and bad
  adapter format.
- Output: negative tests.
- Validation: deterministic error messages.

### 2.3 AdapterCache v0 LRU

- Implement max_items and max_memory_bytes.
- Hit: reuse live `MMapAdapter`.
- Miss: mmap open, insert.
- Evict: close least recently used until within budget.
- Output: cache implementation and tests.
- Validation: hit/miss/evict counters and deterministic eviction order.

### 2.4 Memory Accounting

- Track mapped bytes, logical adapter bytes, estimated resident bytes, and RSS.
- Output: benchmark fields and cache stats.
- Validation: JSON includes `mapped_mib`, `rss_mib`, `cache_items`,
  `cache_hit`.

### 2.5 Tiered Cache Design Note

- Document v1 cache tiers: GPU/Metal hot, RAM/page-cache warm, SSD mmap cold.
- Include Chameleon/S-LoRA/FASTLIBRA influence and what we are not building yet.
- Output: `docs/adapter-cache.md`.
- Validation: design doc includes eviction cost model inputs.

## Phase 3 - Registry And Router

### 3.1 AdapterRegistry Directory Layout

- Support stable, candidate, archive directories.
- Scan `.adpt` files and build in-memory index.
- Output: registry implementation and fixtures.
- Validation: query by domain/status/base/version.

### 3.2 Latest Stable Selection

- Define version ordering and `valid_from` rules.
- Implement `latestStable(domain, base_model_id)`.
- Output: registry selector.
- Validation: stable beats candidate; deprecated excluded; newer version wins.

### 3.3 Router v0 Keyword Rules

- Map prompt keywords to domain candidates.
- Return top-k adapter IDs with scores and rationale.
- Output: router implementation and golden tests.
- Validation: prompts for security, code, flux, training route correctly.

### 3.4 Router v1 Task Embedding Stub

- Define interface for task embedding retrieval without requiring model download.
- Add deterministic fake embedding backend for tests.
- Output: router interface and tests.
- Validation: top-k ranking is stable and explainable.

### 3.5 Routing Telemetry

- Record chosen adapters, cache hit/miss, latency, user outcome/eval placeholder.
- Output: JSONL event schema.
- Validation: generated event validates against expected fields.

## Phase 4 - Runtime Binding And Generation Contract

### 4.1 Runtime API Contract

- Define Flux-facing API:
  - `Model.open(base_path)`
  - `Adapter.open(path)`
  - `Model.attach_adapter(adapter)`
  - `Model.detach_adapter(adapter_id)`
  - `Model.generate(prompt)`
  - `Adapter.close()`
- Output: contract doc and stubs.
- Validation: stubs return structured errors when llama.cpp is unavailable.

### 4.2 C ABI Boundary

- Define C ABI structs for model handle, adapter handle, attach request,
  generate request, and response JSON.
- Output: header file and minimal worker binary.
- Validation: compile-only test.

### 4.3 llama.cpp LoRA Attach Prototype

- Use llama.cpp API path for LoRA adapter init/set/free.
- Start with real GGUF LoRA if available; otherwise keep contract worker with
  explicit "mock backend" marker.
- Output: attach/generate/detach prototype.
- Validation: benchmark JSON includes backend and lifecycle.

### 4.4 Adapter Format Bridge

- Decide whether `.adpt` embeds GGUF LoRA bytes, references external GGUF, or
  stores tensors that convert to llama.cpp structures.
- Output: bridge design and one prototype path.
- Validation: one `.adpt` fixture can be accepted by runtime contract.

### 4.5 Multi-Adapter Attach v0

- Attach up to 2 adapters with scales.
- Define conflict policy: reject incompatible base or dtype.
- Output: runtime support and tests.
- Validation: lifecycle JSON lists both adapters.

## Phase 5 - Benchmark And SLO

### 5.1 Benchmark JSON v1

- Fields:
  - adapter, domain, status, size_mib
  - load_ms, mmap_ms, attach_ms, first_token_ms, generate_ms, detach_ms
  - cache_hit, cache_items, mapped_mib, rss_mib
  - backend, base_model_id, prompt_hash, ok
- Output: schema and writer.
- Validation: golden JSON field presence.

### 5.2 Cold vs Warm Benchmark

- Run same adapter twice.
- First run must report miss; second run must report hit.
- Output: benchmark command/test.
- Validation: hit/miss changes as expected.

### 5.3 Cache Pressure Benchmark

- Load adapters beyond max_items and max_memory.
- Output eviction events.
- Validation: final cache state within budget.

### 5.4 Router Benchmark

- Run a prompt set through router + registry + cache.
- Output per prompt routing and selected adapters.
- Validation: golden adapter IDs.

### 5.5 Regression Gate

- Define required checks before promote:
  - parser tests
  - registry/router tests
  - cache tests
  - runtime contract
  - benchmark JSON schema
- Output: one command or CMake target.
- Validation: command passes locally.

## Phase 6 - Training And Promotion Pipeline

### 6.1 Dataset Layout

- Define directory layout:
  - `data/domains/<domain>/raw`
  - `golden/<domain>`
  - `runs/<date>/<domain>`
- Output: docs and placeholder fixtures.
- Validation: script checks required directories.

### 6.2 Candidate Training Contract

- Define training output manifest independent of trainer implementation.
- Required: base_model_id, dataset hash, rank, dtype, train config, eval config.
- Output: `candidate_manifest.json` schema.
- Validation: manifest validator.

### 6.3 Convert Candidate To ADPT

- Implement converter contract: trainer output to `.adpt`.
- v0 can package dummy tensor bytes; real LoRA path comes later.
- Output: converter stub and fixture.
- Validation: produced `.adpt` passes parser and registry scan.

### 6.4 Golden Regression

- Define eval input/output format.
- Compare candidate vs current stable.
- Output: eval report JSON.
- Validation: promote blocked on failing score.

### 6.5 Promote Stable

- Move passing candidate to stable, archive previous stable, write supersedes.
- Output: promotion script.
- Validation: registry latest stable changes after promote.

## Phase 7 - Optimization Tracks

### 7.1 SSD Layout Optimization

- Profile adapter tensor access order.
- Repack `.adpt` tensor_data by layer and access locality.
- Output: layout report and repack tool design.
- Validation: fewer random reads or lower cold load time.

### 7.2 Prefetch Hints

- Add optional prefetch ranges to `.adpt` metadata or tensor index.
- Output: parser support and cache prefetch call.
- Validation: benchmark records prefetch bytes and time.

### 7.3 Adapter-Aware Scheduling

- Group requests by selected adapter set where useful.
- Avoid head-of-line blocking for cold adapters.
- Output: scheduler design and simulated test.
- Validation: synthetic workload shows lower P95/P99 wait.

### 7.4 KV Cache Integration

- Keep adapter cache and KV cache separate but telemetry-linked.
- Output: design note influenced by PagedAttention/SGLang/FASTLIBRA.
- Validation: benchmark schema can represent KV bytes and reuse hit.

### 7.5 Hot/Cold Expert Tiering

- Use PowerInfer/MoE-Infinity ideas for future expert pools.
- Output: design note for hot expert residency and cold expert offload.
- Validation: no implementation until adapter v1 is stable.

## Phase 8 - Real llama.cpp Artifact Unblock

This phase resolves the only remaining external blocker: running a real
llama.cpp LoRA attach against an actual local base GGUF and real LoRA artifact.

Storage rule: do not place model artifacts on the system disk. Use an external
or project-controlled fixture directory such as:

- `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`
- `/Volumes/Mac/2T训练ai计划/model-fixtures`

Download rule: prefer tiny fixtures. Do not download artifacts larger than 2 GiB
in one round unless a later manager instruction explicitly raises the limit.

### 8.1 Local Real Artifact Inventory

- Scan local external disks for real base `.gguf`, LoRA `.gguf`, PEFT
  `adapter_model.safetensors`, and matching tokenizer/config metadata.
- Exclude unrelated `.bin` caches and build artifacts.
- Record candidate path, size, SHA-256, model family, likely base model, and
  whether it can be used directly by llama.cpp.
- Output: `docs/real-llama-artifact-inventory.md`.
- Validation: inventory command is reproducible and reports zero false positive
  build/cache files.

### 8.2 Tiny Fixture Acquisition Plan

- If no compatible local pair exists, identify the smallest safe acquisition
  path for a base GGUF plus matching LoRA adapter.
- Prefer sources that are compatible with llama.cpp and document the matching
  base model.
- Record exact repo/file names, expected sizes, license note, target cache path,
  and SHA-256 verification plan.
- Output: `docs/real-llama-fixture-acquisition.md`.
- Validation: plan stays under the per-round 2 GiB download budget or marks the
  step blocked.

### 8.3 llama.cpp Toolchain Check

- Locate existing `llama-cli`, `llama-server`, or llama.cpp build tree.
- If missing, add a documented build/acquisition plan rather than building a
  large dependency blindly.
- Ensure `LLAMA_CACHE` or equivalent cache path points to an external disk.
- Output: `docs/llama-toolchain-status.md`.
- Validation: `llama-cli --help` or documented blocked reason.

### 8.4 Real LoRA Attach Smoke

- Run a minimal prompt with a real base GGUF and real LoRA adapter through
  llama.cpp, preferably using `llama-cli -m <base.gguf> --lora <adapter.gguf>`.
- Capture attach/load timings, RSS, and generated text into benchmark JSON.
- Output: `benchmarks/real_llama_lora_attach_smoke.json` or a blocked report.
- Validation: command exits 0 and benchmark JSON validates.

### 8.5 ADPT Real Artifact Bridge

- Extend the existing ADPT external bridge so an `.adpt` package can reference
  the real GGUF LoRA artifact and base model path/hash without embedding the
  large weights.
- Output: real-reference `.adpt` fixture and validator.
- Validation: runtime contract resolves paths, checks hashes, and refuses base
  model mismatches.

## Phase 9 - Real Runtime Binding MVP

This phase turns the Phase 8 real artifact proof into a runtime path that can be
called through the existing Model/Adapter contract. The first implementation may
use `llama-cli` as a process backend, but it must keep the same attach/generate
contract that a future C++/Metal binding will use.

Storage rule: Phase 9 must reuse the approved Phase 8 fixture pair and must not
download new model artifacts unless a later manager task explicitly says so.

### 9.1 Runtime Binding Boundary

- Define the minimal real backend contract for `Model.open`,
  `Model.attach_adapter`, `Model.generate`, and `Model.detach_adapter`.
- Document which fields are implemented by a `llama-cli` process backend and
  which remain reserved for the future in-process llama.cpp C API backend.
- Output: `docs/llamacpp-runtime-binding-mvp.md`.
- Validation: a validator confirms the boundary references ADPT runtime_bridge,
  external-path hash verification, benchmark fields, and detach semantics.

### 9.2 llama-cli Backend Adapter

- Add a backend adapter that resolves an ADPT `external_gguf_lora` bridge,
  verifies base/LoRA bytes and SHA-256, then builds a deterministic `llama-cli`
  command with `--mmap`, `--lora`, `--single-turn`, and `--offline`.
- Keep this backend process-scoped: it may model attach as part of process
  startup, but the response must preserve the same Model/Adapter envelope.
- Output: backend code plus a unit validator that checks command construction
  without launching a large generation.
- Validation: command uses approved external fixture paths, rejects mismatches,
  and never embeds GGUF bytes into `.adpt`.

### 9.3 Real Model API Smoke

- Drive the real-reference `.adpt` through the public runtime API:
  `Model.open(base, backend="llama.cpp-cli")`, `attach_adapter`, `generate`,
  and `detach_adapter`.
- Capture load/generate timings, RSS, mapped MiB, command, and generated text.
- Output: `benchmarks/real_model_api_lora_runtime.json` and validator.
- Validation: command exits 0, benchmark validates, and detach leaves the model
  with no attached adapters.

### 9.4 Runtime Error Matrix

- Add negative-path coverage for missing LoRA file, wrong LoRA hash, wrong base
  path, wrong base hash, incompatible base model id, and unsupported bridge kind.
- Output: validator or fixtures for deterministic runtime errors.
- Validation: every case returns a stable error code and does not launch
  `llama-cli` after metadata/path verification fails.

### 9.5 llama.cpp C API Shim Feasibility Probe

- Locate local llama.cpp headers/libraries and identify the exact symbols needed
  for in-process LoRA attach/detach.
- Compile only a tiny probe if headers are available; otherwise produce a
  blocked report with exact install/build steps.
- Output: C/C++ probe, `docs/llamacpp-c-api-shim-status.md`, or blocked report.
- Validation: compile probe passes, or the blocked report names missing headers,
  libraries, and expected paths.

### 9.5.1 Read-only Validator Repair

- Fix any Phase 9 validator that writes into the repo during validation so the
  read-only test agent can rerun the claimed command without mutating tracked,
  untracked, or ignored worktree files.
- The immediate known issue is
  `flux/tests/validate_llamacpp_c_api_shim_probe.py` compiling to
  `flux/build/llamacpp_c_api_probe`.
- Output: validator update and progress note.
- Validation: `scripts/validate_2t_adapter_runtime.sh` passes with
  `PYTHONDONTWRITEBYTECODE=1`, and before/after snapshots show no changed
  tracked, untracked, or ignored files except temporary files outside the repo.

## Phase 10 - In-Process llama.cpp Runtime Binding

This phase moves from the Phase 9 `llama-cli` process backend to an in-process
llama.cpp C API backend while preserving the same Flux-facing
`Model.open -> attach_adapter -> generate -> detach_adapter` contract.

Storage rule: Phase 10 must reuse the approved TinyLlama base and Law LoRA
fixture pair from Phase 8. Do not download new model artifacts and do not place
model files on the system disk.

Safety rule: every validator must be rerunnable by a read-only test agent. Any
compiled probe or generated smoke output must default to a temporary directory
outside the repo unless the output is the explicit task artifact.

### 10.1 C API Runtime Shim Contract

- Define the in-process backend boundary: model handle lifetime, adapter handle
  lifetime, attach/detach semantics, generate request/response fields, metrics,
  and error mapping.
- Keep the Flux-facing API compatible with the Phase 9 `llama.cpp-cli` backend
  so the router/cache/registry layers do not fork by backend.
- Output: `docs/llamacpp-c-api-runtime-contract.md` and validator.
- Validation: contract references the required llama.cpp symbols, ADPT
  `runtime_bridge` verification, mmap settings, free/cleanup order, benchmark
  fields, and read-only test constraints.

### 10.2 Native Shim Build Target

- Add a minimal native shim build/probe target that links against local
  Homebrew llama.cpp and ggml using `pkg-config --cflags --libs llama ggml`.
- The first target may only initialize/free the backend and report build
  metadata; it should not load the model yet.
- Output: native shim source/build harness and validator.
- Validation: compile/link/run succeeds from a temporary build directory, uses
  no model files, and leaves the repo status unchanged.

### 10.3 In-Process Base Model Open Smoke

- Load the TinyLlama base GGUF through `llama_model_load_from_file` with
  `use_mmap=true` and `use_mlock=false`, then create/free a context.
- Do not attach LoRA in this task.
- Output: benchmark JSON for base open/free and validator.
- Validation: command exits 0, records load time/RSS/mapped MiB, uses only the
  approved fixture root, and frees model/context cleanly.

### 10.4 In-Process LoRA Attach Smoke

- Load the TinyLlama base GGUF, load the Law LoRA GGUF through
  `llama_adapter_lora_init`, attach it with `llama_set_adapters_lora`, then
  detach/free all handles in deterministic order.
- Generation may be skipped in this task if attach/detach can be proven without
  token sampling; otherwise generate the minimum token count needed.
- Output: attach/detach benchmark JSON and validator.
- Validation: stable attach/detach result, no system-disk artifacts, RSS/mapped
  metrics recorded, and cleanup succeeds on both success and failure paths.

### 10.5 Flux C API Backend Adapter

- Expose the in-process backend behind the existing `Model.open`,
  `attach_adapter`, `generate`, and `detach_adapter` envelope as
  `backend="llama.cpp-c-api"`.
- Keep Phase 9 `llama.cpp-cli` available as a fallback/backend comparison.
- Output: backend adapter plus benchmark comparing CLI vs C API on the same
  prompt and fixture pair.
- Validation: both backends produce valid benchmark JSON and identical detach
  state semantics.

### 10.6 C API Runtime Error Matrix

- Add deterministic negative-path coverage for missing base/LoRA file, wrong
  SHA-256, incompatible base id, failed context creation, failed LoRA attach,
  and double-detach/free guardrails.
- Output: validator and fixtures as needed.
- Validation: every case returns stable structured errors and frees any native
  handles already acquired.

## Phase 11 - Native C API Generation

This phase removes the Phase 10.5 CLI generation fallback. The goal is to prove
that the in-process llama.cpp C API backend can tokenize, decode, sample, and
generate a small deterministic response while preserving the same
`Model.open -> attach_adapter -> generate -> detach_adapter` envelope.

Storage rule: Phase 11 must reuse the approved TinyLlama base and Law LoRA
fixture pair from Phase 8. Do not download new model artifacts and do not place
model files on the system disk.

Safety rule: keep initial generation tiny and deterministic. Prefer greedy or
fixed-seed sampling, `max_tokens <= 8`, `n_gpu_layers=0`, `use_mmap=true`, and
`use_mlock=false`. Every validator must be rerunnable by a read-only test agent
and must write temporary outputs outside the repo unless the output is the
explicit task artifact.

### 11.1 In-Process C API Generate Smoke

- Extend the native C harness beyond attach/detach: tokenize a prompt, decode
  the prompt, sample deterministically, decode 1-8 generated tokens, then
  detach/free adapter/context/model/backend in deterministic order.
- Use the existing TinyLlama base GGUF and Law LoRA GGUF only.
- Do not call `llama-cli`.
- Output: native C smoke, Python runner, benchmark JSON, and validator.
- Validation: command exits 0, `native_generate_enabled=true`,
  `fallback_backend=null`, generated token count is positive and bounded,
  first-token/generate timings and RSS/mapped MiB are recorded, and cleanup
  succeeds on both success and failure paths.

### 11.2 Flux C API Native Generate Backend

- Replace the Phase 10.5 `llama.cpp-c-api` generate fallback with the native C
  API generation path proven by 11.1.
- Preserve the same Flux-facing `Model.generate` response shape while removing
  the CLI fallback for the C API backend.
- Keep `llama.cpp-cli` available only as a comparison backend, not as the C API
  generate implementation.
- Output: backend adapter update plus benchmark comparing CLI vs native C API
  generation on the same prompt and fixture pair.
- Validation: C API benchmark records `native_generate_enabled=true`, contains
  no CLI fallback command in `llama_cpp_c_api`, and detach semantics remain
  identical.

### 11.3 Native Generation Error Matrix

- Add deterministic negative-path coverage for tokenization failure, context
  window overflow, decode failure injection, sampler/selection failure, invalid
  token budget, and cleanup after partial generation.
- Output: validator and structured error matrix JSON.
- Validation: every case returns stable structured errors, generates no
  unbounded token stream, and frees all native handles already acquired.

### 11.4 Native Generate Benchmark Guardrail

- Add a compact benchmark guardrail for native C API generation latency and
  memory: load, attach, prompt decode, first token, total generation, detach,
  RSS, mapped MiB, and tokens/sec.
- Output: benchmark validator and documented threshold policy.
- Validation: benchmark schema is stable and can be compared against Phase 9
  CLI and Phase 10 C API attach/detach measurements.

## Phase 12 - Dynamic Adapter Control Plane E2E

This phase reconnects the Flux-side control plane to the native C API
generation path. The goal is to stop treating native generation as a manual
`Model.open -> attach -> generate -> detach` sample and prove a routed request
can select an adapter from registry metadata, open it through the mmap/cache
layer, attach it to the native backend, generate, detach, and leave auditable
trace data.

Storage rule: Phase 12 must reuse the approved TinyLlama base and Law LoRA
fixture pair plus existing ADPT fixtures. Do not download new model artifacts
and do not place model files on the system disk.

Safety rule: keep generation bounded (`max_tokens <= 8`), keep
`backend="llama.cpp-c-api"`, require `fallback_backend=null`, and keep every
validator rerunnable by a read-only test agent without changing the worktree.

### 12.1 Router/Registry/Cache Native Generate E2E

- Build a compact runner that accepts a prompt, routes it through the existing
  Router/Registry selection path, opens the selected ADPT through
  AdapterCache/MMapAdapter semantics, attaches it to `Model.open(...,
  backend="llama.cpp-c-api")`, generates, detaches, and records a structured
  trace.
- The trace must include router decision, selected adapter metadata/path,
  registry status/domain/version, cache hit/miss and resident item accounting,
  native generate detail, benchmark row, and cleanup/detach state.
- Output: trace JSON plus validator.
- Validation: no `llama-cli` fallback, bounded token budget, stable schema,
  selected ADPT resolves to the approved real LoRA bridge, cache accounting is
  consistent, detach leaves no attached adapters, and read-only test agent can
  replay the runner to a temporary output without changing the worktree.

## Phase 13 - Training Data Provenance and Small Candidate Dataset

This phase makes the next training step auditable before any larger adapter
training is allowed. The current project has smoke fixtures and approved model
runtime fixtures, but not yet a real trainable data corpus with explicit
source, permission, license, and intended-use status. Phase 13 creates that
gate first.

Storage rule: do not download new model artifacts and do not write model files
to the system disk. Dataset manifests and small text fixtures may live in the
repo only when they are intentionally tiny, source-attributed, and suitable for
tests. Larger future datasets must live under the external 2T plan volumes.

Safety rule: no web scraping and no ambiguous-license training data in this
phase. Every trainable row must point to a `source_id` whose permission status
is explicit. Unknown-license or third-party model-card-unknown artifacts may be
listed for runtime smoke tests but must be blocked from training inputs.

### 13.1 Source Manifest and License Gate

- Inventory the existing local training smoke fixtures, golden fixtures, model
  runtime fixtures, and historical local LoRA artifacts into a source manifest.
- Define a compact source manifest schema with `source_id`, `kind`, `path`,
  `origin`, `license`, `permission_status`, `allowed_uses`, `blocked_uses`,
  `sha256` or directory hash when practical, and notes for unresolved licenses.
- Add a validator that checks every dataset row in the current small training
  fixture layout references a known `source_id`, every training-allowed source
  has explicit permission, unknown-license sources are not marked trainable, and
  runtime-only fixtures remain separated from trainable datasets.
- Output: source policy doc, manifest schema, one or more local manifest JSON
  files, and validator integration.
- Validation: validator passes, regression gate includes the new provenance
  check, temporary read-only replay does not change the worktree, and no new
  model/data downloads occur.

### 13.2 Source-Gated Tiny Training Pack

- Materialize a tiny, deterministic training/eval pack from the existing
  13.1-approved local source manifest without adding new data.
- Include only trainable smoke rows whose `source_id` is known, whose source has
  explicit training permission, and whose row hash can be reproduced from the
  source JSONL content. Include golden rows only as eval/regression references,
  not as training samples.
- Define a compact train-pack manifest with pack id, version, created date,
  domains, source manifest reference, train/eval row entries, row hashes, byte
  counts, and intended downstream use for the first tiny adapter training
  smoke.
- Add a validator that rejects runtime-only model fixtures, historical
  inventory-only artifacts, unknown-license sources, duplicate row IDs, stale
  row hashes, missing source IDs, and oversized local test packs.
- Output: train-pack policy/doc note, train-pack manifest/schema or fixture,
  and validator integration.
- Validation: validator passes, regression gate includes the new pack check,
  temporary read-only replay does not change the worktree, and no new model or
  data downloads occur.

## Phase 14 - Tiny Adapter Training Smoke

This phase starts the smallest real training path that can feed the
disk-resident adapter runtime. The first step is deliberately a preflight: the
runtime fixture is GGUF for inference, while adapter training usually needs a
trainable base format and a working local training backend. Do not assume the
training stack exists; detect it and produce a machine-checkable decision.

Storage rule: any future training output must go under the external 2T plan
volumes, not the system disk. Do not download base models or datasets in the
preflight step. Existing local model/training artifacts may be inventoried.

Safety rule: keep the first train run tiny, bounded, and reproducible. If no
local trainable base/backend is available, the correct result is a blocked
preflight report with exact missing prerequisites, not a network download.

### 14.1 Tiny LoRA Training Preflight

- Inspect the local machine for viable tiny adapter training backends, such as
  MLX/LoRA scripts, PEFT/Transformers, llama.cpp finetune tools, or existing
  project scripts. Record versions and missing prerequisites without installing
  packages.
- Inspect external 2T plan volumes for local trainable base model candidates
  and prior adapter-training artifacts. Distinguish inference-only GGUF
  fixtures from trainable base formats.
- Use the 13.2 source-gated tiny training pack as the required dataset input
  and verify it is readable, tiny, source-gated, and hash-stable.
- Produce a preflight JSON/report that selects the safest next training path
  when possible, or marks training blocked with concrete missing files/tools.
- Output: training preflight doc/report, machine-readable preflight JSON, and
  validator integration.
- Validation: validator passes, regression gate includes the preflight check,
  no packages are installed, no model/data downloads occur, no model files are
  written to the system disk, and read-only test replay leaves the worktree
  unchanged.

### 14.2 Tiny MLX LoRA Training Smoke

- Use `benchmarks/tiny_lora_training_preflight.json` as the canonical
  preflight input. Do not rediscover or change the selected training path unless
  the preflight validator fails.
- Materialize `train.jsonl`, `valid.jsonl`, and optional `test.jsonl` only from
  the 13.2 source-gated tiny training pack, under the external run root selected
  by 14.1:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2`.
- Run the external MLX virtual environment selected by 14.1 with offline
  Hugging Face environment variables, the local MLX/HF safetensors base
  snapshot, and a bounded smoke configuration: `--iters 1`, `--batch-size 1`,
  `--max-seq-length 128`, `--num-layers 1`, `--val-batches 1`, and
  `--save-every 1`.
- Keep all generated training data, caches, logs, and adapter outputs on the
  external 2T plan volume. Do not install packages, download models/data, use
  the inference-only GGUF runtime fixtures as a trainable base, or write model
  files to the system disk.
- Emit a tiny training run report and candidate training manifest that record
  the source-gated pack hashes, preflight report hash, base model path, MLX
  versions, command, offline environment, bounded token/iteration settings,
  output artifact hashes, and adapter output directory.
- Output: MLX data materialization script/runner, tiny training benchmark or
  report JSON, candidate training manifest, and validator integration.
- Validation: validator confirms the data rows derive only from the 13.2 pack,
  the run used the selected 14.1 MLX path and local base snapshot, no
  package/model/data download was performed, adapter artifacts were written only
  under the external run root, and the regression gate includes the 14.2 check.

### 14.3 Tiny MLX LoRA Candidate Runtime Bridge

- Use the 14.2 tiny MLX LoRA candidate output as the canonical input. Do not
  retrain, install packages, download models/data, or replace the selected base.
- Inspect the generated MLX adapter files and candidate training manifest.
  Record adapter config, safetensors hashes, rank, tuned layers, base model
  compatibility, and whether the output can be referenced directly or needs a
  conversion/package step for the ADPT runtime path.
- Define the smallest safe bridge path for this real tiny adapter: either an
  ADPT reference package that points to the MLX adapter artifact, or a blocked
  report with exact missing converter/runtime prerequisites.
- Keep all large adapter artifacts on the external 2T plan volume. Repository
  outputs should be machine-readable reports, schemas, validators, or tiny
  metadata only.
- Output: bridge decision report/schema or doc, validator integration, and any
  tiny metadata fixture needed for the ADPT/runtime flow.
- Validation: validator confirms the bridge input hashes match the 14.2
  candidate manifest, no training/download occurred, no system disk model file
  was written, and the regression gate includes the bridge check.

### 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight

- Use the 14.3 bridge decision report as the canonical input. Do not retrain,
  install packages, download models/data, copy large adapter artifacts into the
  repo, or replace the selected 14.1/14.2 base.
- Inspect only local/offline options for making the 14.2 MLX LoRA candidate
  attachable by the disk-resident runtime: a validated MLX safetensors LoRA to
  llama.cpp GGUF LoRA converter, or a minimal MLX runtime backend path that can
  attach the existing external safetensors artifact directly.
- Produce a machine-checkable preflight decision that either selects one
  bounded, local next implementation path, or remains blocked with exact
  missing converter/backend prerequisites.
- Keep all large adapter/model artifacts on the external 2T plan volume.
  Repository outputs should be reports, docs, validators, or tiny metadata
  only.
- Output: runtime-compatible payload preflight report/doc and validator
  integration.
- Validation: validator confirms the 14.3 input hash, no training/download
  occurred, no system disk model file was written, no unsupported ADPT package
  was created, and the regression gate includes the 14.4 check.

### 14.5 Tiny MLX LoRA Direct Generate Smoke

- Use the 14.4 runtime-compatible payload preflight report as the canonical
  input. Do not retrain, install packages, download models/data, convert
  adapter payloads, copy large adapter artifacts into the repo, or replace the
  selected 14.1/14.2 base.
- Run one bounded offline `mlx_lm.generate` smoke with the selected local
  MLX/HF safetensors base and the external 14.2 adapter directory. Keep the
  generation tiny and reproducible with `--max-tokens 8`, `--temp 0`,
  `--seed 1`, `--max-kv-size 128`, a timeout, and external log/cache paths.
- Record whether the existing MLX LoRA safetensors adapter can be attached and
  used for generation through the local MLX path. This is a runtime/backend
  smoke only; it is not an ADPT GGUF payload conversion and not large-scale
  training.
- Keep all logs, caches, and any generated runtime scratch under the external
  2T plan volume. Repository outputs should be reports, docs, validators, or
  tiny metadata only.
- Output: tiny MLX direct-generate smoke report/log and validator integration.
- Validation: validator confirms the 14.4 input hash, selected command bounds,
  offline environment, external-only paths, no training/download/conversion,
  no system disk model write, and the regression gate includes the 14.5 check.

### 14.6 Flux MLX Direct Generate Backend Adapter

- Use the 14.5 direct-generate smoke report as the canonical input. Do not
  retrain, install packages, download models/data, convert adapter payloads,
  copy large adapter artifacts into the repo, or replace the selected base.
- Add the smallest Flux runtime backend adapter that can drive the same local
  MLX/HF safetensors base and external 14.2 adapter directory through a
  bounded `mlx_lm.generate` command while preserving the existing
  `Model.open -> attach_adapter -> generate -> detach_adapter` envelope.
- Keep this as a process-backed MLX bridge until a native MLX in-process API is
  explicitly selected. It must expose backend identity, command bounds,
  offline environment, attach/generate timings, generated text, and structured
  errors without pretending to be the llama.cpp C API backend.
- Output: Flux MLX backend adapter code/report and validator integration.
- Validation: validator confirms the 14.5 input hash, backend command
  construction, external-only paths, no training/download/conversion, bounded
  generate settings, detach cleanup semantics, and regression gate entry.

## Phase 15 - Single-User Runtime Server Control Plane

### 15.1 Runtime Job Ledger And CLI Contract

- Treat this machine as a single-user local server. Define the runtime control
  surface first; do not build a GUI, OS shell, daemon supervisor, or app
  runtime in this task.
- Define an append-only job ledger contract for runtime requests. Required
  fields: `job_id`, `created_at`, `prompt_hash`, `requested_domains`,
  `router_decision`, `adapter_ids`, `backend`, `base_model_id`,
  `base_model_path_ref`, `cache_policy`, `status`, `timings`,
  `resource_snapshot`, `artifact_paths`, and structured `error`.
- Define the CLI contract for read-only inspection commands:
  - `fluxctl status`
  - `fluxctl jobs list`
  - `fluxctl jobs show <job_id>`
  - `fluxctl adapters list`
  - `fluxctl backends list`
- The contract must use external runtime state rooted at
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`; repository
  fixtures must stay tiny and must not include model/adapters beyond existing
  `.adpt` fixtures.
- The first implementation may be schema/doc/validator only. It must not run
  training, download models/data, copy large adapters into the repo, write
  model files to the system disk, or perform long generation.
- Output: CLI/job-ledger contract doc, JSON schema or fixture, validator, and
  regression-gate entry.
- Validation: validator confirms required command names, job ledger fields,
  external-state root, no GUI/OS/app scope, no model payload files in repo, and
  regression-gate coverage.

### 15.2 `fluxctl` Read-Only Status/List CLI Skeleton

- Implement the smallest CLI skeleton that reads the 15.1 fixtures/state and
  prints deterministic JSON for the five read-only commands.
- Validation: golden JSON output for each command and no external state
  mutation.

### 15.3 Local Runtime Queue State Machine

- Define queued/running/succeeded/failed/cancelled states and allowed
  transitions for runtime generation jobs.
- Validation: deterministic transition tests and hard failure on illegal
  transitions.

### 15.4 Runtime Resource Guardrail Integration

- Attach disk, RSS, swap, mmap bytes, and cache item checks to job admission.
- Validation: tiny fixture jobs report resource snapshots and reject configured
  over-budget cases.

### 15.5 Runtime State Bootstrap Preflight Contract

- Define the smallest read-only preflight contract for the fixed external
  runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`.
- The preflight must validate the expected local runtime-state shape before a
  job is admitted: status document, append-only ledger path, adapter index,
  backend index, artifact directory references, and external-only model/base
  references. Missing or malformed state must be reported as structured
  preflight failures, not repaired implicitly.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, or copied external runtime
  state. The implementation must not create directories, mutate the external
  runtime root, start a daemon, build GUI/OS/app runtime surfaces, run
  training, download data/models, or perform generation.
- The first implementation may be doc/fixture/validator only.
- Output: runtime-state preflight contract doc, tiny valid/invalid fixtures,
  validator, and regression-gate entry.
- Validation: validator confirms the fixed external root, required state
  paths, structured failure cases, no fixture mutation, no large payloads in
  repository fixtures, and no GUI/OS/app/daemon/supervisor scope.

### 15.6 Runtime Job Admission Dry-Run Contract

- Define a read-only queued-job admission dry-run that combines the 15.5
  bootstrap preflight, 15.4 resource guardrail, indexed adapter/backend checks,
  external-only base model refs, and mmap cache-policy validation before a job
  would enter execution.
- The dry-run must report deterministic `would_admit` and structured
  `blocked_reasons` without appending the ledger, creating artifact
  directories, mutating the external runtime root, starting a daemon, building
  GUI/OS/app runtime surfaces, training, downloading, or generating.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, or copied external runtime
  state.
- Output: admission dry-run contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms accepted and rejected dry-run cases, no input
  or fixture mutation, fixed external root, no payload files, no side effects,
  and no GUI/OS/app/daemon/supervisor scope.

### 15.7 Runtime Job Ledger Append Plan Contract

- Define a no-side-effect append plan for a queued job that has already passed
  the 15.6 admission dry-run. The plan must resolve the fixed external ledger
  path reference, compute the next append-only `ledger_seq` from caller-provided
  ledger metadata, hash the exact snapshot that would be appended, and report
  deterministic `would_append` plus structured `blocked_reasons`.
- This task must not append the ledger, create artifact directories, mutate the
  external runtime root, start a daemon, build GUI/OS/app runtime surfaces, run
  training, download data/models, copy model payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, or copied external runtime
  state.
- Output: append-plan contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms accepted and rejected append-plan cases,
  append-only sequence semantics, fixed external root, deterministic snapshot
  hashing, no fixture mutation, no payload files, no side effects, and no
  GUI/OS/app/daemon/supervisor scope.

### 15.8 Runtime Job Ledger Readback Projection Contract

- Define a read-only ledger projection for append-only runtime job snapshots.
  The projection must derive latest-by-`job_id` job state, per-job append
  history, and aggregate status counts from JSONL snapshots without mutating
  the ledger or trusting caller-provided summaries.
- The projection must enforce append-only ordering, stable `created_at` and
  `prompt_hash` per `job_id`, monotonic `ledger_seq`, known queue states,
  schema-valid 15.1 job fields, external-only path refs, and deterministic
  sort order for `fluxctl jobs list`, `fluxctl jobs show <job_id>`, and
  `fluxctl status` inputs.
- This task must not append the ledger, create artifact directories, mutate the
  external runtime root, start a daemon, build GUI/OS/app runtime surfaces, run
  training, download data/models, copy model payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, or copied external runtime
  state.
- Output: readback projection contract doc, helper, tiny fixture, validator,
  and regression-gate entry.
- Validation: validator confirms latest-state and history projection,
  deterministic ordering, malformed-ledger rejection, fixed external root,
  no fixture mutation, no payload files, no side effects, and no
  GUI/OS/app/daemon/supervisor scope.

### 15.9 Runtime Job Claim Plan Contract

- Define a no-side-effect claim/start plan for selecting one queued runtime job
  from the 15.8 readback projection and planning the exact `running` snapshot
  that a future local runner invocation would append.
- The plan must support deterministic oldest-queued selection and explicit
  `job_id` selection. It must require the latest job state to be `queued`,
  enforce the known `queued` -> `running` transition, compute the next
  append-only `ledger_seq` from caller-provided ledger metadata only when that
  metadata's `current_max_ledger_seq` exactly matches the maximum `ledger_seq`
  in the 15.8 readback projection, derive a deterministic claim token and
  snapshot hash, and report `would_claim` plus structured `blocked_reasons`.
- This task must not append the ledger, create artifact directories, mutate the
  external runtime root, start a daemon, build GUI/OS/app runtime surfaces, run
  training, download data/models, copy model payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, or copied external runtime
  state.
- Output: claim-plan contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms deterministic queued-job selection, accepted
  and rejected claim plans, transition enforcement, fixed external root,
  deterministic snapshot hashing, no fixture mutation, no payload files, no
  side effects, and no GUI/OS/app/daemon/supervisor scope.

### 15.10 Runtime Job Completion Plan Contract

- Define a no-side-effect completion plan for a job whose latest state in the
  15.8 readback projection is `running`. The plan must produce the exact
  terminal snapshot that a future local runner invocation would append for
  `succeeded`, `failed`, or `cancelled`.
- The plan must require a known 15.3 transition, fixed external runtime state
  root, external-only artifact path refs, structured `error` for failed jobs,
  bounded `timings` and `resource_snapshot` updates, and exact synchronization
  between caller ledger metadata and the 15.8 projection max `ledger_seq`.
- It must compute deterministic `next_ledger_seq`, `completion_token`, and
  `snapshot_hash`, and report `would_complete` plus structured
  `blocked_reasons`.
- This task must not append the ledger, create artifact directories, mutate the
  external runtime root, start a daemon, build GUI/OS/app runtime surfaces, run
  training, download data/models, copy model payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, or copied external runtime
  state.
- Output: completion-plan contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms accepted and rejected completion plans,
  transition enforcement, fixed external root, deterministic snapshot hashing,
  no fixture mutation, no payload files, no side effects, and no
  GUI/OS/app/daemon/supervisor scope.

### 15.11 Runtime Prompt Envelope Contract

- Define a no-side-effect prompt envelope contract for materializing the raw
  prompt that corresponds to a 15.1 `prompt_hash` immediately before local
  backend invocation. The ledger must continue to store only `prompt_hash`, not
  raw prompt text.
- The envelope must bind prompt bytes/text to a deterministic `prompt_hash`,
  bounded prompt size, requested domains, router decision id, job id, and the
  fixed external runtime state root. It must support inline tiny test prompts
  and external runtime-state prompt references, but repository fixtures must
  stay tiny and must not contain private prompts, model weights, generated
  artifacts, or copied external runtime state.
- The plan must consume an existing queued or running 15.1 job snapshot and
  report deterministic `would_materialize`, `prompt_envelope_hash`, and
  structured `blocked_reasons` without appending the ledger, writing prompt
  files, creating artifact directories, mutating external runtime state,
  starting a daemon, building GUI/OS/app runtime surfaces, running training,
  downloading, copying model payloads, or performing generation.
- Output: prompt-envelope contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms hash binding, fixed external root,
  bounded prompt size, accepted and rejected envelope cases, no fixture
  mutation, no payload files, no side effects, and no
  GUI/OS/app/daemon/supervisor scope.

### 15.12 Runtime Backend Invocation Plan Contract

- Define a no-side-effect backend invocation plan for a runtime job whose
  latest state is `running` after 15.9 claim planning and whose prompt has a
  valid 15.11 prompt envelope. This is a planning contract only, not a runner.
- The plan must bind `job_id`, `claim_token`, `prompt_envelope_hash`,
  `router_decision`, `adapter_ids`, `backend`, `base_model_id`,
  `base_model_path_ref`, `cache_policy`, bounded generation settings, and
  external-only artifact path refs under the fixed runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`.
- The plan must distinguish supported local backends such as
  `llama.cpp-c-api` and `flux-mlx-direct`, require mmap/cache intent for
  disk-resident parameters, reject repo-local model payload refs, and report
  deterministic `would_invoke`, `invocation_token`, `invocation_plan_hash`,
  and structured `blocked_reasons`.
- This task must not invoke a backend, append the ledger, create artifact
  directories, mutate the external runtime root, start a daemon, build GUI/OS
  shell/app runtime surfaces, run training, download data/models, copy model
  payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, copied external runtime state,
  or private prompt text.
- Output: backend-invocation-plan contract doc, helper, tiny fixture,
  validator, and regression-gate entry.
- Validation: validator confirms accepted and rejected invocation plans,
  fixed external root, prompt-envelope and running-job binding, backend/base/
  adapter consistency, bounded generation settings, deterministic hashing, no
  fixture mutation, no payload files, no side effects, and no
  GUI/OS/app/daemon/supervisor scope.

### 15.13 Runtime Invocation Result Capture Contract

- Define a no-side-effect invocation result capture contract for a runtime job
  that has a successful 15.12 backend invocation plan and a caller-provided
  future local backend result. This is result normalization for later ledger
  completion, not a backend runner.
- The contract must bind `job_id`, `invocation_token`,
  `invocation_plan_hash`, `backend`, terminal `status`, bounded `timings`,
  bounded `resource_snapshot`, external-only `artifact_paths`, and structured
  `error` under the fixed runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`.
- It must require terminal statuses compatible with 15.3/15.10, keep raw
  prompt text and generated text out of the ledger, require external artifact
  refs under `artifacts/<job_id>/`, reject repo-local model or adapter
  payload refs, and report deterministic `would_capture`,
  `result_capture_token`, `result_capture_hash`, completion input metadata,
  and structured `blocked_reasons`.
- This task must not invoke a backend, append the ledger, create artifact
  directories, mutate the external runtime root, start a daemon, build GUI/OS
  shell/app runtime surfaces, run training, download data/models, copy model
  payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, copied external runtime state,
  private prompt text, or generated response text.
- Output: invocation-result-capture contract doc, helper, tiny fixture,
  validator, and regression-gate entry.
- Validation: validator confirms accepted and rejected capture cases, 15.12
  invocation-plan binding, terminal status semantics, fixed external root,
  bounded timings/resource/artifact metadata, structured error handling,
  deterministic hashing, no fixture mutation, no payload files, no side
  effects, and no GUI/OS/app/daemon/supervisor scope.

### 15.14 Runtime Artifact Manifest Contract

- Define a no-side-effect artifact manifest contract for the external
  artifact refs produced by a future local runner and normalized by the 15.13
  invocation result capture. This is artifact metadata validation, not an
  artifact writer, backend runner, ledger appender, daemon, GUI, OS shell, or
  app runtime.
- The manifest must bind `job_id`, `result_capture_hash`,
  `invocation_plan_hash`, `backend`, terminal `status`, fixed external
  runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`,
  and the exact `artifact_paths` accepted by 15.13.
- Each manifest item must use an external-only `path_ref` under
  `artifacts/<job_id>/`, declare `artifact_kind`, `content_type`,
  bounded `byte_count`, `sha256`, and `created_at`, and must not inline raw
  prompt text, generated response text, model weights, adapter payloads, or
  copied external runtime state.
- The contract must bound artifact count and total bytes, reject repo-local
  model or adapter payload refs, reject missing or extra manifest entries
  relative to the 15.13 capture artifact paths, and report deterministic
  `would_accept_manifest`, `artifact_manifest_hash`, and structured
  `blocked_reasons`.
- This task must not invoke a backend, append the ledger, create artifact
  files or directories, mutate the external runtime root, start a daemon,
  build GUI/OS shell/app runtime surfaces, run training, download data/models,
  copy model payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, copied external runtime state,
  private prompt text, or generated response text.
- Output: artifact-manifest contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms accepted and rejected manifest cases, 15.13
  result-capture binding, exact artifact path coverage, fixed external root,
  bounded artifact metadata, deterministic hashing, no fixture mutation, no
  payload files, no side effects, and no GUI/OS/app/daemon/supervisor scope.

### 15.15 Runtime Job Audit Snapshot Contract

- Define a no-side-effect runtime job audit snapshot contract for one terminal
  local runtime job. The snapshot is a deterministic read-only metadata
  projection across the 15.1 append-only ledger contract, 15.8 readback
  projection, 15.10 completion plan, 15.11 prompt envelope, 15.12 backend
  invocation plan, 15.13 invocation result capture, and 15.14 artifact
  manifest. It is not a backend runner, artifact reader, ledger appender,
  daemon, GUI, OS shell, app runtime, or supervisor.
- The snapshot must bind `job_id`, `ledger_seq`, `prompt_hash`,
  `requested_domains`, `router_decision`, `adapter_ids`, `backend`,
  `base_model_id`, `base_model_path_ref`, `cache_policy`, terminal `status`,
  `claim_token`, `completion_plan_hash`, `prompt_envelope_hash`,
  `invocation_plan_hash`, `result_capture_hash`, `artifact_manifest_hash`,
  fixed external runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`, and exact
  `artifact_paths`.
- The contract must read only caller-provided metadata records or tiny
  fixtures. It must not open artifact files, read generated response text,
  read raw prompt text, mmap/load model weights, mmap/load adapter payloads,
  inspect private prompt bodies, or copy external runtime state into the
  repository.
- The snapshot must reject mismatched `job_id`, terminal `status`, `backend`,
  `prompt_hash`, adapter ids, base model refs, claim token, completion plan
  hash, prompt envelope hash, invocation plan hash, result capture hash,
  artifact manifest hash, fixed-root refs, missing or extra chain records,
  repo-local model or adapter payload refs, and non-external artifact refs.
- Accepted snapshots must report deterministic `would_accept_snapshot`,
  `audit_snapshot_hash`, compact `snapshot_metadata`, and structured
  `blocked_reasons`. The `snapshot_metadata` must contain only hashes, ids,
  bounded timings/resource summaries, external path refs, and artifact
  metadata already accepted by 15.14; it must not inline raw prompt text,
  generated response text, model weights, adapter payloads, payload bytes, or
  copied external runtime state.
- This task must not invoke a backend, append the ledger, create artifact
  files or directories, mutate the external runtime root, start a daemon,
  build GUI/OS shell/app runtime surfaces, run training, download data/models,
  copy model payloads, or perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, copied external runtime state,
  private prompt text, or generated response text.
- Output: audit-snapshot contract doc, helper, tiny fixture, validator, and
  regression-gate entry.
- Validation: validator confirms accepted and rejected audit snapshot cases,
  complete chain binding from 15.1 through 15.14, fixed external root,
  deterministic hashing, bounded metadata, no fixture mutation, no payload
  files, no side effects, and no GUI/OS/app/daemon/supervisor scope.

### 15.16 Runtime Active Working Set Plan Contract

- Define a no-side-effect runtime active working set plan contract for one
  admitted local runtime job on this single-user local server. The plan turns
  the 15.15 audit snapshot and indexed runtime metadata into a deterministic
  list of disk-resident parameter path refs to open later through mmap/cache
  policy. It is not a model loader, backend runner, artifact reader, ledger
  appender, daemon, GUI, OS shell, app runtime, or supervisor.
- The plan must bind `working_set_plan_id`, `job_id`, `created_at`,
  `audit_snapshot_hash`, `prompt_hash`, `requested_domains`,
  `router_decision`, `adapter_ids`, `backend`, `base_model_id`,
  `base_model_path_ref`, `cache_policy`, fixed external runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`,
  `mmap_policy`, `resident_memory_budget_bytes`, `planned_mmap_bytes`,
  `planned_resident_bytes`, `load_order`, `working_set_items`,
  `eviction_candidates`, and structured `blocked_reasons`.
- `working_set_items` must describe only external path refs and bounded
  metadata for the base model, selected adapters, experts, or small models:
  item id, item kind, source index, external `path_ref`, expected byte count,
  mmap/read mode, attach order, cache key, and compatibility hash. The plan
  must not inline prompt text, generated response text, model weights, adapter
  payloads, payload bytes, or copied external runtime state.
- The contract must reject missing or mismatched 15.15 audit-snapshot fields,
  repo-local or system-disk payload refs, non-external model/adapter refs,
  duplicate cache keys, out-of-order attach plans, unbounded mmap bytes,
  resident-memory budget overflows, and unknown backend/cache policy ids. It
  must report deterministic `would_accept_working_set_plan`,
  `working_set_plan_hash`, compact metadata, and structured blocked reasons.
- This task must not open artifact files, read raw prompt text, read generated
  response text, mmap/load model weights, mmap/load adapter payloads, invoke a
  backend, append the ledger, create artifact files or directories, mutate the
  external runtime root, start a daemon, build GUI/OS shell/app runtime
  surfaces, run training, download data/models, copy model payloads, or
  perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, copied external runtime state,
  private prompt text, or generated response text.
- Output: active-working-set plan contract doc, helper, tiny fixture,
  validator, and regression-gate entry.
- Validation: validator confirms accepted and rejected working set plan cases,
  15.15 audit-snapshot binding, fixed external root, external-only path refs,
  bounded mmap/resident memory budgets, deterministic hashing, no fixture
  mutation, no payload files, no side effects, and no GUI/OS/app/daemon/
  supervisor scope.

### 15.17 Runtime Working Set Materialization Dry-Run Contract

- Define a deterministic no-side-effect runtime working-set materialization
  dry-run contract for one accepted 15.16 active working-set plan on this
  single-user local server. The dry-run turns planned disk-resident parameter
  refs into the ordered handle/cache/mmap decisions that a later runtime
  executor can perform. It is not a model loader, mmap opener, file reader,
  backend runner, artifact reader, ledger appender, daemon, GUI, OS shell,
  app runtime, or supervisor.
- The dry-run must bind `materialization_dry_run_id`, `job_id`, `created_at`,
  `working_set_plan_hash`, `audit_snapshot_hash`, `prompt_hash`, `backend`,
  `base_model_id`, `adapter_ids`, `cache_policy`, fixed external runtime
  state root `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`,
  `runtime_resource_snapshot`, `materialization_steps`, `cache_decisions`,
  `cleanup_plan`, `expected_open_handles`, `expected_mmap_bytes`,
  `expected_resident_bytes`, and structured `blocked_reasons`.
- `materialization_steps` must describe only metadata and external path refs
  already accepted by 15.16: step id, item id, item kind, source index,
  external `path_ref`, expected byte count, cache key, action
  (`reuse_cached_handle`, `would_mmap_open`, `would_read_through_cache`, or
  `would_skip_blocked`), open mode, attach order, lifecycle state, and cleanup
  action. The dry-run must not inline prompt text, generated response text,
  model weights, adapter payloads, payload bytes, opened handles, copied
  external runtime state, or file contents.
- The contract must reject missing or mismatched 15.16 fields, an unaccepted
  working-set plan, fixed-root mismatches, repo-local or system-disk payload
  refs, non-external model/adapter refs, duplicate cache keys or handle ids,
  steps that do not match 15.16 `load_order`, unbounded handle counts,
  expected mmap/resident bytes that exceed the 15.16 plan, unknown cache
  actions, and any attempted backend invocation, generation, ledger append,
  artifact mutation, real mmap/open/read, download, training, or model copy.
- Accepted dry-runs must report deterministic
  `would_accept_materialization_dry_run`,
  `materialization_dry_run_hash`, compact metadata, ordered cache decisions,
  cleanup intent, and structured blocked reasons.
- This task must not open artifact files, read raw prompt text, read generated
  response text, mmap/load model weights, mmap/load adapter payloads, invoke a
  backend, append the ledger, create artifact files or directories, mutate the
  external runtime root, start a daemon, build GUI/OS shell/app runtime
  surfaces, run training, download data/models, copy model payloads, or
  perform generation.
- Repository fixtures must remain tiny and must not contain model weights,
  large adapter payloads, generated artifacts, copied external runtime state,
  private prompt text, generated response text, opened handle data, or file
  contents.
- Output: materialization dry-run contract doc, helper, tiny fixture,
  validator, and regression-gate entry.
- Validation: validator confirms accepted and rejected materialization dry-run
  cases, 15.16 active-working-set binding, fixed external root,
  external-only path refs, bounded handle/cache/mmap/resident budgets,
  deterministic hashing, no fixture mutation, no payload files, no side
  effects, and no GUI/OS/app/daemon/supervisor scope.

## Ready Queue

Start with these tasks. They are small and mostly parallel-safe:

- 0.1 Repo State Snapshot
- 1.1 ADPT v1 Binary Spec
- 1.2 Metadata JSON Schema
- 2.5 Tiered Cache Design Note

After 1.1 and 1.2 complete:

- 1.3 ADPT Fixture Builder
- 1.4 ADPT Header Parser
- 3.1 AdapterRegistry Directory Layout
- 5.1 Benchmark JSON v1

After 1.4 completes:

- 2.1 MMapAdapter Object
- 2.2 MMap Error Handling
- 1.5 ADPT CLI Inspect

After 2.1 and 3.1 complete:

- 2.3 AdapterCache v0 LRU
- 3.2 Latest Stable Selection
- 3.3 Router v0 Keyword Rules
- 5.2 Cold vs Warm Benchmark

After cache/router/runtime contract complete:

- 4.1 Runtime API Contract
- 4.2 C ABI Boundary
- 4.3 llama.cpp LoRA Attach Prototype
- 5.5 Regression Gate

After Phase 7 completes:

- 8.1 Local Real Artifact Inventory
- 8.2 Tiny Fixture Acquisition Plan
- 8.3 llama.cpp Toolchain Check

After 8.1, 8.2, and 8.3 complete:

- 8.4 Real LoRA Attach Smoke
- 8.5 ADPT Real Artifact Bridge

After 8.4 and 8.5 complete:

- 9.1 Runtime Binding Boundary
- 9.5 llama.cpp C API Shim Feasibility Probe

If the test agent reports `TEST_AGENT_FAIL` for 9.1 or 9.5:

- 9.5.1 Read-only Validator Repair

After 9.1 completes:

- 9.2 llama-cli Backend Adapter
- 9.4 Runtime Error Matrix

After 9.2 and 9.4 complete:

- 9.3 Real Model API Smoke

After 9.3 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 10.1 C API Runtime Shim Contract
- 10.2 Native Shim Build Target

After 10.1 and 10.2 complete:

- 10.3 In-Process Base Model Open Smoke

After 10.3 completes:

- 10.4 In-Process LoRA Attach Smoke

After 10.4 completes:

- 10.5 Flux C API Backend Adapter
- 10.6 C API Runtime Error Matrix

After 10.6 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 11.1 In-Process C API Generate Smoke

After 11.1 completes:

- 11.2 Flux C API Native Generate Backend
- 11.3 Native Generation Error Matrix

After 11.2 and 11.3 complete:

- 11.4 Native Generate Benchmark Guardrail

After 11.4 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 12.1 Router/Registry/Cache Native Generate E2E

After 12.1 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 13.1 Source Manifest and License Gate

After 13.1 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 13.2 Source-Gated Tiny Training Pack

After 13.2 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 14.1 Tiny LoRA Training Preflight

After 14.1 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 14.2 Tiny MLX LoRA Training Smoke

After 14.2 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 14.3 Tiny MLX LoRA Candidate Runtime Bridge

After 14.3 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight

After 14.4 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 14.5 Tiny MLX LoRA Direct Generate Smoke

After 14.5 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 14.6 Flux MLX Direct Generate Backend Adapter

After 14.6 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.1 Runtime Job Ledger And CLI Contract

After 15.1 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.2 `fluxctl` Read-Only Status/List CLI Skeleton

After 15.2 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.3 Local Runtime Queue State Machine

After 15.3 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.4 Runtime Resource Guardrail Integration

After 15.4 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.5 Runtime State Bootstrap Preflight Contract

After 15.5 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.6 Runtime Job Admission Dry-Run Contract

After 15.6 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.7 Runtime Job Ledger Append Plan Contract

After 15.7 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.8 Runtime Job Ledger Readback Projection Contract

After 15.8 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.9 Runtime Job Claim Plan Contract

After 15.9 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.10 Runtime Job Completion Plan Contract

After 15.10 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.11 Runtime Prompt Envelope Contract

After 15.11 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.12 Runtime Backend Invocation Plan Contract

After 15.12 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.13 Runtime Invocation Result Capture Contract

After 15.13 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.14 Runtime Artifact Manifest Contract

After 15.14 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.15 Runtime Job Audit Snapshot Contract

After 15.15 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.16 Runtime Active Working Set Plan Contract

After 15.16 completes and the read-only test agent reports `TEST_AGENT_PASS`:

- 15.17 Runtime Working Set Materialization Dry-Run Contract
