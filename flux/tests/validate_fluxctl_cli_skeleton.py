#!/usr/bin/env python3
"""Validate the Phase 15.2 read-only fluxctl CLI skeleton."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "fluxctl"
CLI = ROOT / "flux" / "fluxctl.py"
STATE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "state"
EXPECTED = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "fluxctl_expected_outputs.fixture.json"
CONTRACT = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "fluxctl_cli_contract.fixture.json"
LEDGER_CONTRACT_FIXTURE = ROOT / "flux" / "tests" / "fixtures" / "runtime_server" / "job_ledger.fixture.jsonl"
STATE_LEDGER = STATE_ROOT / "ledger" / "jobs.jsonl"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"

COMMANDS = {
    "status": ["status"],
    "jobs_list": ["jobs", "list"],
    "jobs_show": ["jobs", "show", "job_20260709T142000Z_15a1smoke"],
    "adapters_list": ["adapters", "list"],
    "backends_list": ["backends", "list"],
}
REQUIRED_CONTRACT_NAMES = {
    "fluxctl status",
    "fluxctl jobs list",
    "fluxctl jobs show <job_id>",
    "fluxctl adapters list",
    "fluxctl backends list",
}


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def fixture_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(STATE_ROOT.rglob("*")):
        if path.is_file():
            hashes[str(path.relative_to(STATE_ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def run_fluxctl(argv: list[str]) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [str(WRAPPER), "--state-root", str(STATE_ROOT), *argv],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"fluxctl emitted invalid JSON for {argv}: {result.stdout}") from exc
    if not isinstance(value, dict):
        raise AssertionError(f"fluxctl output must be a JSON object for {argv}")
    if result.stderr:
        raise AssertionError(f"fluxctl emitted stderr for {argv}: {result.stderr}")
    return value


def validate_contract_alignment() -> None:
    if not WRAPPER.exists():
        raise AssertionError("fluxctl wrapper is missing")
    if not os.stat(WRAPPER).st_mode & stat.S_IXUSR:
        raise AssertionError("fluxctl wrapper must be executable by the owner")
    if "prog=\"fluxctl\"" not in CLI.read_text(encoding="utf-8"):
        raise AssertionError("fluxctl parser must expose the contracted command name")
    contract = load_json(CONTRACT)
    commands = contract.get("commands")
    if not isinstance(commands, list):
        raise AssertionError("15.1 CLI contract fixture must contain commands")
    names = {command.get("name") for command in commands}
    if names != REQUIRED_CONTRACT_NAMES:
        raise AssertionError(f"15.2 CLI command set differs from 15.1 contract: {names}")
    if contract.get("runtime_state_root") != RUNTIME_ROOT:
        raise AssertionError("15.1 CLI contract root mismatch")
    if STATE_LEDGER.read_text(encoding="utf-8") != LEDGER_CONTRACT_FIXTURE.read_text(encoding="utf-8"):
        raise AssertionError("15.2 fixture ledger must mirror the 15.1 append-only ledger")


def validate_fixture_state() -> None:
    status = load_json(STATE_ROOT / "status.json")
    adapters = load_json(STATE_ROOT / "adapters" / "index.json")
    backends = load_json(STATE_ROOT / "backends" / "index.json")
    for label, value in (("status", status), ("adapters", adapters), ("backends", backends)):
        if value.get("runtime_state_root") != RUNTIME_ROOT:
            raise AssertionError(f"{label} fixture must keep the fixed external runtime root")
    scope = status.get("scope", {})
    for field in ("gui", "os_shell", "daemon_supervisor", "app_runtime", "training", "downloads", "long_generation"):
        if scope.get(field) is not False:
            raise AssertionError(f"15.2 status fixture must keep {field}=false")


def validate_golden_outputs() -> None:
    expected = load_json(EXPECTED)
    before = fixture_hashes()
    for key, argv in COMMANDS.items():
        first = run_fluxctl(argv)
        second = run_fluxctl(argv)
        if first != second:
            raise AssertionError(f"fluxctl output is not deterministic for {key}")
        if first != expected.get(key):
            raise AssertionError(f"fluxctl output mismatch for {key}")
        if first.get("runtime_state_root") != RUNTIME_ROOT:
            raise AssertionError(f"fluxctl output root mismatch for {key}")
        if first.get("read_only") is not True:
            raise AssertionError(f"fluxctl output must mark read_only=true for {key}")
    after = fixture_hashes()
    if after != before:
        raise AssertionError("fluxctl mutated the tiny runtime-state fixture")


def validate_gate_registration() -> None:
    required = "validate_fluxctl_cli_skeleton.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 15.2 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 15.2 validator")
    subprocess.check_call(["bash", "-n", str(GATE)], cwd=ROOT)


def main() -> int:
    validate_contract_alignment()
    validate_fixture_state()
    validate_golden_outputs()
    validate_gate_registration()
    print("fluxctl CLI skeleton validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"fluxctl CLI skeleton validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
