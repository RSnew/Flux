# 2T Disk-Resident AI Runtime Progress

This file tracks execution progress for `docs/2t-ai-runtime-task-breakdown.md`.

## Current Objective

Build a stable AI system with a small resident base model and a large
disk-resident adapter/expert pool. Runtime should mmap/load only the active
adapter working set, attach it to llama.cpp/Metal, generate, and evict/cache
predictably.

## Execution Policy

- One autonomous round should pick from the Ready Queue.
- Maximum parallel lanes per round: 4.
- Parallel work must be dependency-safe.
- Builder agents implement tasks; the manager does not directly change product
  code.
- Test agent runs after each builder round, is read-only, and must not modify
  files.
- Test agent must start with route-alignment review. If a builder round
  deviates from the current Ready Queue, expands into OS/app/GUI work, bypasses
  provenance/license gates, uses disallowed data, writes model artifacts to the
  system disk, or hides a direction error behind local fixes, the result is a
  hard `TEST_AGENT_FAIL` with `REWORK_REQUIRED`.
- Directional failures must be returned to the builder as a concrete rework
  task. The test agent must not repair, re-scope, or partially accept the round
  to make it pass.
- If the test agent fails, cannot verify, or changes the worktree, the round is
  treated as failed and the next builder task should be a concrete fix.
- Every completed item must include:
  - task id
  - artifact paths
  - validation command
  - validation result
  - next unblocked tasks

## Status

### Done

- Goal realigned from Flux app/OS as primary target to 2T disk-resident adapter
  runtime as primary target.
- Auto-continue cadence changed to 5 minutes.
- Telegram reporting remains enabled through the auto-continue script.
- Auto-continue now uses a builder/test split:
  - builder agent implements from the task tree;
  - read-only test agent validates after builder output;
  - Telegram summary includes both builder and test results.
- 0.1 Repo State Snapshot.
- 1.1 ADPT v1 Binary Spec.
- 1.2 Metadata JSON Schema.
- 1.3 ADPT Fixture Builder.
- 1.4 ADPT Header Parser.
- 1.5 ADPT CLI Inspect.
- 2.1 MMapAdapter Object.
- 2.2 MMap Error Handling.
- 2.3 AdapterCache v0 LRU.
- 2.4 Memory Accounting.
- 2.5 Tiered Cache Design Note.
- 3.1 AdapterRegistry Directory Layout.
- 3.2 Latest Stable Selection.
- 3.3 Router v0 Keyword Rules.
- 3.4 Router v1 Task Embedding Stub.
- 3.5 Routing Telemetry.
- 4.1 Runtime API Contract.
- 4.2 C ABI Boundary.
- 4.3 llama.cpp LoRA Attach Prototype.
- 4.4 Adapter Format Bridge.
- 0.3 Objective Guardrail.
- 5.1 Benchmark JSON v1.
- 5.2 Cold vs Warm Benchmark.
- 5.3 Cache Pressure Benchmark.
- 5.4 Router Benchmark.
- 5.5 Regression Gate.
- 0.2 Resource Budget Check.
- 4.5 Multi-Adapter Attach v0.
- 6.1 Dataset Layout.
- 6.2 Candidate Training Contract.
- 6.3 Convert Candidate To ADPT.
- 6.4 Golden Regression.
- 6.5 Promote Stable.
- 7.1 SSD Layout Optimization.
- 7.2 Prefetch Hints.
- 7.3 Adapter-Aware Scheduling.
- 7.4 KV Cache Integration.
- 7.5 Hot/Cold Expert Tiering.
- 8.1 Local Real Artifact Inventory.
- 8.2 Tiny Fixture Acquisition Plan.
- 8.3 llama.cpp Toolchain Check.
- 8.4 prerequisite fixture acquisition.
- 8.4 Real LoRA Attach Smoke.
- 8.5 ADPT Real Artifact Bridge.
- 9.1 Runtime Binding Boundary.
- 9.5 llama.cpp C API Shim Feasibility Probe.
- 9.5.1 Read-only Validator Repair.
- 9.2 llama-cli Backend Adapter.
- 9.4 Runtime Error Matrix.
- 9.3 Real Model API Smoke.
- 10.1 C API Runtime Shim Contract.
- 10.2 Native Shim Build Target.
- 10.3 In-Process Base Model Open Smoke.
- 10.4 In-Process LoRA Attach Smoke.
- 10.5 Flux C API Backend Adapter.
- 10.6 C API Runtime Error Matrix.
- 11.1 In-Process C API Generate Smoke.
- 11.2 Flux C API Native Generate Backend.
- 11.3 Native Generation Error Matrix.
- 11.4 Native Generate Benchmark Guardrail.
- 12.1 Router/Registry/Cache Native Generate E2E.
- 13.1 Source Manifest and License Gate.
- 13.2 Source-Gated Tiny Training Pack.
- 14.1 Tiny LoRA Training Preflight.
- 14.2 Tiny MLX LoRA Training Smoke.
- 14.3 Tiny MLX LoRA Candidate Runtime Bridge.
- 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight.
- 14.5 Tiny MLX LoRA Direct Generate Smoke.
- 14.6 Flux MLX Direct Generate Backend Adapter.
- 15.1 Runtime Job Ledger And CLI Contract.
- 15.2 `fluxctl` Read-Only Status/List CLI Skeleton.
- 15.3 Local Runtime Queue State Machine.
- 15.4 Runtime Resource Guardrail Integration.
- 15.5 Runtime State Bootstrap Preflight Contract.
- 15.6 Runtime Job Admission Dry-Run Contract.
- 15.7 Runtime Job Ledger Append Plan Contract.
- 15.8 Runtime Job Ledger Readback Projection Contract.
- 15.9 Runtime Job Claim Plan Contract.
- 15.10 Runtime Job Completion Plan Contract.
- 15.11 Runtime Prompt Envelope Contract.
- 15.12 Runtime Backend Invocation Plan Contract.
- 15.13 Runtime Invocation Result Capture Contract.
- 15.14 Runtime Artifact Manifest Contract.
- 15.15 Runtime Job Audit Snapshot Contract.
- 15.16 Runtime Active Working Set Plan Contract.

### In Progress

- None.

### Ready

- 15.17 Runtime Working Set Materialization Dry-Run Contract.

### Blocked

- None.

### Latest Test Agent Result

- Task id: 15.16 Runtime Active Working Set Plan Contract.
- Validation result: TEST_AGENT_PASS.
- Result: read-only test agent confirmed route alignment for the current Ready
  item, 15.16 Runtime Active Working Set Plan Contract, and verified the
  no-side-effect working-set metadata planning, helper/doc/fixture/validator,
  regression-gate registration, payload-free fixtures, no out-of-scope paths,
  fixed external runtime root, no runtime-root mutation, no mmap/load of
  weights, no backend invocation, and unchanged worktree snapshot.
- Next unblocked task: 15.17 Runtime Working Set Materialization Dry-Run
  Contract.

### 2026-07-11 Round - 15.17 Task Definition And Auto Queue Handoff

- Task id: 15.17 Runtime Working Set Materialization Dry-Run Contract
  definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `flux/tests/validate_runtime_working_set_materialization_dry_run_task.py`
  - `flux/tests/validate_runtime_active_working_set_plan_task.py`
  - `flux/tests/validate_regression_gate.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `/Users/rsnew/scripts/codex-auto-continue.sh`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest 15.16 `TEST_AGENT_PASS` status before editing. Phase 15 had no
  downstream Ready item after 15.16, so this round defined the next small
  mainline 2T disk-resident runtime task instead of restarting older 15.x
  work.
- Result: advanced Ready to `15.17 Runtime Working Set Materialization
  Dry-Run Contract`. The scope is a no-side-effect dry-run that turns the
  accepted 15.16 active working-set plan into ordered handle/cache/mmap
  decisions for a later executor. It must not open/mmap/read payloads, invoke
  a backend, generate, train, append the ledger, mutate the external runtime
  root, copy model payloads, download data/models, or build GUI/OS/app/daemon
  surfaces.
- Result: added a task-definition validator and registered it in the
  regression gate so stale prompts, route drift, and missing 15.17 queue
  linkage are caught before a builder round proceeds.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_working_set_materialization_dry_run_task.py flux/tests/validate_runtime_active_working_set_plan_task.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new 15.17 task-definition validator, updated
  15.16 handoff validator, and regression-gate self-check compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_working_set_materialization_dry_run_task.py`.
- Validation result: passed; Phase 15 exposes 15.17 after the 15.16
  `TEST_AGENT_PASS`, progress points Ready at 15.17, and the 15.17 validator
  is registered in the regression gate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_active_working_set_plan_task.py`.
- Validation result: passed; the 15.16 task-definition validator accepts the
  completed 15.16 state with 15.17 as the next Ready item.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.17
  task-definition validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && bash -n /Users/rsnew/scripts/codex-auto-continue.sh`.
- Validation result: passed; the repository gate and auto-continue script have
  valid shell syntax after the 15.17 handoff.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  passes with the 15.17 task-definition validator registered.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: 15.17 Runtime Working Set Materialization Dry-Run
  Contract.

### 2026-07-10 Round - 15.16 Test-Agent Pass Sync

- Task id: 15.16 Runtime Active Working Set Plan Contract test-agent pass sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `flux/tests/validate_runtime_active_working_set_plan_task.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.16, so there is no 15.1 or 15.16
  failure to repair and this round did not redo the stale 15.1 ledger/CLI
  contract requested in the prompt.
- Result: synchronized the top-level progress status from the stale 15.15
  read-only test-agent result to the 15.16 `TEST_AGENT_PASS` result, marked
  15.16 done, and recorded that Phase 15 has no currently defined Ready item
  after 15.16.
- Result: updated the 15.16 task-definition validator so the regression gate
  accepts both the historical 15.15-pass/15.16-ready handoff and the current
  15.16-pass/no-downstream-Ready status. This round did not start a daemon,
  build GUI/OS/app runtime surfaces, download data/models, run training, copy
  payloads, append the external ledger, mmap/load weights, invoke a backend,
  write the fixed external runtime root, read prompt/artifact bodies, or
  perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_active_working_set_plan_task.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the updated 15.16 task-definition validator and
  regression-gate self-check compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_active_working_set_plan_task.py`.
- Validation result: passed; the 15.16 task-definition validator accepts the
  synced 15.16 `TEST_AGENT_PASS` status and the no-downstream-Ready state.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_active_working_set_plan.py`.
- Validation result: passed; the completed 15.16 active-working-set contract
  remains valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.16 pass sync.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check remains valid.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/2t-ai-runtime-progress.md flux/tests/validate_runtime_active_working_set_plan_task.py`.
- Validation result: passed; no trailing whitespace was found in this round's
  changed files.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: None currently defined in Phase 15 after 15.16
  `TEST_AGENT_PASS`; define or select the next small mainline 2T disk-resident
  runtime task before more builder work.

### 2026-07-10 Round - 15.16 Runtime Active Working Set Plan Contract

- Task id: 15.16 Runtime Active Working Set Plan Contract.
- Artifact paths:
  - `docs/runtime-active-working-set-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_active_working_set_plan.py`
  - `flux/tests/fixtures/runtime_server/job_active_working_set_plan.fixture.json`
  - `flux/tests/validate_runtime_active_working_set_plan.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.15 and repository progress shows
  Ready at 15.16, so this round did not redo the stale 15.1 ledger/CLI
  contract requested in the prompt.
- Result: implemented the 15.16 active-working-set plan contract as a doc,
  helper, tiny fixture, and validator. The helper consumes one accepted 15.15
  audit plan plus caller-provided runtime indexes and validates a candidate
  working-set plan for external-only base-model and selected-adapter path refs,
  read-only mmap/cache policy, load order, unique cache keys, bounded mmap
  bytes, bounded resident-memory budget, and deterministic
  `working_set_plan_hash`.
- Result: registered the 15.16 validator in the regression gate and linked the
  active-working-set contract from the 15.1 runtime ledger/CLI contract. This
  round did not start a daemon, build GUI/OS/app runtime surfaces, download
  data/models, run training, copy payloads, append the external ledger,
  mmap/load weights, invoke a backend, read prompt/artifact bodies, or perform
  generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_active_working_set_plan.py flux/tests/validate_runtime_active_working_set_plan.py flux/tests/validate_runtime_active_working_set_plan_task.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new 15.16 helper, validator, task-definition
  validator, and gate self-check compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m json.tool flux/tests/fixtures/runtime_server/job_active_working_set_plan.fixture.json >/dev/null`.
- Validation result: passed; the tiny 15.16 fixture parses as valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_active_working_set_plan.py`.
- Validation result: passed; accepted and rejected 15.16 working-set plans are
  deterministic, 15.15-audit-bound, fixed-root, external-ref-only,
  bounded-mmap, bounded-resident-memory, raw-text-free, payload-free,
  side-effect-free, and regression-gate registered.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_audit_snapshot.py`.
- Validation result: passed; the completed 15.15 audit-snapshot contract
  remains valid after adding the active-working-set consumer.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_active_working_set_plan_task.py`.
- Validation result: passed; the 15.16 task-definition gate remains valid
  after implementing the contract.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.16.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.16
  active-working-set validator.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/runtime-active-working-set-plan.md docs/runtime-job-ledger-and-cli-contract.md docs/2t-ai-runtime-progress.md flux/runtime_active_working_set_plan.py flux/tests/fixtures/runtime_server/job_active_working_set_plan.fixture.json flux/tests/validate_runtime_active_working_set_plan.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.16
  files.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: run the read-only test agent for 15.16 Runtime Active
  Working Set Plan Contract. After `TEST_AGENT_PASS`, define or select the
  next small mainline 2T disk-resident runtime task; do not expand into
  OS/app/GUI work.

### 2026-07-10 Round - 15.15 Test-Agent Pass Sync And 15.16 Task Definition

- Task id: 15.15 Runtime Job Audit Snapshot Contract test-agent pass sync and
  15.16 Runtime Active Working Set Plan Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `flux/tests/validate_runtime_active_working_set_plan_task.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.15, so this round did not redo the
  stale 15.1 ledger/CLI contract requested in the prompt.
- Result: synchronized the top-level progress status from the stale 15.14
  read-only test-agent result to the 15.15 `TEST_AGENT_PASS` result, and
  advanced Ready to `15.16 Runtime Active Working Set Plan Contract`.
- Result: defined 15.16 as a no-side-effect runtime active working set plan
  contract for one admitted local runtime job. It keeps the mainline on the
  2T disk-resident parameter pool by planning external-only base model,
  adapter, expert, and small-model path refs plus bounded mmap/cache budgets;
  it does not start a daemon, build GUI/OS/app runtime surfaces, download
  data/models, run training, copy payloads, append the external ledger, mmap
  weights, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_active_working_set_plan_task.py flux/tests/validate_runtime_job_audit_snapshot_task.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new 15.16 task-definition validator and
  existing gate validators compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_active_working_set_plan_task.py`.
- Validation result: passed; Phase 15 exposes 15.16 after 15.15
  `TEST_AGENT_PASS`, progress is synced to the 15.15 pass, and the regression
  gate includes the 15.16 task-definition validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_audit_snapshot_task.py`.
- Validation result: passed; the completed 15.15 task definition remains
  valid after adding the 15.16 dependency gate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_audit_snapshot.py`.
- Validation result: passed; the completed 15.15 audit-snapshot contract
  remains valid after defining 15.16.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.16 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.16
  task-definition validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/2t-ai-runtime-task-breakdown.md docs/2t-ai-runtime-progress.md flux/tests/validate_runtime_active_working_set_plan_task.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.16
  task-definition files.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: 15.16 Runtime Active Working Set Plan Contract.

### 2026-07-10 Round - 15.15 Runtime Job Audit Snapshot Contract

- Task id: 15.15 Runtime Job Audit Snapshot Contract.
- Artifact paths:
  - `docs/runtime-job-audit-snapshot.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_audit_snapshot.py`
  - `flux/tests/fixtures/runtime_server/job_audit_snapshot.fixture.json`
  - `flux/tests/validate_runtime_job_audit_snapshot.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.14 and the repository Ready item
  is 15.15, so this round did not redo the stale 15.1 ledger/CLI contract
  requested in the prompt.
- Result: implemented the 15.15 audit-snapshot contract as a doc, helper, tiny
  fixture, and validator. The helper validates only caller-provided metadata
  records for one terminal local runtime job and binds the 15.1 ledger
  snapshot, 15.8 final readback projection, 15.10 completion plan, 15.11
  prompt envelope, 15.12 backend invocation plan, 15.13 result capture, and
  15.14 artifact manifest without reading raw prompts, generated response
  text, artifact bytes, model weights, adapter payloads, or external runtime
  state payloads.
- Result: registered the 15.15 validator in the regression gate and linked the
  audit-snapshot contract from the 15.1 runtime ledger/CLI contract. This
  round did not start a daemon, build GUI/OS/app runtime surfaces, download
  data/models, run training, copy payloads, append the external ledger, or
  perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_audit_snapshot.py flux/tests/validate_runtime_job_audit_snapshot.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new 15.15 helper, validator, and gate
  self-check compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m json.tool flux/tests/fixtures/runtime_server/job_audit_snapshot.fixture.json >/dev/null`.
- Validation result: passed; the tiny 15.15 fixture parses as valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_audit_snapshot.py`.
- Validation result: passed; accepted and rejected 15.15 audit snapshots are
  deterministic, chain-bound from 15.1 through 15.14, fixed-root,
  payload-free, raw-text-free, side-effect-free, and regression-gate
  registered.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_artifact_manifest.py`.
- Validation result: passed; the completed 15.14 artifact-manifest contract
  remains valid after adding the audit-snapshot consumer.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture.py`.
- Validation result: passed; the completed 15.13 result-capture contract
  remains valid after adding the audit-snapshot consumer.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_completion_plan.py`.
- Validation result: passed; the completed 15.10 completion-plan contract
  remains valid after adding the audit-snapshot consumer.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.15.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.15
  audit-snapshot validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_audit_snapshot_task.py`.
- Validation result: passed; the 15.15 task-definition gate remains valid
  after implementing the contract.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/runtime-job-audit-snapshot.md docs/runtime-job-ledger-and-cli-contract.md docs/2t-ai-runtime-progress.md flux/runtime_job_audit_snapshot.py flux/tests/fixtures/runtime_server/job_audit_snapshot.fixture.json flux/tests/validate_runtime_job_audit_snapshot.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.15
  files.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: run the read-only test agent for 15.15 Runtime Job
  Audit Snapshot Contract. After `TEST_AGENT_PASS`, define or select the next
  small mainline 2T disk-resident runtime task; do not expand into OS/app/GUI
  work.

### 2026-07-10 Round - 15.14 Test-Agent Pass Sync And 15.15 Task Definition

- Task id: 15.14 Runtime Artifact Manifest Contract test-agent pass sync and
  15.15 Runtime Job Audit Snapshot Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `flux/tests/validate_runtime_job_audit_snapshot_task.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.14, so there is no 15.1 or 15.14
  failure to repair; this round did not redo the stale 15.1 ledger/CLI
  contract requested in the prompt.
- Result: synchronized the top-level progress status from the stale 15.13
  read-only test-agent result to the 15.14 `TEST_AGENT_PASS` result, and
  advanced Ready to `15.15 Runtime Job Audit Snapshot Contract`.
- Result: defined 15.15 as a no-side-effect read-only audit snapshot contract
  for one terminal local runtime job. It binds the 15.1 ledger/readback,
  completion, prompt-envelope, invocation-plan, result-capture, and
  artifact-manifest metadata chain without reading prompt text, generated
  response text, model weights, adapter payloads, artifact bytes, or external
  runtime state payloads.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_job_audit_snapshot_task.py flux/tests/validate_runtime_artifact_manifest_task.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new 15.15 task-definition validator and
  related gate validators compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_audit_snapshot_task.py`.
- Validation result: passed; Phase 15 exposes 15.15 after 15.14
  `TEST_AGENT_PASS`, progress is synced to the 15.14 pass, and the regression
  gate includes the 15.15 task-definition validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_artifact_manifest_task.py`.
- Validation result: passed; the completed 15.14 task definition remains
  valid after adding the 15.15 dependency gate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_artifact_manifest.py`.
- Validation result: passed; the completed 15.14 artifact-manifest contract
  remains valid after defining 15.15.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.15 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.15
  task-definition validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-task-breakdown.md docs/2t-ai-runtime-progress.md flux/tests/validate_runtime_job_audit_snapshot_task.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.15
  task-definition files.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: 15.15 Runtime Job Audit Snapshot Contract.

### 2026-07-10 Round - 15.14 Runtime Artifact Manifest Contract

- Task id: 15.14 Runtime Artifact Manifest Contract.
- Artifact paths:
  - `docs/runtime-artifact-manifest.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_artifact_manifest.py`
  - `flux/tests/fixtures/runtime_server/job_artifact_manifest.fixture.json`
  - `flux/tests/validate_runtime_artifact_manifest.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.13, and repository progress shows
  15.1 through 15.13 already done with Ready at 15.14, so this round did not
  redo the stale 15.1 ledger/CLI contract requested in the prompt.
- Result: implemented the 15.14 artifact manifest contract as doc, helper,
  tiny fixture, and validator. The helper consumes one successful 15.13 result
  capture and caller-provided manifest metadata, validates exact
  `result_capture_hash`, `invocation_plan_hash`, backend, terminal status,
  fixed-root `artifact_paths`, and non-null artifact item coverage, then emits
  deterministic `would_accept_manifest`, `artifact_manifest_hash`, accepted
  metadata, and structured `blocked_reasons`.
- Result: kept the task bounded to metadata validation only. It does not write
  artifact files, create directories, append the ledger, invoke a backend,
  mutate the external runtime root, train, download, copy model payloads, or
  perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_artifact_manifest.py flux/tests/validate_runtime_artifact_manifest.py flux/tests/validate_runtime_artifact_manifest_task.py`.
- Validation result: passed; the 15.14 helper and validators compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_artifact_manifest.fixture.json >/tmp/job_artifact_manifest.pretty`.
- Validation result: passed; the tiny 15.14 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_artifact_manifest.py`.
- Validation result: passed; accepted and rejected 15.14 manifests are
  deterministic, 15.13-bound, fixed-root, exact-artifact-path-covered,
  bounded, payload-free, no-side-effect, and regression-gate registered.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_artifact_manifest_task.py`.
- Validation result: passed; the 15.14 task-definition validator remains
  valid after implementing the contract.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture.py`.
- Validation result: passed; the completed 15.13 result-capture contract
  remains compatible with the 15.14 manifest consumer.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.14.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.14
  artifact-manifest validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-artifact-manifest.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_artifact_manifest.py flux/tests/validate_runtime_artifact_manifest.py flux/tests/fixtures/runtime_server/job_artifact_manifest.fixture.json scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.14
  artifact manifest files.
- Validation command:
  `git diff --check`.
- Validation result: passed; active diff has no whitespace errors.
- Next unblocked task: run the read-only test agent for 15.14 Runtime Artifact
  Manifest Contract. After `TEST_AGENT_PASS`, define the next small Phase 15
  local runtime control-plane task without expanding into OS/app/GUI/daemon/
  supervisor work.

### 2026-07-10 Round - 15.13 Test-Agent Pass Sync And 15.14 Task Definition

- Task id: 15.13 Runtime Invocation Result Capture Contract test-agent pass
  sync and 15.14 Runtime Artifact Manifest Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `flux/tests/validate_runtime_artifact_manifest_task.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.13, while this prompt's 15.1 Ready
  Queue note is stale relative to repository progress, so this round did not
  redo 15.1 through 15.13 implementation work.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.12 entry to the 15.13 `TEST_AGENT_PASS` result recorded by the
  read-only test agent, and advanced Ready to the next small Phase 15 local
  runtime control-plane task.
- Result: defined 15.14 Runtime Artifact Manifest Contract as a
  no-side-effect artifact metadata contract. The next task must bind external
  artifact refs accepted by 15.13 to `job_id`, `result_capture_hash`,
  `invocation_plan_hash`, backend, terminal status, bounded per-artifact
  metadata, checksums, and the fixed external runtime root without inlining raw
  prompt text, generated response text, model weights, adapter payloads, or
  copied external runtime state.
- Result: kept scope limited to docs/task definition and a task-definition
  validator for the 2T disk-resident adapter runtime control plane. This round
  did not invoke a backend, append ledgers, create artifact files or
  directories, mutate the external runtime root, start a daemon, build GUI/OS
  shell/app runtime surfaces, run training, download data or models, copy
  model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_artifact_manifest_task.py`.
- Validation result: passed; the 15.14 task-definition validator compiles.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_artifact_manifest_task.py`.
- Validation result: passed; Phase 15 exposes 15.14 after 15.13
  `TEST_AGENT_PASS`, progress records the pass sync, and the regression gate
  registers the task-definition validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture.py`.
- Validation result: passed; the completed 15.13 invocation-result capture
  contract remains valid after defining 15.14.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture_task.py`.
- Validation result: passed; the 15.13 task-definition validator remains
  valid after adding the 15.14 dependency gate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.14
  task-definition validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `rg -n "15\\.14 Runtime Artifact Manifest Contract|After 15\\.13 completes|Task id: 15\\.13 Runtime Invocation Result Capture Contract|TEST_AGENT_PASS" docs/2t-ai-runtime-task-breakdown.md docs/2t-ai-runtime-progress.md`.
- Validation result: passed; task tree and progress expose the 15.14 Ready
  item and record the 15.13 test-agent pass.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-task-breakdown.md docs/2t-ai-runtime-progress.md flux/tests/validate_runtime_artifact_manifest_task.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; `rg` returned no matches for trailing
  whitespace.
- Validation command: `git diff --check`.
- Validation result: passed; tracked-diff whitespace checks are clean.
- Next unblocked task: 15.14 Runtime Artifact Manifest Contract.

### 2026-07-10 Round - 15.13 Runtime Invocation Result Capture Contract

- Task id: 15.13 Runtime Invocation Result Capture Contract.
- Artifact paths:
  - `docs/runtime-invocation-result-capture.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_invocation_result_capture.py`
  - `flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json`
  - `flux/tests/validate_runtime_invocation_result_capture.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.13 task definition, and repository
  progress shows 15.1 through 15.12 already done with Ready at 15.13, so this
  round did not redo stale 15.1 ledger/CLI work.
- Result: added a no-side-effect invocation result capture helper, contract
  doc, tiny fixture, and validator. The helper consumes a successful 15.12
  backend invocation plan plus caller-provided backend result metadata, then
  emits deterministic `would_capture`, `result_capture_token`,
  `result_capture_hash`, and 15.10-compatible completion input metadata.
- Result: enforced exact binding to `job_id`, `invocation_token`,
  `invocation_plan_hash`, and `backend`; accepted only terminal `succeeded`,
  `failed`, or `cancelled` statuses; bounded timings and resource snapshots;
  required fixed-root external artifact refs under `artifacts/<job_id>/`
  with failed/cancelled captures preserving log and metrics refs; and rejected
  raw prompt/generated text fields plus repo-local model or adapter payload
  refs.
- Result: registered the validator in the regression gate. This round did not
  invoke a backend, append the ledger, create artifact directories, mutate the
  external runtime state root, start a daemon, build GUI/OS shell/app runtime
  surfaces, run training, download data or models, copy model payloads, or
  perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_invocation_result_capture.py flux/tests/validate_runtime_invocation_result_capture.py`.
- Validation result: passed; the 15.13 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json >/tmp/job_invocation_result_capture.pretty`.
- Validation result: passed; the tiny 15.13 fixture parses as valid JSON.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture.py`.
- Validation result: passed; accepted and rejected 15.13 captures are
  deterministic, fixed-root, 15.12-bound, terminal-status-compatible,
  payload-free, raw-text-free, and no-side-effect.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_backend_invocation_plan.py`.
- Validation result: passed; the completed 15.12 backend-invocation plan
  remains valid after adding 15.13 result capture.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_completion_plan.py`.
- Validation result: passed; the completed 15.10 completion-plan contract
  remains compatible with the 15.13 completion input metadata.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture_task.py`.
- Validation result: passed; the 15.13 task-definition validator still passes
  after the implementation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.13
  result-capture validator.
- Validation command: `git diff --check`.
- Validation result: passed; tracked-diff whitespace checks are clean.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture.py`.
- Validation result: passed after the progress update; 15.13 capture
  validation still succeeds.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture_task.py`.
- Validation result: passed after the progress update; the 15.13 task
  definition validator remains compatible with the updated Ready state.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed after the progress update; regression gate self
  check still includes the 15.13 validators.
- Validation command: `git diff --check`.
- Validation result: passed after the progress update; tracked-diff whitespace
  checks remain clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-invocation-result-capture.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_invocation_result_capture.py flux/tests/validate_runtime_invocation_result_capture.py flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-progress.md docs/runtime-invocation-result-capture.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_invocation_result_capture.py flux/tests/validate_runtime_invocation_result_capture.py flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed after the progress update; `rg` returned no
  matches for trailing whitespace.
- Validation command:
  `rg -n "write_text|write_bytes|mkdir|rmdir|unlink|rename|replace\(|shutil|open\([^)]*,\s*['\"]w|curl|wget|hf_hub_download|snapshot_download|from_pretrained|mlx_lm|llama-cli|generate\(" flux/runtime_invocation_result_capture.py`.
- Validation result: passed; `rg` returned no matches for helper-side writes,
  deletes, downloads, model loading, backend invocation, or generation calls.
- Next unblocked task: run the read-only test agent for 15.13 Runtime
  Invocation Result Capture Contract. After `TEST_AGENT_PASS`, define the next
  small 2T disk-resident runtime task without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.12 Test-Agent Pass Sync And 15.13 Task Definition

- Task id: 15.12 Runtime Backend Invocation Plan Contract test-agent pass sync
  and 15.13 task definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `flux/tests/validate_runtime_invocation_result_capture_task.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.12, so this round did not redo
  stale 15.1 work and instead advanced the current repository Ready Queue.
- Result: synchronized the top-level progress status from 15.12 read-only
  test-agent pending to `TEST_AGENT_PASS` and set Ready to
  `15.13 Runtime Invocation Result Capture Contract`.
- Result: defined 15.13 as a no-side-effect invocation result capture
  contract. The task is scoped to normalizing caller-provided future backend
  result metadata after a successful 15.12 invocation plan; it is not a
  backend runner and must not invoke a backend, append the ledger, create
  artifact directories, mutate the external runtime root, start a daemon,
  build GUI/OS shell/app runtime surfaces, run training, download data/models,
  copy model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_invocation_result_capture_task.py`.
- Validation result: passed; the 15.13 task-definition validator compiles.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_invocation_result_capture_task.py`.
- Validation result: passed; Phase 15 exposes 15.13 after 15.12
  `TEST_AGENT_PASS`, progress records the pass sync, and the regression gate
  registers the validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_backend_invocation_plan.py`.
- Validation result: passed; the completed 15.12 backend-invocation plan
  remains valid after defining 15.13.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.13
  task-definition validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; tracked-diff whitespace checks are clean.
- Next unblocked task: 15.13 Runtime Invocation Result Capture Contract.

### 2026-07-10 Round - 15.12 Runtime Backend Invocation Plan Contract

- Task id: 15.12 Runtime Backend Invocation Plan Contract.
- Artifact paths:
  - `docs/runtime-backend-invocation-plan.md`
  - `flux/runtime_backend_invocation_plan.py`
  - `flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json`
  - `flux/tests/validate_runtime_backend_invocation_plan.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_FAIL`, so this round fixed the concrete
  route-alignment blocker by doing the current repository Ready item, 15.12,
  instead of continuing stale 15.1 hardening.
- Result: added a no-side-effect backend invocation plan helper, contract doc,
  tiny fixture, and validator. The planner consumes a running 15.1 job
  snapshot, the exact successful 15.9 claim plan that produced that snapshot,
  a successful 15.11 prompt envelope plan for the same job, bounded generation
  settings, and external-only artifact refs. It emits deterministic
  `would_invoke`, `invocation_token`, and `invocation_plan_hash`.
- Result: distinguished supported local backends `llama.cpp-c-api` and
  `flux-mlx-direct`, required mmap/cache intent for disk-resident parameters,
  rejected repo-local model payload refs, and kept all planned artifact paths
  under `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`.
- Result: registered the 15.12 validator in the regression gate and linked the
  15.12 contract from the 15.1 runtime ledger/CLI contract. This round did not
  invoke a backend, append the ledger, create artifact directories, mutate the
  external runtime state root, start a daemon, build GUI/OS shell/app runtime
  surfaces, run training, download data or models, copy model payloads, or
  perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_backend_invocation_plan.py flux/tests/validate_runtime_backend_invocation_plan.py`.
- Validation result: passed; the 15.12 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json >/tmp/job_backend_invocation_plan.pretty`.
- Validation result: passed; the tiny 15.12 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_backend_invocation_plan.py`.
- Validation result: passed; accepted/rejected 15.12 invocation plans are
  deterministic, fixed-root, prompt/claim-bound, mmap/cache-bound,
  payload-free, and no-side-effect.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_prompt_envelope.py`.
- Validation result: passed; the completed 15.11 prompt-envelope contract
  remains valid after the 15.12 invocation-plan addition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_claim_plan.py`.
- Validation result: passed; the completed 15.9 claim-plan contract remains
  valid after the 15.12 invocation-plan addition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.12.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.12
  validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; tracked-diff whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-backend-invocation-plan.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_backend_invocation_plan.py flux/tests/validate_runtime_backend_invocation_plan.py flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Next unblocked task: run the read-only test agent for 15.12 Runtime Backend
  Invocation Plan Contract. After `TEST_AGENT_PASS`, define the next small
  Phase 15 local runtime control-plane task without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.1 External Ref URI Canonicalization Hardening

- Task id: 15.1 Runtime Job Ledger And CLI Contract external-ref URI
  canonicalization hardening.
- Artifact paths:
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `docs/runtime-job-ledger.schema.json`
  - `flux/tests/fixtures/runtime_server/job_ledger_invalid_external_ref.fixture.jsonl`
  - `flux/tests/validate_runtime_job_ledger_contract.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.12 and the repository progress
  Ready item is 15.12, but this prompt explicitly requested the 15.1 runtime
  job ledger and CLI contract, so this round stayed limited to a small 15.1
  contract hardening instead of redoing old runtime backend, training,
  download, generation, GUI, OS shell, app runtime, daemon, or supervisor work.
