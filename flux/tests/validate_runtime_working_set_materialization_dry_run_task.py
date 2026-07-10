#!/usr/bin/env python3
"""Validate the Phase 15.17 materialization dry-run task definition."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
PROGRESS = ROOT / "docs" / "2t-ai-runtime-progress.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

TASK_ID = "15.17 Runtime Working Set Materialization Dry-Run Contract"
PREVIOUS_TASK_ID = "15.16 Runtime Active Working Set Plan Contract"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
VALIDATOR_NAME = "validate_runtime_working_set_materialization_dry_run_task.py"


def normalized(text: str) -> str:
    return " ".join(text.split())


def extract_section(text: str, heading: str, next_heading_prefix: str) -> str:
    start = text.find(heading)
    if start == -1:
        raise AssertionError(f"missing heading: {heading}")
    end = text.find(next_heading_prefix, start + len(heading))
    if end == -1:
        end = len(text)
    return text[start:end]


def task_section(text: str) -> str:
    heading = f"### {TASK_ID}"
    start = text.find(heading)
    if start == -1:
        raise AssertionError(f"Phase 15 task tree missing heading: {heading}")
    next_phase = text.find("\n### ", start + len(heading))
    ready_queue = text.find("\n## Ready Queue", start + len(heading))
    candidates = [idx for idx in (next_phase, ready_queue) if idx != -1]
    end = min(candidates) if candidates else len(text)
    return text[start:end]


def validate_task_tree() -> None:
    text = TASK_TREE.read_text(encoding="utf-8")
    section = task_section(text)
    compact = normalized(section).lower()
    required_terms = [
        "deterministic no-side-effect runtime working-set materialization dry-run contract",
        "accepted 15.16 active working-set plan",
        "single-user local server",
        "disk-resident parameter refs",
        "ordered handle/cache/mmap decisions",
        "later runtime executor",
        "not a model loader",
        "mmap opener",
        "file reader",
        "backend runner",
        "artifact reader",
        "ledger appender",
        "daemon",
        "gui",
        "os shell",
        "app runtime",
        "supervisor",
        "`materialization_dry_run_id`",
        "`job_id`",
        "`created_at`",
        "`working_set_plan_hash`",
        "`audit_snapshot_hash`",
        "`prompt_hash`",
        "`backend`",
        "`base_model_id`",
        "`adapter_ids`",
        "`cache_policy`",
        RUNTIME_ROOT.lower(),
        "`runtime_resource_snapshot`",
        "`materialization_steps`",
        "`cache_decisions`",
        "`cleanup_plan`",
        "`expected_open_handles`",
        "`expected_mmap_bytes`",
        "`expected_resident_bytes`",
        "structured `blocked_reasons`",
        "external path refs",
        "step id",
        "item id",
        "item kind",
        "source index",
        "external `path_ref`",
        "expected byte count",
        "cache key",
        "`reuse_cached_handle`",
        "`would_mmap_open`",
        "`would_read_through_cache`",
        "`would_skip_blocked`",
        "open mode",
        "attach order",
        "lifecycle state",
        "cleanup action",
        "must not inline prompt text",
        "generated response text",
        "model weights",
        "adapter payloads",
        "payload bytes",
        "opened handles",
        "copied external runtime state",
        "file contents",
        "reject missing or mismatched 15.16 fields",
        "unaccepted working-set plan",
        "fixed-root mismatches",
        "repo-local or system-disk payload refs",
        "non-external model/adapter refs",
        "duplicate cache keys or handle ids",
        "steps that do not match 15.16 `load_order`",
        "unbounded handle counts",
        "exceed the 15.16 plan",
        "unknown cache actions",
        "backend invocation",
        "generation",
        "ledger append",
        "artifact mutation",
        "real mmap/open/read",
        "download",
        "training",
        "model copy",
        "deterministic `would_accept_materialization_dry_run`",
        "`materialization_dry_run_hash`",
        "compact metadata",
        "ordered cache decisions",
        "cleanup intent",
        "must not open artifact files",
        "mmap/load model weights",
        "mmap/load adapter payloads",
        "invoke a backend",
        "mutate the external runtime root",
        "build gui/os shell/app runtime",
        "run training",
        "download data/models",
        "copy model payloads",
        "perform generation",
        "repository fixtures must remain tiny",
        "large adapter payloads",
        "private prompt text",
        "materialization dry-run contract doc",
        "helper",
        "tiny fixture",
        "validator",
        "regression-gate entry",
        "15.16 active-working-set binding",
        "bounded handle/cache/mmap/resident budgets",
        "no fixture mutation",
        "no payload files",
        "no side effects",
        "no gui/os/app/daemon/supervisor scope",
    ]
    missing = [term for term in required_terms if term not in compact]
    if missing:
        raise AssertionError(f"15.17 task definition missing terms: {missing}")

    sequence = (
        "After 15.16 completes and the read-only test agent reports "
        "`TEST_AGENT_PASS`: - 15.17 Runtime Working Set Materialization Dry-Run Contract"
    )
    if normalized(sequence) not in normalized(text):
        raise AssertionError("Phase 15 dependency sequence must expose 15.17 after 15.16 test pass")


def validate_progress_sync() -> None:
    text = PROGRESS.read_text(encoding="utf-8")
    compact = normalized(text)

    done_section = extract_section(text, "### Done", "\n### In Progress")
    ready_section = extract_section(text, "### Ready", "\n### Blocked")
    latest_section = extract_section(text, "### Latest Test Agent Result", "\n### 2026-")
    latest_compact = normalized(latest_section)

    if f"- {PREVIOUS_TASK_ID}." not in done_section:
        raise AssertionError("progress Done section must include completed 15.16 task")
    if f"- {TASK_ID}." not in ready_section:
        raise AssertionError("progress Ready section must point at 15.17")
    if "None currently defined after 15.16 `TEST_AGENT_PASS`" in ready_section:
        raise AssertionError("progress top Ready section still reports no downstream task after 15.16")

    latest_terms = [
        f"Task id: {PREVIOUS_TASK_ID}.",
        "Validation result: TEST_AGENT_PASS.",
        "no-side-effect working-set metadata planning",
        f"Next unblocked task: {TASK_ID}.",
    ]
    missing_latest = [term for term in latest_terms if normalized(term) not in latest_compact]
    if missing_latest:
        raise AssertionError(f"latest test-agent result not synced to 15.17 handoff: {missing_latest}")

    required_terms = [
        "15.17 Task Definition And Auto Queue Handoff",
        "Task id: 15.17 Runtime Working Set Materialization Dry-Run Contract definition.",
        "latest 15.16 `TEST_AGENT_PASS` status",
        "advanced Ready to `15.17 Runtime Working Set Materialization Dry-Run Contract`",
        "no-side-effect dry-run",
        "accepted 15.16 active working-set plan",
        "ordered handle/cache/mmap decisions",
        "must not open/mmap/read payloads",
        "invoke a backend",
        "generate",
        "train",
        "append the ledger",
        "mutate the external runtime root",
        "copy model payloads",
        "download data/models",
        "build GUI/OS/app/daemon surfaces",
        "task-definition validator",
        "regression gate",
        "Next unblocked task: 15.17 Runtime Working Set Materialization Dry-Run Contract.",
    ]
    missing = [term for term in required_terms if normalized(term) not in compact]
    if missing:
        raise AssertionError(f"15.17 progress handoff missing terms: {missing}")


def validate_gate_registration() -> None:
    gate_text = GATE.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_text:
        raise AssertionError("regression gate script missing 15.17 task-definition validator")
    gate_validator_text = GATE_VALIDATOR.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_validator_text:
        raise AssertionError("regression gate self-check missing 15.17 task-definition validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    validate_task_tree()
    validate_progress_sync()
    validate_gate_registration()
    print("runtime working set materialization dry-run task definition validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(
            "runtime working set materialization dry-run task definition "
            f"validation failed: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(1)
