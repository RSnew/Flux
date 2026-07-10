#!/usr/bin/env python3
"""Validate the Phase 15.15 runtime job audit snapshot task definition."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
PROGRESS = ROOT / "docs" / "2t-ai-runtime-progress.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

TASK_ID = "15.15 Runtime Job Audit Snapshot Contract"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
VALIDATOR_NAME = "validate_runtime_job_audit_snapshot_task.py"


def normalized(text: str) -> str:
    return " ".join(text.split())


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
        "no-side-effect runtime job audit snapshot contract",
        "one terminal local runtime job",
        "deterministic read-only metadata projection",
        "15.1 append-only ledger contract",
        "15.8 readback projection",
        "15.10 completion plan",
        "15.11 prompt envelope",
        "15.12 backend invocation plan",
        "15.13 invocation result capture",
        "15.14 artifact manifest",
        "not a backend runner",
        "artifact reader",
        "ledger appender",
        "daemon",
        "gui",
        "os shell",
        "app runtime",
        "supervisor",
        "`job_id`",
        "`ledger_seq`",
        "`prompt_hash`",
        "`requested_domains`",
        "`router_decision`",
        "`adapter_ids`",
        "`backend`",
        "`base_model_id`",
        "`base_model_path_ref`",
        "`cache_policy`",
        "terminal `status`",
        "`claim_token`",
        "`completion_plan_hash`",
        "`prompt_envelope_hash`",
        "`invocation_plan_hash`",
        "`result_capture_hash`",
        "`artifact_manifest_hash`",
        RUNTIME_ROOT.lower(),
        "exact `artifact_paths`",
        "caller-provided metadata records",
        "tiny fixtures",
        "must not open artifact files",
        "read generated response text",
        "read raw prompt text",
        "mmap/load model weights",
        "mmap/load adapter payloads",
        "inspect private prompt bodies",
        "copy external runtime state into the repository",
        "reject mismatched `job_id`",
        "terminal `status`",
        "`backend`",
        "`prompt_hash`",
        "adapter ids",
        "base model refs",
        "claim token",
        "completion plan hash",
        "prompt envelope hash",
        "invocation plan hash",
        "result capture hash",
        "artifact manifest hash",
        "fixed-root refs",
        "missing or extra chain records",
        "repo-local model or adapter payload refs",
        "non-external artifact refs",
        "deterministic `would_accept_snapshot`",
        "`audit_snapshot_hash`",
        "compact `snapshot_metadata`",
        "structured `blocked_reasons`",
        "bounded timings/resource summaries",
        "external path refs",
        "artifact metadata already accepted by 15.14",
        "must not inline raw prompt text",
        "generated response text",
        "model weights",
        "adapter payloads",
        "payload bytes",
        "copied external runtime state",
        "must not invoke a backend",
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
        "audit-snapshot contract doc",
        "helper",
        "tiny fixture",
        "validator",
        "regression-gate entry",
    ]
    missing = [term for term in required_terms if term not in compact]
    if missing:
        raise AssertionError(f"15.15 task definition missing terms: {missing}")

    sequence = (
        "After 15.14 completes and the read-only test agent reports "
        "`TEST_AGENT_PASS`: - 15.15 Runtime Job Audit Snapshot Contract"
    )
    if normalized(sequence) not in normalized(text):
        raise AssertionError("Phase 15 dependency sequence must expose 15.15 after 15.14 test pass")


def validate_progress_sync() -> None:
    text = PROGRESS.read_text(encoding="utf-8")
    compact = normalized(text)
    required_terms = [
        "15.14 Test-Agent Pass Sync And 15.15 Task Definition",
        (
            "Task id: 15.14 Runtime Artifact Manifest Contract test-agent pass "
            "sync and 15.15 Runtime Job Audit Snapshot Contract definition."
        ),
        "Validation result: TEST_AGENT_PASS.",
        "Next unblocked task: 15.15 Runtime Job Audit Snapshot Contract.",
    ]
    missing = [term for term in required_terms if normalized(term) not in compact]
    if missing:
        raise AssertionError(f"15.15 progress sync missing terms: {missing}")


def validate_gate_registration() -> None:
    gate_text = GATE.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_text:
        raise AssertionError("regression gate script missing 15.15 task-definition validator")
    gate_validator_text = GATE_VALIDATOR.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_validator_text:
        raise AssertionError("regression gate self-check missing 15.15 task-definition validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    validate_task_tree()
    validate_progress_sync()
    validate_gate_registration()
    print("runtime job audit snapshot task definition validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(f"runtime job audit snapshot task definition validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