- Result: tightened the 15.1 external runtime reference contract so every
  non-null external ref must keep `uri` canonical with `relative_path`:
  `uri == "runtime-state://" + relative_path`. This prevents a ledger snapshot
  from carrying matching fixed-root metadata while pointing its URI at a
  different external object.
- Result: documented the canonical URI rule, added schema description text for
  the cross-field equality enforced by the validator, and added the tiny
  negative JSONL fixture
  `job_ledger_invalid_external_ref.fixture.jsonl`. The repository still stores
  only docs/schema/fixtures/validator and no model or large adapter payload.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 validator accepts the canonical ledger
  fixture, rejects the mismatched external-ref fixture, confirms required
  `fluxctl` commands, fixed external root, no model payloads, and regression
  gate registration.
- Validation command:
  `python3 -m json.tool docs/runtime-job-ledger.schema.json >/tmp/runtime-job-ledger.schema.pretty`.
- Validation result: passed; the 15.1 job ledger schema parses as valid JSON.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json >/tmp/fluxctl_cli_contract.pretty`.
- Validation result: passed; the 15.1 CLI contract fixture still parses as
  valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_fluxctl_cli_skeleton.py`.
- Validation result: passed; the later read-only `fluxctl` skeleton remains
  compatible with the hardened 15.1 contract.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check still includes the
  15.1 validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no tracked-diff whitespace errors were reported.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-ledger-and-cli-contract.md docs/runtime-job-ledger.schema.json flux/tests/validate_runtime_job_ledger_contract.py flux/tests/fixtures/runtime_server/job_ledger_invalid_external_ref.fixture.jsonl docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Next unblocked task: run the read-only test agent for 15.1 Runtime Job
  Ledger And CLI Contract external-ref URI canonicalization hardening. After
  `TEST_AGENT_PASS`, continue with the repository Ready item, 15.12 Runtime
  Backend Invocation Plan Contract, unless a newer prompt overrides the queue.

### 2026-07-10 Round - 15.12 Task Definition Rework

- Task id: define next small Phase 15 local runtime control-plane task.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_FAIL`, so this round repaired that specific
  blocker instead of redoing 15.1 or continuing stale Ready Queue work.
- Result: defined `15.12 Runtime Backend Invocation Plan Contract` as the next
  small Phase 15 local runtime control-plane task. It is a no-side-effect
  planning contract that binds a running job, claim token, 15.11 prompt
  envelope, router decision, adapter ids, backend, base model ref, cache
  policy, bounded generation settings, and external-only artifact refs before
  any future local backend invocation.
- Result: kept scope limited to task-tree/progress docs. This round did not
  append ledgers, create artifact directories, mutate the external runtime
  state root, start a daemon, build GUI/OS shell/app runtime surfaces, run
  training, download data or models, copy model payloads, or perform
  generation.
- Validation command:
  `rg -n "15\\.12 Runtime Backend Invocation Plan Contract|After 15\\.11 completes" docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the Phase 15 task tree exposes 15.12 and gates it
  on 15.11 `TEST_AGENT_PASS`.
- Validation command:
  `rg -n "15\\.12 Runtime Backend Invocation Plan Contract|Task id: define next small Phase 15 local runtime control-plane task|TEST_AGENT_FAIL" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; progress now points Ready at 15.12 and records
  the latest test-agent failure that this rework addressed.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_prompt_envelope.py`.
- Validation result: passed; the completed 15.11 prompt-envelope contract
  remains valid after the 15.12 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.12 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check remains valid after
  the task definition update.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-progress.md docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Next unblocked task: 15.12 Runtime Backend Invocation Plan Contract.

### 2026-07-10 Round - 15.1 Ledger Sequence Test-Agent Pass Sync

- Task id: 15.1 Runtime Job Ledger And CLI Contract ledger-sequence
  test-agent pass sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for the 15.1 ledger-sequence hardening,
  so there is no 15.1 failure to repair.
- Result: synchronized the progress top-level Ready and Latest Test Agent
  Result sections with the read-only test-agent pass for 15.1
  ledger-sequence hardening. This round did not redo 15.1 implementation
  work, did not mutate the external runtime state root, did not start a
  daemon, did not build GUI/OS/app runtime surfaces, did not run training, did
  not download data or models, did not copy model payloads, and did not
  perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; 15.1 contract doc, schema, tiny ledger fixture,
  CLI fixture, model-payload boundary, worktree scope, and regression-gate
  registration remain valid after the progress sync.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check still includes the
  15.1 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m json.tool docs/runtime-job-ledger.schema.json >/tmp/runtime-job-ledger.schema.15-1-pass-sync.pretty`.
- Validation result: passed; the 15.1 job ledger schema parses as valid JSON.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing
  whitespace.
- Validation command: `git diff --check`.
- Validation result: passed; tracked-file whitespace checks are clean.
- Next unblocked task: define the next small Phase 15 local runtime
  control-plane task without expanding into OS/app/GUI/daemon/supervisor work.

### 2026-07-10 Round - 15.1 Ledger Sequence Contract Hardening

- Task id: 15.1 Runtime Job Ledger And CLI Contract ledger-sequence hardening.
- Artifact paths:
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/tests/validate_runtime_job_ledger_contract.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.11, while this prompt's 15.1 Ready
  Queue note is stale relative to repository progress, so this round did not
  redo 15.1 through 15.11 implementation work.
- Result: tightened the 15.1 append-only ledger contract so `ledger_seq` must
  strictly increase in ledger file order across the entire JSONL stream, not
  only within one job history. The 15.1 validator now rejects a fixture whose
  global ledger sequence is duplicated or out of order.
- Result: kept the work limited to docs/validator/progress for the
  single-user local 2T runtime control plane. This round did not mutate the
  external runtime state root, append ledgers, create artifact directories,
  start a daemon, build GUI/OS shell/app runtime surfaces, run training,
  download data or models, copy model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; 15.1 contract doc, schema, tiny ledger fixture,
  CLI fixture, model-payload boundary, worktree scope, and regression-gate
  registration remain valid with the stricter global sequence check.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m json.tool docs/runtime-job-ledger.schema.json >/tmp/runtime-job-ledger.schema.15-1-hardening.pretty`.
- Validation result: passed; the 15.1 schema parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check still includes the
  15.1 validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-ledger-and-cli-contract.md flux/tests/validate_runtime_job_ledger_contract.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing
  whitespace.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the hardened validator compiles.
- Validation command: `git diff --check`.
- Validation result: passed; tracked-file whitespace checks are clean.
- Next unblocked task: run the read-only test agent for 15.1 Runtime Job
  Ledger And CLI Contract ledger-sequence hardening. After `TEST_AGENT_PASS`,
  define the next small Phase 15 local runtime control-plane task without
  expanding into OS/app/GUI/daemon/supervisor work.

### 2026-07-10 Round - 15.11 Runtime Prompt Envelope Contract

- Task id: 15.11 Runtime Prompt Envelope Contract.
- Artifact paths:
  - `docs/runtime-prompt-envelope-contract.md`
  - `flux/runtime_prompt_envelope.py`
  - `flux/tests/fixtures/runtime_server/job_prompt_envelope.fixture.json`
  - `flux/tests/validate_runtime_prompt_envelope.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.10, while this prompt's 15.1 Ready
  Queue note is stale relative to repository progress, so this round did not
  redo 15.1 through 15.10 implementation work.
- Result: added a no-side-effect prompt envelope helper, contract doc, tiny
  fixture, and validator. The planner consumes a queued or running 15.1 job
  snapshot plus inline tiny fixture prompt text/bytes or an external
  runtime-state prompt reference, binds it to `prompt_hash`,
  `requested_domains`, `router_decision_id`, `job_id`, bounded prompt size,
  and the fixed runtime root, then emits deterministic `would_materialize` and
  `prompt_envelope_hash`.
- Result: kept ledger snapshots hash-only and kept plan output source-free:
  accepted plans do not echo raw inline prompt text or inline prompt bytes.
  This round did not append ledgers, write prompt files, create artifact
  directories, mutate the external runtime root, start a daemon, build GUI/OS
  shell/app runtime surfaces, run training, download data or models, copy
  model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_prompt_envelope.py`.
- Validation result: passed; accepted/rejected prompt envelope cases are
  deterministic, fixed-root, bounded, payload-free, and no-side-effect.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m json.tool flux/tests/fixtures/runtime_server/job_prompt_envelope.fixture.json`.
- Validation result: passed; the 15.11 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.11.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_completion_plan.py`.
- Validation result: passed; the completed 15.10 completion-plan contract
  remains valid after the 15.11 prompt-envelope addition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.11
  validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-prompt-envelope-contract.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_prompt_envelope.py flux/tests/validate_runtime_prompt_envelope.py flux/tests/fixtures/runtime_server/job_prompt_envelope.fixture.json scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; `rg` returned no matches for trailing
  whitespace.
- Next unblocked task: run the read-only test agent for 15.11 Runtime Prompt
  Envelope Contract. After `TEST_AGENT_PASS`, define the next small Phase 15
  local runtime control-plane task without expanding into OS/app/GUI/daemon/
  supervisor work.

### 2026-07-10 Round - 15.10 Test-Agent Pass Sync And 15.11 Task Definition

- Task id: 15.10 Runtime Job Completion Plan Contract test-agent pass sync and
  15.11 Runtime Prompt Envelope Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.10, while this prompt's 15.1 Ready
  Queue note is stale relative to the repository progress, so this round did
  not redo 15.1 through 15.10 implementation work.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.9 entry to the 15.10 `TEST_AGENT_PASS` result recorded by the
  read-only test agent, and advanced Ready to the next small Phase 15 local
  runtime control-plane task.
- Result: defined 15.11 Runtime Prompt Envelope Contract as a no-side-effect
  prompt materialization contract. The ledger keeps only `prompt_hash`; the
  next task must bind raw prompt bytes/text or an external prompt ref to that
  hash, job id, requested domains, router decision id, bounded prompt size, and
  the fixed external runtime root before any future backend invocation.
- Result: kept scope limited to docs/task definition for the 2T disk-resident
  adapter runtime control plane. This round did not append ledgers, write
  prompt files, create artifact directories, mutate the external runtime root,
  start a daemon, build GUI/OS shell/app runtime surfaces, run training,
  download data or models, copy model payloads, or perform generation.
- Validation command:
  `rg -n "15\\.11 Runtime Prompt Envelope Contract|After 15\\.10 completes" docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the Phase 15 task tree now exposes 15.11 and
  gates it on 15.10 `TEST_AGENT_PASS`.
- Validation command:
  `rg -n "15\\.11 Runtime Prompt Envelope Contract|Task id: 15\\.10 Runtime Job Completion Plan Contract|TEST_AGENT_PASS" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; progress now points Ready at 15.11 and records
  the 15.10 test-agent pass.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_completion_plan.py`.
- Validation result: passed; the completed 15.10 completion-plan contract
  remains valid after the 15.11 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.11 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check remains valid after
  the task definition update.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-progress.md docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Next unblocked task: 15.11 Runtime Prompt Envelope Contract.

### 2026-07-10 Round - 15.10 Runtime Job Completion Plan Contract

- Task id: 15.10 Runtime Job Completion Plan Contract.
- Artifact paths:
  - `docs/runtime-job-completion-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_completion_plan.py`
  - `flux/tests/fixtures/runtime_server/job_completion_plan.fixture.json`
  - `flux/tests/validate_runtime_job_completion_plan.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.9 and the repository Ready item is
  15.10, so this round did not redo 15.1 through 15.9 despite the stale 15.1
  Ready Queue note in the prompt.
- Result: added a no-side-effect runtime job completion-plan helper. It
  consumes a valid 15.8 readback projection plus caller-provided append-only
  ledger metadata, requires an explicit running `job_id`, enforces terminal
  `running` -> `succeeded`, `running` -> `failed`, or `running` ->
  `cancelled` transitions, and emits deterministic `completion_token`,
  `snapshot_hash`, and `snapshot_to_append`.
- Result: added a tiny 15.10 fixture and validator covering accepted
  succeeded, failed, and cancelled completions plus rejected non-running job,
  missing failed-job error, succeeded job with error, invalid terminal status,
  artifact fixed-root mismatch, repo artifact payload ref, unbounded timing,
  out-of-bounds resource, stale ledger metadata, stale readback projection,
  invalid readback projection marker, and ledger root mismatch.
- Result: linked 15.10 from the 15.1 runtime ledger/CLI contract and
  registered the 15.10 validator in the regression gate. This round did not
  append the ledger, create artifact directories, mutate the external runtime
  root, start a daemon, build GUI/OS shell/app runtime surfaces, run training,
  download data or models, copy model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_completion_plan.py flux/tests/validate_runtime_job_completion_plan.py`.
- Validation result: passed; the 15.10 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_completion_plan.fixture.json`.
- Validation result: passed; the 15.10 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_completion_plan.py`.
- Validation result: passed; completion plans are deterministic, accepted
  plans produce terminal snapshots and hashes, rejected plans return structured
  blocked reasons, inputs and fixtures are not mutated, side effects remain
  zero, runtime-server fixtures stay tiny and payload-free, and the regression
  gate includes the 15.10 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.10.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_readback_projection.py`.
- Validation result: passed; the 15.8 readback projection remains valid after
  adding the completion planner.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_claim_plan.py`.
- Validation result: passed; the 15.9 claim-plan contract remains valid after
  adding the completion planner.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.10
  validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `bash -lc '! rg -n "[[:blank:]]$" docs/runtime-job-completion-plan.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_job_completion_plan.py flux/tests/fixtures/runtime_server/job_completion_plan.fixture.json flux/tests/validate_runtime_job_completion_plan.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py'`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Validation command:
  `find flux/tests/fixtures/runtime_server -type f -size +256k -print`.
- Validation result: passed; no runtime-server fixture exceeds the tiny
  fixture size guard.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no `__pycache__` directories were found.
- Validation scope note: intentionally did not run the full historical
  regression gate to avoid repeating old 8.4/9.3/10.x/11.x/12.1/13.x/14.x
  runtime and training work in this completion-plan round.
- Next unblocked task: run the read-only test agent for 15.10 Runtime Job
  Completion Plan Contract. After `TEST_AGENT_PASS`, define the next small
  mainline 2T disk-resident runtime task without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.9 Test-Agent Pass Sync And 15.10 Task Definition

- Task id: 15.9 Runtime Job Claim Plan Contract test-agent pass sync and
  15.10 Runtime Job Completion Plan Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.9, while this prompt's 15.1 Ready
  Queue note is stale relative to the repository progress, so this round did
  not redo 15.1 through 15.9 implementation work.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.9 `TEST_AGENT_FAIL` entry to the 15.9 `TEST_AGENT_PASS` result
  recorded by the read-only test agent, and advanced Ready to the next small
  Phase 15 local runtime control-plane task.
- Result: defined 15.10 Runtime Job Completion Plan Contract as a
  no-side-effect terminal-snapshot planning task for `running` jobs, bounded to
  docs/helper/fixture/validator work. It remains within the single-user local
  runtime control plane and does not append ledgers, mutate external runtime
  state, create artifact directories, start a daemon, build GUI/OS/app runtime
  surfaces, run training, download data/models, copy model payloads, or perform
  generation.
- Validation command:
  `rg -n "15\\.10 Runtime Job Completion Plan Contract|Task id: 15\\.9 Runtime Job Claim Plan Contract|TEST_AGENT_PASS" docs/2t-ai-runtime-progress.md docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; progress now points Ready at 15.10, records the
  15.9 `TEST_AGENT_PASS`, and the task tree gates 15.10 on 15.9
  `TEST_AGENT_PASS`.
- Validation command: `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check remains valid after
  the task definition update.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/2t-ai-runtime-progress.md docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Next unblocked task: 15.10 Runtime Job Completion Plan Contract.

### 2026-07-10 Round - 15.9 Stale Readback Projection Rework

- Task id: 15.9 Runtime Job Claim Plan Contract rework for test-agent
  `TEST_AGENT_FAIL`.
- Artifact paths:
  - `docs/runtime-job-claim-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `flux/runtime_job_claim_plan.py`
  - `flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json`
  - `flux/tests/validate_runtime_job_claim_plan.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_FAIL` for 15.9, so this round repaired that
  specific claim-plan blocker instead of advancing the Ready Queue or redoing
  15.1 through 15.8.
- Result: changed `plan_runtime_job_claim()` to require exact synchronization
  between caller metadata `current_max_ledger_seq` and the maximum
  `ledger_seq` in the 15.8 readback projection. Metadata behind the projection
  still reports `ledger_metadata_stale`; metadata newer than the projection now
  reports `readback_projection_stale` and does not claim.
- Result: added the tiny fixture case
  `reject_stale_readback_projection_with_newer_ledger_metadata` with
  `current_max_ledger_seq: 5` against projection max `ledger_seq: 4`, and
  hardened the validator to require that case and exact blocked details.
- Result: updated the 15.9 claim-plan doc, the 15.1 ledger/CLI contract summary,
  and the Phase 15 task tree to document the exact projection/metadata sync
  requirement. This rework did not append a ledger, mutate external runtime
  state, create artifact directories, start a daemon, build GUI/OS/app runtime
  surfaces, run training, download data/models, copy model payloads, or perform
  generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_claim_plan.py flux/tests/validate_runtime_job_claim_plan.py`.
- Validation result: passed; the 15.9 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json`.
- Validation result: passed; the updated 15.9 fixture parses as valid JSON and
  includes the stale-readback rejection case.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_claim_plan.py`.
- Validation result: passed; the claim planner now rejects
  `current_max_ledger_seq > projection_max_ledger_seq` with
  `readback_projection_stale` and still passes accepted/rejected claim cases.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_readback_projection.py`.
- Validation result: passed; the 15.8 readback projection contract remains
  valid after the 15.9 rework.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the 15.7 append-plan contract remains valid after
  the 15.9 rework.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  documenting the 15.9 sync requirement.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check still includes the 15.9
  validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-claim-plan.md docs/runtime-job-ledger-and-cli-contract.md docs/2t-ai-runtime-task-breakdown.md flux/runtime_job_claim_plan.py flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json flux/tests/validate_runtime_job_claim_plan.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no `__pycache__` directories were found.
- Validation command:
  `find flux/tests/fixtures/runtime_server -type f -size +256k -print`.
- Validation result: passed; no runtime-server fixture exceeds the tiny fixture
  guard.
- Next unblocked task: rerun the read-only test agent for 15.9 Runtime Job
  Claim Plan Contract. After `TEST_AGENT_PASS`, define the next small Phase 15
  runtime control-plane task.

### 2026-07-10 Round - 15.9 Runtime Job Claim Plan Contract

- Task id: 15.9 Runtime Job Claim Plan Contract.
- Artifact paths:
  - `docs/runtime-job-claim-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_claim_plan.py`
  - `flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json`
  - `flux/tests/validate_runtime_job_claim_plan.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.8 and repository status shows 15.9
  ready, so this round did not redo 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7,
  or 15.8 implementation work despite the stale 15.1 note in the prompt.
- Result: added a no-side-effect runtime job claim-plan helper. It consumes a
  valid 15.8 readback projection plus caller-provided append-only ledger
  metadata, supports deterministic oldest queued selection and explicit
  `job_id` selection, enforces `queued` -> `running`, computes
  `next_ledger_seq`, and emits deterministic `claim_token`,
  `snapshot_hash`, and `snapshot_to_append`.
- Result: added a tiny 15.9 fixture and validator covering accepted oldest and
  explicit queued claims plus rejected nonqueued job, missing job, no queued
  jobs, stale ledger metadata, ledger root mismatch, invalid readback
  projection marker, and empty explicit `job_id` cases.
- Result: linked 15.9 from the 15.1 runtime ledger/CLI contract and registered
  the 15.9 validator in the regression gate. This round did not append the
  ledger, create artifact directories, mutate the external runtime root, start
  a daemon, build GUI/OS shell/app runtime surfaces, run training, download
  data or models, copy model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_claim_plan.py flux/tests/validate_runtime_job_claim_plan.py`.
- Validation result: passed; the 15.9 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json`.
- Validation result: passed; the 15.9 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_claim_plan.py`.
- Validation result: passed; the claim-plan helper selects queued jobs
  deterministically, plans running snapshots and hashes, rejects blocked cases,
  and mutates no fixtures.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_readback_projection.py`.
- Validation result: passed; the 15.8 readback projection remains valid after
  adding the claim planner.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the 15.7 append-plan contract remains valid after
  adding the claim planner.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.9.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.9
  validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-claim-plan.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_job_claim_plan.py flux/tests/fixtures/runtime_server/job_claim_plan.fixture.json flux/tests/validate_runtime_job_claim_plan.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no `__pycache__` directories were found.
- Validation command:
  `find flux/tests/fixtures/runtime_server -type f -size +256k -print`.
- Validation result: passed; no runtime-server fixture exceeds the tiny
  fixture size guard.
- Validation scope note: intentionally did not run the full historical
  regression gate to avoid repeating old 8.4/9.3/10.x/11.x/12.1/13.x/14.x
  runtime and training work in this claim-plan round.
- Next unblocked task: run the read-only test agent for 15.9 Runtime Job Claim
  Plan Contract. After `TEST_AGENT_PASS`, define the next small Phase 15
  runtime control-plane task.

### 2026-07-10 Round - 15.8 Test-Agent Pass Sync And 15.9 Task Definition

- Task id: 15.8 Runtime Job Ledger Readback Projection Contract test-agent
  status sync and 15.9 Runtime Job Claim Plan Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.8, while the prompt's 15.1 Ready
  Queue note is stale relative to the repository state, so this round did not
  redo 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7, or 15.8 implementation work.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.7 entry to the 15.8 `TEST_AGENT_PASS` result recorded by the
  read-only test agent.
- Result: defined 15.9 Runtime Job Claim Plan Contract as the next small Phase
  15 local runtime control-plane task. It must select a queued job from the
  15.8 readback projection and compute the exact future `running` snapshot
  plan without appending the ledger or mutating the external runtime root.
- Result: kept scope limited to docs/task definition for the 2T disk-resident
  adapter runtime control plane. This round did not start a daemon, build GUI,
  OS shell, supervisor, or app runtime surfaces, run training, download data or
  models, copy model payloads, write to the external runtime state root, or
  perform generation.
- Validation command:
  `rg -n "15\\.9 Runtime Job Claim Plan Contract|After 15\\.8 completes" docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the Phase 15 task tree now exposes 15.9 and gates
  it on 15.8 `TEST_AGENT_PASS`.
- Validation command:
  `rg -n "15\\.9 Runtime Job Claim Plan Contract|Task id: 15\\.8 Runtime Job Ledger Readback Projection Contract|TEST_AGENT_PASS" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; progress now points Ready at 15.9 and records the
  15.8 test-agent pass.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_readback_projection.py`.
- Validation result: passed; the completed 15.8 readback projection validator
  still derives deterministic latest/history/status projections and rejects
  malformed ledgers.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.9 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; the regression-gate self-check still passes after
  the doc-only status sync and task definition.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Next unblocked task: 15.9 Runtime Job Claim Plan Contract.

### 2026-07-10 Round - 15.8 Runtime Job Ledger Readback Projection Contract

- Task id: 15.8 Runtime Job Ledger Readback Projection Contract.
- Artifact paths:
  - `docs/runtime-job-ledger-readback-projection.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_readback.py`
  - `flux/tests/fixtures/runtime_server/job_ledger_readback_projection.fixture.json`
  - `flux/tests/validate_runtime_job_readback_projection.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` and repository status shows 15.7 passed
  with 15.8 ready, so this round did not redo 15.1 through 15.7.
- Result: added the read-only runtime job ledger readback projection helper.
  It derives latest-by-`job_id` state, per-job append history, and aggregate
  status counts from append-only snapshot rows while enforcing schema-valid
  15.1 fields, fixed external runtime refs, global monotonic `ledger_seq`,
  stable `created_at` and `prompt_hash`, known queue states, and deterministic
  `fluxctl` status/list/show inputs.
- Result: added a tiny 15.8 fixture and validator covering accepted three-job
  projection plus malformed ledgers for out-of-order `ledger_seq`, unstable
  prompt hash, unknown status, missing required field, repo payload reference,
  and artifact root mismatch.
- Result: linked 15.8 from the 15.1 runtime ledger/CLI contract and registered
  the 15.8 validator in the regression gate. This round did not append the
  ledger, create artifact directories, mutate the external runtime root, start
  a daemon, build GUI/OS shell/app runtime surfaces, run training, download
  data or models, copy model payloads, or perform generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_readback.py flux/tests/validate_runtime_job_readback_projection.py`.
- Validation result: passed; the 15.8 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_ledger_readback_projection.fixture.json`.
- Validation result: passed; the 15.8 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_readback_projection.py`.
- Validation result: passed; the projection helper derives latest states,
  histories, and status counts deterministically and rejects malformed ledgers
  without mutating fixtures.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking 15.8.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the 15.7 append-plan contract remains valid after
  adding the readback projection.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.8
  validator.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-ledger-readback-projection.md docs/runtime-job-ledger-and-cli-contract.md flux/runtime_job_readback.py flux/tests/fixtures/runtime_server/job_ledger_readback_projection.fixture.json flux/tests/validate_runtime_job_readback_projection.py scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no `__pycache__` directories were found.
- Validation scope note: intentionally did not run the full historical
  regression gate to avoid repeating old 8.4/9.3/10.x/11.x/12.1/13.x/14.x
  runtime and training work in this readback-projection round.
- Next unblocked task: run the read-only test agent for 15.8 Runtime Job
  Ledger Readback Projection Contract. After `TEST_AGENT_PASS`, define the
  next small Phase 15 runtime control-plane task.

### 2026-07-10 Round - 15.7 Test-Agent Pass Sync And 15.8 Task Definition

- Task id: 15.7 Runtime Job Ledger Append Plan Contract test-agent status sync
  and 15.8 Runtime Job Ledger Readback Projection Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue
  file begins with `TEST_AGENT_PASS` for 15.7, while the prompt's 15.1 Ready
  Queue note is stale relative to the repository state, so this round did not
  redo 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, or 15.7 implementation work.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.7 `TEST_AGENT_FAIL` entry to the 15.7 `TEST_AGENT_PASS` result
  recorded by the read-only test agent.
- Result: defined 15.8 Runtime Job Ledger Readback Projection Contract as the
  next small Phase 15 local runtime control-plane task. It must derive
  latest-by-`job_id` state, per-job append history, and aggregate status counts
  from append-only JSONL snapshots without trusting caller-provided summaries
  or mutating the external runtime root.
- Result: kept scope limited to docs/task definition for the 2T disk-resident
  adapter runtime control plane. This round did not start a daemon, build GUI,
  OS shell, supervisor, or app runtime surfaces, run training, download data or
  models, copy model payloads, write to the external runtime state root, or
  perform generation.
- Validation command:
  `rg -n "15\\.8 Runtime Job Ledger Readback Projection Contract|After 15\\.7 completes" docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the Phase 15 task tree now exposes 15.8 and gates
  it on 15.7 `TEST_AGENT_PASS`.
- Validation command:
  `rg -n "15\\.8 Runtime Job Ledger Readback Projection Contract|Task id: 15\\.7 Runtime Job Ledger Append Plan Contract|TEST_AGENT_PASS" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; progress now points Ready at 15.8 and records the
  15.7 test-agent pass.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the completed 15.7 append-plan validator still
  rejects the forged-admission bypass and preserves no-side-effect semantics.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.8 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; the regression-gate self-check still passes after
  the doc-only status sync and task definition.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Next unblocked task: 15.8 Runtime Job Ledger Readback Projection Contract.

### 2026-07-10 Round - 15.7 Admission Recheck Rework

- Task id: 15.7 Runtime Job Ledger Append Plan Contract rework.
- Artifact paths:
  - `docs/runtime-job-ledger-append-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_ledger_append_plan.py`
  - `flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json`
  - `flux/tests/validate_runtime_job_ledger_append_plan.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_FAIL` for 15.7, so this round repaired that specific
  append-plan blocker instead of continuing to 15.1 or later Ready Queue work.
- Result: changed 15.7 so a passing append plan now requires an admission
  recheck context and locally recomputes the 15.6 dry-run from the append job,
  resource budget, and runtime-state documents before `would_append` can become
  true.
- Result: added the tiny negative fixture
  `reject_full_forged_admission_decision_with_unindexed_adapter`; it builds a
  full forged passing 15.6 decision with a correct `job_snapshot_hash`, then
  confirms 15.7 rejects it through the recomputed `adapter_not_indexed` gate.
- Result: documented that 15.7 shape/hash checks are insufficient without the
  local 15.6 dry-run recheck and that append planning remains read-only with
  zero ledger appends, artifact directory creation, external-state mutation,
  training, downloads, GUI, OS shell, daemon, app runtime, or generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the changed 15.7 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json`.
- Validation result: passed; the 15.7 append-plan fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; 15.7 now rejects a full forged admission decision
  with `adapter_ids = ["missing_adapter_v1"]` via local 15.6 recheck and still
  accepts the valid append-plan fixture.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_admission.py flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_admission_dry_run.py flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; 15.6/15.7 helpers and validators compile together.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; the source 15.6 admission/index gate remains
  valid after 15.7 started replaying it.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  documenting the 15.7 admission recheck.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression-gate self-check still includes the
  Phase 15 validators and shell syntax remains valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY' ... PY`.
- Validation result: passed; direct reproduction of the test-agent bypass now
  rejects both no-context forged admission and full forged admission with an
  unindexed adapter.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Validation command:
  `rg -n "[ \t]+$" flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_ledger_append_plan.py flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json docs/runtime-job-ledger-append-plan.md docs/runtime-job-ledger-and-cli-contract.md`.
- Validation result: passed; no trailing whitespace was found.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no Python bytecode cache directories were found.
- Next unblocked task: rerun the read-only test agent for 15.7 Runtime Job
  Ledger Append Plan Contract. After `TEST_AGENT_PASS`, return to the small
  Phase 15 local runtime control-plane queue without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.7 Admission Decision Shape Rework

- Task id: 15.7 Runtime Job Ledger Append Plan Contract rework.
- Artifact paths:
  - `docs/runtime-job-ledger-append-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_ledger_append_plan.py`
  - `flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json`
  - `flux/tests/validate_runtime_job_ledger_append_plan.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_FAIL` for 15.7, so this round repaired that specific
  append-plan blocker instead of continuing to 15.1 or later Ready Queue work.
- Result: hardened `_validate_admission_decision` so a passing append plan now
  requires the 15.6 dry-run markers, fixed root, read-only dry-run flags,
  matching `job_id`, `status_on_admit: queued`, empty blockers, zero side
  effects, a passing embedded 15.5 preflight shape, a passing embedded 15.4
  resource guardrail shape, and the exact `job_snapshot_hash`.
- Result: added the tiny negative fixture
  `reject_forged_admission_decision_without_15_6_markers`; the validator now
  constructs the forged minimal decision from the admitted source job with a
  correct hash and confirms it is rejected for the missing 15.6 contract shape.
- Result: documented the stricter 15.7 admission-decision contract in the
  append-plan doc and the 15.1 ledger/CLI contract.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the changed 15.7 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json >/tmp/job_ledger_append_plan.fixture.pretty` and
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json >/tmp/job_admission_dry_run.fixture.pretty`.
- Validation result: passed; the 15.7 and source 15.6 fixtures parse as valid
  JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; the source 15.6 admission dry-run contract still
  validates.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; 15.7 now rejects the forged minimal admission
  decision and preserves existing append-plan acceptance and rejection cases.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY' ... PY`.
- Validation result: passed; direct bypass checks rejected the forged minimal
  admission decision, tampered `adapter_ids`, and
  `base_model_path_ref.payload_present_in_repo = true`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_admission.py flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_admission_dry_run.py flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; 15.6/15.7 helpers and validators compile together.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  documenting the stricter 15.7 admission-decision shape.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression-gate self-check still includes the
  Phase 15 validators and shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Validation command:
  `! rg -n "[[:blank:]]$" flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_ledger_append_plan.py flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json docs/runtime-job-ledger-append-plan.md docs/runtime-job-ledger-and-cli-contract.md docs/2t-ai-runtime-progress.md`.
- Validation result: passed; no trailing whitespace was found in the touched
  files.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no Python bytecode cache directories were found.
- Next unblocked task: rerun the read-only test agent for 15.7 Runtime Job
  Ledger Append Plan Contract. After `TEST_AGENT_PASS`, return to the small
  Phase 15 local runtime control-plane queue without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.7 Append Plan Snapshot Binding Rework

- Task id: 15.7 Runtime Job Ledger Append Plan Contract rework.
- Artifact paths:
  - `docs/runtime-job-admission-dry-run.md`
  - `docs/runtime-job-ledger-append-plan.md`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/runtime_job_admission.py`
  - `flux/runtime_job_ledger_append_plan.py`
  - `flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json`
  - `flux/tests/validate_runtime_job_admission_dry_run.py`
  - `flux/tests/validate_runtime_job_ledger_append_plan.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_FAIL` for 15.7, so this round repaired that specific
  append-plan blocker instead of continuing to later Ready Queue work.
- Result: added canonical `job_snapshot_hash` output to accepted 15.6
  admission dry-run decisions, and made 15.7 recompute and require that hash
  before `would_append` can become true.
- Result: made 15.7 revalidate `base_model_path_ref` as an external
  runtime-state ref under `models/base/`, including `kind`, fixed `root`,
  non-absolute/non-traversing `relative_path`, matching `uri`, and
  `payload_present_in_repo: false`.
- Result: added 15.7 negative fixture/validator coverage for same-`job_id`
  tampering of `adapter_ids`, `backend`/`cache_policy`,
  `base_model_path_ref.payload_present_in_repo`, `kind`, `relative_path`, and
  `uri`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_admission.py flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_admission_dry_run.py flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the changed helpers and validators compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json >/dev/null && python3 -m json.tool flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json >/dev/null`.
