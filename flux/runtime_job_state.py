#!/usr/bin/env python3
"""Runtime job state transitions for the local 2T adapter runtime."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
TERMINAL_STATUSES = frozenset(("succeeded", "failed", "cancelled"))
ALLOWED_TRANSITIONS = {
    "queued": ("running", "failed", "cancelled"),
    "running": ("succeeded", "failed", "cancelled"),
    "succeeded": (),
    "failed": (),
    "cancelled": (),
}


class JobStateTransitionError(ValueError):
    """Raised when a runtime job status transition is not allowed."""


def validate_status(status: str) -> str:
    if status not in STATUSES:
        raise JobStateTransitionError(f"unknown runtime job status: {status}")
    return status


def is_terminal(status: str) -> bool:
    return validate_status(status) in TERMINAL_STATUSES


def allowed_next(status: str) -> tuple[str, ...]:
    return ALLOWED_TRANSITIONS[validate_status(status)]


def can_transition(current_status: str, next_status: str) -> bool:
    validate_status(current_status)
    validate_status(next_status)
    return next_status in ALLOWED_TRANSITIONS[current_status]


def require_transition(current_status: str, next_status: str) -> None:
    if not can_transition(current_status, next_status):
        raise JobStateTransitionError(
            f"illegal runtime job transition: {current_status} -> {next_status}"
        )


def validate_status_history(statuses: list[str]) -> None:
    if not statuses:
        raise JobStateTransitionError("runtime job status history is empty")
    for status in statuses:
        validate_status(status)
    for current_status, next_status in zip(statuses, statuses[1:]):
        require_transition(current_status, next_status)


def transition_snapshot(
    snapshot: dict[str, Any],
    next_status: str,
    *,
    ledger_seq: int | None = None,
) -> dict[str, Any]:
    current_status = snapshot.get("status")
    if not isinstance(current_status, str):
        raise JobStateTransitionError("runtime job snapshot is missing string status")
    require_transition(current_status, next_status)

    current_seq = snapshot.get("ledger_seq")
    if not isinstance(current_seq, int) or current_seq < 1:
        raise JobStateTransitionError("runtime job snapshot is missing positive ledger_seq")
    next_seq = current_seq + 1 if ledger_seq is None else ledger_seq
    if not isinstance(next_seq, int) or next_seq <= current_seq:
        raise JobStateTransitionError("next ledger_seq must increase append-only history")

    updated = deepcopy(snapshot)
    updated["ledger_seq"] = next_seq
    updated["status"] = next_status
    return updated
