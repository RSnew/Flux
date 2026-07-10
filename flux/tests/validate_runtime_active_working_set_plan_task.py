#!/usr/bin/env python3
"""Validate the Phase 15.16 runtime active working set plan task definition."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
PROGRESS = ROOT / "docs" / "2t-ai-runtime-progress.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

TASK_ID = "15.16 Runtime Active Working Set Plan Contract"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
VALIDATOR_NAME = "validate_runtime_active_working_set_plan_task.py"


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
        "no-side-effect runtime active working set plan contract",
        "admitted local runtime job",
        "single-user local server",
        "15.15 audit snapshot",
        "indexed runtime metadata",
        "disk-resident parameter path refs",
        "mmap/cache",
        "not a model loader",
        "backend runner",
        "artifact reader",
        "ledger appender",
        "daemon",
        "gui",
        "os shell",
        "app runtime",
        "supervisor",
        "`working_set_plan_id`",
        "`job_id`",
        "`created_at`",
        "`audit_snapshot_hash`",
        "`prompt_hash`",
        "`requested_domains`",
        "`router_decision`",
        "`adapter_ids`",
        "`backend`",
        "`base_model_id`",
        "`base_model_path_ref`",
        "`cache_policy`",
        RUNTIME_ROOT.lower(),
        "`mmap_policy`",
        "`resident_memory_budget_bytes`",
        "`planned_mmap_bytes`",
        "`planned_resident_bytes`",
        "`load_order`",
        "`working_set_items`",
        "`eviction_candidates`",
        "structured `blocked_reasons`",
        "external path refs",
        "base model",
        "selected adapters",
        "experts",
        "small models",
        "item id",
        "item kind",
        "source index",
        "external `path_ref`",
        "expected byte count",
        "mmap/read mode",
        "attach order",
        "cache key",
        "compatibility hash",
        "must not inline prompt text",
        "generated response text",
        "model weights",
        "adapter payloads",
        "payload bytes",
        "copied external runtime state",
        "reject missing or mismatched 15.15 audit-snapshot fields",
        "repo-local or system-disk payload refs",
        "non-external model/adapter refs",
        "duplicate cache keys",
        "out-of-order attach plans",
        "unbounded mmap bytes",
        "resident-memory budget overflows",
        "unknown backend/cache policy ids",
        "deterministic `would_accept_working_set_plan`",
        "`working_set_plan_hash`",
        "compact metadata",
        "structured blocked reasons",
        "must not open artifact files",
        "read raw prompt text",
        "mmap/load model weights",
        "mmap/load adapter payloads",
        "invoke a backend",
        "append the ledger",
        "create artifact files or directories",
        "mutate the external runtime root",
        "start a daemon",
        "gui/os shell/app runtime",
        "run training",
        "download data/models",
        "copy model payloads",
        "perform generation",
        "repository fixtures must remain tiny",
        "large adapter payloads",
        "private prompt text",
        "active-working-set plan contract doc",
        "helper",
        "tiny fixture",
        "validator",
        "regression-gate entry",
        "15.15 audit-snapshot binding",
        "bounded mmap/resident memory budgets",
        "no fixture mutation",
        "no payload files",
        "no side effects",
        "no gui/os/app/daemon/",
        "supervisor scope",
    ]
    missing = [term for term in required_terms if term not in compact]
    if missing:
        raise AssertionError(f"15.16 task definition missing terms: {missing}")

    sequence = (
        "After 15.15 completes and the read-only test agent reports "
        "`TEST_AGENT_PASS`: - 15.16 Runtime Active Working Set Plan Contract"
    )
    if normalized(sequence) not in normalized(text):
        raise AssertionError("Phase 15 dependency sequence must expose 15.16 after 15.15 test pass")


def validate_progress_sync() -> None:
    text = PROGRESS.read_text(encoding="utf-8")
    compact = normalized(text)

    done_section = extract_section(text, "### Done", "\n### In Progress")
    ready_section = extract_section(text, "### Ready", "\n### Blocked")
    latest_section = extract_section(text, "### Latest Test Agent Result", "\n### 2026-")
    latest_compact = normalized(latest_section)
    ready_for_15_16 = "- 15.16 Runtime Active Working Set Plan Contract." in ready_section
    completed_15_16 = "- 15.16 Runtime Active Working Set Plan Contract." in done_section and (
        "None currently defined after 15.16 `TEST_AGENT_PASS`" in ready_section
        or "- 15.17 Runtime Working Set Materialization Dry-Run Contract." in ready_section
    )
    if not (ready_for_15_16 or completed_15_16):
        raise AssertionError(
            "progress Ready section must point at 15.16 or record no downstream "
            "Ready item after 15.16 TEST_AGENT_PASS"
        )

    if ready_for_15_16:
        latest_terms = [
            "Task id: 15.15 Runtime Job Audit Snapshot Contract.",
            "Validation result: TEST_AGENT_PASS.",
            "no-side-effect audit-snapshot helper/doc/fixture/validator",
            "Next unblocked task: 15.16 Runtime Active Working Set Plan Contract.",
        ]
        missing_latest = [term for term in latest_terms if normalized(term) not in latest_compact]
        if missing_latest:
            raise AssertionError(f"latest test-agent result not synced to 15.15: {missing_latest}")

    if completed_15_16:
        latest_terms = [
            "Task id: 15.16 Runtime Active Working Set Plan Contract.",
            "Validation result: TEST_AGENT_PASS.",
            "no-side-effect working-set metadata planning",
        ]
        missing_latest = [term for term in latest_terms if normalized(term) not in latest_compact]
        if missing_latest:
            raise AssertionError(f"latest test-agent result not synced to 15.16: {missing_latest}")
        next_is_none = (
            "Next unblocked task: None currently defined in Phase 15 after 15.16 `TEST_AGENT_PASS`"
            in latest_compact
        )
        next_is_15_17 = (
            "Next unblocked task: 15.17 Runtime Working Set Materialization Dry-Run Contract."
            in latest_compact
        )
        if not (next_is_none or next_is_15_17):
            raise AssertionError("latest test-agent result must point to no downstream task or 15.17")

    required_terms = [
        "15.15 Test-Agent Pass Sync And 15.16 Task Definition",
        (
            "Task id: 15.15 Runtime Job Audit Snapshot Contract test-agent pass "
            "sync and 15.16 Runtime Active Working Set Plan Contract definition."
        ),
        "auto-continue file begins with `TEST_AGENT_PASS` for 15.15",
        "advanced Ready to `15.16 Runtime Active Working Set Plan Contract`",
        "2T disk-resident parameter pool",
        "Validation result: passed; Phase 15 exposes 15.16 after 15.15 `TEST_AGENT_PASS`",
        "Next unblocked task: 15.16 Runtime Active Working Set Plan Contract.",
    ]
    if completed_15_16:
        required_terms.extend(
            [
                "15.16 Test-Agent Pass Sync",
                "Task id: 15.16 Runtime Active Working Set Plan Contract test-agent pass sync.",
                "auto-continue file begins with `TEST_AGENT_PASS` for 15.16",
                "no currently defined Ready item after 15.16",
                "Next unblocked task: None currently defined in Phase 15 after 15.16 `TEST_AGENT_PASS`",
            ]
        )
    missing = [term for term in required_terms if normalized(term) not in compact]
    if missing:
        raise AssertionError(f"15.16 progress sync missing terms: {missing}")


def validate_gate_registration() -> None:
    gate_text = GATE.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_text:
        raise AssertionError("regression gate script missing 15.16 task-definition validator")
    gate_validator_text = GATE_VALIDATOR.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_validator_text:
        raise AssertionError("regression gate self-check missing 15.16 task-definition validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    validate_task_tree()
    validate_progress_sync()
    validate_gate_registration()
    print("runtime active working set plan task definition validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(
            f"runtime active working set plan task definition validation failed: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(1)