- Validation result: passed; the 15.6 and 15.7 fixtures parse as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; 15.6 now validates admitted `job_snapshot_hash`
  output and still rejects invalid admissions without side effects.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; 15.7 now rejects reused passing admission decisions
  when the snapshot is tampered, and accepted append plans remain deterministic.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY' ... PY`.
- Validation result: passed; direct reproduction of the test-agent blockers now
  rejects `adapter_ids = ["missing_adapter_v1"]` and
  `base_model_path_ref.payload_present_in_repo = true`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  documenting the 15.6/15.7 snapshot hash binding.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression-gate self-check still includes the
  Phase 15 validators and shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Validation command:
  `rg -n "[ \t]+$" flux/runtime_job_admission.py flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_admission_dry_run.py flux/tests/validate_runtime_job_ledger_append_plan.py flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json docs/runtime-job-admission-dry-run.md docs/runtime-job-ledger-append-plan.md docs/runtime-job-ledger-and-cli-contract.md docs/2t-ai-runtime-progress.md`.
- Validation result: passed; no trailing whitespace was found.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no Python bytecode cache directories were found.
- Next unblocked task: rerun the read-only test agent for 15.7 Runtime Job
  Ledger Append Plan Contract. After `TEST_AGENT_PASS`, define the next small
  Phase 15 local runtime control-plane task without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.7 Runtime Job Ledger Append Plan Contract

- Task id: 15.7 Runtime Job Ledger Append Plan Contract.
- Artifact paths:
  - `docs/runtime-job-ledger-append-plan.md`
  - `flux/runtime_job_ledger_append_plan.py`
  - `flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json`
  - `flux/tests/validate_runtime_job_ledger_append_plan.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `docs/2t-ai-runtime-progress.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_PASS` for 15.6, and the repository Ready item is
  15.7, so this round did not redo 15.1, 15.2, 15.3, 15.4, 15.5, or 15.6.
- Result: added a no-side-effect append-plan helper that resolves the fixed
  external `ledger/jobs.jsonl` reference, computes `next_ledger_seq` from
  caller-provided ledger metadata, deep-copies the queued snapshot that would
  be appended, and hashes that exact canonical snapshot with SHA-256.
- Result: added a tiny append-plan fixture covering accepted append planning,
  failed 15.6 admission, duplicate job id, ledger root mismatch,
  non-append-only metadata, and non-queued snapshot rejection.
- Result: linked 15.7 from the 15.1 runtime ledger/CLI contract and registered
  the 15.7 validator in the regression gate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_ledger_append_plan.py flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; the 15.7 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json >/tmp/job_ledger_append_plan.fixture.pretty`.
- Validation result: passed; the 15.7 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_append_plan.py`.
- Validation result: passed; append plans are deterministic, accepted plans
  compute the next append-only sequence and snapshot hash, rejected plans
  return structured blocked reasons, inputs and fixtures are not mutated,
  side effects remain zero, runtime-server fixtures stay tiny and
  payload-free, and the regression gate includes the 15.7 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking the 15.7 append plan.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; the 15.6 admission dry-run still validates as the
  prerequisite for 15.7 append planning.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression-gate self-check includes the 15.7
  validator and shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/runtime-job-ledger-append-plan.md flux/runtime_job_ledger_append_plan.py flux/tests/fixtures/runtime_server/job_ledger_append_plan.fixture.json flux/tests/validate_runtime_job_ledger_append_plan.py docs/runtime-job-ledger-and-cli-contract.md scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.7
  edited files.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no Python bytecode cache directories were found.
- Next unblocked task: run the read-only test agent for 15.7 Runtime Job
  Ledger Append Plan Contract. After `TEST_AGENT_PASS`, define the next small
  Phase 15 local runtime control-plane task without expanding into OS/app/GUI/
  daemon/supervisor work.

### 2026-07-10 Round - 15.6 Test-Agent Pass Sync And 15.7 Task Definition

- Task id: 15.6 Runtime Job Admission Dry-Run Contract test-agent status sync
  and 15.7 Runtime Job Ledger Append Plan Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_PASS` for 15.6, while this prompt's 15.1 Ready Queue
  note was stale relative to the repository state, so this round did not redo
  15.1, 15.2, 15.3, 15.4, 15.5, or 15.6 implementation work.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.5 entry to the 15.6 `TEST_AGENT_PASS` result and advanced Ready
  to the next small Phase 15 local runtime control-plane task.
- Result: defined 15.7 Runtime Job Ledger Append Plan Contract as a
  no-side-effect append plan for a queued job that has already passed the 15.6
  dry-run. It must compute the next append-only `ledger_seq`, fixed external
  ledger path ref, exact snapshot hash, deterministic `would_append`, and
  structured `blocked_reasons` without appending the ledger, creating artifact
  directories, mutating external state, starting daemon/GUI/OS/app surfaces,
  training, downloading, copying model payloads, or generating text.
- Validation command:
  `rg -n "15\\.7 Runtime Job Ledger Append Plan Contract|After 15\\.6 completes" docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the Phase 15 task tree now exposes 15.7 and gates
  it on 15.6 `TEST_AGENT_PASS`.
- Validation command:
  `rg -n "15\\.7 Runtime Job Ledger Append Plan Contract|Task id: 15\\.6 Runtime Job Admission Dry-Run Contract|TEST_AGENT_PASS" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; progress now points Ready at 15.7 and records the
  15.6 test-agent pass.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; the completed 15.6 admission dry-run validator
  still passes after the status sync and 15.7 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  the 15.7 task definition.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Next unblocked task: 15.7 Runtime Job Ledger Append Plan Contract.

### 2026-07-10 Round - 15.6 Runtime Job Admission Dry-Run Contract

- Task id: 15.6 Runtime Job Admission Dry-Run Contract.
- Artifacts:
  - `docs/runtime-job-admission-dry-run.md`
  - `flux/runtime_job_admission.py`
  - `flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json`
  - `flux/tests/validate_runtime_job_admission_dry_run.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_PASS` for 15.5, while this prompt's 15.1 Ready Queue
  note was stale relative to the repository state, so this round did not redo
  15.1, 15.2, 15.3, 15.4, or 15.5.
- Result: defined 15.6 as the next small Phase 15 local runtime
  control-plane task after 15.5 test-agent pass: a read-only queued-job
  admission dry-run that composes the 15.5 bootstrap preflight, 15.4 resource
  guardrail, indexed adapter/backend checks, external-only base-model refs, and
  mmap cache-policy validation.
- Result: added `flux/runtime_job_admission.py`, which returns deterministic
  `would_admit`, `blocked_reasons`, embedded preflight/guardrail decisions, and
  zero side effects. It does not append the ledger, create artifact
  directories, mutate the external runtime root, start a daemon, train,
  download, copy model payloads, or generate text.
- Result: added a tiny admission dry-run fixture covering an admitted indexed
  mmap job plus rejected unindexed adapter, unindexed backend, low-disk budget,
  and failed-bootstrap-preflight cases.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_job_admission.py flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; the 15.6 helper and validator compile.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json >/tmp/job_admission_dry_run.fixture.pretty`.
- Validation result: passed; the 15.6 fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_admission_dry_run.py`.
- Validation result: passed; accepted and rejected dry-run cases are
  deterministic, input fixtures are not mutated, side effects remain zero,
  runtime-server fixtures stay tiny and payload-free, and the regression gate
  includes the 15.6 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking the 15.6 admission dry-run docs.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_resource_guardrails.py`.
- Validation result: passed; the 15.4 resource guardrail remains valid after
  the 15.6 dry-run composition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_state_preflight.py`.
- Validation result: passed; the 15.5 bootstrap preflight remains valid after
  the 15.6 dry-run composition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression-gate self-check includes the 15.6
  validator and shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/runtime-job-admission-dry-run.md flux/runtime_job_admission.py flux/tests/fixtures/runtime_server/job_admission_dry_run.fixture.json flux/tests/validate_runtime_job_admission_dry_run.py docs/runtime-job-ledger-and-cli-contract.md docs/2t-ai-runtime-task-breakdown.md scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.6
  edited files.
- Validation command: `find flux -name __pycache__ -type d -print`.
- Validation result: passed; no Python bytecode cache directories were found.
- Next unblocked task: run the read-only test agent for 15.6 Runtime Job
  Admission Dry-Run Contract. After `TEST_AGENT_PASS`, select the next small
  Phase 15 local runtime control-plane task without expanding into OS/app/GUI/
  daemon work.

### 2026-07-10 Round - 15.5 Runtime State Bootstrap Preflight Contract

- Task id: 15.5 Runtime State Bootstrap Preflight Contract.
- Artifacts:
  - `docs/runtime-state-bootstrap-preflight.md`
  - `flux/runtime_state_preflight.py`
  - `flux/tests/fixtures/runtime_server/runtime_state_bootstrap_preflight.valid.fixture.json`
  - `flux/tests/fixtures/runtime_server/runtime_state_bootstrap_preflight.invalid.fixture.json`
  - `flux/tests/validate_runtime_state_preflight.py`
  - `flux/tests/fixtures/runtime_server/state/status.json`
  - `flux/tests/fixtures/runtime_server/fluxctl_expected_outputs.fixture.json`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  latest auto-continue test-agent result before editing. The auto-continue file
  begins with `TEST_AGENT_PASS` for 15.4, and the repository Ready item is
  15.5, so this round did not redo 15.1, 15.2, 15.3, or 15.4.
- Result: added a read-only runtime-state bootstrap preflight helper that checks
  the fixed external runtime root, required status/ledger/adapter/backend/
  artifact state paths, append-only ledger shape, indexed adapters/backends,
  and external-only base-model/adapter/artifact refs before job admission.
- Result: added tiny valid/invalid 15.5 fixtures. Invalid cases cover missing
  status state, missing artifact path refs, fixed-root mismatch, non-external
  base-model payload refs, unindexed backend ids, and artifact refs outside
  `artifacts/<job_id>/`.
- Result: documented the 15.5 contract as a single-user local runtime
  control-plane preflight only. It does not create directories, repair state,
  start a daemon, build GUI/OS/app surfaces, train, download, copy model
  payloads, mutate external runtime state, or generate text.
- Result: synchronized the tiny 15.2 status fixture and golden `fluxctl status`
  output to include the existing 15.1 artifact directory reference
  `artifacts/<job_id>/`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_state_preflight.py flux/tests/validate_runtime_state_preflight.py`.
- Validation result: passed; the 15.5 helper and validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_state_preflight.py`.
- Validation result: passed; the valid fixture preflight succeeds without
  fixture mutation, invalid cases return structured failures, runtime-server
  fixtures remain tiny and payload-free, and the regression gate includes the
  15.5 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking the 15.5 preflight docs.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_fluxctl_cli_skeleton.py`.
- Validation result: passed; the 15.2 read-only CLI skeleton remains
  deterministic after adding the artifact path to `status.json` and the golden
  output.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_state_machine.py`.
- Validation result: passed; the 15.3 state machine remains deterministic.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_resource_guardrails.py`.
- Validation result: passed; the 15.4 resource guardrail remains valid after
  adding the 15.5 bootstrap preflight.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression-gate self-check includes the 15.5
  validator and shell syntax remains valid.
- Validation command: `git diff --check`.
- Validation result: passed; no whitespace errors were reported.
- Validation command:
  `! rg -n "[[:blank:]]$" docs/runtime-state-bootstrap-preflight.md flux/runtime_state_preflight.py flux/tests/validate_runtime_state_preflight.py flux/tests/fixtures/runtime_server/runtime_state_bootstrap_preflight.valid.fixture.json flux/tests/fixtures/runtime_server/runtime_state_bootstrap_preflight.invalid.fixture.json docs/runtime-job-ledger-and-cli-contract.md scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py flux/tests/fixtures/runtime_server/state/status.json flux/tests/fixtures/runtime_server/fluxctl_expected_outputs.fixture.json`.
- Validation result: passed; no trailing whitespace was found in the 15.5
  edited files.
- Next unblocked task: run the read-only test agent for 15.5 Runtime State
  Bootstrap Preflight Contract. After `TEST_AGENT_PASS`, select the next small
  mainline task for the 2T disk-resident runtime control plane.

### 2026-07-10 Round - 15.4 Test-Agent Pass Sync And 15.5 Task Definition

- Task id: 15.4 Runtime Resource Guardrail Integration test-agent status sync
  and 15.5 Runtime State Bootstrap Preflight Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  auto-continue test-agent files at round start. The auto-continue test-agent
  file begins with `TEST_AGENT_PASS` for 15.4, so there is no 15.1-15.4 failure
  to repair and this round did not redo 15.1, 15.2, 15.3, or 15.4.
- Result: synchronized the progress top-level Latest Test Agent Result from
  the stale 15.3 entry to the 15.4 `TEST_AGENT_PASS` result and advanced Ready
  to the next small Phase 15 local runtime control-plane task.
- Result: defined 15.5 Runtime State Bootstrap Preflight Contract as a
  read-only fixed-root preflight for local runtime-state shape: status document,
  append-only ledger path, adapter index, backend index, artifact directory
  references, and external-only model/base references. The task explicitly
  forbids directory creation, external runtime-state mutation, daemon/GUI/OS/
  app scope, training, downloads, copied model payloads, and generation.
- Validation command:
  `rg -n "15\\.5 Runtime State Bootstrap Preflight Contract|After 15\\.4 completes" docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the Phase 15 task tree now exposes 15.5 and gates
  it on 15.4 `TEST_AGENT_PASS`.
- Validation command:
  `rg -n "15\\.5 Runtime State Bootstrap Preflight Contract|Task id: 15\\.4 Runtime Resource Guardrail Integration|TEST_AGENT_PASS" docs/2t-ai-runtime-progress.md`.
- Validation result: passed; progress now points Ready at 15.5 and records the
  15.4 test-agent pass.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_resource_guardrails.py`.
- Validation result: passed; the completed 15.4 resource guardrail validator
  still passes after the status sync and 15.5 task definition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check remains valid after the
  Phase 15 task definition update.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Next unblocked task: 15.5 Runtime State Bootstrap Preflight Contract.

### 2026-07-10 Round - 15.4 Runtime Resource Guardrail Integration

- Task id: 15.4 Runtime Resource Guardrail Integration.
- Artifact paths:
  - `flux/runtime_resource_guardrail.py`
  - `docs/runtime-resource-guardrails.md`
  - `flux/tests/fixtures/runtime_server/resource_guardrails.fixture.json`
  - `flux/tests/validate_runtime_resource_guardrails.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  auto-continue test-agent files at round start. The progress top was stale,
  but the auto-continue test-agent file begins with `TEST_AGENT_PASS` for 15.3,
  so this round did not redo 15.1, 15.2, or 15.3 and proceeded to 15.4.
- Result: added a deterministic queued-job admission helper that checks
  caller-provided disk free bytes, RSS bytes, swap used bytes, mmap bytes via
  the existing `mapped_bytes` field, adapter cache bytes, and adapter cache
  item count before runtime execution.
- Result: added a tiny 15.4 fixture with one admitted local runtime job and
  configured over-budget rejection cases for disk, RSS, swap, mmap bytes,
  adapter cache bytes, and adapter cache items. The fixture stays under the
  repository runtime-server fixture tree and does not contain model or adapter
  payloads.
- Result: documented the 15.4 resource guardrail boundary as a single-user
  local runtime control-plane contract only: no GUI, OS shell, daemon
  supervisor, app runtime, training, downloads, external state mutation, or
  generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/runtime_resource_guardrail.py flux/tests/validate_runtime_resource_guardrails.py`.
- Validation result: passed; the 15.4 helper and validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_resource_guardrails.py`.
- Validation result: passed; accepted and rejected admission decisions match
  the tiny fixture, invalid queued-job contracts raise `ResourceGuardrailError`,
  and fixture reads do not mutate runtime-server fixtures.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  linking the 15.4 guardrail docs.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_fluxctl_cli_skeleton.py`.
- Validation result: passed; the 15.2 read-only CLI skeleton remains
  deterministic and non-mutating.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_state_machine.py`.
- Validation result: passed; the 15.3 state machine remains deterministic.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.4
  validator.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/resource_guardrails.fixture.json >/tmp/runtime_resource_guardrails.pretty`.
- Validation result: passed; the 15.4 resource guardrail fixture parses as
  valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 15.4 validator entry.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `! rg -n "[[:blank:]]$" flux/runtime_resource_guardrail.py flux/tests/validate_runtime_resource_guardrails.py flux/tests/fixtures/runtime_server/resource_guardrails.fixture.json docs/runtime-resource-guardrails.md docs/runtime-job-ledger-and-cli-contract.md scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; no trailing whitespace was found in the 15.4
  artifacts and touched gate/progress files.
- Next unblocked task: run the read-only test agent for 15.4 Runtime Resource
  Guardrail Integration. After `TEST_AGENT_PASS`, define the next small Phase
  15 local runtime control-plane task without expanding into OS/app/GUI work.

### 2026-07-09 Round - 15.3 Local Runtime Queue State Machine

- Task id: 15.3 Local Runtime Queue State Machine.
- Artifact paths:
  - `flux/runtime_job_state.py`
  - `docs/runtime-job-queue-state-machine.md`
  - `flux/tests/fixtures/runtime_server/job_queue_state_machine.fixture.json`
  - `flux/tests/validate_runtime_job_state_machine.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  auto-continue test-agent files at round start. The test-agent file begins
  with `TEST_AGENT_PASS` for 15.2, so this round did not redo 15.1 or 15.2 and
  proceeded to 15.3.
- Result: added a narrow runtime job state-machine helper with states
  `queued`, `running`, `succeeded`, `failed`, and `cancelled`; allowed
  transitions for success, failure, and cancellation; terminal-state handling;
  status-history validation; and append-only snapshot transition helpers that
  increase `ledger_seq`.
- Result: added a tiny 15.3 fixture and doc that define the queue state
  contract under the fixed external runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`. Scope remains a
  single-user local runtime control plane only: no GUI, OS shell, daemon
  supervisor, app runtime, training, downloads, model copies, or generation.
- Result: added a validator that checks legal paths, rejected transitions,
  terminal states, source-snapshot immutability, fixture scope, and regression
  gate registration.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_state_machine.py`.
- Validation result: passed; deterministic queue state-machine paths validate
  and illegal transitions raise hard `JobStateTransitionError` failures.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 ledger/CLI contract remains valid after
  adding the 15.3 state-machine reference.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_fluxctl_cli_skeleton.py`.
- Validation result: passed; the 15.2 read-only CLI skeleton remains
  deterministic and non-mutating.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.3
  validator.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/job_queue_state_machine.fixture.json >/tmp/job_queue_state_machine.pretty`.
- Validation result: passed; the 15.3 state-machine fixture parses as valid
  JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 15.3 validator entry.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `! rg -n "[[:blank:]]$" flux/runtime_job_state.py flux/tests/validate_runtime_job_state_machine.py flux/tests/fixtures/runtime_server/job_queue_state_machine.fixture.json docs/runtime-job-queue-state-machine.md docs/runtime-job-ledger-and-cli-contract.md scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; no trailing whitespace was found in the 15.3
  artifacts and touched gate/progress files.
- Next unblocked task: run the read-only test agent for 15.3 Local Runtime
  Queue State Machine. After `TEST_AGENT_PASS`, proceed to 15.4 Runtime
  Resource Guardrail Integration.

### 2026-07-09 Round - 15.2 fluxctl Read-Only CLI Skeleton

- Task id: 15.2 `fluxctl` Read-Only Status/List CLI Skeleton.
- Artifact paths:
  - `fluxctl`
  - `flux/fluxctl.py`
  - `flux/tests/fixtures/runtime_server/state/status.json`
  - `flux/tests/fixtures/runtime_server/state/ledger/jobs.jsonl`
  - `flux/tests/fixtures/runtime_server/state/adapters/index.json`
  - `flux/tests/fixtures/runtime_server/state/backends/index.json`
  - `flux/tests/fixtures/runtime_server/fluxctl_expected_outputs.fixture.json`
  - `flux/tests/validate_fluxctl_cli_skeleton.py`
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  auto-continue test-agent result at round start. The test-agent file begins
  with `TEST_AGENT_PASS`, and the repo progress Ready item is 15.2, so this
  round did not redo 15.1.
- Result: added a smallest read-only `./fluxctl` wrapper plus `flux/fluxctl.py`
  CLI skeleton that supports `status`, `jobs list`, `jobs show <job_id>`,
  `adapters list`, and `backends list` over tiny runtime-state fixtures. The
  CLI defaults to the fixed external runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`, while tests pass a
  repository fixture root explicitly.
- Result: added deterministic golden JSON outputs for all five commands and a
  validator that executes the CLI twice per command, compares the parsed JSON
  to the golden fixture, confirms the 15.2 state ledger mirrors the 15.1
  append-only ledger fixture, and hashes the tiny runtime-state fixture before
  and after execution to catch mutation.
- Result: kept scope to runtime control-plane inspection only. This round did
  not start a daemon, build GUI/OS/app runtime surfaces, train, download, copy
  model payloads into the repo, write model files to the system disk, or run
  generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_fluxctl_cli_skeleton.py`.
- Validation result: passed; all five `fluxctl` read-only commands emit the
  expected deterministic JSON and do not mutate the tiny runtime-state fixture.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 contract still validates after adding
  the 15.2 implementation note and fixture state.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.2
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 15.2 validator entry.
- Validation command:
  `bash -n fluxctl`.
- Validation result: passed; the `fluxctl` wrapper shell syntax is valid.
- Validation command:
  `./fluxctl --state-root flux/tests/fixtures/runtime_server/state status | python3 -m json.tool >/tmp/fluxctl_status_command.pretty`.
- Validation result: passed; the wrapper emits parseable deterministic JSON for
  the status command using the tiny fixture state.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/fluxctl_expected_outputs.fixture.json >/tmp/fluxctl_expected_outputs.pretty && python3 -m json.tool flux/tests/fixtures/runtime_server/state/status.json >/tmp/fluxctl_status.pretty && python3 -m json.tool flux/tests/fixtures/runtime_server/state/adapters/index.json >/tmp/fluxctl_adapters.pretty && python3 -m json.tool flux/tests/fixtures/runtime_server/state/backends/index.json >/tmp/fluxctl_backends.pretty`.
- Validation result: passed; all new JSON fixtures parse as valid JSON.
- Validation command:
  `python3 - <<'PY' ...`.
- Validation result: passed; the runtime-state JSONL ledger fixture parses as
  valid JSON lines.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `! rg -n "[[:blank:]]$" fluxctl flux/fluxctl.py flux/tests/validate_fluxctl_cli_skeleton.py flux/tests/fixtures/runtime_server/fluxctl_expected_outputs.fixture.json flux/tests/fixtures/runtime_server/state/status.json flux/tests/fixtures/runtime_server/state/adapters/index.json flux/tests/fixtures/runtime_server/state/backends/index.json flux/tests/fixtures/runtime_server/state/ledger/jobs.jsonl docs/runtime-job-ledger-and-cli-contract.md scripts/validate_2t_adapter_runtime.sh flux/tests/validate_regression_gate.py`.
- Validation result: passed; no trailing whitespace was found in the 15.2
  artifacts.
- Validation scope note: intentionally did not run the full historical
  regression gate to avoid repeating old 8.4/9.3/10.x/11.x/12.1/13.x/14.x
  runtime and training work in this CLI-skeleton round.
- Next unblocked task: run the read-only test agent for 15.2 `fluxctl`
  Read-Only Status/List CLI Skeleton. After `TEST_AGENT_PASS`, proceed to 15.3
  Local Runtime Queue State Machine.

### 2026-07-09 Round - 15.1 Test-Agent Pass Status Sync

- Task id: 15.1 Runtime Job Ledger And CLI Contract test-agent status sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`
- Result: read the required goal, Phase 15/Ready Queue, progress status, and
  auto-continue test-agent files at round start. The auto-continue test-agent
  file begins with `TEST_AGENT_PASS`, so there is no 15.1 failure to repair.
- Result: advanced the progress Ready Queue from 15.1 read-only revalidation to
  `15.2 fluxctl Read-Only Status/List CLI Skeleton`. This round did not
  implement 15.2, start a daemon, add GUI/OS/app runtime work, train, download,
  copy model payloads into the repository, write model files to the system
  disk, or run generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 validator confirmed the job ledger
  contract, fixed external runtime root, read-only CLI contract, tiny fixture
  semantics, model-payload guard, active worktree scope guard, and regression
  gate registration.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.1
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command:
  `python3 -m json.tool docs/runtime-job-ledger.schema.json`.
- Validation result: passed; the 15.1 job ledger schema parses as valid JSON.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json`.
- Validation result: passed; the 15.1 CLI contract fixture parses as valid
  JSON.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-ledger-and-cli-contract.md docs/runtime-job-ledger.schema.json flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl flux/tests/validate_runtime_job_ledger_contract.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Next unblocked task: 15.2 `fluxctl` Read-Only Status/List CLI Skeleton.

### 2026-07-09 Round - 15.1 Scope Guard Rework

- Task id: 15.1 Runtime Job Ledger And CLI Contract scope guard rework for
  test-agent `TEST_AGENT_FAIL`.
- Artifact paths:
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `flux/tests/validate_runtime_job_ledger_contract.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: hardened the 15.1 validator with an active worktree scope check using
  `git status --short --untracked-files=all`. The check fails if the active
  worktree contains paths named for native, FluxOS, apps, GUI, daemon, or
  supervisor scope.
- Result: documented the new active worktree scope guard in the 15.1 contract
  validation boundary. This remains schema/doc/fixture/validator-only work and
  does not implement CLI commands, start a daemon, build GUI/OS/app runtime
  surfaces, train, download, copy model payloads into the repo, write model
  files to the system disk, or run generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 validator confirmed the ledger contract,
  fixed external runtime root, read-only CLI contract, model-payload guard,
  regression-gate registration, and the active worktree scope guard.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.1
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command:
  `python3 -m json.tool docs/runtime-job-ledger.schema.json`.
- Validation result: passed; the 15.1 job ledger schema parses as valid JSON.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json`.
- Validation result: passed; the 15.1 CLI contract fixture parses as valid
  JSON.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `rg -n "[[:blank:]]$" docs/runtime-job-ledger-and-cli-contract.md docs/runtime-job-ledger.schema.json flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl flux/tests/validate_runtime_job_ledger_contract.py docs/2t-ai-runtime-progress.md`.
- Validation result: passed; `rg` returned no matches for trailing whitespace.
- Validation command:
  `git status --short | rg -n 'native|fluxos|apps|gui|daemon|supervisor'`.
- Validation result: passed; `rg` returned no matches, so no out-of-scope
  active worktree path remains.
- Next unblocked task: rerun the read-only test agent for 15.1 Runtime Job
  Ledger And CLI Contract. After `TEST_AGENT_PASS`, proceed to 15.2
  `fluxctl` Read-Only Status/List CLI Skeleton.

### 2026-07-09 Round - Runtime Job Ledger And CLI Contract

- Task id: 15.1 Runtime Job Ledger And CLI Contract.
- Artifact paths:
  - `docs/runtime-job-ledger-and-cli-contract.md`
  - `docs/runtime-job-ledger.schema.json`
  - `flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl`
  - `flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json`
  - `flux/tests/validate_runtime_job_ledger_contract.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: defined the single-user local runtime control surface for Phase
  15.1 as schema/doc/fixture/validator only. The job ledger is append-only
  JSONL under the external runtime state root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`; status updates
  append a new complete snapshot with the same `job_id` and higher
  `ledger_seq`.
- Result: fixed the required ledger fields: `job_id`, `created_at`,
  `prompt_hash`, `requested_domains`, `router_decision`, `adapter_ids`,
  `backend`, `base_model_id`, `base_model_path_ref`, `cache_policy`, `status`,
  `timings`, `resource_snapshot`, `artifact_paths`, and structured `error`.
- Result: fixed the read-only CLI contract for `fluxctl status`,
  `fluxctl jobs list`, `fluxctl jobs show <job_id>`, `fluxctl adapters list`,
  and `fluxctl backends list`. This round did not implement the CLI, start a
  daemon, build GUI/OS/app runtime surfaces, train, download, copy model
  payloads into the repo, write model files to the system disk, or run long
  generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the validator confirmed the ledger schema,
  append-only JSONL fixture, fixed external runtime root, read-only command
  names, explicit scope exclusions, model-payload guard, and regression-gate
  registration.
- Validation command:
  `python3 -m json.tool docs/runtime-job-ledger.schema.json`.
- Validation result: passed; the job ledger schema parses as valid JSON.
- Validation command:
  `python3 -m json.tool flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json`.
- Validation result: passed; the CLI contract fixture parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.1
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 15.1 validator entry.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `bash -lc '! rg -n "[[:blank:]]$" docs/runtime-job-ledger-and-cli-contract.md docs/runtime-job-ledger.schema.json flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json flux/tests/fixtures/runtime_server/job_ledger.fixture.jsonl flux/tests/validate_runtime_job_ledger_contract.py docs/2t-ai-runtime-progress.md'`.
- Validation result: passed; new untracked 15.1 docs, fixtures, validator, and
  progress entry have no trailing whitespace.
- Validation scope note: intentionally did not run the full historical
  regression gate to avoid repeating old 8.4/9.3/10.x/11.x/12.1/13.x/14.x
  runtime and training work in this contract-only round.
- Next unblocked task: run the read-only test agent for 15.1 Runtime Job Ledger
  And CLI Contract. After `TEST_AGENT_PASS`, proceed to 15.2 `fluxctl`
  Read-Only Status/List CLI Skeleton.

### 2026-07-09 Round - Phase 15 Runtime Server Task Definition

- Task id: 15.1 Runtime Job Ledger And CLI Contract definition.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `/Users/rsnew/scripts/codex-auto-continue.sh`
- Result: defined Phase 15 as a single-user runtime server control-plane
  milestone. The first Ready Queue item is 15.1, which must define the runtime
  job ledger and read-only `fluxctl` CLI contract before any daemon, GUI, OS,
  or app runtime work.
- Result: 15.1 is bounded to schema/doc/validator-sized artifacts and external
  runtime state rooted at
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`. It explicitly
  forbids retraining, model/data downloads, large adapter copies into the repo,
  system-disk model writes, long generation, GUI expansion, and OS/app work.
- Validation command:
  `bash -n /Users/rsnew/scripts/codex-auto-continue.sh`.
- Validation result: passed; auto-continue prompt syntax is valid and now
  points at 15.1.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; existing regression gate manifest still
  self-checks before the 15.1 builder adds its dedicated validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; task-tree, progress, and auto prompt updates have
  clean whitespace.
- Next unblocked task: 15.1 Runtime Job Ledger And CLI Contract.

### 2026-07-09 Round - 15.1 Scope Cleanup Rework

- Task id: 15.1 Runtime Job Ledger And CLI Contract scope cleanup rework for
  test-agent `TEST_AGENT_FAIL`.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/rework_backups/15_1_scope_cleanup_20260709_224538/expected_hello_native.txt`
- Result: moved the unrelated untracked native smoke artifact
  `flux/tests/expected_hello_native.txt` out of the active worktree and into
  the external rework backup directory. The 15.1 active diff now contains only
  runtime job ledger / read-only `fluxctl` contract docs, schema, fixtures,
  validator, regression-gate registration, and progress/task-tree updates.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_job_ledger_contract.py`.
- Validation result: passed; the 15.1 contract doc, JSON schema, runtime
  server fixtures, external runtime-state root, CLI command names, and
  no-model-payload guardrails validate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-check includes the 15.1
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command:
  `python3 -m json.tool docs/runtime-job-ledger.schema.json >/tmp/runtime-job-ledger.schema.pretty && python3 -m json.tool flux/tests/fixtures/runtime_server/fluxctl_cli_contract.fixture.json >/tmp/fluxctl_cli_contract.fixture.pretty`.
- Validation result: passed; the 15.1 schema and CLI contract fixture parse as
  valid JSON.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `git status --short | rg -n 'native|fluxos|apps|gui|daemon|supervisor' || true`.
- Validation result: passed; no out-of-scope native/OS/app/GUI artifact remains
  in the active worktree.
- Next unblocked task: rerun the read-only test agent for 15.1. After
  `TEST_AGENT_PASS`, proceed to 15.2 `fluxctl` Read-Only Status/List CLI
  Skeleton.

### 2026-07-09 Round - 14.6 Test-Agent Status Sync

- Task id: 14.6 Flux MLX Direct Generate Backend Adapter test-agent status
  sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`
- Result: read the required goal, task-breakdown, progress, and
  auto-continue test-agent files at round start. The auto-continue test-agent
  file begins with `TEST_AGENT_PASS` for 14.6, so there is no 14.2 or 14.6
  failure to repair.
- Result: synchronized the status list so the current Ready state no longer
  asks to run the already-passed 14.6 test agent. The task tree now explicitly
  says no implementation task is defined after 14.6 until a new small
  disk-resident adapter-runtime task is added.
- Result: did not rerun the 14.2 training runner because the external run root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2`
  already exists and is non-empty. Existing adapter artifacts, source-gated
  materialized data, training log, benchmark report, and candidate manifest
  were left untouched.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_training_smoke.json >/tmp/tiny_mlx_lora_training_smoke.14_6_sync.pretty && python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json >/tmp/tiny_mlx_lora_candidate_manifest.14_6_sync.pretty`.
- Validation result: passed; the canonical 14.2 training smoke report and
  external candidate training manifest parse as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; the 14.2 validator confirmed source-gated data
  derivation, selected 14.1 MLX path and local base snapshot, offline
  environment, bounded command settings, external-only artifact paths, adapter
  hashes, candidate manifest binding, and regression gate entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_flux_backend_adapter.py`.
