#!/usr/bin/env python3
"""Read-only control CLI for the local 2T adapter runtime state."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any


RUNTIME_ROOT = "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server"


class FluxctlError(Exception):
    """Raised for deterministic CLI errors."""


def load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except FileNotFoundError as exc:
        raise FluxctlError(f"state file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise FluxctlError(f"state file is not valid JSON: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FluxctlError(f"state file must contain a JSON object: {path}")
    return value


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                stripped = line.strip()
                if not stripped:
                    raise FluxctlError(f"blank JSONL row in {path}:{line_number}")
                value = json.loads(stripped)
                if not isinstance(value, dict):
                    raise FluxctlError(f"JSONL row must be an object in {path}:{line_number}")
                rows.append(value)
    except FileNotFoundError as exc:
        raise FluxctlError(f"state file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise FluxctlError(f"state file is not valid JSONL: {path}: {exc}") from exc
    return rows


def ledger_path(state_root: Path) -> Path:
    return state_root / "ledger" / "jobs.jsonl"


def latest_jobs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        job_id = row.get("job_id")
        ledger_seq = row.get("ledger_seq")
        if not isinstance(job_id, str) or not isinstance(ledger_seq, int):
            continue
        current = latest.get(job_id)
        if current is None or ledger_seq > current.get("ledger_seq", -1):
            latest[job_id] = row
    return sorted(latest.values(), key=lambda row: (row.get("created_at", ""), row.get("job_id", "")))


def command_status(state_root: Path, _args: argparse.Namespace) -> dict[str, Any]:
    status = load_json(state_root / "status.json")
    ledger_rows = load_jsonl(ledger_path(state_root))
    adapters_index = load_json(state_root / "adapters" / "index.json")
    backends_index = load_json(state_root / "backends" / "index.json")

    latest = latest_jobs(ledger_rows)
    status_counts = dict(sorted(Counter(row.get("status") for row in latest).items()))
    adapters = adapters_index.get("adapters", [])
    backends = backends_index.get("backends", [])
    available_backends = [backend for backend in backends if backend.get("available") is True]

    return {
        "command": "fluxctl status",
        "runtime_state_root": status.get("runtime_state_root", RUNTIME_ROOT),
        "read_only": True,
        "server_mode": status.get("server_mode"),
        "state_files": status.get("state_files", {}),
        "jobs": {
            "latest_count": len(latest),
            "snapshot_count": len(ledger_rows),
            "by_status": status_counts,
        },
        "cache": status.get("cache", {}),
        "resource_snapshot": status.get("resource_snapshot", {}),
        "adapters": {
            "count": len(adapters),
            "ids": sorted(adapter.get("adapter_id") for adapter in adapters),
            "active_adapter_bytes": status.get("cache", {}).get("active_adapter_bytes", 0),
        },
        "backends": {
            "count": len(backends),
            "available_count": len(available_backends),
            "ids": sorted(backend.get("backend_id") for backend in backends),
        },
    }


def summarize_job(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": row.get("job_id"),
        "created_at": row.get("created_at"),
        "ledger_seq": row.get("ledger_seq"),
        "status": row.get("status"),
        "requested_domains": row.get("requested_domains", []),
        "adapter_ids": row.get("adapter_ids", []),
        "backend": row.get("backend"),
        "base_model_id": row.get("base_model_id"),
        "total_ms": row.get("timings", {}).get("total_ms"),
        "error": row.get("error"),
    }


def command_jobs_list(state_root: Path, _args: argparse.Namespace) -> dict[str, Any]:
    rows = load_jsonl(ledger_path(state_root))
    return {
        "command": "fluxctl jobs list",
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "jobs": [summarize_job(row) for row in latest_jobs(rows)],
    }


def command_jobs_show(state_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    rows = [
        row
        for row in load_jsonl(ledger_path(state_root))
        if row.get("job_id") == args.job_id
    ]
    if not rows:
        raise FluxctlError(f"job not found: {args.job_id}")
    history = sorted(rows, key=lambda row: row.get("ledger_seq", 0))
    latest = history[-1]
    return {
        "command": "fluxctl jobs show",
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "job_id": args.job_id,
        "latest": latest,
        "history": [
            {
                "ledger_seq": row.get("ledger_seq"),
                "status": row.get("status"),
                "timings": row.get("timings", {}),
                "resource_snapshot": row.get("resource_snapshot", {}),
                "artifact_paths": row.get("artifact_paths", {}),
                "error": row.get("error"),
            }
            for row in history
        ],
    }


def command_adapters_list(state_root: Path, _args: argparse.Namespace) -> dict[str, Any]:
    index = load_json(state_root / "adapters" / "index.json")
    adapters = sorted(index.get("adapters", []), key=lambda adapter: adapter.get("adapter_id", ""))
    return {
        "command": "fluxctl adapters list",
        "runtime_state_root": index.get("runtime_state_root", RUNTIME_ROOT),
        "read_only": True,
        "adapters": adapters,
    }


def command_backends_list(state_root: Path, _args: argparse.Namespace) -> dict[str, Any]:
    index = load_json(state_root / "backends" / "index.json")
    backends = sorted(index.get("backends", []), key=lambda backend: backend.get("backend_id", ""))
    return {
        "command": "fluxctl backends list",
        "runtime_state_root": index.get("runtime_state_root", RUNTIME_ROOT),
        "read_only": True,
        "backends": backends,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fluxctl", description=__doc__)
    parser.add_argument(
        "--state-root",
        default=os.environ.get("FLUX_RUNTIME_STATE_ROOT", RUNTIME_ROOT),
        help="runtime state root to read; defaults to the fixed local runtime-server root",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    status = subcommands.add_parser("status", help="print runtime status JSON")
    status.set_defaults(handler=command_status)

    jobs = subcommands.add_parser("jobs", help="inspect runtime job ledger")
    jobs_subcommands = jobs.add_subparsers(dest="jobs_command", required=True)
    jobs_list = jobs_subcommands.add_parser("list", help="list latest job snapshots")
    jobs_list.set_defaults(handler=command_jobs_list)
    jobs_show = jobs_subcommands.add_parser("show", help="show one job snapshot and history")
    jobs_show.add_argument("job_id")
    jobs_show.set_defaults(handler=command_jobs_show)

    adapters = subcommands.add_parser("adapters", help="inspect adapter index")
    adapters_subcommands = adapters.add_subparsers(dest="adapters_command", required=True)
    adapters_list = adapters_subcommands.add_parser("list", help="list adapters")
    adapters_list.set_defaults(handler=command_adapters_list)

    backends = subcommands.add_parser("backends", help="inspect backend index")
    backends_subcommands = backends.add_subparsers(dest="backends_command", required=True)
    backends_list = backends_subcommands.add_parser("list", help="list backends")
    backends_list.set_defaults(handler=command_backends_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    state_root = Path(args.state_root)
    try:
        output = args.handler(state_root, args)
    except FluxctlError as exc:
        print(f"fluxctl: {exc}", file=sys.stderr)
        return 2
    json.dump(output, sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
