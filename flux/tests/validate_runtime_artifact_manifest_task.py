#!/usr/bin/env python3
"""Validate the Phase 15.14 runtime artifact manifest task definition."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TASK_TREE = ROOT / "docs" / "2t-ai-runtime-task-breakdown.md"
PROGRESS = ROOT / "docs" / "2t-ai-runtime-progress.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

TASK_ID = "15.14 Runtime Artifact Manifest Contract"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"
VALIDATOR_NAME = "validate_runtime_artifact_manifest_task.py"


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
        "no-side-effect artifact manifest contract",
        "future local runner",
        "15.13 invocation result capture",
        "artifact metadata validation",
        "not an artifact writer",
        "backend runner",
        "ledger appender",
        "daemon",
        "gui",
        "os shell",
        "app runtime",
        "`job_id`",
        "`result_capture_hash`",
        "`invocation_plan_hash`",
        "`backend`",
        "terminal `status`",
        RUNTIME_ROOT.lower(),
        "exact `artifact_paths` accepted by 15.13",
        "external-only `path_ref` under `artifacts/<job_id>/`",
        "`artifact_kind`",
        "`content_type`",
        "bounded `byte_count`",
        "`sha256`",
        "`created_at`",
        "must not inline raw prompt text",
        "generated response text",
        "model weights",
        "adapter payloads",
        "copied external runtime state",
        "bound artifact count and total bytes",
        "reject repo-local model or adapter payload refs",
        "reject missing or extra manifest entries",
        "deterministic `would_accept_manifest`",
        "`artifact_manifest_hash`",
        "structured `blocked_reasons`",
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
        "must not contain model weights",
        "large adapter payloads",
        "private prompt text",
        "generated response text",
        "artifact-manifest contract doc",
        "helper",
        "tiny fixture",
        "validator",
        "regression-gate entry",
    ]
    missing = [term for term in required_terms if term not in compact]
    if missing:
        raise AssertionError(f"15.14 task definition missing terms: {missing}")

    sequence = (
        "After 15.13 completes and the read-only test agent reports "
        "`TEST_AGENT_PASS`: - 15.14 Runtime Artifact Manifest Contract"
    )
    if normalized(sequence) not in normalized(text):
        raise AssertionError("Phase 15 dependency sequence must expose 15.14 after 15.13 test pass")


def validate_progress_sync() -> None:
    text = PROGRESS.read_text(encoding="utf-8")
    compact = normalized(text)
    required_terms = [
        "15.13 Test-Agent Pass Sync And 15.14 Task Definition",
        "Task id: 15.13 Runtime Invocation Result Capture Contract test-agent pass sync and 15.14 Runtime Artifact Manifest Contract definition.",
        "Validation result: TEST_AGENT_PASS.",
        "Next unblocked task: 15.14 Runtime Artifact Manifest Contract.",
    ]
    missing = [term for term in required_terms if normalized(term) not in compact]
    if missing:
        raise AssertionError(f"15.14 progress sync missing terms: {missing}")


def validate_gate_registration() -> None:
    gate_text = GATE.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_text:
        raise AssertionError("regression gate script missing 15.14 task-definition validator")
    gate_validator_text = GATE_VALIDATOR.read_text(encoding="utf-8")
    if VALIDATOR_NAME not in gate_validator_text:
        raise AssertionError("regression gate self-check missing 15.14 task-definition validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    validate_task_tree()
    validate_progress_sync()
    validate_gate_registration()
    print("runtime artifact manifest task definition validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(f"runtime artifact manifest task definition validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