- Validation result: passed; the 14.6 validator confirmed the Flux MLX backend
  adapter report, 14.5 input binding, offline external paths, command
  construction, no fallback detail, and detach cleanup.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate self-checks and includes the 14.2
  and 14.6 validators.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && git diff --check`.
- Validation result: passed; regression gate shell syntax and tracked
  whitespace checks are clean.
- Validation command:
  `! rg -n '[[:blank:]]$' docs/2t-ai-runtime-progress.md docs/2t-ai-runtime-task-breakdown.md`.
- Validation result: passed; the synchronized untracked docs contain no
  trailing whitespace.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter-runtime regression gate
  completed after the status sync.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no training was rerun, no external 14.2 artifact was
  overwritten, no model file was written to the system disk, and no OS/app
  runtime work was added.
- Next unblocked task: none currently defined in the task tree after 14.6
  `TEST_AGENT_PASS`; define the next small mainline 2T disk-resident
  adapter-runtime task before implementation.

### 2026-07-09 Round - Flux MLX Direct Generate Backend Adapter

- Task id: 14.6 Flux MLX Direct Generate Backend Adapter.
- Artifact paths:
  - `docs/tiny-mlx-lora-flux-backend-adapter.md`
  - `benchmarks/tiny_mlx_lora_flux_backend_adapter.json`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/run_tiny_lora_training_preflight.py`
  - `flux/tests/run_tiny_mlx_lora_flux_backend_adapter.py`
  - `flux/tests/validate_tiny_mlx_lora_flux_backend_adapter.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/flux_mlx_direct_backend_14_6/flux_mlx_backend_run_manifest.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/flux_mlx_direct_backend_14_6/logs/flux_mlx_direct_generate_backend.log`
- Result: added the process-backed `backend="flux-mlx-direct"` path behind the
  existing Flux runtime envelope. The backend opens the external 14.1 MLX/HF
  safetensors base, attaches the external 14.2 MLX LoRA adapter through an
  explicit `MLXDirectAdapter` handle, runs bounded offline `mlx_lm.generate`,
  and detaches back to an empty adapter state.
- Runtime binding:
  - Input report: `benchmarks/tiny_mlx_lora_direct_generate_smoke.json`.
  - Backend detail field: `mlx_lm`; no `llama_cpp_cli` or
    `llama_cpp_c_api` fallback detail is emitted for this backend.
  - Base:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/hf_cache/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit/snapshots/4f83f8f146fdf28b512a06562b671d7af4fab457`.
  - Adapter:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke`.
  - Bounds: `--max-tokens 8`, `--temp 0`, `--seed 1`,
    `--max-kv-size 128`, `--verbose False`, timeout `900` seconds.
  - Generated text: `确认已收到。`
- Safety:
  - No 14.2 retraining, package installation, model/data download, adapter
    payload conversion, GGUF payload creation, large adapter artifact repo
    copy, system-disk model write, or OS/app runtime work was performed.
  - The external MLX Python executable is validated by declared venv path
    because it is a symlink; base, adapter, cache, log, and manifest paths keep
    strict external adapter-runtime validation.
  - The runner writes a structured failure report if the backend generate
    command returns non-zero, times out, or emits empty text; success is not
    fabricated.
- Regression-note: the first full regression-gate run failed at the 14.1
  preflight reproducibility check because the new 14.6 backend runner matched
  the broad local training-script inventory. Fixed the 14.1 inventory filter
  to exclude `flux_backend` and `backend_adapter` runtime scripts; this kept
  the existing 14.1/14.2 reports and external training artifacts stable and
  avoided any 14.2 retraining or artifact overwrite.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/adpt_v1.py flux/tests/run_tiny_mlx_lora_flux_backend_adapter.py flux/tests/validate_tiny_mlx_lora_flux_backend_adapter.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new MLX backend adapter code, runner,
  validator, and regression gate validator compile.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 14.6 validator.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_direct_generate_smoke.json >/tmp/tiny_mlx_lora_direct_generate_smoke.14_6_input.pretty`.
- Validation result: passed; the canonical 14.5 input report parses as valid
  JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_mlx_lora_flux_backend_adapter.py --output benchmarks/tiny_mlx_lora_flux_backend_adapter.json --timeout-seconds 900`.
- Validation result: passed; executed the real bounded offline Flux MLX backend
  smoke and wrote the repository report plus external run manifest/log.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_flux_backend_adapter.json >/tmp/tiny_mlx_lora_flux_backend_adapter.pretty && python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/generation/flux_mlx_direct_backend_14_6/flux_mlx_backend_run_manifest.json >/tmp/flux_mlx_backend_run_manifest.pretty`.
- Validation result: passed; the 14.6 repository report and external runtime
  run manifest parse as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_flux_backend_adapter.py`.
- Validation result: passed; validator confirmed the 14.5 input hash, backend
  command construction, external-only paths, offline environment, no
  training/download/conversion/system-disk model writes, `mlx_lm` response
  detail, detach cleanup semantics, temporary runner replay, and regression
  gate entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; the 14.1 preflight remains reproducible after
  excluding 14.6 runtime backend scripts from the training-script inventory.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_direct_generate_smoke.py`.
- Validation result: passed; the existing 14.5 direct-generate smoke report
  remains valid after adding the Flux MLX backend adapter.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.6
  validator and shell syntax is valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with the new 14.6 validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Next unblocked task: run the read-only test agent for 14.6 Flux MLX Direct
  Generate Backend Adapter. After `TEST_AGENT_PASS`, select the next small
  mainline task for the 2T disk-resident adapter runtime without expanding into
  OS/app runtime work.

### 2026-07-09 Round - Tiny MLX LoRA Direct Generate Smoke

- Task id: 14.5 Tiny MLX LoRA Direct Generate Smoke.
- Artifact paths:
  - `docs/tiny-mlx-lora-direct-generate-smoke.md`
  - `benchmarks/tiny_mlx_lora_direct_generate_smoke.json`
  - `flux/tests/run_tiny_mlx_lora_direct_generate_smoke.py`
  - `flux/tests/validate_tiny_mlx_lora_direct_generate_smoke.py`
  - `flux/tests/run_tiny_lora_training_preflight.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/tiny_mlx_lora_direct_generate_14_5/runtime_run_manifest.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/tiny_mlx_lora_direct_generate_14_5/logs/mlx_lora_direct_generate_smoke.log`
- Result: ran one bounded offline `mlx_lm.generate` smoke using the 14.4
  selected command template, the external 14.1 MLX/HF safetensors base, and the
  external 14.2 adapter directory. The command returned 0, did not time out,
  and produced non-empty text: `确认已收到。`
- Runtime binding:
  - Input preflight:
    `benchmarks/tiny_mlx_lora_runtime_payload_preflight.json`.
  - Backend: `mlx_lm.generate` from the external MLX venv.
  - Base:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/hf_cache/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit/snapshots/4f83f8f146fdf28b512a06562b671d7af4fab457`.
  - Adapter:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke`.
  - Bounds: `--max-tokens 8`, `--temp 0`, `--seed 1`,
    `--max-kv-size 128`, timeout `900` seconds.
  - Offline/cache paths: `HF_HOME`, `HF_HUB_CACHE`, `TRANSFORMERS_CACHE`,
    `XDG_CACHE_HOME`, `TMPDIR`, and `HOME` are under the external 14.5 run
    root.
- Safety:
  - No training rerun, package installation, model/data download, adapter
    payload conversion, GGUF payload creation, large adapter artifact repo
    copy, system-disk model write, or OS/app runtime work was performed.
  - The runner writes a structured failure report if generation returns
    non-zero, times out, or produces empty text; no success is fabricated.
  - The external venv Python path is validated by declared path because the
    executable is a symlink, while model, adapter, log, cache, and manifest
    paths keep strict approved external-volume validation.
- Regression-note: the first full regression-gate attempt failed at the 14.1
  preflight reproducibility check because the new 14.5 direct-generate runner
  was included in the broad local training-script inventory. Fixed the 14.1
  inventory filter to exclude `direct_generate` runtime scripts; this kept the
  existing 14.1/14.2 reports and external training artifacts stable and avoided
  any 14.2 retraining or artifact overwrite.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_mlx_lora_direct_generate_smoke.py flux/tests/validate_tiny_mlx_lora_direct_generate_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the 14.5 runner, 14.5 validator, and regression
  gate validator compile without writing bytecode.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 14.5 validator.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_runtime_payload_preflight.json >/tmp/tiny_mlx_lora_runtime_payload_preflight.14_5_input.pretty`.
- Validation result: passed; the canonical 14.4 input report parses as valid
  JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_mlx_lora_direct_generate_smoke.py --output benchmarks/tiny_mlx_lora_direct_generate_smoke.json`.
- Validation result: passed; executed the real bounded offline MLX generate
  smoke and wrote the repository report plus external run manifest/log.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_mlx_lora_direct_generate_smoke.py --output benchmarks/tiny_mlx_lora_direct_generate_smoke.json`.
- Validation result: passed; the rerun reused the validated external run
  manifest and kept the report in a validator-accepted executed-smoke state.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_direct_generate_smoke.json >/tmp/tiny_mlx_lora_direct_generate_smoke.pretty && python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/generation/tiny_mlx_lora_direct_generate_14_5/runtime_run_manifest.json >/tmp/tiny_mlx_lora_direct_generate_run_manifest.pretty`.
- Validation result: passed; the 14.5 repository report and external runtime
  run manifest parse as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; the 14.1 preflight remains reproducible after
  excluding direct-generate runtime scripts from the training-script inventory.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_direct_generate_smoke.py`.
- Validation result: passed; validator confirmed the 14.4 input hash, selected
  command bounds, offline environment, external-only paths, non-empty generated
  text, run manifest/log hashes, no training/download/conversion/system-disk
  model writes, and regression gate entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.5
  validator and shell syntax is valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with the new 14.5 validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Next unblocked task: run the read-only test agent for 14.5 Tiny MLX LoRA
  Direct Generate Smoke. After `TEST_AGENT_PASS`, proceed to 14.6 Flux MLX
  Direct Generate Backend Adapter.

### 2026-07-09 Round - Tiny MLX LoRA Runtime-Compatible Payload Preflight

- Task id: 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight.
- Artifact paths:
  - `docs/tiny-mlx-lora-runtime-compatible-payload-preflight.md`
  - `benchmarks/tiny_mlx_lora_runtime_payload_preflight.json`
  - `flux/tests/run_tiny_lora_training_preflight.py`
  - `flux/tests/run_tiny_mlx_lora_runtime_payload_preflight.py`
  - `flux/tests/validate_tiny_mlx_lora_runtime_payload_preflight.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: added the 14.4 runtime-compatible payload preflight. The runner uses
  `benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json` as canonical input,
  verifies the 14.2 external adapter/config hashes, inventories local converter
  and MLX direct-backend options, and writes only a repository JSON report.
- Decision:
  - No validated local MLX LoRA safetensors-to-GGUF-LoRA converter was found,
    so no llama.cpp `external_gguf_lora` payload was created.
  - The external 14.1 MLX venv is present with `mlx 0.31.2` and
    `mlx-lm 0.31.3`; `mlx_lm.generate` exposes `--model`, `--adapter-path`,
    `--prompt`, `--max-tokens`, `--temp`, `--seed`, and `--max-kv-size`.
  - Selected next path:
    `flux_mlx_direct_safetensors_generate_backend`, with a bounded offline
    command template using the external base and 14.2 adapter directory.
  - No training, generation, package install, model/data download, converter
    run, GGUF payload creation, unsupported ADPT package creation, large repo
    artifact copy, or system-disk model write was performed.
- Regression-note: the first full regression-gate attempt failed at the 14.1
  preflight reproducibility check because the new 14.4 runtime-payload
  preflight runner was being included in the broad local training-script
  inventory. Fixed the 14.1 inventory filter to exclude `runtime_payload`
  decision scripts; this kept the existing 14.1/14.2 reports and external
  14.2 training artifacts stable.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_lora_training_preflight.py flux/tests/run_tiny_mlx_lora_runtime_payload_preflight.py flux/tests/validate_tiny_mlx_lora_runtime_payload_preflight.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the 14.4 runner, validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid after adding
  the 14.4 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_mlx_lora_runtime_payload_preflight.py --output benchmarks/tiny_mlx_lora_runtime_payload_preflight.json`.
- Validation result: passed; generated the 14.4 preflight report with
  `selected_next_path` for the MLX direct safetensors backend.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_runtime_payload_preflight.json >/tmp/tiny_mlx_lora_runtime_payload_preflight.pretty`.
- Validation result: passed; the 14.4 report parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_runtime_payload_preflight.py`.
- Validation result: passed; validator confirmed the 14.3 input hash,
  external-only base/adapter/config bindings, local converter absence, MLX
  generate flags, bounded command template, safety flags, and regression gate
  entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.4
  validator and shell syntax is valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; the 14.1 preflight remains reproducible after
  excluding runtime-payload decision scripts from the training-script
  inventory.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; the existing 14.2 training report and external
  candidate manifest remain valid after the 14.4 preflight addition.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with the new 14.4 preflight validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Next unblocked task: run the read-only test agent for 14.4 Tiny MLX LoRA
  Runtime-Compatible Payload Preflight. After `TEST_AGENT_PASS`, proceed to
  14.5 Tiny MLX LoRA Direct Generate Smoke.

### 2026-07-09 Round - Tiny MLX LoRA Candidate Runtime Bridge

- Task id: 14.3 Tiny MLX LoRA Candidate Runtime Bridge.
- Artifact paths:
  - `docs/tiny-mlx-lora-candidate-runtime-bridge.md`
  - `benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json`
  - `flux/tests/run_tiny_mlx_lora_candidate_runtime_bridge.py`
  - `flux/tests/validate_tiny_mlx_lora_candidate_runtime_bridge.py`
  - `flux/tests/run_tiny_lora_training_preflight.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: added the 14.3 bridge decision path for the real 14.2 MLX LoRA
  candidate. The runner reads the canonical 14.2 training report and external
  candidate manifest, verifies the external adapter and config hashes, inspects
  the MLX safetensors header, and writes only a repository JSON report. It does
  not retrain, install packages, download models/data, replace the selected
  base, copy large adapter artifacts into the repository, or write model files
  to the system disk.
- Bridge decision:
  - Input candidate manifest:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`,
    `sha256:9b117c393286be9ff46fc7278e49416ab2a22a53203911b0615790c8e5141cc7`.
  - Primary adapter:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapters.safetensors`,
    `1664482` bytes,
    `sha256:f6b7be0a01562ffe74113833ae237dc29b84c092f58e2c310f3715a11b54f1f2`.
  - Safetensors summary: 14 tensors, tensor dtype `F32`, LoRA rank `8`,
    tuned layer `[35]`, and tuned modules `mlp.down_proj`, `mlp.gate_proj`,
    `mlp.up_proj`, `self_attn.k_proj`, `self_attn.o_proj`,
    `self_attn.q_proj`, and `self_attn.v_proj`.
  - Decision status: blocked for current runtime attach. The current ADPT
    runtime bridge accepts `external_gguf_lora`, while the 14.2 payload is MLX
    LoRA safetensors against an MLX/HF safetensors base. The smallest safe
    bridge path is either a validated offline MLX LoRA safetensors to
    llama.cpp GGUF LoRA converter, or a Flux MLX generation backend that can
    attach the external safetensors adapter directly.
  - No unsupported ADPT reference package was created.
- Regression-note: the first full regression-gate attempt failed at the 14.1
  preflight reproducibility check because the new 14.3 runtime bridge runner
  was being included in the broad local training-script inventory. Fixed the
  14.1 inventory filter to exclude `runtime_bridge` decision scripts; this kept
  the existing 14.1/14.2 report hashes stable and avoided any 14.2 training
  rerun or external artifact overwrite.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_lora_training_preflight.py flux/tests/run_tiny_mlx_lora_candidate_runtime_bridge.py flux/tests/validate_tiny_mlx_lora_candidate_runtime_bridge.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the touched Python validators and runners compile
  without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_mlx_lora_candidate_runtime_bridge.py --output benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json`.
- Validation result: passed; generated the 14.3 bridge report with blocked
  runtime-compatible-payload decision and verified 14.2 input hashes.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json >/tmp/tiny_mlx_lora_candidate_runtime_bridge.pretty`.
- Validation result: passed; the 14.3 bridge report parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; the 14.1 preflight remains reproducible after
  excluding runtime bridge decision scripts from the training-script inventory.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; the existing 14.2 training report and external
  candidate manifest remain bound to the unchanged 14.1 preflight hash.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_candidate_runtime_bridge.py`.
- Validation result: passed; validator confirmed 14.2 input hashes, external
  artifact paths, safetensors header summary, blocked bridge prerequisites,
  no training/download/install/system-disk model writes, and regression gate
  entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.3
  validator and shell syntax is valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with the new 14.3 bridge validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no 14.2 training was rerun, no external 14.2 adapter
  artifact was overwritten, old Phase 8.4/8.5/9.3/10.x/11.x/12.1/13.x/14.1
  work was not repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 14.3 Tiny MLX LoRA
  Candidate Runtime Bridge. After `TEST_AGENT_PASS`, proceed to 14.4 Tiny MLX
  LoRA Runtime-Compatible Payload Preflight.

### 2026-07-08 Round - Tiny MLX LoRA Training Smoke

- Task id: 14.2 Tiny MLX LoRA Training Smoke.
- Artifact paths:
  - `docs/tiny-mlx-lora-training-smoke.md`
  - `benchmarks/tiny_lora_training_preflight.json`
  - `benchmarks/tiny_mlx_lora_training_smoke.json`
  - `flux/tests/run_tiny_mlx_lora_training_smoke.py`
  - `flux/tests/validate_tiny_mlx_lora_training_smoke.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/mlx_data/train.jsonl`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/mlx_data/valid.jsonl`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/mlx_data/test.jsonl`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/mlx_data/manifest.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapters.safetensors`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/0000001_adapters.safetensors`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapter_config.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/logs/mlx_lora_training_smoke.log`
- Result: added and ran the first real bounded tiny MLX LoRA training smoke for
  the 2T disk-resident adapter path. The runner uses the canonical 14.1
  preflight decision, materializes MLX prompt/completion JSONL only from the
  13.2 source-gated tiny pack, forces offline Hugging Face environment
  variables, uses the selected local MLX/HF safetensors Qwen2.5-3B-Instruct
  4-bit base snapshot, and writes all training data, cache paths, logs,
  manifest, and adapter outputs under the external 2T plan run root.
- Preflight consistency note: after adding the 14.2 runner, the 14.1 preflight
  `training_scripts` inventory changed. The first full regression-gate attempt
  correctly failed `validate_tiny_lora_training_preflight.py` with a stale
  canonical report. The preflight report was rebuilt with the existing 14.1
  read-only runner, then the 14.2 smoke was rerun so its report and candidate
  manifest bind to the updated preflight SHA-256.
- Training result:
  - MLX backend: external
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/.venv-mlx` with `mlx` `0.31.2`,
    `mlx-lm` `0.31.3`, and `transformers` `5.13.0`.
  - Command bounds: `--iters 1`, `--batch-size 1`, `--max-seq-length 128`,
    `--num-layers 1`, `--val-batches 1`, and `--save-every 1`.
  - Training completed with return code `0`; log reports one validation pass,
    one train step, `Trained Tokens 17`, and peak memory `1.936 GB`.
  - Adapter outputs were written only under
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke`.
  - Primary adapter: `adapters.safetensors`, `1664482` bytes,
    `sha256:f6b7be0a01562ffe74113833ae237dc29b84c092f58e2c310f3715a11b54f1f2`.
  - Adapter config records `fine_tune_type=lora`, `rank=8`, `num_layers=1`,
    `iters=1`, `batch_size=1`, `max_seq_length=128`, `save_every=1`, and the
    local base model path rather than a remote model id.
- Dataset materialization result:
  - `train.jsonl`: 4 rows from the 13.2 train pack only,
    `sha256:60393930b4323639512e44e7e462c48bdbadff44dff8629f6bf891cd0f9583a6`.
  - `valid.jsonl` and `test.jsonl`: 4 rows each from the 13.2 eval pack only,
    `sha256:19db5f396d2d1c847aa6b861dbd5da50973a5d902c675d6fabfdb56929566f1f`.
  - Materialized dataset manifest:
    `sha256:4860275ae414be85ba539d217f6604266826e203f77e4ab4b2acab0712cc862b`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_mlx_lora_training_smoke.py flux/tests/validate_tiny_mlx_lora_training_smoke.py flux/tests/validate_tiny_lora_training_preflight.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; 14.2 runner, 14.2 validator, 14.1 validator, and
  regression gate validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_lora_training_preflight.py --output benchmarks/tiny_lora_training_preflight.json`.
- Validation result: passed; rebuilt the canonical 14.1 preflight report after
  the 14.2 runner changed the local training-script inventory. No package
  installation, model/data download, or training was performed by this command.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_mlx_lora_training_smoke.py --output benchmarks/tiny_mlx_lora_training_smoke.json --timeout-seconds 1800`.
- Validation result: passed; materialized the tiny MLX dataset, ran the
  one-iteration offline MLX LoRA smoke, wrote the benchmark report, and wrote
  the external candidate training manifest and adapter artifacts.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; the refreshed canonical 14.1 preflight report is
  deterministic and validates with the updated training script inventory.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; validator confirmed source-gated data derivation,
  selected 14.1 MLX path and local base snapshot, offline environment,
  bounded command settings, external-only artifact paths, adapter hashes,
  candidate manifest binding, and regression gate entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.2
  validator and shell syntax is valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with both the refreshed 14.1 preflight validator and the new 14.2
  tiny MLX LoRA training smoke validator.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_lora_training_preflight.json >/tmp/tiny_lora_training_preflight.pretty`.
- Validation result: passed; the refreshed 14.1 preflight JSON parses as valid
  JSON.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_training_smoke.json >/tmp/tiny_mlx_lora_training_smoke.pretty`.
- Validation result: passed; the 14.2 training smoke report parses as valid
  JSON.
- Validation command:
  `python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json >/tmp/tiny_mlx_lora_candidate_manifest.pretty`.
- Validation result: passed; the external candidate training manifest parses
  as valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; regression gate shell syntax, regression gate
  manifest self-check, and whitespace checks are clean.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no inference-only GGUF fixture was used as a
  trainable base, no model file was written to the system disk, old Phase
  8.4/8.5/9.3/10.x/11.x/12.1/13.x implementation work was not repeated, and no
  OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 14.2 Tiny MLX LoRA
  Training Smoke. After `TEST_AGENT_PASS`, proceed to 14.3 Tiny MLX LoRA
  Candidate Runtime Bridge.

### 2026-07-08 Round - Source Manifest and License Gate

- Task id: 13.1 Source Manifest and License Gate.
- Artifact paths:
  - `docs/training-data-source-policy.md`
  - `docs/training-data-source-manifest.schema.json`
  - `flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json`
  - `flux/tests/fixtures/training_pipeline/source_manifest/invalid_trainable_unknown_license.json`
  - `flux/tests/validate_training_data_source_manifest.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added the 13.1 provenance/license gate for the local training
  pipeline fixtures. The manifest inventories the current repository smoke
  training rows, golden regression rows, approved runtime-only TinyLlama/Law
  fixtures, generated ADPT runtime fixtures, and historical local MLX LoRA
  experiment artifacts. The only `trainable=true` sources are the four
  repository-authored smoke JSONL rows, each with explicit
  `source_id`, license, permission status, allowed uses, and permission
  evidence. Golden rows are eval-only. TinyLlama base GGUF, Law GGUF LoRA, the
  Law ADPT bridge, and model-card-unknown artifacts are runtime smoke/test
  only. Historical LoRA artifacts are inventory-only.
- Inventory result:
  - Smoke training fixture rows: `security-smoke-001`,
    `security-smoke-002`, `code-smoke-001`, and `code-smoke-002`.
  - Golden regression fixture rows: `security-golden-001`,
    `security-golden-002`, `code-golden-001`, and `code-golden-002`.
  - Approved runtime model fixture root:
    `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
  - Runtime-only model files: TinyLlama Q2_K base GGUF
    `483116416` bytes and TinyLlama Law GGUF LoRA `9023744` bytes.
  - Historical local LoRA root:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/candidate`.
  - Historical local LoRA inventory: 30 `*adapters.safetensors` files and
    7 `adapter_config.json` files, all blocked from training by the manifest.
- Validator behavior:
  - Checks source manifest structure and required category coverage.
  - Checks every trainable raw JSONL row references a known `source_id`.
  - Rejects `trainable=true` sources with unknown-license or
    model-card-unknown permission status.
  - Ensures golden rows are manifest-listed but `trainable=false`.
  - Ensures runtime-only fixtures do not allow `train_smoke`.
  - Verifies local fixture byte sizes and hashes for repository artifacts.
  - Verifies historical LoRA inventory counts against the local experiment
    tree.
  - Runs a negative fixture proving an unknown-license trainable source fails.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_training_data_source_manifest.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the new source-manifest validator and regression
  gate validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_training_data_source_manifest.py`.
- Validation result: passed; the policy doc, schema, positive manifest,
  negative manifest, raw row source IDs, golden rows, runtime-only source
  permissions, and historical LoRA counts all validated.
- Validation command:
  `python3 -m json.tool docs/training-data-source-manifest.schema.json >/tmp/training-data-source-manifest.schema.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json >/tmp/local_source_manifest.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/invalid_trainable_unknown_license.json >/tmp/invalid_source_manifest.pretty`.
- Validation result: passed; all new JSON schema/manifest fixtures parse as
  valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, regression gate manifest, and
  whitespace checks are clean after adding the 13.1 validator.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with `validate_training_data_source_manifest.py` included.
- Validation scope note: no web scraping was performed, no fixture download was
  performed, no model file was written to the system disk, old Phase
  8.4/8.5/9.3/10.x/11.x/12.1 implementation work was not repeated, and no
  OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 13.1 Source Manifest
  and License Gate. After `TEST_AGENT_PASS`, select the next mainline
  provenance/training-pipeline task for the 2T disk-resident parameter pool.

### 2026-07-08 Test Agent Result - Source Manifest and License Gate

- Task id: 13.1 Source Manifest and License Gate.
- Test result: `TEST_AGENT_PASS`.
- Read-only verification:
  - `python3 -m py_compile` for
    `validate_training_data_source_manifest.py` and
    `validate_regression_gate.py` passed with bytecode disabled.
  - `python3 flux/tests/validate_training_data_source_manifest.py` passed.
  - `python3 -m json.tool` parsed the schema, positive manifest, and negative
    unknown-license manifest fixtures successfully.
  - `bash -n scripts/validate_2t_adapter_runtime.sh`,
    `python3 flux/tests/validate_regression_gate.py`, `git diff --check`, and
    full `scripts/validate_2t_adapter_runtime.sh` passed.
- Supplemental JSONL/manifest bijection checks confirmed 4 raw training rows
  and 4 golden rows map exactly to manifest entries, and non-training sources
  do not list training allowed uses.
- Next unblocked task: 13.2 Source-Gated Tiny Training Pack.

### 2026-07-08 Follow-up - 13.1 Progress Status Sync

- Task id: 13.1 Source Manifest and License Gate status sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
- Result: synced the progress summary with the read-only test agent result for
  13.1. The status list now marks 13.1 done, keeps 13.2 as the next Ready
  Queue item, and records the 13.1 `TEST_AGENT_PASS` result as the latest test
  agent result.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_training_data_source_manifest.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; 13.1 validator and regression gate validator
  compile without bytecode writes.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_training_data_source_manifest.py`.
- Validation result: passed; the local source manifest, policy, schema,
  positive/negative fixtures, row source IDs, runtime-only restrictions, and
  historical artifact inventory validate.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; the regression gate manifest includes
  `validate_training_data_source_manifest.py`.
- Validation command:
  `python3 -m json.tool docs/training-data-source-manifest.schema.json`,
  `python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json`,
  and `python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/invalid_trainable_unknown_license.json`.
- Validation result: passed; all 13.1 JSON schema/manifest fixtures parse.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with the 13.1 source-manifest check included.
- Next unblocked task: 13.2 Source-Gated Tiny Training Pack.

### 2026-07-08 Round - Flux C API Native Generate Backend

- Task id: 11.2 Flux C API Native Generate Backend.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/run_llamacpp_c_api_backend_comparison.py`
  - `flux/tests/validate_llamacpp_c_api_backend_adapter.py`
  - `benchmarks/c_api_backend_comparison.json`
  - `docs/2t-ai-runtime-progress.md`
- Result: switched Flux-facing `Model.generate` for
  `backend="llama.cpp-c-api"` from the Phase 10.5 CLI fallback shape to the
  native in-process llama.cpp C API generation path proven in 11.1. The
  `llama.cpp-cli` backend remains available only as a separate comparison
  backend. The C API generate response preserves the public
  `Model.generate` envelope and now records `llama_cpp_c_api` detail with
  `native_generate_enabled=true`, `fallback_backend=null`, no
  `fallback_generate`, no `llama-cli` command, native generated token IDs/text,
  first-token/generate timings, RSS/mapped MiB, cleanup order, and structured
  runtime flags.
- Benchmark result:
  - Output: `benchmarks/c_api_backend_comparison.json`.
  - Prompt: `Say ok.`
  - Both backends used the approved TinyLlama base GGUF and Law LoRA ADPT/GGUF
    fixture pair under `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
  - `llama.cpp-cli`: `use_mmap: true`, `use_mlock: false`,
    `generated_text: "Yes, the article mentions that"`,
    `first_token_ms: 222.70425`, `generate_ms: 47.694754`,
    `mapped_mib: 469.343079`, `rss_mib: 534.5625`.
  - `llama.cpp-c-api`: `native_generate_enabled: true`,
    `fallback_backend: null`, `use_mmap: true`, `use_mlock: false`,
    `n_gpu_layers: 0`, `generated_tokens: 6`,
    `generated_text: " 1 000"`, `first_token_ms: 52.671`,
    `generate_ms: 152.685`, `mapped_mib: 469.343079`,
    `rss_mib: 562.140625`.
  - `native_command_has_llama_cli: false`; detach responses for both backends
    left `attached_adapters: []`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/adpt_v1.py flux/tests/run_llamacpp_c_api_backend_comparison.py flux/tests/validate_llamacpp_c_api_backend_adapter.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated runtime helper, 11.2 runner, validator,
  and regression gate validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_backend_comparison.py --output benchmarks/c_api_backend_comparison.json --prompt "Say ok." --tokens 6 --ctx-size 128 --threads 4 --timeout 20`.
- Validation result: passed; wrote the CLI vs native C API comparison JSON
  using only the existing approved TinyLlama/Law fixture pair.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_backend_adapter.py`.
- Validation result: passed; validator confirms the C API backend has native
  generation enabled, no CLI fallback command, structured mmap/mlock/GPU flags,
  bounded generated token count, benchmark v1 records, identical empty detach
  state, and a temporary runner replay outside the repo that leaves the
  worktree status unchanged.
- Validation command:
  `before=$(mktemp /tmp/flux-11-2-status-before.XXXXXX); after=$(mktemp /tmp/flux-11-2-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; rc=$?; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; diff_rc=$?; rm -f "$before" "$after"; if [ "$rc" -ne 0 ]; then exit "$rc"; fi; exit "$diff_rc"`.
- Validation result: passed; full 2T adapter runtime gate completed and left
  tracked, untracked, and ignored worktree snapshots unchanged.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, gate manifest, and whitespace checks
  are clean.
- Validation scope note: no fixture download was performed, no model file was
  written to the system disk, old Phase 8.4/8.5/9.3/10.x/11.1 work was not
  repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 11.2. After
  `TEST_AGENT_PASS`, proceed to 11.3 Native Generation Error Matrix; keep the
  scope on the 2T disk-resident adapter runtime.

### 2026-07-08 Test Agent Result - Flux C API Native Generate Backend

- Task id: 11.2 Flux C API Native Generate Backend.
- Test result: `TEST_AGENT_PASS`.
- Read-only verification:
  - `python3 -m py_compile` for `adpt_v1.py`, the 11.2 comparison runner,
    validator, and regression gate validator passed.
  - The comparison runner was replayed with output redirected to `/dev/null`
    using prompt `Say ok.`, 6 tokens, ctx 128, and 4 threads.
  - `python3 flux/tests/validate_llamacpp_c_api_backend_adapter.py` passed,
    including its temporary runner replay and worktree status check.
  - Full `scripts/validate_2t_adapter_runtime.sh` passed with tracked,
    untracked, and ignored `git status` snapshots unchanged before/after.
  - `bash -n scripts/validate_2t_adapter_runtime.sh`,
    `python3 flux/tests/validate_regression_gate.py`, and `git diff --check`
    passed.
  - Direct `Model.open -> attach_adapter -> generate -> detach_adapter` on
    `backend="llama.cpp-c-api"` confirmed `native_generate_enabled=true`,
    `fallback_backend=null`, no `llama_cpp_cli` detail, no `llama-cli` native
    command, and empty detach state.
- Next unblocked task: 11.3 Native Generation Error Matrix.

## Round Log

Append new entries below.

### 2026-07-08 Round - ADPT Spec And Metadata Schema

- Task id: 0.1 Repo State Snapshot.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
- Baseline recorded:
  - Current smoke target: `cmake --build flux/build --target native_app_smoke`.
  - Current Flux binary: `flux/build/flux`.
  - Current Flux smoke script: `flux/tests/native_app_smoke.sh`.
  - Existing external adapter runtime: `/Volumes/Mac/2T训练ai计划/adapter-runtime`.
  - Existing external runtime packages: `audit_stable_v1.adpt`,
    `code_stable_v1.adpt`, `flux_code_candidate_v1.adpt`,
    `flux_code_candidate_v2_lr5_fast.adpt`, `game_stable_v1.adpt`,
    `writing_stable_v1.adpt`.
  - Existing external runtime binaries: `adpt_pack`, `make_adpt_fixture`,
    `mock_model_worker`, `llama_contract_worker`.
- Validation command: `git status --short`.
- Validation result: passed; worktree already had unrelated dirty/untracked
  Flux, FluxOS, and docs files, and this round did not revert them.
- Validation command: `cmake --build flux/build --target native_app_smoke`.
- Validation result: passed; target built `flux` and completed the native app
  smoke fixtures.
- Next unblocked tasks: 0.2, 0.3, 2.5, 1.3, 1.4, 3.1, 5.1.

- Task id: 1.1 ADPT v1 Binary Spec.
- Artifact paths:
  - `docs/adpt-v1.md`
  - `flux/tests/validate_adpt_v1_spec.py`
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; required fixed header offsets and alignment rules
  are present in the spec.
- Next unblocked tasks: 1.3 ADPT Fixture Builder, 1.4 ADPT Header Parser,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1.

- Task id: 1.2 Metadata JSON Schema.
- Artifact paths:
  - `docs/adpt-v1.md`
  - `docs/adpt-v1-metadata.schema.json`
  - `flux/tests/fixtures/adapters/metadata/security_stable_v1.metadata.json`
  - `flux/tests/fixtures/adapters/metadata/missing_required_adapter_id.metadata.json`
  - `flux/tests/validate_adpt_metadata_schema.py`
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; valid metadata fixture is accepted and the negative
  fixture is rejected with `missing required field: adapter_id`.
- Next unblocked tasks: 1.3 ADPT Fixture Builder, 1.4 ADPT Header Parser,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1.

### 2026-07-08 Round - ADPT Fixture Builder

- Task id: 1.3 ADPT Fixture Builder.
- Artifact paths:
  - `flux/tests/make_adpt_fixtures.py`
  - `flux/tests/validate_adpt_fixtures.py`
  - `flux/tests/validate_adpt_metadata_schema.py`
  - `flux/tests/fixtures/adapters/stable/security_stable_v1.adpt`
  - `flux/tests/fixtures/adapters/candidate/code_candidate_v1.adpt`
  - `flux/tests/fixtures/adapters/archive/flux_archive_v1.adpt`
  - `flux/tests/fixtures/adapters/metadata/security_stable_v1.metadata.json`
  - `flux/tests/fixtures/adapters/metadata/code_candidate_v1.metadata.json`
  - `flux/tests/fixtures/adapters/metadata/flux_archive_v1.metadata.json`
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; all three checked-in `.adpt` files regenerate
  byte-for-byte, have valid ADPT magic/version/header length/alignment,
  zero-filled section padding, and matching SHA-256 header checksums.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; stable security, candidate code, and archive flux
  metadata fixtures validate, and the missing `adapter_id` negative fixture is
  still rejected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 fixed header offsets and alignment rules
  remain documented.
- Next unblocked tasks: 1.4 ADPT Header Parser,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1,
  2.5 Tiered Cache Design Note.

### 2026-07-08 Round - ADPT Header Parser

- Task id: 1.4 ADPT Header Parser.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adpt_parser.py`
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict parser accepts stable security, candidate
  code, and archive flux `.adpt` fixtures, and rejects bad magic, unsupported
  version, truncated file, bad checksum, invalid metadata length, and invalid
  tensor range with deterministic errors.
- Validation command: `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_adpt_parser.py`.
- Validation result: passed; parser and validation script compile.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in `.adpt` fixtures remain
  byte-for-byte reproducible.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; valid metadata fixtures are accepted and the
  missing `adapter_id` negative fixture is rejected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 offsets and alignment rules remain
  documented.
- Next unblocked tasks: 1.5 ADPT CLI Inspect, 2.1 MMapAdapter Object,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

### 2026-07-08 Round - ADPT Inspect And MMapAdapter

- Task id: 1.5 ADPT CLI Inspect.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/adpt_inspect.py`
  - `flux/tests/validate_adpt_inspect.py`
  - `flux/tests/fixtures/adapters/expected_security_stable_v1.inspect.json`
- Validation command: `python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; CLI output for
  `security_stable_v1.adpt` matches normalized golden JSON and includes
  adapter_id, domain, base_model_id, status, rank, dtype, tensor_count,
  size_mib, and checksum_ok.
- Validation command:
  `python3 flux/tests/adpt_inspect.py flux/tests/fixtures/adapters/stable/security_stable_v1.adpt`.
- Validation result: passed; command prints deterministic sorted JSON with
  `checksum_ok: true`.
- Next unblocked tasks: 3.1 AdapterRegistry Directory Layout,
  5.1 Benchmark JSON v1, 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

- Task id: 2.1 MMapAdapter Object.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_mmap_adapter.py`
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; `MMapAdapter.open()` maps the fixture, exposes
  file descriptor, mapped size, metadata, package header/tensor metadata, closes
  through explicit close and context manager, and rejects a zero-byte adapter
  before mmap.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict parser positives and negatives still pass
  after sharing checksum logic with mmap parsing.
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/adpt_inspect.py flux/tests/validate_adpt_inspect.py flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; updated module and new scripts compile.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in ADPT fixtures remain byte-for-byte
  reproducible.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; metadata schema positives and negative fixture
  still validate as expected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 fixed offsets and alignment rules remain
  documented.
- Next unblocked tasks: 2.2 MMap Error Handling, 2.3 AdapterCache v0 LRU,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

### 2026-07-08 Round - MMap Errors And AdapterCache

- Task id: 2.2 MMap Error Handling.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_mmap_errors.py`
- Validation command: `python3 flux/tests/validate_mmap_errors.py`.
- Validation result: passed; `MMapAdapter.open()` now reports deterministic
  errors for missing files, zero-byte files, permission denied, short mappings,
  and bad adapter magic.
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; existing mmap open/inspect/close lifecycle still
  maps the stable security fixture and closes explicitly and through context
  manager use.
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_mmap_adapter.py flux/tests/validate_mmap_errors.py flux/tests/validate_adapter_cache.py`.
- Validation result: passed; updated mmap/cache modules and validation scripts
  compile.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict ADPT parser positives and negatives still
  pass after open-error wrapping.
- Next unblocked tasks: 2.3 AdapterCache v0 LRU,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

- Task id: 2.3 AdapterCache v0 LRU.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adapter_cache.py`
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; cache validates config errors, miss then hit reuse,
  deterministic max-items LRU eviction, memory-budget eviction, oversized
  adapter rejection, mapped byte accounting, and close clearing cached mmap
  adapters.
- Validation command: `python3 flux/tests/validate_mmap_errors.py`.
- Validation result: passed; mmap negative error behavior remains stable.
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; mmap lifecycle remains valid with cache support in
  the shared module.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in `.adpt` fixtures remain byte-for-byte
  reproducible.
- Validation command: `python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; ADPT inspect CLI golden JSON still matches.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; metadata positives and missing `adapter_id`
  negative fixture still validate as expected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 fixed offsets and alignment rules remain
  documented.
- Next unblocked tasks: 2.4 Memory Accounting,
  3.1 AdapterRegistry Directory Layout, 5.1 Benchmark JSON v1,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

### 2026-07-08 Round - Memory Accounting

- Task id: 2.4 Memory Accounting.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_memory_accounting.py`
- Validation command: `python3 flux/tests/validate_memory_accounting.py`.
- Validation result: passed; mmap adapters now expose logical tensor bytes and
  estimated resident control bytes, cache stats include mapped/logical/resident
  byte totals plus process RSS, and benchmark JSON fields include `mapped_mib`,
  `rss_mib`, `cache_items`, and `cache_hit`.
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_memory_accounting.py flux/tests/validate_adapter_cache.py flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; memory accounting additions and related cache/mmap
  validation scripts compile.
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; existing hit/miss/reuse/LRU/memory-budget/close
  cache behavior remains stable with the expanded stats dataclass.
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; mmap lifecycle still opens, exposes metadata and
  file descriptors, and closes cleanly.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict ADPT parser positives and negatives remain
  stable.
- Validation command: `python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; inspect CLI golden JSON still matches.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in `.adpt` fixtures remain byte-for-byte
  reproducible.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; metadata positives and missing `adapter_id`
  negative fixture still validate as expected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 fixed offsets and alignment rules remain
  documented.
- Next unblocked tasks: 3.1 AdapterRegistry Directory Layout,
  5.1 Benchmark JSON v1, 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

### 2026-07-08 Round - AdapterRegistry Directory Layout

- Task id: 3.1 AdapterRegistry Directory Layout.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adapter_registry.py`
  - `flux/tests/fixtures/adapters/stable/security_stable_v1.adpt`
  - `flux/tests/fixtures/adapters/candidate/code_candidate_v1.adpt`
  - `flux/tests/fixtures/adapters/archive/flux_archive_v1.adpt`
- Validation command: `python3 flux/tests/validate_adapter_registry.py`.
- Validation result: passed; registry scans stable/candidate/archive `.adpt`
  directories, builds deterministic entries, supports `get(adapter_id)`, and
  queries by domain, status, base_model_id, and version.
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_adapter_registry.py`.
- Validation result: passed; registry implementation and validation script
  compile.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict ADPT parser positives and negatives remain
  stable.
- Validation command: `python3 flux/tests/validate_memory_accounting.py`.
- Validation result: passed; cache/RSS benchmark fields remain valid with the
  shared module change.
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; existing LRU hit/miss/evict behavior remains
  stable.
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; mmap open/inspect/close lifecycle remains valid.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in `.adpt` fixtures remain byte-for-byte
  reproducible.
- Validation command: `python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; ADPT inspect CLI golden JSON still matches.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; valid metadata fixtures are accepted and the
  missing `adapter_id` negative fixture is rejected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 fixed offsets and alignment rules remain
  documented.
- Next unblocked tasks: 3.2 Latest Stable Selection,
  3.3 Router v0 Keyword Rules, 5.1 Benchmark JSON v1,
  5.2 Cold vs Warm Benchmark, 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

### 2026-07-08 Round - Latest Stable And Benchmark JSON

- Task id: 3.2 Latest Stable Selection.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_latest_stable.py`
- Validation command: `python3 flux/tests/validate_latest_stable.py`.
- Validation result: passed; registry selector returns only stable adapters,
  respects inclusive `valid_from` dates, excludes candidate/deprecated entries,
  and orders numeric versions so `v10` beats `v2`.
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_latest_stable.py flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; updated helper module and new validation scripts
  compile.
- Validation command: `python3 flux/tests/validate_adapter_registry.py`.
- Validation result: passed; stable/candidate/archive scan and query behavior
  remains compatible after adding optional deprecated directory support.
- Next unblocked tasks: 3.3 Router v0 Keyword Rules,
  5.2 Cold vs Warm Benchmark, 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

- Task id: 5.1 Benchmark JSON v1.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `docs/adapter-benchmark-v1.schema.json`
  - `flux/tests/validate_adapter_benchmark_json.py`
  - `flux/tests/fixtures/adapters/expected_security_stable_v1.benchmark.json`
- Validation command: `python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; benchmark schema required fields match the writer,
  golden JSON is deterministic, writer output round-trips, and missing/extra
  fields plus negative timing values are rejected.
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; LRU hit/miss/eviction and mapped byte accounting
  remain stable.
- Validation command: `python3 flux/tests/validate_memory_accounting.py`.
- Validation result: passed; cache benchmark accounting fields still include
  mapped/RSS/cache hit data.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict ADPT parser positives and negative fixtures
  still pass.
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; mmap open/inspect/close lifecycle remains valid.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in `.adpt` fixtures remain byte-for-byte
  reproducible.
- Validation command: `python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; ADPT inspect CLI golden JSON still matches.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; metadata schema positives and missing
  `adapter_id` negative fixture still validate as expected.
- Validation command: `python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT v1 fixed offsets and alignment rules remain
  documented.
- Next unblocked tasks: 5.2 Cold vs Warm Benchmark,
  3.3 Router v0 Keyword Rules, 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

### 2026-07-08 Round - Router v0 Keyword Rules

- Task id: 3.3 Router v0 Keyword Rules.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adapter_router.py`
  - `flux/tests/fixtures/adapters/expected_router_v0.json`
- Validation command: `python3 flux/tests/validate_adapter_router.py`.
- Validation result: passed; deterministic keyword router maps security, code,
  flux, and training prompts to expected adapter IDs with top-k scores and
  matched-keyword rationale, and unmatched prompts select no adapters.
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_adapter_router.py`.
- Validation result: passed; router helper and validation script compile.
- Validation command: `python3 flux/tests/validate_adapter_registry.py`.
- Validation result: passed; registry scan/query behavior remains compatible
  with router use.
- Validation command: `python3 flux/tests/validate_latest_stable.py`.
- Validation result: passed; latest stable selection still respects status,
  `valid_from`, and numeric version ordering.
- Validation command: `python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; benchmark JSON v1 writer and golden output remain
  stable.
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; LRU hit/miss/eviction and mapped byte accounting
  remain stable.
- Validation command: `python3 flux/tests/validate_memory_accounting.py`.
- Validation result: passed; mapped/RSS/cache fields remain valid.
- Validation command: `python3 flux/tests/validate_mmap_adapter.py`.
- Validation result: passed; mmap open/inspect/close lifecycle remains valid.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict parser positives and negatives remain
  stable.
- Validation command: `python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; ADPT inspect CLI golden JSON still matches.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in `.adpt` fixtures remain byte-for-byte
  reproducible.
- Validation command:
  `python3 flux/tests/validate_adpt_metadata_schema.py && python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; metadata schema fixtures and ADPT v1 spec
  guardrails remain valid.
- Next unblocked tasks: 3.4 Router v1 Task Embedding Stub,
  3.5 Routing Telemetry, 5.4 Router Benchmark,
  5.2 Cold vs Warm Benchmark, 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

### 2026-07-08 Round - Cold vs Warm Benchmark

- Task id: 5.2 Cold vs Warm Benchmark.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/adapter_cold_warm_benchmark.py`
  - `flux/tests/validate_cold_warm_benchmark.py`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/adapter_cold_warm_benchmark.py flux/tests/validate_cold_warm_benchmark.py`.
- Validation result: passed; shared benchmark helper, CLI command, and
  validation script compile.
- Validation command: `python3 flux/tests/validate_cold_warm_benchmark.py`.
- Validation result: passed; direct API and CLI both run the same adapter twice,
  first with `cache_hit: false` and then with `cache_hit: true`, and reject an
  empty prompt plus an undersized cache budget.
- Validation command:
  `python3 flux/tests/adapter_cold_warm_benchmark.py flux/tests/fixtures/adapters/stable/security_stable_v1.adpt --prompt 'Explain safe password hashing.' --backend mock-adapter-runtime`.
- Validation result: passed; command prints two benchmark JSON v1 records for
  `security_stable_v1`, with cold `mmap_ms` equal to lookup time and warm
  `mmap_ms: 0.0`.
- Validation command: `python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; benchmark JSON v1 schema and single-record golden
  writer remain stable.
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; LRU hit/miss/evict accounting remains stable.
- Validation command: `python3 flux/tests/validate_memory_accounting.py`.
- Validation result: passed; mapped/RSS/cache accounting remains valid.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict ADPT parser positives and negatives remain
  stable.
- Next unblocked tasks: 3.4 Router v1 Task Embedding Stub,
  3.5 Routing Telemetry, 5.4 Router Benchmark,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

### 2026-07-08 Round - Router v1 Task Embedding Stub

- Task id: 3.4 Router v1 Task Embedding Stub.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adapter_embedding_router.py`
  - `flux/tests/fixtures/adapters/expected_router_v1_embedding.json`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_adapter_embedding_router.py`.
- Validation result: passed; shared ADPT helper and Router v1 embedding
  validation script compile.
- Validation command: `python3 flux/tests/validate_adapter_embedding_router.py`.
- Validation result: passed; `TaskEmbeddingBackend`, deterministic
  `FakeTaskEmbeddingBackend`, and `EmbeddingRouter` route security, code, flux,
  and training prompts to stable golden top-k adapter IDs with backend,
  similarity, and matched-term rationale, while unmatched prompts select no
  adapters and invalid inputs fail deterministically.
- Validation command: `python3 flux/tests/validate_adapter_router.py`.
- Validation result: passed; Router v0 keyword golden remains stable after
  adding the v1 embedding stub.
- Validation command:
  `python3 flux/tests/validate_adapter_registry.py && python3 flux/tests/validate_latest_stable.py`.
- Validation result: passed; registry scan/query and latest stable selection
  remain compatible with Router v1 use.
- Validation command:
  `python3 flux/tests/validate_adapter_benchmark_json.py && python3 flux/tests/validate_cold_warm_benchmark.py && python3 flux/tests/validate_adapter_cache.py && python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; benchmark JSON, cold/warm cache benchmark, LRU
  cache accounting, and strict ADPT parser regressions remain green.
- Next unblocked tasks: 3.5 Routing Telemetry, 5.4 Router Benchmark,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

### 2026-07-08 Round - Routing Telemetry

- Task id: 3.5 Routing Telemetry.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `docs/adapter-routing-telemetry-v1.schema.json`
  - `flux/tests/validate_routing_telemetry.py`
  - `flux/tests/fixtures/adapters/expected_security_routing_telemetry.jsonl`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_routing_telemetry.py`.
- Validation result: passed; shared ADPT helper and routing telemetry
  validation script compile.
- Validation command: `python3 flux/tests/validate_routing_telemetry.py`.
- Validation result: passed; generated JSONL event matches the deterministic
  golden fixture, schema required fields match the writer, JSONL file output is
  stable, and missing fields, extra fields, negative latency, selected adapters
  without `cache_hit`, and missing cache-hit state are rejected.
- Validation command: `python3 flux/tests/validate_adapter_embedding_router.py`.
- Validation result: passed; Router v1 embedding golden remains stable.
- Validation command: `python3 flux/tests/validate_adapter_router.py`.
- Validation result: passed; Router v0 keyword golden remains stable.
- Validation command: `python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; cache hit/miss/LRU accounting remains stable.
- Validation command: `python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; benchmark JSON v1 writer remains stable.
- Validation command: `python3 flux/tests/validate_cold_warm_benchmark.py`.
- Validation result: passed; cold miss then warm hit behavior remains stable.
- Validation command: `python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; strict ADPT parser positive and negative fixtures
  remain stable.
- Next unblocked tasks: 5.4 Router Benchmark,
  2.5 Tiered Cache Design Note, 0.2 Resource Budget Check,
  0.3 Objective Guardrail.

### 2026-07-08 Round - Router Benchmark

- Task id: 5.4 Router Benchmark.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/adapter_router_benchmark.py`
  - `flux/tests/validate_router_benchmark.py`
  - `flux/tests/fixtures/adapters/router_benchmark_prompts.json`
  - `flux/tests/fixtures/adapters/expected_router_benchmark_selected.json`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/adapter_router_benchmark.py flux/tests/validate_router_benchmark.py`.
- Validation result: passed; shared helper, router benchmark CLI, and
  validation script compile.
- Validation command: `python3 flux/tests/validate_router_benchmark.py`.
- Validation result: passed; direct API and CLI both run the prompt set through
  Router v1 embedding stub, `AdapterRegistry`, `AdapterCache`, routing
  telemetry, and benchmark JSON writers; golden selected adapters are
  `security_stable_v1`, `code_candidate_v1`, `flux_archive_v1`,
  `training_stable_v1`, then warm `security_stable_v1`, with the final
  security lookup reported as a cache hit.
- Validation command:
  `python3 flux/tests/validate_adapter_embedding_router.py && python3 flux/tests/validate_adapter_router.py && python3 flux/tests/validate_routing_telemetry.py && python3 flux/tests/validate_cold_warm_benchmark.py`.
- Validation result: passed; Router v1, Router v0, routing telemetry, and
  cold/warm benchmark behavior remain stable.
- Validation command:
  `python3 flux/tests/validate_adapter_cache.py && python3 flux/tests/validate_adapter_benchmark_json.py && python3 flux/tests/validate_adapter_registry.py && python3 flux/tests/validate_latest_stable.py`.
- Validation result: passed; cache, benchmark JSON, registry scan/query, and
  latest stable selector remain stable.
- Validation command:
  `python3 flux/tests/validate_adpt_parser.py && python3 flux/tests/validate_mmap_adapter.py && python3 flux/tests/validate_adpt_fixtures.py && python3 flux/tests/validate_adpt_metadata_schema.py && python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT parser, mmap lifecycle, fixture
  reproducibility, metadata schema, and ADPT v1 spec guardrails remain stable.
- Next unblocked tasks: 2.5 Tiered Cache Design Note,
  0.2 Resource Budget Check, 0.3 Objective Guardrail.

### 2026-07-08 Round - Resource Budget And Cache Tiers

- Task id: 0.2 Resource Budget Check.
- Artifact paths:
  - `scripts/check_resource_budget.sh`
  - `flux/tests/validate_resource_budget_check.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `bash -n scripts/check_resource_budget.sh`.
- Validation result: passed; resource preflight script has valid shell syntax.
- Validation command: `bash scripts/check_resource_budget.sh $$`.
- Validation result: passed; script printed `/Volumes/Mac`,
  `/System/Volumes/Data`, current-process RSS, memory pressure, swap usage, and
  page cache sections. Current environment reported swap usage as
  `status=unavailable`, but the preflight label and command path are stable.
- Validation command: `python3 flux/tests/validate_resource_budget_check.py`.
- Validation result: passed; validator runs the script and checks the required
  disk, RSS, memory pressure, swap usage, and page cache output anchors.
- Next unblocked tasks: 0.3 Objective Guardrail, 4.1 Runtime API Contract,
  4.4 Adapter Format Bridge, 5.3 Cache Pressure Benchmark.

- Task id: 2.5 Tiered Cache Design Note.
- Artifact paths:
  - `docs/adapter-cache.md`
  - `flux/tests/validate_adapter_cache_design.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `python3 flux/tests/validate_adapter_cache_design.py`.
- Validation result: passed; design note includes GPU/Metal hot,
  RAM/page-cache warm, SSD mmap cold tiers, eviction cost model inputs,
  Chameleon/S-LoRA/FASTLIBRA influence, explicit v1 non-goals, and the
  resource preflight command.
- Validation command:
  `python3 -m py_compile flux/tests/validate_resource_budget_check.py flux/tests/validate_adapter_cache_design.py`.
- Validation result: passed; new validators compile.
- Validation command:
  `python3 flux/tests/validate_adapter_cache.py && python3 flux/tests/validate_memory_accounting.py && python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; LRU cache behavior, mapped/logical/RSS
  accounting, and benchmark JSON v1 remain stable.
- Validation command:
  `python3 flux/tests/validate_router_benchmark.py && python3 flux/tests/validate_adapter_embedding_router.py && python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; router benchmark, Router v1 embedding stub, and
  strict ADPT parser regressions remain green.
- Next unblocked tasks: 0.3 Objective Guardrail,
  4.1 Runtime API Contract, 4.4 Adapter Format Bridge,
  5.3 Cache Pressure Benchmark.

### 2026-07-08 Round - Runtime API Contract

- Task id: 4.1 Runtime API Contract.
- Artifact paths:
  - `docs/adapter-runtime-api-contract.md`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_runtime_api_contract.py`
  - `flux/tests/fixtures/adapters/expected_runtime_llamacpp_unavailable.json`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; runtime contract stubs and validator compile.
- Validation command: `python3 flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; contract doc includes the required API surface,
  default `llama.cpp` open returns the golden `backend_unavailable` structured
  error, mock backend attach/generate/detach works against the mmap ADPT
  fixture, and runtime error negative cases are rejected.
- Validation command:
  `python3 flux/tests/validate_adpt_parser.py && python3 flux/tests/validate_mmap_adapter.py && python3 flux/tests/validate_adapter_cache.py`.
- Validation result: passed; strict ADPT parsing, mmap lifecycle, and LRU cache
  behavior remain green after adding runtime handles.
- Validation command:
  `python3 flux/tests/validate_adapter_benchmark_json.py && python3 flux/tests/validate_cold_warm_benchmark.py && python3 flux/tests/validate_router_benchmark.py`.
- Validation result: passed; benchmark JSON, cold/warm cache benchmark, and
  router benchmark remain compatible with the expanded shared module.
- Validation command:
  `python3 flux/tests/validate_adapter_embedding_router.py && python3 flux/tests/validate_routing_telemetry.py`.
- Validation result: passed; Router v1 embedding stub and routing telemetry
  remain stable.
- Validation command:
  `python3 flux/tests/validate_adpt_fixtures.py && python3 flux/tests/validate_adpt_metadata_schema.py && python3 flux/tests/validate_adpt_v1_spec.py`.
- Validation result: passed; ADPT fixtures are byte-for-byte reproducible,
  metadata schema validation remains stable, and the ADPT v1 spec guardrail
  still passes.
- Next unblocked tasks: 0.3 Objective Guardrail,
  4.2 C ABI Boundary, 4.3 llama.cpp LoRA Attach Prototype with explicit mock
  backend marker, 4.4 Adapter Format Bridge, 5.3 Cache Pressure Benchmark,
  5.5 Regression Gate.

### 2026-07-08 Round - C ABI And Cache Pressure

- Task id: 4.2 C ABI Boundary.
- Artifact paths:
  - `flux/runtime/adapter_runtime_c_api.h`
  - `flux/runtime/adapter_runtime_worker.c`
  - `flux/tests/validate_adapter_runtime_c_abi.py`
  - `flux/CMakeLists.txt`
  - `docs/adapter-runtime-api-contract.md`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/adapter_cache_pressure_benchmark.py flux/tests/validate_cache_pressure_benchmark.py flux/tests/validate_adapter_runtime_c_abi.py`.
- Validation result: passed; updated Python harness and new validation scripts
  compile.
- Validation command: `python3 flux/tests/validate_adapter_runtime_c_abi.py`.
- Validation result: passed; C ABI header exposes opaque model/adapter handles,
  open/attach/detach/generate/close request and response structs, worker source
  compiles with `cc -std=c11 -Wall -Wextra -Werror`, links, and `abi-smoke`
  emits mock-backend generation JSON.
- Validation command: `cmake -S flux -B flux/build`.
- Validation result: passed; existing build directory regenerated with the
  `adapter_runtime_worker` target.
- Validation command: `cmake --build flux/build --target adapter_runtime_worker`.
- Validation result: passed; worker target compiled and linked.
- Validation command: `./flux/build/adapter_runtime_worker abi-smoke`.
- Validation result: passed; worker printed mock C ABI generation JSON with
  `backend: mock-adapter-runtime` and attached `security_stable_v1`.
- Validation command: `python3 flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; existing Python runtime contract remains
  compatible with the C ABI boundary documentation.
- Next unblocked tasks: 0.3 Objective Guardrail,
  4.3 llama.cpp LoRA Attach Prototype with explicit mock backend marker,
  4.4 Adapter Format Bridge, 5.5 Regression Gate.

- Task id: 5.3 Cache Pressure Benchmark.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/adapter_cache_pressure_benchmark.py`
  - `flux/tests/validate_cache_pressure_benchmark.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `python3 flux/tests/validate_cache_pressure_benchmark.py`.
- Validation result: passed; direct API and CLI load the sequence
  `security_stable_v1`, `code_candidate_v1`, warm `security_stable_v1`, then
  `flux_archive_v1`, emit an eviction event for `code_candidate_v1`, and finish
  with `security_stable_v1` plus `flux_archive_v1` inside both max-items and
  max-memory budgets.
- Validation command:
  `python3 flux/tests/validate_adapter_cache.py && python3 flux/tests/validate_cold_warm_benchmark.py && python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; LRU cache behavior, cold/warm benchmark, and
  benchmark JSON v1 remain stable after adding pressure benchmark output.
- Validation command:
  `python3 flux/tests/validate_router_benchmark.py && python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; router benchmark integration and strict ADPT parser
  regressions remain green.
- Next unblocked tasks: 0.3 Objective Guardrail,
  4.3 llama.cpp LoRA Attach Prototype with explicit mock backend marker,
  4.4 Adapter Format Bridge, 5.5 Regression Gate.

### 2026-07-08 Round - Objective Guardrail And Regression Gate

- Task id: 0.3 Objective Guardrail.
- Artifact paths:
  - `/Users/rsnew/scripts/codex-auto-continue.sh`
  - `flux/tests/validate_objective_guardrail.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `bash -n /Users/rsnew/scripts/codex-auto-continue.sh`.
- Validation result: passed; auto-continue shell syntax remains valid.
- Validation command:
  `python3 -m py_compile flux/tests/validate_objective_guardrail.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new guardrail and regression validators compile.
- Validation command: `python3 flux/tests/validate_objective_guardrail.py`.
- Validation result: passed; default builder prompt points at the 2T runtime
  goal, task breakdown, progress file, Ready Queue, disk-resident mmap adapter
  objective, and `AUTO_CONTINUE_DONE`; Telegram summary now says
  `2T adapter runtime builder round` and does not identify the main objective
  as a Flux app.
- Next unblocked tasks: 4.3 llama.cpp LoRA Attach Prototype with explicit mock
  backend marker, 4.4 Adapter Format Bridge.

- Task id: 5.5 Regression Gate.
- Artifact paths:
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate is executable, has valid shell
  syntax, identifies the 2T adapter runtime, and includes parser,
  registry/router, cache/accounting, runtime contract/C ABI, and benchmark
  schema/benchmark checks.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full gate ran ADPT parser, mmap errors/lifecycle,
  AdapterCache and memory accounting, AdapterRegistry/latest stable,
  Router v0/v1, routing telemetry, benchmark JSON, cold/warm benchmark, cache
  pressure benchmark, router benchmark, runtime API contract, and C ABI
  validation successfully.
- Next unblocked tasks: 4.3 llama.cpp LoRA Attach Prototype with explicit mock
  backend marker, 4.4 Adapter Format Bridge.

### 2026-07-08 Round - LoRA Prototype And ADPT Bridge

- Task id: 4.3 llama.cpp LoRA Attach Prototype.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/llamacpp_lora_attach_prototype.py`
  - `flux/tests/validate_llamacpp_lora_attach_prototype.py`
  - `docs/adapter-runtime-api-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/llamacpp_lora_attach_prototype.py flux/tests/validate_adapter_format_bridge.py flux/tests/validate_llamacpp_lora_attach_prototype.py flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; shared runtime module, LoRA prototype CLI, bridge
  validator, LoRA validator, and runtime contract validator compile.
- Validation command: `python3 flux/tests/validate_llamacpp_lora_attach_prototype.py`.
- Validation result: passed; mock llama.cpp LoRA prototype runs
  attach/generate/detach, preserves `external_gguf_lora` bridge metadata in
  lifecycle JSON, emits benchmark JSON with `backend: mock-adapter-runtime`,
  and keeps real `llama.cpp` unavailable with a structured
  `backend_unavailable` error.
- Validation command: `python3 flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; existing runtime API contract remains compatible
  after attached adapters gained optional `runtime_bridge` metadata.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime regression gate includes
  the new LoRA prototype validation and remains green.
- Next unblocked tasks: 4.5 Multi-Adapter Attach v0, 6.1 Dataset Layout.

- Task id: 4.4 Adapter Format Bridge.
- Artifact paths:
  - `docs/adapter-format-bridge.md`
  - `docs/adpt-v1.md`
  - `docs/adpt-v1-metadata.schema.json`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/make_adpt_fixtures.py`
  - `flux/tests/validate_adapter_format_bridge.py`
  - `flux/tests/fixtures/adapters/stable/security_stable_v1.adpt`
  - `flux/tests/fixtures/adapters/metadata/security_stable_v1.metadata.json`
  - `flux/tests/fixtures/adapters/expected_security_stable_v1.inspect.json`
  - `flux/tests/fixtures/adapters/expected_security_stable_v1.benchmark.json`
  - `flux/tests/fixtures/adapters/expected_security_routing_telemetry.jsonl`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `python3 flux/tests/validate_adapter_format_bridge.py`.
- Validation result: passed; bridge doc, metadata schema, security fixture
  `runtime_bridge`, runtime attach/generate bridge preservation, invalid bridge
  rejection, and prototype CLI acceptance all validate.
- Validation command:
  `python3 flux/tests/validate_adpt_fixtures.py && python3 flux/tests/validate_adpt_metadata_schema.py && python3 flux/tests/validate_adpt_inspect.py`.
- Validation result: passed; regenerated ADPT fixtures are byte-for-byte
  reproducible, metadata fixtures validate against the expanded schema, and
  inspect golden JSON matches the larger security fixture.
- Validation command:
  `python3 flux/tests/validate_adapter_benchmark_json.py && python3 flux/tests/validate_routing_telemetry.py`.
- Validation result: passed; benchmark and routing telemetry goldens were
  updated for the new security fixture mapped size.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full regression gate covers parser, mmap/cache,
  registry/router, telemetry, benchmark, runtime contract, C ABI, format
  bridge, and LoRA prototype checks.
- Next unblocked tasks: 4.5 Multi-Adapter Attach v0, 6.1 Dataset Layout.

### 2026-07-08 Round - Multi-Adapter Attach And Dataset Layout

- Task id: 4.5 Multi-Adapter Attach v0.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_multi_adapter_attach.py`
  - `flux/runtime/adapter_runtime_worker.c`
  - `flux/tests/validate_adapter_runtime_c_abi.py`
  - `docs/adapter-runtime-api-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_multi_adapter_attach.py flux/tests/validate_adapter_runtime_c_abi.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated runtime contract helpers and validation
  scripts compile.
- Validation command: `python3 flux/tests/validate_multi_adapter_attach.py`.
- Validation result: passed; mock runtime attaches two adapters with individual
  scales, lifecycle/generate JSON lists both adapters, reattach updates scale
  and order, third distinct adapter returns `adapter_limit_exceeded`, and
  incompatible base/dtype adapters return `incompatible_adapter`.
- Validation command: `python3 flux/tests/validate_adapter_runtime_c_abi.py`.
- Validation result: passed; C ABI mock worker compiles with
  `cc -std=c11 -Wall -Wextra -Werror`, emits runtime generate JSON with both
  `security_stable_v1` and `code_candidate_v1`, and passes the shared runtime
  response validator.
- Validation command: `cmake --build flux/build --target adapter_runtime_worker`.
- Validation result: passed; CMake worker target rebuilt successfully.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime regression gate includes
  multi-adapter attach validation and remains green.
- Next unblocked tasks: 6.1 Dataset Layout, 6.2 Candidate Training Contract.

- Task id: 6.1 Dataset Layout.
- Artifact paths:
  - `docs/training-pipeline-dataset-layout.md`
  - `flux/tests/validate_training_dataset_layout.py`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/data/domains/security/raw/security_smoke.jsonl`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/data/domains/code/raw/code_smoke.jsonl`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/golden/security/security_golden.jsonl`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/golden/code/code_golden.jsonl`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/security/run_config.json`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/code/run_config.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/validate_training_dataset_layout.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; dataset layout validator and regression gate
  validator compile.
- Validation command: `python3 flux/tests/validate_training_dataset_layout.py`.
- Validation result: passed; training fixture root contains required
  `data/domains/<domain>/raw`, `golden/<domain>`, and
  `runs/<date>/<domain>` directories for security/code, JSONL fixtures have
  required fields, and run configs resolve to the checked-in raw/golden files.
- Validation command: `python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate now requires the training dataset
  layout check.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full gate covers parser, mmap/cache,
  registry/router, telemetry, benchmark, runtime contract, C ABI, format
  bridge, LoRA prototype, multi-adapter attach, and training dataset layout.
- Next unblocked tasks: 6.2 Candidate Training Contract.

### 2026-07-08 Round - Candidate Training Contract

- Task id: 6.2 Candidate Training Contract.
- Artifact paths:
  - `docs/candidate-training-contract.md`
  - `docs/candidate_manifest.schema.json`
  - `flux/tests/validate_candidate_training_manifest.py`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/security/candidate_manifest.json`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/code/candidate_manifest.json`
  - `flux/tests/fixtures/training_pipeline/candidate_contract/missing_dataset_hash.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/validate_candidate_training_manifest.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; candidate manifest validator and regression gate
  validator compile.
- Validation command: `python3 flux/tests/validate_candidate_training_manifest.py`.
- Validation result: passed; schema required fields match the contract,
  security/code run manifests validate base model, dataset hashes, rank, dtype,
  train/eval config, output artifact, file hashes, and JSONL counts, and the
  missing `dataset_hash` negative fixture is rejected.
- Validation command: `python3 flux/tests/validate_training_dataset_layout.py`.
- Validation result: passed; dataset layout fixture remains valid with
  `candidate_manifest.json` files beside `run_config.json`.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate syntax is valid and now requires
  the candidate training manifest check.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate covers parser,
  mmap/cache, registry/router, telemetry, benchmark, runtime contract, C ABI,
  format bridge, LoRA prototype, multi-adapter attach, dataset layout, and
  candidate training manifest validation.
- Next unblocked tasks: 6.3 Convert Candidate To ADPT.

### 2026-07-08 Round - Convert Candidate To ADPT

- Task id: 6.3 Convert Candidate To ADPT.
- Artifact paths:
  - `flux/tests/candidate_to_adpt.py`
  - `flux/tests/validate_candidate_to_adpt.py`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/security/candidate_output/candidate.adpt`
  - `flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/code/candidate_output/candidate.adpt`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/candidate_to_adpt.py flux/tests/validate_candidate_to_adpt.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; converter CLI, conversion validator, and
  regression gate validator compile.
- Validation command:
  `python3 flux/tests/candidate_to_adpt.py flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/security/candidate_manifest.json`.
- Validation result: passed; wrote
  `security/candidate_output/candidate.adpt` with adapter id
  `security_candidate_2026-07-08_smoke`, size 1152 bytes, and SHA-256
  `3e299efc02b8fcdcd341d2aafaff8c363302f75722be9f7908d6792680aa2f3b`.
- Validation command:
  `python3 flux/tests/candidate_to_adpt.py flux/tests/fixtures/training_pipeline/dataset_layout/runs/2026-07-08/code/candidate_manifest.json`.
- Validation result: passed; wrote `code/candidate_output/candidate.adpt`
  with adapter id `code_candidate_2026-07-08_smoke`, size 1152 bytes, and
  SHA-256
  `8d9d98e73edab464028a48167d2952be1833941fa11e76e5cbdc584c9e82de06`.
- Validation command: `python3 flux/tests/validate_candidate_to_adpt.py`.
- Validation result: passed; validator regenerates both converted candidates in
  a temp directory, compares bytes with checked-in fixtures, parses the ADPT
  packages, checks manifest-derived metadata and dummy tensor records, scans
  them through a temp candidate registry, and rejects the missing
  `dataset_hash` negative manifest.
- Validation command:
  `python3 flux/tests/validate_candidate_training_manifest.py && python3 flux/tests/validate_training_dataset_layout.py && python3 flux/tests/validate_adpt_parser.py`.
- Validation result: passed; candidate manifest contract, dataset layout, and
  existing strict ADPT parser fixtures remain green.
- Validation command: `python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate now requires
  `validate_candidate_to_adpt.py`.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate covers parser,
  mmap/cache, registry/router, telemetry, benchmark, runtime contract, C ABI,
  format bridge, LoRA prototype, multi-adapter attach, dataset layout,
  candidate training manifest validation, and candidate-to-ADPT conversion.
- Next unblocked tasks: 6.4 Golden Regression.

### 2026-07-08 Round - Golden Regression

- Task id: 6.4 Golden Regression.
- Artifact paths:
  - `docs/golden-regression-contract.md`
  - `docs/golden_regression_report.schema.json`
  - `flux/tests/golden_regression.py`
  - `flux/tests/validate_golden_regression.py`
  - `flux/tests/fixtures/training_pipeline/golden_regression/expected_security_pass_report.json`
  - `flux/tests/fixtures/training_pipeline/golden_regression/expected_security_fail_report.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/golden_regression.py flux/tests/validate_golden_regression.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; golden regression CLI, validator, and regression
  gate validator compile.
- Validation command: `python3 flux/tests/validate_golden_regression.py`.
- Validation result: passed; schema/doc checks, pass/fail report fixtures,
  CLI JSON output, blocked-promotion exit code, and invalid report handling all
  validate.
- Validation command: `python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate now requires
  `validate_golden_regression.py`.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate covers parser,
  mmap/cache, registry/router, telemetry, benchmark, runtime contract, C ABI,
  format bridge, LoRA prototype, multi-adapter attach, dataset layout,
  candidate training manifest validation, candidate-to-ADPT conversion, and
  golden regression.
- Next unblocked tasks: 6.5 Promote Stable.

### 2026-07-08 Round - Promote Stable

- Task id: 6.5 Promote Stable.
- Artifact paths:
  - `flux/tests/promote_stable.py`
  - `flux/tests/validate_promote_stable.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/promote_stable.py flux/tests/validate_promote_stable.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; promotion CLI, validator, and regression gate
  validator compile.
- Validation command: `python3 flux/tests/validate_promote_stable.py`.
- Validation result: passed; validator promotes a passing security candidate in
  a temp registry, rewrites candidate metadata to `stable`, archives the
  previous stable as `archive`, writes `supersedes: ["security_stable_v1"]`,
  verifies `AdapterRegistry.latest_stable()` switches to the promoted
  candidate, checks CLI summary output, rejects blocked reports with exit code
  2, and confirms blocked promotion does not mutate registry files.
- Validation command:
  `python3 flux/tests/validate_golden_regression.py && python3 flux/tests/validate_adapter_registry.py && python3 flux/tests/validate_latest_stable.py && python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; golden regression reports, registry scan/query,
  latest stable selection, and regression gate manifest remain compatible with
  stable promotion.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate now includes stable
  promotion in addition to parser, mmap/cache, registry/router, telemetry,
  benchmark, runtime contract, C ABI, format bridge, LoRA prototype,
  multi-adapter attach, dataset layout, candidate manifest, candidate-to-ADPT,
  and golden regression checks.
- Next unblocked tasks: 7.1 SSD Layout Optimization,
  7.2 Prefetch Hints, 7.3 Adapter-Aware Scheduling. llama.cpp real LoRA attach
  remains blocked until a local base GGUF and real LoRA adapter fixture are
  available.

### 2026-07-08 Round - SSD Layout Optimization

- Task id: 7.1 SSD Layout Optimization.
- Artifact paths:
  - `docs/adpt-ssd-layout.md`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/adapter_ssd_layout.py`
  - `flux/tests/validate_adpt_ssd_layout.py`
  - `flux/tests/fixtures/adapters/expected_security_ssd_layout.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/adapter_ssd_layout.py flux/tests/validate_adpt_ssd_layout.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated shared helper, SSD layout CLI, validation
  script, and regression gate validator compile.
- Validation command: `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid after
  adding the SSD layout check.
- Validation command: `python3 flux/tests/validate_adpt_ssd_layout.py`.
- Validation result: passed; security fixture matches golden no-op locality
  report, temporary fragmented ADPT reduces `random_reads` from 2 to 1 and
  lowers `estimated_cold_load_ms`, CLI single/multi-adapter JSON output
  validates, malformed reports are rejected, and the design doc has required
  report/repack fields.
- Validation command: `python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest now requires
  `validate_adpt_ssd_layout.py`.
- Validation command:
  `python3 flux/tests/adapter_ssd_layout.py flux/tests/fixtures/adapters/stable/security_stable_v1.adpt`.
- Validation result: passed; CLI prints deterministic SSD layout JSON for
  `security_stable_v1` with one current/proposed read window and
  `needs_repack: false`.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate includes SSD layout
  optimization validation along with parser, mmap/cache, registry/router,
  telemetry, benchmark, runtime contract, C ABI, format bridge, LoRA prototype,
  multi-adapter attach, dataset layout, candidate manifest, candidate-to-ADPT,
  golden regression, and stable promotion checks.
- Next unblocked tasks: 7.2 Prefetch Hints, 7.3 Adapter-Aware Scheduling.
  llama.cpp real LoRA attach remains blocked until a local base GGUF and real
  LoRA adapter fixture are available.

### 2026-07-08 Round - Prefetch Hints

- Task id: 7.2 Prefetch Hints.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adpt_prefetch_hints.py`
  - `docs/adpt-v1.md`
  - `docs/adpt-v1-metadata.schema.json`
  - `docs/adapter-benchmark-v1.schema.json`
  - `flux/tests/validate_adapter_benchmark_json.py`
  - `flux/tests/validate_cold_warm_benchmark.py`
  - `flux/tests/fixtures/adapters/expected_security_stable_v1.benchmark.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_adpt_prefetch_hints.py flux/tests/validate_adapter_benchmark_json.py flux/tests/validate_cold_warm_benchmark.py`.
- Validation result: passed; shared ADPT harness, prefetch validator, benchmark
  validator, and cold/warm benchmark validator compile.
- Validation command:
  `python3 flux/tests/validate_adpt_prefetch_hints.py`.
- Validation result: passed; parser exposes derived tensor-index prefetch
  ranges, explicit metadata `prefetch.ranges` are accepted, out-of-range
  hints are rejected, mmap/cache miss prefetch accounting is recorded, warm
  cache hits do not prefetch again, and benchmark JSON includes
  `prefetch_bytes` plus `prefetch_ms`.
- Validation command:
  `python3 flux/tests/validate_adapter_benchmark_json.py && python3 flux/tests/validate_cold_warm_benchmark.py && python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; benchmark schema/golden output, cold-vs-warm
  prefetch accounting, and metadata schema fixtures remain valid.
- Validation command:
  `python3 flux/tests/validate_regression_gate.py && bash -n scripts/validate_2t_adapter_runtime.sh && python3 flux/tests/validate_router_benchmark.py && python3 flux/tests/validate_cache_pressure_benchmark.py`.
- Validation result: passed; regression gate manifest and shell syntax include
  the prefetch validator, and router/cache pressure benchmarks remain
  compatible with the expanded benchmark JSON fields.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate covers parser,
  mmap/cache, registry/router, telemetry, benchmark JSON, cold/warm benchmark,
  cache pressure, router benchmark, SSD layout, prefetch hints, runtime
  contract, C ABI, format bridge, LoRA prototype, multi-adapter attach,
  dataset layout, candidate manifest, candidate-to-ADPT, golden regression,
  and stable promotion checks.
- Next unblocked tasks: 7.3 Adapter-Aware Scheduling. llama.cpp real LoRA
  attach remains blocked until a local base GGUF and real LoRA adapter fixture
  are available.

### 2026-07-08 Round - Adapter-Aware Scheduling

- Task id: 7.3 Adapter-Aware Scheduling.
- Artifact paths:
  - `docs/adapter-aware-scheduling.md`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/adapter_aware_scheduler.py`
  - `flux/tests/validate_adapter_aware_scheduler.py`
  - `flux/tests/fixtures/adapters/expected_adapter_aware_scheduler_metrics.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/adapter_aware_scheduler.py flux/tests/validate_adapter_aware_scheduler.py`.
- Validation result: passed; scheduler shared helpers, CLI, and validator
  compile.
- Validation command: `python3 flux/tests/validate_adapter_aware_scheduler.py`.
- Validation result: passed; direct API and CLI produce deterministic FIFO vs
  adapter-aware scheduler JSON, golden metrics match, custom workload loading
  works, invalid cache/cold-load inputs are rejected, and the synthetic
  workload lowers P95/P99 wait from `911.0ms` to `366.0ms`.
- Validation command:
  `python3 flux/tests/validate_regression_gate.py && bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate manifest and shell syntax include
  the adapter-aware scheduler validator.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate covers parser,
  mmap/cache, registry/router, telemetry, benchmark JSON, cold/warm benchmark,
  cache pressure, router benchmark, SSD layout, prefetch hints,
  adapter-aware scheduling, runtime contract, C ABI, format bridge, LoRA
  prototype, multi-adapter attach, dataset layout, candidate manifest,
  candidate-to-ADPT, golden regression, and stable promotion checks.
- Next unblocked tasks: 7.4 KV Cache Integration, 7.5 Hot/Cold Expert Tiering.
  llama.cpp real LoRA attach remains blocked until a local base GGUF and real
  LoRA adapter fixture are available.

### 2026-07-08 Round - KV Cache And Expert Tiering

- Task id: 7.4 KV Cache Integration.
- Artifact paths:
  - `docs/adapter-kv-cache.md`
  - `docs/adapter-benchmark-v1.schema.json`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_adapter_benchmark_json.py`
  - `flux/tests/validate_adapter_kv_cache.py`
  - `flux/tests/fixtures/adapters/expected_security_stable_v1.benchmark.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/validate_adapter_benchmark_json.py flux/tests/validate_adapter_kv_cache.py flux/tests/validate_hot_cold_expert_tiering.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated ADPT benchmark helpers and new KV/expert
  validators compile.
- Validation command: `python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; benchmark schema required fields match the writer,
  golden JSON includes default KV zero fields, explicit KV reuse records
  preserve `kv_cache_bytes`, `kv_reuse_hit`, and `kv_reuse_tokens`, and
  invalid KV values are rejected.
- Validation command: `python3 flux/tests/validate_adapter_kv_cache.py`.
- Validation result: passed; KV cache design doc includes the required
  adapter/KV separation, PagedAttention/SGLang/FASTLIBRA anchors, and
  benchmark schema can represent KV bytes plus reuse hit state.
- Validation command:
  `python3 flux/tests/validate_adpt_prefetch_hints.py && python3 flux/tests/validate_cold_warm_benchmark.py && python3 flux/tests/validate_router_benchmark.py`.
- Validation result: passed; prefetch accounting, cold/warm benchmark, and
  router benchmark remain compatible with the expanded benchmark JSON fields.
- Next unblocked tasks: 7.5 Hot/Cold Expert Tiering; llama.cpp real LoRA
  attach remains blocked until a local base GGUF and real LoRA adapter fixture
  are available.

- Task id: 7.5 Hot/Cold Expert Tiering.
- Artifact paths:
  - `docs/hot-cold-expert-tiering.md`
  - `flux/tests/validate_hot_cold_expert_tiering.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `python3 flux/tests/validate_hot_cold_expert_tiering.py`.
- Validation result: passed; design note includes PowerInfer/MoE-Infinity
  influence, hot expert residency, cold expert offload, cost-model inputs, and
  the no-implementation-until-adapter-v1-stable guardrail.
- Validation command:
  `python3 flux/tests/validate_regression_gate.py && bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate manifest and shell syntax include
  the KV cache and hot/cold expert tiering validators.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate covers parser,
  mmap/cache, registry/router, telemetry, benchmark JSON, cold/warm benchmark,
  cache pressure, router benchmark, SSD layout, prefetch hints,
  adapter-aware scheduling, KV cache telemetry, hot/cold expert tiering,
  runtime contract, C ABI, format bridge, LoRA prototype, multi-adapter
  attach, dataset layout, candidate manifest, candidate-to-ADPT, golden
  regression, and stable promotion checks.
- Next unblocked tasks: None. llama.cpp real LoRA attach remains blocked until
  a local base GGUF and real LoRA adapter fixture are available.

### 2026-07-08 Round - Real llama.cpp Artifact Unblock Prep

- Task id: 8.1 Local Real Artifact Inventory.
- Artifact paths:
  - `docs/real-llama-artifact-inventory.md`
  - `flux/tests/llama_real_artifact_inventory.py`
  - `flux/tests/validate_real_llama_phase8.py`
- Validation command:
  `python3 flux/tests/llama_real_artifact_inventory.py --output docs/real-llama-artifact-inventory.md`.
- Validation result: passed; reproducible inventory scanned
  `/Volumes/RSnew_HardDisk/2T训练ai计划` and
  `/Volumes/Mac/2T训练ai计划`, pruned build/cache directories, found 37 local
  adapter/config candidates, recorded size/SHA-256/model-family/base/direct
  llama.cpp usability, and reported 0 base GGUF plus 0 GGUF LoRA candidates.
- Validation command: `python3 flux/tests/validate_real_llama_phase8.py`.
- Validation result: passed; inventory document includes the reproducible
  command, reports `false_positive_build_cache_matches: 0`, and validation
  rejects any build/cache-like candidate path.
- Next unblocked tasks: 8.4 prerequisite fixture acquisition from
  `docs/real-llama-fixture-acquisition.md`; 8.4 smoke remains blocked until the
  selected base GGUF and GGUF LoRA files are present locally.

- Task id: 8.2 Tiny Fixture Acquisition Plan.
- Artifact paths:
  - `docs/real-llama-fixture-acquisition.md`
  - `flux/tests/validate_real_llama_phase8.py`
- Validation command: `python3 flux/tests/validate_real_llama_phase8.py`.
- Validation result: passed; plan records no download this round, approved
  external/project target roots, exact candidate files
  `tinyllama-1.1b-chat-v1.0.Q2_K.gguf` and
  `Bob-tinyllma-law-lora-f16.gguf`, expected SHA-256 hashes, license notes, and
  a total planned download size of 492140160 bytes, under the 2 GiB round cap.
- Next unblocked tasks: acquire only the two planned fixture files into
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures` or
  `/Volumes/Mac/2T训练ai计划/model-fixtures`, then run 8.4 Real LoRA Attach
  Smoke.

- Task id: 8.3 llama.cpp Toolchain Check.
- Artifact paths:
  - `docs/llama-toolchain-status.md`
  - `flux/tests/validate_real_llama_phase8.py`
- Validation command:
  `llama-cli --help 2>&1 | rg -n -- "--mmap|--no-mmap|--lora|--lora-scaled"`.
- Validation result: passed; installed `llama-cli` exposes mmap and LoRA
  attach flags.
- Validation command: `llama-cli --version`.
- Validation result: passed; installed Homebrew llama.cpp reports
  `version: 9010 (d05fe1d7d)` for Darwin arm64.
- Validation command:
  `python3 -m py_compile flux/tests/llama_real_artifact_inventory.py flux/tests/validate_real_llama_phase8.py`.
- Validation result: passed; new Phase 8 inventory and validation scripts
  compile.
- Validation command: `python3 flux/tests/validate_llamacpp_lora_attach_prototype.py`.
- Validation result: passed; existing mock llama.cpp LoRA attach/generate/detach
  prototype remains compatible while the real artifact pair is still absent.
- Next unblocked tasks: 8.4 prerequisite fixture acquisition under the approved
  model-fixtures path; after hash verification, run 8.4 Real LoRA Attach Smoke.

### 2026-07-08 Round - Real llama.cpp Fixture Acquisition

- Task id: 8.4 prerequisite fixture acquisition.
- Artifact paths:
  - `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf`
  - `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/lora/Bob-tinyllma-law-lora-f16.gguf`
  - `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/SHA256SUMS`
  - `docs/real-llama-fixture-acquisition-result.md`
  - `flux/tests/validate_real_llama_fixture_pair.py`
  - `flux/tests/llama_real_artifact_inventory.py`
  - `flux/tests/validate_real_llama_phase8.py`
- Validation command:
  `curl -L -sI https://huggingface.co/TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF/resolve/main/tinyllama-1.1b-chat-v1.0.Q2_K.gguf`
- Validation result: passed; Hugging Face resolver reported
  `x-linked-size: 483116416` and linked SHA-256
  `030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa`.
- Validation command:
  `curl -L -sI https://huggingface.co/juanvic/Bob-tinyllma-law-lora-F16-GGUF/resolve/main/Bob-tinyllma-law-lora-f16.gguf`
- Validation result: passed; Hugging Face resolver reported
  `x-linked-size: 9023744` and linked SHA-256
  `687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc`.
- Validation command:
  `cd /Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0 && shasum -a 256 -c SHA256SUMS`.
- Validation result: passed; both `tinyllama-1.1b-chat-v1.0.Q2_K.gguf`
  and `Bob-tinyllma-law-lora-f16.gguf` matched expected SHA-256 hashes.
- Validation command:
  `stat -f '%N %z' /Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf /Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/lora/Bob-tinyllma-law-lora-f16.gguf`.
- Validation result: passed; byte sizes are exactly `483116416` and
  `9023744`, total `492140160` bytes, under the 2 GiB round cap.
- Validation command:
  `python3 -m py_compile flux/tests/llama_real_artifact_inventory.py flux/tests/validate_real_llama_phase8.py flux/tests/validate_real_llama_fixture_pair.py`.
- Validation result: passed; inventory, Phase 8 document validator, and real
  fixture pair validator compile.
- Validation command: `python3 flux/tests/validate_real_llama_fixture_pair.py`.
- Validation result: passed; fixture pair exists under the approved
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures` root, not the system
  disk, matches expected sizes and hashes, and inventory reports one base GGUF
  plus one GGUF LoRA under the fixture root.
- Validation command: `python3 flux/tests/validate_real_llama_phase8.py`.
- Validation result: passed; Phase 8 plan/toolchain docs remain valid and
  inventory validation now rejects duplicate artifact paths from overlapping
  scan roots.
- Validation command:
  `python3 flux/tests/llama_real_artifact_inventory.py --format json | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p["summary"]); print([a["path"] for a in p["artifacts"] if a["kind"] in {"base_gguf","lora_gguf"}])'`.
- Validation result: passed; de-duplicated inventory summary reports
  `base_gguf_count: 1`, `lora_gguf_count: 1`,
  `compatible_local_gguf_pair_found: True`, and
  `false_positive_build_cache_matches: 0`.
- Next unblocked tasks: 8.4 Real LoRA Attach Smoke; 8.5 ADPT Real Artifact
  Bridge remains blocked until 8.4 produces a verified real attach benchmark.

### 2026-07-08 Round - Real llama.cpp LoRA Attach Smoke

- Task id: 8.4 Real LoRA Attach Smoke.
- Artifact paths:
  - `benchmarks/real_llama_lora_attach_smoke.json`
  - `flux/tests/run_real_llama_lora_attach_smoke.py`
  - `flux/tests/validate_real_llama_lora_attach_smoke.py`
- Validation command:
  `python3 -m py_compile flux/tests/run_real_llama_lora_attach_smoke.py flux/tests/validate_real_llama_lora_attach_smoke.py && python3 flux/tests/run_real_llama_lora_attach_smoke.py --output benchmarks/real_llama_lora_attach_smoke.json && python3 flux/tests/validate_real_llama_lora_attach_smoke.py`.
- Validation result: passed; real Homebrew `llama-cli` loaded
  `tinyllama-1.1b-chat-v1.0.Q2_K.gguf` with
  `Bob-tinyllma-law-lora-f16.gguf` from the approved external
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures` root, used `--mmap`,
  `--lora`, `--single-turn`, and `--offline`, exited 0, produced text
  `Yes, the article mentions that the proposed`, and wrote benchmark JSON with
  `mapped_mib: 469.341431`, `rss_mib: 534.546875`,
  `first_token_ms: 218.317292`, and `generate_ms: 65.412919`.
- Validation command: `python3 flux/tests/validate_real_llama_fixture_pair.py`.
- Validation result: passed; both real fixture files remain under the approved
  external model-fixtures root and match the expected sizes and SHA-256 hashes.
- Validation command: `python3 flux/tests/validate_real_llama_phase8.py`.
- Validation result: passed; Phase 8 inventory/acquisition/toolchain guardrails
  still validate after the real smoke.
- Validation command: `python3 flux/tests/validate_llamacpp_lora_attach_prototype.py`.
- Validation result: passed; mock contract prototype remains compatible while
  real smoke now proves the external llama.cpp attach path.
- Validation command: `python3 flux/tests/validate_adapter_benchmark_json.py`.
- Validation result: passed; the benchmark v1 field contract remains valid.
- Next unblocked tasks: 8.5 ADPT Real Artifact Bridge.

### 2026-07-08 Round - ADPT Real Artifact Bridge

- Task id: 8.5 ADPT Real Artifact Bridge.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/make_adpt_fixtures.py`
  - `flux/tests/validate_adpt_real_artifact_bridge.py`
  - `flux/tests/validate_adapter_registry.py`
  - `flux/tests/fixtures/adapters/candidate/law_tinyllama_real_lora_v1.adpt`
  - `flux/tests/fixtures/adapters/metadata/law_tinyllama_real_lora_v1.metadata.json`
  - `docs/adpt-v1.md`
  - `docs/adpt-v1-metadata.schema.json`
  - `docs/adapter-format-bridge.md`
  - `docs/adapter-runtime-api-contract.md`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/adpt_v1.py flux/tests/make_adpt_fixtures.py flux/tests/validate_adpt_real_artifact_bridge.py`.
- Validation result: passed; updated ADPT bridge helpers, fixture builder, and
  real artifact bridge validator compile.
- Validation command: `python3 flux/tests/validate_adpt_metadata_schema.py`.
- Validation result: passed; metadata schema accepts the new optional
  `runtime_bridge.bytes` and `runtime_bridge.base_model` fields, all valid
  metadata fixtures pass, and the missing `adapter_id` negative fixture still
  fails deterministically.
- Validation command: `python3 flux/tests/validate_adpt_fixtures.py`.
- Validation result: passed; checked-in ADPT fixtures regenerate
  byte-for-byte, including the new 1728-byte
  `law_tinyllama_real_lora_v1.adpt` real-reference fixture.
- Validation command: `python3 flux/tests/validate_adapter_format_bridge.py`.
- Validation result: passed; legacy mock `fixture://` bridge behavior remains
  compatible after adding the real-reference bridge extension.
- Validation command: `python3 flux/tests/validate_adpt_real_artifact_bridge.py`.
- Validation result: passed; the new ADPT fixture metadata matches the Phase 8.4
  real smoke benchmark paths, byte counts, and SHA-256 hashes; runtime contract
  resolves the external TinyLlama GGUF base plus GGUF LoRA paths, verifies
  hashes before attach, preserves bridge metadata through attach/generate, and
  rejects bad LoRA hash, base path mismatch, open model id mismatch, and bridge
  base model id mismatch.
- Validation command:
  `python3 flux/tests/validate_adapter_registry.py && python3 flux/tests/validate_adapter_router.py && python3 flux/tests/validate_adapter_embedding_router.py && python3 flux/tests/validate_router_benchmark.py`.
- Validation result: passed; registry now includes the TinyLlama law candidate
  while qwen2.5 routing and router benchmark selections remain unchanged.
- Validation command:
  `python3 flux/tests/validate_runtime_api_contract.py && python3 flux/tests/validate_llamacpp_lora_attach_prototype.py && python3 flux/tests/validate_regression_gate.py && bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; runtime contract, mock llama.cpp LoRA prototype,
  regression gate manifest, and shell syntax remain valid with the 8.5 check
  included.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate now includes
  `validate_adpt_real_artifact_bridge.py` and completed successfully.
- Next unblocked tasks: None in the current task tree; Phase 8 external artifact
  unblock is complete, and the next round should define the next task-tree item
  or Phase 9 milestone before continuing implementation.

### 2026-07-08 Manager Update - Phase 9 Runtime Binding MVP

- Task id: Manager task-tree update after Phase 8 completion.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: added Phase 9 - Real Runtime Binding MVP. The next builder round
  should stop treating Phase 8 as the active blocker and start from the Phase 9
  ready queue.
- Phase 9 ready queue:
  - `9.1 Runtime Binding Boundary`
  - `9.5 llama.cpp C API Shim Feasibility Probe`
- Dependency order:
  - After 9.1 completes: `9.2 llama-cli Backend Adapter` and
    `9.4 Runtime Error Matrix`.
  - After 9.2 and 9.4 complete: `9.3 Real Model API Smoke`.
- Validation command: `manual test agent for 8.5`.
- Validation result: passed; test agent returned `TEST_AGENT_PASS`, reran the
  8.5 validation commands and full runtime gate with `PYTHONDONTWRITEBYTECODE=1`,
  and the manager snapshot reported `status_changed=0`, `diff_changed=0`, and
  `untracked_changed=0`.
- Next unblocked tasks: 9.1 Runtime Binding Boundary; 9.5 llama.cpp C API Shim
  Feasibility Probe.

### 2026-07-08 Round - Runtime Binding Boundary And C API Probe

- Task id: 9.1 Runtime Binding Boundary.
- Artifact paths:
  - `docs/llamacpp-runtime-binding-mvp.md`
  - `flux/tests/validate_llamacpp_runtime_binding_mvp.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command:
  `python3 -m py_compile flux/tests/validate_llamacpp_runtime_binding_mvp.py flux/tests/validate_llamacpp_c_api_shim_probe.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new Phase 9 validators and regression gate
  validator compile.
- Validation command: `python3 flux/tests/validate_llamacpp_runtime_binding_mvp.py`.
- Validation result: passed; boundary doc covers the `llama.cpp-cli` MVP and
  future in-process C API split, ADPT `runtime_bridge`, external path/byte/hash
  verification before launch, benchmark JSON v1 fields, and detach semantics
  that clear attached adapters without closing the ADPT mmap/cache entry.
- Validation command: `python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest now includes the Phase
  9.1 and 9.5 validators and has valid shell syntax.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  new runtime binding boundary validation included, without rerunning the
  Phase 8.4 real llama smoke.
- Next unblocked tasks: 9.2 llama-cli Backend Adapter,
  9.4 Runtime Error Matrix.

- Task id: 9.5 llama.cpp C API Shim Feasibility Probe.
- Artifact paths:
  - `docs/llamacpp-c-api-shim-status.md`
  - `flux/runtime/llamacpp_c_api_probe.c`
  - `flux/tests/validate_llamacpp_c_api_shim_probe.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Validation command: `python3 flux/tests/validate_llamacpp_c_api_shim_probe.py`.
- Validation result: passed; validator found Homebrew llama.cpp `0.0.9010`,
  `llama.h`, `libllama`, `llama.pc`, and ggml `0.10.2`, compiled and linked
  `flux/runtime/llamacpp_c_api_probe.c` with
  `pkg-config --cflags --libs llama ggml`, ran the probe, verified
  `use_mmap=1`, `use_mlock=0`, and confirmed required symbols
  `llama_backend_init`, `llama_model_load_from_file`,
  `llama_init_from_model`, `llama_adapter_lora_init`,
  `llama_set_adapters_lora`, and `llama_adapter_lora_free`.
- Validation command: `scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full gate includes the C API shim probe and did
  not load or generate with a model.
- Next unblocked tasks: 9.2 llama-cli Backend Adapter,
  9.4 Runtime Error Matrix. 9.3 Real Model API Smoke remains dependent on
  9.2 and 9.4 completing.

### 2026-07-08 Test Agent Failure - Phase 9 Read-only Gate

- Task id: 9.5.1 Read-only Validator Repair.
- Source: test agent for round `20260708-153645`.
- Test result: `TEST_AGENT_FAIL`.
- Blocking reason: `flux/tests/validate_llamacpp_c_api_shim_probe.py` compiles
  the C API probe into `flux/build/llamacpp_c_api_probe`. That means the
  claimed validation command and full `scripts/validate_2t_adapter_runtime.sh`
  cannot be rerun by a read-only test agent without mutating an ignored
  worktree file.
- Read-only checks that did pass:
  - `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_runtime_binding_mvp.py`
  - `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`
  - `cc -std=c11 -Wall -Wextra -Werror -fsyntax-only flux/runtime/llamacpp_c_api_probe.c $(pkg-config --cflags llama ggml)`
  - existing probe binary execution with `DYLD_LIBRARY_PATH` set to llama and
    ggml lib directories
  - `nm -gU /opt/homebrew/opt/llama.cpp/lib/libllama.dylib` confirmed the
    required C API symbols are exported.
- Required fix:
  - make `validate_llamacpp_c_api_shim_probe.py` compile into a temporary
    directory outside the repo by default, or provide a read-only-safe
    `--build-dir`/environment override used by the regression gate;
  - ensure `scripts/validate_2t_adapter_runtime.sh` can run with
    `PYTHONDONTWRITEBYTECODE=1` and leave no tracked, untracked, or ignored
    repo files changed.
- Next unblocked task: 9.5.1 Read-only Validator Repair. Do not proceed to
  9.2 or 9.4 until this test failure is fixed and the test agent passes.

### 2026-07-08 Round - Read-only Gate Repair And Phase 9 CLI Adapter

- Task id: 9.5.1 Read-only Validator Repair.
- Artifact paths:
  - `flux/tests/validate_llamacpp_c_api_shim_probe.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/llamacpp-c-api-shim-status.md`
  - `docs/2t-ai-runtime-progress.md`
- Changes:
  - `validate_llamacpp_c_api_shim_probe.py` now compiles the C API probe into
    a system temporary directory by default and supports
    `LLAMACPP_C_API_PROBE_BUILD_DIR` for explicit local diagnostics.
  - `scripts/validate_2t_adapter_runtime.sh` now exports
    `PYTHONDONTWRITEBYTECODE=1` by default so read-only test agents do not
    create Python bytecode files while rerunning the full gate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_shim_probe.py`.
- Validation result: passed; probe compiled and ran from a temporary directory
  outside the repo.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; the regression gate manifest includes the
  read-only bytecode guard.
- Validation command:
  `before=$(mktemp /tmp/flux-2t-status-before.XXXXXX); after=$(mktemp /tmp/flux-2t-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; rm -f "$before" "$after"`.
- Validation result: passed; full runtime gate completed and before/after
  tracked, untracked, and ignored worktree snapshots had no diff.
- Next unblocked tasks: 9.2 llama-cli Backend Adapter,
  9.4 Runtime Error Matrix.

- Task id: 9.2 llama-cli Backend Adapter.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_llamacpp_cli_backend_adapter.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/llamacpp-runtime-binding-mvp.md`
  - `docs/2t-ai-runtime-progress.md`
- Changes:
  - Added `llama.cpp-cli` backend availability through the existing
    `Model.open` contract when `llama-cli` is on `PATH`.
  - Added deterministic command construction for a verified attached
    `external_gguf_lora` bridge, with approved fixture-root enforcement for
    both base GGUF and LoRA GGUF paths.
  - The 9.2 validator checks command construction only and does not launch
    generation or embed GGUF bytes into `.adpt`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_cli_backend_adapter.py`.
- Validation result: passed; command uses the approved TinyLlama fixture paths,
  includes `--mmap`, `--lora`, `--single-turn`, and `--offline`, preserves
  attach/detach envelope semantics, and reports `launches_process: false`.
- Next unblocked tasks: 9.4 Runtime Error Matrix; 9.3 Real Model API Smoke
  remains blocked until 9.4 is complete.

- Task id: 9.4 Runtime Error Matrix.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/validate_llamacpp_runtime_error_matrix.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/llamacpp-runtime-binding-mvp.md`
  - `docs/2t-ai-runtime-progress.md`
- Changes:
  - Added structured RuntimeAPIError mapping for invalid runtime_bridge
    metadata, including stable `unsupported_bridge_kind`.
  - Added deterministic negative-path coverage for missing LoRA file, wrong
    LoRA hash, wrong base path, wrong base hash, incompatible base model id,
    and unsupported bridge kind.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_runtime_error_matrix.py`.
- Validation result: passed; every case returns the expected stable error code
  during `Model.attach_adapter` before any `llama-cli` command is built or
  launched.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full gate manifest includes the 9.2 and 9.4
  validators and the shell syntax is valid.
- Validation command:
  `before=$(mktemp /tmp/flux-2t-status-before.XXXXXX); after=$(mktemp /tmp/flux-2t-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; rm -f "$before" "$after"`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  9.2 and 9.4 validators and left tracked, untracked, and ignored worktree
  snapshots unchanged.
- Next unblocked task: 9.3 Real Model API Smoke.

### 2026-07-08 Round - Real Model API Smoke

- Task id: 9.3 Real Model API Smoke.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/run_real_model_api_lora_runtime.py`
  - `flux/tests/validate_real_model_api_lora_runtime.py`
  - `benchmarks/real_model_api_lora_runtime.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Changes:
  - `Model.generate()` now launches `llama-cli` for the
    `llama.cpp-cli` backend after the existing `Model.open`,
    `attach_adapter`, and verified `external_gguf_lora` bridge path.
  - The real smoke runner opens the TinyLlama base model through the Flux-facing
    API, mmap-loads `law_tinyllama_real_lora_v1.adpt` through `AdapterCache`,
    attaches it, generates text with `llama-cli`, detaches it, and verifies
    detach leaves no attached adapters.
  - The benchmark records approved external fixture paths only:
    `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf`
    with SHA-256
    `030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa`,
    `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/lora/Bob-tinyllma-law-lora-f16.gguf`
    with SHA-256
    `687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc`,
    and the ADPT package
    `flux/tests/fixtures/adapters/candidate/law_tinyllama_real_lora_v1.adpt`
    with SHA-256
    `6667a0a1afe9a8adb8ae83ce90d7cb6eed2de4c43c8870cd2c481c713a9c8913`.
- Benchmark result:
  - Generated text: `Yes, the article mentions that`.
  - `cache_hit: false`, `cache_items: 1`, `load_ms: 2.912125`,
    `mmap_ms: 2.63875`, `attach_ms: 185.271625`,
    `first_token_ms: 216.939583`, `generate_ms: 48.192771`,
    `detach_ms: 0.056167`, `wall_ms: 1090.725833`,
    `rss_mib: 534.578125`, `mapped_mib: 469.343079`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/adpt_v1.py flux/tests/run_real_model_api_lora_runtime.py flux/tests/validate_real_model_api_lora_runtime.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated API helper, 9.3 runner, 9.3 validator, and
  regression gate validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; existing mock `Model.open`/attach/generate/detach
  contract remains compatible with the optional `llama_cpp_cli` generate
  details.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_cli_backend_adapter.py`.
- Validation result: passed; 9.2 command construction remains deterministic
  and does not launch generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_runtime_error_matrix.py`.
- Validation result: passed; 9.4 pre-launch error matrix still returns stable
  error codes before any `llama-cli` command is built or launched.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest now includes
  `validate_real_model_api_lora_runtime.py`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_real_model_api_lora_runtime.py --output benchmarks/real_model_api_lora_runtime.json`.
- Validation result: passed; real Homebrew `llama-cli` exited 0 through the
  public Model API path using `--mmap`, `--lora`, `--single-turn`, `--offline`,
  `--simple-io`, and `--no-display-prompt`, and wrote the benchmark JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_real_model_api_lora_runtime.py`.
- Validation result: passed; benchmark JSON validates base/LoRA/ADPT paths and
  hashes, cache hit/accounting, benchmark v1 fields, command flags, generated
  text, RSS/mapped metrics, and `detach` leaves no attached adapters.
- Validation command:
  `before=$(mktemp /tmp/flux-2t-status-before.XXXXXX); after=$(mktemp /tmp/flux-2t-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; rm -f "$before" "$after"`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  9.3 validator and left tracked, untracked, and ignored worktree snapshots
  unchanged.
- Next unblocked task: run the read-only test agent for 9.3. After
  `TEST_AGENT_PASS`, define the next small milestone on the 2T disk-resident
  runtime path; do not switch to OS/app runtime work.

### 2026-07-08 Test Agent Pass - Real Model API Smoke

- Task id: 9.3 Real Model API Smoke.
- Test result: `TEST_AGENT_PASS`.
- Validation result: passed; read-only test agent reran the 9.3 compile checks,
  runtime contract checks, CLI backend adapter checks, runtime error matrix,
  regression gate, real smoke runner with `--output /dev/null`, benchmark JSON
  validator, and full `scripts/validate_2t_adapter_runtime.sh`.
- Additional check: benchmark `llama_cli_path` and `llama_cli_version` match the
  current machine's `llama-cli --version`.
- Worktree safety: before/after `git status --short --ignored
  --untracked-files=all` was unchanged during test-agent validation.
- Next unblocked task: define and begin the next 2T disk-resident runtime
  milestone.

### 2026-07-08 Manager Update - Phase 10 In-Process llama.cpp Runtime

- Task id: Manager task-tree update after Phase 9 completion.
- Artifact paths:
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `docs/2t-ai-runtime-progress.md`
- Result: added Phase 10 - In-Process llama.cpp Runtime Binding. The next
  builder round should stop treating Phase 9 as active work and start from the
  Phase 10 ready queue.
- Phase 10 ready queue:
  - `10.1 C API Runtime Shim Contract`
  - `10.2 Native Shim Build Target`
- Dependency order:
  - After 10.1 and 10.2 complete: `10.3 In-Process Base Model Open Smoke`.
  - After 10.3 completes: `10.4 In-Process LoRA Attach Smoke`.
  - After 10.4 completes: `10.5 Flux C API Backend Adapter` and
    `10.6 C API Runtime Error Matrix`.
- Validation command: `manual manager review`.
- Validation result: Phase 10 keeps the same Flux-facing
  `Model.open -> attach_adapter -> generate -> detach_adapter` envelope, reuses
  the approved TinyLlama/Law LoRA fixture pair, and requires read-only-safe
  validators.
- Next unblocked tasks: 10.1 C API Runtime Shim Contract; 10.2 Native Shim
  Build Target.

### 2026-07-08 Round - C API Runtime Contract And Native Shim Target

- Task id: 10.1 C API Runtime Shim Contract.
- Artifact paths:
  - `docs/llamacpp-c-api-runtime-contract.md`
  - `flux/tests/validate_llamacpp_c_api_runtime_contract.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: defined the in-process `llama.cpp-c-api` backend contract while
  preserving the Phase 9 Flux-facing `Model.open -> Adapter.open ->
  Model.attach_adapter -> Model.generate -> Model.detach_adapter ->
  Adapter.close` envelope. The contract covers model handle lifetime, adapter
  handle lifetime, attach/detach semantics, generation response shape, metrics,
  structured error mapping, ADPT `runtime_bridge` verification, mmap settings,
  deterministic cleanup order, and read-only test constraints.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_llamacpp_c_api_runtime_contract.py flux/tests/validate_llamacpp_native_shim_build.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new Phase 10 validators and the regression gate
  validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_runtime_contract.py`.
- Validation result: passed; validator confirms installed Homebrew
  `llama.h` exports required model, LoRA, decode, tokenizer, and sampler
  symbols; the contract references ADPT `runtime_bridge`, `use_mmap=true`,
  `use_mlock=false`, cleanup order, error codes, benchmark fields, and
  read-only constraints.

- Task id: 10.2 Native Shim Build Target.
- Artifact paths:
  - `flux/runtime/llamacpp_native_shim_probe.c`
  - `flux/CMakeLists.txt`
  - `flux/tests/validate_llamacpp_native_shim_build.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
- Result: added a minimal native `llamacpp_native_shim_probe` target. It links
  with local Homebrew `llama` and `ggml` through `pkg-config --cflags --libs
  llama ggml`, calls `llama_backend_init` and `llama_backend_free`, reports
  build/runtime metadata, and deliberately does not call model or LoRA load
  APIs.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_native_shim_build.py`.
- Validation result: passed; validator compiles and runs the probe in a system
  temporary directory with direct `cc + pkg-config`, then configures/builds the
  CMake `llamacpp_native_shim_probe` target in a temporary build directory,
  verifies `model_loaded=0` and `lora_loaded=0`, and confirms repo status is
  unchanged.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 10.1 and
  10.2 validators.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  new Phase 10 validators. No Phase 8 fixture acquisition, 8.4 smoke, 8.5
  bridge work, or 9.3 real smoke generation was repeated.
- Next unblocked task: run the read-only test agent for 10.1 and 10.2. After
  `TEST_AGENT_PASS`, proceed to `10.3 In-Process Base Model Open Smoke`; do
  not switch to OS/app runtime work.

### 2026-07-08 Test Agent Pass - C API Contract And Native Shim Target

- Task id: 10.1 C API Runtime Shim Contract; 10.2 Native Shim Build Target.
- Test result: `TEST_AGENT_PASS`.
- Validation result: passed; read-only test agent reran the Phase 10
  py_compile checks, C API runtime contract validator, native shim build
  validator, regression gate validator, `git diff --check`, and full
  `scripts/validate_2t_adapter_runtime.sh`.
- Additional check: verified the installed `llama.h` signatures for
  `llama_adapter_lora_init` and
  `llama_set_adapters_lora(ctx, adapters, n_adapters, scales)` match the
  contract.
- Worktree safety: full regression gate before/after status was unchanged.
- Next unblocked task: 10.3 In-Process Base Model Open Smoke.

### 2026-07-08 Round - In-Process Base Model Open Smoke

- Task id: 10.3 In-Process Base Model Open Smoke.
- Artifact paths:
  - `flux/runtime/llamacpp_base_open_smoke.c`
  - `flux/tests/run_llamacpp_inprocess_base_open_smoke.py`
  - `flux/tests/validate_llamacpp_inprocess_base_open_smoke.py`
  - `benchmarks/inprocess_base_model_open_smoke.json`
  - `flux/CMakeLists.txt`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added a real in-process `llama.cpp-c-api` base-open smoke that uses
  the existing TinyLlama base GGUF only:
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf`.
  The runner verifies bytes `483116416` and SHA-256
  `030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa`,
  compiles the smoke in a temporary directory, calls
  `ggml_backend_load_all`, `llama_backend_init`,
  `llama_model_load_from_file` with `use_mmap=true` and `use_mlock=false`,
  creates a context through `llama_init_from_model`, then frees
  context/model/backend in that order. It does not load LoRA and does not
  generate tokens.
- Benchmark result:
  - `ggml_backend_load_all_ms: 49.39`, `load_ms: 56.095`,
    `context_create_ms: 1.415`, `free_ms: 6.493`,
    `total_ms: 113.409`.
  - `mapped_mib: 460.735718`, `rss_mib: 562.15625`.
  - `requested_n_ctx: 128`, `actual_n_ctx: 256`,
    `requested_n_threads: 4`, `actual_n_threads: 4`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_llamacpp_inprocess_base_open_smoke.py flux/tests/validate_llamacpp_inprocess_base_open_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new runner, validator, and gate validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_inprocess_base_open_smoke.py --output benchmarks/inprocess_base_model_open_smoke.json`.
- Validation result: passed; benchmark JSON was written with approved fixture
  root, base bytes/hash, mmap/mlock flags, build metadata, load/context/free
  timings, RSS/mapped MiB, and no LoRA or token generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_inprocess_base_open_smoke.py`.
- Validation result: passed; validator checks source calls and cleanup order,
  validates the benchmark artifact, reruns the smoke to a temporary JSON file,
  and confirms the repo status is unchanged during the temporary smoke run.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 10.3
  validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; no whitespace errors.
- Validation command:
  `tmpdir=$(mktemp -d /tmp/flux-llamacpp-base-cmake.XXXXXX); cmake -S flux -B "$tmpdir" >/tmp/flux-llamacpp-base-cmake-config.log && cmake --build "$tmpdir" --target llamacpp_base_open_smoke; rm -rf "$tmpdir" /tmp/flux-llamacpp-base-cmake-config.log`.
- Validation result: passed; the optional CMake target builds in a temporary
  directory.
- Validation command:
  `before=$(mktemp /tmp/flux-2t-status-before.XXXXXX); after=$(mktemp /tmp/flux-2t-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; rm -f "$before" "$after"`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  10.3 validator and before/after tracked, untracked, and ignored worktree
  snapshots had no diff. No fixture download, Phase 8.4 smoke, 8.5 bridge,
  9.3 generation smoke, 10.1 contract, or 10.2 probe work was repeated.
- Next unblocked task: run the read-only test agent for 10.3. After
  `TEST_AGENT_PASS`, proceed to `10.4 In-Process LoRA Attach Smoke`; do not
  switch to OS/app runtime work.

### 2026-07-08 Test Agent Pass - In-Process Base Model Open Smoke

- Task id: 10.3 In-Process Base Model Open Smoke.
- Test result: `TEST_AGENT_PASS`.
- Validation result: passed; read-only test agent reran the 10.3 py_compile
  checks, benchmark validator, regression gate validator, optional temporary
  CMake build, and full `scripts/validate_2t_adapter_runtime.sh`.
- Additional check: reran the actual C API base-open path to `/tmp` with
  non-default `--ctx-size 192 --threads 2`, confirming `use_mmap=true`,
  `use_mlock=false`, `n_gpu_layers=0`, no LoRA, and no token generation.
- Worktree safety: full regression gate before/after status was unchanged.
- Next unblocked task: 10.4 In-Process LoRA Attach Smoke.

### 2026-07-08 Round - In-Process LoRA Attach Smoke

- Task id: 10.4 In-Process LoRA Attach Smoke.
- Artifact paths:
  - `flux/runtime/llamacpp_lora_attach_smoke.c`
  - `flux/tests/run_llamacpp_inprocess_lora_attach_smoke.py`
  - `flux/tests/validate_llamacpp_inprocess_lora_attach_smoke.py`
  - `benchmarks/inprocess_lora_attach_smoke.json`
  - `flux/CMakeLists.txt`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added a real in-process `llama.cpp-c-api` LoRA attach/detach smoke
  that reuses the existing Law ADPT bridge and approved TinyLlama fixture pair
  only. The runner verifies the base GGUF bytes/hash
  `483116416` /
  `030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa`
  and the LoRA GGUF bytes/hash `9023744` /
  `687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc`
  under an approved `model-fixtures` root. It compiles the smoke in a temporary
  directory, calls `llama_model_load_from_file` with `use_mmap=true` and
  `use_mlock=false`, creates a context, loads the LoRA through
  `llama_adapter_lora_init(model, lora_path)`, attaches it with
  `llama_set_adapters_lora(ctx, adapters, 1, scales)`, clears it with
  `llama_set_adapters_lora(ctx, NULL, 0, NULL)`, then frees
  adapter/context/model/backend. No token generation is performed.
- Benchmark result:
  - `model_load_ms: 56.588`, `context_create_ms: 1.483`,
    `lora_load_ms: 2.314`, `attach_ms: 0.001`, `detach_ms: 0.0`,
    `free_ms: 7.05`, `total_ms: 7104.792`.
  - `mapped_mib: 469.341431`, `rss_mib: 573.0`.
  - `attach_result: 0`, `detach_result: 0`,
    `active_lora_count_after_detach: 0`, `tokens_generated: 0`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_llamacpp_inprocess_lora_attach_smoke.py flux/tests/validate_llamacpp_inprocess_lora_attach_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new runner, validator, and gate validator compile.
- Validation command:
  `cc -std=c11 -Wall -Wextra -Werror flux/runtime/llamacpp_lora_attach_smoke.c $(pkg-config --cflags --libs llama ggml) -o /tmp/flux-llamacpp-lora-attach-smoke-compile-check`.
- Validation result: passed; the 10.4 C smoke compiles directly against the
  installed Homebrew `llama` and `ggml` C API.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax remains valid.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_inprocess_lora_attach_smoke.py --output benchmarks/inprocess_lora_attach_smoke.json`.
- Validation result: passed; benchmark JSON was written with approved fixture
  paths, base/LoRA/ADPT bytes and hashes, mmap/mlock flags, load/context/LoRA
  load/attach/detach/free timings, RSS/mapped MiB, cleanup order, and no token
  generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_inprocess_lora_attach_smoke.py`.
- Validation result: passed; validator checks source calls and cleanup order,
  validates the benchmark artifact, reruns the smoke to a temporary JSON file,
  and confirms the repo status is unchanged during the temporary smoke run.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 10.4
  validator.
- Validation command:
  `git diff --check`.
- Validation result: passed; no whitespace errors.
- Validation command:
  `tmpdir=$(mktemp -d /tmp/flux-llamacpp-lora-cmake.XXXXXX); cmake -S flux -B "$tmpdir" >/tmp/flux-llamacpp-lora-cmake-config.log && cmake --build "$tmpdir" --target llamacpp_lora_attach_smoke; rc=$?; rm -rf "$tmpdir" /tmp/flux-llamacpp-lora-cmake-config.log; exit $rc`.
- Validation result: passed; the optional CMake target builds in a temporary
  directory.
- Validation scope note: targeted 10.4 validation was run; the old Phase 8.4
  smoke, 8.5 bridge, 9.3 generation smoke, and 10.1/10.2/10.3 implementation
  work were not repeated.
- Next unblocked task: run the read-only test agent for 10.4. After
  `TEST_AGENT_PASS`, proceed to `10.5 Flux C API Backend Adapter` and
  `10.6 C API Runtime Error Matrix`; do not switch to OS/app runtime work.

### 2026-07-08 Round - Flux C API Backend Adapter

- Task id: 10.5 Flux C API Backend Adapter.
- Artifact paths:
  - `flux/tests/adpt_v1.py`
  - `flux/tests/run_llamacpp_c_api_backend_comparison.py`
  - `flux/tests/validate_llamacpp_c_api_backend_adapter.py`
  - `benchmarks/c_api_backend_comparison.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: exposed `backend="llama.cpp-c-api"` through the existing
  `Model.open -> attach_adapter -> generate -> detach_adapter` envelope while
  keeping `backend="llama.cpp-cli"` as the fallback/comparison backend. The C
  API backend is marked open/attach/detach-capable through the same ADPT
  `runtime_bridge` verification path. Native token generation remains disabled
  in this round, so `Model.generate` returns a `llama_cpp_c_api` detail object
  with `native_generate_enabled: false`, `fallback_backend: llama.cpp-cli`,
  and the full fallback command/metrics.
- Benchmark result:
  - Output: `benchmarks/c_api_backend_comparison.json`.
  - Prompt: `Say ok.`
  - Both backends used the approved TinyLlama base GGUF and Law LoRA ADPT/GGUF
    fixture pair under `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
  - `llama.cpp-cli`: `first_token_ms: 261.191541`,
    `generate_ms: 47.355959`, `detach_ms: 0.015875`,
    `mapped_mib: 469.343079`, `rss_mib: 534.578125`.
  - `llama.cpp-c-api`: `first_token_ms: 215.005584`,
    `generate_ms: 47.281324`, `detach_ms: 0.021167`,
    `mapped_mib: 469.343079`, `rss_mib: 534.515625`.
  - Both benchmark records validate against benchmark JSON v1, both generated
    `Yes, the article mentions that`, and both detach responses leave
    `attached_adapters: []`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/adpt_v1.py flux/tests/run_llamacpp_c_api_backend_comparison.py flux/tests/validate_llamacpp_c_api_backend_adapter.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated runtime helper, new 10.5 runner,
  validator, and regression gate validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_backend_comparison.py --output benchmarks/c_api_backend_comparison.json`.
- Validation result: passed; wrote the CLI vs C API comparison JSON using the
  existing TinyLlama/Law fixture pair only, with explicit C API generate
  fallback metadata.
- Validation command:
  `before=$(mktemp /tmp/flux-10-5-status-before.XXXXXX); after=$(mktemp /tmp/flux-10-5-status-after.XXXXXX); out=$(mktemp /tmp/flux-c-api-backend-comparison.XXXXXX.json); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_backend_comparison.py --output "$out"; rc=$?; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; diff_rc=$?; rm -f "$before" "$after" "$out"; if [ "$rc" -ne 0 ]; then exit "$rc"; fi; exit "$diff_rc"`.
- Validation result: passed; the 10.5 runner can be rerun by a read-only test
  agent with output outside the repo and leaves tracked, untracked, and ignored
  worktree snapshots unchanged.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_backend_adapter.py`.
- Validation result: passed; validator checks the comparison artifact, approved
  fixture paths and hashes, both benchmark v1 records, C API fallback fields,
  and identical empty detach state semantics. It also directly opens the C API
  backend and validates attach/detach without launching generation.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_runtime_api_contract.py`.
- Validation result: passed; existing mock runtime contract remains compatible
  after adding the optional `llama_cpp_c_api` generate detail.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_cli_backend_adapter.py`.
- Validation result: passed; Phase 9 CLI command construction remains
  deterministic and unchanged as a fallback/comparison backend.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 10.5
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && git diff --check`.
- Validation result: passed; shell syntax and whitespace checks are clean.
- Validation command:
  `before=$(mktemp /tmp/flux-2t-status-before.XXXXXX); after=$(mktemp /tmp/flux-2t-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; rc=$?; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; diff_rc=$?; rm -f "$before" "$after"; if [ "$rc" -ne 0 ]; then exit "$rc"; fi; exit "$diff_rc"`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  10.5 validator and left tracked, untracked, and ignored worktree snapshots
  unchanged.
- Validation scope note: no fixture download was performed, and the old 8.4
  smoke, 8.5 bridge implementation, 9.3 implementation work, and
  10.1/10.2/10.3/10.4 implementation work were not repeated.
- Next unblocked task: run the read-only test agent for 10.5. After
  `TEST_AGENT_PASS`, proceed to `10.6 C API Runtime Error Matrix`; do not
  switch to OS/app runtime work.

### 2026-07-08 Round - C API Runtime Error Matrix

- Task id: 10.6 C API Runtime Error Matrix.
- Artifact paths:
  - `flux/runtime/llamacpp_c_api_error_matrix.c`
  - `flux/tests/run_llamacpp_c_api_error_matrix.py`
  - `flux/tests/validate_llamacpp_c_api_error_matrix.py`
  - `benchmarks/c_api_runtime_error_matrix.json`
  - `flux/CMakeLists.txt`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added deterministic negative-path coverage for the
  `backend="llama.cpp-c-api"` runtime. The matrix covers missing base file,
  missing LoRA file, wrong LoRA SHA-256, wrong base SHA-256, incompatible base
  id, failed context creation, failed LoRA attach, and double-detach/free
  guardrails. Pre-native cases return stable `RuntimeAPIError` JSON before any
  native handle is acquired. Native lifecycle cases run a temporary C harness
  against the approved TinyLlama/Law LoRA fixture pair only, use deterministic
  failure injection for context/attach failures, and verify every acquired
  backend/model/context/LoRA handle is released.
- Matrix result:
  - Output: `benchmarks/c_api_runtime_error_matrix.json`.
  - Case count: 8.
  - Error codes: `artifact_not_found`, `artifact_hash_mismatch`,
    `incompatible_adapter`, `context_creation_failed`, `lora_attach_failed`,
    and `native_handle_already_released`.
  - `all_errors_structured: true`,
    `all_acquired_handles_released: true`, `tokens_generated: 0`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_llamacpp_c_api_error_matrix.py flux/tests/validate_llamacpp_c_api_error_matrix.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new runner, validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `cc -std=c11 -Wall -Wextra -Werror flux/runtime/llamacpp_c_api_error_matrix.c $(pkg-config --cflags --libs llama ggml) -o /tmp/flux-llamacpp-c-api-error-matrix-compile-check`.
- Validation result: passed; the native C API error matrix harness compiles
  against installed Homebrew `llama` and `ggml`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_error_matrix.py --output benchmarks/c_api_runtime_error_matrix.json`.
- Validation result: passed; wrote the structured error matrix JSON using only
  the existing approved TinyLlama base and Law LoRA fixtures under
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_error_matrix.py`.
- Validation result: passed; validator checked source guardrails, artifact
  paths/hashes, all eight stable error responses, native handle cleanup, no
  token generation, and reran the matrix to a temporary JSON file without
  changing repo status.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && bash -n scripts/validate_2t_adapter_runtime.sh && git diff --check`.
- Validation result: passed; regression gate manifest includes the 10.6
  validator, shell syntax is valid, and whitespace checks are clean.
- Validation command:
  `tmpdir=$(mktemp -d /tmp/flux-c-api-error-cmake.XXXXXX); cmake -S flux -B "$tmpdir" >/tmp/flux-c-api-error-cmake-config.log && cmake --build "$tmpdir" --target llamacpp_c_api_error_matrix; rc=$?; rm -rf "$tmpdir" /tmp/flux-c-api-error-cmake-config.log; exit $rc`.
- Validation result: passed; the optional CMake target builds in a temporary
  directory.
- Validation scope note: no fixture download was performed, the old Phase 8.4
  smoke was not rerun, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 10.6. After
  `TEST_AGENT_PASS`, no Ready Queue item remains in the current task tree until
  the manager defines the next 2T disk-resident runtime milestone; do not
  switch to OS/app runtime work.

### 2026-07-08 Round - In-Process C API Generate Smoke

- Task id: 11.1 In-Process C API Generate Smoke.
- Artifact paths:
  - `flux/runtime/llamacpp_c_api_generate_smoke.c`
  - `flux/tests/run_llamacpp_c_api_generate_smoke.py`
  - `flux/tests/validate_llamacpp_c_api_generate_smoke.py`
  - `benchmarks/inprocess_c_api_generate_smoke.json`
  - `flux/CMakeLists.txt`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added a native in-process llama.cpp C API generation smoke on top of
  the 10.4 attach/detach lifecycle. The harness loads the approved TinyLlama
  base GGUF and Law LoRA GGUF only, uses `use_mmap=true`, `use_mlock=false`,
  `n_gpu_layers=0`, tokenizes the prompt with `llama_tokenize`, decodes the
  prompt with `llama_decode`, samples deterministically with a greedy sampler,
  decodes 1-8 generated tokens in-process, then frees sampler/batches, detaches
  LoRA, and frees adapter/context/model/backend in a deterministic order.
- Benchmark result:
  - Output: `benchmarks/inprocess_c_api_generate_smoke.json`.
  - `native_generate_enabled: true`.
  - `fallback_backend: null`.
  - `generated_tokens: 4`.
  - `generated_text: " 1. The"`.
  - `first_token_ms: 80.526`, `generate_ms: 143.543`.
  - `mapped_mib: 469.341431`, `rss_mib: 573.046875`.
  - Cleanup order:
    `llama_sampler_free,llama_batch_free_generation,llama_batch_free_prompt,llama_set_adapters_lora_NULL,llama_adapter_lora_free,llama_free,llama_model_free,llama_backend_free`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_llamacpp_c_api_generate_smoke.py flux/tests/validate_llamacpp_c_api_generate_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; new runner, validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `cc -std=c11 -Wall -Wextra -Werror flux/runtime/llamacpp_c_api_generate_smoke.c $(pkg-config --cflags --libs llama ggml) -o /tmp/flux-llamacpp-c-api-generate-smoke-compile-check`.
- Validation result: passed; the native C API generate harness compiles
  against installed Homebrew `llama` and `ggml`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_generate_smoke.py --output benchmarks/inprocess_c_api_generate_smoke.json --prompt "Name one legal term:" --tokens 4 --ctx-size 256 --threads 4 --scale 1.0`.
- Validation result: passed; wrote the 11.1 benchmark JSON using only the
  existing approved TinyLlama/Law fixture pair under
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_generate_smoke.py`.
- Validation result: passed; validator confirmed source and runner do not
  contain a `llama-cli` fallback path, verified `native_generate_enabled=true`
  and `fallback_backend=null`, checked generated token count/timings/RSS/mmap
  fields/cleanup order, and reran the runner to a temporary JSON output without
  changing repo status.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; regression gate manifest includes the 11.1
  validator, shell syntax is valid, and whitespace checks are clean.
- Validation command:
  `tmpdir=$(mktemp -d /tmp/flux-c-api-generate-cmake.XXXXXX); cmake -S flux -B "$tmpdir" >/tmp/flux-c-api-generate-cmake-config.log && cmake --build "$tmpdir" --target llamacpp_c_api_generate_smoke; rc=$?; rm -rf "$tmpdir" /tmp/flux-c-api-generate-cmake-config.log; exit $rc`.
- Validation result: passed; the optional CMake target builds in a temporary
  directory.
- Validation scope note: no fixture download was performed, no model file was
  written to the system disk, the old Phase 8.4 smoke and Phase 10 work were
  not repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 11.1. After
  `TEST_AGENT_PASS`, proceed to 11.2 Flux C API Native Generate Backend; keep
  the scope on the 2T disk-resident adapter runtime.

### 2026-07-08 Test Agent Result - In-Process C API Generate Smoke

- Task id: 11.1 In-Process C API Generate Smoke.
- Test result: `TEST_AGENT_PASS`.
- Read-only verification:
  - `python3 -m py_compile` for the 11.1 runner, validator, and regression gate
    validator passed.
  - Direct C compile of `flux/runtime/llamacpp_c_api_generate_smoke.c` against
    installed `llama` and `ggml` passed.
  - Temporary runner replay outside the repo produced
    `native_generate_enabled=true`, `fallback_backend=null`,
    `generated_tokens=4`, and generated text `" 1. The"`.
  - `python3 flux/tests/validate_llamacpp_c_api_generate_smoke.py` passed.
  - Temporary CMake build of target `llamacpp_c_api_generate_smoke` passed.
  - Full `scripts/validate_2t_adapter_runtime.sh` passed with tracked,
    untracked, and ignored `git status` snapshots unchanged before/after.
- Next unblocked tasks: 11.2 Flux C API Native Generate Backend and 11.3
  Native Generation Error Matrix.

### 2026-07-08 Round - Native Generation Error Matrix

- Task id: 11.3 Native Generation Error Matrix.
- Artifact paths:
  - `flux/runtime/llamacpp_c_api_generate_smoke.c`
  - `flux/tests/adpt_v1.py`
  - `flux/tests/run_llamacpp_c_api_native_generate_error_matrix.py`
  - `flux/tests/validate_llamacpp_c_api_native_generate_error_matrix.py`
  - `benchmarks/c_api_native_generate_error_matrix.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: extended the native in-process llama.cpp C API generation path used by
  `backend="llama.cpp-c-api"` so negative generate-stage failures return
  stable structured `RuntimeAPIError` JSON instead of a generic native process
  failure. The native generate harness now supports deterministic failure
  injection for tokenization, prompt decode, sampler selection, and partial
  generated-token decode cleanup, records actual cleanup order, and reports
  whether all acquired backend/model/context/adapter/sampler/batch handles were
  released. The public `Model.generate` signature remains unchanged; the 11.3
  runner uses a temporary failure-injection env var and still enters through the
  Flux-facing C API backend, with no `llama-cli` fallback.
- Matrix result:
  - Output: `benchmarks/c_api_native_generate_error_matrix.json`.
  - Case count: 7.
  - Cases: `invalid_token_budget_zero`,
    `invalid_token_budget_exceeds_cap`, `tokenization_failure`,
    `context_window_overflow`, `decode_failure_injection`,
    `sampler_selection_failure`, and `partial_generation_cleanup`.
  - Native token budget: `max_tokens=4`, native supported cap `<= 8`,
    `unbounded_token_stream: false`.
  - `all_errors_structured: true`,
    `all_acquired_handles_released: true`, `no_llama_cli_fallback: true`.
  - `partial_generation_cleanup` generated exactly 1 partial token, then
    released sampler, generation batch, prompt batch, LoRA, context, model, and
    backend in deterministic order.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/adpt_v1.py flux/tests/run_llamacpp_c_api_native_generate_error_matrix.py flux/tests/validate_llamacpp_c_api_native_generate_error_matrix.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; updated runtime helper, 11.3 runner, 11.3
  validator, and regression gate validator compile without writing bytecode.
- Validation command:
  `cc -std=c11 -Wall -Wextra -Werror flux/runtime/llamacpp_c_api_generate_smoke.c $(pkg-config --cflags --libs llama ggml) -o /tmp/llamacpp_c_api_generate_smoke_11_3_compile_check`.
- Validation result: passed; the shared native generate harness still compiles
  against installed `llama` and `ggml` after adding failure injection and
  dynamic cleanup-order reporting.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_native_generate_error_matrix.py --output benchmarks/c_api_native_generate_error_matrix.json --threads 4 --timeout 120`.
- Validation result: passed; wrote the 11.3 structured error matrix JSON using
  only the existing approved TinyLlama base and Law LoRA fixture pair under
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_native_generate_error_matrix.py`.
- Validation result: passed; validator checked source markers, structured
  error responses, no CLI fallback markers, bounded token budgets, native
  return codes/failure stages, partial-generation cleanup, handle release
  accounting, and reran the matrix to a temporary JSON file without changing
  repo status.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_generate_smoke.py`.
- Validation result: passed; 11.1 success-path native generation remains valid
  after the harness changes.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_backend_adapter.py`.
- Validation result: passed; 11.2 Flux-facing C API native generation remains
  native, has `fallback_backend=null`, and still has no CLI fallback command.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; regression gate manifest includes the 11.3
  validator and whitespace checks are clean.
- Validation command:
  `before=$(mktemp /tmp/flux-11-3-status-before.XXXXXX); after=$(mktemp /tmp/flux-11-3-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; rc=$?; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; diff_rc=$?; rm -f "$before" "$after"; if [ "$rc" -ne 0 ]; then exit "$rc"; fi; exit "$diff_rc"`.
- Validation result: passed; full 2T adapter runtime gate completed with the
  new 11.3 validator and left tracked, untracked, and ignored worktree
  snapshots unchanged.
- Validation scope note: no fixture download was performed, no model file was
  written to the system disk, no old Phase 8.4/8.5/9.3/10.x/11.1/11.2
  implementation work was repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 11.3. After
  `TEST_AGENT_PASS`, proceed to 11.4 Native Generate Benchmark Guardrail; keep
  scope on the 2T disk-resident adapter runtime.

### 2026-07-08 Test Agent Result - Native Generation Error Matrix

- Task id: 11.3 Native Generation Error Matrix.
- Test result: `TEST_AGENT_PASS`.
- Read-only verification:
  - `python3 -m py_compile` for `adpt_v1.py`, the 11.3 runner, 11.3
    validator, and regression gate validator passed with bytecode disabled.
  - `cc -std=c11 -Wall -Wextra -Werror` compiled
    `flux/runtime/llamacpp_c_api_generate_smoke.c` against installed
    `llama`/`ggml`.
  - `bash -n scripts/validate_2t_adapter_runtime.sh` passed.
  - The 11.3 runner was replayed to a temporary JSON output under `/tmp`.
  - `python3 flux/tests/validate_llamacpp_c_api_native_generate_error_matrix.py`
    passed, including its temporary matrix replay and worktree status check.
  - 11.1 generate smoke validator, 11.2 C API backend adapter validator,
    regression gate validator, `git diff --check`, and the full
    `scripts/validate_2t_adapter_runtime.sh` all passed.
  - Supplemental JSON inspection confirmed all 7 cases have expected error
    code/failure stage/token counts, no CLI fallback, bounded token budget,
    empty detach state, and all acquired handles released.
- Next unblocked task: 11.4 Native Generate Benchmark Guardrail.

### 2026-07-08 Round - Native Generate Benchmark Guardrail

- Task id: 11.4 Native Generate Benchmark Guardrail.
- Artifact paths:
  - `flux/tests/run_llamacpp_c_api_native_generate_benchmark_guardrail.py`
  - `flux/tests/validate_llamacpp_c_api_native_generate_benchmark_guardrail.py`
  - `benchmarks/c_api_native_generate_benchmark_guardrail.json`
  - `docs/native-generate-benchmark-guardrail.md`
  - `docs/native-generate-benchmark-guardrail.schema.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added a compact 11.4 guardrail benchmark for the Flux-facing
  `backend="llama.cpp-c-api"` native generation path. The runner reads existing
  Phase 9 CLI, Phase 10 C API attach/detach, and Phase 11 native generate
  baseline JSON, then runs one current native C API `Model.generate` sample
  without invoking `llama-cli`. The output schema records load, attach, prompt
  decode, first token, generation, total generation wall time, detach, RSS,
  mapped MiB, tokens/sec, detach state, token budget bounds, and no-fallback
  flags. The threshold policy is intentionally conservative: hard failures are
  limited to schema/safety/resource-unit regressions, while performance ratios
  are baseline observations.
- Benchmark result:
  - Output: `benchmarks/c_api_native_generate_benchmark_guardrail.json`.
  - Current native row: `load_ms=11.839417`, `attach_ms=203.325083`,
    `prompt_decode_ms=55.367`, `first_token_ms=55.521`,
    `generate_ms=149.109`, `total_generation_ms=2114.203459`,
    `detach_ms=0.011167`, `rss_mib=562.265625`,
    `mapped_mib=469.343079`, `tokens_per_second=40.23902`,
    `generated_tokens=6`, `max_tokens=6`.
  - Guardrails: `hard_failures=[]`, `soft_observations=[]`,
    `mode=baseline_recording_conservative`.
  - Comparisons include native current vs Phase 9 CLI, Phase 10 C API
    attach/detach, and Phase 11 native baseline rows.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_llamacpp_c_api_native_generate_benchmark_guardrail.py flux/tests/validate_llamacpp_c_api_native_generate_benchmark_guardrail.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; 11.4 runner, validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_llamacpp_c_api_native_generate_benchmark_guardrail.py --output benchmarks/c_api_native_generate_benchmark_guardrail.json --prompt "Say ok." --tokens 6 --ctx-size 128 --threads 4 --timeout 60`.
- Validation result: passed; wrote the 11.4 guardrail benchmark JSON using
  only the existing approved TinyLlama base and Law LoRA fixture pair under
  `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_llamacpp_c_api_native_generate_benchmark_guardrail.py`.
- Validation result: passed; validator checked schema/policy docs, baseline
  source rows, current C API native generate detail, no CLI fallback, bounded
  token budget, empty detach state, plausible RSS/mapped MiB units, guardrail
  comparisons, and a temporary runner replay outside the repo that left the
  worktree status unchanged.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, regression gate manifest, and
  whitespace checks are clean.
- Validation scope note: no fixture download was performed, no model file was
  written to the system disk, old Phase 8.4/8.5/9.3/10.x/11.1/11.2/11.3
  implementation work was not repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 11.4. After
  `TEST_AGENT_PASS`, select the next mainline 2T disk-resident runtime task;
  keep scope on disk-resident parameter/adapters/expert-pool runtime work, not
  OS/app runtime.

### 2026-07-08 Test Agent Result - Native Generate Benchmark Guardrail

- Task id: 11.4 Native Generate Benchmark Guardrail.
- Test result: `TEST_AGENT_PASS`.
- Read-only verification:
  - `python3 -m py_compile` for the 11.4 runner, 11.4 validator, and
    regression gate validator passed with bytecode disabled.
  - The 11.4 runner was replayed with output redirected to `/tmp`, prompt
    `Say ok.`, 6 tokens, ctx 128, 4 threads, and timeout 60.
  - `python3 flux/tests/validate_llamacpp_c_api_native_generate_benchmark_guardrail.py`
    passed, including temporary runner replay and worktree status check.
  - `bash -n scripts/validate_2t_adapter_runtime.sh`,
    `python3 flux/tests/validate_regression_gate.py`, `git diff --check`, and
    full `scripts/validate_2t_adapter_runtime.sh` passed with before/after
    tracked, untracked, and ignored status snapshots unchanged.
  - Supplemental schema/payload consistency checks passed.
  - Supplemental trailing whitespace and conflict-marker scan for 11.4 files
    passed.
- Next unblocked task: 12.1 Router/Registry/Cache Native Generate E2E.

### 2026-07-08 Round - Router/Registry/Cache Native Generate E2E

- Task id: 12.1 Router/Registry/Cache Native Generate E2E.
- Artifact paths:
  - `flux/tests/run_router_registry_cache_native_generate_e2e.py`
  - `flux/tests/validate_router_registry_cache_native_generate_e2e.py`
  - `benchmarks/router_registry_cache_native_generate_e2e.json`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added the Phase 12.1 end-to-end dynamic adapter control-plane trace.
  The runner accepts a prompt, routes it through the existing `KeywordRouter`
  and `AdapterRegistry`, selects the Law LoRA ADPT, opens the selected package
  through `AdapterCache.get_with_accounting()` / `MMapAdapter`, then calls
  `Model.open(..., backend="llama.cpp-c-api") -> attach_adapter -> generate ->
  detach_adapter`. The trace records router decision, selected adapter
  metadata/path, registry status/domain/version, cache hit/miss and resident
  item accounting, native generation detail, benchmark row, and detach/cache
  cleanup state.
- Trace result:
  - Output: `benchmarks/router_registry_cache_native_generate_e2e.json`.
  - Selected adapter: `law_tinyllama_real_lora_v1`, domain `law`, status
    `candidate`, version `v1`, base
    `tinyllama-1.1b-chat-v1.0.Q2_K`.
  - Cache: first lookup `cache_hit=false`, `cache_miss=true`,
    `cache_items_after_lookup=1`, `cache_items_after_close=0`,
    `mapped_bytes=1728`, `estimated_resident_bytes=1728`.
  - Native C API: `fallback_backend=null`, `generated_tokens=6`,
    `max_tokens=6`, `model_use_mmap=true`, `model_use_mlock=false`,
    `model_n_gpu_layers=0`, generated text `" 1. A contract is"`.
  - Benchmark row: `load_ms=5.367792`, `mmap_ms=2.109792`,
    `attach_ms=200.814875`, `prompt_decode_ms=112.86`,
    `first_token_ms=112.917`, `generate_ms=214.034`,
    `detach_ms=0.012583`, `rss_mib=562.234375`,
    `mapped_mib=469.343079`, `tokens_per_second=28.032929`.
  - Cleanup: detach left `attached_adapters=[]`, cache close left
    `cache_items=0` and `mapped_bytes=0`, native cleanup order remained
    `llama_sampler_free,llama_batch_free_generation,llama_batch_free_prompt,llama_set_adapters_lora_NULL,llama_adapter_lora_free,llama_free,llama_model_free,llama_backend_free`.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_router_registry_cache_native_generate_e2e.py flux/tests/validate_router_registry_cache_native_generate_e2e.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the 12.1 runner, validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_router_registry_cache_native_generate_e2e.py --output benchmarks/router_registry_cache_native_generate_e2e.json --prompt "Name one legal term about contract law." --tokens 6 --ctx-size 128 --threads 4 --timeout 60`.
- Validation result: passed; wrote the 12.1 trace using only the existing
  approved TinyLlama base and Law LoRA ADPT/GGUF fixture pair, with no fixture
  download and no model writes to the system disk.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_router_registry_cache_native_generate_e2e.py`.
- Validation result: passed; validator checked stable trace schema, bounded
  token budget, `fallback_backend=null`, no CLI fallback markers, selected ADPT
  resolution to the approved real Law LoRA bridge, registry/router decision,
  cache accounting consistency, benchmark row, detach/cache cleanup, and a
  temporary runner replay outside the repo that left worktree status unchanged.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_adapter_router.py && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_adapter_embedding_router.py`.
- Validation result: passed; existing Router v0/v1 validations remain stable.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, regression gate manifest, and
  whitespace checks are clean.
- Validation command:
  `before=$(mktemp /tmp/flux-12-1-status-before.XXXXXX); after=$(mktemp /tmp/flux-12-1-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; rc=$?; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; diff_rc=$?; rm -f "$before" "$after"; if [ "$rc" -ne 0 ]; then exit "$rc"; fi; exit "$diff_rc"`.
- Validation result: passed; the full 2T adapter runtime gate completed with
  the new 12.1 validator and left tracked, untracked, and ignored worktree
  snapshots unchanged.
- Validation scope note: no fixture download was performed, no model file was
  written to the system disk, old Phase 8.4/8.5/9.3/10.x/11.x implementation
  work was not repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 12.1.

### 2026-07-08 Test Agent Result - Router/Registry/Cache Native Generate E2E

- Task id: 12.1 Router/Registry/Cache Native Generate E2E.
- Test result: `TEST_AGENT_PASS`.
- Read-only verification:
  - `python3 -m py_compile` for the 12.1 runner, 12.1 validator, and
    regression gate validator passed with bytecode disabled.
  - The 12.1 runner was replayed with output redirected to `/dev/null`,
    prompt `Name one legal term about contract law.`, 6 tokens, ctx 128,
    4 threads, and timeout 60.
  - `python3 flux/tests/validate_router_registry_cache_native_generate_e2e.py`
    passed, including temporary runner replay and worktree status check.
  - Existing Router v0/v1 validators passed.
  - `bash -n scripts/validate_2t_adapter_runtime.sh`,
    `python3 flux/tests/validate_regression_gate.py`, `git diff --check`, and
    the full `scripts/validate_2t_adapter_runtime.sh` passed with before/after
    tracked, untracked, and ignored status snapshots unchanged.
  - Supplemental direct `run_trace()` with an alternate legal prompt and
    `tokens=2` confirmed `law_tinyllama_real_lora_v1`,
    `generated_tokens=2`, `fallback_backend=null`, cache closed to `0`, and
    no `llama-cli` marker.
- Next unblocked task: 13.1 Source Manifest and License Gate.

### 2026-07-08 Round - Source-Gated Tiny Training Pack

- Task id: 13.2 Source-Gated Tiny Training Pack.
- Artifact paths:
  - `docs/source-gated-training-pack.md`
  - `docs/source-gated-training-pack.schema.json`
  - `docs/training-data-source-policy.md`
  - `docs/training-data-source-manifest.schema.json`
  - `flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json`
  - `flux/tests/fixtures/training_pipeline/source_manifest/invalid_trainable_unknown_license.json`
  - `flux/tests/fixtures/training_pipeline/source_gated_pack/train.jsonl`
  - `flux/tests/fixtures/training_pipeline/source_gated_pack/eval.jsonl`
  - `flux/tests/fixtures/training_pipeline/source_gated_pack/tiny_2t_smoke_pack.v1.json`
  - `flux/tests/validate_training_data_source_manifest.py`
  - `flux/tests/validate_source_gated_training_pack.py`
  - `flux/tests/validate_regression_gate.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `docs/2t-ai-runtime-progress.md`
- Result: materialized a deterministic local source-gated tiny train/eval pack
  from the 13.1 source manifest without adding external data. The train split
  contains only the four repo-authored smoke rows whose `source_id` is known,
  `trainable=true`, license and permission status are explicit, and
  `allowed_uses` includes both `train_smoke` and `training`. The eval split
  contains only the four golden rows as regression references. Golden rows are
  not present in the train split.
- Pack manifest result:
  - Pack id/version/date: `2t-source-gated-smoke-pack` / `1.0.0` /
    `2026-07-08`.
  - Domains: `code` and `security`.
  - Source manifest reference:
    `flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json`
    with sha256 `723a8d851cba410a0040ea7e00a0224e8f4a2531036353b6ae424aa89accf75e`.
  - Train materialization: 4 rows, 728 bytes, sha256
    `e5e21b168be57de6ffcd3d700e4f182bf7e63395584c1f65f7be0e4cfcc95b0c`.
  - Eval materialization: 4 rows, 746 bytes, sha256
    `af8eb31b1dc535c76aa2ac39471e13f0d22647da4b0bade378df7ba85b9f8330`.
  - Total materialized pack size: 1474 bytes under the 8192 byte fixture
    limit and the 16 KiB hard validator limit.
- Validator behavior:
  - Checks pack doc and schema presence.
  - Revalidates the source manifest and source manifest hash reference.
  - Recomputes source row hashes and byte counts from the original raw/golden
    JSONL files.
  - Recomputes materialized train/eval JSONL hashes and byte counts.
  - Requires deterministic row ordering and unique row IDs.
  - Requires training rows to be source-gated smoke fixtures with explicit
    training allowed uses.
  - Requires eval rows to be golden regression fixtures and `trainable=false`.
  - Rejects runtime-only model/adapter fixtures, historical inventory-only
    artifacts, unknown-license sources, golden rows in train, duplicate row
    IDs, missing `source_id`, stale source row hashes, stale pack row hashes,
    and oversized local test packs.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_training_data_source_manifest.py flux/tests/validate_source_gated_training_pack.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the source manifest validator, new pack validator,
  and regression gate validator compile.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_training_data_source_manifest.py && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_source_gated_training_pack.py`.
- Validation result: passed; the source manifest, explicit training allowed
  uses, source-gated pack, row/file hashes, byte counts, and negative rejection
  matrix all validated.
- Validation command:
  `python3 -m json.tool docs/training-data-source-manifest.schema.json >/tmp/training-data-source-manifest.schema.pretty && python3 -m json.tool docs/source-gated-training-pack.schema.json >/tmp/source-gated-training-pack.schema.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json >/tmp/local_source_manifest.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/invalid_trainable_unknown_license.json >/tmp/invalid_source_manifest.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_gated_pack/tiny_2t_smoke_pack.v1.json >/tmp/tiny_2t_smoke_pack.pretty`.
- Validation result: passed; all updated source/pack JSON schema and manifest
  fixtures parse as valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; the regression gate shell syntax is valid and the
  gate manifest includes `validate_source_gated_training_pack.py`.
- Validation command: `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation scope note: no web scraping was performed, no model or dataset was
  downloaded, no model file was written to the system disk, no large-scale
  training was started, old Phase 8.4/8.5/9.3/10.x/11.x/12.1 implementation
  work was not repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 13.2 Source-Gated Tiny
  Training Pack.

### 2026-07-08 Test Agent Result Sync - Source-Gated Tiny Training Pack

- Task id: 13.2 Source-Gated Tiny Training Pack test-agent status sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
- Result: synced the progress header with
  `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`, which reports
  `TEST_AGENT_PASS` for 13.2. The status list now records 14.1 Tiny LoRA
  Training Preflight as the next Ready Queue item after the source-gated tiny
  training pack passed read-only validation. The next step remains a 2T
  disk-resident runtime/training milestone, not OS/app runtime work.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_training_data_source_manifest.py flux/tests/validate_source_gated_training_pack.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the 13.1 source manifest validator, 13.2
  source-gated pack validator, and regression gate validator compile without
  writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_training_data_source_manifest.py && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_source_gated_training_pack.py`.
- Validation result: passed; source manifest gating and the 13.2 tiny train/eval
  pack both validate.
- Validation command:
  `python3 -m json.tool docs/training-data-source-manifest.schema.json >/tmp/training-data-source-manifest.schema.pretty && python3 -m json.tool docs/source-gated-training-pack.schema.json >/tmp/source-gated-training-pack.schema.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/local_source_manifest.json >/tmp/local_source_manifest.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_manifest/invalid_trainable_unknown_license.json >/tmp/invalid_source_manifest.pretty && python3 -m json.tool flux/tests/fixtures/training_pipeline/source_gated_pack/tiny_2t_smoke_pack.v1.json >/tmp/tiny_2t_smoke_pack.pretty`.
- Validation result: passed; all source/pack schemas and manifests parse as
  valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, regression gate manifest, and
  whitespace checks are clean.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed successfully with `validate_source_gated_training_pack.py` included.
- Validation scope note: no web scraping was performed, no model or dataset was
  downloaded, no model file was written to the system disk, no large-scale
  training was started, old Phase 8.4/8.5/9.3/10.x/11.x/12.1 implementation
  work was not repeated, and no OS/app runtime work was added.
- Next unblocked task: 14.1 Tiny LoRA Training Preflight.

### 2026-07-08 Round - Tiny LoRA Training Preflight

- Task id: 14.1 Tiny LoRA Training Preflight.
- Artifact paths:
  - `docs/tiny-lora-training-preflight.md`
  - `benchmarks/tiny_lora_training_preflight.json`
  - `flux/tests/run_tiny_lora_training_preflight.py`
  - `flux/tests/validate_tiny_lora_training_preflight.py`
  - `scripts/validate_2t_adapter_runtime.sh`
  - `flux/tests/validate_regression_gate.py`
  - `docs/2t-ai-runtime-progress.md`
- Result: added a read-only tiny LoRA training preflight for the next real
  adapter-training smoke. The runner checks local training backends, scans the
  two approved 2T plan volumes for trainable base model candidates and
  inference-only GGUF fixtures, inventories historical adapter training
  artifacts, revalidates the 13.2 source-gated tiny training pack, and emits a
  deterministic JSON decision report. It does not install packages, download
  models/data, start training, or write model files to the system disk.
- Backend result:
  - External MLX venv found at
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/.venv-mlx`; recorded `mlx`
    `0.31.2`, `mlx-lm` `0.31.3`, and `mlx_lm.lora` support for `--model`,
    `--train`, `--data`, `--adapter-path`, and `--iters`.
  - Active Python has `transformers` and `torch`, but PEFT/Transformers
    training is not selected because `peft`, `datasets`, and `accelerate` are
    missing.
  - Homebrew `llama-finetune` is present with llama.cpp version `9010`, but it
    is not selected because the approved TinyLlama GGUF fixture remains
    runtime/inference-only for this phase.
- Model/artifact inventory result:
  - Trainable base format candidate found:
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/hf_cache/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit/snapshots/4f83f8f146fdf28b512a06562b671d7af4fab457`,
    classified as an MLX/HF safetensors snapshot with local Qwen2 config,
    tokenizer files, and `1736293090` bytes of local model weights.
  - TinyLlama base GGUF and TinyLlama Law GGUF LoRA under
    `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures` are explicitly
    classified as inference-only/runtime-only, not trainable base formats.
  - Historical MLX adapter artifacts remain inventory-only: 30
    `*adapters.safetensors` files and 7 `adapter_config.json` files under
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/candidate`.
- Dataset/preflight decision result:
  - The required 13.2 source-gated pack is readable, tiny, source-gated, and
    hash-stable: 4 train rows, 4 eval rows, 1474 total materialized bytes, with
    the expected train/eval SHA-256 values.
  - Selected next path:
    `mlx_lm_lora_external_venv_local_qwen2_5_3b_4bit`.
  - No blocked prerequisites were found for the selected path. The next task
    should materialize an MLX data directory from the 13.2 pack only, under
    `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2`,
    then run a one-iteration bounded MLX LoRA smoke with offline Hugging Face
    environment variables and an external adapter output directory.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_lora_training_preflight.py flux/tests/validate_tiny_lora_training_preflight.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; 14.1 runner, validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/run_tiny_lora_training_preflight.py --output benchmarks/tiny_lora_training_preflight.json`.
- Validation result: passed; wrote the deterministic preflight JSON report.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; validator checked doc/source guardrails,
  no-install/no-download/no-training safety flags, backend availability and
  missing items, trainable base vs inference-only GGUF classification,
  historical artifact counts, 13.2 pack hashes, selected MLX path, offline
  environment template, regression gate entry, deterministic report rebuild,
  and a temporary CLI replay that left the worktree status unchanged.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_lora_training_preflight.json >/tmp/tiny_lora_training_preflight.pretty`.
- Validation result: passed; the preflight report parses as valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, gate manifest, and whitespace checks
  are clean.
- Validation command:
  `before=$(mktemp /tmp/flux-14-1-status-before.XXXXXX); after=$(mktemp /tmp/flux-14-1-status-after.XXXXXX); git status --short --ignored --untracked-files=all > "$before"; PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh; rc=$?; git status --short --ignored --untracked-files=all > "$after"; diff -u "$before" "$after"; diff_rc=$?; rm -f "$before" "$after"; if [ "$rc" -ne 0 ]; then exit "$rc"; fi; exit "$diff_rc"`.
- Validation result: passed; the full 2T adapter runtime regression gate
  completed with the new 14.1 validator and left tracked, untracked, and
  ignored worktree snapshots unchanged.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no model file was written to the system disk, no
  training was started, old Phase 8.4/8.5/9.3/10.x/11.x/12.1/13.x work was not
  repeated, and no OS/app runtime work was added.
- Next unblocked task: run the read-only test agent for 14.1 Tiny LoRA
  Training Preflight. After `TEST_AGENT_PASS`, proceed to 14.2 Tiny MLX LoRA
  Training Smoke.

### 2026-07-08 Test Agent Result Sync - Tiny LoRA Training Preflight

- Task id: 14.1 Tiny LoRA Training Preflight test-agent status sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
- Result: synced the progress header with
  `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`, which reports
  `TEST_AGENT_PASS` for 14.1. The status list now marks 14.1 done with the
  latest read-only test-agent result recorded, and the Ready Queue advances to
  `14.2 Tiny MLX LoRA Training Smoke`. Added the 14.2 task definition to keep
  the next training smoke bounded to the 14.1-selected local MLX path, the 13.2
  source-gated tiny pack, offline environment variables, and the external 2T
  plan run root.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_lora_training_preflight.py flux/tests/validate_tiny_lora_training_preflight.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the 14.1 runner, 14.1 validator, and regression
  gate validator compile without writing bytecode.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; the selected MLX path, source-gated pack hashes,
  trainable-base vs GGUF inference-only classification, no-install/no-download
  guardrails, deterministic report replay, and regression gate entry still
  validate.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_lora_training_preflight.json >/tmp/tiny_lora_training_preflight.pretty`.
- Validation result: passed; the 14.1 machine-readable preflight report parses
  as valid JSON.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py && git diff --check`.
- Validation result: passed; shell syntax, regression gate manifest, and
  whitespace checks are clean after the progress/task-tree sync.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no model file was written to the system disk, no
  training was started, old Phase 8.4/8.5/9.3/10.x/11.x/12.1/13.x/14.1
  implementation work was not repeated, and no OS/app runtime work was added.
- Next unblocked task: 14.2 Tiny MLX LoRA Training Smoke.

### 2026-07-08 Round - 14.2 Artifact Reuse Validation

- Task id: 14.2 Tiny MLX LoRA Training Smoke.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/tiny-mlx-lora-training-smoke.md`
  - `benchmarks/tiny_mlx_lora_training_smoke.json`
  - `flux/tests/run_tiny_mlx_lora_training_smoke.py`
  - `flux/tests/validate_tiny_mlx_lora_training_smoke.py`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapters.safetensors`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/logs/mlx_lora_training_smoke.log`
- Result: the external 14.2 run root was already non-empty and contained the
  bounded MLX LoRA smoke outputs, so this round did not rerun training or
  overwrite any external artifact. The existing 14.2 implementation remains
  bound to the 14.1-selected MLX path, the 13.2 source-gated tiny pack, offline
  Hugging Face variables, the external 2T plan run root, and the one-iteration
  bounded command.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_mlx_lora_training_smoke.py flux/tests/validate_tiny_mlx_lora_training_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; the 14.2 runner, 14.2 validator, and regression
  gate validator compile without writing bytecode.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_training_smoke.json`.
- Validation result: passed; the 14.2 training smoke report parses as valid
  JSON.
- Validation command:
  `python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`.
- Validation result: passed; the external 14.2 candidate training manifest
  parses as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; validator confirmed source-gated data derivation,
  selected 14.1 MLX path and local base snapshot, offline environment,
  bounded command settings, external-only artifact paths, adapter hashes,
  candidate manifest binding, and regression gate entry.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.2
  validator.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; regression gate shell syntax is valid.
- Validation command:
  `git diff --check`.
- Validation result: passed; whitespace checks are clean.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no training was rerun, no external 14.2 artifact was
  overwritten, no model file was written to the system disk, old Phase
  8.4/8.5/9.3/10.x/11.x/12.1/13.x/14.1 work was not repeated, and no OS/app
  runtime work was added.
- Next unblocked task: run the read-only test agent for 14.2 Tiny MLX LoRA
  Training Smoke. After `TEST_AGENT_PASS`, proceed to 14.3 Tiny MLX LoRA
  Candidate Runtime Bridge.

### 2026-07-08 Round - 14.2 Scope Cleanup Rework

- Task id: 14.2 Tiny MLX LoRA Training Smoke rework for test-agent
  `TEST_AGENT_FAIL`.
- Artifact paths:
  - `flux/CMakeLists.txt`
  - `benchmarks/tiny_lora_training_preflight.json`
  - `benchmarks/tiny_mlx_lora_training_smoke.json`
  - `docs/2t-ai-runtime-progress.md`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/rework_backups/14_2_scope_cleanup_20260708/out_of_scope_tracked_before_cleanup.patch`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/rework_backups/14_2_scope_cleanup_20260708/out_of_scope_untracked_files.txt`
  - `/Volumes/Mac/2T训练ai计划/adapter-runtime/rework_backups/14_2_scope_cleanup_20260708/out_of_scope_untracked_files.tgz`
- Result: fixed the test-agent route-alignment blocker by removing the
  out-of-scope App/native-app/FluxOS work from the active worktree while
  preserving it outside the repo as a backup patch/archive. The cleanup restored
  the tracked `.DS_Store`, `vscode-flux/.DS_Store`,
  `flux/src/{apc.h,codegen.h,lsp.h,mir.h,stdlib.cpp}`, `flux/README.md`,
  `fluxos/Makefile`, and `fluxos/fluxos_flat.asm` changes, removed the
  `native_app_smoke` target from `flux/CMakeLists.txt`, and moved 129
  out-of-scope untracked App/FluxOS files out of the worktree.
- Result: refreshed the canonical 14.1 preflight report after the cleanup
  changed the local training-script inventory, then rebound only the 14.2
  report and external candidate manifest preflight SHA-256 fields. The existing
  MLX LoRA adapter artifacts, training log, materialized source-gated dataset,
  and non-empty external 14.2 run root were not rerun or overwritten.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/run_tiny_mlx_lora_training_smoke.py flux/tests/validate_tiny_mlx_lora_training_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; 14.2 runner, 14.2 validator, and regression gate
  validator compile without writing bytecode.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_lora_training_preflight.json >/tmp/tiny_lora_training_preflight.pretty && python3 -m json.tool benchmarks/tiny_mlx_lora_training_smoke.json >/tmp/tiny_mlx_lora_training_smoke.pretty && python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json >/tmp/tiny_mlx_lora_candidate_manifest.pretty`.
- Validation result: passed; refreshed preflight JSON, 14.2 report JSON, and
  external candidate manifest JSON all parse.
- Validation command:
  `git diff --name-only | rg '(^|/)(\.DS_Store)$|^flux/src/(stdlib.cpp|codegen.h|apc.h|lsp.h)$|^fluxos/' || true` and
  `git ls-files --others --exclude-standard | rg '^(flux/apps/|flux/docs/native-aot.md|flux/examples/native_app.flux|flux/tests/(native_app_smoke.sh|expected_(asset_bundle|http_surface|launchboard|multi_route|native_app|serve_once|serve_routes|static_dashboard)|unsupported_(app_|builtin_aot|file_write_aot|reg_pressure_aot))|fluxos/(docs|generated|kernel|kpkg|sim)/)' || true`.
- Validation result: passed; both route-alignment checks produced no output
  after cleanup.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_lora_training_preflight.py`.
- Validation result: passed; refreshed 14.1 preflight is reproducible from the
  cleaned current machine state.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; 14.2 report, source-gated data derivation,
  bounded offline command, adapter artifact hashes, and candidate manifest
  binding validate after the metadata rebind.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; regression gate manifest includes the 14.1 and
  14.2 validators.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && git diff --check`.
- Validation result: passed; shell syntax and whitespace checks are clean.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 scripts/validate_2t_adapter_runtime.sh`.
- Validation result: passed; full 2T adapter runtime regression gate completed
  after the scope cleanup and preflight/report rebinding.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no 14.2 training was rerun, no existing adapter
  artifact was overwritten, no model file was written to the system disk, and
  no OS/app runtime work remains in the active diff for this round.
- Next unblocked task: run the read-only test agent for 14.2 Tiny MLX LoRA
  Training Smoke. After `TEST_AGENT_PASS`, proceed to 14.3 Tiny MLX LoRA
  Candidate Runtime Bridge.

### 2026-07-09 Round - 14.2 Test-Agent Status Sync

- Task id: 14.2 Tiny MLX LoRA Training Smoke test-agent status sync.
- Artifact paths:
  - `docs/2t-ai-runtime-progress.md`
  - `docs/2t-ai-runtime-task-breakdown.md`
  - `/Users/rsnew/.telegram-codex-bot/auto-continue-test-last.txt`
- Result: read the required goal, task-breakdown, progress, and
  auto-continue test-agent files at round start. The auto-continue test-agent
  file begins with `TEST_AGENT_PASS`, so there is no 14.2 failure to repair.
  The progress status now records 14.2 as test-agent-passed and advances the
  Ready Queue to `14.3 Tiny MLX LoRA Candidate Runtime Bridge`.
- Result: did not rerun the 14.2 training runner because the external run root
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2`
  already exists and is non-empty. Existing adapter artifacts, source-gated
  materialized data, training log, benchmark report, and candidate manifest
  were left untouched.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile flux/tests/validate_tiny_mlx_lora_training_smoke.py flux/tests/validate_regression_gate.py`.
- Validation result: passed; 14.2 validator and regression gate validator
  compile without writing bytecode.
- Validation command:
  `python3 -m json.tool benchmarks/tiny_mlx_lora_training_smoke.json >/tmp/tiny_mlx_lora_training_smoke.status_sync.pretty && python3 -m json.tool /Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json >/tmp/tiny_mlx_lora_candidate_manifest.status_sync.pretty`.
- Validation result: passed; the 14.2 training smoke report and external
  candidate training manifest parse as valid JSON.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_tiny_mlx_lora_training_smoke.py`.
- Validation result: passed; source-gated data derivation, selected 14.1 MLX
  path and local base snapshot, offline environment, bounded command settings,
  external-only artifact paths, adapter hashes, candidate manifest binding, and
  regression gate entry validate.
- Validation command:
  `PYTHONDONTWRITEBYTECODE=1 python3 flux/tests/validate_regression_gate.py`.
- Validation result: passed; the regression gate manifest includes the 14.2
  validator and self-checks.
- Validation command:
  `bash -n scripts/validate_2t_adapter_runtime.sh && git diff --check`.
- Validation result: passed; regression gate shell syntax and whitespace
  checks are clean.
- Validation scope note: no package installation was performed, no model or
  dataset was downloaded, no training was rerun, no external 14.2 artifact was
  overwritten, no model file was written to the system disk, and no OS/app
  runtime work was added.
- Next unblocked task: 14.3 Tiny MLX LoRA Candidate Runtime Bridge.
